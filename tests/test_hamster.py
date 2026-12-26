import json
from unittest.mock import Mock

import pytest
from rich.console import Console
from typer.testing import CliRunner

from minibox import cli, hamster

runner = CliRunner()


@pytest.fixture
def pause(monkeypatch):
    sleep = Mock()
    monkeypatch.setattr(hamster, "time", Mock(sleep=sleep))
    monkeypatch.setenv("TERM", "xterm-256color")
    return sleep


def test_frames_loop_and_fit():
    frames = [hamster.pixels(i) for i in range(hamster.FRAMES)]
    assert frames[0] == hamster.pixels(hamster.FRAMES)
    assert len({str(frame) for frame in frames}) > 5
    assert all(frame[-19:] == frames[0][-19:] for frame in frames)
    assert any("h" in row for frame in frames for row in frame)
    assert any("w" in row for row in frames[0])
    assert not any("w" in row for row in frames[7])
    for step in range(hamster.FRAMES):
        lines = hamster.frame(step).plain.splitlines()
        assert len(lines) == 23
        assert all(len(line) == 48 for line in lines)
        compact = hamster.frame(step, compact=True).plain.splitlines()
        assert len(compact) == 18 and all(len(line) == 33 for line in compact)


@pytest.mark.parametrize("width,height", [(80, 24), (33, 19)])
def test_once(monkeypatch, pause, width, height):
    console = Console(
        force_terminal=True, color_system="truecolor", no_color=False, width=width, height=height
    )
    monkeypatch.setattr(cli, "out", console)
    result = runner.invoke(cli.app, ["hamster", "--once"])
    assert result.exit_code == 0
    assert "▀" in result.output and "▄" in result.output
    assert pause.call_count == hamster.FRAMES
    assert "\x1b[?25h" in result.output


@pytest.mark.parametrize("width,no_color", [(18, False), (80, True)])
def test_compact_interrupt(monkeypatch, pause, width, no_color):
    monkeypatch.setattr(cli, "out", Console(force_terminal=True, no_color=no_color, width=width))
    pause.side_effect = [None, KeyboardInterrupt]
    result = runner.invoke(cli.app, ["hamster"])
    assert result.exit_code == 0
    assert "(='.'=)  Mochi" in result.output
    assert "\x1b[?25h" in result.output


def test_noninteractive(monkeypatch, pause):
    monkeypatch.setattr(cli, "out", Console(force_terminal=False))
    result = runner.invoke(cli.app, ["hamster"])
    assert result.exit_code == 0
    assert "Mochi" in result.output and "\x1b" not in result.output
    metadata = runner.invoke(cli.app, ["hamster", "--json"])
    assert json.loads(metadata.output) == {
        "name": "Mochi",
        "frames": hamster.FRAMES,
        "fps": hamster.FPS,
    }
    pause.assert_not_called()
