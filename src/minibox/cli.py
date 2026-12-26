"""One CLI for people and non-interactive agents."""

import json
import re
import shutil
import sys
from contextlib import contextmanager, nullcontext
from pathlib import Path
from typing import Annotated, Literal

import typer
import yaml
from pydantic import ValidationError
from rich.console import Console
from rich.table import Table

from . import (
    docker,
    lima,
    maintenance,
    reachability,
    reboot,
    recovery,
    remote,
    runtime,
    schedule,
    server,
    starters,
)
from .config import NAME, App

app = typer.Typer(
    invoke_without_command=True,
    help="🐹 Host websites and apps on your Mac mini.",
    epilog="Run minibox for the dashboard. Use minibox COMMAND --help for details.",
    pretty_exceptions_enable=False,
    add_completion=False,
)
out = Console(highlight=False, markup=False)
err = Console(stderr=True, highlight=False, markup=False)
Json = Annotated[bool, typer.Option("--json", help="Write machine-readable JSON.")]
Target = Annotated[
    str | None, typer.Option("--server", help="Named SSH target. Defaults to this Mac.")
]
MANIFEST = Path("minibox.yaml")
LEGACY_MANIFEST = Path("homedeploy.yaml")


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


def default_manifest() -> Path:
    if not MANIFEST.exists() and LEGACY_MANIFEST.exists():
        return LEGACY_MANIFEST
    return MANIFEST


def emit(result, machine: bool, message: str):
    if machine:
        typer.echo(json.dumps(result, ensure_ascii=False))
    else:
        out.print(message)


@contextmanager
def errors(machine: bool):
    try:
        yield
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
def templates(
    name: Annotated[str | None, typer.Argument(help="Show one starter.")] = None,
    json_output: Json = False,
):
    """Browse built-in starter apps offline."""
    with errors(json_output):
        if name is not None:
            row = starters.describe(name)
            emit(row, json_output, f"{name} · {row['description']}\n{row['command']}")
            return
        rows = [starters.describe(key) for key in starters.CATALOG]
        if json_output:
            typer.echo(json.dumps(rows))
            return
        table = Table("Template", "Description", box=None, padding=(0, 1))
        for row in rows:
            table.add_row(row["name"], row["description"])
        out.print(table)
        out.print("Create a starter in this folder with minibox init --template NAME.")


def init(
    name: Annotated[str | None, typer.Argument(help="App name, defaults to this folder.")] = None,
    browse: Annotated[
        bool, typer.Option("--list", help="List starter templates without creating files.")
    ] = False,
    template: Annotated[str | None, typer.Option(help="Starter from minibox init --list.")] = None,
    image: Annotated[
        str | None, typer.Option(help="Tagged Docker image. Omit for a static site.")
    ] = None,
    port: Annotated[int, typer.Option(help="HTTP port inside the image.")] = 8080,
    json_output: Json = False,
):
    """Create minibox.yaml and a starter site, or configure a Docker image."""
    with errors(json_output):
        if browse:
            if name is not None or template is not None or image is not None or port != 8080:
                raise ValueError("Use --list without app creation options.")
            return templates(json_output=json_output)
        if template is not None and image is not None:
            raise ValueError("Choose either --template or --image.")
        default = re.sub("[^a-z0-9]+", "-", Path.cwd().name.lower()).strip("-")
        spec = App(name=name or default, image=image, port=port)
        existing = default_manifest()
        if existing.exists():
            raise ValueError(f"{existing} already exists. Edit it or run 'minibox deploy'.")
        fields = {"name": spec.name, "access": "local"}
        if image:
            fields.update(image=image, port=port)
        else:
            page = starters.render(template if template is not None else "static", spec.name)
            site = Path("public")
            if site.is_symlink():
                raise ValueError("Use a dedicated public directory.")
            site.mkdir(exist_ok=True)
            index = site / "index.html"
            if index.is_symlink() or (template is not None and index.exists()):
                raise ValueError("public/index.html already exists. Choose a fresh directory.")
            if not index.exists():
                with index.open("x", encoding="utf-8") as f:
                    f.write(page)
        with MANIFEST.open("x") as f:
            yaml.safe_dump(fields, f, sort_keys=False)
        emit(fields, json_output, f"Created {MANIFEST} for {spec.name}. Run minibox deploy.")


