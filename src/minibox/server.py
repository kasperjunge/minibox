"""Read host readiness independently of Docker availability."""

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from uuid import UUID

from . import docker, health, inventory, lima, linked, runtime
from .health import PMSET, POWER


def read(*args: str) -> str:
    try:
        return subprocess.run(
            args,
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
            stdin=subprocess.DEVNULL,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def power() -> dict[str, int]:
    if sys.platform != "darwin":
        return {}
    values = {}
    ac = False
    for line in read(PMSET, "-g", "custom").splitlines():
        if line.strip().endswith(":"):
            ac = line.strip() == "AC Power:"
        match = re.fullmatch(r"\s*(sleep|autorestart)\s+(\d{1,6})\s*", line)
        if ac and match:
            key, raw = match.groups()
            if key == "sleep" or raw in ("0", "1"):
                values[key] = int(raw)
    return values


def boot_session() -> str:
    try:
        return str(UUID(read("/usr/sbin/sysctl", "-n", "kern.bootsessionuuid")))
    except ValueError as exc:
        raise RuntimeError("Cannot verify the Mac boot session.") from exc


def filevault() -> bool | None:
    vault = read("/usr/bin/fdesetup", "status").splitlines()
    return {"FileVault is On.": True, "FileVault is Off.": False}.get(vault[0] if vault else "")


def startup() -> bool | None:
    folder = Path.home() / "Library/Group Containers/group.com.docker"
    for filename in ("settings-store.json", "settings.json"):
        try:
            settings = json.loads((folder / filename).read_bytes())
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            return None
        if isinstance(settings, dict):
            value = settings.get("AutoStart", settings.get("autoStart"))
            if isinstance(value, bool):
                return value
        break
    return None


def observe_docker(*, stats: bool = False, probe: bool = False) -> health.DockerState:
    capacity = None
    error = None
    try:
        capacity = docker.capacity()
        rows = runtime.listing(stats)
    except (OSError, RuntimeError) as exc:
        error = str(exc)
        rows = runtime.states()
    apps = []
    for row in rows:
        status = "unknown" if error is not None else runtime.health(row) if probe else row["status"]
        route_port = None
        if not error and row.get("route_service") and row["status"] == "running":
            try:
                route_port = linked.inspect_service(
                    row["compose_project"], row["route_service"], row["engine"]
                )["port"]
            except (OSError, RuntimeError, ValueError):
                # Proxy availability is independent of the app's health probe.
                pass
        apps.append(
            health.AppState(
                name=row["name"],
                access=row["access"],
                status=status,
                budget_mb=row["budget_mb"],
                used_mb=row.get("used_mb"),
                project=row.get("project"),
                url=row.get("url"),
                local_port=row.get("local_port"),
                route_port=route_port,
                route_service=row.get("route_service"),
                container_status=row.get("status", "unknown") if error is None else "unknown",
            )
        )
    return health.DockerState(capacity, tuple(apps), error)


def observe_host(*, stats: bool = False, probe: bool = False) -> health.Host:
    disk = shutil.disk_usage(Path.home())
    boot = re.search(r"sec = (\d+),", read("/usr/sbin/sysctl", "-n", "kern.boottime"))
    memory = read("/usr/sbin/sysctl", "-n", "hw.memsize")
    return health.Host(
        uptime_seconds=int(time.time()) - int(boot[1]) if boot else None,
        load_1m=round(os.getloadavg()[0], 2),
        memory_mb=int(memory) // 2**20 if memory.isdecimal() else None,
        disk_free_gib=round(disk.free / 2**30, 1),
        disk_total_gib=round(disk.total / 2**30, 1),
        engine=observe_docker(stats=stats, probe=probe),
    )


def observe_startup() -> health.Startup:
    current = power()
    headless = lima.active.get()
    return health.Startup(
        sleep=current.get("sleep"),
        autorestart=current.get("autorestart"),
        filevault=filevault(),
        docker_at_login=None if headless else startup(),
        headless=headless,
        tailscale=not headless and bool(shutil.which("tailscale")),
        cloudflared=not headless and bool(shutil.which("cloudflared")),
    )


def overview(stats: bool = False, *, probe: bool = False) -> dict:
    return inventory.overview(observe_host(stats=stats, probe=probe), include_urls=False)


def diagnose(personal: bool = False, *, probe: bool = False) -> dict:
    return health.diagnose(observe_host(probe=probe), observe_startup(), personal)


def apply(changes: dict) -> dict:
    """Only apply the reviewed AC settings. Report partial changes even on failure."""
    before = power()
    if any(before.get(key) != change["before"] for key, change in changes.items()):
        raise RuntimeError("Power settings changed. Preview setup again.")
    args = ["/usr/bin/sudo", "-n", PMSET, "-c"]
    for key in changes:
        args.extend([key, str(POWER[key][0])])
    try:
        subprocess.run(args, check=True, timeout=90, capture_output=True)
        error = None
    except (OSError, subprocess.SubprocessError):
        error = "Could not apply power settings. Check administrator authorization with sudo -v."
    after = power()
    verified = {key: after.get(key) for key in changes}
    if not error and any(verified[key] != change["after"] for key, change in changes.items()):
        error = "Could not verify all power settings. Run server doctor."
    return {"observed": verified, "error": error}


def setup_plan(personal: bool, only: str | None = None) -> dict:
    report = diagnose(personal)
    if only is not None:
        if report["checks"][only]["status"] == "unknown":
            raise ValueError(f"Cannot verify {only}. Review Energy settings on the Mac.")
        report["changes"] = {k: v for k, v in report["changes"].items() if k == only}
    changes = report["changes"]
    plan = lima.onboarding() if lima.active.get() else None
    report["deploy_command"] = "minibox headless deploy" if lima.active.get() else "minibox deploy"
    if plan:
        report["before_login"] = plan
        if plan["state"]["socket_present"] and report["docker_error"]:
            plan["blockers"].append("Check the existing VM with minibox headless setup.")
    pending = bool(changes or (plan and plan["steps"]))
    blocked = bool(plan and plan["blockers"])
    report["status"] = "blocked" if blocked else "planned" if pending else "no_changes"
    return report


def apply_setup(report: dict):
    """Retain completed steps so a partial failure can be retried."""
    try:
        if plan := report.get("before_login"):
            for step in plan["steps"]:
                lima.setup(step, True)
                plan["completed"].append(step)
        if report["changes"]:
            report.update(apply(report["changes"]))
        report["status"] = "failed" if report.get("error") else "verified"
    except (RuntimeError, ValueError, OSError) as exc:
        report.update(status="failed", error=str(exc))
