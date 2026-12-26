"""Route explicit checks without contacting shared URLs during host inspections."""

from typing import Annotated

import typer

from .. import remote, runtime
from . import host
from .apps import running_app, verify_site
from .common import Json, Personal, Target, emit, errors

MANUAL = "Manual checks"
STRICT = "Monitoring"


def check(
    name: Annotated[
        str | None,
        typer.Argument(help="Probe a local gateway or check a Cloudflare URL from here."),
    ] = None,
    target: Target = None,
    personal: Personal = False,
    security: Annotated[
        bool, typer.Option("--security", help="Review host access and file permissions.")
    ] = False,
    strict: Annotated[
        bool, typer.Option("--strict", help="Run the operational monitor once.")
    ] = False,
    manual: Annotated[bool, typer.Option("--manual", help="Show manual tests for NAME.")] = False,
    project: Annotated[
        str | None, typer.Option(rich_help_panel=MANUAL, help="Require this deployment ID.")
    ] = None,
    passed: Annotated[
        str | None, typer.Option("--pass", rich_help_panel=MANUAL, help="Record a verified step.")
    ] = None,
    begin_reboot: Annotated[
        bool,
        typer.Option(
            "--begin-reboot",
            rich_help_panel=MANUAL,
            help="Record boot session before a planned restart.",
        ),
    ] = False,
    reset: Annotated[
        bool, typer.Option("--reset", rich_help_panel=MANUAL, help="Clear manual evidence.")
    ] = False,
    min_free: Annotated[
        int | None,
        typer.Option(
            "--min-free-gib",
            min=0,
            rich_help_panel=STRICT,
            help="Free disk minimum (default 5 GiB).",
        ),
    ] = None,
    no_public: Annotated[bool, typer.Option("--no-public", rich_help_panel=STRICT)] = False,
    required: Annotated[list[str] | None, typer.Option("--require", rich_help_panel=STRICT)] = None,
    heartbeat: Annotated[
        bool,
        typer.Option(
            "--heartbeat", rich_help_panel=STRICT, help="Ping the configured endpoint on success."
        ),
    ] = False,
    json_output: Json = False,
):
    """Check host health using the saved profile, or inspect one app."""
    with errors(json_output):
        if sum((name is not None, security, strict, personal)) > 1:
            raise ValueError("Choose one of NAME, --security, --strict or --personal.")
        if not strict and (min_free is not None or no_public or required or heartbeat):
            raise ValueError("Use monitoring options with --strict.")
        if manual and name is None:
            raise ValueError("Choose an app with check NAME --manual.")
        if not manual and (project is not None or passed is not None or begin_reboot or reset):
            raise ValueError("Use manual test options with NAME --manual.")
        if security:
            return host.server_audit(json_output, target)
        if strict:
            return host.server_monitor(
                5 if min_free is None else min_free,
                no_public,
                required,
                heartbeat,
                target,
                json_output,
            )
        if name is None:
            return host.checkup(personal, target, json_output)
        if manual:
            return host.server_test(name, target, project, passed, begin_reboot, reset, json_output)

        row = running_app(name, target)
        if row["access"] in ("public", "protected"):
            message = verify_site(row, target)
        else:
            if target is not None:
                result = remote.call(
                    target, "server", "test", f"--project={row['project']}", "--", name
                )
                healthy = result["http"] == "passed"
            else:
                healthy = runtime.health(row) == "running"
            if not healthy:
                raise RuntimeError(f"{name} failed its local gateway check.")
            row["http"] = "passed"
            message = "Loopback HTTP passed."
            if row["access"] == "private":
                message += " Verify tailnet access from another device."
        if target is not None:
            row["server"] = target
        emit(row, json_output, f"{name}  {row['url']}\n{message}")