def deploy(
    manifest: Annotated[Path, typer.Argument(help="Path to minibox.yaml.")] = default_manifest,
    data: Annotated[
        Path | None, typer.Option(help="Mount this directory read-only at /data.")
    ] = None,
    share: Annotated[bool, typer.Option("--share", help="Allow tailnet access.")] = False,
    publish: Annotated[
        str | None, typer.Option(help="Allow public access on this exact hostname.")
    ] = None,
    protect: Annotated[
        str | None, typer.Option(help="Confirm the Cloudflare Access hostname.")
    ] = None,
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Check the plan without deploying.")
    ] = False,
    receive: Annotated[bool, typer.Option("--receive", hidden=True)] = False,
    target: Target = None,
    json_output: Json = False,
):
    """Start or replace an app. Default access is loopback only."""
    with errors(json_output):
        if not json_output and not dry_run:
            err.print("Checking images and starting the app…", style="dim")
        if target is not None:
            if receive or (data and not data.is_absolute()):
                raise ValueError("Remote --data must be an absolute directory on the server.")
            flags = []
            if share:
                flags.append("--share")
            for flag, value in (("data", data), ("publish", publish), ("protect", protect)):
                if value is not None:
                    flags.append(f"--{flag}={value}")
            payload = remote.bundle(manifest)
            args = ["deploy", "--receive", *flags]
            row = remote.call(target, *args, "--dry-run", payload=payload)
            if not isinstance(row, dict) or row.get("status") != "planned":
                raise RuntimeError("The server did not return a deployment plan.")
            if not dry_run:
                row = remote.call(target, *args, payload=payload)
        elif receive:
            row = remote.receive(
                sys.stdin.buffer.read(2 * remote.LIMIT + 1),
                data=data,
                publish=publish,
                share=share,
                dry_run=dry_run,
                protect=protect,
            )
        else:
            with runtime.lock():
                row = runtime.deploy(manifest, data, publish, share, dry_run, protect)
        message = (
            f"{row['name']}  {row['status']}  ·  {row['access']}  ·  {row['budget_mb']} MiB limit\n"
            f"{row['url']}"
        )
        if dry_run:
            if row.get("url_provisional"):
                message += " (provisional port, use the URL printed after deployment)"
            message += f"\nImage: {row['image']}\nRead-only data: {row['data'] or 'none'}"
        elif row["domain"] and not receive:
            message += "\nConnector ready.\n" + verify_site(row, target)
        if target is not None:
            row["server"] = target
            message = f"Server {target} (loopback URLs open on that server)\n{message}"
            if row["access"] == "local" and not dry_run:
                prefix = "minibox headless" if lima.active.get() else "minibox"
                message += (
                    f"\nOpen here with {prefix} tunnel {row['name']} --server {target} --open"
                )
        emit(row, json_output, message)


def verify_site(row: dict, target: str | None) -> str:
    retry = f"minibox verify {row['name']}"
    if target is not None:
        retry += f" --server {target}"
    row["verification"] = reachability.check(row["domain"], row["access"])
    return reachability.describe(row["verification"], row["access"], retry)


@app.command(hidden=True)
def verify(name: str, target: Target = None, json_output: Json = False):
    """Recheck a Cloudflare deployment from this computer without redeploying."""
    with errors(json_output):
        rows = remote.call(target, "list") if target is not None else runtime.listing()
        row = next((r for r in rows if r["name"] == name), None)
        if not row or row["access"] not in ("public", "protected"):
            raise ValueError("Choose a public or protected deployment from 'minibox status'.")
        if row["status"] != "running":
            raise RuntimeError(f"{name} is not running. Check 'minibox logs {name}'.")
        message = verify_site(row, target)
        emit(row, json_output, f"{name}  {row['url']}\n{message}")


@app.command(hidden=True)
def watch(
    manifest: Annotated[Path, typer.Argument(help="Path to minibox.yaml.")] = default_manifest,
    data: Annotated[Path | None, typer.Option(help="Read-only data directory.")] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Preview once and exit.")] = False,
    json_output: Json = False,
):
    """Deploy locally and redeploy on manifest or static site edits. Ctrl+C ends watch."""
    from . import watcher
    from .config import load

    with errors(json_output):
        manifest = manifest.resolve(strict=True)
        original = load(manifest)
        project = None
        try:
            for _ in watcher.changes(manifest, original):
                with runtime.lock():
                    if project and runtime.state(original.name)["project"] != project:
                        raise RuntimeError("Deployment replaced outside watch. Restart watch.")
                    try:
                        with errors(json_output):
                            row = watcher.deploy(manifest, data, original, dry_run)
                    except typer.Exit:
                        if project is None:
                            raise
                        continue
                if dry_run:
                    emit(row, json_output, f"Would watch {row['name']} · {row['url']}")
                    return
                project = row["project"]
                emit(row, json_output, f"Watching {row['name']} · {row['url']} · Ctrl+C to exit")
        except KeyboardInterrupt:
            return


