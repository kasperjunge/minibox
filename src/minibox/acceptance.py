"""Manual verification and evidence tied to a single deployment."""

import json

from . import activity, docker, runtime, server


def steps_for(access: str) -> dict:
    steps = {
        "headless": "Check the app with the display asleep.",
        "docker": "After a planned Docker restart, verify the app responds.",
        "reboot": "Use --begin-reboot before restarting, then check the app and record success.",
    }
    if access == "private":
        steps["private"] = "Open from an allowed tailnet device and verify denial off-tailnet."
    elif access == "protected":
        steps["signed-out"] = "In a fresh signed-out browser, verify the app is blocked."
        steps["authorized"] = "Sign in as an allowed viewer and verify the app loads."
    elif access == "public":
        steps["public"] = "Verify anonymous access from outside the home network."
    return steps


def load_progress(row: dict, reset: bool = False) -> dict:
    file = runtime.project_dir(row) / "acceptance.json"
    if not reset and file.exists():
        previous = json.loads(file.read_text())
        if previous["project"] == row["project"]:
            return previous
    return {"project": row["project"], "passed": []}


def check(
    name: str,
    passed: str | None,
    reset: bool,
    begin_reboot: bool = False,
    project: str | None = None,
) -> dict:
    docker.capacity()
    row = next((r for r in runtime.listing() if r["name"] == name), None)
    if not row:
        raise ValueError("No matching deployment.")
    if project is not None and row["project"] != project:
        raise RuntimeError("Deployment changed. Repeat the check on the current deployment.")
    if "compose_service" in row:
        if passed is not None or reset or begin_reboot:
            raise ValueError("Manual deployment evidence is unavailable for Compose links.")
        if runtime.health(row) != "running":
            raise RuntimeError("Compose health check failed.")
        return {**row, "http": "passed", "steps": {}, "passed": []}
    runtime.check_engine(row)
    http = "untested"
    if row["status"] == "running" and row["access"] in ("local", "private"):
        docker.wait_local(row["local_port"])
        http = "passed"
    steps = steps_for(row["access"])
    if (passed is not None and passed not in steps) or (
        (passed is not None or begin_reboot) and row["status"] != "running"
    ):
        raise ValueError("Choose a listed check on a running deployment.")
    with runtime.lock():
        if runtime.state(name)["project"] != row["project"]:
            raise RuntimeError("Deployment changed. Repeat the manual check.")
        file = runtime.project_dir(row) / "acceptance.json"
        progress = load_progress(row, reset)
        if begin_reboot or passed == "reboot":
            session = server.boot_session()
            if begin_reboot:
                progress["boot"] = session
                if "reboot" in progress["passed"]:
                    progress["passed"].remove("reboot")
            elif not progress.get("boot"):
                raise ValueError("Use --begin-reboot before restarting the Mac.")
            elif progress["boot"] == session:
                raise ValueError("The Mac has not restarted since --begin-reboot.")
            else:
                del progress["boot"]
        if passed is not None and passed not in progress["passed"]:
            progress["passed"].append(passed)
        if passed is not None or reset or begin_reboot:
            runtime.write(file, progress)
            if passed is not None or reset:
                activity.record(runtime.ROOT, "check_reset" if reset else "check_recorded", name)
    progress["reboot_pending"] = progress.pop("boot", None) is not None
    return {**progress, "http": http, "steps": steps, "url": row["url"], "status": row["status"]}
