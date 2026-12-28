"""Server administration, diagnostics and SSH access."""

import json
import shutil
import sys
import time
from contextlib import nullcontext
from pathlib import Path
from typing import Annotated, Literal

import typer
from rich.console import Group
from rich.live import Live
from rich.text import Text

from .. import (
    dashboard,
    docker,
    recovery,
    remote,
    runtime,
    schedule,
    server,
    tailscale,
)
from ..targets import Destination
from .common import (
    ADVANCED,
    HOST,
    Apply,
    DryRun,
    Json,
    Personal,
    Target,
    emit,
    err,
    errors,
    out,
    require_local,
    require_preview,
    select_lima,
    validate_mode,
)


def ssh(
    ctx: typer.Context,
    name: Annotated[str | None, typer.Argument(help="Saved server name.")] = None,
    target: Annotated[str | None, typer.Option("--server", help="Alternative to NAME.")] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Preview without connecting.")] = False,
    json_output: Json = False,
):
    """Open an SSH shell on your mini. Omit NAME for a single server. Use --dry-run with --json."""
    with errors(json_output):
        if ctx.find_root().obj["local"]:
            raise ValueError("An SSH connection requires a remote server. Omit --local.")
        if name is not None and target is not None:
            raise ValueError("Use either NAME or --server, not both.")
        server_name, alias = remote.shell_target(name if name is not None else target)
        require_preview(dry_run, json_output)
        if dry_run:
            emit(
                {"status": "planned", "server": server_name, "alias": alias},
                json_output,
                f"Would open an SSH shell on {server_name} using alias {alias}.",
            )
            return
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            raise ValueError("Run minibox connect in a terminal or use --dry-run to preview.")
        remote.shell(alias)


def doctor(json_output: Json = False):
    """Check Docker, memory and optional sharing tools on this Mac."""
    with errors(json_output):
        capacity = docker.capacity()
        budget = sum(row["budget_mb"] for row in runtime.states())
        checks = {
            "docker_mb": capacity,
            "limits_mb": budget,
            "tailscale_cli": bool(shutil.which("tailscale")),
            "cloudflared_cli": bool(shutil.which("cloudflared")),
            "cloudflare_cert": (Path.home() / ".cloudflared/cert.pem").is_file(),
        }
        message = f"Docker Compose ready · {capacity} MiB VM · {budget} MiB in app limits"
        for key, label in [
            ("tailscale_cli", "Tailscale CLI"),
            ("cloudflared_cli", "cloudflared"),
            ("cloudflare_cert", "Cloudflare login certificate"),
        ]:
            message += f"\n{label}: {'found' if checks[key] else 'optional, missing'}"
        emit(checks, json_output, message)


server_app = typer.Typer(no_args_is_help=True, help="Prepare and inspect this Mac.")


def checkup(personal: Personal = False, target: Target = None, json_output: Json = False):
    """Check local app health, resources and host settings without changing them."""
    from .. import checkup as health

    with errors(json_output):
        report = Destination(target).check(personal)
        prefix = f"Server {target}\n" if target else ""
        emit(report, json_output, prefix + health.summary(report))
    if report["issues"]:
        raise typer.Exit(1)


def server_summary(report: dict) -> str:
    uptime = report["uptime_seconds"]
    lines = [
        f"Uptime {uptime // 3600}h {(uptime // 60) % 60}m"
        if uptime is not None
        else "Uptime unknown",
        f"Load (1 min) {report['load_1m']} · RAM {report['memory_mb'] or '?'} MiB total",
        f"Disk {report['disk_free_gib']} / {report['disk_total_gib']} GiB free",
        f"Docker VM {report['docker_mb'] or '?'} MiB · Combined limits {report['limits_mb']} MiB",
    ]
    if report["docker_error"]:
        lines.append(report["docker_error"])
    for row in report["apps"]:
        used = f"{row['used_mb']} / " if row["used_mb"] is not None else ""
        limit = f"{row['budget_mb']} MiB limit" if row["budget_mb"] else "uncapped"
        lines.append(f"{row['name']}  {row['status']}  {row['access']}  {used}{limit}")
        if row.get("url"):
            lines.append(f"  {row['url']}")
    if not report["apps"]:
        lines.append("No managed deployments.")
    if "checks" in report:
        lines.append(f"Profile: {report['profile']}")
        for key, check in report["checks"].items():
            value = check["value"]
            if isinstance(value, bool):
                value = "yes" if value else "no"
            elif key == "sleep" and value is not None:
                value = f"{value} min" if value else "disabled"
            elif key == "autorestart" and value is not None:
                value = "on" if value else "off"
            detail = "" if value is None else f" = {value}"
            lines.append(f"{check['status']:8} {key}{detail}  {check['message']}")
    return "\n".join(lines)


