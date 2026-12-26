"""Recompute readiness on each visit. Only manual evidence survives a failed probe."""

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from . import maintenance, remote, runtime, server
from .config import flat_yaml

TITLES = {
    "headless": "Use with display asleep",
    "docker": "Check after Docker restart",
    "reboot": "Check after Mac restart",
    "private": "Verify tailnet access",
    "signed-out": "Verify signed-out denial",
    "authorized": "Verify authorized access",
    "public": "Verify public access",
}


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    profile: Literal["personal", "dedicated"]
    ssh: bool = False
    private: bool = False
    domain: bool = False
    recovery: bool = True


def parse(raw: str) -> Plan:
    return Plan.model_validate(flat_yaml(raw))


def saved_state() -> dict:
    path = runtime.ROOT / "setup.json"
    saved = json.loads(path.read_text()) if path.exists() else {}
    if (
        not isinstance(saved, dict)
        or saved.get("profile", "personal") not in ("personal", "dedicated")
        or not isinstance(saved.get("completed", []), list)
    ):
        raise ValueError("Invalid setup.json. Check the saved checklist.")
    return saved


def preferences(saved: dict) -> Plan:
    goals = saved.get("goals", {})
    if not isinstance(goals, dict) or "profile" in goals:
        raise ValueError("Invalid setup goals.")
    return Plan.model_validate({"profile": saved.get("profile", "personal"), **goals})


def collect(profile: str | None = None, plan: Plan | None = None, *, dry_run: bool = False) -> dict:
    with runtime.lock():
        path = runtime.ROOT / "setup.json"
        saved = saved_state()
        plan = plan or preferences(saved)
        profile = profile or plan.profile
        goals = plan.model_dump(exclude={"profile"})
        host = server.diagnose(profile == "personal", probe=True)
        tasks, review = build(host, maintenance.audit(), plan)
        completed = [task["id"] for task in tasks if task["status"] == "done"]
        snapshot = {"profile": profile, "goals": goals, "completed": completed}
        if not dry_run and snapshot != saved:
            runtime.write(path, snapshot)
        remaining = [t for t in tasks if t["status"] != "done"]
        return {
            "dry_run": dry_run,
            "profile": profile,
            "goals": goals,
            "status": "incomplete" if remaining else "complete",
            "progress": {"completed": len(completed), "total": len(tasks)},
            "tasks": tasks,
            "review": review,
            "next": next((t for t in remaining if t["status"] != "blocked"), None),
            "reopened": [t["id"] for t in remaining if t["id"] in saved.get("completed", [])],
        }


