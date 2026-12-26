import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from minibox import docker, runtime, server
from minibox.cli import app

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


def test_setup_previews_without_prompting():
    changes = cli("doctor")["changes"]
    assert cli("setup")["changes"] == changes
    assert set(changes) == {"sleep", "autorestart"}
    assert changes["sleep"]["before"] == 20
    assert changes["sleep"]["undo"].endswith("-c sleep 20")
    assert cli("setup", "--personal", "--apply")["changes"] == {}
    assert "error" in cli("setup", "--apply", "--dry-run", fail=True)
    for args in ([], ["--dry-run"]):
        result = runner.invoke(app, ["server", "setup", *args], input="2\ny\n")
        assert result.exit_code == 0
        assert "Apply these" not in result.output and "Undo with" in result.output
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
        {"name": "app", "access": "local", "budget_mb": 128, "used_mb": 42, "status": "running"}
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


@pytest.fixture
def agent(monkeypatch):
    from minibox import schedule

    monkeypatch.setattr(schedule.os, "getuid", lambda: 501)
    monkeypatch.setattr(schedule, "launch", Mock(return_value=False))
    return schedule


def test_schedule_lifecycle(agent, tmp_path, monkeypatch):
    import plistlib

    args = ("schedule", "install", "--require", "demo", "--no-public")
    assert cli(*args, "--dry-run") == cli(*args)
    assert cli(*args)["status"] == "would install"
    assert not agent.settings().exists()
    assert cli(*args, "--apply")["status"] == "installed"
    file = next(tmp_path.rglob("*.plist"))
    job = plistlib.loads(file.read_bytes())
    assert job["StartInterval"] == 300
    assert job["ProgramArguments"][-1] == "minibox.schedule"
    agent.launch.return_value = True
    assert cli(*args, "--apply")["status"] == "already loaded"
    assert cli("schedule")["stale"]
    assert "Remove" in cli("schedule", "install", "--apply", fail=True)["error"]
    monitor = Mock(return_value={"issues": []})
    monkeypatch.setattr(agent.maintenance, "monitor", monitor)
    assert agent.sample() == 0
    monitor.assert_called_once_with(5, True, False, ["demo"])
    assert not cli("schedule")["stale"]
    assert cli("schedule", "remove")["status"] == "would remove"
    assert file.exists()
    assert cli("schedule", "remove", "--apply")["status"] == "removed"
    assert not file.exists() and not agent.settings().exists()


def test_schedule_conflict_and_failed_install(agent, tmp_path):
    agent.launch.side_effect = [False, RuntimeError("bootstrap failed"), False]
    args = ("schedule", "install", "--apply")
    assert "bootstrap" in cli(*args, fail=True)["error"]
    assert not agent.settings().exists()
    assert not list(tmp_path.rglob("*.plist"))
    agent.launch.side_effect = None
    cli(*args)
    file = next(tmp_path.rglob("*.plist"))
    file.write_text("changed")
    assert "modified" in cli("schedule", "remove", "--apply", fail=True)["error"]
    assert file.read_text() == "changed"


def test_schedule_heartbeat(agent, monkeypatch, tmp_path):
    monkeypatch.setattr(agent.os, "getuid", lambda: tmp_path.stat().st_uid or 501)
    file = tmp_path / "heartbeat-url"
    file.write_text("https://example.invalid/check")
    file.chmod(0o644)
    args = ("schedule", "install", "--apply", "--heartbeat")
    assert "private" in cli(*args, fail=True)["error"]
    monkeypatch.setattr(agent, "heartbeat_url", lambda: file.read_text())
    cli(*args)
    assert "example.invalid" not in agent.settings().read_text()
    assert b"example.invalid" not in next(tmp_path.rglob("*.plist")).read_bytes()
    ping = Mock()
    monkeypatch.setattr(agent.maintenance, "ping", ping)
    monkeypatch.setattr(
        agent.maintenance, "monitor", Mock(side_effect=[{"issues": ["offline"]}, {"issues": []}])
    )
    assert agent.sample() == 1
    ping.assert_not_called()
    assert agent.sample() == 0
    ping.assert_called_once_with(file.read_text())


@pytest.mark.parametrize(
    "version,arm,ssh,expected",
    [
        ("26.0", "1", "enabled", "ssh_possible"),
        ("26.0", "1", "unknown", "unknown"),
        ("27", "1", "disabled", "local_unlock"),
        ("26", "0", "enabled", "local_unlock"),
        ("15", "1", "enabled", "local_unlock"),
        ("", "", "enabled", "unknown"),
    ],
)
def test_unlock_route(monkeypatch, version, arm, ssh, expected):
    from minibox import reboot

    monkeypatch.setattr(server, "read", Mock(side_effect=[version, arm]))
    assert reboot.unlock_route(False, ssh) == "filevault_off"
    assert reboot.unlock_route(None, ssh) == "unknown"
    assert reboot.unlock_route(True, ssh) == expected


