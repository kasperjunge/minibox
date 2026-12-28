import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from minibox import activity, cloudflare, docker, reachability, runtime, tailscale
from minibox.cli import app

runner = CliRunner()
manifest = Path("minibox.yaml")


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(reachability, "public_dns", Mock(return_value="resolved"))
    monkeypatch.setattr(reachability, "local_dns", Mock(return_value="resolved"))
    monkeypatch.setattr(reachability, "https_status", Mock(return_value=200))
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


def test_lifecycle(monkeypatch):
    monkeypatch.setenv("MINIBOX_ACTOR", "agent")
    assert cli("init", "hello")["access"] == "local"
    assert "already exists" in cli("init", "hello", fail=True)["error"]
    preview = cli("deploy", "--dry-run")
    assert preview["status"] == "planned" and preview["url_provisional"]
    assert "provisional port" in runner.invoke(app, ["deploy", "--dry-run"]).output
    docker.compose.assert_not_called()
    docker.ensure_image.assert_not_called()
    assert activity.recent(runtime.ROOT) == []
    deployed = cli("deploy")
    reachability.public_dns.assert_not_called()
    assert deployed["url"].startswith("http://127.0.0.1:")
    preview = cli("deploy", "--dry-run")
    assert not preview["url_provisional"]
    assert preview["url"] == deployed["url"]
    assert cli("logs", "hello")["lines"] == []
    manifest.unlink()
    assert cli("stop", "hello")["status"] == "stopped"
    assert runtime.states() == []
    events = activity.recent(runtime.ROOT)
    assert [e["kind"] for e in events] == ["stopped", "deployed"]
    assert all(e["source"] == "agent" for e in events)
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
    protected = cli("deploy", "--protect", "demo.example.org")
    assert not protected["verification"]["live"]
    assert cloudflare.prepare.call_args.args[-2:] == ("demo", "a" * 64)


def test_serve():
    cli("init", "hello")
    manifest.write_text("name: hello\naccess: private\nhttps_port: 9999\n")
    assert "--share" in cli("deploy", fail=True)["error"]
    assert cli("deploy", "--share")["url"] == "https://test.ts.net:9999"
    tailscale.enable.assert_called_once()
    assert cli("stop", "hello", "--dry-run")["serve_port"] == 9999
    tailscale.disable.assert_not_called()
    cli("stop", "hello")
    tailscale.disable.assert_called_once_with(*tailscale.enable.call_args.args)


def test_failed_replacement_preserves_active_app():
    cli("init", "hello")
    old = cli("deploy")
    docker.probe.side_effect = RuntimeError("Not ready")
    assert "Not ready" in cli("deploy", fail=True)["error"]
    assert activity.recent(runtime.ROOT)[0]["kind"] == "deploy_failed"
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


@pytest.fixture
def ssh(monkeypatch):
    import shlex
    import subprocess

    def dispatch(args, *, input, **kwargs):
        assert args[0] == "ssh" and args[-2] == "mini"
        assert "-oStrictHostKeyChecking=yes" in args
        command = shlex.split(args[-1])
        assert command.pop(0) == "MINIBOX_LOCAL=1"
        actor = "agent" if command[1] == "MINIBOX_ACTOR=agent" else None
        if actor:
            command.pop(1)
        assert command[1] == "minibox"
        result = runner.invoke(
            app,
            command[2:],
            input=input,
            env={"MINIBOX_ACTOR": actor, "MINIBOX_LOCAL": "1"},
            catch_exceptions=False,
        )
        return subprocess.CompletedProcess(args, result.exit_code, result.stdout_bytes)

    transport = Mock(side_effect=dispatch)
    monkeypatch.setattr(subprocess, "run", transport)
    cli("server", "add", "home", "mini")
    return transport


def test_remote_static_lifecycle(ssh, monkeypatch):
    monkeypatch.setenv("MINIBOX_ACTOR", "agent")
    cli("init", "hello")
    Path("unrelated").write_text("excluded")
    args = ("deploy", "--server", "home")
    assert cli(*args, "--dry-run")["status"] == "planned"
    assert runtime.states() == []
    docker.compose.assert_not_called()
    row = cli(*args)
    assert activity.recent(runtime.ROOT)[0]["source"] == "agent"
    assert ssh.call_count == 3
    assert "--dry-run" in ssh.call_args_list[-2].args[0][-1]
    assert set(json.loads(ssh.call_args.kwargs["input"])["files"]) == {"index.html"}
    assert row["server"] == "home"
    assert (runtime.project_dir(row) / "public/index.html").exists()
    assert "Source" in cli("deploy", "--dry-run", fail=True)["error"]
    Path("public/index.html").write_text("new")
    new = cli(*args)
    assert (runtime.project_dir(new) / "public/index.html").read_text() == "new"
    assert not runtime.project_dir(row).exists()
    assert cli("logs", "hello", "--server", "home", "--gateway")["lines"] == []
    assert docker.compose.call_args.args[-1] == "gateway"


