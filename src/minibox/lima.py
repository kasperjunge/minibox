"""Experimental, explicit Lima Docker VM for testing startup before GUI login."""

import os
import plistlib
import pwd
import shutil
import subprocess
import sys
from contextvars import ContextVar
from pathlib import Path

active = ContextVar("lima", default=False)
DAEMON = Path("/Library/LaunchDaemons/io.lima-vm.daemon.minibox.plist")
COMMANDS = {
    "create": ("start", "--tty=false", "--name=minibox", "template:docker"),
    "start": ("start", "--tty=false", "minibox"),
    "enable": ("autostart", "enable", "--condition=boot", "minibox"),
    "disable": ("autostart", "disable", "minibox"),
}


def instance() -> Path:
    return Path.home() / ".lima/minibox"


def endpoint() -> str:
    socket = instance() / "sock/docker.sock"
    if (
        instance().is_symlink()
        or socket.parent.is_symlink()
        or not socket.is_socket()
        or socket.is_symlink()
    ):
        raise RuntimeError("Lima Docker socket unavailable. Check minibox headless setup.")
    return f"unix://{socket}"


def registration() -> str:
    agent = Path.home() / "Library/LaunchAgents/io.lima-vm.autostart.minibox.plist"
    if agent.exists() or agent.is_symlink() or DAEMON.is_symlink():
        return "conflict"
    if not DAEMON.exists():
        return "absent"
    try:
        job = plistlib.loads(DAEMON.read_bytes())
        if (
            isinstance(job, dict)
            and job.get("UserName") == pwd.getpwuid(os.getuid()).pw_name
            and job.get("Label") == DAEMON.stem
            and job.get("WorkingDirectory") == str(instance())
            and isinstance(job.get("ProgramArguments"), list)
            and job["ProgramArguments"][1:] == ["start", "minibox", "--foreground"]
        ):
            return "registered"
    except (OSError, ValueError, plistlib.InvalidFileException):
        pass
    return "conflict"


def inspect() -> dict:
    binary = shutil.which("limactl")
    supported = False
    if binary:
        try:
            help_text = subprocess.run(
                [binary, "autostart", "enable", "--help"],
                capture_output=True,
                check=True,
                timeout=10,
                text=True,
            ).stdout
            supported = "--condition" in help_text and "boot" in help_text
        except subprocess.SubprocessError:
            pass
    return {
        "installed": bool(binary),
        "boot_supported": supported,
        "configured": (instance() / "lima.yaml").is_file(),
        "socket_present": (instance() / "sock/docker.sock").is_socket(),
        "boot": registration(),
    }


def setup(action: str, apply: bool) -> dict:
    if os.getenv("LIMA_HOME"):
        raise ValueError("Unset LIMA_HOME to use the dedicated minibox instance.")
    if action == "status" and not apply:
        return {"status": "inspection", **inspect()}
    if action not in COMMANDS:
        raise ValueError("Choose create, start, enable or disable with optional --apply.")
    state = inspect()
    cmd = ["limactl", *COMMANDS[action]]
    plan = {"status": "planned", "command": cmd, **state}
    if not apply:
        return plan
    if sys.platform != "darwin" or os.getuid() == 0:
        raise ValueError(
            "Run as the Mac login user. Lima requests administrator access for boot changes."
        )
    if not state["installed"]:
        raise ValueError("Install Lima with boot autostart support first.")
    if action == "create":
        if instance().exists() or instance().is_symlink() or state["boot"] != "absent":
            raise ValueError("Refusing to overwrite an existing minibox instance or registration.")
    elif not state["configured"] or instance().is_symlink():
        raise ValueError("Create the dedicated minibox instance first.")
    if action in ("enable", "disable"):
        if not state["boot_supported"] or state["boot"] == "conflict":
            raise ValueError("Check Lima boot support and LaunchDaemon ownership.")
        expected = "registered" if action == "enable" else "absent"
        if state["boot"] == expected:
            return {**plan, "status": "unchanged"}
    try:
        env = dict(os.environ, USER=pwd.getpwuid(os.getuid()).pw_name)
        subprocess.run(cmd, check=True, timeout=900, stdout=sys.stderr, env=env)
    except subprocess.SubprocessError as exc:
        raise RuntimeError(
            "Lima command failed. Inspect minibox headless setup before retrying."
        ) from exc
    updated = inspect()
    if action in ("enable", "disable"):
        if updated["boot"] != expected:
            raise RuntimeError("Cannot verify Lima boot registration. Inspect the LaunchDaemon.")
    else:
        from . import docker

        docker.capacity()
    return {**plan, **updated, "status": "verified"}


def onboarding() -> dict:
    """Plan startup in dependency order, without changing the default runtime."""
    from .server import read

    state = inspect()
    blockers = []
    steps = []
    if os.getenv("LIMA_HOME"):
        blockers.append("Unset LIMA_HOME to use the dedicated instance.")
    if not state["installed"]:
        blockers.append(
            "Install Lima (brew install lima), then rerun minibox server setup --before-login."
        )
    elif not state["boot_supported"]:
        blockers.append("Update Lima to a version with boot autostart support.")
    if not shutil.which("docker"):
        blockers.append("Install the Docker CLI and Compose plugin.")
    elif not read("docker", "compose", "version"):
        blockers.append("Enable Docker Compose and verify docker compose version.")
    if state["boot"] == "conflict":
        blockers.append("Review conflicting Lima startup registrations.")
    if instance().is_symlink() or (
        not state["configured"] and (instance().exists() or state["boot"] == "registered")
    ):
        blockers.append("Review the existing minibox instance before continuing.")
    if not state["configured"]:
        steps.append("create")
    elif not state["socket_present"]:
        steps.append("start")
    if state["boot"] == "absent":
        steps.append("enable")
    return {"steps": steps, "blockers": blockers, "completed": [], "state": state}
