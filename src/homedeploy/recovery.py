"""Portable source bundles and explicit recovery of managed deployments."""

import json
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from . import docker, remote, runtime
from .config import load


def backup(manifest: Path, output: Path) -> dict:
    payload = remote.bundle(manifest)
    if output.resolve().is_relative_to((manifest.parent / "public").resolve()):
        raise ValueError("Keep backups outside public/.")
    with os.fdopen(os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as file:
        file.write(payload)
    return {"file": str(output), "bytes": len(payload), "name": json.loads(payload)["app"]["name"]}


def read_bundle(file: Path) -> bytes:
    with file.open("rb") as stream:
        return stream.read(2 * remote.LIMIT + 1)


def restore(file: Path, destination: Path) -> dict:
    payload = read_bundle(file)
    with TemporaryDirectory(dir=destination.parent) as tmp:
        manifest = remote.unpack(payload, Path(tmp))
        name = load(manifest).name
        if destination.exists() or destination.is_symlink():
            raise ValueError("Restore into a new directory.")
        Path(tmp).rename(destination)
    return {"name": name, "directory": str(destination)}


def rollback(name: str, file: Path, apply: bool, **options) -> dict:
    with TemporaryDirectory() as tmp, runtime.lock():
        manifest = remote.unpack(read_bundle(file), Path(tmp))
        if load(manifest).name != name:
            raise ValueError("Backup belongs to a different app.")
        plan = runtime.deploy(manifest, dry_run=True, rollback=True, **options)
        if not apply:
            return plan
        return runtime.deploy(manifest, dry_run=False, rollback=True, **options)


def cleanup(name: str, apply: bool) -> dict:
    with runtime.lock():
        folder = runtime.directory(name)
        pending = folder / "pending.json"
        if not pending.is_file():
            return {"name": name, "status": "nothing pending"}
        row = json.loads(pending.read_text())
        if row["name"] != name or not re.fullmatch(rf"hd-{name}-[0-9a-f]{{8}}", row["project"]):
            raise ValueError("Unexpected pending project.")
        runtime.project_dir(row)
        if (folder / "state.json").exists() and runtime.state(name)["project"] == row["project"]:
            raise ValueError("Refusing to remove the active project.")
        docker.capacity()
        runtime.check_engine(row)
        if apply:
            runtime.discard_pending(name)
        return {
            "name": name,
            "project": row["project"],
            "status": "removed" if apply else "planned",
        }
