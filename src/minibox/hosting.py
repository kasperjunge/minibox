"""Private, read-only dashboard for a signed-in Mac user."""

import json
import os
import plistlib
import secrets
import sys
import time
from http.client import HTTPConnection, HTTPException
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from . import runtime, schedule, tailscale, ui

LABEL = "org.minibox.dashboard"


class Settings(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    python: str = Field(pattern=r"^/")
    port: int = Field(ge=1024, le=65535)
    https: int | None = Field(ge=1, le=65535)
    external: str | None = Field(pattern=r"^https://[a-zA-Z0-9.-]+(:[0-9]+)?$")
    instance: str = Field(pattern=r"^[a-f0-9]{32}$")
    token: str = Field(pattern=r"^[a-zA-Z0-9_-]{32}$")

    @model_validator(mode="after")
    def check_access(self):
        if bool(self.https) != bool(self.external):
            raise ValueError("Inconsistent dashboard audience.")
        return self


def settings() -> Path:
    return runtime.ROOT / "dashboard.json"


def agent(python: str) -> bytes:
    return plistlib.dumps(
        {
            "Label": LABEL,
            "KeepAlive": True,
            "ProgramArguments": [python, "-I", "-m", "minibox.hosting"],
            "EnvironmentVariables": {
                "PATH": f"{Path.home()}/.docker/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
            },
        }
    )


def ready(config: dict) -> bool:
    # Never send the capability URL to an unrelated process occupying the port.
    client = HTTPConnection("127.0.0.1", config["port"], timeout=0.5)
    try:
        client.request("GET", "/ready")
        response = client.getresponse()
        return (
            response.status == 204
            and response.getheader("X-Minibox-Instance") == config["instance"]
        )
    except (OSError, HTTPException):
        return False
    finally:
        client.close()


def load(path: Path | None = None) -> dict:
    path = path or settings()
    if path.is_symlink() or path.stat().st_uid != os.geteuid() or path.stat().st_mode & 0o077:
        raise ValueError("Check dashboard settings ownership and permissions (0600).")
    try:
        return Settings.model_validate_json(path.read_bytes()).model_dump()
    except ValidationError:
        raise ValueError("Invalid dashboard settings.") from None


def save_new(path: Path, config: dict):
    """Create private settings without overwriting an existing file or following a link."""
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as stream:
        json.dump(config, stream)


def manage(action: str, apply: bool, https: int | None) -> dict:
    if sys.platform != "darwin" or os.getuid() == 0:
        raise ValueError("Run as the signed-in Mac user.")
    with runtime.lock():
        return _manage(action, apply, https)


def _manage(action: str, apply: bool, https: int | None) -> dict:
    if action not in {"install", "status", "remove", "url"}:
        raise ValueError("Unknown dashboard action.")
    file = Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"
    domain = f"gui/{os.getuid()}"
    service = f"{domain}/{LABEL}"
    path = settings()
    if file.is_symlink() or path.is_symlink():
        raise ValueError("Refusing to manage symlinked dashboard files.")
    config = load() if path.exists() else None
    if file.exists() and (not config or file.read_bytes() != agent(config["python"])):
        raise ValueError("Unmanaged or modified dashboard LaunchAgent. Review it manually.")
    loaded = schedule.launch("print", service)
    if loaded and not file.exists():
        raise ValueError("Unmanaged dashboard service already loaded.")
    if (
        action == "install"
        and config
        and (https != config["https"] or sys.executable != config["python"])
    ):
        raise ValueError("Remove the dashboard before changing access or Python installation.")
    if not config and action != "install":
        if action == "url":
            raise ValueError("Install the dashboard first.")
        return {"status": "absent", "access": "none"}
    port = config["port"] if config else runtime.free_port()
    if config:
        https = config["https"]
    access = f"Tailscale HTTPS on port {https}" if https else "loopback only"
    result = {"access": access}
    if action == "remove":
        if apply:
            if https:
                tailscale.disable(https, port)
            if loaded:
                schedule.launch("bootout", service)
            file.unlink(missing_ok=True)
            path.unlink()
        return dict(result, status="removed" if apply else "would remove")

    external, routed = None, False
    if https:
        external, routed = tailscale.inspect_route(https, port, owned=bool(config))
        if config and external != config["external"]:
            raise ValueError(
                "Tailscale hostname changed. Review Serve and reinstall the dashboard."
            )
    if action in ("status", "url"):
        active = loaded and ready(config)
        if action == "url":
            if not active or (https and not routed):
                raise ValueError("Dashboard unavailable. Repeat the original install with --apply.")
            origin = external or f"http://127.0.0.1:{port}"
            return dict(result, status="running", url=f"{origin}/{config['token']}/")
        status = (
            "inactive" if not active else "route missing" if https and not routed else "running"
        )
        return dict(result, status=status)
    if not apply:
        return dict(result, status="would install or repair")
    if not config:
        config = {
            "python": sys.executable,
            "port": port,
            "https": https,
            "external": external,
            "token": secrets.token_urlsafe(24),
            "instance": secrets.token_hex(16),
        }
        save_new(path, config)
    if not file.exists():
        file.parent.mkdir(parents=True, exist_ok=True)
        with file.open("xb") as stream:
            stream.write(agent(config["python"]))
    # Retain ownership on partial failure so install can resume or remove can unwind it.
    if not loaded:
        schedule.launch("bootstrap", domain, str(file))
    elif not ready(config):
        schedule.launch("kickstart", "-k", service)
    for _ in range(50):
        if ready(config):
            break
        time.sleep(0.1)
    else:
        raise RuntimeError(
            "Dashboard did not start. Check Login Items, retry install or use ui remove."
        )
    if https and not routed:
        tailscale.enable(https, port)
    return dict(result, status="running")


def run():
    config = load()
    with ui.create_server(
        port=config["port"],
        token=config["token"],
        external=config["external"],
        instance=config["instance"],
    ) as http:
        http.serve_forever()


if __name__ == "__main__":
    run()
