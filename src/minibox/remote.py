"""Use an existing OpenSSH alias and the same CLI on the Mac."""

import base64
import json
import os
import re
import shlex
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from . import docker, lima, runtime, server
from .config import NAME, App, load, mount

LIMIT = 24 * 1024 * 1024
MAX_FILES = 2048


def target(name: str) -> Path:
    if not re.fullmatch(NAME, name):
        raise ValueError("Use a lowercase server name with letters, digits and hyphens.")
    return runtime.ROOT / "servers" / name


def add(name: str, alias: str) -> dict:
    folder = target(name)
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,252}", alias):
        raise ValueError("Use a host alias from your SSH configuration.")
    with runtime.lock():
        folder.mkdir(parents=True, mode=0o700, exist_ok=True)
        file = folder / "target.json"
        if file.exists() and json.loads(file.read_text())["alias"] != alias:
            raise ValueError("Server name already in use. Choose another name.")
        runtime.write(file, {"alias": alias})
    return {"name": name, "alias": alias}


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
        servers = sorted(
            file.parent.name
            for file in (runtime.ROOT / "servers").glob("*/target.json")
            if file.is_file() and re.fullmatch(NAME, file.parent.name)
        )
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


def call(name: str, *args: str, payload: bytes = b""):
    alias = ssh_alias(name)
    command = 'PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH" '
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
            timeout=600,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("SSH timed out. Check remote status before retrying.") from exc
    if proc.returncode == 255:
        raise RuntimeError("SSH failed. Check the alias, trusted host key and key authentication.")
    try:
        result = json.loads(proc.stdout)
    except ValueError as exc:
        raise RuntimeError("Check the remote minibox version and noninteractive PATH.") from exc
    if proc.returncode == 1:
        command = args[depth - 1]
        if command == "recovery" and result.get("status") == "incomplete":
            return result
        if command == "checkup" and result.get("status") == "issues":
            return result
    if proc.returncode:
        raise RuntimeError(result.get("error", "Remote command failed."))
    return result


def bundle(manifest: Path) -> bytes:
    app = load(manifest)
    files = {}
    if not app.image:
        root = mount(app, manifest, None)
        remaining = LIMIT
        for path in sorted(root.rglob("*")):
            if path.is_dir():
                continue
            if len(files) >= MAX_FILES or not path.is_file() or path.is_symlink():
                raise ValueError("Use at most 2048 regular files.")
            with path.open("rb") as stream:
                raw = stream.read(remaining + 1)
            remaining -= len(raw)
            if remaining < 0:
                raise ValueError("Remote sites must fit in 24 MiB.")
            files[path.relative_to(root).as_posix()] = base64.b64encode(raw).decode()
    data = json.dumps({"app": app.model_dump(), "files": files}).encode()
    if len(data) > 2 * LIMIT:
        raise ValueError("Remote bundle too large.")
    return data


def unpack(payload: bytes, folder: Path) -> Path:
    if len(payload) > 2 * LIMIT:
        raise ValueError("Remote bundle too large.")
    request = json.loads(payload)
    if not isinstance(request, dict) or set(request) != {"app", "files"}:
        raise ValueError("Invalid remote bundle.")
    app = App.model_validate(request["app"])
    files = request["files"]
    if not isinstance(files, dict) or len(files) > MAX_FILES or (app.image and files):
        raise ValueError("Invalid remote files.")
    manifest = folder / "minibox.yaml"
    manifest.write_text(app.model_dump_json())
    remaining = LIMIT
    for name, encoded in files.items():
        path = Path(name)
        if path.is_absolute() or not path.parts or any(p.startswith(".") for p in path.parts):
            raise ValueError("Invalid remote file path.")
        if not isinstance(encoded, str) or len(encoded) > 2 * LIMIT:
            raise ValueError("Invalid remote file content.")
        raw = base64.b64decode(encoded, validate=True)
        remaining -= len(raw)
        if remaining < 0:
            raise ValueError("Remote site too large.")
        dest = manifest.parent / "public" / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as stream:
            stream.write(raw)
    if not app.image:
        mount(app, manifest, None)
    return manifest


def receive(payload: bytes, **options) -> dict:
    with TemporaryDirectory() as tmp, runtime.lock():
        manifest = unpack(payload, Path(tmp))
        return runtime.deploy(manifest, remote=True, **options)


def acceptance_steps(access: str) -> dict:
    steps = {
        "headless": "Check the app with the display asleep.",
        "docker": "After a planned Docker restart, verify the app responds.",
        "reboot": "Use --begin-reboot before restarting, then check the app and record success.",
    }
    if access == "private":
        steps["private"] = "Open from an allowed tailnet device and verify denial off-tailnet."
    elif access == "protected":
        steps["signed-out"] = "In a fresh signed-out browser, verify the app is blocked."
        steps["authorized"] = "Sign in as an allowed viewer and verify the app loads."
    elif access == "public":
        steps["public"] = "Verify anonymous access from outside the home network."
    return steps


def acceptance_progress(row: dict, reset: bool = False) -> dict:
    file = runtime.project_dir(row) / "acceptance.json"
    if not reset and file.exists():
        previous = json.loads(file.read_text())
        if previous["project"] == row["project"]:
            return previous
    return {"project": row["project"], "passed": []}


def acceptance(
    name: str,
    passed: str | None,
    reset: bool,
    begin_reboot: bool = False,
    project: str | None = None,
) -> dict:
    docker.capacity()
    row = next((r for r in runtime.listing() if r["name"] == name), None)
    if not row:
        raise ValueError("No matching deployment.")
    if project is not None and row["project"] != project:
        raise RuntimeError("Deployment changed. Repeat the check on the current deployment.")
    runtime.check_engine(row)
    http = "untested"
    if row["status"] == "running" and row["access"] in ("local", "private"):
        docker.wait_local(row["local_port"])
        http = "passed"
    steps = acceptance_steps(row["access"])
    if (passed is not None and passed not in steps) or (
        (passed is not None or begin_reboot) and row["status"] != "running"
    ):
        raise ValueError("Choose a listed check on a running deployment.")
    with runtime.lock():
        if runtime.state(name)["project"] != row["project"]:
            raise RuntimeError("Deployment changed. Run server test again.")
        file = runtime.project_dir(row) / "acceptance.json"
        progress = acceptance_progress(row, reset)
        if begin_reboot or passed == "reboot":
            session = server.boot_session()
            if begin_reboot:
                progress["boot"] = session
                if "reboot" in progress["passed"]:
                    progress["passed"].remove("reboot")
            elif not progress.get("boot"):
                raise ValueError("Use --begin-reboot before restarting the Mac.")
            elif progress["boot"] == session:
                raise ValueError("The Mac has not restarted since --begin-reboot.")
            else:
                del progress["boot"]
        if passed is not None and passed not in progress["passed"]:
            progress["passed"].append(passed)
        if passed is not None or reset or begin_reboot:
            runtime.write(file, progress)
    progress["reboot_pending"] = progress.pop("boot", None) is not None
    return {**progress, "http": http, "steps": steps, "url": row["url"], "status": row["status"]}