@server_app.command("status", hidden=True)
def server_status(
    ctx: typer.Context,
    target: Target = None,
    watch: Annotated[
        bool, typer.Option("--watch", help="Refresh in a terminal until Ctrl+C.")
    ] = False,
    stats: Annotated[bool, typer.Option("--stats", hidden=True)] = False,
    json_output: Json = False,
):
    """Show host resources, managed apps and URLs. JSON and pipes return one sample."""
    with errors(json_output):
        destination = Destination(target)
        report = destination.status()
        if json_output:
            typer.echo(json.dumps(report))
            return
        mascot = ctx.obj["mascot"]
        if not watch or not out.is_terminal or out.is_dumb_terminal:
            out.print(dashboard.status_panel(out, report, mascot=mascot))
            return
        try:
            with Live(console=out, auto_refresh=False, screen=True) as live:
                while True:
                    view = dashboard.status_panel(out, report, mascot=mascot)
                    hint = Text("  Live · 3s · Ctrl+C to exit", style="dim")
                    live.update(Group(view, hint), refresh=True)
                    time.sleep(3)
                    report = destination.status()
        except KeyboardInterrupt:
            return


@server_app.command("doctor", hidden=True)
def server_doctor(personal: Personal = False, target: Target = None, json_output: Json = False):
    """Inspect host readiness without changing settings."""
    with errors(json_output):
        report = Destination(target).diagnose(personal)
        if target:
            report["server"] = target
        emit(report, json_output, (f"Server {target}\n" if target else "") + server_summary(report))


def show_setup(report: dict):
    plan = report.get("before_login")
    changes = report["changes"]
    if plan:
        out.print("Dedicated server · local apps before desktop sign-in")
        out.print("FileVault may still need unlock. Existing apps stay on their current runtime.")
        for key in ("sleep", "autorestart"):
            if report["checks"][key]["status"] == "unknown":
                out.print(f"Check {key} manually in Energy settings.")
    else:
        out.print(server_summary(report))
    if changes:
        out.print("Proposed AC power changes (administrator required)")
        for key, change in changes.items():
            out.print(f"{key} {change['before']} → {change['after']}   Undo with {change['undo']}")
    if plan:
        if plan["steps"]:
            out.print("Proposed startup changes")
        for step in plan["steps"]:
            out.print(
                {
                    "create": "Download and start a Lima VM with read access to your home folder.",
                    "start": "Start the existing minibox VM.",
                    "enable": "Register the VM for system startup (administrator required).",
                }[step]
            )
        if plan["blockers"]:
            out.print("Setup blocked. No changes applied.")
        for reason in plan["blockers"]:
            out.print(reason)
    if report["status"] == "no_changes":
        out.print("No automatic changes proposed.")


