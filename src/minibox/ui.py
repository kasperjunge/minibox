"""Ephemeral loopback dashboard with one read-only, scoped data endpoint."""

import html
import json
import re
import secrets
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files

from . import activity, checklist, checkup, dashboard, inventory, maintenance, runtime, server
from .config import NAME
from .targets import Destination

ASSETS = {
    "": "text/html; charset=utf-8",
    "style.css": "text/css",
    "app.js": "text/javascript",
    "mochi.png": "image/png",
}


def snapshot() -> dict:
    host = server.observe_host(stats=True, probe=True)
    saved = checklist.saved_state()
    plan = checklist.preferences(saved)
    startup, audit = server.observe_startup(), maintenance.audit()
    checks = checkup.evaluate(host, startup, audit, plan.profile == "personal")
    try:
        facts = checklist.observe(plan, host, startup, audit)
        setup = checklist.evaluate(facts, plan, saved, dry_run=True)
        # The next task references the same entry in tasks. Keep deployment IDs private.
        setup["next"] = setup["next"]["id"] if setup["next"] else None
        for task in setup["tasks"]:
            task.pop("project", None)
    except (OSError, RuntimeError, ValueError, KeyError, TypeError):
        # Unreadable manual evidence shouldn't hide live app health.
        setup = None
    report = inventory.overview(host)
    for row, app in zip(report["apps"], host.engine.apps, strict=True):
        row["container_status"] = app.container_status
    # Docker failures may contain raw subprocess output. Send only the evaluated issue.
    report["docker_ready"] = host.engine.ready
    del report["docker_error"]
    return {
        **report,
        **dashboard.metrics(),
        "activity": activity.recent(runtime.ROOT),
        "setup": setup,
        "issues": checks["issues"],
        "review": checks["review"],
        "checked_at": int(time.time()),
    }


# Only return fixed labels. Free-form log text can contain booking links,
# headers and personal data that pattern-based secret filters cannot identify.
EVENTS = {
    "Out of memory": r"out of memory|oomkill",
    "Connection refused": r"connection refused",
    "Permission denied": r"permission denied",
    "Timeout": r"timed? out|timeout",
    "Error": r"\b(error|fatal|exception|panic)\b",
    "Warning": r"\bwarn(ing)?\b",
    "Info": r"\binfo\b",
}
HTTP_STATUS = re.compile(r'HTTP/[0-9.]+[" ]+([1-5][0-9]{2})\b', re.IGNORECASE)


def log_summary(name: str, gateway: bool) -> dict:
    lines = Destination(None).logs(name, 30, gateway)["lines"][-30:]
    events = []
    for line in lines:
        sample = line[:2048]
        if match := HTTP_STATUS.search(sample):
            label = f"HTTP {match[1]}"
        else:
            label = next(
                (
                    title
                    for title, pattern in EVENTS.items()
                    if re.search(pattern, sample, re.IGNORECASE)
                ),
                "Unclassified",
            )
        if events and events[-1]["label"] == label:
            events[-1]["count"] += 1
        else:
            events.append({"label": label, "count": 1})
    return {"events": events, "lines": len(lines)}


def validate_summary(report: dict) -> dict:
    """Reject unexpected remote text before it can enter the browser."""
    events = report.get("events")
    if not isinstance(events, list) or len(events) > 30:
        raise RuntimeError("Invalid remote log summary.")
    total = 0
    for event in events:
        if not isinstance(event, dict) or set(event) != {"label", "count"}:
            raise RuntimeError("Invalid remote log event.")
        label, count = event["label"], event["count"]
        if not isinstance(label, str) or not (
            label in EVENTS or label == "Unclassified" or re.fullmatch(r"HTTP [1-5][0-9]{2}", label)
        ):
            raise RuntimeError("Unrecognized remote log category.")
        if type(count) is not int or count < 1:
            raise RuntimeError("Invalid remote log count.")
        total += count
    if total > 30 or total != report.get("lines"):
        raise RuntimeError("Invalid remote log length.")
    return {"events": events, "lines": total}


