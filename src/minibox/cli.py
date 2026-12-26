"""One CLI for people and non-interactive agents."""

import json
from typing import Annotated

import typer

from .commands import apps, backups, headless, host, setup
from .commands.common import Json, errors, out

app = typer.Typer(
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
    """Watch Mochi run on the wheel. Press Ctrl+C to stop."""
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
host.register(app)
backups.register(app)
headless.register(app)