def test_remote_limits_and_permissions(ssh, monkeypatch):
    from minibox import bundle

    cli("init", "hello")
    args = ("deploy", "--server", "home")
    Path("public/.hidden").touch()
    assert "hidden" in cli(*args, fail=True)["error"]
    Path("public/.hidden").unlink()
    with monkeypatch.context() as context:
        context.setattr(bundle, "LIMIT", 2)
        assert "24 MiB" in cli(*args, fail=True)["error"]
    ssh.assert_not_called()
    manifest.write_text("name: hello\naccess: private\nhttps_port: 9443\n")
    assert "--share" in cli(*args, fail=True)["error"]
    assert cli(*args, "--share")["access"] == "private"
    with pytest.raises(ValueError, match="file path"):
        runtime.receive(json.dumps({"app": {"name": "demo"}, "files": {"../escape": ""}}).encode())


def test_remote_image_and_ssh_errors(ssh):
    cli("init", "hello", "--image", "demo:local")
    assert cli("deploy", "--server", "home")["status"] == "running"
    assert not json.loads(ssh.call_args.kwargs["input"])["files"]
    assert "already" in cli("server", "add", "home", "other", fail=True)["error"]
    assert "alias" in cli("server", "add", "new", "bad alias", fail=True)["error"]
    assert "Unknown" in cli("list", "--server", "unknown", fail=True)["error"]
    ssh.side_effect = None
    ssh.return_value = Mock(returncode=255)
    assert "SSH failed" in cli("server", "status", "--server", "home", fail=True)["error"]


def test_remote_acceptance(ssh):
    cli("init", "hello")
    row = cli("deploy", "--server", "home")
    docker.run.side_effect = None
    docker.run.return_value = f"{row['project']} app running\n{row['project']} gateway running"
    args = ("server", "test", "hello", "--server", "home")
    assert cli("list", "--server", "home")[0]["status"] == "running"
    assert "changed" in cli(*args, "--project", "stale", "--pass", "headless", fail=True)["error"]
    assert cli(*args)["passed"] == []
    assert cli(*args, "--project", row["project"], "--pass", "headless")["passed"] == ["headless"]
    assert cli(*args)["passed"] == ["headless"]
    assert cli(*args)["http"] == "passed"
    assert cli(*args, "--reset")["passed"] == []
    docker.wait_local.side_effect = RuntimeError("unreachable")
    assert "unreachable" in cli(*args, "--pass", "reboot", fail=True)["error"]
    docker.wait_local.side_effect = None
    assert cli(*args, "--pass", "headless")["passed"] == ["headless"]
    assert "listed" in cli(*args, "--pass", "private", fail=True)["error"]
    cli("deploy", "--server", "home")
    assert cli(*args)["passed"] == []
    assert "running" in cli(*args, "--pass", "docker", fail=True)["error"]


def test_remote_host_reports(ssh, monkeypatch):
    from minibox import server

    monkeypatch.setattr(server, "read", lambda *args: "")
    monkeypatch.setattr(server, "startup", lambda: None)
    docker.run.side_effect = None
    docker.run.return_value = ""
    assert cli("server", "status", "--server", "home")["apps"] == []
    assert cli("server", "doctor", "--server", "home", "--personal")["profile"] == "personal"


def test_source_recovery(tmp_path):
    cli("init", "hello")
    page = Path("public/index.html")
    page.write_text("before")
    assert cli("backup", "save")["name"] == "hello"
    assert not (tmp_path / "save").stat().st_mode & 0o077
    cli("backup", "save", fail=True)
    cli("backup", "public/save", fail=True)
    cli("restore", "save", "copy")
    assert Path("copy/public/index.html").read_text() == "before"
    cli("restore", "save", "copy", fail=True)
    page.write_text("after")
    old = cli("deploy")
    args = ("rollback", "hello", "save")
    assert cli(*args)["status"] == "planned"
    assert runtime.state("hello")["project"] == old["project"]
    docker.probe.side_effect = RuntimeError("unready")
    cli(*args, "--apply", fail=True)
    assert runtime.state("hello")["project"] == old["project"]
    docker.probe.side_effect = None
    row = cli(*args, "--apply")
    assert [e["kind"] for e in activity.recent(runtime.ROOT)] == [
        "rollback",
        "rollback_failed",
        "deployed",
    ]
    assert (runtime.project_dir(row) / "public/index.html").read_text() == "before"
    assert page.read_text() == "after"
    assert cli("deploy")["status"] == "running"


def test_recovery_access():
    cli("init", "hello")
    cli("backup", "local")
    manifest.write_text("name: hello\naccess: private\nhttps_port: 9443\n")
    cli("backup", "private")
    cli("deploy", "--share")
    assert "access changed" in cli("rollback", "hello", "local", "--apply", fail=True)["error"]
    assert "--share" in cli("rollback", "hello", "private", "--apply", fail=True)["error"]
    assert "different app" in cli("rollback", "other", "private", fail=True)["error"]
    assert cli("rollback", "hello", "private", "--share", "--apply")["access"] == "private"


def test_cleanup_staged_only():
    cli("init", "hello")
    row = cli("deploy")
    args = ("server", "cleanup", "hello")
    assert cli(*args)["status"] == "nothing pending"
    pending = runtime.directory("hello") / "pending.json"
    runtime.write(pending, row)
    docker.compose.reset_mock()
    assert "active" in cli(*args, "--apply", fail=True)["error"]
    staged = dict(row, project="hd-hello-00000000")
    runtime.project_dir(staged).mkdir()
    runtime.write(pending, staged)
    assert cli(*args)["status"] == "planned"
    docker.compose.assert_not_called()
    assert cli(*args, "--apply")["status"] == "removed"
    assert not pending.exists()
    assert runtime.project_dir(row).exists()
    tailscale.disable.assert_not_called()


