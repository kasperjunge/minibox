"""Debounce local edits without holding the deployment lock between saves."""

import time
from pathlib import Path

from . import runtime
from .config import App, load


def signature(manifest: Path, static: bool) -> dict:
    public = manifest.parent / "public"
    paths = [manifest]
    if static:
        paths.append(public)
        if not public.is_symlink() and public.is_dir():
            paths.extend(public.rglob("*"))
    result = {}
    for path in paths:
        try:
            stat = path.lstat()
        except FileNotFoundError:
            continue  # Editors can replace a file while we scan.
        result[path] = (stat.st_ino, stat.st_mtime_ns, stat.st_size)
    return result


def changes(manifest: Path, app: App):
    """Include the initial deployment and wait for two matching samples after edits."""
    previous = signature(manifest, not app.image)
    yield
    candidate = None
    while True:
        time.sleep(0.5)
        current = signature(manifest, not app.image)
        if current == candidate and current != previous:
            previous = current
            yield
        candidate = current


def deploy(manifest: Path, data: Path | None, original: App, dry_run: bool) -> dict:
    if manifest.is_symlink():
        raise ValueError("Watch a regular manifest file.")
    app = load(manifest)
    if app.access != "local":
        raise ValueError("Watch requires local access. Use minibox deploy for sharing.")
    if app.name != original.name or bool(app.image) != bool(original.image):
        raise ValueError("Restart watch to change the app name or switch between static and image.")
    plan = runtime.deploy(manifest, data, None, False, True, expected_app=app)
    if dry_run:
        return plan
    return runtime.deploy(manifest, data, None, False, False, expected_app=app)
