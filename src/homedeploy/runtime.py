"""Keep enough state on disk to safely stop an app without its source checkout."""

import fcntl
import json
import re
import socket
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from . import cloudflare, docker, tailscale
from .compose import CURL, render
from .config import NAME, App, load, mount

ROOT = Path.home() / ".homedeploy"


@contextmanager
def lock():
    ROOT.mkdir(mode=0o700, exist_ok=True)
    with (ROOT / "lock").open("a") as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        yield


def write(path: Path, value: dict):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=2) + "\n")
    tmp.replace(path)


def directory(name: str) -> Path:
    if not re.fullmatch(NAME, name):
        raise ValueError("Invalid app name.")
    return ROOT / "apps" / name


def state(name: str) -> dict:
    file = directory(name) / "state.json"
    if not file.exists():
        raise ValueError(f"No deployment named {name}. Run 'homedeploy list'.")
    return json.loads(file.read_text())


def states() -> list[dict]:
    return [state(p.parent.name) for p in sorted(ROOT.glob("apps/*/state.json"))]


def compose(row: dict, *args: str) -> str:
    return docker.compose(directory(row["name"]), row["project"], *args)


def stop(name: str) -> dict:
    row = state(name)
    if row["https_port"]:
        tailscale.disable(row["https_port"], row["local_port"])
    compose(row, "down", "--timeout", "5")
    for filename in ("state.json", "compose.json"):
        (directory(name) / filename).unlink(missing_ok=True)
    return {"name": name, "status": "stopped", "domain": row["domain"]}


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def plan(manifest: Path, data: Path | None, capacity: int) -> tuple[App, Path | None, dict]:
    manifest = manifest.resolve(strict=True)
    app = load(manifest)
    source = mount(app, manifest, data)
    if source and (source == ROOT or ROOT.is_relative_to(source) or source.is_relative_to(ROOT)):
        raise ValueError("Keep the homedeploy state directory out of app data.")
    row = {
        "name": app.name,
        "manifest": str(manifest),
        "access": app.access,
        "domain": app.domain,
        "https_port": app.https_port,
        "budget_mb": app.budget,
        "local_port": 0,
    }
    others = 0
    existing = None
    for other in states():
        if other["name"] == app.name:
            existing = other
            if any(row[k] != other[k] for k in ("manifest", "access", "domain", "https_port")):
                raise ValueError(
                    f"Source or access changed. Run 'homedeploy stop {app.name}' first."
                )
        else:
            others += other["budget_mb"]
            if app.domain and app.domain == other["domain"]:
                raise ValueError(f"{app.domain} already belongs to {other['name']}.")
    if others + app.budget > capacity:
        raise ValueError(
            f"Need {app.budget} MiB. Only {capacity - others} MiB left in the Docker budget."
        )
    if app.domain:
        row["url"] = f"https://{app.domain}"
    else:
        port = existing["local_port"] if existing else free_port()
        row["local_port"] = port
        row["url"] = (
            tailscale.check(app.https_port, port, owned=bool(existing))
            if app.https_port
            else f"http://127.0.0.1:{port}"
        )
    return app, source, row


def deploy(
    manifest: Path, data: Path | None, publish: str | None, share: bool, dry_run: bool
) -> dict:
    app, source, row = plan(manifest, data, docker.capacity())
    folder = directory(app.name)
    tunnel = ROOT / "tunnels" / app.domain if app.domain else None
    model = render(app, source, row["local_port"], tunnel)
    if dry_run:
        return {
            **row,
            "status": "planned",
            "data": str(source) if source else None,
            "image": app.image or "static",
        }
    if publish != app.domain or share != bool(app.https_port):
        flag = (
            f"--publish {app.domain}"
            if app.domain
            else "--share"
            if app.https_port
            else "no sharing flags"
        )
        raise ValueError(f"This {app.access} deployment requires {flag}.")
    for image in {CURL, *(s["image"] for s in model["services"].values())}:
        docker.ensure_image(image)
    if tunnel:
        cloudflare.prepare(tunnel, app.domain, app.port, app.team, app.audience)
    if (folder / "state.json").exists():
        stop(app.name)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    row["project"] = f"hd-{app.name}-{uuid4().hex[:8]}"
    write(folder / "compose.json", model)
    write(folder / "state.json", row)
    try:
        compose(row, "up", "-d", "--pull", "never", "app")
        docker.probe(row["project"], app.port)
        compose(row, "up", "-d", "--pull", "never", "--wait", "--wait-timeout", "45", "gateway")
        if tunnel:
            cloudflare.publish(tunnel, app.domain)
        else:
            docker.wait_local(row["local_port"])
            if app.https_port:
                tailscale.enable(app.https_port, row["local_port"])
    except (Exception, KeyboardInterrupt) as exc:
        try:
            stop(app.name)
        except (OSError, ValueError, RuntimeError) as cleanup:
            raise RuntimeError(
                f"{exc}. Cleanup failed: {cleanup}. Retry 'homedeploy stop {app.name}'."
            ) from exc
        raise
    return {**row, "status": "running"}


def listing() -> list[dict]:
    services = docker.run(
        "ps",
        "--format",
        '{{.Label "com.docker.compose.project"}} {{.Label "com.docker.compose.service"}} {{.State}}',
    )
    live = set(services.splitlines())
    rows = states()
    for row in rows:
        ok = all(f"{row['project']} {service} running" in live for service in ("app", "gateway"))
        row["status"] = "running" if ok else "degraded"
    return rows
