import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from minibox import dashboard
from minibox.cli import app

runner = CliRunner()


@pytest.fixture
def report(monkeypatch):
    data = {
        "uptime_seconds": 93660,
        "memory_mb": 16384,
        "disk_total_gib": 100,
        "disk_free_gib": 35,
        "docker_error": None,
        "apps": [
            {
                "name": "blog",
                "access": "local",
                "status": "running",
                "budget_mb": 256,
                "used_mb": 48,
            }
        ],
    }
    monkeypatch.setattr(dashboard.server, "overview", Mock(return_value=data))
    monkeypatch.setattr(
        dashboard.server, "read", lambda *args: "test" if args[-1] == "hw.model" else "M4"
    )
    monkeypatch.setattr(dashboard.psutil, "cpu_percent", lambda interval: 25)
    monkeypatch.setattr(dashboard.psutil, "virtual_memory", lambda: SimpleNamespace(percent=50))
    monkeypatch.setenv("COLUMNS", "80")
    return data


def test_dashboard(report):
    result = runner.invoke(app, [])
    assert result.exit_code == 0
    dashboard.server.overview.assert_called_once_with(stats=True)
    for value in (
        "• ᴥ •",
        "test · M4",
        "1d 2h 1m",
        "25%",
        "50%",
        "65%",
        "1/1 running",
        "blog",
        "local",
        "48 / 256 MiB",
        "minibox --help",
    ):
        assert value in result.output
    assert "ᴥ" not in runner.invoke(app, ["--no-mascot"]).output


def test_idle_dashboard(report):
    report["apps"] = []
    result = runner.invoke(app, [])
    assert "ᵕ ᴥ ᵕ" in result.output
    assert "minibox init" in result.output


def test_unavailable_docker_in_narrow_terminal(report, monkeypatch):
    monkeypatch.setenv("COLUMNS", "40")
    report.update(docker_error="offline", uptime_seconds=None)
    report["apps"][0].update(status="unknown", used_mb=None)
    result = runner.invoke(app, [])
    assert result.exit_code == 0
    for value in ("Docker unavailable", "unknown", "— / 256 MiB", "Uptime unavailable"):
        assert value in result.output
    assert "running" not in result.output


def test_dashboard_json(report):
    result = runner.invoke(app, ["--json"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["apps"] == report["apps"]
    assert data["cpu_percent"] == 25
    assert data["memory_percent"] == 50


def test_dashboard_skipped_for_commands_and_help(report):
    for args in (["--help"], ["list", "--help"]):
        assert runner.invoke(app, args).exit_code == 0
    result = runner.invoke(app, ["--json", "list"])
    assert result.exit_code == 2
    assert "after" in json.loads(result.output)["error"]
    dashboard.server.overview.assert_not_called()


def test_public_command_discovery(report):
    from typer.main import get_command

    commands = get_command(app).commands
    visible = [name for name, command in commands.items() if not command.hidden]
    assert visible == [
        "setup",
        "init",
        "deploy",
        "open",
        "logs",
        "stop",
        "ui",
        "status",
        "check",
        "connect",
        "backup",
        "server",
    ]
    help_text = runner.invoke(app, ["--help"]).output
    for group in ("Get started", "Manage apps", "Manage your server", "Advanced"):
        assert group in help_text
    for command, related in {
        "deploy": ["watch", "check"],
        "status": ["top"],
        "open": ["tunnel"],
        "backup": ["restore", "rollback"],
        "server": ["headless"],
        "check": ["doctor"],
    }.items():
        result = runner.invoke(app, [command, "--help"])
        assert result.exit_code == 0
        for name in related:
            assert f"minibox {name}" in " ".join(result.output.split())
            assert runner.invoke(app, [name, "--help"]).exit_code == 0
    dashboard.server.overview.assert_not_called()


def test_first_app_progression(report, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    report["apps"] = []
    first = runner.invoke(app, [])
    assert "minibox init --template focus" in first.output
    assert "CPU" not in first.output
    assert runner.invoke(app, ["init", "--template", "focus"]).exit_code == 0
    assert "minibox deploy --dry-run --json" in runner.invoke(app, []).output
    (tmp_path / "minibox.yaml").rename(tmp_path / "homedeploy.yaml")
    assert dashboard.snapshot()["next"]["command"] == "minibox deploy --dry-run --json"
    report["docker_error"] = "offline"
    assert dashboard.snapshot()["next"]["command"] == "minibox check"


def test_next_action_uses_observations_only(report):
    assert (
        json.loads(runner.invoke(app, ["--json"]).stdout)["next"]["command"] == "minibox open blog"
    )
    report["apps"].append(dict(report["apps"][0], name="notes", access="private"))
    assert dashboard.snapshot()["next"]["command"] == "minibox status"
    report["apps"][1]["status"] = "degraded"
    assert dashboard.snapshot()["next"]["command"] == "minibox logs notes"
    report["docker_error"] = "offline"
    assert dashboard.snapshot()["next"]["command"] == "minibox check"
    report.update(docker_error=None, disk_free_gib=3)
    report["apps"].pop()
    assert dashboard.snapshot()["next"]["command"] == "minibox check"


def test_dashboard_on_selected_mac(report, monkeypatch):
    from minibox import remote

    remote.add("home", "mini")
    remote.use("home")
    snapshot = dashboard.snapshot()
    call = Mock(return_value=snapshot)
    monkeypatch.setattr(remote, "call", call)
    result = runner.invoke(app, ["--json"])
    data = json.loads(result.output)
    assert data["server"] == "home"
    assert data["next"]["command"] == "minibox tunnel blog --open"
    call.assert_called_once_with("mini", "top")
    assert "Server home" in runner.invoke(app, []).output
    assert "Server home" in runner.invoke(app, ["top"]).output
    assert "Server home" not in runner.invoke(app, ["--local"]).output
    monkeypatch.setenv("SSH_CONNECTION", "present")
    assert "Server home" not in runner.invoke(app, []).output
