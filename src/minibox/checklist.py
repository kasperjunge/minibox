"""Recompute readiness on each visit. Only manual evidence survives a failed probe."""

import json

from . import maintenance, remote, runtime, server

TITLES = {
    "headless": "Use with display asleep",
    "docker": "Check after Docker restart",
    "reboot": "Check after Mac restart",
    "private": "Verify tailnet access",
    "signed-out": "Verify signed-out denial",
    "authorized": "Verify authorized access",
    "public": "Verify public access",
}


def collect(profile: str | None = None) -> dict:
    with runtime.lock():
        path = runtime.ROOT / "setup.json"
        saved = json.loads(path.read_text()) if path.exists() else {}
        if (
            not isinstance(saved, dict)
            or saved.get("profile", "personal") not in ("personal", "dedicated")
            or not isinstance(saved.get("completed", []), list)
        ):
            raise ValueError("Invalid setup.json. Check the saved checklist.")
        profile = profile or saved.get("profile", "personal")
        host = server.diagnose(profile == "personal", probe=True)
        tasks, review = build(host, maintenance.audit())
        completed = [task["id"] for task in tasks if task["status"] == "done"]
        snapshot = {"profile": profile, "completed": completed}
        if snapshot != saved:
            runtime.write(path, snapshot)
        remaining = [t for t in tasks if t["status"] != "done"]
        return {
            "profile": profile,
            "status": "incomplete" if remaining else "complete",
            "progress": {"completed": len(completed), "total": len(tasks)},
            "tasks": tasks,
            "review": review,
            "next": next((t for t in remaining if t["status"] != "blocked"), None),
            "reopened": [t["id"] for t in remaining if t["id"] in saved.get("completed", [])],
        }


def build(host: dict, audit: dict) -> tuple[list[dict], list[str]]:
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
                + " Preview with minibox server setup --dedicated --dry-run --json.",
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
    return tasks, review


def summary(report: dict, next_only: bool) -> str:
    count = report["progress"]
    lines = [
        f"{report['profile'].capitalize()} Mac · {count['completed']}/{count['total']} complete"
    ]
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
