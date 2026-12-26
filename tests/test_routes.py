import json

from minibox import routes
from minibox.health import AppState


def service(name="notes", port=8080):
    return AppState(name, "external", "running", 0, container_status="running", local_port=port)


def test_tailscale_and_funnel():
    site = "mini.example.org:8443"
    data = {
        "TCP": {"8443": {"HTTPS": True}},
        "Web": {site: {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8080"}}}},
    }
    app = service()
    report = routes.describe(app, routes.resolve((app,), routes.serve(data)))
    assert report["managed_by"] == "compose" and report["exposure"] == "private"
    assert report["routes"][0]["url"] == "https://" + site
    data["AllowFunnel"] = {site: True}
    assert routes.serve(data)[0].access == "public"


def test_restricted_config_and_ambiguous_origins():
    rule = {"hostname": "demo.example.org", "path": "^/limited", "service": "http://localhost:8080"}
    discovered = routes.ingress({"ingress": [rule, dict(rule, service="http://other:8080")]})
    assert len(discovered) == 1 and discovered[0].restricted
    assert "limited" not in json.dumps(routes.resolve((service(),), discovered))
    assert discovered[0].access == "unknown"
    row = routes.resolve((service(), service("other")), discovered)[0]
    assert row["ambiguous"] and row["app"] is None
    rule["originRequest"] = {"access": {"required": True}}
    assert routes.ingress({"ingress": [rule]})[0].access == "protected"


def test_container_inventory(monkeypatch):
    from minibox import docker, inventory

    monkeypatch.setattr(docker, "check_local", lambda: None)
    monkeypatch.setattr(docker, "run", lambda *args: "worker|stack|worker|127.0.0.1:8080->80/tcp")
    entries = routes.resolve(
        (), [routes.Route("tailscale", "https://mini.example.org", "private", 8080)]
    )
    (row,) = inventory.containers((), entries)
    assert row["app"] is None and entries[0]["container"] == "worker"
    assert inventory.compare({"routes": []}, {"routes": entries})["added"] == entries


def test_private_route_drift():
    from dataclasses import replace

    url = "https://mini.example.org"
    app = replace(service(), access="private", url=url)
    assert routes.describe(app, [])["route_drift"]
    match = routes.Route("tailscale", url, "private", 8080)
    assert not routes.describe(app, routes.resolve((app,), [match]))["route_drift"]


def test_host_report_cli(monkeypatch, tmp_path):
    from typer.testing import CliRunner

    from minibox import health, server
    from minibox.cli import app

    host = health.Host(
        engine=health.DockerState(2048, (service(),)),
        disk_free_gib=10,
        disk_total_gib=40,
        uptime_seconds=1,
        load_1m=1,
        memory_mb=2048,
    )
    monkeypatch.setattr(server, "observe_host", lambda **kwargs: host)
    monkeypatch.setattr("minibox.inventory.containers", lambda *args: [])
    found = [routes.Route("tailscale", "https://mini.example.org", "private", 8080)]
    monkeypatch.setattr(routes, "discover", lambda: (found, []))
    runner = CliRunner()

    def read(*args):
        result = runner.invoke(app, [*args, "--json"], catch_exceptions=False)
        assert result.exit_code == 0, result.output
        return json.loads(result.output)

    assert read("inspect", "notes")["health"] == "healthy"
    assert read("status")["apps"][0]["exposure"] == "private"
    snap = tmp_path / "routes.json"
    snap.write_text(json.dumps(read("server", "routes")))
    found.clear()
    changes = read("server", "routes", "--against", str(snap))["changes"]
    assert changes["removed"][0]["app"] == "notes"


def test_collect_limits_files_and_recovers_from_bad_config(tmp_path, monkeypatch):
    from minibox import tailscale

    def unavailable(*args):
        raise RuntimeError("offline")

    monkeypatch.setattr(tailscale, "_run", unavailable)
    (tmp_path / "config.yml").write_text("ingress: [")
    folder = tmp_path / "example"
    folder.mkdir()
    (folder / "config.yaml").write_text(
        "ingress:\n  - hostname: demo.example.org\n    service: http://localhost:8080\n"
    )
    (tmp_path / "ignored.yml").write_text("ingress: [")
    found, warnings = routes.collect((tmp_path,))
    assert len(found) == 1 and found[0].port == 8080
    assert warnings == ["Cloudflare configuration unreadable", "Tailscale Serve unavailable"]


def test_restricted_domain_on_terminal(monkeypatch):
    from typer.testing import CliRunner

    from minibox import health, server
    from minibox.cli import app

    host = health.Host(health.DockerState(2048, (service(),)), 10, 40, 1, 1, 2048)
    monkeypatch.setattr(server, "observe_host", lambda **kwargs: host)
    route = routes.Route("cloudflare", "https://demo.example.org", "unknown", 8080, True)
    monkeypatch.setattr(routes, "discover", lambda: ([route], []))
    result = CliRunner().invoke(app, ["status"])
    assert "restricted paths" in result.output and route.url in result.output
    assert "Compose" in result.output and "unverified" in result.output
