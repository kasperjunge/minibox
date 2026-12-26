"""Expose the loopback-only Lima command set."""

import typer

from .. import lima
from .apps import deploy, list_apps, logs, stop, tunnel_app
from .common import Apply, DryRun, Json, emit, errors, require_local, select_lima, validate_mode
from .host import checkup, server_monitor, server_recovery

lima_app = typer.Typer(no_args_is_help=True, help="Experimental loopback-only Lima VM.")
lima_app.callback()(select_lima)


@lima_app.command("setup")
def lima_setup(
    ctx: typer.Context,
    action: str = typer.Argument("status", help="status, create, start, enable or disable"),
    dry_run: DryRun = False,
    apply: Apply = False,
    json_output: Json = False,
):
    """Preview or apply VM creation, startup and system boot registration."""
    with errors(json_output):
        require_local(ctx)
        validate_mode(dry_run, apply)
        report = lima.setup(action, apply)
        lines = [
            report["status"],
            f"Lima installed: {report['installed']} · boot support: {report['boot_supported']}",
            f"VM configured: {report['configured']} · socket present: {report['socket_present']}",
            f"Boot registration: {report['boot']}",
        ]
        if "command" in report:
            lines.append(" ".join(report["command"]))
        emit(report, json_output, "\n".join(lines))


lima_app.command("deploy")(deploy)
lima_app.command("list")(list_apps)
lima_app.command("logs")(logs)
lima_app.command("stop")(stop)
lima_app.command("monitor")(server_monitor)
lima_app.command("checkup")(checkup)
lima_app.command("recovery")(server_recovery)
lima_app.command("tunnel")(tunnel_app)


def register(app: typer.Typer) -> None:
    app.add_typer(
        lima_app,
        name="headless",
        hidden=True,
        help="Experimental local apps before desktop sign-in.",
    )
    app.add_typer(lima_app, name="lima", hidden=True)
