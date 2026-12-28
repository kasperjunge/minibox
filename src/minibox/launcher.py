"""Per-user macOS launcher. Resolve the dashboard at launch, never in the bundle."""

import hashlib
import os
import plistlib
import secrets
import shlex
import subprocess
import sys
import time
import webbrowser
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from . import hosting, remote, runtime, ui
from .targets import Destination

BUNDLE = "org.minibox.launcher"
IDLE = 300


def bundle_files() -> dict[str, bytes]:
    info = {
        "CFBundleIdentifier": BUNDLE,
        "CFBundleName": "Minibox",
        "CFBundleExecutable": "Minibox",
        "CFBundleIconFile": "Mochi.icns",
        "CFBundlePackageType": "APPL",
        "CFBundleVersion": "1",
        "LSUIElement": True,
    }
    script = f"""#!/bin/sh
export PATH="$HOME/.docker/bin:$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
cd "$HOME" || exit 1
{shlex.quote(sys.executable)} -I -m minibox.launcher || /usr/bin/osascript -e 'display alert "Minibox could not open" message "Run minibox ui in Terminal to check your setup. If Minibox moved, reinstall the launcher."'
"""
    return {"Info.plist": plistlib.dumps(info), "MacOS/Minibox": script.encode()}


def build_icon(folder: Path, output: Path):
    icons = folder / "Mochi.iconset"
    icons.mkdir()
    source = Path(__file__).parent / "web/mochi.png"
    for size in (16, 32, 128, 256, 512):
        for scale in (1, 2):
            pixels = str(size * scale)
            name = f"icon_{size}x{size}{'@2x' if scale == 2 else ''}.png"
            subprocess.run(
                ["/usr/bin/sips", "-z", pixels, pixels, source, "--out", icons / name],
                stdout=subprocess.DEVNULL,
                check=True,
            )
    subprocess.run(["/usr/bin/iconutil", "-c", "icns", icons, "-o", output], check=True)


def manage(action: str, apply: bool) -> dict:
    if sys.platform != "darwin" or os.getuid() == 0:
        raise ValueError("Run as the signed-in Mac user.")
    app = Path.home() / "Applications/Minibox.app"
    contents = app / "Contents"
    files = bundle_files()
    paths = [*files, "Resources/Mochi.icns"]
    if app.is_symlink() or (
        app.exists()
        and (
            not app.is_dir()
            or any(p.is_symlink() for p in app.rglob("*"))
            or {p.relative_to(contents).as_posix() for p in contents.rglob("*")}
            != {*paths, "MacOS", "Resources"}
            or any(p != contents for p in app.iterdir())
            or any(not (contents / name).is_file() for name in paths)
            or (contents / "Info.plist").read_bytes() != files["Info.plist"]
            or (contents / "MacOS/Minibox").read_bytes() != files["MacOS/Minibox"]
        )
    ):
        raise ValueError("Existing Minibox.app differs. Review it in Finder before continuing.")
    status = "installed" if app.exists() else "absent"
    if action == "install" and not app.exists():
        status = "would install"
        if apply:
            app.parent.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(dir=app.parent) as tmp:
                stage = Path(tmp) / app.name
                for name, data in files.items():
                    path = stage / "Contents" / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
                (stage / "Contents/MacOS/Minibox").chmod(0o755)
                resources = stage / "Contents/Resources"
                resources.mkdir()
                try:
                    build_icon(Path(tmp), resources / "Mochi.icns")
                except subprocess.CalledProcessError:
                    raise RuntimeError("Could not build the Mochi app icon.") from None
                stage.rename(app)
            status = "installed"
    elif action == "remove" and app.exists():
        status = "would remove"
        if apply:
            for name in paths:
                (contents / name).unlink()
            for folder in (contents / "Resources", contents / "MacOS", contents, app):
                folder.rmdir()
            status = "removed"
    return {"status": status, "path": str(app)}


def session_path(destination: Destination) -> Path:
    key = repr((destination.name, destination.alias)).encode()
    return runtime.ROOT / ("ui-" + hashlib.sha256(key).hexdigest() + ".json")


def reuse(destination: Destination) -> bool:
    paths = [session_path(destination)]
    if not destination.name:
        paths.insert(0, hosting.settings())
    for path in paths:
        try:
            config = hosting.load(path)
        except FileNotFoundError:
            continue
        if hosting.ready(config):
            url = f"http://127.0.0.1:{config['port']}/{config['token']}/"
            if not webbrowser.open(url):
                raise RuntimeError("Browser unavailable. Try minibox ui --no-open.")
            return True
    return False


@contextmanager
def session(destination: Destination, *, background: bool):
    path = session_path(destination)
    token = secrets.token_urlsafe(24)
    instance = secrets.token_hex(16)
    with runtime.lock():
        reused = reuse(destination)
        if not reused:
            # Remove only a validated, inactive session left by an interrupted process.
            path.unlink(missing_ok=True)
            http = ui.create_server(
                destination=destination, token=token, instance=instance, background=background
            )
            try:
                config = hosting.Settings(
                    python=sys.executable,
                    port=http.server_port,
                    token=token,
                    instance=instance,
                    https=None,
                    external=None,
                )
                with os.fdopen(
                    os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w"
                ) as stream:
                    stream.write(config.model_dump_json())
            except Exception:
                http.server_close()
                raise
    if reused:
        yield None
        return
    with http:
        try:
            yield http
        finally:
            with runtime.lock():
                if path.exists() and hosting.load(path)["instance"] == instance:
                    path.unlink()


def launch():
    with session(Destination(remote.default_server()), background=True) as http:
        if http is None:
            return
        if not webbrowser.open(http.url):
            raise RuntimeError("Browser unavailable.")
        http.timeout = 5
        while time.monotonic() - http.last_visit < IDLE:
            http.handle_request()


if __name__ == "__main__":
    if "--session" in sys.argv:
        try:
            launch()
        except (ValueError, RuntimeError, OSError):
            subprocess.run(
                [
                    "/usr/bin/osascript",
                    "-e",
                    'display alert "Minibox could not open" message "Run minibox ui in Terminal to check your setup."',
                ],
                check=False,
            )
    else:
        # Release Finder immediately so another click can reopen the same session.
        subprocess.Popen(
            [sys.executable, "-I", "-m", "minibox.launcher", "--session"],
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