@server_app.command("setup", hidden=True)
def server_setup(
    ctx: typer.Context,
    personal: Personal = False,
    dedicated: Annotated[
        bool, typer.Option("--dedicated", help="Plan always-on power settings.")
    ] = False,
    only: Annotated[
        Literal["sleep", "autorestart"] | None,
        typer.Option(help="Limit dedicated setup to one AC setting."),
    ] = None,
    before_login: Annotated[
        bool,
        typer.Option(
            "--before-login", help="Include experimental local hosting before desktop sign-in."
        ),
    ] = False,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Preview without prompting.")] = False,
    apply: Annotated[
        bool, typer.Option("--apply", help="Approve the selected setup plan.")
    ] = False,
    json_output: Json = False,
):
    """Preview host settings. Use --apply to make changes."""
    with errors(json_output):
        require_local(ctx)
        validate_mode(dry_run, apply)
        if only and (not dedicated or before_login):
            raise ValueError("Use --only with --dedicated and without --before-login.")
        if personal and (dedicated or before_login):
            raise ValueError("Choose a personal or dedicated setup.")
        if before_login:
            select_lima(ctx)
        report = server.setup_plan(personal, only)
        plan = report.get("before_login")
        if not json_output:
            show_setup(report)
        if report["status"] == "blocked":
            if apply:
                report["error"] = "Resolve setup blockers before applying changes."
        elif report["status"] == "planned" and apply:
            server.apply_setup(report)
            if not json_output and "observed" in report:
                out.print(f"Observed AC settings: {report['observed']}")
        if json_output:
            typer.echo(json.dumps(report))
        elif report.get("error"):
            if plan and plan["completed"]:
                out.print("Completed steps: " + ", ".join(plan["completed"]))
            err.print(report["error"])
        elif report["status"] in ("verified", "no_changes"):
            out.print(f"Preview an app with {report['deploy_command']} --dry-run --json")
            if plan:
                out.print("Test startup with minibox headless recovery begin after deploying.")
    if report.get("error"):
        raise typer.Exit(1)


@server_app.command("pair")
def pair(alias: Annotated[str | None, typer.Argument()] = None, json_output: Json = False):
    """Verify a trusted SSH alias and use this Mac mini by default."""
    with errors(json_output):
        result = remote.pair(alias)
        emit(
            result,
            json_output,
            f"Paired with {result['alias']} · {result['apps']} apps. Run minibox.",
        )


@server_app.command("discover")
def server_discover(json_output: Json = False):
    """List Macs on your Tailscale account without opening SSH connections."""
    with errors(json_output):
        rows = tailscale.discover()
        lines = [f"{row['host']}  {'online' if row['online'] else 'offline'}" for row in rows]
        emit(rows, json_output, "\n".join(lines) or "No other Macs found on your account.")


@server_app.command("list")
def server_list(ctx: typer.Context, json_output: Json = False):
    """List saved SSH aliases and the active default."""
    with errors(json_output):
        default = remote.default_server()
        servers = {name: remote.ssh_alias(name) for name in remote.saved_servers()}
        if json_output:
            typer.echo(json.dumps({"default": default, "servers": servers}))
        else:
            out.print(dashboard.servers_panel(out, servers, default, mascot=ctx.obj["mascot"]))


@server_app.command("use")
def server_use(
    name: Annotated[str | None, typer.Argument()] = None,
    local: Annotated[bool, typer.Option("--local")] = False,
    json_output: Json = False,
):
    """Select a saved server for the dashboard and --server commands. Use --local to clear."""
    with errors(json_output):
        if (name is None) != local:
            raise ValueError("Choose a saved NAME or --local.")
        remote.use(name)
        emit({"default": name}, json_output, f"Default: {name or 'this Mac'}")


@server_app.command("add")
def server_add(name: str, alias: str, json_output: Json = False):
    """Save an existing SSH alias locally. Check connectivity with status."""
    with errors(json_output):
        emit(
            remote.add(name, alias),
            json_output,
            f"Saved {name}. Run minibox status --server {name}.",
        )


@server_app.command("test", hidden=True)
def server_test(
    name: str,
    target: Target = None,
    project: Annotated[
        str | None, typer.Option(help="Require the deployment ID from the original check.")
    ] = None,
    passed: Annotated[
        str | None, typer.Option("--pass", help="Record a successful manual check.")
    ] = None,
    begin_reboot: Annotated[
        bool,
        typer.Option("--begin-reboot", help="Record the current boot session without restarting."),
    ] = False,
    reset: Annotated[
        bool, typer.Option("--reset", help="Clear manual results for this app.")
    ] = False,
    json_output: Json = False,
):
    """Resume manual acceptance checks for a running deployment."""
    with errors(json_output):
        if sum((reset, passed is not None, begin_reboot)) > 1:
            raise ValueError("Choose one of --reset, --begin-reboot or --pass.")
        report = Destination(target).manual(name, project, passed, begin_reboot, reset)
        lines = [
            f"{name} · {report['status']} · {report['url']}",
            f"Loopback HTTP: {report['http']} · manual checks",
        ]
        if report.get("reboot_pending"):
            lines.append("Boot session saved. After reboot, verify the app and use --pass reboot.")
        for step, instruction in report["steps"].items():
            mark = "x" if step in report["passed"] else " "
            lines.append(f"[{mark}] {step}  {instruction}")
        emit(report, json_output, "\n".join(lines))


