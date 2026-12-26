import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from homedeploy import cloudflare, docker, runtime, tailscale
from homedeploy.cli import app

runner = CliRunner()
manifest = Path("homedeploy.yaml")


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(runtime, "ROOT", tmp_path / "state")
    monkeypatch.setattr(docker, "capacity", lambda: 1024)
    monkeypatch.setattr(docker, "engine_id", lambda: "test")
    monkeypatch.setattr(docker, "run", Mock(side_effect=AssertionError))
    for key in ("compose", "probe", "ensure_image", "wait_local"):
        monkeypatch.setattr(docker, key, Mock(return_value=""))
    for key in ("prepare", "publish"):
        monkeypatch.setattr(cloudflare, key, Mock())
    for key in ("check", "disable", "enable"):
        monkeypatch.setattr(tailscale, key, Mock(return_value="https://test.ts.net:9999"))


def cli(*args, fail=False):
    result = runner.invoke(app, [*args, "--json"], catch_exceptions=False)
    assert result.exit_code == int(fail), result.output
    return json.loads(result.stdout)


def test_lifecycle():
    assert cli("init", "hello")["access"] == "local"
    assert "already exists" in cli("init", "hello", fail=True)["error"]
    assert cli("deploy", "--dry-run")["status"] == "planned"
    docker.compose.assert_not_called()
    docker.ensure_image.assert_not_called()
    assert cli("deploy")["url"].startswith("http://127.0.0.1:")
    assert cli("logs", "hello")["lines"] == []
    manifest.unlink()
    assert cli("stop", "hello")["status"] == "stopped"
    assert runtime.states() == []
    cloudflare.prepare.assert_not_called()
    tailscale.enable.assert_not_called()


def test_exposure_requires_exact_confirmation():
    cli("init", "hello")
    manifest.write_text("name: hello\naccess: public\ndomain: demo.example.org\n")
    for args in ([], ["--protect", "demo.example.org"], ["--publish", "another.example.org"]):
        assert "--publish" in cli("deploy", *args, fail=True)["error"]
    cloudflare.prepare.assert_not_called()
    docker.ensure_image.assert_not_called()
    cli("deploy", "--publish", "demo.example.org")
    row = runtime.state("hello")
    snapshot = runtime.project_dir(row) / "public"
    Path("public/.env").write_text("private")
    assert not (snapshot / ".env").exists()
    assert (snapshot / "index.html").is_file()
    cloudflare.publish.assert_called_once()
    cli("stop", "hello")
    assert not snapshot.exists()


def test_access_never_falls_back_to_public():
    cli("init", "hello")
    manifest.write_text(
        "name: hello\naccess: protected\ndomain: demo.example.org\n"
        "team: demo\naudience: " + "a" * 64 + "\n"
    )
    assert "--protect" in cli("deploy", "--publish", "demo.example.org", fail=True)["error"]
    cloudflare.prepare.assert_not_called()
    cli("deploy", "--protect", "demo.example.org")
    assert cloudflare.prepare.call_args.args[-2:] == ("demo", "a" * 64)


def test_serve():
    cli("init", "hello")
    manifest.write_text("name: hello\naccess: private\nhttps_port: 9999\n")
    assert "--share" in cli("deploy", fail=True)["error"]
    assert cli("deploy", "--share")["url"] == "https://test.ts.net:9999"
    tailscale.enable.assert_called_once()
    cli("stop", "hello")
    tailscale.disable.assert_called_once_with(*tailscale.enable.call_args.args)


def test_failed_replacement_preserves_active_app():
    cli("init", "hello")
    old = cli("deploy")
    docker.probe.side_effect = RuntimeError("Not ready")
    assert "Not ready" in cli("deploy", fail=True)["error"]
    assert runtime.state("hello")["project"] == old["project"]
    assert docker.compose.call_args.args[1] != old["project"]
    docker.probe.side_effect = None
    assert cli("deploy")["url"] == old["url"]


def test_wrong_engine(monkeypatch):
    cli("init", "hello")
    cli("deploy")
    monkeypatch.setattr(docker, "engine_id", lambda: "other")
    assert "engine changed" in cli("stop", "hello", fail=True)["error"]
    assert "engine changed" in cli("deploy", fail=True)["error"]
    assert runtime.state("hello")["engine"] == "test"


def test_reject_overspend_and_unsafe_names():
    cli("init", "hello", "--image", "demo:local")
    with manifest.open("a") as f:
        f.write("memory_mb: 1024\n")
    assert "budget" in cli("deploy", fail=True)["error"]
    assert "Invalid" in cli("stop", "../etc", fail=True)["error"]
    docker.compose.assert_not_called()


def test_failed_cloud_setup_removes_candidate():
    cli("init", "hello")
    manifest.write_text("name: hello\naccess: public\ndomain: demo.example.org\n")
    cloudflare.publish.side_effect = RuntimeError("DNS conflict")
    assert "DNS conflict" in cli("deploy", "--publish", "demo.example.org", fail=True)["error"]
    assert runtime.states() == []
    assert "down" in docker.compose.call_args.args


def test_stats_uses_only_this_project():
    cli("init", "hello")
    live = cli("deploy")["project"]
    docker.run.side_effect = [
        f"{live} app running\n{live} gateway running",
        f"other 10GiB / 12GiB\n{live}-app-1 48.5MiB / 128MiB\n{live}-gateway-1 512KiB / 64MiB",
    ]
    (row,) = cli("list", "--stats")
    assert row["used_mb"] == 49.0
    assert row["status"] == "running"