@app.command(hidden=True)
def ssh(
    name: Annotated[str | None, typer.Argument(help="Saved server name.")] = None,
    target: Annotated[str | None, typer.Option("--server", help="Alternative to NAME.")] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Preview without connecting.")] = False,
    json_output: Json = False,
):
    """Open an SSH shell on a saved Mac. Omit NAME for a single server. JSON only previews."""
    with errors(json_output):
        if name is not None and target is not None:
            raise ValueError("Use either NAME or --server, not both.")
        server_name, alias = remote.shell_target(name if name is not None else target)
        if dry_run or json_output:
            emit(
                {"status": "planned", "server": server_name, "alias": alias},
                json_output,
                f"Would open an SSH shell on {server_name} using alias {alias}.",
            )
            return
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            raise ValueError("Run minibox connect in a terminal or use --dry-run to preview.")
        remote.shell(alias)


def open_app(name: str, json_output: Json = False):
    """Open a running app on this Mac. With --json, only return its URL."""
    import webbrowser

    with errors(json_output):
        if not re.fullmatch(NAME, name):
            raise ValueError("Invalid app name.")
        docker.check_local()
        row = next((r for r in runtime.listing() if r["name"] == name), None)
        if row is None:
            raise ValueError(f"No deployment named {name}. Run 'minibox status'.")
        runtime.check_engine(row)
        if row["status"] != "running":
            raise RuntimeError(f"{name} is not running. Check 'minibox logs {name}'.")
        url = row.get("url") or ""
        if row["access"] == "local":
            port = row.get("local_port")
            valid = (
                isinstance(port, int)
                and 1024 <= port <= 65535
                and url == f"http://127.0.0.1:{port}"
            )
        elif row["access"] == "private":
            host, _, port_text = url.rpartition(":")
            valid = port_text == str(row["https_port"]) and re.fullmatch(
                r"https://[a-zA-Z0-9.-]+", host
            )
        else:
            valid = url == f"https://{row['domain']}" and re.fullmatch(r"https://[a-z0-9.-]+", url)
        if not valid:
            raise ValueError("Invalid deployment URL.")
        if not json_output and not webbrowser.open(url):
            raise RuntimeError(f"Could not launch the browser. Open {url} manually.")
        emit({"name": name, "url": url}, json_output, f"Opening {url}")


@app.command(hidden=True)
def top(
    ctx: typer.Context,
    interval: Annotated[int, typer.Option(min=1, help="Seconds between samples.")] = 3,
    no_mascot: Annotated[bool, typer.Option("--no-mascot", help="Hide Mochi.")] = False,
    json_output: Json = False,
):
    """Refresh the local dashboard until Ctrl+C. Pipes and --json get one snapshot."""
    show_dashboard(json_output, mascot=ctx.obj["mascot"] and not no_mascot, interval=interval)


@app.command("list", hidden=True)
def list_apps(
    stats: Annotated[bool, typer.Option("--stats", help="Sample live memory usage.")] = False,
    target: Target = None,
    json_output: Json = False,
):
    """Show deployments, container status and memory limits including gateways."""
    with errors(json_output):
        if target is not None:
            rows = remote.call(target, "list", *(["--stats"] if stats else []))
            capacity = None
        else:
            capacity = docker.capacity()
            rows = runtime.listing(stats)
        if json_output:
            typer.echo(json.dumps(rows))
            return
        if not rows:
            out.print("No apps deployed. Start with minibox init.")
            return
        table = Table(
            "App",
            "Status",
            "Access",
            "Used / limit" if stats else "Limit",
            "URL",
            box=None,
            padding=(0, 1),
        )
        for row in rows:
            used = f"{row['used_mb']} / " if stats else ""
            table.add_row(
                row["name"],
                row["status"],
                row["access"],
                f"{used}{row['budget_mb']} MiB",
                row["url"],
            )
        out.print(table)
        out.print(
            f"Combined limits: {sum(r['budget_mb'] for r in rows)} MiB"
            + (f" · Docker VM: {capacity} MiB" if capacity else f" · Server {target}"),
            style="dim",
        )


