"""Measure recovery of the same managed projects across a planned Mac restart."""

import json
import os
import subprocess

from . import docker, lima, maintenance, runtime, server


def gui_session() -> str:
    # launchctl output can include account details. Only retain the domain result.
    try:
        proc = subprocess.run(
            ["/bin/launchctl", "print", f"gui/{os.getuid()}"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    if proc.returncode == 0:
        return "present"
    return "absent" if b"Could not find domain" in proc.stderr else "unknown"


def unlock_route(encrypted: bool | None, ssh: str) -> str:
    if encrypted is False:
        return "filevault_off"
    if encrypted is None:
        return "unknown"
    version = server.read("/usr/bin/sw_vers", "-productVersion").partition(".")[0]
    silicon = server.read("/usr/sbin/sysctl", "-n", "hw.optional.arm64")
    if ssh == "disabled" or silicon == "0" or (version.isdigit() and int(version) < 26):
        return "local_unlock"
    if ssh == "enabled" and silicon == "1" and version.isdigit() and int(version) >= 26:
        return "ssh_possible"
    return "unknown"


def start_desktop(gui: str, apply: bool) -> str:
    if gui != "present":
        raise ValueError("Sign in to the Mac desktop before starting Docker Desktop.")
    docker.check_local()
    if os.getenv("DOCKER_HOST") or docker.run("context", "show") != "desktop-linux":
        raise ValueError("Select the local desktop-linux context and unset DOCKER_HOST.")
    status = json.loads(docker.run("desktop", "status", "--format", "json"))
    if not isinstance(status, dict) or "Status" not in status:
        raise RuntimeError("Unexpected Docker Desktop status.")
    if status.get("Status") == "running":
        return "already running"
    if status.get("Status") != "stopped":
        raise RuntimeError("Docker Desktop is not in a confirmed stopped state.")
    if not apply:
        return "would start Docker Desktop and resume containers with restart policies"
    docker.run("desktop", "start", "--timeout", "90", timeout=100)
    docker.capacity()
    return "Docker Desktop started"


def report(action: str, apply: bool) -> dict:
    if action not in {"status", "begin", "check", "start-docker"}:
        raise ValueError("Choose status, begin, check or start-docker.")
    if apply and action != "start-docker":
        raise ValueError("--apply only applies to start-docker.")
    if lima.active.get() and action == "start-docker":
        raise ValueError("Use minibox lima setup start to start Lima.")
    gui = gui_session()
    started = start_desktop(gui, apply) if action == "start-docker" else None
    encrypted = server.filevault()
    ssh = maintenance.remote_login()
    ssh_loaded = server.read("/bin/launchctl", "print", "system/com.openssh.sshd").startswith(
        "system/com.openssh.sshd = {"
    )
    result = {
        "ssh_service_observed": ssh_loaded,
        "status": started or "inspection",
        "gui_session": gui,
        "filevault": encrypted,
        "remote_login": ssh,
        "unlock": unlock_route(encrypted, ssh),
        "docker_at_login": server.startup(),
        "power_restart": server.power().get("autorestart"),
    }
    if lima.active.get():
        result["lima_boot"] = lima.registration()
        service = f"system/{lima.DAEMON.stem}"
        result["lima_service_loaded"] = server.read("/bin/launchctl", "print", service).startswith(
            service + " = {"
        )
        result.pop("docker_at_login")
    file = runtime.ROOT / ("lima-reboot.json" if lima.active.get() else "reboot.json")
    baseline = None
    if action in ("begin", "check"):
        session = server.boot_session()
        if action == "check":
            if not file.exists():
                raise ValueError("Run minibox server recovery begin before restarting.")
            baseline = json.loads(file.read_text())
    projects = {row["name"]: row["project"] for row in runtime.states()}
    sample = maintenance.monitor(0, False, False, list(baseline["projects"]) if baseline else [])
    result.update(apps=sample["apps"], issues=sample["issues"])
    if action in ("begin", "check"):
        with runtime.lock():
            if projects != {row["name"]: row["project"] for row in runtime.states()}:
                raise RuntimeError("Deployments changed during the check. Retry.")
            if action == "begin":
                if not projects or sample["issues"]:
                    raise ValueError(
                        "Begin with at least one deployment and passing monitor checks."
                    )
                runtime.write(file, {"session": session, "projects": projects})
                result["status"] = "baseline saved"
            else:
                if baseline != json.loads(file.read_text()):
                    raise RuntimeError("The baseline changed. Retry.")
                if session == baseline["session"]:
                    result["issues"].append("No reboot observed since begin.")
                for name, project in baseline["projects"].items():
                    if name in projects and projects[name] != project:
                        result["issues"].append(f"{name} was replaced since begin.")
                if lima.active.get():
                    if result["lima_boot"] != "registered" or not result["lima_service_loaded"]:
                        result["issues"].append("Lima boot service is not confirmed loaded.")
                    if gui != "absent":
                        result["issues"].append(
                            "Cannot confirm recovery without a desktop session."
                        )
                result["status"] = "incomplete" if result["issues"] else "recovered"
    return result
