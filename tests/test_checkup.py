import json
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from minibox import acceptance, activity, docker, maintenance, remote, runtime, server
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
    setup_report("--dedicated")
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


def setup_report(*args):
    result = runner.invoke(app, ["setup", *args, "--json"], catch_exceptions=False)
    assert result.exit_code == 0, result.output
    return json.loads(result.output)


def test_setup_saves_profile_and_rechecks_power(monkeypatch):
    assert setup_report()["next"]["id"] == "apps.first"
    initial = setup_report("--dedicated")
    assert initial["next"]["id"] == "apps.first"
    monkeypatch.setattr(server, "power", lambda: {"sleep": 10})
    resumed = setup_report()
    assert resumed["profile"] == "dedicated"
    assert resumed["reopened"] == ["power.sleep", "power.autorestart"]
    assert resumed["next"]["id"] == "power.sleep"
    assert resumed["tasks"][1]["status"] == "unknown"
    assert setup_report("next", "--personal")["next"]["id"] == "apps.first"
    assert setup_report()["profile"] == "personal"
    assert runner.invoke(app, ["setup", "--personal", "--dedicated"]).exit_code == 1


def test_setup_blocks_dependent_work(host, monkeypatch):
    host["firewall"] = "unknown"
    monkeypatch.setattr(server, "startup", lambda: None)
    docker.capacity.side_effect = RuntimeError("offline")
    result = setup_report()
    assert result["next"]["id"] == "docker.ready"
    assert [t["status"] for t in result["tasks"]] == ["pending", "blocked", "blocked"]
    assert len(result["review"]) == 2
    assert "docker.ready" in result["tasks"][1]["requires"]
    assert "Docker and Compose" in runner.invoke(app, ["setup", "next"]).output


def test_setup_evidence_follows_deployment_and_health():
    row = deployment(project="hd-blog-12345678", url="local")
    runtime.listing.return_value = [row]
    runtime.project_dir(row).mkdir(parents=True)
    runtime.write(runtime.directory("blog") / "state.json", row)
    task = setup_report()["next"]
    assert task["verification"] == "manual"
    assert (task["app"], task["project"], task["step"]) == ("blog", row["project"], "headless")
    for step in ("headless", "docker"):
        acceptance.check("blog", step, False)
    assert "--begin-reboot" in setup_report()["next"]["instruction"]
    runtime.write(
        runtime.project_dir(row) / "acceptance.json",
        {"project": row["project"], "passed": ["headless", "docker", "reboot"]},
    )
    result = setup_report()
    assert result["status"] == "complete" and result["next"] is None
    assert result["progress"]["completed"] == result["progress"]["total"]
    docker.wait_local.side_effect = RuntimeError("down")
    degraded = setup_report()
    assert degraded["next"]["id"] == "app.blog"
    assert degraded["tasks"][-1]["status"] == "blocked"
    docker.wait_local.side_effect = None
    assert setup_report()["status"] == "complete"
    row.update(project="hd-blog-87654321", access="private")
    runtime.write(runtime.directory("blog") / "state.json", row)
    replaced = setup_report()
    assert replaced["next"]["id"] == "app.blog.headless"
    assert replaced["tasks"][-1]["id"] == "app.blog.private"
    assert [row["kind"] for row in activity.recent(runtime.ROOT)] == [
        "check_recorded",
        "check_recorded",
        "preferences",
    ]


def test_invalid_setup_snapshot_is_preserved():
    path = runtime.ROOT / "setup.json"
    path.write_text("[]")
    result = runner.invoke(app, ["setup", "--json"])
    assert result.exit_code == 1 and "Invalid setup" in result.output
    assert path.read_text() == "[]"


def test_guide_roundtrip_and_persistence(tmp_path, monkeypatch):
    import yaml

    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    export = tmp_path / "plan.yaml"
    args = ["setup", "guide", "--export", str(export)]
    result = runner.invoke(app, args, input="y\ny\ny\ny\nn\ny\n", catch_exceptions=False)
    assert result.exit_code == 0, result.output
    assert yaml.safe_load(export.read_text()) == {
        "profile": "dedicated",
        "ssh": True,
        "private": True,
        "domain": True,
        "recovery": False,
    }
    saved = setup_report()
    tasks = {t["id"]: t["status"] for t in saved["tasks"]}
    assert tasks["ssh.login"] == "pending"
    assert tasks["private.connected"] == tasks["domain.certificate"] == "blocked"
    assert setup_report("--personal")["goals"] == saved["goals"]
    assert setup_report("--plan", str(export))["profile"] == "dedicated"
    assert runner.invoke(app, args).exit_code == 1
    assert setup_report()["goals"] == saved["goals"]


def test_guide_cancel_and_json_do_not_save():
    result = runner.invoke(app, ["setup", "guide"], input="n\nn\nn\nn\nn\nn\n")
    assert result.exit_code == 1
    result = runner.invoke(app, ["setup", "guide", "--json"])
    assert result.exit_code == 1 and "--plan" in json.loads(result.output)["error"]
    assert not (runtime.ROOT / "setup.json").exists()


@pytest.mark.parametrize(
    "extra",
    [
        "private: false\nprivate: true",
        "domain: [true]",
        "completed: done",
        "ssh: 'true'",
        "profile: dedicated",
        "recovery: 1",
    ],
)
def test_bad_plan_cannot_replace_saved_preferences(extra, tmp_path):
    setup_report("--dedicated")
    path = tmp_path / "bad.yaml"
    path.write_text(f"profile: personal\n{extra}\n")
    result = runner.invoke(app, ["setup", "--plan", str(path), "--json"])
    assert result.exit_code == 1 and "error" in json.loads(result.output)
    assert setup_report()["profile"] == "dedicated"


