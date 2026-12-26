"""One monitoring sample for a scheduler and a read-only host review."""

import os
import shutil
import stat
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from urllib.parse import urlsplit

from . import health, runtime, server


def ping(endpoint: str | None = None):
    try:
        url = urlsplit(
            endpoint
            or os.environ.get("MINIBOX_HEARTBEAT_URL")
            or os.environ.get("HOMEDEPLOY_HEARTBEAT_URL", "")
        )
        if url.scheme != "https" or not url.hostname or url.username is not None or url.fragment:
            raise ValueError
        connection = HTTPSConnection(url.hostname, url.port, timeout=5)
        try:
            path = url.path or "/"
            connection.request("GET", path + ("?" + url.query if url.query else ""))
            if not 200 <= connection.getresponse().status < 300:
                raise HTTPException
        finally:
            connection.close()
    except (OSError, HTTPException, ValueError) as exc:
        raise RuntimeError("Heartbeat failed. Check MINIBOX_HEARTBEAT_URL and HTTPS.") from exc


def monitor_issues(
    engine: health.DockerState, free: float, min_free: int, no_public: bool, required: list[str]
) -> list[str]:
    issues = []
    if free < min_free:
        issues.append("Low disk space")
    if not engine.ready:
        issues.append(engine.error or "Docker unavailable")
    for missing in sorted(set(required) - {app.name for app in engine.apps}):
        issues.append(f"{missing} missing")
    for app in engine.apps:
        if no_public and app.access == "external":
            issues.append(f"{app.name} external access unverified")
        if no_public and app.access == "public":
            issues.append(f"{app.name} is public")
        if not app.running:
            issues.append(f"{app.name} {app.status}")
    return issues


def monitor(min_free: int, no_public: bool, heartbeat: bool, required: list[str]) -> dict:
    free = shutil.disk_usage(Path.home()).free / 2**30
    engine = server.observe_docker(probe=True)
    issues = monitor_issues(engine, free, min_free, no_public, required)
    apps = [app.summary() for app in engine.apps]
    sent = False
    if heartbeat and not issues:
        try:
            ping()
            sent = True
        except RuntimeError as exc:
            issues.append(str(exc))
    return {"apps": apps, "free_gib": round(free, 2), "issues": issues, "heartbeat_sent": sent}


def remote_login() -> str:
    ssh = server.read("/usr/sbin/systemsetup", "-getremotelogin")
    return {"Remote Login: On": "enabled", "Remote Login: Off": "disabled"}.get(ssh, "unknown")


def audit() -> dict:
    firewall = server.read("/usr/libexec/ApplicationFirewall/socketfilterfw", "--getglobalstate")
    files = [
        runtime.ROOT,
        *runtime.ROOT.glob("tunnels/*/credentials.json"),
        Path.home() / ".cloudflared/cert.pem",
    ]
    unsafe = 0
    checked = 0
    for path in files:
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        checked += 1
        if stat.S_ISLNK(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            unsafe += 1
    return {
        "firewall": "enabled"
        if "is enabled" in firewall
        else "disabled"
        if "is disabled" in firewall
        else "unknown",
        "remote_login": remote_login(),
        "paths_checked": checked,
        "permission_warnings": unsafe,
        "manual": [
            "Review Firewall exceptions and restrict Remote Login to intended accounts and keys.",
            "Use a dedicated hosting account. Review tunnel credentials and file permissions.",
            "Schedule updates when someone can unlock the Mac, sign in and test recovery.",
        ],
    }
