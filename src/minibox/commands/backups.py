"""Source backup, restore and rollback."""

from pathlib import Path
from typing import Annotated

import typer

from .. import recovery
from ..config import default_manifest
from .common import ADVANCED, Apply, Json, emit, errors


def backup(output: Path, manifest: Path = default_manifest, json_output: Json = False):
    """Save a source manifest and static files. Excludes images and mounted data."""
    with errors(json_output):
        report = recovery.backup(manifest, output)
        emit(report, json_output, f"Saved {report['name']} to {output} ({report['bytes']} bytes)")


def restore(file: Path, destination: Path, json_output: Json = False):
    """Unpack a trusted backup into a new directory without deploying."""
    with errors(json_output):
        report = recovery.restore(file, destination)
        emit(report, json_output, f"Restored {report['name']} into {destination}")


def rollback(
    name: str,
    file: Path,
    apply: Apply = False,
    data: Path | None = None,
    share: Annotated[bool, typer.Option("--share")] = False,
    publish: str | None = None,
    protect: str | None = None,
    json_output: Json = False,
):
    """Preview replacing an active app from a trusted source backup."""
    with errors(json_output):
        row = recovery.rollback(
            name, file, apply, data=data, share=share, publish=publish, protect=protect
        )
        emit(row, json_output, f"{name}  {row['status']}  {row['access']}  {row['url']}")


def register(app: typer.Typer) -> None:
    app.command(hidden=True)(restore)
    app.command(hidden=True)(rollback)
    app.command(
        rich_help_panel=ADVANCED,
        short_help="Save a manifest and static files.",
        epilog="Excludes images and mounted data. See minibox restore --help and minibox rollback --help.",
    )(backup)
