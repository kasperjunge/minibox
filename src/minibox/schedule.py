"""One user LaunchAgent. Never store heartbeat URLs in launchd configuration."""

import json
import os
import plistlib
import re
import subprocess
import sys
import time
from pathlib import Path

from . import activity, maintenance, runtime
from .config import NAME

LABEL = "org.minibox.monitor"


def launch(*args: str) -> bool:
    try:
        proc = subprocess.run(
            ["/bin/launchctl", *args], capture_output=True, timeout=15, check=False
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("launchctl timed out. Check schedule status.") from exc
    if proc.returncode == 0:
        return True
    if args[0] == "print" and b"Could not find service" in proc.stderr:
        return False
    raise RuntimeError(f"launchctl {args[0]} failed. Check the Mac login session and Login Items.")


def agent(config: dict) -> bytes:
    return plistlib.dumps(
        {
            "Label": LABEL,
            "RunAtLoad": True,
            "StartInterval": config["minutes"] * 60,
            "ProgramArguments": [config["python"], "-I", "-m", "minibox.schedule"],
            "EnvironmentVariables": {
                "PATH": f"{Path.home()}/.docker/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
            },
        }
    )


def settings() -> Path:
    return runtime.ROOT / "monitor.json"


def manage(
    action: str,
    apply: bool,
    minutes: int,
    required: list[str],
    min_free: int,
    no_public: bool,
    heartbeat: bool,
) -> dict:
    if sys.platform != "darwin" or os.getuid() == 0:
        raise ValueError("Run as the signed-in Mac user.")
    if any(not re.fullmatch(NAME, name) for name in required):
        raise ValueError("Invalid required app name.")
    file = Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"
    domain = f"gui/{os.getuid()}"
    service = f"{domain}/{LABEL}"
    config = settings()
    last = runtime.ROOT / "monitor-last.json"
    if file.is_symlink() or config.is_symlink():
        raise ValueError("Refusing to manage symlinked schedule files.")
    existing = json.loads(config.read_text()) if config.exists() else None
    if file.exists() and (not existing or file.read_bytes() != agent(existing)):
        raise ValueError("LaunchAgent is unmanaged or modified. Review it manually.")
    loaded = launch("print", service)
    if loaded and not file.exists():
        raise ValueError("A service with this label is already loaded without a managed file.")
    desired = {
        "python": sys.executable,
        "minutes": minutes,
        "required": required,
        "min_free": min_free,
        "no_public": no_public,
        "heartbeat": heartbeat,
    }
    if action == "status":
        sample = json.loads(last.read_text()) if last.exists() and existing else None
        stale = bool(
            existing and (not sample or time.time() - sample["time"] > existing["minutes"] * 120)
        )
        return {
            "status": "loaded" if loaded else "inactive",
            "settings": existing,
            "last": sample,
            "stale": stale,
        }
    if action == "install":
        if existing and existing != desired:
            raise ValueError("Remove the existing schedule before changing it.")
        if loaded:
            return {"status": "already loaded", "settings": existing}
        if apply:
            if heartbeat:
                heartbeat_url()
            file.parent.mkdir(parents=True, exist_ok=True)
            if not existing:
                runtime.write(config, desired)
            if not file.exists():
                with file.open("xb") as stream:
                    stream.write(agent(desired))
            try:
                launch("bootstrap", domain, str(file))
            except (RuntimeError, OSError):
                if not launch("print", service):
                    file.unlink()
                    config.unlink()
                raise
        return {"status": "installed" if apply else "would install", "settings": desired}
    if action != "remove":
        raise ValueError("Choose status, install or remove.")
    if not existing:
        return {"status": "absent"}
    if apply:
        if loaded:
            launch("bootout", service)
        file.unlink(missing_ok=True)
        config.unlink()
        last.unlink(missing_ok=True)
    return {"status": "removed" if apply else "would remove", "settings": existing}


def heartbeat_url() -> str:
    file = runtime.ROOT / "heartbeat-url"
    info = file.lstat()
    if (
        file.is_symlink()
        or not file.is_file()
        or info.st_uid != os.getuid()
        or info.st_mode & 0o077
    ):
        raise ValueError("Use a private heartbeat-url file owned by the login user (mode 600).")
    value = file.read_text().strip()
    if not value.startswith("https://"):
        raise ValueError("Expected a private HTTPS heartbeat URL.")
    return value


def sample():
    config = json.loads(settings().read_text())
    try:
        report = maintenance.monitor(
            config["min_free"], config["no_public"], False, config["required"]
        )
        if config["heartbeat"] and not report["issues"]:
            maintenance.ping(heartbeat_url())
            report["heartbeat_sent"] = True
    except (OSError, ValueError, RuntimeError):
        report = {"issues": ["Scheduled check failed. Review monitor and heartbeat settings."]}
    report["time"] = int(time.time())
    activity.observed(runtime.ROOT, report)
    runtime.write(runtime.ROOT / "monitor-last.json", report)
    return int(bool(report["issues"]))


if __name__ == "__main__":
    sys.exit(sample())