def build(host: dict, audit: dict, plan: Plan) -> tuple[list[dict], list[str]]:
    tasks = []
    done = set()

    def add(key, title, observed, instruction, kind="automatic", requires=()):
        status = "unknown" if observed is None else "done" if observed else "pending"
        if not done.issuperset(requires):
            status = "blocked"
        if status == "done":
            done.add(key)
        tasks.append(
            {
                "id": key,
                "title": title,
                "status": status,
                "verification": kind,
                "requires": list(requires),
                "instruction": instruction,
            }
        )

    checks = host["checks"]
    if host["profile"] == "dedicated":
        for key, title in (
            ("sleep", "Prevent idle sleep on AC"),
            ("autorestart", "Restart after power loss"),
        ):
            check = checks[key]
            add(
                f"power.{key}",
                title,
                None if check["status"] == "unknown" else check["status"] == "ok",
                check["message"]
                + f" Preview with minibox server setup --dedicated --only {key} --dry-run --json.",
            )
    review = []
    if checks["filevault"]["value"] is not True:
        review.append(checks["filevault"]["message"])
    if audit["firewall"] != "enabled":
        review.append("Review Firewall in System Settings > Network.")
    if audit["permission_warnings"]:
        review.append("Check file permissions with minibox server audit.")
    add(
        "docker.ready",
        "Docker and Compose ready",
        not host["docker_error"],
        "Start Docker Desktop and run minibox doctor on the host.",
    )
    add(
        "docker.capacity",
        "App limits fit Docker memory",
        host["docker_mb"] is not None and host["limits_mb"] <= host["docker_mb"],
        "Review Docker resources and app limits.",
        requires=("docker.ready",),
    )
    if host["profile"] == "personal":
        if checks["docker_at_login"]["value"] is not True:
            review.append(checks["docker_at_login"]["message"])
    else:
        add(
            "docker.login",
            "Docker starts at sign-in",
            checks["docker_at_login"]["value"],
            checks["docker_at_login"]["message"],
        )
    if plan.ssh:
        login = audit["remote_login"]
        add(
            "ssh.login",
            "Remote Login enabled",
            None if login == "unknown" else login == "enabled",
            "Check System Settings > General > Sharing > Remote Login. Limit access to the hosting account.",
        )
        review.append(
            "From your laptop, verify the SSH host key and run minibox server status --server ALIAS."
        )
    if plan.private:
        add(
            "private.cli",
            "Tailscale CLI installed",
            checks["tailscale"]["value"],
            "Install Tailscale, enable its CLI and connect the Mac to your tailnet.",
        )
        connected = None
        if checks["tailscale"]["value"]:
            try:
                status = json.loads(server.read("tailscale", "status", "--json"))
                connected = status["BackendState"] == "Running"
            except (ValueError, KeyError, TypeError):
                pass
        add(
            "private.connected",
            "Connected to Tailscale",
            connected,
            "Check tailscale status and sign in to the intended tailnet.",
            requires=("private.cli",),
        )
        review.append("Review tailnet grants, enable HTTPS and check tailscale serve status.")
    if plan.domain:
        add(
            "domain.cli",
            "Cloudflare tunnel CLI installed",
            checks["cloudflared"]["value"],
            "Install cloudflared on the hosting Mac.",
        )
        add(
            "domain.certificate",
            "Cloudflare login certificate present",
            (Path.home() / ".cloudflared/cert.pem").is_file(),
            "Use cloudflared tunnel login for the intended zone. Verify the hostname and audience separately.",
            requires=("domain.cli",),
        )
    if plan.private or plan.domain:
        review.append(
            "Sharing goals only check prerequisites. Confirm the audience before sharing an app."
        )
    add(
        "apps.first",
        "Deploy a first app",
        bool(host["apps"]),
        "Choose a project or starter. Preview with minibox deploy --dry-run --json before deploying.",
        requires=("docker.capacity",),
    )
    apps = sorted(host["apps"], key=lambda a: a["name"])
    for app in apps:
        name = app["name"]
        key = f"app.{name}"
        add(
            key,
            f"{name} · {'tunnel' if app['access'] in ('public', 'protected') else 'gateway'} health",
            app["status"] == "running",
            f"Inspect minibox logs {name} and minibox logs {name} --gateway.",
            requires=("apps.first",),
        )
    for app in apps:
        name = app["name"]
        key = f"app.{name}"
        progress = remote.acceptance_progress(runtime.state(name))
        for step, instruction in remote.acceptance_steps(app["access"]).items():
            if step in ("headless", "docker", "reboot") and not plan.recovery:
                continue
            if step == "reboot":
                instruction = (
                    "Boot session saved. After the planned reboot, verify the app responds."
                    if progress.get("boot")
                    else f"Run minibox server test {name} --begin-reboot before a planned reboot. Check the app afterwards."
                )
            add(
                f"{key}.{step}",
                f"{name} · {TITLES[step]}",
                step in progress["passed"],
                f"{instruction} After verifying, record with minibox server test {name} --pass {step}.",
                "manual",
                (key,),
            )
            tasks[-1].update(app=name, project=progress["project"], step=step)
    return tasks, review


def summary(report: dict, next_only: bool) -> str:
    count = report["progress"]
    lines = [
        f"{report['profile'].capitalize()} Mac · {count['completed']}/{count['total']} complete"
    ]
    goals = [key for key, enabled in report["goals"].items() if enabled]
    lines.append("Goals · " + ", ".join(["hosting", *goals]))
    if report.get("dry_run"):
        lines.insert(0, "Preview only · checklist unchanged")
    if report["reopened"]:
        lines.append("Reopened since last check · " + ", ".join(report["reopened"]))
    if not next_only:
        for task in report["tasks"]:
            lines.append(f"{task['status']:8} {task['title']}")
        lines.extend(f"Review · {item}" for item in report["review"])
    if task := report["next"]:
        lines.extend([f"Next · {task['title']}", task["instruction"]])
    else:
        lines.append("All required setup checks complete.")
    return "\n".join(lines)
