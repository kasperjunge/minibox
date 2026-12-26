"""Choose and preview onboarding goals."""

import sys
from contextlib import nullcontext
from pathlib import Path
from typing import Annotated, Literal

import typer
import yaml

from .. import remote
from .common import START, Json, Personal, Target, emit, errors, out


def guide_setup(target: str | None):
    from ..checklist import Plan

    out.print(f"Setup for {target or 'this Mac'} · Only checklist preferences will change.")
    out.print(
        "Dedicated adds power and Docker startup checks. Personal keeps your power preferences."
    )
    dedicated = typer.confirm("Use this Mac as a dedicated server?", default=False)
    plan = Plan(
        profile="dedicated" if dedicated else "personal",
        ssh=typer.confirm("Manage it from a laptop over SSH?", default=False),
        private=typer.confirm("Share apps privately with Tailscale?", default=False),
        domain=typer.confirm("Use your own domain with Cloudflare?", default=False),
        recovery=typer.confirm("Include display sleep and restart tests?", default=dedicated),
    )
    out.print(yaml.safe_dump(plan.model_dump(), sort_keys=False).strip())
    if not typer.confirm("Save these checklist preferences on the host?", default=True):
        raise typer.Abort()
    return plan


def setup(
    action: Annotated[
        Literal["guide", "status", "next", "resume", "check"], typer.Argument()
    ] = "status",
    personal: Personal = False,
    dedicated: Annotated[
        bool, typer.Option("--dedicated", help="Include dedicated server power checks.")
    ] = False,
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", help="Preview without saving checklist progress or preferences."),
    ] = False,
    plan: Annotated[
        Path | None, typer.Option(help="Import checklist preferences from local YAML.")
    ] = None,
    export: Annotated[
        Path | None, typer.Option(help="Save preferences to a new local YAML file.")
    ] = None,
    target: Target = None,
    json_output: Json = False,
):
    """Refresh setup checks. Use setup guide to choose your goals."""
    from .. import checklist

    with errors(json_output):
        if dry_run and (action == "guide" or export is not None):
            raise ValueError("Use --dry-run without guide or --export.")
        if personal and dedicated:
            raise ValueError("Choose either --personal or --dedicated.")
        profile = "personal" if personal else "dedicated" if dedicated else None
        if sum((action == "guide", profile is not None, plan is not None)) > 1:
            raise ValueError("Choose one of guide, --plan or a profile flag.")
        if export is not None and (export.exists() or export.is_symlink()):
            raise ValueError("Export destination already exists. Choose a new file.")
        chosen = None
        if action == "guide":
            if json_output:
                raise ValueError("The guide is interactive. Use --plan with --json.")
            chosen = guide_setup(target)
            action = "status"
        elif plan is not None:
            with nullcontext(sys.stdin) if str(plan) == "-" else plan.open() as stream:
                raw = stream.read(16385)
            chosen = checklist.parse(raw)
        if target is None:
            report = checklist.collect(profile, chosen, dry_run=dry_run)
        else:
            flags = [f"--{profile}"] if profile else []
            payload = b""
            if dry_run:
                flags.append("--dry-run")
            if chosen:
                flags.append("--plan=-")
                payload = yaml.safe_dump(chosen.model_dump(), sort_keys=False).encode()
            report = remote.call(target, "setup", action, *flags, payload=payload)
            report["server"] = target
        message = checklist.summary(report, action == "next")
        if target is not None:
            message = f"Server {target} · instructions run on the host\n{message}"
        if export is not None:
            prefs = checklist.preferences(report)
            with export.open("x") as stream:
                yaml.safe_dump(prefs.model_dump(), stream, sort_keys=False)
            message += f"\nPreferences saved to {export}"
        emit(report, json_output, message)


def register(app: typer.Typer) -> None:
    app.command(
        rich_help_panel=START, short_help="Prepare your Mac. Use setup guide to choose goals."
    )(setup)
