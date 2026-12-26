import json
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from minibox import remote, runtime
from minibox.cli import app

runner = CliRunner()


@pytest.fixture
def launch(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime, "ROOT", tmp_path)
    execute = Mock()
    monkeypatch.setattr(remote.os, "execvp", execute)
    return execute


def ssh(*args):
    return runner.invoke(app, ["ssh", *args], catch_exceptions=False)


def test_single_server_preview(launch):
    remote.add("home", "mini")
    for command in ("connect", "ssh"):
        result = runner.invoke(app, [command, "--json"])
        assert result.exit_code == 2 and "--dry-run" in json.loads(result.stdout)["error"]
    assert json.loads(ssh("--dry-run", "--json").output) == {
        "status": "planned",
        "server": "home",
        "alias": "mini",
    }
    assert "mini" in ssh("home", "--dry-run").output
    launch.assert_not_called()


def test_explicit_choice(launch):
    assert "server add" in json.loads(ssh("--json").output)["error"]
    remote.add("home", "mini")
    remote.add("work", "office")
    assert "home, work" in json.loads(ssh("--json").output)["error"]
    assert json.loads(ssh("work", "--dry-run", "--json").output)["alias"] == "office"
    assert json.loads(ssh("--server", "home", "--dry-run", "--json").output)["alias"] == "mini"
    assert ssh("home", "--server", "work").exit_code == 1
    assert ssh("missing").exit_code == 1
    launch.assert_not_called()


@pytest.mark.parametrize("saved", [{}, {"alias": "-t"}, {"alias": ["mini"]}])
def test_invalid_saved_alias(launch, saved):
    remote.add("home", "mini")
    runtime.write(remote.target("home") / "target.json", saved)
    assert "Invalid SSH alias" in json.loads(ssh("--json").output)["error"]
    launch.assert_not_called()


def test_piped_input_never_opens_shell(launch):
    remote.add("home", "mini")
    result = ssh()
    assert result.exit_code == 1
    assert "terminal" in result.output
    launch.assert_not_called()


def test_interactive_shell_uses_existing_ssh_policy(launch):
    remote.shell("mini")
    launch.assert_called_once()
    program, args = launch.call_args.args
    assert program == args[0] == "ssh"
    assert args[-2:] == ["--", "mini"]
    assert "-t" in args and "-T" not in args
    assert "-T" in remote.SSH
    assert {
        "-a",
        "-x",
        "-oStrictHostKeyChecking=yes",
        "-oBatchMode=yes",
        "-oClearAllForwardings=yes",
        "-oRemoteCommand=none",
        "-oControlPath=none",
    } <= set(args)


def test_pair_verifies_before_saving(launch, monkeypatch):
    call = Mock(return_value={"apps": [], "docker_error": "offline"})
    monkeypatch.setattr(remote, "call", call)
    args = ["server", "pair", "mini", "--json"]
    assert runner.invoke(app, args).exit_code == 1
    assert remote.saved_servers() == []
    call.return_value["docker_error"] = None
    assert json.loads(runner.invoke(app, args).stdout)["default"] == "home"
    assert remote.default_server() == "home"
    assert runner.invoke(app, ["server", "pair"]).exit_code == 0
    assert runner.invoke(app, ["server", "pair", "another"]).exit_code == 1
    assert remote.ssh_alias("home") == "mini"