def test_monitor(monkeypatch):
    from minibox import maintenance

    row = {
        "name": "demo",
        "access": "local",
        "status": "running",
        "engine": "test",
        "domain": None,
        "local_port": 8080,
        "project": "hd-demo-12345678",
        "budget_mb": 128,
    }
    monkeypatch.setattr(runtime, "listing", lambda stats=False: [row])
    monkeypatch.setattr(maintenance, "ping", Mock())
    args = ("server", "monitor", "--heartbeat", "--min-free-gib", "0")
    assert cli(*args, "--require", "demo")["heartbeat_sent"]
    assert cli(*args, "--require", "other", fail=True)["issues"] == ["other missing"]
    docker.wait_local.side_effect = RuntimeError("offline")
    assert cli(*args, fail=True)["issues"] == ["demo degraded"]
    row.update(access="public", domain=True)
    docker.compose.return_value = "healthy"
    assert cli(*args, "--no-public", fail=True)["issues"] == ["demo is public"]
    docker.compose.return_value = "unhealthy"
    assert cli(*args, fail=True)["issues"] == ["demo degraded"]
    maintenance.ping.assert_called_once()


def test_heartbeat_private(monkeypatch):
    from minibox import maintenance

    monkeypatch.setenv("MINIBOX_HEARTBEAT_URL", "https://example.invalid/check")
    connection = Mock()
    monkeypatch.setattr(maintenance, "HTTPSConnection", Mock(return_value=connection))
    connection.getresponse.return_value.status = 302
    with pytest.raises(RuntimeError, match="Heartbeat failed") as err:
        maintenance.ping()
    assert "example.invalid" not in str(err.value)
    connection.request.assert_called_once_with("GET", "/check")
    connection.close.assert_called_once()


def test_monitor_disk_and_docker_failure(monkeypatch):
    from minibox import maintenance

    monkeypatch.setattr(maintenance.shutil, "disk_usage", lambda path: Mock(free=1))
    monkeypatch.setattr(docker, "capacity", Mock(side_effect=RuntimeError("offline")))
    assert cli("server", "monitor", fail=True)["issues"] == ["Low disk space", "offline"]


def test_remote_reboot_evidence(ssh, monkeypatch):
    from uuid import uuid4

    from minibox import server

    cli("init", "hello")
    row = cli("deploy", "--server", "home")
    docker.run.side_effect = None
    docker.run.return_value = f"{row['project']} app running\n{row['project']} gateway running"
    args = ("server", "test", "hello", "--server", "home")
    monkeypatch.setattr(server, "read", Mock(return_value=str(uuid4())))
    assert "--begin-reboot" in cli(*args, "--pass", "reboot", fail=True)["error"]
    result = cli(*args, "--begin-reboot")
    assert result["reboot_pending"] and "boot" not in result
    assert "not restarted" in cli(*args, "--pass", "reboot", fail=True)["error"]
    server.read.return_value = str(uuid4())
    assert cli(*args, "--pass", "reboot")["passed"] == ["reboot"]
    assert not cli(*args)["reboot_pending"]
    assert not cli(*args, "--begin-reboot")["passed"]
    assert not cli(*args, "--reset")["reboot_pending"]


def test_legacy_manifest():
    legacy = Path("homedeploy.yaml")
    cli("init", "legacy")
    manifest.rename(legacy)
    assert cli("deploy", "--dry-run")["name"] == "legacy"
    assert "already exists" in cli("init", "hello", fail=True)["error"]
    manifest.write_text("name: current\n")
    assert cli("deploy", "--dry-run")["name"] == "current"


def test_recovery_over_ssh(ssh, monkeypatch):
    from uuid import uuid4

    from minibox import reboot, server

    monkeypatch.setattr(reboot, "gui_session", lambda: "absent")
    monkeypatch.setattr(server, "startup", lambda: False)
    boot = str(uuid4())
    monkeypatch.setattr(
        server, "read", lambda *args: boot if args[-1] == "kern.bootsessionuuid" else ""
    )
    args = ("server", "recovery", "--server", "home")
    docker.run.side_effect = None
    docker.run.return_value = ""
    assert "before restarting" in cli(*args, "check", fail=True)["error"]
    assert "at least one" in cli(*args, "begin", fail=True)["error"]
    cli("init", "hello")
    row = cli("deploy")

    def running(row):
        docker.run.return_value = f"{row['project']} app running\n{row['project']} gateway running"

    running(row)
    result = cli(*args, "begin")
    assert result["status"] == "baseline saved" and boot not in json.dumps(result)
    assert cli(*args, "check", fail=True)["status"] == "incomplete"
    boot = str(uuid4())
    docker.run.side_effect = RuntimeError("engine unavailable")
    assert "hello unknown" in cli(*args, "check", fail=True)["issues"]
    docker.run.side_effect = None
    assert cli(*args, "check")["status"] == "recovered"
    running(cli("deploy"))
    assert "hello was replaced since begin." in cli(*args, "check", fail=True)["issues"]
    cli("stop", "hello")
    assert "hello missing" in cli(*args, "check", fail=True)["issues"]


