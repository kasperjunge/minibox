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
    assert all(a != b for a, b in zip(frames, frames[1:] + frames[:1], strict=True))
    for step in range(hamster.FRAMES):
        lines = hamster.frame(step).plain.splitlines()
        assert len(lines) == 18
        assert all(len(line) == 33 for line in lines)


def test_once(monkeypatch, pause):
    console = Console(
        force_terminal=True, color_system="truecolor", no_color=False, width=80, height=24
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
    assert "| (='.'=)" in result.output and "/ (='.'=)" in result.output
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
