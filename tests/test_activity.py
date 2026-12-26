import json
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

from minibox import activity, maintenance, remote, runtime, schedule


def test_private_bounded_concurrent_history(tmp_path, monkeypatch):
    monkeypatch.setenv("MINIBOX_ACTOR", "untrusted text")
    path = tmp_path / "activity.json"
    assert activity.recent(tmp_path) == [] and not path.exists()
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda i: activity.record(tmp_path, "linked", f"app-{i}"), range(100)))
    assert len({e["app"] for e in activity.recent(tmp_path)}) == 100
    activity.record(tmp_path, "stopped", "demo")
    rows = activity.recent(tmp_path)
    assert len(rows) == 100 and rows[0]["app"] == "demo"
    assert all(r["source"] == "cli" for r in rows)
    assert not path.stat().st_mode & 0o077
    path.write_text(
        json.dumps([{**rows[0], "detail": "raw output"}, {**rows[0], "app": "unsafe/"}, rows[0]])
    )
    assert activity.recent(tmp_path) == [rows[0]]
    path.write_text("{")
    assert activity.recent(tmp_path) == []
    activity.record(tmp_path, "deployed", "demo")
    assert len(activity.recent(tmp_path)) == 1


def test_scheduled_changes_only(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime, "ROOT", tmp_path)
    runtime.write(
        schedule.settings(), {"min_free": 1, "no_public": False, "required": [], "heartbeat": False}
    )

    def sample(status):
        report = {
            "apps": [{"name": "demo", "status": status}] if status else [],
            "issues": ["private error"] if status == "degraded" else [],
        }
        monkeypatch.setattr(maintenance, "monitor", Mock(return_value=report))
        schedule.sample()

    sample("running")
    assert not activity.recent(tmp_path)
    sample("degraded")
    sample("degraded")
    sample("running")
    sample("running")
    rows = activity.recent(tmp_path)
    assert [row["kind"] for row in rows] == ["clear", "healthy", "issues", "degraded"]
    assert all(row["source"] == "monitor" for row in rows)
    assert "private error" not in (tmp_path / "activity.json").read_text()
    sample("degraded")
    sample(None)
    assert [row["kind"] for row in activity.recent(tmp_path)].count("healthy") == 1


def test_agent_marker_over_ssh(monkeypatch):
    proc = Mock(returncode=0, stdout=b'{"status":"ok"}')
    run = Mock(return_value=proc)
    monkeypatch.setattr(remote.subprocess, "run", run)
    monkeypatch.setenv("MINIBOX_ACTOR", "agent")
    remote.call("home", "status")
    assert " MINIBOX_ACTOR=agent minibox " in run.call_args.args[0][-1]
    monkeypatch.setenv("MINIBOX_ACTOR", "unknown")
    remote.call("home", "status")
    assert "MINIBOX_ACTOR" not in run.call_args.args[0][-1]