def test_start_desktop_guards(monkeypatch):
    from minibox import reboot

    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.setattr(docker, "check_local", Mock())
    with pytest.raises(ValueError, match="Sign in"):
        reboot.start_desktop("unknown", True)
    docker.check_local.assert_not_called()
    docker.run.side_effect = ["other"]
    with pytest.raises(ValueError, match="desktop-linux"):
        reboot.start_desktop("present", True)
    docker.run.side_effect = ["desktop-linux", '{"Status":"stopped"}']
    assert "would start" in reboot.start_desktop("present", False)
    docker.run.side_effect = ["desktop-linux", '{"Status":"starting"}']
    with pytest.raises(RuntimeError, match="confirmed"):
        reboot.start_desktop("present", True)
    docker.run.side_effect = ["desktop-linux", '{"Status":"running"}']
    assert reboot.start_desktop("present", True) == "already running"
    assert all(call.args[:2] != ("desktop", "start") for call in docker.run.call_args_list)
    docker.run.side_effect = ["desktop-linux", '{"Status":"stopped"}', ""]
    assert "started" in reboot.start_desktop("present", True)
    docker.run.assert_called_with("desktop", "start", "--timeout", "90", timeout=100)


def test_lima_isolated_and_remote(ssh):
    cli("init", "hello")
    desktop = cli("deploy")
    args = ("lima", "deploy", "--server", "home")
    assert cli(*args, "--dry-run")["status"] == "planned"
    guest = cli(*args)
    assert "minibox lima deploy" in ssh.call_args.args[0][-1]
    assert guest["project"] != desktop["project"]
    assert runtime.state("hello")["project"] == desktop["project"]
    docker.run.side_effect = None
    docker.run.return_value = ""
    assert cli("lima", "list")[0]["project"] == guest["project"]
    cli("lima", "stop", "hello")
    assert cli("lima", "list") == []
    assert runtime.state("hello")["project"] == desktop["project"]
    manifest.write_text("name: hello\naccess: private\nhttps_port: 9443\n")
    assert "local access" in cli("lima", "deploy", "--share", fail=True)["error"]
    tailscale.check.assert_not_called()


def test_lima_boot_drill(ssh, monkeypatch):
    from uuid import uuid4

    from minibox import lima, reboot, server

    monkeypatch.setattr(lima, "registration", lambda: "registered")
    monkeypatch.setattr(reboot, "gui_session", Mock(return_value="present"))
    monkeypatch.setattr(server, "startup", lambda: False)
    monkeypatch.setattr(server, "boot_session", Mock(return_value=str(uuid4())))
    monkeypatch.setattr(server, "read", lambda *args: "")
    cli("init", "hello")
    row = cli("lima", "deploy")
    docker.run.side_effect = None
    docker.run.return_value = f"{row['project']} app running\n{row['project']} gateway running"
    args = ("lima", "recovery", "--server", "home")
    assert cli(*args, "begin")["status"] == "baseline saved"
    assert not (runtime.ROOT / "reboot.json").exists()
    server.boot_session.return_value = str(uuid4())
    assert len(cli(*args, "check", fail=True)["issues"]) == 2
    monkeypatch.setattr(
        server, "read", lambda *args: args[-1] + " = {" if args[-1].startswith("system/") else ""
    )
    assert "desktop session" in cli(*args, "check", fail=True)["issues"][0]
    reboot.gui_session.return_value = "unknown"
    assert cli(*args, "check", fail=True)["status"] == "incomplete"
    reboot.gui_session.return_value = "absent"
    assert cli(*args, "check")["status"] == "recovered"


def test_remote_dns_delay_and_recheck(ssh):
    cli("init", "hello")
    manifest.write_text("name: hello\naccess: public\ndomain: demo.example.org\n")
    args = ("deploy", "--server", "home", "--publish", "demo.example.org")
    assert "verification" not in cli(*args, "--dry-run")
    reachability.public_dns.assert_not_called()
    reachability.local_dns.assert_not_called()
    reachability.local_dns.return_value = "unresolved"
    row = cli(*args)
    assert row["status"] == "running"
    assert row["verification"] == {
        "public_dns": "resolved",
        "local_dns": "unresolved",
        "https_status": None,
        "live": False,
    }
    reachability.public_dns.assert_called_once_with("demo.example.org")
    reachability.https_status.assert_not_called()
    assert "verification" not in runtime.state("hello")
    docker.run.side_effect = None
    docker.run.return_value = f"{row['project']} app running\n{row['project']} gateway running"
    retry = ["check", "hello", "--server", "home"]
    output = runner.invoke(app, retry).output
    assert "cached" in output and "minibox check hello --server home" in output
    reachability.local_dns.return_value = "resolved"
    assert cli(*retry)["verification"]["live"]
    cloudflare.publish.assert_called_once()


