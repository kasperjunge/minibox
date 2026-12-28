import threading
from unittest.mock import Mock

from typer.testing import CliRunner

from minibox import dashboard_sessions as sessions
from minibox import hosting, launcher, remote, runtime, ui
from minibox.cli import app


def test_reuse_foreground_dashboard(monkeypatch):
    opened = Mock(return_value=True)
    monkeypatch.setattr(sessions.webbrowser, "open", opened)
    destination = ui.Destination(None)
    path = sessions.session_path(destination)
    with sessions.dashboard_session(destination, background=False) as http:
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
    monkeypatch.setattr(sessions.webbrowser, "open", opened)
    monkeypatch.setattr(remote, "ssh_alias", lambda name: "example")
    monkeypatch.setattr(remote, "default_server", lambda: None)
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
    assert not sessions.running_url(ui.Destination("mini"))
    monkeypatch.setattr(remote, "default_server", lambda: "mini")
    monkeypatch.setattr(sessions, "IDLE", 0)
    launcher.launch()
    assert config.token not in opened.call_args.args[0]
    assert not sessions.session_path(ui.Destination("mini")).exists()
    assert hosting.settings().exists()


def test_stale_session_replaced_without_opening_old_url(monkeypatch):
    opened = Mock(return_value=True)
    monkeypatch.setattr(sessions.webbrowser, "open", opened)
    monkeypatch.setattr(hosting, "ready", lambda config: False)
    destination = ui.Destination(None)
    path = sessions.session_path(destination)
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
    with sessions.dashboard_session(destination, background=True) as http:
        assert "a" * 32 not in http.url
        opened.assert_not_called()
    assert not path.exists()


def test_reopening_dashboard_does_not_block_other_minibox_operations(monkeypatch):
    import fcntl

    runtime.ROOT.mkdir()
    config = hosting.Settings(
        python="/python", port=8080, token="a" * 32, instance="b" * 32, external=None, https=None
    )
    hosting.settings().write_text(config.model_dump_json())
    hosting.settings().chmod(0o600)
    monkeypatch.setattr(hosting, "ready", lambda config: True)

    def open_browser(url):
        with (runtime.ROOT / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True

    monkeypatch.setattr(sessions.webbrowser, "open", open_browser)
    result = CliRunner().invoke(app, ["--local", "ui"])
    assert result.exit_code == 0, result.output


def test_closing_an_old_dashboard_preserves_the_replacement():
    destination = ui.Destination(None)
    path = sessions.session_path(destination)
    with sessions.dashboard_session(destination, background=True):
        replacement = hosting.Settings(**hosting.load(path)).model_copy(
            update={"instance": "f" * 32}
        )
        path.write_text(replacement.model_dump_json())
    assert hosting.load(path) == replacement.model_dump()