@server_app.command("monitor", hidden=True)
def server_monitor(
    min_free: Annotated[int, typer.Option("--min-free-gib", min=0)] = 5,
    no_public: Annotated[
        bool, typer.Option("--no-public", help="Flag public deployments.")
    ] = False,
    required: Annotated[
        list[str] | None,
        typer.Option("--require", help="Require a deployed app. Repeat for more apps."),
    ] = None,
    heartbeat: Annotated[
        bool, typer.Option("--heartbeat", help="Ping MINIBOX_HEARTBEAT_URL on success.")
    ] = False,
    target: Target = None,
    json_output: Json = False,
):
    """Run once. Exit nonzero on any issue."""
    with errors(json_output):
        report = Destination(target).monitor(min_free, no_public, heartbeat, required or [])
        lines = [f"Disk free {report['free_gib']} GiB"]
        lines.extend(f"{r['name']}  {r['access']}  {r['status']}" for r in report["apps"])
        lines.extend(report["issues"] or ["Checks passed"])
        if report["heartbeat_sent"]:
            lines.append("Heartbeat sent")
        emit(report, json_output, "\n".join(lines))
    if report["issues"]:
        raise typer.Exit(1)


@server_app.command("audit", hidden=True)
def server_audit(json_output: Json = False, target: Target = None):
    """Review host access and credential permissions without changing them."""
    with errors(json_output):
        report = Destination(target).audit()
        lines = [
            f"Firewall {report['firewall']} · Remote Login {report['remote_login']}",
            f"{report['permission_warnings']} permission warnings across {report['paths_checked']} paths",
        ]
        emit(report, json_output, "\n".join(lines + report["manual"]))


@server_app.command("cleanup")
def server_cleanup(
    ctx: typer.Context,
    name: str,
    dry_run: DryRun = False,
    apply: Apply = False,
    json_output: Json = False,
):
    """Preview removal of one interrupted staging project."""
    with errors(json_output):
        require_local(ctx)
        validate_mode(dry_run, apply)
        report = recovery.cleanup(name, apply)
        emit(report, json_output, f"{report.get('project', name)}  {report['status']}")


@server_app.command("schedule")
def server_schedule(
    ctx: typer.Context,
    action: str = typer.Argument("status", help="status, install or remove"),
    minutes: Annotated[int, typer.Option(min=1, max=1440)] = 5,
    required: Annotated[list[str] | None, typer.Option("--require")] = None,
    min_free: Annotated[int, typer.Option("--min-free-gib", min=0)] = 5,
    no_public: Annotated[bool, typer.Option("--no-public")] = False,
    heartbeat: Annotated[bool, typer.Option("--heartbeat")] = False,
    dry_run: DryRun = False,
    apply: Apply = False,
    json_output: Json = False,
):
    """Preview or manage a login-session monitor. Use --apply to install or remove."""
    with errors(json_output):
        require_local(ctx)
        validate_mode(dry_run, apply)
        if action == "status" and (apply or dry_run):
            raise ValueError("Use --apply or --dry-run with install or remove.")
        with runtime.lock() if apply else nullcontext():
            report = schedule.manage(
                action, apply, minutes, required or [], min_free, no_public, heartbeat
            )
        lines = [report["status"]]
        if settings := report.get("settings"):
            lines.append(
                f"Every {settings['minutes']} min · minimum {settings['min_free']} GiB free · heartbeat {settings['heartbeat']}"
            )
            lines.append(
                f"Required apps: {', '.join(settings['required']) or 'none'} · forbid public: {settings['no_public']}"
            )
        if report.get("stale"):
            lines.append("No recent sample.")
        if last := report.get("last"):
            lines.extend(last["issues"] or ["Last checks passed."])
        emit(report, json_output, "\n".join(lines))