def test_remote_setup_checklist(ssh, monkeypatch):
    from minibox import maintenance, server

    monkeypatch.setattr(server, "read", lambda *args: "")
    monkeypatch.setattr(server, "startup", lambda: True)
    monkeypatch.setattr(server, "power", lambda: {"sleep": 0, "autorestart": 1})
    monkeypatch.setattr(
        maintenance,
        "audit",
        lambda: {"firewall": "enabled", "permission_warnings": 0, "remote_login": "unknown"},
    )
    docker.run.side_effect = None
    docker.run.return_value = ""
    result = cli("setup", "--server", "home", "--dedicated")
    assert result["server"] == "home" and result["profile"] == "dedicated"
    assert cli("check", "--server", "home")["profile"] == "dedicated"
    assert cli("setup", "next", "--server", "home")["next"]["id"] == "apps.first"
    Path("setup-plan.yaml").write_text("profile: personal\nrecovery: false\n")
    preview = cli("setup", "--server", "home", "--plan", "setup-plan.yaml", "--dry-run")
    assert preview["dry_run"] and preview["profile"] == "personal"
    assert cli("setup", "--server", "home")["profile"] == "dedicated"
    result = cli("setup", "--server", "home", "--plan", "setup-plan.yaml", "--export", "copy.yaml")
    assert result["profile"] == "personal" and not result["goals"]["recovery"]
    assert "setup-plan.yaml" not in ssh.call_args.args[0][-1]
    assert ssh.call_args.kwargs["input"] == Path("copy.yaml").read_bytes()


def test_public_commands_use_existing_remote_protocol(ssh, monkeypatch):
    monkeypatch.setattr("minibox.server.read", lambda *args: "")
    docker.run.side_effect = None
    docker.run.return_value = ""
    assert cli("status", "--server", "home")["apps"] == cli("list", "--server", "home") == []
    assert cli("connect", "home", "--dry-run") == cli("ssh", "home", "--dry-run")


def test_backup_and_ssh_share_source_format(ssh):
    cli("init", "hello")
    asset = Path("public/icon.bin")
    asset.write_bytes(bytes(range(256)))
    cli("backup", "site.backup")
    cli("deploy", "--server", "home", "--dry-run")
    assert Path("site.backup").read_bytes() == ssh.call_args.kwargs["input"]
    cli("restore", "site.backup", "restored")
    assert (Path("restored") / asset).read_bytes() == asset.read_bytes()


def test_status_and_app_checks(ssh, monkeypatch):
    monkeypatch.setattr("minibox.server.read", lambda *args: "")
    cli("init", "hello")
    row = cli("deploy")
    docker.run.side_effect = None
    docker.run.return_value = f"{row['project']} app running\n{row['project']} gateway running"
    for target in ([], ["--server", "home"]):
        snapshot = cli("status", "--watch", *target)
        assert snapshot["apps"][0]["url"] == row["url"]
        assert cli("check", "hello", *target)["http"] == "passed"
    manual = ("check", "hello", "--manual", "--server", "home")
    assert cli(*manual)["passed"] == []
    assert "error" in cli(*manual, "--project", "stale", "--pass", "headless", fail=True)
    assert cli(*manual, "--project", row["project"], "--pass", "headless")["passed"] == ["headless"]
    reachability.public_dns.assert_not_called()


def test_monitoring_and_security_checks(ssh, monkeypatch):
    monkeypatch.setattr("minibox.server.read", lambda *args: "")
    ping = Mock()
    monkeypatch.setattr("minibox.maintenance.ping", ping)
    docker.run.side_effect = None
    docker.run.return_value = ""
    for flags in (
        ["--heartbeat"],
        ["--manual"],
        ["hello", "--pass", "headless"],
        ["--security", "--strict"],
        ["hello", "--strict"],
    ):
        assert "error" in cli("check", *flags, fail=True)
    assert "firewall" in cli("check", "--security", "--server", "home")
    args = ("check", "--strict", "--server", "home", "--min-free-gib", "0")
    result = cli(*args, "--heartbeat", "--require", "missing", fail=True)
    assert result["issues"] and not result["heartbeat_sent"]
    assert not cli(*args)["heartbeat_sent"]
    ping.assert_not_called()
    assert cli(*args, "--heartbeat")["heartbeat_sent"]
    ping.assert_called_once()


def test_remote_deploy_rejects_changed_alias(ssh, monkeypatch):
    cli("init", "hello")
    monkeypatch.setattr("minibox.remote.ssh_alias", Mock(side_effect=["mini", "other"]))
    result = cli("deploy", "--server", "home", fail=True)
    assert "destination changed" in result["error"]
    assert ssh.call_count == 1
    docker.ensure_image.assert_not_called()
    assert runtime.states() == []


def test_remote_deploy_rejects_changed_engine(ssh, monkeypatch):
    cli("init", "hello")
    monkeypatch.setattr(docker, "engine_id", Mock(side_effect=["first", "second"]))
    result = cli("deploy", "--server", "home", fail=True)
    assert "engine changed" in result["error"]
    assert ssh.call_count == 2
    assert "--expected-engine=first" in ssh.call_args.args[0][-1]
    docker.ensure_image.assert_not_called()
    docker.compose.assert_not_called()
    assert runtime.states() == []


def test_remote_engine_switch_during_image_pull(ssh, monkeypatch):
    cli("init", "hello")
    monkeypatch.setattr(docker, "engine_id", Mock(side_effect=["first", "first", "second"]))
    discard = Mock()
    monkeypatch.setattr(runtime, "discard_pending", discard)
    assert "engine changed" in cli("deploy", "--server", "home", fail=True)["error"]
    assert docker.ensure_image.called
    discard.assert_not_called()
    docker.compose.assert_not_called()
    assert runtime.states() == []


