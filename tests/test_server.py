import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from homedeploy import docker, runtime, server
from homedeploy.cli import app

runner = CliRunner()
AC = "Battery Power:\n sleep 5\nAC Power:\n displaysleep 4\n sleep 20\n autorestart 0"
READY = "AC Power:\n sleep 0\n autorestart 1"


@pytest.fixture(autouse=True)
def host(monkeypatch, tmp_path):
    monkeypatch.setattr(server.sys, "platform", "darwin")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(runtime, "ROOT", tmp_path)
    monkeypatch.setattr(server.shutil, "which", lambda tool: None)
    monkeypatch.setattr(docker, "capacity", Mock(return_value=1024))
    monkeypatch.setattr(runtime, "listing", Mock(return_value=[]))
    monkeypatch.setattr(server, "read", lambda *args: AC if args[0] == server.PMSET else "")
    monkeypatch.setattr(server.subprocess, "run", Mock(side_effect=AssertionError))


def cli(*args, fail=False):
    result = runner.invoke(app, ["server", *args, "--json"], catch_exceptions=False)
    assert result.exit_code == int(fail), result.output
    return json.loads(result.stdout)


def test_preview_and_decline():
    changes = cli("doctor")["changes"]
    assert cli("setup")["changes"] == changes
    assert set(changes) == {"sleep", "autorestart"}
    assert changes["sleep"]["before"] == 20
    assert changes["sleep"]["undo"].endswith("-c sleep 20")
    assert cli("setup", "--personal", "--apply")["changes"] == {}
    assert "error" in cli("setup", "--apply", "--dry-run", fail=True)
    for args in ([], ["--dry-run"]):
        result = runner.invoke(app, ["server", "setup", *args], input="n\n")
        assert result.exit_code == 0
        assert ("Apply these" in result.output) == (not args)
    server.subprocess.run.assert_not_called()


def test_apply_verify_and_repeat(monkeypatch):
    def apply(args, **kwargs):
        assert args[1:] == ["-n", server.PMSET, "-c", "sleep", "0", "autorestart", "1"]
        monkeypatch.setattr(server, "read", lambda *args: READY if args[0] == server.PMSET else "")

    server.subprocess.run.side_effect = apply
    result = cli("setup", "--apply")
    assert result["status"] == "verified"
    assert result["observed"] == {"sleep": 0, "autorestart": 1}
    assert cli("setup", "--apply")["status"] == "no_changes"
    server.subprocess.run.assert_called_once()


def test_stale_preview(monkeypatch):
    monkeypatch.setattr(server, "power", Mock(side_effect=[{"sleep": 10}, {"sleep": 5}]))
    assert "changed" in cli("setup", "--apply", fail=True)["error"]
    server.subprocess.run.assert_not_called()


@pytest.mark.parametrize("failure", [OSError(), None])
def test_partial_failure(monkeypatch, failure):
    initial = {"sleep": 20, "autorestart": 0}
    partial = {"sleep": 0, "autorestart": 0}
    monkeypatch.setattr(server, "power", Mock(side_effect=[initial, initial, partial]))
    server.subprocess.run.side_effect = failure
    result = cli("setup", "--apply", fail=True)
    assert result["observed"] == partial
    assert result["error"]
    assert result["changes"]["sleep"]["before"] == 20


def test_missing_tools(monkeypatch):
    docker.capacity.side_effect = RuntimeError("offline")
    monkeypatch.setattr(
        runtime, "states", lambda: [{"name": "app", "budget_mb": 64, "access": "local"}]
    )
    monkeypatch.setattr(server, "read", lambda *args: "Battery Power:\n sleep 5")
    report = cli("setup", "--apply")
    assert report["changes"] == {}
    assert report["checks"]["sleep"]["status"] == "unknown"
    assert report["docker_error"] == "offline"
    assert report["apps"][0]["status"] == "unknown"
    assert report["limits_mb"] == 64
    runtime.listing.assert_not_called()


def test_startup_and_status(tmp_path, monkeypatch):
    settings = tmp_path / "Library/Group Containers/group.com.docker/settings-store.json"
    settings.parent.mkdir(parents=True)
    settings.write_text('{"AutoStart":true}')
    monkeypatch.setattr(server, "read", lambda *args: "FileVault is On.")
    checks = cli("doctor")["checks"]
    assert checks["filevault"]["value"] is True
    assert checks["docker_at_login"]["status"] == "ok"
    assert checks["reboot"]["status"] == "manual"
    settings.write_text("invalid")
    assert server.startup() is None
    runtime.listing.return_value = [
        {"name": "app", "budget_mb": 128, "used_mb": 42, "status": "running"}
    ]
    assert cli("status")["apps"][0]["used_mb"] == 42
    runtime.listing.assert_called_with(True)


def test_audit(monkeypatch, tmp_path):
    monkeypatch.setattr(
        server, "read", Mock(side_effect=["Firewall is enabled.", "Remote Login: Off"])
    )
    tmp_path.chmod(0o755)
    result = cli("audit")
    assert result["firewall"] == "enabled"
    assert result["remote_login"] == "disabled"
    assert result["permission_warnings"] == 1
    assert tmp_path.stat().st_mode & 0o777 == 0o755
