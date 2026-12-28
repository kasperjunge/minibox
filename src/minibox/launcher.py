"""Per-user macOS launcher. Resolve the dashboard at launch, never in the bundle."""

import os
import plistlib
import shlex
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from .targets import Destination

BUNDLE = "org.minibox.launcher"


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


def installed(app: Path, files: dict[str, bytes]) -> bool:
    """Only manage bundles with exactly our layout and launcher script."""
    if not app.exists() and not app.is_symlink():
        return False

    error = "Existing Minibox.app differs. Review it in Finder before continuing."
    if app.is_symlink() or not app.is_dir():
        raise ValueError(error)
    contents = app / "Contents"
    expected_files = {contents / name for name in (*files, "Resources/Mochi.icns")}
    expected_dirs = {contents, contents / "MacOS", contents / "Resources"}
    actual = set(app.rglob("*"))
    if actual != expected_files | expected_dirs or any(path.is_symlink() for path in actual):
        raise ValueError(error)
    if not all(path.is_file() for path in expected_files):
        raise ValueError(error)
    if any((contents / name).read_bytes() != data for name, data in files.items()):
        raise ValueError(error)
    return True


def install(app: Path, files: dict[str, bytes]):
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


def remove(app: Path, files: dict[str, bytes]):
    contents = app / "Contents"
    for name in (*files, "Resources/Mochi.icns"):
        (contents / name).unlink()
    for folder in (contents / "Resources", contents / "MacOS", contents, app):
        folder.rmdir()


def manage(action: str, apply: bool) -> dict:
    if sys.platform != "darwin" or os.getuid() == 0:
        raise ValueError("Run as the signed-in Mac user.")
    app = Path.home() / "Applications/Minibox.app"
    files = bundle_files()
    present = installed(app, files)
    status = "installed" if present else "absent"
    if action == "install" and not present:
        if apply:
            install(app, files)
        status = "installed" if apply else "would install"
    elif action == "remove" and present:
        if apply:
            remove(app, files)
        status = "removed" if apply else "would remove"
    return {"status": status, "path": str(app)}


def launch():
    from . import dashboard_sessions, remote

    dashboard_sessions.launch(Destination(remote.default_server()))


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
