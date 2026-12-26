"""Use an existing OpenSSH alias and the same CLI on the Mac."""

import json
import os
import re
import shlex
import subprocess
from pathlib import Path

from . import activity, lima, runtime
from .config import NAME


def target(name: str) -> Path:
    if not re.fullmatch(NAME, name):
        raise ValueError("Use a lowercase server name with letters, digits and hyphens.")
    return runtime.ROOT / "servers" / name


def validate_alias(alias: str):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,252}", alias):
        raise ValueError("Use a host alias from your SSH configuration.")


def pair(alias: str | None) -> dict:
    """Verify one trusted SSH destination before selecting it for future commands."""
    saved = saved_servers()
    if alias is None:
        if len(saved) != 1:
            raise ValueError("Provide the SSH alias of your Mac mini.")
        alias = ssh_alias(saved[0])
    validate_alias(alias)
    name = next((key for key in saved if ssh_alias(key) == alias), "home")
    if (name in saved and ssh_alias(name) != alias) or default_server() not in (None, name):
        raise ValueError("Another Mac is configured. Check minibox server list before switching.")
    report = call(alias, "server", "status")
    if not isinstance(report.get("apps"), list) or "docker_error" not in report:
        raise RuntimeError("The host did not return Minibox status.")
    if report["docker_error"]:
        raise RuntimeError("Docker unavailable over SSH. Check Docker Desktop and the host PATH.")
    add(name, alias)
    use(name)
    return {"default": name, "alias": alias, "apps": len(report["apps"])}


def add(name: str, alias: str) -> dict:
    folder = target(name)
    validate_alias(alias)
    with runtime.lock():
        folder.mkdir(parents=True, mode=0o700, exist_ok=True)
        file = folder / "target.json"
        if file.exists() and json.loads(file.read_text())["alias"] != alias:
            raise ValueError("Server name already in use. Choose another name.")
        runtime.write(file, {"alias": alias})
    return {"name": name, "alias": alias}


def saved_servers() -> list[str]:
    return sorted(
        p.parent.name
        for p in (runtime.ROOT / "servers").glob("*/target.json")
        if p.is_file() and re.fullmatch(NAME, p.parent.name)
    )


def use(name: str | None) -> None:
    with runtime.lock():
        path = runtime.ROOT / "default-server.json"
        if name is None:
            path.unlink(missing_ok=True)
        else:
            runtime.write(path, {"name": name, "alias": ssh_alias(name)})


def default_server() -> str | None:
    # SSH requests must terminate here even when this host is also a client.
    if os.getenv("MINIBOX_LOCAL") == "1" or os.getenv("SSH_CONNECTION"):
        return None
    try:
        saved = json.loads((runtime.ROOT / "default-server.json").read_text())
    except FileNotFoundError:
        return None
    if not (isinstance(saved, dict) and isinstance(saved.get("name"), str) and saved["name"]):
        raise ValueError("Invalid default. Run minibox server use --local to clear it.")
    name = saved["name"]
    if ssh_alias(name) != saved.get("alias"):
        raise ValueError("Default SSH alias changed. Verify it and run minibox server use again.")
    return name


def ssh_alias(name: str) -> str:
    file = target(name) / "target.json"
    if not file.is_file():
        raise ValueError("Unknown server. Run minibox server add first.")
    saved = json.loads(file.read_text())
    alias = saved.get("alias") if isinstance(saved, dict) else None
    if not isinstance(alias, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,252}", alias):
        raise ValueError("Invalid SSH alias.")
    return alias


SSH_OPTIONS = [
    "-a",
    "-oBatchMode=yes",
    "-oStrictHostKeyChecking=yes",
    "-oConnectTimeout=10",
    "-oClearAllForwardings=yes",
]
SSH = ["ssh", "-T", *SSH_OPTIONS]


def shell_target(name: str | None) -> tuple[str, str]:
    if name is None:
        name = default_server()
    if name is None:
        servers = saved_servers()
        if not servers:
            raise ValueError("No saved servers. Run 'minibox server add NAME ALIAS' first.")
        if len(servers) > 1:
            raise ValueError(
                f"Choose a server with 'minibox connect NAME'. Saved: {', '.join(servers)}"
            )
        name = servers[0]
    return name, ssh_alias(name)


def shell(alias: str) -> None:
    """Hand the terminal and exit status to OpenSSH."""
    args = [
        "ssh",
        "-t",
        "-x",
        *SSH_OPTIONS,
        "-oRemoteCommand=none",
        "-oControlPath=none",
        "--",
        alias,
    ]
    try:
        os.execvp("ssh", args)
    except FileNotFoundError as exc:
        raise RuntimeError("OpenSSH is missing. Check that ssh is on your PATH.") from exc


def call(alias: str, *args: str, payload: bytes = b""):
    """Run on an already resolved SSH alias."""
    command = 'MINIBOX_LOCAL=1 PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH" '
    if activity.agent_requested():
        command += "MINIBOX_ACTOR=agent "
    if lima.active.get():
        args = ("lima", *(args[1:] if args[0] == "server" else args))
    depth = 2 if args[0] in ("server", "lima") else 1
    command += shlex.join(["minibox", *args[:depth], "--json", *args[depth:]])
    try:
        proc = subprocess.run(
            [*SSH, "--", alias, command],
            check=False,
            input=payload,
            capture_output=True,
            timeout=20 if args[0] == "ui" else 600,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("SSH timed out. Check remote status before retrying.") from exc
    if proc.returncode == 255:
        raise RuntimeError("SSH failed. Check the alias, trusted host key and key authentication.")
    try:
        result = json.loads(proc.stdout)
    except ValueError as exc:
        raise RuntimeError("Check the remote minibox version and noninteractive PATH.") from exc
    operation = args[depth - 1]
    if not proc.returncode and operation == "list":
        if isinstance(result, list) and all(isinstance(row, dict) for row in result):
            return result
        raise RuntimeError("Invalid remote inventory. Check the remote minibox version.")
    if not isinstance(result, dict) or not result:
        raise RuntimeError("Invalid remote response. Check the remote minibox version.")
    if proc.returncode == 1:
        if operation == "recovery" and result.get("status") == "incomplete":
            return result
        if operation == "monitor" and result.get("issues"):
            return result
        if operation == "checkup" and result.get("status") == "issues":
            return result
    if proc.returncode:
        raise RuntimeError(result.get("error", "Remote command failed."))
    return result
