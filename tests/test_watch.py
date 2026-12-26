import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from minibox import docker, runtime, watcher
from minibox.cli import app

manifest = Path("minibox.yaml")
index = Path("public/index.html")


@pytest.fixture(autouse=True)
def site(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(runtime, "ROOT", tmp_path / "state")
    monkeypatch.setattr(docker, "capacity", lambda: 1024)
    monkeypatch.setattr(docker, "engine_id", lambda: "test")
    monkeypatch.setattr(docker, "run", Mock(side_effect=AssertionError))
    for key in ("compose", "probe", "ensure_image", "wait_local"):
        monkeypatch.setattr(docker, key, Mock(return_value=""))
    monkeypatch.setattr(watcher, "time", Mock(sleep=Mock(side_effect=KeyboardInterrupt)))
    manifest.write_text("name: hello\n")
    index.parent.mkdir()
    index.write_text("first")


def run(*args, fail=False):
    result = CliRunner().invoke(app, ["watch", *args, "--json"], catch_exceptions=False)
    assert result.exit_code == int(fail), result.output
    return [json.loads(line) for line in result.stdout.splitlines()]


def edits(*steps):
    steps = iter(steps)

    def advance(_):
        step = next(steps, KeyboardInterrupt)
        if step is KeyboardInterrupt:
            raise KeyboardInterrupt
        if step:
            step()

    watcher.time.sleep.side_effect = advance


def test_preview_once():
    assert run("--dry-run")[0]["status"] == "planned"
    watcher.time.sleep.assert_not_called()
    docker.ensure_image.assert_not_called()
    assert not runtime.states()


def test_debounce_and_preview_before_each_apply(monkeypatch):
    deploy = Mock(wraps=runtime.deploy)
    monkeypatch.setattr(runtime, "deploy", deploy)
    edits(
        lambda: index.write_text("second"),
        lambda: index.write_text("third!!"),
        None,
        lambda: Path("ignored").touch(),
        None,
    )
    first, second = run()
    assert first["url"] == second["url"]
    assert first["project"] != second["project"]
    assert runtime.state("hello")["project"] == second["project"]
    assert [call.args[4] for call in deploy.call_args_list] == [True, False, True, False]


def test_retry_bad_edits_without_switching_name_or_access():
    def edit(text):
        return lambda: manifest.write_text(text)

    edits(
        edit("name: ["),
        None,
        None,
        edit("name: other"),
        None,
        edit("name: hello\naccess: private\nhttps_port: 8443"),
        None,
        edit("name: hello\nmemory_mb: 256"),
        None,
    )
    first, invalid, rename, share, fixed = run()
    assert "error" in invalid
    assert "name" in rename["error"]
    assert "local" in share["error"]
    assert fixed["budget_mb"] > first["budget_mb"]
    assert docker.probe.call_count == 2


def test_external_stop_is_respected():
    def stop():
        runtime.stop("hello")
        index.write_text("changed")

    edits(stop, None)
    _, error = run(fail=True)
    assert "No deployment" in error["error"]
    assert not runtime.states()


def test_external_replacement_is_respected():
    def replace():
        runtime.deploy(manifest, None, None, False, False)
        index.write_text("changed")

    edits(replace, None)
    _, error = run(fail=True)
    assert "replaced" in error["error"]
    assert docker.probe.call_count == 2


def test_manifest_changed_after_preview(monkeypatch):
    deploy = runtime.deploy

    def change_after_plan(*args, **kwargs):
        result = deploy(*args, **kwargs)
        manifest.write_text("name: other")
        return result

    monkeypatch.setattr(runtime, "deploy", change_after_plan)
    assert "changed" in run(fail=True)[0]["error"]
    docker.ensure_image.assert_not_called()


def test_image_only_watches_manifest():
    manifest.write_text("name: hello\nimage: demo:v1")
    edits(
        lambda: index.write_text("ignored"),
        None,
        lambda: manifest.write_text("name: hello\nimage: demo:latest"),
        None,
    )
    assert len(run()) == 2
    docker.ensure_image.assert_any_call("demo:latest")