def logs(
    name: str,
    lines: Annotated[int, typer.Option(min=1, max=2000)] = 50,
    gateway: Annotated[bool, typer.Option("--gateway", help="Show gateway logs instead.")] = False,
    target: Target = None,
    json_output: Json = False,
):
    """Read recent logs without following them."""
    with errors(json_output):
        if target is not None:
            flags = ["--gateway"] if gateway else []
            row = remote.call(target, "logs", f"--lines={lines}", *flags, "--", name)
            emit(row, json_output, "\n".join(row["lines"]) or "No logs yet.")
            return
        docker.capacity()
        result = runtime.compose(
            runtime.state(name),
            "logs",
            "--no-color",
            "--no-log-prefix",
            "--tail",
            str(lines),
            "gateway" if gateway else "app",
        )
        emit({"name": name, "lines": result.splitlines()}, json_output, result or "No logs yet.")


def stop(name: str, json_output: Json = False):
    """Remove local containers and Serve route. Cloudflare DNS and credentials stay."""
    with errors(json_output), runtime.lock():
        docker.capacity()
        row = runtime.stop(name)
        message = f"Stopped {name}."
        if row["domain"]:
            message += f" Cloudflare still has the tunnel and DNS record for {row['domain']}."
        emit(row, json_output, message)


@app.command(hidden=True)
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
Personal = Annotated[bool, typer.Option("--personal", help="Keep existing power preferences.")]


def guide_setup(target: str | None):
    from .checklist import Plan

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
    from . import checklist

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


@app.command(hidden=True)
def checkup(personal: Personal = False, target: Target = None, json_output: Json = False):
    """Check local app health, resources and host settings without changing them."""
    from . import checkup as health

    with errors(json_output):
        if target is None:
            report = health.collect(personal)
        else:
            report = remote.call(target, "checkup", *(["--personal"] if personal else []))
            report["server"] = target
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
        lines.append(
            f"{row['name']}  {row['status']}  {row['access']}  {used}{row['budget_mb']} MiB limit"
        )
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


@server_app.command("status")
def server_status(target: Target = None, json_output: Json = False):
    """Show host resources and managed container states."""
    with errors(json_output):
        report = (
            remote.call(target, "server", "status")
            if target is not None
            else server.overview(stats=True)
        )
        emit(report, json_output, server_summary(report))


@server_app.command("doctor")
def server_doctor(personal: Personal = False, target: Target = None, json_output: Json = False):
    """Inspect host readiness without changing settings."""
    with errors(json_output):
        report = (
            remote.call(target, "server", "doctor", *(["--personal"] if personal else []))
            if target is not None
            else server.diagnose(personal)
        )
        emit(report, json_output, server_summary(report))


def choose_setup() -> tuple[bool, bool]:
    out.print("How will you use this Mac?")
    out.print("  1  Personal computer — keep current power settings")
    out.print("  2  Dedicated server — stay awake, use Docker Desktop after sign-in")
    out.print("  3  Dedicated server before sign-in — experimental, local apps only")
    while True:
        choice = typer.prompt("Choose 1, 2 or 3", default="1")
        if choice in ("1", "2", "3"):
            return choice == "1", choice == "3"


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


@server_app.command("setup")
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
    """Choose how this Mac hosts apps. JSON previews unless --apply is given."""
    with errors(json_output):
        if dry_run and apply:
            raise ValueError("Choose either --dry-run or --apply.")
        if only and (not dedicated or before_login):
            raise ValueError("Use --only with --dedicated and without --before-login.")
        if personal and (dedicated or before_login):
            raise ValueError("Choose a personal or dedicated setup.")
        if not any((personal, dedicated, before_login, dry_run, apply, json_output)):
            personal, before_login = choose_setup()
        if before_login:
            select_lima(ctx)
        report = server.setup_plan(personal, only)
        plan = report.get("before_login")
        if not json_output:
            show_setup(report)
        if report["status"] == "blocked":
            if apply:
                report["error"] = "Resolve setup blockers before applying changes."
        elif report["status"] == "planned" and not dry_run:
            if not apply and not json_output:
                apply = typer.confirm(
                    "Apply this setup plan?" if plan else "Apply these power settings?",
                    default=False,
                )
                if not apply:
                    report["status"] = "declined"
            if apply:
                server.apply_setup(report, json_output)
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


