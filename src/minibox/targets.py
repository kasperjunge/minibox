"""Operations shared by this Mac and a saved SSH destination."""

import re
from pathlib import Path

import yaml

from . import (
    acceptance,
    activity,
    bundle,
    checklist,
    checkup,
    docker,
    inventory,
    lima,
    linked,
    maintenance,
    reboot,
    remote,
    runtime,
    server,
)
from .config import NAME


class Destination:
    """Resolve a saved name once. Never fall back to local execution on SSH errors."""

    def __init__(self, name: str | None):
        self.name = name
        self.alias = remote.ssh_alias(name) if name is not None else None

    def dashboard(self) -> dict:
        from . import ui

        if self.alias is None:
            return ui.snapshot()
        report = remote.call(self.alias, "ui")
        if (
            not isinstance(report.get("apps"), list)
            or not {"checked_at", "docker_ready", "issues", "review"} <= report.keys()
        ):
            raise RuntimeError("Update Minibox on the remote Mac for dashboard support.")
        if "activity" in report:
            report["activity"] = activity.validated(report["activity"])
        report.pop("logs_enabled", None)
        for app in report["apps"]:
            if (
                not isinstance(app, dict)
                or "container_status" not in app
                or not isinstance(app.get("name"), str)
                or not re.fullmatch(NAME, app["name"])
                or app.get("access") not in ("local", "external", "public", "private", "protected")
            ):
                raise RuntimeError("Update Minibox on the remote Mac for app details.")
            # A loopback URL opened in the client browser points at the wrong machine.
            if app.get("access") in ("local", "external"):
                app["url"] = None
        return dict(report, server=self.name)

    def dashboard_logs(self, name: str, gateway: bool) -> dict:
        from . import ui

        if self.alias is None:
            return ui.log_summary(name, gateway)
        flags = ["--gateway"] if gateway else []
        report = remote.call(self.alias, "ui", f"--summary-for={name}", *flags)
        return ui.validate_summary(report)

    def inventory(self, stats: bool = False) -> list[dict]:
        if self.alias is None:
            return runtime.listing(stats)
        return remote.call(self.alias, "list", *(["--stats"] if stats else []))

    def list_apps(self, stats: bool) -> tuple[list[dict], int | None]:
        capacity = docker.capacity() if self.alias is None else None
        return self.inventory(stats), capacity

    def services(self) -> dict:
        if self.alias is None:
            return inventory.overview(server.observe_host(), inventory=True)
        return dict(remote.call(self.alias, "server", "inventory"), server=self.name)

    def inspect(self, name: str) -> dict:
        if not re.fullmatch(NAME, name):
            raise ValueError("Invalid app name.")
        if self.alias is not None:
            return dict(remote.call(self.alias, "inspect", "--", name), server=self.name)
        host = server.observe_host(stats=True, probe=True)
        report = inventory.overview(host)
        for row, app in zip(report["apps"], host.engine.apps, strict=True):
            if app.name == name:
                return dict(
                    row,
                    container_status=app.container_status,
                    health="healthy" if app.running else app.status,
                    health_url=app.url if app.access in ("external", "local") else None,
                    route_warnings=report["route_warnings"],
                )
        raise ValueError(f"No deployment named {name}.")

    def status(self) -> dict:
        if self.alias is None:
            return inventory.overview(server.observe_host(stats=True))
        report = remote.call(self.alias, "server", "status")
        # Older hosts return resource summaries without URLs.
        if any("url" not in app for app in report["apps"]):
            urls = {row["name"]: row["url"] for row in self.inventory()}
            for app in report["apps"]:
                app["url"] = urls.get(app["name"])
        return dict(report, server=self.name)

    def logs(self, name: str, lines: int, gateway: bool) -> dict:
        if self.alias is not None:
            flags = ["--gateway"] if gateway else []
            return remote.call(self.alias, "logs", f"--lines={lines}", *flags, "--", name)
        docker.capacity()
        row = next(
            (r for r in runtime.states() if r["name"] == name and "compose_service" in r), None
        )
        if row:
            if gateway:
                raise ValueError("Compose links have no Minibox gateway.")
            live = linked.resolve(row)
            result = docker.run("logs", "--tail", str(lines), live["id"], merge_stderr=True)
            return {"name": name, "lines": result.splitlines()}
        result = runtime.compose(
            runtime.state(name),
            "logs",
            "--no-color",
            "--no-log-prefix",
            "--tail",
            str(lines),
            "gateway" if gateway else "app",
        )
        return {"name": name, "lines": result.splitlines()}

    def check(self, personal: bool) -> dict:
        if self.alias is None:
            if not personal and not lima.active.get():
                personal = checklist.preferences(checklist.saved_state()).profile == "personal"
            return checkup.collect(personal)
        report = remote.call(self.alias, "checkup", *(["--personal"] if personal else []))
        return dict(report, server=self.name)

    def diagnose(self, personal: bool) -> dict:
        if self.alias is None:
            return server.diagnose(personal)
        return remote.call(self.alias, "server", "doctor", *(["--personal"] if personal else []))

    def audit(self) -> dict:
        if self.alias is None:
            return maintenance.audit()
        return dict(remote.call(self.alias, "server", "audit"), server=self.name)

    def monitor(self, min_free: int, no_public: bool, heartbeat: bool, required: list[str]) -> dict:
        if self.alias is None:
            return maintenance.monitor(min_free, no_public, heartbeat, required)
        flags = [f"--min-free-gib={min_free}", *(f"--require={name}" for name in required)]
        if no_public:
            flags.append("--no-public")
        if heartbeat:
            flags.append("--heartbeat")
        return dict(remote.call(self.alias, "server", "monitor", *flags), server=self.name)

    def recovery(self, action: str, apply: bool) -> dict:
        if self.alias is None:
            return reboot.report(action, apply)
        flags = ["--apply"] if apply else []
        return remote.call(self.alias, "server", "recovery", *flags, "--", action)

    def manual(
        self,
        name: str,
        project: str | None,
        passed: str | None = None,
        begin_reboot: bool = False,
        reset: bool = False,
    ) -> dict:
        if self.alias is None:
            return acceptance.check(name, passed, reset, begin_reboot, project)
        flags = ["--reset"] if reset else []
        if project is not None:
            flags.append(f"--project={project}")
        if begin_reboot:
            flags.append("--begin-reboot")
        if passed is not None:
            flags.append(f"--pass={passed}")
        return remote.call(self.alias, "server", "test", *flags, "--", name)

    def gateway_healthy(self, row: dict) -> bool:
        if self.alias is None:
            return runtime.health(row) == "running"
        return self.manual(row["name"], row["project"])["http"] == "passed"

    def setup(self, profile: str | None, plan: checklist.Plan | None, dry_run: bool) -> dict:
        if self.alias is None:
            return checklist.collect(profile, plan, dry_run=dry_run)
        flags = [f"--{profile}"] if profile else []
        payload = b""
        if dry_run:
            flags.append("--dry-run")
        if plan:
            flags.append("--plan=-")
            payload = yaml.safe_dump(plan.model_dump(), sort_keys=False).encode()
        report = remote.call(self.alias, "setup", *flags, payload=payload)
        return dict(report, server=self.name)

    def stop(
        self, name: str, dry_run: bool, expected_projects: str | None, expected_engine: str | None
    ) -> dict:
        if not re.fullmatch(NAME, name):
            raise ValueError("Invalid app name.")
        if self.alias is None:
            with runtime.lock():
                docker.capacity()
                if expected_engine is not None and expected_engine != docker.engine_id():
                    raise RuntimeError("Docker engine changed. Preview the stop again.")
                return runtime.stop(name, dry_run=dry_run, expected_projects=expected_projects)
        if expected_projects is not None or expected_engine is not None:
            raise ValueError("Cannot forward an incoming stop.")
        plan = remote.call(self.alias, "stop", "--dry-run", "--", name)
        projects = plan.get("projects")
        if (
            plan.get("name") != name
            or plan.get("status") != "planned"
            or not isinstance(projects, list)
            or not 1 <= len(projects) <= 2
            or not all(runtime.valid_project(name, p) for p in projects)
            or len(set(projects)) != len(projects)
            or "domain" not in plan
            or "serve_port" not in plan
        ):
            raise RuntimeError("The server did not return a matching stop plan.")
        if dry_run:
            return dict(plan, server=self.name)
        engine = plan.get("engine")
        if not isinstance(engine, str) or not engine:
            raise RuntimeError("Update Minibox on the server before stopping a remote app.")
        if remote.ssh_alias(self.name) != self.alias:
            raise RuntimeError("SSH destination changed. Preview the stop again.")
        result = remote.call(
            self.alias,
            "stop",
            f"--expected-projects={','.join(projects)}",
            f"--expected-engine={engine}",
            "--",
            name,
        )
        if (
            result.get("status") != "stopped"
            or result.get("name") != name
            or "domain" not in result
        ):
            raise RuntimeError("Stop unconfirmed. Check minibox status before retrying.")
        return dict(result, server=self.name)

    def deploy(
        self,
        manifest: Path,
        data: Path | None,
        publish: str | None,
        share: bool,
        dry_run: bool,
        protect: str | None,
    ) -> dict:
        if self.alias is None:
            with runtime.lock():
                return runtime.deploy(manifest, data, publish, share, dry_run, protect)
        if data and not data.is_absolute():
            raise ValueError("Remote --data must be an absolute directory on the server.")
        args = ["deploy", "--receive"]
        if share:
            args.append("--share")
        for flag, value in (("data", data), ("publish", publish), ("protect", protect)):
            if value is not None:
                args.append(f"--{flag}={value}")
        source = bundle.pack(manifest)
        plan = remote.call(self.alias, *args, "--dry-run", payload=source.payload)
        if plan.get("status") != "planned" or plan.get("name") != source.name:
            raise RuntimeError("The server did not return a matching deployment plan.")
        if dry_run:
            return plan
        engine = plan.get("engine")
        if not isinstance(engine, str) or not engine:
            raise RuntimeError(
                "Update Minibox on the server to verify the Docker engine before deployment."
            )
        if remote.ssh_alias(self.name) != self.alias:
            raise RuntimeError("SSH destination changed. Preview the deployment again.")
        return remote.call(self.alias, *args, f"--expected-engine={engine}", payload=source.payload)