@server_app.command("recovery")
def server_recovery(
    action: str = typer.Argument("status", help="status, begin, check or start-docker"),
    target: Target = None,
    dry_run: DryRun = False,
    apply: Apply = False,
    json_output: Json = False,
):
    """Inspect startup dependencies and verify managed deployments across a reboot."""
    with errors(json_output):
        validate_mode(dry_run, apply)
        if dry_run and action != "start-docker":
            raise ValueError("--dry-run only applies to start-docker.")
        report = Destination(target).recovery(action, apply)

        def setting(value):
            return "unknown" if value is None else "on" if value else "off"

        startup = (
            f"Lima boot registration: {report['lima_boot']} · loaded: {report['lima_service_loaded']}"
            if "lima_boot" in report
            else f"Docker Desktop at login: {setting(report['docker_at_login'])}"
        )
        lines = [
            report["status"],
            f"Restart after power loss: {setting(report['power_restart'])} · FileVault: {setting(report['filevault'])}",
            f"Remote Login: {report['remote_login']} · SSH service: {'loaded' if report['ssh_service_observed'] else 'unconfirmed'}",
            f"GUI session: {report['gui_session']} · {startup}",
            {
                "filevault_off": "FileVault is off. Review disk protection.",
                "local_unlock": "Arrange for local disk unlock.",
                "ssh_possible": "Manual SSH unlock may work with a reachable network at boot.",
                "unknown": "Check FileVault and Remote Login manually before restarting.",
            }[report["unlock"]],
        ]
        if "lima_boot" not in report and report["docker_at_login"] is not True:
            lines.append("Check Docker Desktop > General > Start Docker Desktop when you sign in.")
        if report["power_restart"] != 1:
            lines.append("Preview power recovery with minibox setup power --dry-run.")
        lines.extend(f"{row['name']}  {row['status']}" for row in report["apps"])
        lines.extend(report["issues"])
        emit(report, json_output, "\n".join(lines))
    if report["status"] == "incomplete":
        raise typer.Exit(1)


def register(app: typer.Typer) -> None:
    app.command(hidden=True)(ssh)
    app.command(hidden=True)(doctor)
    app.command(hidden=True)(checkup)
    from . import inventory
    from .checks import check

    app.command(
        "status",
        rich_help_panel=HOST,
        short_help="View resources, apps and URLs",
        epilog="Use minibox top for the compact dashboard.",
    )(server_status)
    app.command(
        "check",
        rich_help_panel=HOST,
        short_help="Check server or app health",
        epilog="Use minibox doctor for Docker tools. Run check NAME --manual for acceptance tests.",
    )(check)
    app.command("connect", rich_help_panel=HOST, short_help="Open an SSH shell on your mini")(ssh)

    inventory.register(app, server_app)
    app.add_typer(
        server_app,
        name="server",
        rich_help_panel=ADVANCED,
        help="Configure hosts, monitoring and recovery.",
        short_help="Pair, inventory and manage the mini",
        epilog="For experimental before-login hosting see minibox headless --help.",
    )


@server_app.command("compose")
def server_compose(
    ctx: typer.Context,
    name: str,
    project: str | None = None,
    service: str | None = None,
    route_service: Annotated[
        str | None, typer.Option(help="Proxy service in the same Compose project.")
    ] = None,
    health_path: Annotated[
        str, typer.Option(help="Read-only loopback GET path returning HTTP 2xx.")
    ] = "/",
    remove: Annotated[
        bool, typer.Option("--remove", help="Forget the link without stopping Compose.")
    ] = False,
    dry_run: DryRun = False,
    apply: Apply = False,
    json_output: Json = False,
):
    """Link one running Compose service for status, health and logs. Preview unless --apply."""
    from .. import linked

    with errors(json_output):
        require_local(ctx)
        validate_mode(dry_run, apply)
        if remove and (
            project is not None
            or service is not None
            or route_service is not None
            or health_path != "/"
        ):
            raise ValueError("Remove by registration name alone.")
        with runtime.lock() if apply else nullcontext():
            report = linked.register(
                name, project or name, service or name, health_path, remove, apply, route_service
            )
        text = f"{name} · {report['status']} · Compose retains lifecycle and storage"
        if not remove:
            text += f"\n{report['project']} · {report['url']} · HTTP passed"
        emit(report, json_output, text)
