import json
import plistlib
import threading
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from minibox import hosting, runtime, schedule, tailscale, ui
from minibox.cli import app


@pytest.fixture
def service(monkeypatch, tmp_path):
    monkeypatch.setattr(runtime, "ROOT", tmp_path / "state")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(hosting.sys, "platform", "darwin")
    monkeypatch.setattr(hosting.os, "getuid", lambda: 501)
    monkeypatch.setattr(hosting, "ready", Mock(return_value=True))
    monkeypatch.setattr(schedule, "launch", Mock(return_value=False))
    monkeypatch.setattr(tailscale, "_run", Mock(side_effect=AssertionError))
    return tmp_path / "Library/LaunchAgents" / f"{hosting.LABEL}.plist"


def test_local_lifecycle(service):
    run = CliRunner()
    assert "would install" in run.invoke(app, ["ui", "install", "--json"]).stdout
    assert not service.exists() and not hosting.settings().exists()
    assert run.invoke(app, ["ui", "install", "--apply"]).exit_code == 0
    config = hosting.load()
    assert not hosting.settings().stat().st_mode & 0o077
    assert plistlib.loads(service.read_bytes())["KeepAlive"]
    assert config["token"] not in service.read_text()
    schedule.launch.return_value = True
    result = run.invoke(app, ["ui", "status", "--json"])
    assert json.loads(result.stdout)["status"] == "running"
    assert config["token"] not in result.stdout
    assert config["token"] in run.invoke(app, ["ui", "url"]).stdout
    assert run.invoke(app, ["ui", "remove", "--dry-run"]).exit_code == 0
    assert service.exists()
    assert run.invoke(app, ["ui", "remove", "--apply"]).exit_code == 0
    assert not service.exists() and not hosting.settings().exists()
    assert schedule.launch.call_args.args[0] == "bootout"


@pytest.mark.parametrize(
    "args",
    [
        ["--share"],
        ["install", "--https-port", "8443"],
        ["install", "--logs"],
        ["remove", "--share"],
        ["install", "--dry-run", "--apply"],
        ["install", "--server", "home"],
    ],
)
def test_reject_ambiguous_access(service, args):
    assert CliRunner().invoke(app, ["ui", *args]).exit_code != 0
    schedule.launch.assert_not_called()


def test_repair_and_guard_route(service, monkeypatch):
    inspect = Mock(return_value=("https://example.invalid:8443", False))
    enable = Mock(side_effect=RuntimeError("offline"))
    disable = Mock(side_effect=RuntimeError("changed"))
    monkeypatch.setattr(tailscale, "inspect_route", inspect)
    monkeypatch.setattr(tailscale, "enable", enable)
    monkeypatch.setattr(tailscale, "disable", disable)
    hosting.manage("install", False, 8443)
    enable.assert_not_called()
    with pytest.raises(RuntimeError, match="offline"):
        hosting.manage("install", True, 8443)
    assert not inspect.call_args.kwargs["owned"]
    config = hosting.load()
    schedule.launch.return_value = True
    assert hosting.manage("status", False, None)["status"] == "route missing"
    enable.side_effect = None
    hosting.manage("install", True, 8443)
    enable.assert_called_with(8443, config["port"])
    assert inspect.call_args.kwargs["owned"]
    assert hosting.load() == config
    with pytest.raises(ValueError):
        hosting.manage("install", True, None)
    with pytest.raises(RuntimeError, match="changed"):
        hosting.manage("remove", True, None)
    assert service.exists() and hosting.load() == config
    disable.side_effect = None
    hosting.manage("remove", True, None)
    disable.assert_called_with(8443, config["port"])
    assert not service.exists()


def test_retry_bootstrap_and_refuse_modified_agent(service):
    schedule.launch.side_effect = [False, RuntimeError("failed")]
    with pytest.raises(RuntimeError):
        hosting.manage("install", True, None)
    config = hosting.load()
    schedule.launch.side_effect = None
    hosting.manage("install", True, None)
    assert hosting.load() == config
    service.write_text("changed")
    with pytest.raises(ValueError, match="modified"):
        hosting.manage("remove", True, None)
    assert service.read_text() == "changed"


def test_persistent_session():
    with ui.create_server(instance="test", external="https://example.invalid:8443") as http:
        thread = threading.Thread(target=http.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        try:
            assert hosting.ready({"port": http.server_port, "instance": "test"})
            assert not hosting.ready({"port": http.server_port, "instance": "other"})
            client = HTTPConnection(*http.server_address, timeout=2)
            headers = {"Host": "example.invalid:8443", "Origin": "https://example.invalid:8443"}
            client.request("GET", "/", headers=headers)
            assert client.getresponse().status == 404
            path = http.url.split(str(http.server_port), 1)[1]
            client.request("GET", path, headers=headers)
            assert b"Background service" in client.getresponse().read()
            headers["Origin"] = "https://example.invalid"
            client.request("GET", path, headers=headers)
            assert client.getresponse().status == 404
            client.close()
        finally:
            http.shutdown()
            thread.join()


def test_share_requires_apply_and_keeps_link_private(service, monkeypatch):
    inspect = Mock(return_value=("https://example.invalid:8451", False))
    enable = Mock()
    monkeypatch.setattr(tailscale, "inspect_route", inspect)
    monkeypatch.setattr(tailscale, "enable", enable)
    run = CliRunner()
    command = ["ui", "install", "--share", "--json"]
    preview = run.invoke(app, command)
    assert preview.exit_code == 0 and "8451" in preview.stdout
    assert not service.exists()
    enable.assert_not_called()
    installed = run.invoke(app, [*command, "--apply"])
    assert installed.exit_code == 0
    config = hosting.load()
    enable.assert_called_once_with(8451, config["port"])
    assert config["token"] not in installed.stdout
    schedule.launch.return_value = True
    inspect.return_value = ("https://example.invalid:8451", True)
    assert (
        run.invoke(app, ["ui", "url"]).stdout.strip() == f"{config['external']}/{config['token']}/"
    )
