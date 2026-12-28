"""Immutable local observations and pure readiness rules. No host access."""

from dataclasses import dataclass
from typing import TypedDict

PMSET = "/usr/bin/pmset"
POWER = {
    "sleep": (0, "Prevent idle system sleep on AC so apps stay reachable."),
    "autorestart": (1, "Restart after power failure so recovery can begin."),
}


@dataclass(frozen=True)
class AppState:
    name: str
    access: str
    status: str
    budget_mb: int
    used_mb: float | None = None
    project: str | None = None
    url: str | None = None
    container_status: str = "unknown"
    local_port: int | None = None
    route_port: int | None = None
    route_service: str | None = None

    @property
    def compose_project(self) -> str | None:
        if self.access == "external" and self.project and self.project.startswith("compose:"):
            return self.project.split(":")[1]
        return None

    @property
    def running(self) -> bool:
        return self.status == "running"

    def summary(self) -> dict:
        return {"name": self.name, "access": self.access, "status": self.status}


@dataclass(frozen=True)
class DockerState:
    capacity_mb: int | None
    apps: tuple[AppState, ...] = ()
    error: str | None = None

    @property
    def ready(self) -> bool:
        return self.error is None and self.capacity_mb is not None

    @property
    def limits_mb(self) -> int:
        return sum(app.budget_mb for app in self.apps)

    @property
    def fits(self) -> bool:
        return self.capacity_mb is not None and self.limits_mb <= self.capacity_mb


@dataclass(frozen=True)
class Host:
    engine: DockerState
    disk_free_gib: float
    disk_total_gib: float
    uptime_seconds: int | None
    load_1m: float
    memory_mb: int | None

    def overview(self, *, include_urls: bool = False) -> dict:
        return {
            "uptime_seconds": self.uptime_seconds,
            "load_1m": self.load_1m,
            "memory_mb": self.memory_mb,
            "disk_free_gib": self.disk_free_gib,
            "disk_total_gib": self.disk_total_gib,
            "docker_mb": self.engine.capacity_mb,
            "docker_error": self.engine.error,
            "apps": [
                dict(
                    app.summary(),
                    budget_mb=app.budget_mb,
                    used_mb=app.used_mb,
                    **({"url": app.url} if include_urls else {}),
                )
                for app in self.engine.apps
            ],
            "limits_mb": self.engine.limits_mb,
        }


@dataclass(frozen=True)
class Startup:
    sleep: int | None = None
    autorestart: int | None = None
    filevault: bool | None = None
    docker_at_login: bool | None = None
    headless: bool = False
    tailscale: bool = False
    cloudflared: bool = False


class Audit(TypedDict):
    firewall: str
    remote_login: str
    permission_warnings: int


def startup_checks(startup: Startup, personal: bool) -> tuple[dict, dict]:
    checks = {}
    changes = {}
    for key, (target, advice) in POWER.items():
        value = getattr(startup, key)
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

    encrypted = startup.filevault
    login = startup.docker_at_login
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
    if startup.headless:
        checks.pop("docker_at_login")
        checks["reboot"]["message"] = "Verify recovery before desktop login after disk unlock."
    else:
        for tool in ("tailscale", "cloudflared"):
            checks[tool] = {
                "status": "info",
                "value": getattr(startup, tool),
                "message": "Optional CLI availability. Connectivity untested.",
            }
    return checks, changes


def diagnose(host: Host, startup: Startup, personal: bool) -> dict:
    checks, changes = startup_checks(startup, personal)
    if not host.engine.ready and not startup.headless:
        checks["docker"] = {
            "status": "review",
            "value": None,
            "message": "Check Docker Desktop, Compose and the local context.",
        }
    elif host.engine.ready and not host.engine.fits:
        checks["docker"] = {
            "status": "review",
            "value": None,
            "message": "Combined app limits exceed Docker memory. Review Resources.",
        }
    profile = "personal" if personal and not startup.headless else "dedicated"
    return dict(host.overview(), profile=profile, checks=checks, changes=changes)