def test_legacy_client_can_preview_but_cannot_apply_without_engine():
    from minibox import bundle

    cli("init", "hello")
    payload = bundle.pack(manifest).payload
    args = ["deploy", "--receive", "--json"]
    plan = runner.invoke(app, [*args, "--dry-run"], input=payload)
    assert json.loads(plan.stdout)["status"] == "planned"
    result = runner.invoke(app, args, input=payload)
    assert result.exit_code == 1
    assert "Update the Minibox client" in json.loads(result.stdout)["error"]
    docker.ensure_image.assert_not_called()
    assert runtime.states() == []


def test_legacy_server_deploy_preview_only(ssh):
    cli("init", "hello")
    args = ("deploy", "--server", "home")
    dispatch = ssh.side_effect

    def legacy(args, **kwargs):
        assert "--dry-run" in args[-1]
        response = dispatch(args, **kwargs)
        plan = json.loads(response.stdout)
        del plan["engine"]
        response.stdout = json.dumps(plan).encode()
        return response

    ssh.side_effect = legacy
    assert cli(*args, "--dry-run")["status"] == "planned"
    assert "Update Minibox on the server" in cli(*args, fail=True)["error"]
    assert ssh.call_count == 2
    assert runtime.states() == []


def test_old_server_status_matches_local_snapshot(ssh, monkeypatch):
    monkeypatch.setattr("minibox.server.read", lambda *args: "")
    cli("init", "hello")
    row = cli("deploy")
    docker.run.side_effect = None
    docker.run.return_value = f"{row['project']} app running\n{row['project']} gateway running"
    local = cli("status")
    old = json.loads(json.dumps(local))
    del old["apps"][0]["url"]
    ssh.side_effect = [
        Mock(returncode=0, stdout=json.dumps(old)),
        Mock(returncode=0, stdout=json.dumps([row])),
    ]
    assert cli("status", "--server", "home") == {**local, "server": "home"}
    assert ssh.call_args.args[0][-1].endswith("minibox list --json")


@pytest.mark.parametrize(
    "reply", [b"invalid", b"[]", b"{}", b'{"name":"other","status":"planned"}']
)
def test_invalid_remote_plan_never_applies(ssh, reply):
    cli("init", "hello")
    ssh.side_effect = None
    ssh.return_value = Mock(returncode=0, stdout=reply)
    assert "error" in cli("deploy", "--server", "home", fail=True)
    assert ssh.call_count == 1
    docker.ensure_image.assert_not_called()
    assert runtime.states() == []


def test_ssh_failure_after_preview_never_retries_locally(ssh):
    import subprocess

    cli("init", "hello")
    dispatch = ssh.side_effect

    def disconnected(args, **kwargs):
        if "--dry-run" in args[-1]:
            return dispatch(args, **kwargs)
        raise subprocess.TimeoutExpired(args, 600)

    ssh.side_effect = disconnected
    assert "SSH timed out" in cli("deploy", "--server", "home", fail=True)["error"]
    assert ssh.call_count == 2
    docker.ensure_image.assert_not_called()
    assert runtime.states() == []


def test_stop_preview_keeps_services_and_state():
    cli("init", "hello")
    row = cli("deploy")
    docker.compose.reset_mock()
    plan = cli("stop", "hello", "--dry-run")
    assert plan["status"] == "planned" and plan["projects"] == [row["project"]]
    assert runtime.state("hello")["project"] == row["project"]
    docker.compose.assert_not_called()
    tailscale.disable.assert_not_called()


@pytest.mark.parametrize(
    "args",
    [
        ["deploy", "--bad-flag"],
        ["open"],
        ["logs", "hello", "--lines", "oops"],
        ["setup", "invalid"],
        ["server", "schedule", "--minutes", "0"],
        ["unknown"],
    ],
)
def test_machine_usage_errors(args):
    result = runner.invoke(app, [*args, "--json"], catch_exceptions=False)
    assert result.exit_code == 2
    assert json.loads(result.stdout)["error"]
    assert not result.stderr


@pytest.mark.parametrize(
    "args",
    [
        ["server", "cleanup", "demo"],
        ["server", "schedule", "remove"],
        ["server", "recovery", "start-docker"],
        ["headless", "setup", "start"],
        ["rollback", "demo", "missing"],
        ["setup", "power", "--only", "sleep"],
    ],
)
def test_contradictory_modes_fail_before_dispatch(args):
    result = cli(*args, "--dry-run", "--apply", fail=True)
    assert "either --dry-run or --apply" in result["error"]
    docker.run.assert_not_called()


def test_linked_upgrade_and_rollback_preserve_existing_deployment(tmp_path, monkeypatch):
    from minibox import remote, schedule

    legacy = tmp_path / ".homedeploy"
    legacy.mkdir()
    monkeypatch.setattr(runtime, "ROOT", runtime.state_root(tmp_path))
    cli("init", "demo")
    original = Path("homedeploy.yaml")
    manifest.rename(original)
    row = cli("deploy")
    remote.add("home", "mini")
    runtime.write(schedule.settings(), {"minutes": 5})
    current = tmp_path / ".minibox"
    for linked in (True, False):
        if linked:
            current.symlink_to(legacy.name, target_is_directory=True)
            manifest.symlink_to(original)
        else:
            current.unlink()
            manifest.unlink()
        monkeypatch.setattr(runtime, "ROOT", runtime.state_root(tmp_path))
        assert runtime.ROOT == legacy
        assert runtime.state("demo")["project"] == row["project"]
        assert cli("deploy", "--dry-run")["local_port"] == row["local_port"]
        assert remote.ssh_alias("home") == "mini"
        assert json.loads(schedule.settings().read_text()) == {"minutes": 5}
    current.mkdir()
    assert runtime.state_root(tmp_path) == current