@server_app.command("add")
def server_add(name: str, alias: str, json_output: Json = False):
    """Save an existing SSH alias locally. Check connectivity with server status."""
    with errors(json_output):
        emit(
            remote.add(name, alias),
            json_output,
            f"Saved {name}. Run minibox server status --server {name}.",
        )


@server_app.command("test")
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
        if target is not None:
            flags = ["--reset"] if reset else []
            if project is not None:
                flags.append(f"--project={project}")
            if begin_reboot:
                flags.append("--begin-reboot")
            if passed is not None:
                flags.append(f"--pass={passed}")
            report = remote.call(target, "server", "test", *flags, "--", name)
        else:
            report = remote.acceptance(name, passed, reset, begin_reboot, project)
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


@server_app.command("monitor")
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
    json_output: Json = False,
):
    """Run once. Exit nonzero on any issue."""
    with errors(json_output):
        report = maintenance.monitor(min_free, no_public, heartbeat, required or [])
        lines = [f"Disk free {report['free_gib']} GiB"]
        lines.extend(f"{r['name']}  {r['access']}  {r['status']}" for r in report["apps"])
        lines.extend(report["issues"] or ["Checks passed"])
        if report["heartbeat_sent"]:
            lines.append("Heartbeat sent")
        emit(report, json_output, "\n".join(lines))
    if report["issues"]:
        raise typer.Exit(1)


@server_app.command("audit")
def server_audit(json_output: Json = False):
    """Review host access and credential permissions without changing them."""
    with errors(json_output):
        report = maintenance.audit()
        lines = [
            f"Firewall {report['firewall']} · Remote Login {report['remote_login']}",
            f"{report['permission_warnings']} permission warnings across {report['paths_checked']} paths",
        ]
        emit(report, json_output, "\n".join(lines + report["manual"]))


Apply = Annotated[bool, typer.Option("--apply", help="Execute the previewed operation.")]


@server_app.command("cleanup")
def server_cleanup(name: str, apply: Apply = False, json_output: Json = False):
    """Preview removal of one interrupted staging project."""
    with errors(json_output):
        report = recovery.cleanup(name, apply)
        emit(report, json_output, f"{report.get('project', name)}  {report['status']}")


def backup(output: Path, manifest: Path = default_manifest, json_output: Json = False):
    """Save a source manifest and static files. Excludes images and mounted data."""
    with errors(json_output):
        report = recovery.backup(manifest, output)
        emit(report, json_output, f"Saved {report['name']} to {output} ({report['bytes']} bytes)")


@app.command(hidden=True)
def restore(file: Path, destination: Path, json_output: Json = False):
    """Unpack a trusted backup into a new directory without deploying."""
    with errors(json_output):
        report = recovery.restore(file, destination)
        emit(report, json_output, f"Restored {report['name']} into {destination}")


@app.command(hidden=True)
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


@server_app.command("schedule")
def server_schedule(
    action: str = typer.Argument("status", help="status, install or remove"),
    minutes: Annotated[int, typer.Option(min=1, max=1440)] = 5,
    required: Annotated[list[str] | None, typer.Option("--require")] = None,
    min_free: Annotated[int, typer.Option("--min-free-gib", min=0)] = 5,
    no_public: Annotated[bool, typer.Option("--no-public")] = False,
    heartbeat: Annotated[bool, typer.Option("--heartbeat")] = False,
    apply: Apply = False,
    json_output: Json = False,
):
    """Preview or manage a login-session monitor. Use --apply to install or remove."""
    with errors(json_output):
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
    apply: Apply = False,
    json_output: Json = False,
):
    """Inspect startup dependencies and verify managed deployments across a reboot."""
    with errors(json_output):
        if target is not None:
            flags = ["--apply"] if apply else []
            report = remote.call(target, "server", "recovery", *flags, "--", action)
        else:
            report = reboot.report(action, apply)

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
            lines.append("Preview power recovery with minibox server setup --dry-run.")
        lines.extend(f"{row['name']}  {row['status']}" for row in report["apps"])
        lines.extend(report["issues"])
        emit(report, json_output, "\n".join(lines))
    if report["status"] == "incomplete":
        raise typer.Exit(1)


