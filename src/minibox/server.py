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

from . import docker, lima, runtime

PMSET = "/usr/bin/pmset"
POWER = {
    "sleep": (0, "Prevent idle system sleep on AC so apps stay reachable."),
    "autorestart": (1, "Restart after power failure so recovery can begin."),
}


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


def overview(stats: bool = False, *, probe: bool = False) -> dict:
    disk = shutil.disk_usage(Path.home())
    boot = re.search(r"sec = (\d+),", read("/usr/sbin/sysctl", "-n", "kern.boottime"))
    memory = read("/usr/sbin/sysctl", "-n", "hw.memsize")
    result = {
        "uptime_seconds": int(time.time()) - int(boot[1]) if boot else None,
        "load_1m": round(os.getloadavg()[0], 2),
        "memory_mb": int(memory) // 2**20 if memory.isdecimal() else None,
        "disk_free_gib": round(disk.free / 2**30, 1),
        "disk_total_gib": round(disk.total / 2**30, 1),
        "docker_mb": None,
        "docker_error": None,
    }
    try:
        result["docker_mb"] = docker.capacity()
        rows = runtime.listing(stats)
        if probe:
            rows = [dict(row, status=runtime.health(row)) for row in rows]
    except (OSError, RuntimeError) as exc:
        result["docker_error"] = str(exc)
        rows = [dict(row, status="unknown") for row in runtime.states()]
    result["apps"] = [
        {key: row.get(key) for key in ("name", "access", "status", "budget_mb", "used_mb")}
        for row in rows
    ]
    result["limits_mb"] = sum(row["budget_mb"] for row in rows)
    return result


def diagnose(personal: bool = False, *, probe: bool = False) -> dict:
    report = overview(probe=probe)
    current = power()
    checks = {}
    changes = {}
    for key, (target, advice) in POWER.items():
        value = current.get(key)
        if value is None:
            status = "unknown"
            advice = "Check Energy settings on a supported Mac."
        elif personal:
            status = "info"
            advice = "Keep current power preferences on this personal Mac."
        elif value == target:
            status = "ok"
        else:
            status = "review"
            changes[key] = {
                "before": value,
                "after": target,
                "undo": f"sudo {PMSET} -c {key} {value}",
            }
        checks[key] = {"status": status, "value": value, "message": advice}

    encrypted = filevault()
    login = startup()
    checks["filevault"] = {
        "status": "unknown" if encrypted is None else "info" if encrypted else "review",
        "value": encrypted,
        "message": "Review disk protection in Privacy & Security. FileVault can require unlock at boot.",
    }
    checks["docker_at_login"] = {
        "status": "unknown" if login is None else "ok" if login else "review",
        "value": login,
        "message": "Check Docker Desktop > General > Start Docker Desktop when you sign in.",
    }
    checks["reboot"] = {
        "status": "manual",
        "value": None,
        "message": "Plan for sign-in after reboot. Check local apps here and shared routes remotely.",
    }
    if report["docker_error"]:
        checks["docker"] = {
            "status": "review",
            "value": None,
            "message": "Check Docker Desktop, Compose and the local context.",
        }
    elif report["limits_mb"] > report["docker_mb"]:
        checks["docker"] = {
            "status": "review",
            "value": None,
            "message": "Combined app limits exceed Docker memory. Review Resources.",
        }
    if lima.active.get():
        checks.pop("docker_at_login")
        checks["reboot"]["message"] = "Verify recovery before desktop login after disk unlock."
        if report["docker_error"]:
            checks.pop("docker")
        return dict(report, profile="dedicated", checks=checks, changes=changes)

    for tool in ("tailscale", "cloudflared"):
        checks[tool] = {
            "status": "info",
            "value": bool(shutil.which(tool)),
            "message": "Optional CLI availability. Connectivity untested.",
        }
    return dict(
        report, profile="personal" if personal else "dedicated", checks=checks, changes=changes
    )


def apply(changes: dict, machine: bool) -> dict:
    """Only apply the reviewed AC settings. Report partial changes even on failure."""
    before = power()
    if any(before.get(key) != change["before"] for key, change in changes.items()):
        raise RuntimeError("Power settings changed. Preview setup again.")
    args = ["/usr/bin/sudo", *(["-n"] if machine else []), PMSET, "-c"]
    for key in changes:
        args.extend([key, str(POWER[key][0])])
    try:
        subprocess.run(args, check=True, timeout=90, capture_output=True)
        error = None
    except (OSError, subprocess.SubprocessError):
        error = "Could not apply power settings. Check administrator authorization."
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


def apply_setup(report: dict, machine: bool):
    """Retain completed steps so a partial failure can be retried."""
    try:
        if plan := report.get("before_login"):
            for step in plan["steps"]:
                lima.setup(step, True)
                plan["completed"].append(step)
        if report["changes"]:
            report.update(apply(report["changes"], machine))
        report["status"] = "failed" if report.get("error") else "verified"
    except (RuntimeError, ValueError, OSError) as exc:
        report.update(status="failed", error=str(exc))