def test_personal_setup_and_conflict():
    result = runner.invoke(app, ["server", "setup", "--personal"])
    assert result.exit_code == 0
    assert "Profile: personal" in result.output
    assert "Apply these" not in result.output
    assert cli("setup", "--dedicated")["profile"] == "dedicated"
    assert "personal" in cli("setup", "--personal", "--before-login", fail=True)["error"]
    server.subprocess.run.assert_not_called()


def test_before_login_missing_tools(monkeypatch):
    from minibox import lima

    monkeypatch.setattr(lima, "registration", lambda: "absent")
    power = Mock()
    monkeypatch.setattr(server, "apply", power)
    args = ("setup", "--before-login")
    preview = cli(*args, "--dry-run")
    assert preview["status"] == "blocked"
    assert preview["before_login"]["steps"] == ["create", "enable"]
    assert cli(*args, "--apply", fail=True)["status"] == "blocked"
    power.assert_not_called()
    server.subprocess.run.assert_not_called()
    assert not lima.active.get()


def test_guided_headless_setup(monkeypatch):
    from minibox import lima

    state = {
        "installed": True,
        "configured": False,
        "socket_present": False,
        "boot": "absent",
        "boot_supported": True,
    }
    monkeypatch.setattr(lima, "inspect", lambda: state.copy())
    monkeypatch.setattr(server.shutil, "which", lambda binary: binary)
    monkeypatch.setattr(
        server, "read", lambda *args: READY if args[0] == server.PMSET else "available"
    )
    monkeypatch.setattr(lima, "setup", Mock())
    result = runner.invoke(app, ["server", "setup", "--before-login"])
    assert result.exit_code == 0
    lima.setup.assert_not_called()
    args = ("setup", "--before-login", "--apply")
    lima.setup.side_effect = [None, RuntimeError("registration failed")]
    report = cli(*args, fail=True)
    assert report["before_login"]["completed"] == ["create"]
    assert "registration failed" in report["error"]
    state.update(configured=True, socket_present=True)
    lima.setup.side_effect = None
    report = cli(*args)
    assert report["before_login"]["completed"] == ["enable"]
    assert report["deploy_command"] == "minibox headless deploy"
    state.update(boot="registered")
    assert cli(*args)["status"] == "no_changes"
    assert lima.setup.call_count == 3
    assert not lima.active.get()


@pytest.mark.parametrize("only", ["sleep", "autorestart"])
def test_scoped_power_setup(only, monkeypatch):
    args = ("setup", "--dedicated", "--only", only)
    preview = cli(*args, "--dry-run")
    assert list(preview["changes"]) == [only]
    server.subprocess.run.assert_not_called()
    target = preview["changes"][only]["after"]

    def apply(command, **kwargs):
        assert command[1:] == ["-n", server.PMSET, "-c", only, str(target)]
        monkeypatch.setattr(server, "power", lambda: {"sleep": 20, "autorestart": 0, only: target})

    server.subprocess.run.side_effect = apply
    assert cli(*args, "--apply")["observed"] == {only: target}
    assert cli(*args, "--apply")["status"] == "no_changes"
    server.subprocess.run.assert_called_once()


def test_scoped_setup_rejects_unknown_or_incompatible_profiles(monkeypatch):
    monkeypatch.setattr(server, "power", dict)
    for flags in ([], ["--personal"], ["--dedicated", "--before-login"], ["--dedicated"]):
        assert "error" in cli("setup", *flags, "--only", "sleep", "--apply", fail=True)
    server.subprocess.run.assert_not_called()


def test_setup_power_preview_scope_and_undo(monkeypatch):
    def power(*args, fail=False):
        result = runner.invoke(app, ["setup", "power", *args, "--json"], catch_exceptions=False)
        assert result.exit_code == int(fail), result.output
        return json.loads(result.stdout)

    preview = power("--only", "sleep")
    assert list(preview["changes"]) == ["sleep"]
    assert preview["changes"]["sleep"]["undo"].endswith("-c sleep 20")
    for args in (
        ["--apply"],
        ["--only", "sleep", "--server", "home", "--apply"],
        ["--only", "sleep", "--apply", "--dry-run"],
    ):
        assert "error" in power(*args, fail=True)
    server.subprocess.run.assert_not_called()
    monkeypatch.setattr(
        server, "power", Mock(side_effect=[{"sleep": 20}, {"sleep": 20}, {"sleep": 0}])
    )
    server.subprocess.run.side_effect = None
    assert power("--only", "sleep", "--apply")["observed"] == {"sleep": 0}
    assert server.subprocess.run.call_args.args[0][-3:] == ["-c", "sleep", "0"]
