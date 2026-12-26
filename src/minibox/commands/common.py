"""Shared CLI options, output and error handling."""

import json
from contextlib import contextmanager
from typing import Annotated

import typer
import yaml
from pydantic import ValidationError
from rich.console import Console

from .. import lima, remote

out = Console(highlight=False, markup=False)
err = Console(stderr=True, highlight=False, markup=False)
Json = Annotated[bool, typer.Option("--json", help="Write machine-readable JSON.")]


def resolve_target(ctx: typer.Context, value: str | None) -> str | None:
    if ctx.find_root().obj["local"]:
        if value is not None:
            raise typer.BadParameter("Choose either --local or --server.")
        return None
    if value is not None:
        return value
    try:
        return remote.default_server()
    except (ValueError, OSError) as exc:
        raise typer.BadParameter(str(exc)) from exc


Target = Annotated[
    str | None,
    typer.Option("--server", callback=resolve_target, help="Override the saved default server."),
]


def require_local(ctx: typer.Context):
    if resolve_target(ctx, None):
        raise ValueError(
            "This operation runs on this Mac only. Use minibox --local or connect to the host."
        )


Personal = Annotated[bool, typer.Option("--personal", help="Keep existing power preferences.")]

DryRun = Annotated[bool, typer.Option("--dry-run", help="Preview without applying changes.")]
Apply = Annotated[bool, typer.Option("--apply", help="Execute the previewed operation.")]


START = "Get started"
APPS = "Manage apps"
HOST = "Manage your server"
ADVANCED = "Advanced"


def validate_mode(dry_run: bool, apply: bool):
    if dry_run and apply:
        raise ValueError("Choose either --dry-run or --apply.")


def require_preview(dry_run: bool, machine: bool):
    """Old JSON lookups must never start an interactive session."""
    if machine and not dry_run:
        raise typer.BadParameter("Use --dry-run --json to preview, or omit --json to launch.")


def emit(result, machine: bool, message: str):
    if machine:
        typer.echo(json.dumps(result, ensure_ascii=False))
    else:
        out.print(message)


@contextmanager
def errors(machine: bool):
    try:
        yield
    except (typer.Exit, typer.Abort):
        raise
    except (ValueError, RuntimeError, OSError, yaml.YAMLError) as exc:
        message = str(exc)
        if isinstance(exc, ValidationError):
            message = "\n".join(
                f"{'.'.join(map(str, e['loc'])) or 'manifest'}: {e['msg']}" for e in exc.errors()
            )
        if machine:
            typer.echo(json.dumps({"error": message}))
        else:
            err.print(f"Error: {message}", style="red")
        raise typer.Exit(1) from exc


def select_lima(ctx: typer.Context):
    token = lima.active.set(True)
    ctx.call_on_close(lambda: lima.active.reset(token))