lima_app = typer.Typer(no_args_is_help=True, help="Experimental loopback-only Lima VM.")
app.add_typer(
    lima_app, name="headless", hidden=True, help="Experimental local apps before desktop sign-in."
)
app.add_typer(lima_app, name="lima", hidden=True)


@lima_app.callback()
def select_lima(ctx: typer.Context):
    token = lima.active.set(True)
    ctx.call_on_close(lambda: lima.active.reset(token))


@lima_app.command("setup")
def lima_setup(
    action: str = typer.Argument("status", help="status, create, start, enable or disable"),
    apply: Apply = False,
    json_output: Json = False,
):
    """Preview or apply VM creation, startup and system boot registration."""
    with errors(json_output):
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


@app.command("tunnel", hidden=True)
@lima_app.command("tunnel")
def tunnel_app(
    name: str,
    target: Annotated[str, typer.Option("--server", help="Named SSH target.")],
    port: Annotated[
        int | None,
        typer.Option(min=1024, max=65535, help="Local port, automatically chosen by default."),
    ] = None,
    browser: Annotated[
        bool, typer.Option("--open", help="Open the verified URL in your browser.")
    ] = False,
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Inspect the app without binding a port.")
    ] = False,
    json_output: Json = False,
):
    """Access a loopback app through SSH until Ctrl+C."""
    from . import tunnel

    with errors(json_output):
        alias = remote.ssh_alias(target)
        destination = tunnel.destination(target, name)
        report = {"name": name, "server": target, "remote_port": destination}
        if dry_run:
            emit(
                {**report, "status": "planned", "port": port},
                json_output,
                f"Would forward 127.0.0.1:{port or 'auto'} to {target} loopback port {destination}.",
            )
            return
        try:
            with tunnel.forward(alias, destination, port) as (url, proc):
                emit(
                    {**report, "status": "ready", "url": url},
                    json_output,
                    f"{name} on {target}  {url}\nKeep this command running. Press Ctrl+C to disconnect.",
                )
                if browser:
                    import webbrowser

                    if not webbrowser.open(url):
                        err.print("Open the printed URL manually.")
                proc.wait()
        except KeyboardInterrupt:
            return
    err.print("SSH tunnel disconnected.")
    raise typer.Exit(1)


# Keep the public help order independent of implementation and compatibility aliases.
START = "Get started"
APPS = "Manage apps"
HOST = "Manage your server"
ADVANCED = "Advanced"

app.command(rich_help_panel=START, short_help="Prepare your Mac. Use setup guide to choose goals.")(
    setup
)
app.command(rich_help_panel=START, short_help="Create an app or browse templates with --list.")(
    init
)
app.command(
    rich_help_panel=START,
    short_help="Deploy or update an app. Local by default.",
    epilog="Use minibox watch for local edits or minibox verify NAME to recheck a Cloudflare site.",
)(deploy)
app.command(
    "open",
    rich_help_panel=APPS,
    short_help="Open an app deployed on this Mac.",
    epilog="For a remote loopback app use minibox tunnel NAME --server ALIAS --open.",
)(open_app)
app.command(rich_help_panel=APPS)(logs)
app.command(rich_help_panel=APPS, short_help="Stop an app and remove its local services.")(stop)
app.command(
    "status",
    rich_help_panel=HOST,
    short_help="List apps, URLs and resource limits.",
    epilog="Run minibox top for a live dashboard or minibox server status for host resources.",
)(list_apps)
app.command(
    "check",
    rich_help_panel=HOST,
    short_help="Check app health and Mac settings.",
    epilog="Use minibox doctor for Docker tools, minibox verify NAME for Cloudflare or minibox server test NAME for manual checks.",
)(checkup)
app.command("connect", rich_help_panel=HOST, short_help="Open an SSH shell on a saved Mac.")(ssh)
app.command(
    rich_help_panel=ADVANCED,
    short_help="Save a manifest and static files.",
    epilog="Excludes images and mounted data. See minibox restore --help and minibox rollback --help.",
)(backup)
app.add_typer(
    server_app,
    name="server",
    rich_help_panel=ADVANCED,
    help="Configure hosts, monitoring and recovery.",
    epilog="For experimental before-login hosting see minibox headless --help.",
)
