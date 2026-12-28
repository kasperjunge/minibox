import json
import plistlib
import threading
from pathlib import Path
from unittest.mock import Mock

from typer.testing import CliRunner

from minibox import hosting, launcher, runtime, ui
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


def test_reuse_foreground_dashboard(monkeypatch):
    opened = Mock(return_value=True)
    monkeypatch.setattr(launcher.webbrowser, "open", opened)
    destination = ui.Destination(None)
    path = launcher.session_path(destination)
    with launcher.session(destination, background=False) as http:
        assert not path.stat().st_mode & 0o077
        assert hosting.load(path)["token"] in http.url
        thread = threading.Thread(target=http.handle_request, daemon=True)
        thread.start()
        result = CliRunner().invoke(app, ["--local", "ui"], catch_exceptions=False)
        thread.join(2)
        assert result.exit_code == 0 and "Opened" in result.stdout
        assert http.url not in result.stdout
        opened.assert_called_once_with(http.url)
    assert not path.exists()


def test_background_dashboard_and_ssh_isolation(monkeypatch):
    opened = Mock(return_value=True)
    monkeypatch.setattr(launcher.webbrowser, "open", opened)
    monkeypatch.setattr(launcher.remote, "ssh_alias", lambda name: "example")
    monkeypatch.setattr(launcher.remote, "default_server", lambda: None)
    runtime.ROOT.mkdir()
    config = hosting.Settings(
        python="/python",
        port=8080,
        token="a" * 32,
        instance="b" * 32,
        external="https://example.invalid",
        https=443,
    )
    hosting.settings().write_text(config.model_dump_json())
    hosting.settings().chmod(0o600)
    monkeypatch.setattr(hosting, "ready", lambda config: True)
    launcher.launch()
    opened.assert_called_once_with("http://127.0.0.1:8080/" + config.token + "/")
    assert not launcher.reuse(ui.Destination("mini"))
    monkeypatch.setattr(launcher.remote, "default_server", lambda: "mini")
    monkeypatch.setattr(launcher, "IDLE", 0)
    launcher.launch()
    assert config.token not in opened.call_args.args[0]
    assert not launcher.session_path(ui.Destination("mini")).exists()
    assert hosting.settings().exists()


def test_stale_session_replaced_without_opening_old_url(monkeypatch):
    opened = Mock(return_value=True)
    monkeypatch.setattr(launcher.webbrowser, "open", opened)
    monkeypatch.setattr(hosting, "ready", lambda config: False)
    destination = ui.Destination(None)
    path = launcher.session_path(destination)
    runtime.ROOT.mkdir()
    path.write_text(
        hosting.Settings(
            python="/python",
            port=8080,
            token="a" * 32,
            instance="b" * 32,
            external=None,
            https=None,
        ).model_dump_json()
    )
    path.chmod(0o600)
    with launcher.session(destination, background=True) as http:
        assert "a" * 32 not in http.url
        opened.assert_not_called()
    assert not path.exists()