def test_recovery_optional_access_still_required(tmp_path, monkeypatch):
    row = deployment(project="hd-blog-12345678", access="private")
    runtime.listing.return_value = [row]
    runtime.project_dir(row).mkdir(parents=True)
    runtime.write(runtime.directory("blog") / "state.json", row)
    path = tmp_path / "plan.yaml"
    path.write_text("profile: personal\nprivate: true\nrecovery: false\n")
    monkeypatch.setattr(server.shutil, "which", lambda tool: tool)
    monkeypatch.setattr(
        server, "read", lambda *args: '{"BackendState":"Running"}' if args[0] == "tailscale" else ""
    )
    result = setup_report("--plan", str(path))
    assert result["next"]["id"] == "app.blog.private"
    assert "app.blog.reboot" not in {t["id"] for t in result["tasks"]}
    assert setup_report()["next"]["id"] == "app.blog.private"


def test_preview_preserves_preferences_and_reopened_tasks(tmp_path, monkeypatch):
    snapshot = tmp_path / "setup.json"
    assert setup_report("--dry-run")["dry_run"]
    assert not snapshot.exists()
    setup_report("--dedicated")
    original = snapshot.read_bytes()
    monkeypatch.setattr(server, "power", lambda: {"sleep": 10, "autorestart": 1})
    plan = tmp_path / "preview.yaml"
    plan.write_text("profile: personal\nrecovery: false\n")
    preview = setup_report("--plan", str(plan), "--dry-run")
    assert preview["profile"] == "personal" and not preview["goals"]["recovery"]
    assert setup_report("next", "--dry-run")["reopened"] == ["power.sleep"]
    assert snapshot.read_bytes() == original
    assert setup_report()["reopened"] == ["power.sleep"]
    assert not setup_report()["reopened"]
    for flags in (["guide"], ["--export", str(tmp_path / "export.yaml")]):
        assert runner.invoke(app, ["setup", "--dry-run", *flags]).exit_code == 1
    assert not (tmp_path / "export.yaml").exists()


def test_check_preserves_checkup_json_and_exit_code():
    for fail in (False, True):
        if fail:
            docker.capacity.side_effect = RuntimeError("offline")
        result = runner.invoke(app, ["check", "--json"])
        assert result.exit_code == int(fail)
        assert json.loads(result.output) == report(fail=fail)


def test_light_overview_and_single_setup_sample(monkeypatch):
    row = deployment(project="hd-blog-12345678")
    runtime.listing.return_value = [row]
    monkeypatch.setattr(runtime, "state", Mock(side_effect=AssertionError))
    server.overview(stats=True)
    docker.wait_local.assert_not_called()
    server.read.assert_called()
    assert not any(c.args[0] == "tailscale" for c in server.read.call_args_list)
    runtime.listing.reset_mock()
    docker.capacity.reset_mock()
    assert setup_report("--dry-run")["next"]["app"] == "blog"
    runtime.listing.assert_called_once()
    docker.capacity.assert_called_once()
    docker.wait_local.assert_called_once()
    assert not any(c.args[0] == "tailscale" for c in server.read.call_args_list)


def test_web_dashboard_distinguishes_container_and_probe_failure(monkeypatch):
    from minibox import ui

    monkeypatch.setattr(ui.dashboard, "metrics", dict)
    runtime.listing.return_value = [deployment(), deployment(name="other", status="degraded")]
    docker.wait_local.side_effect = RuntimeError("unreachable")
    first, second = ui.snapshot()["apps"]
    assert first["status"] == second["status"] == "degraded"
    assert first["container_status"] == "running"
    assert second["container_status"] == "degraded"
    docker.wait_local.assert_called_once()


def test_dashboard_follows_manual_evidence_without_saving(monkeypatch):
    from minibox import ui

    monkeypatch.setattr(ui.dashboard, "metrics", dict)
    runtime.listing.return_value = [deployment(project="hd-blog-12345678")]
    saved = runtime.ROOT / "setup.json"
    saved.write_text(json.dumps({"profile": "dedicated", "completed": ["app.blog.headless"]}))
    evidence = Mock(return_value={"passed": []})
    monkeypatch.setattr(acceptance, "load_progress", evidence)
    monkeypatch.setattr(runtime, "write", Mock(side_effect=AssertionError))
    setup = ui.snapshot()["setup"]
    assert setup["profile"] == "dedicated" and setup["dry_run"]
    assert setup["reopened"] == [setup["next"]] == ["app.blog.headless"]
    assert "hd-blog" not in json.dumps(setup)
    assert setup["tasks"][-1]["verification"] == "manual"
    assert setup["tasks"][-1]["requires"] == ["app.blog"]
    docker.wait_local.assert_called_once()
    evidence.return_value = {"passed": ["headless", "docker", "reboot"]}
    updated = ui.snapshot()["setup"]
    assert updated["next"] is None and not updated["reopened"]
    assert updated["progress"]["completed"] == setup["progress"]["completed"] + 3
    assert updated["status"] == "complete"
    evidence.side_effect = ValueError("private detail")
    report = ui.snapshot()
    assert report["setup"] is None and report["apps"][0]["status"] == "running"
    assert "private detail" not in json.dumps(report)
