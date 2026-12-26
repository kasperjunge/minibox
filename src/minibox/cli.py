"""One CLI for people and non-interactive agents."""

import json
import re
import sys
from typing import Annotated

import typer
from typer.core import TyperGroup

from .commands import apps, backups, headless, host, setup
from .commands.common import HOST, Json, Target, errors, out


class MiniboxGroup(TyperGroup):
    """Format parser failures before a command callback can handle them."""

    def main(self, args=None, *, standalone_mode=True, **kwargs):
        argv = list(sys.argv[1:] if args is None else args)
        options = argv[: argv.index("--")] if "--" in argv else argv
        if not standalone_mode or "--json" not in options:
            return super().main(args=argv, standalone_mode=standalone_mode, **kwargs)
        try:
            code = super().main(args=argv, standalone_mode=False, **kwargs)
        except typer.TyperException as exc:
            typer.echo(json.dumps({"error": exc.format_message()}))
            code = exc.exit_code
        except typer.Abort:
            typer.echo(json.dumps({"error": "Aborted."}))
            code = 1
        raise SystemExit(code or 0)


app = typer.Typer(
    cls=MiniboxGroup,
    invoke_without_command=True,
    help="🐹 Host websites and apps on your Mac mini.",
    epilog="Run minibox for the dashboard. Use minibox COMMAND --help for details.",
    pretty_exceptions_enable=False,
    add_completion=False,
)


@app.callback()
def main(
    ctx: typer.Context,
    json_output: Json = False,
    no_mascot: Annotated[
        bool, typer.Option("--no-mascot", help="Hide Mochi on the dashboard.")
    ] = False,
):
    """Show a local dashboard when no command is given."""
    ctx.ensure_object(dict)["mascot"] = not no_mascot
    if ctx.invoked_subcommand is not None:
        if json_output:
            typer.echo(json.dumps({"error": "Place --json after the subcommand."}))
            raise typer.Exit(2)
        return

    show_dashboard(json_output, mascot=not no_mascot)


def show_dashboard(json_output: bool, *, mascot: bool, interval: int | None = None):
    from . import dashboard

    with errors(json_output):
        if interval and not json_output and out.is_terminal and not out.is_dumb_terminal:
            dashboard.watch(out, interval, mascot=mascot)
            return
        report = dashboard.snapshot()
        if json_output:
            typer.echo(json.dumps(report))
        else:
            dashboard.show(out, report, mascot=mascot)


@app.command(hidden=True)
def hamster(
    once: Annotated[bool, typer.Option("--once", help="Play one loop and exit.")] = False,
    json_output: Json = False,
):
    """Watch Mochi peek out of a Mac mini. Press Ctrl+C to stop."""
    from . import hamster as animation

    if json_output:
        typer.echo(json.dumps({"name": "Mochi", "frames": animation.FRAMES, "fps": animation.FPS}))
        return
    animation.play(out, once)


@app.command(hidden=True)
def top(
    ctx: typer.Context,
    interval: Annotated[int, typer.Option(min=1, help="Seconds between samples.")] = 3,
    no_mascot: Annotated[bool, typer.Option("--no-mascot", help="Hide Mochi.")] = False,
    json_output: Json = False,
):
    """Refresh the local dashboard until Ctrl+C. Pipes and --json get one snapshot."""
    show_dashboard(json_output, mascot=ctx.obj["mascot"] and not no_mascot, interval=interval)


# Registration order determines the order of the public help panels.
setup.register(app)
apps.register(app)


@app.command("ui", rich_help_panel=HOST)
def web_dashboard(
    target: Target = None,
    summary_for: Annotated[str | None, typer.Option(hidden=True)] = None,
    gateway: Annotated[bool, typer.Option("--gateway", hidden=True)] = False,
    logs: Annotated[
        bool, typer.Option("--logs", help="Allow on-demand summaries of recent log events.")
    ] = False,
    no_open: Annotated[
        bool, typer.Option("--no-open", help="Print the local URL without opening a browser.")
    ] = False,
    json_output: Json = False,
):
    """Open a local dashboard for this Mac or a saved SSH server. JSON returns one snapshot."""
    from . import ui
    from .config import NAME
    from .targets import Destination

    with errors(json_output):
        if summary_for is not None or gateway:
            if target is not None or not json_output or not re.fullmatch(NAME, summary_for or ""):
                raise ValueError("Invalid log summary request.")
            typer.echo(json.dumps(ui.log_summary(summary_for, gateway)))
            return
        destination = Destination(target)
        if json_output:
            typer.echo(json.dumps(destination.dashboard()))
        else:
            ui.serve(not no_open, logs=logs, destination=destination)


host.register(app)
backups.register(app)
headless.register(app)
