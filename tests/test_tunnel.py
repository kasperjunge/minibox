import json
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from minibox import lima, remote, tunnel
from minibox.cli import app


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    row = {
        "name": "demo",
        "access": "local",
        "status": "running",
        "local_port": 8123,
        "url": "http://127.0.0.1:8123",
    }
    monkeypatch.setattr(remote, "ssh_alias", lambda name: "mini")
    monkeypatch.setattr(remote, "call", Mock(return_value=[row]))
    monkeypatch.setattr(subprocess, "Popen", Mock(side_effect=AssertionError))
    monkeypatch.setattr(subprocess, "run", Mock())
    monkeypatch.setattr(tunnel, "HTTPConnection", Mock(side_effect=AssertionError))
    return row


def invoke(*args, fail=False, headless=False):
    prefix = ["headless"] if headless else []
    result = CliRunner().invoke(
        app,
        [*prefix, "tunnel", "demo", "--server", "home", "--json", *args],
        catch_exceptions=False,
    )
    assert result.exit_code == int(fail), result.output
    return json.loads(result.stdout)


def test_preview():
    def inventory(*args):
        assert lima.active.get()
        return remote.call.return_value

    remote.call.side_effect = inventory
    assert invoke("--dry-run", "--open", headless=True)["status"] == "planned"
    subprocess.Popen.assert_not_called()


@pytest.mark.parametrize(
    "change",
    [
        {"name": "other"},
        {"access": "private"},
        {"access": "protected"},
        {"access": "public"},
        {"status": "degraded"},
        {"local_port": 22},
        {"url": "http://localhost:8123"},
    ],
)
def test_reject_unavailable_and_shared(setup, change):
    setup.update(change)
    assert invoke(fail=True)["error"]
    subprocess.Popen.assert_not_called()


@pytest.fixture
def master(monkeypatch):
    proc = Mock()
    proc.poll.return_value = None
    proc.wait.side_effect = [KeyboardInterrupt(), 0]
    subprocess.Popen.side_effect = None
    subprocess.Popen.return_value = proc
    monkeypatch.setattr(Path, "is_socket", lambda self: True)
    tunnel.HTTPConnection.side_effect = None
    tunnel.HTTPConnection.return_value.getresponse.return_value.status = 200
    return proc


def test_forward_and_interrupt(master, monkeypatch):
    browser = Mock()
    monkeypatch.setattr("webbrowser.open", browser)
    assert invoke("--open", "--port", "9090")["url"] == "http://127.0.0.1:9090"
    browser.assert_called_once_with("http://127.0.0.1:9090")
    cmd = subprocess.Popen.call_args.args[0]
    assert "-oClearAllForwardings=yes" in cmd and "-oStrictHostKeyChecking=yes" in cmd
    forward = subprocess.run.call_args.args[0]
    assert forward[forward.index("-L") + 1] == "127.0.0.1:9090:127.0.0.1:8123"
    assert not Path(cmd[cmd.index("-S") + 1]).parent.exists()
    master.terminate.assert_called_once()


@pytest.mark.parametrize("failure", ["bind", "http"])
def test_failed_tunnel_cleanup(master, failure):
    master.wait.side_effect = [subprocess.TimeoutExpired("ssh", 3), 0]
    if failure == "bind":
        subprocess.run.side_effect = subprocess.CalledProcessError(1, "ssh")
    else:
        tunnel.HTTPConnection.return_value.getresponse.return_value.status = 503
    assert invoke("--port", "9090", fail=True)["error"]
    master.terminate.assert_called_once()
    master.kill.assert_called_once()


def test_unexpected_disconnect_has_single_ready_record(master):
    master.wait.side_effect = None
    assert invoke("--port", "9090", fail=True)["status"] == "ready"
