"""Keep enough state on disk to safely stop an app without its source checkout."""

import fcntl
import json
import re
import shutil
import socket
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from . import activity, bundle, cloudflare, docker, lima, linked, tailscale
from .compose import CURL, render
from .config import NAME, App, load, mount


def state_root(home: Path) -> Path:
    """Keep the original paths for live mounts, even during a linked upgrade."""
    current = home / ".minibox"
    legacy = home / ".homedeploy"
    if legacy.is_dir() and (
        not current.exists() or (current.is_symlink() and current.samefile(legacy))
    ):
        return legacy
    return current


ROOT = state_root(Path.home())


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


def apps_dir() -> Path:
    return ROOT / ("lima-apps" if lima.active.get() else "apps")


def directory(name: str) -> Path:
    if not re.fullmatch(NAME, name):
        raise ValueError("Invalid app name.")
    return apps_dir() / name


def state(name: str) -> dict:
    file = directory(name) / "state.json"
    if not file.exists():
        raise ValueError(f"No deployment named {name}. Run 'minibox status'.")
    return json.loads(file.read_text())


def states() -> list[dict]:
    native = [state(p.parent.name) for p in sorted(apps_dir().glob("*/state.json"))]
    return native if lima.active.get() else native + linked.rows(ROOT)


def valid_project(name: str, project: object) -> bool:
    return isinstance(project, str) and bool(
        re.fullmatch(rf"hd-{re.escape(name)}-[a-f0-9]{{8}}", project)
    )


def project_dir(row: dict) -> Path:
    if not valid_project(row["name"], row.get("project")):
        raise ValueError("Invalid project ID.")
    return directory(row["name"]) / row["project"]


def compose(row: dict, *args: str) -> str:
    return docker.compose(project_dir(row), row["project"], *args)


def check_engine(row: dict):
    if row["engine"] != docker.engine_id():
        raise RuntimeError("Docker engine changed. Switch to the original Docker context first.")


def remove(row: dict, *, staged: bool):
    check_engine(row)
    if not staged and row["https_port"]:
        tailscale.disable(row["https_port"], row["local_port"])
    compose(row, "down", "--timeout", "5")
    (directory(row["name"]) / ("pending.json" if staged else "state.json")).unlink()
    shutil.rmtree(project_dir(row))


def discard_pending(name: str) -> bool:
    pending = directory(name) / "pending.json"
    if not pending.exists():
        return False
    remove(json.loads(pending.read_text()), staged=True)
    return True


def stop(name: str, *, dry_run: bool = False, expected_projects: str | None = None) -> dict:
    if (
        not lima.active.get()
        and re.fullmatch(NAME, name)
        and (ROOT / "compose" / f"{name}.json").exists()
    ):
        raise ValueError(
            "Compose owns this service. Use server compose NAME --remove to unlink only."
        )
    pending = directory(name) / "pending.json"
    staged = json.loads(pending.read_text()) if pending.exists() else None
    active = state(name) if staged is None or (directory(name) / "state.json").exists() else None
    rows = [row for row in (staged, active) if row is not None]
    for row in rows:
        if row.get("name") != name:
            raise ValueError("Deployment name does not match the saved state.")
        project_dir(row)
        check_engine(row)
    projects = [row["project"] for row in rows]
    if len(set(projects)) != len(projects):
        raise ValueError("Pending and active deployments have the same project ID.")
    if expected_projects is not None and expected_projects != ",".join(projects):
        raise RuntimeError("Deployment changed. Preview the stop again.")
    result = {"name": name, "domain": active["domain"] if active else None}
    if dry_run:
        return {
            **result,
            "status": "planned",
            "projects": projects,
            "engine": rows[0]["engine"],
            "serve_port": active["https_port"] if active else None,
        }
    if staged:
        remove(staged, staged=True)
    if active:
        remove(active, staged=False)
    activity.record(ROOT, "stopped" if active else "cleaned", name)
    return {**result, "status": "stopped"}


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def plan(
    manifest: Path,
    data: Path | None,
    capacity: int,
    *,
    remote: bool = False,
    rollback: bool = False,
    expected_app: App | None = None,
) -> tuple[App, Path | None, dict]:
    manifest = manifest.resolve(strict=True)
    app = load(manifest)
    if expected_app is not None and app != expected_app:
        raise ValueError("Manifest changed during watch preview. Save again to retry.")
    if lima.active.get() and app.access != "local":
        raise ValueError("Experimental Lima deployments require local access.")
    source = mount(app, manifest, data)
    if source and (source == ROOT or ROOT.is_relative_to(source) or source.is_relative_to(ROOT)):
        raise ValueError("Keep the minibox state directory out of app data.")
    row = {
        "name": app.name,
        "manifest": f"remote:{app.name}" if remote else str(manifest),
        "access": app.access,
        "domain": app.domain,
        "https_port": app.https_port,
        "budget_mb": app.budget,
        "local_port": 0,
    }
    if rollback:
        row["manifest"] = state(app.name)["manifest"]
    others = 0
    existing = None
    for other in states():
        if other["name"] == app.name:
            if "compose_service" in other:
                raise ValueError("Name reserved by a linked Compose service.")
            existing = other
            check_engine(other)
            if any(row[k] != other[k] for k in ("manifest", "access", "domain", "https_port")):
                raise ValueError(f"Source or access changed. Run 'minibox stop {app.name}' first.")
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


def receive(payload: bytes, *, expected_engine: str | None = None, **options) -> dict:
    with TemporaryDirectory() as tmp, lock():
        manifest = bundle.unpack(payload, Path(tmp))
        return deploy(manifest, remote=True, expected_engine=expected_engine, **options)


