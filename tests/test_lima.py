import json
import plistlib
from pathlib import Path
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from minibox import docker, lima, runtime
from minibox.cli import app


@pytest.fixture(autouse=True)
def host(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(runtime, "ROOT", tmp_path / "state")
    monkeypatch.setattr(lima, "DAEMON", tmp_path / "job.plist")
    monkeypatch.setattr(lima.sys, "platform", "darwin")
    monkeypatch.setattr(lima.os, "getuid", lambda: 501)
    monkeypatch.setattr(lima.pwd, "getpwuid", lambda uid: Mock(pw_name="test"))
    monkeypatch.delenv("LIMA_HOME", raising=False)
    monkeypatch.setattr(lima.shutil, "which", lambda binary: binary)
    monkeypatch.setattr(lima.subprocess, "run", Mock(return_value=Mock(stdout="--condition boot")))


def run(*args, fail=False):
    result = CliRunner().invoke(app, ["lima", *args, "--json"], catch_exceptions=False)
    assert result.exit_code == int(fail), result.output
    assert not lima.active.get()
    return json.loads(result.stdout)


def test_missing_vm():
    assert run("setup", "create")["status"] == "planned"
    assert not lima.instance().exists()
    assert "socket unavailable" in run("list", fail=True)["error"]
    assert "start" in run("recovery", "start-docker", "--apply", fail=True)["error"]
    lima.subprocess.run.assert_called_once()


def test_create_and_verify(monkeypatch):
    monkeypatch.setattr(docker, "capacity", Mock(return_value=512))

    def create(cmd, **kwargs):
        if "--help" in cmd:
            return Mock(stdout="--condition boot")
        assert cmd == ["limactl", "start", "--tty=false", "--name=minibox", "template:docker"]
        lima.instance().mkdir(parents=True)
        (lima.instance() / "lima.yaml").touch()

    lima.subprocess.run.side_effect = create
    assert run("setup", "create", "--apply")["configured"]
    docker.capacity.assert_called_once()
    assert "overwrite" in run("setup", "create", "--apply", fail=True)["error"]


def test_registration_and_conflicts():
    lima.instance().mkdir(parents=True)
    (lima.instance() / "lima.yaml").touch()

    def register(cmd, **kwargs):
        if "--help" in cmd:
            return Mock(stdout="--condition boot")
        if "enable" in cmd:
            assert "--condition=boot" in cmd
            lima.DAEMON.write_bytes(
                plistlib.dumps(
                    {
                        "UserName": kwargs["env"]["USER"],
                        "Label": lima.DAEMON.stem,
                        "WorkingDirectory": str(lima.instance()),
                        "ProgramArguments": ["limactl", "start", "minibox", "--foreground"],
                    }
                )
            )
        else:
            assert cmd == ["limactl", "autostart", "disable", "minibox"]
            lima.DAEMON.unlink()

    lima.subprocess.run.side_effect = register
    assert run("setup", "enable", "--apply")["boot"] == "registered"
    assert run("setup", "enable", "--apply")["status"] == "unchanged"
    agent = Path.home() / "Library/LaunchAgents/io.lima-vm.autostart.minibox.plist"
    agent.parent.mkdir(parents=True)
    agent.touch()
    assert "ownership" in run("setup", "disable", "--apply", fail=True)["error"]
    agent.unlink()
    assert run("setup", "disable", "--apply")["boot"] == "absent"
    lima.DAEMON.write_text("foreign")
    assert "ownership" in run("setup", "enable", "--apply", fail=True)["error"]
    assert lima.DAEMON.read_text() == "foreign"


def test_docker_environment(monkeypatch):
    monkeypatch.setenv("DOCKER_CONTEXT", "other")
    monkeypatch.setenv("DOCKER_HOST", "invalid")
    monkeypatch.setattr(lima, "endpoint", lambda: "unix://test")
    lima.subprocess.run.return_value = Mock(returncode=0, stdout="512")
    assert run("list") == []
    for call in lima.subprocess.run.call_args_list:
        env = call.kwargs["env"]
        assert env["DOCKER_HOST"] == "unix://test"
        assert "DOCKER_CONTEXT" not in env
    assert lima.os.environ["DOCKER_CONTEXT"] == "other"
