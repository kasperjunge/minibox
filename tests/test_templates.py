import json
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from minibox import config, starters
from minibox.cli import app

runner = CliRunner()
manifest = Path("minibox.yaml")
index = Path("public/index.html")


@pytest.fixture(autouse=True)
def workspace(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


def cli(*args, fail=False):
    result = runner.invoke(app, [*args, "--json"], catch_exceptions=False)
    assert result.exit_code == int(fail), result.output
    return json.loads(result.output)


def test_browse_without_creating_files():
    rows = cli("templates")
    assert cli("init", "--list") == rows
    assert "error" in cli("init", "--list", "--template", "focus", fail=True)
    assert {row["name"] for row in rows} == {"static", "links", "focus"}
    for row in rows:
        assert cli("templates", row["name"]) == row
        assert row["command"] == f"minibox init --template {row['name']}"
    assert "error" in cli("templates", "unknown", fail=True)
    assert not list(Path.cwd().iterdir())


@pytest.mark.parametrize("template", starters.CATALOG)
def test_create_loopback_starter(template):
    fields = cli("init", "demo", "--template", template)
    assert fields == yaml.safe_load(manifest.read_text()) == {"name": "demo", "access": "local"}
    assert config.mount(config.load(manifest), manifest, None) == index.parent.resolve()
    html = index.read_text()
    assert "demo" in html and "{{name}}" not in html
    assert "<script src=" not in html


@pytest.mark.parametrize(
    "args",
    [
        ["--template", "../other"],
        ["--template", "links", "--image", "demo:local"],
        ["--template", "focus", "--port", "9090"],
    ],
)
def test_bad_options_leave_no_files(args):
    assert "error" in cli("init", "demo", *args, fail=True)
    assert not list(Path.cwd().iterdir())


def test_explicit_template_preserves_existing_site():
    index.parent.mkdir()
    index.write_text("original")
    assert "already exists" in cli("init", "demo", "--template", "links", fail=True)["error"]
    assert not manifest.exists()
    cli("init", "demo")
    assert index.read_text() == "original"


def test_legacy_manifest_blocks_template():
    Path("homedeploy.yaml").write_text("name: demo")
    assert "already exists" in cli("init", "demo", "--template", "focus", fail=True)["error"]
    assert not index.exists()
