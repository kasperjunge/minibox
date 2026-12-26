"""Bounded source transfers shared by deployments and backups."""

import base64
import json
from pathlib import Path
from typing import BinaryIO, NamedTuple

from .config import App, load, mount

LIMIT = 24 * 1024 * 1024
MAX_FILES = 2048


class Bundle(NamedTuple):
    name: str
    payload: bytes


def read(stream: BinaryIO) -> bytes:
    return stream.read(2 * LIMIT + 1)


def pack(manifest: Path) -> Bundle:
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
    return Bundle(app.name, data)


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