def test_dashboard_over_ssh(ssh, monkeypatch):
    from minibox import ui
    from minibox.targets import Destination

    rows = [
        {
            "name": access,
            "access": access,
            "container_status": "running",
            "url": "http://127.0.0.1:8080/"
            if access in ("local", "external")
            else "https://demo.example.org",
        }
        for access in ("local", "external", "public", "protected", "private")
    ]
    monkeypatch.setattr(
        ui,
        "snapshot",
        lambda: {
            "apps": rows,
            "checked_at": 1,
            "docker_ready": True,
            "issues": [],
            "review": [],
            "logs_enabled": True,
            "activity": [{"kind": "clear", "source": "monitor", "time": 1}, {"raw": "sensitive"}],
        },
    )
    report = cli("ui", "--server", "home")
    assert report["server"] == "home" and "logs_enabled" not in report
    assert [e["kind"] for e in report["activity"]] == ["clear"]
    assert [row["url"] for row in report["apps"]] == [None, None] + ["https://demo.example.org"] * 3
    assert ssh.call_args.args[0][-1].endswith("minibox ui --json")
    assert ssh.call_args.kwargs["timeout"] < 25
    logs = Mock(return_value={"lines": ["ERROR internal details"]})
    monkeypatch.setattr(Destination, "logs", logs)
    assert Destination("home").dashboard_logs("demo", True) == {
        "events": [{"label": "Error", "count": 1}],
        "lines": 1,
    }
    logs.assert_called_once_with("demo", 30, True)
    assert ssh.call_args.args[0][-1].endswith("minibox ui --json --summary-for=demo --gateway")


def test_dashboard_ssh_failure_never_uses_local_data(ssh, monkeypatch):
    from minibox import ui
    from minibox.targets import Destination

    monkeypatch.setattr(ui, "snapshot", Mock(side_effect=AssertionError))
    ssh.side_effect = None
    ssh.return_value = Mock(returncode=255)
    assert "SSH failed" in cli("ui", "--server", "home", fail=True)["error"]
    ssh.return_value = Mock(returncode=0, stdout=b'{"apps":[]}')
    assert "Update" in cli("ui", "--server", "home", fail=True)["error"]
    ssh.return_value = Mock(
        returncode=0, stdout=b'{"lines":1,"events":[{"label":"private","count":1}]}'
    )
    with pytest.raises(RuntimeError, match="category"):
        Destination("home").dashboard_logs("demo", False)
    ui.snapshot.assert_not_called()


def test_saved_default_and_overrides(ssh):
    assert cli("server", "list") == {"default": None, "servers": {"home": "mini"}}
    assert cli("server", "use", "home") == {"default": "home"}
    assert cli("server", "list")["default"] == "home"
    cli("server", "add", "other", "second")
    assert cli("connect", "--dry-run")["server"] == "home"
    assert cli("connect", "other", "--dry-run")["server"] == "other"
    docker.run.side_effect = None
    docker.run.return_value = ""
    assert cli("--local", "list") == []
    ssh.assert_not_called()
    assert cli("list") == []
    ssh.assert_called_once()
    assert "Unknown" in cli("list", "--server", "missing", fail=True)["error"]
    assert "Unknown" in cli("server", "use", "missing", fail=True)["error"]
    assert cli("server", "list")["default"] == "home"
    assert cli("server", "use", "--local") == {"default": None}
    assert cli("list") == []
    ssh.assert_called_once()


def test_default_remote_deployment_and_local_guards(ssh):
    cli("server", "use", "home")
    cli("init", "hello")
    assert cli("deploy", "--dry-run")["server"] == "home"
    assert runtime.states() == []
    row = cli("deploy")
    assert row["server"] == "home"
    docker.run.side_effect = None
    docker.run.return_value = f"{row['project']} app running\n{row['project']} gateway running"
    assert cli("logs", "hello")["lines"] == []
    assert cli("tunnel", "hello", "--dry-run")["server"] == "home"
    for args in [("open", "hello"), ("watch",), ("server", "compose", "hello")]:
        assert "--local" in cli(*args, "--dry-run", fail=True)["error"]
    assert cli("--local", "stop", "hello", "--dry-run")["name"] == "hello"


def test_invalid_default_never_runs_locally(ssh):
    cli("server", "use", "home")
    runtime.write(runtime.ROOT / "servers/home/target.json", {"alias": "changed"})
    for args in [[], ["list"], ["deploy", "--dry-run"]]:
        result = runner.invoke(app, [*args, "--json"])
        assert result.exit_code and "alias changed" in json.loads(result.stdout)["error"]
    docker.run.side_effect = None
    docker.run.return_value = ""
    assert cli("--local", "list") == []
    cli("server", "use", "--local")
    ssh.assert_not_called()


