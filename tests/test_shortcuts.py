import json
import webbrowser
from unittest.mock import Mock

import pytest
from rich.console import Console
from typer.testing import CliRunner

from minibox import cli, dashboard, docker, runtime

runner = CliRunner()


@pytest.fixture
def browser(monkeypatch):
    row = {
        "name": "blog",
        "status": "running",
        "access": "local",
        "local_port": 8080,
        "url": "http://127.0.0.1:8080",
    }
    monkeypatch.setattr(docker, "check_local", Mock())
    monkeypatch.setattr(runtime, "listing", Mock(return_value=[row]))
    monkeypatch.setattr(runtime, "check_engine", Mock())
    launch = Mock(return_value=True)
    monkeypatch.setattr(webbrowser, "open", launch)
    return row, launch


def test_open_and_lookup(browser):
    row, launch = browser
    legacy = runner.invoke(cli.app, ["open", "blog", "--json"])
    assert legacy.exit_code == 2 and "--dry-run" in json.loads(legacy.stdout)["error"]
    lookup = runner.invoke(cli.app, ["open", "blog", "--dry-run", "--json"])
    assert json.loads(lookup.output) == {"name": "blog", "url": row["url"]}
    launch.assert_not_called()
    runtime.check_engine.assert_called_once_with(row)
    result = runner.invoke(cli.app, ["open", "blog"])
    assert result.exit_code == 0
    launch.assert_called_once_with(row["url"])


def test_open_browser_failure(browser):
    row, launch = browser
    launch.return_value = False
    result = runner.invoke(cli.app, ["open", "blog"])
    assert result.exit_code == 1
    assert row["url"] in result.output


@pytest.mark.parametrize(
    "change",
    [{"name": "other"}, {"status": "degraded"}, {"url": "file:unexpected"}, {"local_port": 9000}],
)
def test_open_refuses_missing_unavailable_or_invalid_app(browser, change):
    row, launch = browser
    row.update(change)
    assert runner.invoke(cli.app, ["open", "blog"]).exit_code == 1
    launch.assert_not_called()


def test_top_single_sample(monkeypatch):
    sample = Mock(return_value={"apps": []})
    monkeypatch.setattr(dashboard, "snapshot", sample)
    monkeypatch.setattr(dashboard, "watch", Mock(side_effect=AssertionError))
    monkeypatch.setattr(cli, "out", Console(force_terminal=True))
    result = runner.invoke(cli.app, ["top", "--json"])
    assert json.loads(result.output) == {"apps": []}
    sample.assert_called_once()
    monkeypatch.setattr(cli, "out", Console(force_terminal=False))
    show = Mock()
    monkeypatch.setattr(dashboard, "show", show)
    assert runner.invoke(cli.app, ["top"]).exit_code == 0
    show.assert_called_once_with(cli.out, {"apps": []}, mascot=True)


def test_top_live_refresh_and_interrupt(monkeypatch):
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.setattr(cli, "out", Console(force_terminal=True))
    sample = Mock(side_effect=[{}, {}, KeyboardInterrupt])
    monkeypatch.setattr(dashboard, "snapshot", sample)
    render = Mock(side_effect=["first sample", "second sample"])
    monkeypatch.setattr(dashboard, "panel", render)
    sleep = Mock()
    monkeypatch.setattr(dashboard, "time", Mock(monotonic=Mock(return_value=0), sleep=sleep))
    result = runner.invoke(cli.app, ["top", "--interval", "5", "--no-mascot"])
    assert result.exit_code == 0
    assert "first sample" in result.output and "second sample" in result.output
    assert render.call_args.kwargs["mascot"] is False
    assert sleep.call_count == 2
    sleep.assert_called_with(5)
