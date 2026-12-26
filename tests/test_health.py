"""One set of observations can drive every policy without a live Mac."""

from dataclasses import replace

import pytest

from minibox import checklist, checkup, health, maintenance

APP = health.AppState("demo", "local", "running", 128, project="version-one")
HOST = health.Host(health.DockerState(512, (APP,)), 20, 64, 300, 0.1, 8192)
STARTUP = health.Startup(sleep=0, autorestart=1, filevault=True, docker_at_login=True)
AUDIT = health.Audit(firewall="enabled", remote_login="disabled", permission_warnings=0)
PLAN = checklist.Plan(profile="dedicated", recovery=False)


def tasks(facts, plan=PLAN):
    rows, _ = checklist.build(facts, plan)
    return {row["id"]: row["status"] for row in rows}


@pytest.mark.parametrize(
    "status,error,ready,app_check",
    [
        ("running", None, "done", "done"),
        ("degraded", None, "done", "pending"),
        ("unknown", "offline", "pending", "blocked"),
    ],
)
def test_consistent_local_health(status, error, ready, app_check):
    engine = health.DockerState(None if error else 512, (replace(APP, status=status),), error)
    host = replace(HOST, engine=engine)
    facts = checklist.Observations(host, STARTUP, AUDIT, {})
    result = tasks(facts)
    assert result["docker.ready"] == ready
    assert result["app.demo"] == app_check
    check = checkup.evaluate(host, STARTUP, AUDIT, personal=False)
    issues = maintenance.monitor_issues(engine, 20, 5, False, ["demo"])
    assert bool(check["issues"]) == bool(issues) == (status != "running")
    assert len(check["issues"]) <= 1
    assert check["apps"] == host.overview()["apps"]
    assert "project" not in check["apps"][0]


def test_same_observations_can_be_evaluated_for_different_profiles():
    startup = replace(STARTUP, sleep=10, autorestart=None)
    facts = checklist.Observations(HOST, startup, AUDIT, {})
    dedicated = tasks(facts)
    assert dedicated["power.sleep"] == "pending"
    assert dedicated["power.autorestart"] == "unknown"
    assert "power.sleep" not in tasks(facts, checklist.Plan(profile="personal"))
    assert health.diagnose(HOST, startup, True)["changes"] == {}
    assert set(health.diagnose(HOST, startup, False)["changes"]) == {"sleep"}
    assert tasks(facts) == dedicated


def test_capacity_and_missing_app():
    engine = health.DockerState(64, (APP,))
    host = replace(HOST, engine=engine)
    result = tasks(checklist.Observations(host, STARTUP, AUDIT, {}))
    assert result["docker.capacity"] == "pending"
    assert "docker" in health.diagnose(host, STARTUP, False)["checks"]
    assert checkup.evaluate(host, STARTUP, AUDIT, False)["status"] == "issues"
    assert maintenance.monitor_issues(engine, 20, 5, False, ["other"]) == ["other missing"]


def test_sharing_and_acceptance_require_current_evidence():
    plan = checklist.Plan(profile="personal", domain=True, private=True)
    startup = replace(STARTUP, tailscale=True, cloudflared=True)
    facts = checklist.Observations(HOST, startup, AUDIT, {})
    unknown = tasks(facts, plan)
    assert unknown["private.connected"] == unknown["domain.certificate"] == "unknown"
    passed = checklist.Evidence(frozenset({"headless"}))
    updated = replace(facts, connected=True, certificate=False, evidence={"version-one": passed})
    current = tasks(updated, plan)
    assert current["private.connected"] == current["app.demo.headless"] == "done"
    assert current["domain.certificate"] == "pending"
    assert tasks(replace(updated, evidence={"old": passed}), plan)["app.demo.headless"] == "pending"
