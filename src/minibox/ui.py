"""Ephemeral loopback dashboard with one read-only, scoped data endpoint."""

import json
import secrets
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files

from . import checklist, checkup, dashboard, maintenance, server

ASSETS = {
    "": "text/html; charset=utf-8",
    "style.css": "text/css",
    "app.js": "text/javascript",
    "mochi.png": "image/png",
}


def snapshot() -> dict:
    host = server.observe_host(stats=True, probe=True)
    personal = checklist.preferences(checklist.saved_state()).profile == "personal"
    checks = checkup.evaluate(host, server.observe_startup(), maintenance.audit(), personal)
    report = host.overview(include_urls=True)
    # Docker failures may contain raw subprocess output. Send only the evaluated issue.
    report["docker_ready"] = host.engine.ready
    del report["docker_error"]
    return {
        **report,
        **dashboard.metrics(),
        "issues": checks["issues"],
        "review": checks["review"],
        "checked_at": int(time.time()),
    }


def create_server() -> ThreadingHTTPServer:
    prefix = f"/{secrets.token_urlsafe(24)}/"
    lock = threading.Lock()
    cached = None
    expires = 0

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # The request path contains the session secret.

        def do_GET(self):
            nonlocal cached, expires
            if (
                self.headers.get("Host") != authority
                or not self.path.startswith(prefix)
                or self.headers.get("Sec-Fetch-Site") not in (None, "none", "same-origin")
                or self.headers.get("Origin", origin) != origin
            ):
                self.send_error(404)
                return
            route = self.path[len(prefix) :]
            if route == "snapshot":
                with lock:
                    if time.monotonic() >= expires:
                        try:
                            cached = json.dumps(snapshot(), allow_nan=False).encode()
                        except (OSError, RuntimeError, ValueError):
                            cached = None
                        expires = time.monotonic() + 3
                    data = cached
                if data is None:
                    self.send_error(503)
                    return
                mime = "application/json"
            elif route in ASSETS:
                mime = ASSETS[route]
                data = files("minibox").joinpath("web", route or "index.html").read_bytes()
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

    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    authority = f"127.0.0.1:{http.server_port}"
    origin = "http://" + authority
    http.url = origin + prefix
    return http


def serve(open_browser: bool):
    with create_server() as http:
        print(f"Minibox dashboard · Ctrl+C to stop\n{http.url}", flush=True)
        try:
            if open_browser:
                threading.Thread(target=webbrowser.open, args=(http.url,), daemon=True).start()
            http.serve_forever()
        except KeyboardInterrupt:
            pass
