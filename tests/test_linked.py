import json
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from minibox import activity, docker, linked, runtime, server
from minibox.cli import app

runner = CliRunner()
LINK = ("server", "compose", "demo", "--health-path", "/health")
ID = "a" * 64


def cli(*args, fail=False):
    result = runner.invoke(app, [*args, "--json"], catch_exceptions=False)
    assert result.exit_code == int(fail), result.output
    return json.loads(result.stdout)


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(runtime, "ROOT", tmp_path / "state")
    monkeypatch.setattr(docker, "check_local", Mock())
    monkeypatch.setattr(docker, "capacity", lambda: 2048)
    monkeypatch.setattr(docker, "engine_id", lambda: "test")
    monkeypatch.setattr(server, "read", lambda *args: "")
    monkeypatch.setattr(docker, "compose", Mock(side_effect=AssertionError))
    monkeypatch.setattr(docker, "memory", lambda: {"custom": 45})
    http = Mock()
    http.return_value.getresponse.return_value.status = 200
    monkeypatch.setattr(linked, "HTTPConnection", http)
    state = {"ids": ID, "host": "127.0.0.1", "port": "8080"}

    def run(*args, **kwargs):
        if args[0] == "ps":
            if "--filter" in args:
                assert "label=com.docker.compose.project=demo" in args
                assert "label=com.docker.compose.service=demo" in args
                return state["ids"]
            return ""
        if args[0] == "inspect":
            ports = {"8080/tcp": [{"HostIp": state["host"], "HostPort": state["port"]}]}
            return "/custom 0 true " + json.dumps(ports)
        assert args == ("logs", "--tail", "3", ID)
        return "sample"

    monkeypatch.setattr(docker, "run", run)
    return state


def test_link_and_unlink(service):
    assert cli(*LINK, "--dry-run")["status"] == "planned"
    assert not runtime.ROOT.exists()
    assert cli(*LINK, "--apply")["status"] == "linked"
    assert cli(*LINK, "--apply")["status"] == "linked"
    linked.HTTPConnection.return_value.request.assert_called_with("GET", "/health")
    row = cli("status")["apps"][0]
    assert row["used_mb"] == 45 and row["access"] == "external"
    assert cli("check", "demo")["http"] == "passed"
    assert cli("logs", "demo", "--lines", "3")["lines"] == ["sample"]
    assert cli("check", "--strict", "--no-public", fail=True)["issues"]
    assert "error" in cli("stop", "demo", fail=True)
    cli("init", "demo")
    assert "reserved" in cli("deploy", "--dry-run", fail=True)["error"]
    assert "error" in cli(
        "server", "compose", "other", "--project", "demo", "--service", "demo", "--apply", fail=True
    )
    remove = ("server", "compose", "demo", "--remove")
    assert cli(*remove)["status"] == "would unlink"
    assert len(runtime.states()) == 1
    assert cli(*remove, "--apply")["status"] == "unlinked"
    assert runtime.states() == []
    assert [e["kind"] for e in activity.recent(runtime.ROOT)] == ["unlinked", "linked"]
    docker.compose.assert_not_called()


@pytest.mark.parametrize(
    "change", [{"ids": ""}, {"ids": ID + "\n" + ID}, {"host": "0.0.0.0"}, {"port": "8090"}]
)
def test_binding_drift_does_not_probe(service, change):
    cli(*LINK, "--apply")
    linked.HTTPConnection.reset_mock()
    service.update(change)
    assert cli("check", "--strict", fail=True)["apps"][0]["status"] == "degraded"
    assert "error" in cli("logs", "demo", fail=True)
    linked.HTTPConnection.assert_not_called()


def test_refuse_unsafe_link(service):
    for path in ("/private?token=example", "https://example.org"):
        assert "error" in cli(
            "server", "compose", "demo", "--health-path", path, "--apply", fail=True
        )
    linked.HTTPConnection.assert_not_called()
    linked.HTTPConnection.return_value.getresponse.return_value.status = 302
    assert "error" in cli(*LINK, "--apply", fail=True)
    assert not runtime.states()
    folder = runtime.directory("demo")
    folder.mkdir(parents=True)
    runtime.write(folder / "state.json", {"name": "demo"})
    assert "native" in cli(*LINK, "--apply", fail=True)["error"]


def test_separate_compose_proxy(service, monkeypatch):
    from minibox import routes

    proxy = (*LINK, "--route-service", "proxy")
    cli(*LINK, "--apply")
    inspect = linked.inspect_service

    def observe(project, name, engine):
        if name == "proxy":
            assert project == "demo" and engine == "test"
            if not service.get("proxy"):
                raise RuntimeError("Proxy unavailable")
            return {"port": service["proxy"]}
        return inspect(project, name, engine)

    monkeypatch.setattr(linked, "inspect_service", observe)
    route = routes.Route("tailscale", "https://mini.example.org", "private", 8090)
    monkeypatch.setattr(routes, "discover", lambda: ([route], []))
    assert "error" in cli(*proxy, "--apply", fail=True)
    service["proxy"] = 8090
    cli(*proxy, "--dry-run")
    assert cli("status")["apps"][0]["routes"] == []
    cli(*proxy, "--apply")
    row = cli("inspect", "demo")
    assert row["exposure"] == "private" and row["routes"][0]["url"] == route.url
    assert row["health_url"] == "http://127.0.0.1:8080/health"
    service["proxy"] = None
    row = cli("inspect", "demo")
    assert not row["routes"] and row["health"] == "healthy"


def test_proxy_cannot_claim_another_link(service, monkeypatch):
    from minibox import routes

    monkeypatch.setattr(routes, "discover", lambda: ([], []))
    cli(*LINK, "--apply")
    monkeypatch.setattr(linked, "inspect_service", lambda *args: {"port": 8090, "budget_mb": 0})
    result = cli(
        "server",
        "compose",
        "other",
        "--project",
        "demo",
        "--route-service",
        "demo",
        "--apply",
        fail=True,
    )
    assert "already registered" in result["error"]