def test_discovery_only_lists_own_macs(monkeypatch):
    peer = {"UserID": 1, "OS": "macOS", "Online": True, "DNSName": "mini"}
    status = {
        "BackendState": "Running",
        "Self": {"UserID": 1},
        "Peer": {
            "a": peer,
            "b": dict(peer, UserID=2),
            "c": dict(peer, OS="iOS"),
            "d": dict(peer, DNSName="office", Online=False),
            "e": dict(peer, DNSName="-unsafe"),
        },
    }
    run = Mock(return_value=json.dumps(status))
    monkeypatch.setattr(tailscale, "_run", run)
    assert cli("server", "discover") == [
        {"host": "mini", "online": True},
        {"host": "office", "online": False},
    ]
    run.assert_called_once_with("status", "--json")
    run.return_value = "{}"
    assert "Tailscale" in cli("server", "discover", fail=True)["error"]


def test_local_agent_walkthrough_with_saved_server(ssh, monkeypatch):
    from minibox import dashboard, ui

    monkeypatch.setenv("MINIBOX_ACTOR", "agent")
    cli("server", "use", "home")
    monkeypatch.setattr(
        dashboard.server,
        "overview",
        lambda **kw: {"apps": [], "disk_free_gib": 25, "docker_error": None},
    )
    monkeypatch.setattr(docker, "check_local", lambda: None)
    monkeypatch.setattr(dashboard, "metrics", dict)
    monkeypatch.setattr(ui, "snapshot", lambda: {"apps": []})
    assert cli("--local", "ui")["apps"] == []
    result = runner.invoke(app, ["--local", "init", "focus", "--template", "focus"])
    assert "minibox --local deploy --dry-run --json" in " ".join(result.output.split())
    preview = cli("--local")["next"]["command"]
    assert preview == "minibox --local deploy --dry-run --json"
    plan = cli("--local", "deploy", "--dry-run")
    assert plan["status"] == "planned" and plan["access"] == "local" and "server" not in plan
    assert runtime.states() == [] and activity.recent(runtime.ROOT) == []
    row = cli("--local", "deploy")
    docker.run.side_effect = None
    docker.run.return_value = f"{row['project']} app running\n{row['project']} gateway running"
    assert cli("--local", "check", "focus")["http"] == "passed"
    assert cli("--local", "open", "focus", "--dry-run")["url"] == row["url"]
    assert cli("--local", "stop", "focus", "--dry-run")["projects"] == [row["project"]]
    assert [event["kind"] for event in activity.recent(runtime.ROOT)] == ["deployed"]
    assert cli("--local", "stop", "focus")["status"] == "stopped"
    assert cli("server", "list")["default"] == "home"
    assert Path("public/index.html").exists()
    ssh.assert_not_called()
    cloudflare.prepare.assert_not_called()
    tailscale.enable.assert_not_called()


@pytest.mark.parametrize("project", ["hd-other-12345678", None])
def test_stop_rejects_unrelated_or_duplicate_pending_project(project):
    cli("init", "hello")
    row = cli("deploy")
    pending = runtime.directory("hello") / "pending.json"
    runtime.write(pending, dict(row, project=project or row["project"]))
    docker.compose.reset_mock()
    for flags in [("--dry-run",), ()]:
        assert "project ID" in cli("stop", "hello", *flags, fail=True)["error"]
    docker.compose.assert_not_called()
    tailscale.disable.assert_not_called()
    assert pending.exists() and runtime.state("hello")["project"] == row["project"]


def test_stop_paired_mini(ssh):
    cli("server", "use", "home")
    cli("init", "hello")
    row = cli("deploy")
    ssh.reset_mock()
    docker.compose.reset_mock()
    plan = cli("stop", "hello", "--dry-run")
    assert plan["server"] == "home" and plan["projects"] == [row["project"]]
    ssh.assert_called_once()
    docker.compose.assert_not_called()
    ssh.reset_mock()
    assert "server" not in cli("--local", "stop", "hello", "--dry-run")
    ssh.assert_not_called()
    result = cli("stop", "hello")
    assert result["server"] == "home" and result["status"] == "stopped"
    assert ssh.call_count == 2 and "--dry-run" in ssh.call_args_list[0].args[0][-1]
    assert runtime.states() == []


@pytest.mark.parametrize("change", ["project", "foreign", "engine", "alias", "legacy", "ssh"])
def test_remote_stop_refuses_changes(ssh, change):
    cli("init", "hello")
    cli("deploy")
    docker.compose.reset_mock()
    dispatch = ssh.side_effect

    def changed(args, **kwargs):
        response = dispatch(args, **kwargs)
        if "--dry-run" in args[-1]:
            plan = json.loads(response.stdout)
            if change == "project":
                plan["projects"] = [
                    "hd-hello-ffffffff"
                    if plan["projects"] != ["hd-hello-ffffffff"]
                    else "hd-hello-00000000"
                ]
            elif change == "foreign":
                plan["projects"] = ["hd-other-12345678"]
            elif change == "engine":
                plan["engine"] = "other"
            elif change == "alias":
                runtime.write(runtime.ROOT / "servers/home/target.json", {"alias": "other"})
            elif change == "legacy":
                del plan["engine"]
            else:
                response.returncode = 255
            response.stdout = json.dumps(plan).encode()
        return response

    ssh.side_effect = changed
    ssh.reset_mock()
    assert "error" in cli("stop", "hello", "--server", "home", fail=True)
    if change == "foreign":
        ssh.assert_called_once()
    assert runtime.state("hello")["name"] == "hello"
    docker.compose.assert_not_called()
    tailscale.disable.assert_not_called()
