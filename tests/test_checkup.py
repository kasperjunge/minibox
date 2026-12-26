import json
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from minibox import docker, maintenance, remote, runtime, server
from minibox.cli import app

runner = CliRunner()


@pytest.fixture(autouse=True)
def host(monkeypatch, tmp_path):
    monkeypatch.setattr(runtime, "ROOT", tmp_path)
    monkeypatch.setattr(server, "read", Mock(return_value=""))
    monkeypatch.setattr(server, "power", lambda: {"sleep": 0, "autorestart": 1})
    monkeypatch.setattr(server, "filevault", lambda: True)
    monkeypatch.setattr(server, "startup", lambda: True)
    monkeypatch.setattr(server.shutil, "disk_usage", lambda _: Mock(free=8 << 30, total=64 << 30))
    monkeypatch.setattr(server.shutil, "which", lambda _: None)
    monkeypatch.setattr(maintenance, "ping", Mock(side_effect=AssertionError))
    audit = {"firewall": "enabled", "remote_login": "disabled", "permission_warnings": 0}
    monkeypatch.setattr(maintenance, "audit", lambda: audit)
    monkeypatch.setattr(docker, "capacity", Mock(return_value=1024))
    monkeypatch.setattr(docker, "engine_id", Mock(return_value="test"))
    monkeypatch.setattr(docker, "wait_local", Mock())
    monkeypatch.setattr(runtime, "listing", Mock(return_value=[]))
    monkeypatch.setattr(server.subprocess, "run", Mock(side_effect=AssertionError))
    return audit


def report(*flags, fail=False):
    result = runner.invoke(app, ["checkup", *flags, "--json"], catch_exceptions=False)
    assert result.exit_code == int(fail), result.output
    return json.loads(result.output)


def deployment(**overrides):
    return {
        "name": "blog",
        "access": "local",
        "budget_mb": 256,
        "engine": "test",
        "status": "running",
        "domain": None,
        "local_port": 8080,
        **overrides,
    }


def test_empty_and_healthy():
    assert "No managed deployments" in runner.invoke(app, ["checkup"]).output
    runtime.listing.return_value = [deployment()]
    result = report()
    assert result["status"] == "ok" and result["manual"]
    docker.wait_local.assert_called_once_with(8080)
    assert "local_port" not in result["apps"][0]


def test_advisories_and_personal_profile(host, monkeypatch):
    host.update(firewall="disabled", remote_login="unknown", permission_warnings=1)
    monkeypatch.setattr(server, "power", lambda: {"sleep": 10, "autorestart": 1})
    monkeypatch.setattr(server, "filevault", lambda: None)
    result = report()
    assert result["status"] == "review"
    assert len(result["review"]) == 5
    personal = report("--personal")
    assert len(personal["review"]) == 4
    assert "FileVault unknown" in " ".join(personal["review"])


def test_docker_failure_preserves_audit_and_inventory(host, monkeypatch):
    host["firewall"] = "unknown"
    docker.capacity.side_effect = RuntimeError("offline")
    monkeypatch.setattr(runtime, "states", lambda: [deployment()])
    result = report(fail=True)
    assert result["status"] == "issues"
    assert result["apps"][0]["status"] == "unknown"
    assert result["firewall"] == "unknown" and result["review"]
    docker.wait_local.assert_not_called()


def test_resource_limits_and_failed_probe(monkeypatch):
    runtime.listing.return_value = [deployment(budget_mb=2048)]
    docker.wait_local.side_effect = RuntimeError("unreachable")
    monkeypatch.setattr(server.shutil, "disk_usage", lambda _: Mock(free=1, total=64 << 30))
    result = report(fail=True)
    assert len(result["issues"]) == 3
    assert result["apps"][0]["status"] == "degraded"


def test_tunnel_is_only_a_local_check(monkeypatch):
    runtime.listing.return_value = [deployment(access="protected", domain=True)]
    monkeypatch.setattr(runtime, "compose", Mock(return_value="healthy"))
    assert "another device" in " ".join(report()["manual"])
    runtime.compose.return_value = "unhealthy"
    assert report(fail=True)["apps"][0]["status"] == "degraded"
    docker.wait_local.assert_not_called()


def test_remote_failure_retains_report(monkeypatch):
    docker.capacity.side_effect = RuntimeError("offline")
    local = report(fail=True)
    monkeypatch.setattr(remote, "ssh_alias", lambda _: "mini")
    run = Mock(return_value=Mock(returncode=1, stdout=json.dumps(local)))
    monkeypatch.setattr(remote.subprocess, "run", run)
    assert report("--server", "home", fail=True) == {**local, "server": "home"}
    assert run.call_args.args[0][-1].endswith("minibox checkup --json")
    docker.capacity.assert_called_once()
