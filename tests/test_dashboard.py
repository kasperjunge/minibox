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
    assert "minibox --local ui" in result.output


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
        "app",
        "ui",
        "status",
        "check",
        "connect",
        "inspect",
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
    assert "minibox ui --server home" in runner.invoke(app, []).output
    assert "Server home" in runner.invoke(app, ["top"]).output
    assert "Server home" not in runner.invoke(app, ["--local"]).output
    monkeypatch.setenv("SSH_CONNECTION", "present")
    assert "Server home" not in runner.invoke(app, []).output


def test_saved_servers_panel(monkeypatch):
    from minibox import remote

    monkeypatch.setenv("COLUMNS", "56")
    args = ["server", "list"]
    empty = runner.invoke(app, args).output
    assert "ᵕ ᴥ ᵕ" in empty and "minibox server discover" in empty
    remote.add("home", "mini")
    remote.add("work", "other")
    remote.use("home")
    output = runner.invoke(app, args).output
    for value in ("• ᴥ •", "★ home", "○ work", "mini", "other", "minibox connect"):
        assert value in output
    assert "ᴥ" not in runner.invoke(app, ["--no-mascot", *args]).output


@pytest.mark.parametrize("width", [38, 56, 90])
def test_status_layout(report, monkeypatch, width):
    from minibox.targets import Destination

    monkeypatch.setenv("COLUMNS", str(width))
    report.update(server="home", load_1m=2, docker_mb=2048, limits_mb=256)
    report["apps"][0]["url"] = "http://127.0.0.1:8080"
    report["apps"].append(
        {
            "name": "notes",
            "status": "degraded",
            "access": "external",
            "used_mb": 10,
            "budget_mb": None,
        }
    )
    monkeypatch.setattr(Destination, "status", lambda self: report)
    result = runner.invoke(app, ["status", "--watch"], catch_exceptions=False)
    assert result.exit_code == 0
    assert ("• ᴥ •" in result.output) == (width >= 46)
    for value in (
        "Server home",
        "1/2 running",
        "degraded",
        "48 / 256 MiB",
        "uncapped",
        "http://127.0.0.1:8080",
        "127.0.0.1 URLs open on home.",
    ):
        assert value in result.output
    assert "ᴥ" not in runner.invoke(app, ["--no-mascot", "status"]).output
    assert json.loads(runner.invoke(app, ["status", "--json"]).output) == report
    report.update(apps=[], docker_error="Check Desktop", memory_mb=None, docker_mb=None)
    offline = runner.invoke(app, ["status"]).output
    assert "Docker unavailable" in offline and "Check Desktop" in offline


@pytest.mark.parametrize("width", [40, 56, 80, 94, 180])
def test_command_guide(width, monkeypatch):
    from rich.cells import cell_len
    from typer.main import get_command

    from minibox import remote

    monkeypatch.setenv("COLUMNS", str(width))
    monkeypatch.setattr(remote, "default_server", Mock(side_effect=AssertionError))
    result = runner.invoke(app, ["--help"], catch_exceptions=False)
    assert result.exit_code == 0
    assert max(map(cell_len, result.output.splitlines())) <= min(width, 104)
    assert ("• ᴥ •" in result.output) == (width >= 53)
    assert "minibox status --watch" in result.output
    assert "minibox COMMAND --help" in result.output
    assert "minibox deploy --dry-run --json" in result.output
    assert "--json" in result.output and "<bool>" not in result.output
    for name, command in get_command(app).commands.items():
        if not command.hidden:
            assert name in result.output.split()
    assert "ᴥ" not in runner.invoke(app, ["--no-mascot", "--help"]).output
