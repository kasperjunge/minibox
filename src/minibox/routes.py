"""Read-only ingress discovery. Only export validated origins, never raw rules."""

import json
import re
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

import yaml

from . import tailscale
from .config import HOST
from .health import AppState


@dataclass(frozen=True)
class Route:
    provider: str
    url: str
    access: str
    port: int | None
    restricted: bool = False
    source: str = "configured"


def loopback(value: object) -> int | None:
    if isinstance(value, str) and (
        match := re.fullmatch(r"https?://(?:127\.0\.0\.1|localhost):([0-9]{1,5})/?", value)
    ):
        port = int(match[1])
        if 0 < port <= 65535:
            return port
    return None


def serve(config: dict) -> list[Route]:
    routes = []
    funnel = config.get("AllowFunnel") or {}
    for layer in [config, *(config.get("Foreground") or {}).values()]:
        for site, web in (layer.get("Web") or {}).items():
            host, _, listener = site.rpartition(":")
            if not re.fullmatch(HOST, host) or not re.fullmatch(r"[0-9]{1,5}", listener):
                continue
            if not 0 < int(listener) <= 65535 or not layer.get("TCP", {}).get(listener, {}).get(
                "HTTPS"
            ):
                continue
            public = funnel.get(site) or (layer.get("AllowFunnel") or {}).get(site)
            for path, handler in web["Handlers"].items():
                port = loopback(handler.get("Proxy"))
                if port:
                    routes.append(
                        Route(
                            "funnel" if public else "tailscale",
                            "https://" + (host if listener == "443" else site),
                            "public" if public else "private",
                            port,
                            path != "/",
                            "live",
                        )
                    )
    return routes


def ingress(config: dict) -> list[Route]:
    routes = []
    for rule in config.get("ingress", []):
        host = rule.get("hostname")
        port = loopback(rule.get("service"))
        if not port or not isinstance(host, str) or not re.fullmatch(HOST, host):
            continue
        options = rule.get("originRequest") or {}
        access = options.get("access", (config.get("originRequest") or {}).get("access")) or {}
        # An edge Access policy cannot be inferred from local ingress alone.
        audience = "protected" if access.get("required") is True else "unknown"
        routes.append(
            Route("cloudflare", "https://" + host, audience, port, bool(rule.get("path")))
        )
    return routes


def discover() -> tuple[list[Route], list[str]]:
    return collect(
        (
            Path.home() / ".cloudflared",
            Path("/etc/cloudflared"),
            Path("/opt/homebrew/etc/cloudflared"),
        )
    )


def collect(folders: tuple[Path, ...]) -> tuple[list[Route], list[str]]:
    routes, warnings = [], []
    try:
        routes.extend(serve(json.loads(tailscale._run("serve", "status", "--json")) or {}))
    except (RuntimeError, ValueError, TypeError, KeyError, AttributeError):
        warnings.append("Tailscale Serve unavailable")
    for folder in folders:
        for pattern in ("config.y*ml", "*/config.y*ml"):
            for path in folder.glob(pattern):
                if (
                    path.name not in ("config.yml", "config.yaml")
                    or path.is_symlink()
                    or path.parent.is_symlink()
                ):
                    continue
                try:
                    if not path.is_file() or path.stat().st_size > 256_000:
                        raise ValueError
                    routes.extend(ingress(yaml.safe_load(path.read_bytes())))
                except (
                    OSError,
                    ValueError,
                    TypeError,
                    KeyError,
                    AttributeError,
                    yaml.YAMLError,
                    RecursionError,
                ):
                    warnings.append("Cloudflare configuration unreadable")
    return list(dict.fromkeys(routes)), sorted(set(warnings))


def resolve(apps: tuple[AppState, ...], routes: list[Route]) -> list[dict]:
    """Match only unambiguous active loopback bindings. Retain all other evidence."""
    bindings = [(port, app) for app in apps for port in (app.local_port, app.route_port) if port]
    counts = Counter(port for port, _ in bindings)
    destinations = Counter(route.url for route in routes)
    destinations.update(app.url for app in apps if app.access in ("public", "protected"))
    owners = {
        port: app.name
        for port, app in bindings
        if counts[port] == 1 and app.container_status == "running"
    }
    entries = []
    for route in routes:
        ambiguous = counts[route.port] > 1 or destinations[route.url] > 1
        entries.append(
            dict(
                asdict(route),
                app=None if ambiguous else owners.get(route.port),
                ambiguous=ambiguous,
            )
        )
    for app in apps:
        if app.access in ("public", "protected") and app.url:
            route = Route("cloudflare", app.url, app.access, None, source="deployment")
            conflict = destinations[app.url] > 1
            entries.append(
                dict(asdict(route), app=None if conflict else app.name, ambiguous=conflict)
            )
    return sorted(entries, key=lambda row: (row["url"], row["port"] or 0, row["provider"]))


def describe(app: AppState, entries: list[dict]) -> dict:
    matches = [r for r in entries if r["app"] == app.name]
    audiences = sorted({r["access"] for r in matches})
    linked = app.access == "external"
    fallback = "local" if app.access == "local" else "unknown"
    return {
        "managed_by": "compose" if linked else "minibox",
        "exposure": " + ".join(audiences) or fallback,
        "routes": matches,
        "route_drift": app.access == "private"
        and not any(
            r["url"] == app.url and r["access"] == "private" and not r["restricted"]
            for r in matches
        ),
    }