def deploy(
    manifest: Path,
    data: Path | None,
    publish: str | None,
    share: bool,
    dry_run: bool,
    protect: str | None = None,
    *,
    remote: bool = False,
    expected_engine: str | None = None,
    rollback: bool = False,
    expected_app: App | None = None,
) -> dict:
    app, source, row = plan(
        manifest,
        data,
        docker.capacity(),
        remote=remote,
        rollback=rollback,
        expected_app=expected_app,
    )
    folder = directory(app.name)
    tunnel = ROOT / "tunnels" / app.domain if app.domain else None
    model = render(app, source, row["local_port"], tunnel)
    if dry_run:
        if remote:
            row["engine"] = docker.engine_id()
        return {
            **row,
            "status": "planned",
            "url_provisional": app.access == "local" and not (folder / "state.json").exists(),
            "data": "public/"
            if (remote or rollback) and not app.image
            else str(source)
            if source
            else None,
            "image": app.image or "static",
        }
    required = {
        "local": (None, None, False, "no sharing flags"),
        "private": (None, None, True, "--share"),
        "protected": (None, app.domain, False, f"--protect {app.domain}"),
        "public": (app.domain, None, False, f"--publish {app.domain}"),
    }[app.access]
    if (publish, protect, share) != required[:3]:
        raise ValueError(f"This {app.access} deployment requires {required[3]}.")
    if remote:
        if not expected_engine:
            raise RuntimeError(
                "Update the Minibox client to verify the Docker engine before deployment."
            )
        row["engine"] = expected_engine
        if docker.engine_id() != expected_engine:
            raise RuntimeError(
                "Docker engine changed after preview. Check the destination and retry."
            )
    for image in {CURL, *(s["image"] for s in model["services"].values())}:
        docker.ensure_image(image)
    if remote:
        check_engine(row)
    else:
        row["engine"] = docker.engine_id()
    discard_pending(app.name)
    row["project"] = f"hd-{app.name}-{uuid4().hex[:8]}"
    work = project_dir(row)
    work.mkdir(mode=0o700, parents=True)
    pending = folder / "pending.json"
    current = folder / "state.json"
    try:
        # Only local preview follows edits. Shared static sites serve the checked snapshot.
        if not app.image and (remote or rollback or app.access != "local"):
            shutil.copytree(source, work / "public", symlinks=True)
            snapshot = mount(app, work / "minibox.yaml", None)
            model = render(app, snapshot, row["local_port"], tunnel)
        write(work / "compose.json", model)
        write(pending, row)
        compose(row, "up", "-d", "--pull", "never", "app")
        docker.probe(row["project"], app.port)
        if tunnel:
            cloudflare.prepare(tunnel, app.domain, app.port, app.team, app.audience)
        if current.exists():
            remove(state(app.name), staged=False)
        pending.replace(current)
        compose(row, "up", "-d", "--pull", "never", "--wait", "--wait-timeout", "45", "gateway")
        if tunnel:
            cloudflare.publish(tunnel, app.domain)
        else:
            docker.wait_local(row["local_port"])
            if app.https_port:
                tailscale.enable(app.https_port, row["local_port"])
    except (Exception, KeyboardInterrupt) as exc:
        activity.record(ROOT, "rollback_failed" if rollback else "deploy_failed", app.name)
        try:
            if pending.exists():
                discard_pending(app.name)
            elif current.exists() and state(app.name)["project"] == row["project"]:
                remove(row, staged=False)
            elif work.exists():
                shutil.rmtree(work)
        except (OSError, ValueError, RuntimeError) as cleanup:
            raise RuntimeError(
                f"{exc}. Cleanup failed: {cleanup}. Retry 'minibox stop {app.name}'."
            ) from exc
        raise
    activity.record(ROOT, "rollback" if rollback else "deployed", app.name)
    return {**row, "status": "running"}


def listing(stats: bool = False) -> list[dict]:
    services = docker.run(
        "ps",
        "--format",
        '{{.Label "com.docker.compose.project"}} {{.Label "com.docker.compose.service"}} {{.State}}',
    )
    live = set(services.splitlines())
    rows = states()
    usage = docker.memory() if stats else {}
    for row in rows:
        if "compose_service" in row:
            try:
                live_service = linked.resolve(row)
                row["status"] = "running"
                row["budget_mb"] = live_service["budget_mb"]
                row["used_mb"] = (
                    round(usage.get(live_service["container"], 0), 1) if stats else None
                )
            except (OSError, RuntimeError, ValueError):
                row.update(status="degraded", used_mb=None)
            continue
        ok = all(f"{row['project']} {service} running" in live for service in ("app", "gateway"))
        row["status"] = "running" if ok else "degraded"
        if stats:
            row["used_mb"] = round(
                sum(
                    value for name, value in usage.items() if name.startswith(row["project"] + "-")
                ),
                1,
            )
    return rows


def health(row: dict) -> str:
    """Check the local gateway or tunnel without contacting a shared URL."""
    if row["status"] != "running":
        return row["status"]
    try:
        if "compose_service" in row:
            linked.resolve(row)
            linked.probe(row)
            return "running"
        check_engine(row)
        if row["domain"]:
            result = compose(row, "ps", "--format", "{{.Health}}", "gateway")
            return "running" if result.strip() == "healthy" else "degraded"
        docker.wait_local(row["local_port"])
    except (RuntimeError, OSError):
        return "degraded"
    return "running"
