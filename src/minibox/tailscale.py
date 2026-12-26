"""Manage one Tailscale Serve HTTPS listener without resetting other routes."""

import json
import re
import subprocess
from urllib.parse import urlsplit


def _run(*args: str) -> str:
    try:
        return subprocess.run(
            ["tailscale", *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=True,
            timeout=20,
        ).stdout
    except FileNotFoundError as exc:
        raise RuntimeError("Install Tailscale and enable its CLI on this Mac.") from exc
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(
            "Tailscale command failed. Check 'tailscale status' and enable HTTPS in your tailnet."
        ) from exc


def discover() -> list[dict]:
    """Return only same-account Macs. Peer names are untrusted input."""
    try:
        status = json.loads(_run("status", "--json"))
        if status["BackendState"] != "Running":
            raise RuntimeError("Connect Tailscale before discovering Macs.")
        owner = status["Self"]["UserID"]
        rows = []
        for peer in (status["Peer"] or {}).values():
            if not owner or peer.get("UserID") != owner or peer.get("OS") != "macOS":
                continue
            host = peer["DNSName"].split(".")[0]
            if re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,62}", host):
                rows.append({"host": host, "online": peer["Online"] is True})
        return sorted(rows, key=lambda row: row["host"])
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise RuntimeError("Cannot read Macs from Tailscale status.") from exc


def _target(port: int) -> str:
    return f"http://127.0.0.1:{port}"


def _uses_port(config: dict, port: int) -> bool:
    # A stale Funnel on another port could expose a new loopback listener.
    for site in config.get("Web", {}).values():
        for handler in site["Handlers"].values():
            target = urlsplit(handler.get("Proxy", ""))
            if target.hostname in {"localhost", "127.0.0.1", "::1"} and target.port == port:
                return True
    return any(
        route.get("TCPForward", "").endswith(f":{port}") for route in config.get("TCP", {}).values()
    )


def inspect_route(https_port: int, local_port: int, owned: bool) -> tuple[str, bool]:
    try:
        status = json.loads(_run("status", "--json"))
        if status["BackendState"] != "Running":
            raise RuntimeError("Connect Tailscale before deploying a private app.")
        host = status["Self"]["DNSName"].rstrip(".")
        if not host:
            raise RuntimeError("Enable MagicDNS for this Mac in Tailscale.")
        config = json.loads(_run("serve", "status", "--json"))
        if config is None:
            config = {}
        port = str(https_port)
        endpoint = f"{host}:{port}"
        url = f"https://{host if https_port == 443 else endpoint}"
        expected = {endpoint: {"Handlers": {"/": {"Proxy": _target(local_port)}}}}
        active = False
        for routes in (config, *config.get("Foreground", {}).values()):
            tcp = routes.get("TCP", {}).get(port)
            web = {k: v for k, v in routes.get("Web", {}).items() if k.endswith(f":{port}")}
            funnel = routes.get("AllowFunnel", {})
            if any(k.endswith(f":{port}") and enabled for k, enabled in funnel.items()):
                raise RuntimeError(
                    f"Tailscale Funnel is enabled on port {port}. Pick another port."
                )
            if tcp is not None or web:
                if routes is not config or not owned or tcp != {"HTTPS": True} or web != expected:
                    raise RuntimeError(
                        f"Tailscale port {port} is in use. Run 'tailscale serve status'."
                    )
                active = True
                del routes["Web"][endpoint]
            if _uses_port(routes, local_port):
                raise RuntimeError(
                    f"Another Tailscale route already forwards to port {local_port}."
                )
        return url, active
    except (AttributeError, TypeError, ValueError, KeyError) as exc:
        raise RuntimeError(
            "Unexpected Tailscale configuration. Check 'tailscale serve status'."
        ) from exc


def check(https_port: int, local_port: int, *, owned: bool) -> str:
    """Preflight before starting the app. Only an owned route can be reused."""
    return inspect_route(https_port, local_port, owned)[0]


def enable(https_port: int, local_port: int) -> str:
    """Apply a preflighted route and verify the resulting private mapping."""
    url, active = inspect_route(https_port, local_port, True)
    if not active:
        _run("serve", "--bg", f"--https={https_port}", _target(local_port))
        url, active = inspect_route(https_port, local_port, True)
        if not active:
            raise RuntimeError("Tailscale did not install the requested route.")
    return url


def disable(https_port: int, local_port: int) -> None:
    """Only remove the exact app mapping, leaving all other ports untouched."""
    if inspect_route(https_port, local_port, True)[1]:
        _run("serve", "--bg", f"--https={https_port}", _target(local_port), "off")
        if inspect_route(https_port, local_port, True)[1]:
            raise RuntimeError("Tailscale did not remove the requested route.")
