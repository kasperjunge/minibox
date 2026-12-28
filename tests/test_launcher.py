import json
import plistlib
from pathlib import Path

from typer.testing import CliRunner

from minibox import launcher
from minibox.cli import app


def test_bundle_lifecycle(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher.sys, "platform", "darwin")
    monkeypatch.setattr(launcher.os, "getuid", lambda: 501)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(launcher, "build_icon", lambda _, output: output.write_bytes(b"icon"))
    runner = CliRunner()

    def run(*args):
        return runner.invoke(app, ["app", *args, "--json"], catch_exceptions=False)

    bundle = tmp_path / "Applications/Minibox.app"
    assert json.loads(run("install").stdout)["status"] == "would install"
    assert not bundle.exists()
    assert run("install", "--dry-run", "--apply").exit_code == 1
    assert run("install", "--apply").exit_code == 0
    assert json.loads(run("status").stdout)["status"] == "installed"
    assert run("install", "--apply").exit_code == 0
    info = plistlib.loads((bundle / "Contents/Info.plist").read_bytes())
    script = bundle / "Contents/MacOS" / info["CFBundleExecutable"]
    assert script.stat().st_mode & 0o100
    assert "minibox.launcher" in script.read_text() and "http" not in script.read_text()
    assert run("remove", "--dry-run").exit_code == 0 and bundle.exists()
    extra = bundle / "personal"
    extra.touch()
    assert run("remove", "--apply").exit_code == 1 and extra.exists()
    extra.unlink()
    assert run("remove", "--apply").exit_code == 0 and not bundle.exists()
    bundle.mkdir()
    assert run("install", "--apply").exit_code == 1


def test_remove_refuses_symlinked_launcher(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher.sys, "platform", "darwin")
    monkeypatch.setattr(launcher.os, "getuid", lambda: 501)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    bundle = tmp_path / "Applications/Minibox.app"
    bundle.parent.mkdir()
    bundle.symlink_to(tmp_path / "missing")
    result = CliRunner().invoke(app, ["app", "remove", "--apply", "--json"])
    assert result.exit_code == 1 and "differs" in result.stdout
    assert bundle.is_symlink()