def create_server(
    *,
    logs: bool = False,
    destination: Destination | None = None,
    port: int = 0,
    token: str | None = None,
    external: str | None = None,
    instance: str | None = None,
    background: bool = True,
) -> ThreadingHTTPServer:
    destination = destination or Destination(None)
    prefix = f"/{token or secrets.token_urlsafe(24)}/"
    lock = threading.Lock()
    cached = None
    expires = 0
    sources = set()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # The request path contains the session secret.

        def do_GET(self):
            nonlocal cached, expires
            host = self.headers.get("Host")
            if instance and self.path == "/ready" and host == authority:
                self.send_response(204)
                self.send_header("X-Minibox-Instance", instance)
                self.end_headers()
                return
            expected = origins.get(host)
            if (
                not expected
                or not self.path.startswith(prefix)
                or self.headers.get("Sec-Fetch-Site") not in (None, "none", "same-origin")
                or self.headers.get("Origin", expected) != expected
            ):
                self.send_error(404)
                return
            http.last_visit = time.monotonic()
            route = self.path[len(prefix) :]
            if route == "snapshot":
                with lock:
                    if time.monotonic() >= expires:
                        try:
                            report = destination.dashboard()
                            if logs:
                                report["logs_enabled"] = True
                                sources.clear()
                                for app in report["apps"]:
                                    sources.add((app["name"], "app"))
                                    if app["access"] != "external":
                                        sources.add((app["name"], "gateway"))
                            cached = json.dumps(report, allow_nan=False).encode()
                        except (OSError, RuntimeError, ValueError):
                            cached = None
                        expires = time.monotonic() + 3
                    data = cached
                if data is None:
                    self.send_error(503)
                    return
                mime = "application/json"
            elif logs and route.startswith("logs/"):
                parts = route.split("/")
                if (
                    len(parts) != 3
                    or not re.fullmatch(NAME, parts[1])
                    or self.headers.get("X-Minibox-Logs") != "summary"
                ):
                    self.send_error(404)
                    return
                _, name, source = parts
                with lock:
                    if cached is None or (name, source) not in sources:
                        self.send_error(404)
                        return
                    try:
                        data = json.dumps(
                            destination.dashboard_logs(name, source == "gateway")
                        ).encode()
                    except (OSError, RuntimeError, ValueError):
                        self.send_error(503)
                        return
                mime = "application/json"
            elif route in ASSETS:
                mime = ASSETS[route]
                data = files("minibox").joinpath("web", route or "index.html").read_bytes()
                if not route and instance and background:
                    data = data.replace(
                        b"Ctrl+C in Terminal to stop the dashboard", b"Background service"
                    )
                if not route and destination.name:
                    data = data.replace(
                        b'data-server=""', f'data-server="{html.escape(destination.name)}"'.encode()
                    )
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'none'",
            )
            self.end_headers()
            self.wfile.write(data)

    http = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    authority = f"127.0.0.1:{http.server_port}"
    origin = "http://" + authority
    origins = {authority: origin}
    if external:
        origins[external.removeprefix("https://")] = external
    http.last_visit = time.monotonic()
    http.url = origin + prefix
    return http


def serve(open_browser: bool, *, logs: bool = False, destination: Destination):
    from . import launcher

    session = (
        launcher.session(destination, background=False)
        if open_browser and not logs
        else create_server(logs=logs, destination=destination)
    )
    with session as http:
        if http is None:
            print("Opened the running Minibox dashboard.")
            return
        host = f"SSH · {destination.name}" if destination.name else "this Mac"
        # A browser launch by an agent must not put the bearer URL in its transcript.
        print(f"Minibox dashboard · {host} · Ctrl+C to stop", flush=True)
        if not open_browser or not activity.agent_requested():
            print(http.url, flush=True)

        def launch():
            if not webbrowser.open(http.url):
                print("Browser unavailable. Use ui --json for a read-only snapshot.", flush=True)

        try:
            if open_browser:
                threading.Thread(target=launch, daemon=True).start()
            http.serve_forever()
        except KeyboardInterrupt:
            pass
