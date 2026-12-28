"""Create, deploy and access applications."""

import json
import re
import sys
from pathlib import Path
from typing import Annotated

import typer
import yaml
from rich.table import Table

from .. import (
    bundle,
    docker,
    lima,
    reachability,
    remote,
    runtime,
    starters,
)
from ..config import MANIFEST, NAME, App, default_manifest
from ..targets import Destination
from .common import (
    APPS,
    START,
    DryRun,
    Json,
    Target,
    emit,
    err,
    errors,
    out,
    require_local,
    require_preview,
)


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
            raise ValueError(
                f"{existing} already exists. Preview here with minibox --local deploy --dry-run --json."
            )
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
        emit(
            fields,
            json_output,
            f"Created {MANIFEST} for {spec.name}. Preview here with minibox --local deploy --dry-run --json.",
        )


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
    expected_engine: Annotated[str | None, typer.Option(hidden=True)] = None,
    receive: Annotated[bool, typer.Option("--receive", hidden=True)] = False,
    target: Target = None,
    json_output: Json = False,
):
    """Start or replace an app. Default access is loopback only."""
    with errors(json_output):
        if not json_output and not dry_run:
            err.print(
                f"Checking images and starting the app on {target or 'this Mac'}…", style="dim"
            )
        if target and dry_run and not json_output:
            err.print(f"Previewing on server {target}…", style="dim")
        if expected_engine is not None and not receive:
            raise ValueError("Engine verification is only for incoming deployments.")
        if receive:
            if target is not None:
                raise ValueError("Cannot forward an incoming deployment.")
            row = runtime.receive(
                bundle.read(sys.stdin.buffer),
                expected_engine=expected_engine,
                data=data,
                publish=publish,
                share=share,
                dry_run=dry_run,
                protect=protect,
            )
        else:
            row = Destination(target).deploy(manifest, data, publish, share, dry_run, protect)
        message = (
            f"{row['name']}  {row['status']}  ·  {row['access']}  ·  {row['budget_mb']} MiB limit\n"
            f"{row['url']}"
        )
        if dry_run:
            if row.get("url_provisional"):
                message += " (provisional port, use the URL printed after deployment)"
            message += f"\nImage: {row['image']}\nRead-only data: {row['data'] or 'none'}"
            if not receive and row["access"] == "local":
                message += "\nReview the plan, then repeat without --dry-run."
        elif row["domain"] and not receive:
            message += "\nConnector ready.\n" + verify_site(row, target)
        elif not receive and target is None and not lima.active.get() and row["access"] == "local":
            message += f"\nOpen on this Mac with minibox --local open {row['name']}."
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
    retry = f"minibox check {row['name']}"
    if target is not None:
        retry += f" --server {target}"
    row["verification"] = reachability.check(row["domain"], row["access"])
    return reachability.describe(row["verification"], row["access"], retry)


def running_app(name: str, destination: Destination) -> dict:
    rows = destination.inventory()
    row = next((r for r in rows if r["name"] == name), None)
    if not row:
        raise ValueError(f"No deployment named {name}. Run minibox status.")
    if row["status"] != "running":
        raise RuntimeError(f"{name} is not running. Check 'minibox logs {name}'.")
    return row


def verify(name: str, target: Target = None, json_output: Json = False):
    """Recheck a Cloudflare deployment from this computer without redeploying."""
    with errors(json_output):
        row = running_app(name, Destination(target))
        if row["access"] not in ("public", "protected"):
            raise ValueError("Choose a public or protected deployment from 'minibox status'.")
        message = verify_site(row, target)
        emit(row, json_output, f"{name}  {row['url']}\n{message}")


def watch(
    ctx: typer.Context,
    manifest: Annotated[Path, typer.Argument(help="Path to minibox.yaml.")] = default_manifest,
    data: Annotated[Path | None, typer.Option(help="Read-only data directory.")] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Preview once and exit.")] = False,
    json_output: Json = False,
):
    """Deploy locally and redeploy on manifest or static site edits. Ctrl+C ends watch."""
    from .. import watcher
    from ..config import load

    with errors(json_output):
        require_local(ctx)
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


def open_app(ctx: typer.Context, name: str, dry_run: DryRun = False, json_output: Json = False):
    """Open a running app on this Mac. Use --dry-run --json to look up its URL."""
    import webbrowser

    with errors(json_output):
        require_local(ctx)
        require_preview(dry_run, json_output)
        if not re.fullmatch(NAME, name):
            raise ValueError("Invalid app name.")
        docker.check_local()
        row = next((r for r in runtime.listing() if r["name"] == name), None)
        if row is None:
            raise ValueError(f"No deployment named {name}. Run 'minibox status'.")
        if "compose_service" in row:
            raise ValueError("Use the existing Compose route. The listed URL is for health checks.")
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
        if not dry_run and not webbrowser.open(url):
            raise RuntimeError(f"Could not launch the browser. Open {url} manually.")
        emit(
            {"name": name, "url": url},
            json_output,
            f"Would open {url}" if dry_run else f"Opening {url}",
        )


def list_apps(
    stats: Annotated[bool, typer.Option("--stats", help="Sample live memory usage.")] = False,
    target: Target = None,
    json_output: Json = False,
):
    """Show deployments, container status and memory limits including gateways."""
    with errors(json_output):
        destination = Destination(target)
        if json_output:
            rows, _ = destination.list_apps(stats)
            typer.echo(json.dumps(rows))
            return
        if lima.active.get():
            rows, capacity = destination.list_apps(stats)
        else:
            report = destination.status()
            rows = report["apps"]
            capacity = report["docker_mb"] if not target else None
            if report["docker_error"]:
                err.print(report["docker_error"], style="yellow")
        if not rows:
            if target:
                out.print(f"Server {target}")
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
            used = f"{row['used_mb']} / " if stats and row.get("used_mb") is not None else ""
            links = [
                r["url"] + (" (restricted paths)" if r["restricted"] else "")
                for r in row.get("routes", [])
            ]
            if row.get("route_review"):
                links.append("Review routes with minibox inspect " + row["name"])
            if not links and row["access"] != "external" and not row.get("route_drift"):
                links = [row["url"]]
            table.add_row(
                row["name"],
                row["status"],
                row.get("exposure", row["access"]),
                f"{used}{row['budget_mb']} MiB" if row["budget_mb"] else f"{used}uncapped",
                "\n".join(links) or "—",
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
        row = Destination(target).logs(name, lines, gateway)
        emit(row, json_output, "\n".join(row["lines"]) or "No logs yet.")


def stop(
    name: str,
    target: Target = None,
    dry_run: DryRun = False,
    json_output: Json = False,
    expected_projects: Annotated[
        str | None, typer.Option("--expected-projects", hidden=True)
    ] = None,
    expected_engine: Annotated[str | None, typer.Option("--expected-engine", hidden=True)] = None,
):
    """Remove a Minibox deployment on the selected Mac. Preview with --dry-run."""
    with errors(json_output):
        row = Destination(target).stop(name, dry_run, expected_projects, expected_engine)
        message = f"Stopped {name}."
        if dry_run:
            message = f"Would stop {name} and remove projects: {', '.join(row['projects'])}."
            if row["serve_port"]:
                message += f" Would remove the Serve route on port {row['serve_port']}."
        if row["domain"]:
            message += f" Cloudflare still has the tunnel and DNS record for {row['domain']}."
        if target:
            message = f"Server {target} · {message}"
        emit(row, json_output, message)


def tunnel_app(
    name: str,
    target: Target = None,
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
    from .. import tunnel

    with errors(json_output):
        if target is None:
            raise ValueError("Choose --server or set a default with minibox server use NAME.")
        alias = remote.ssh_alias(target)
        destination = tunnel.destination(alias, name)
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


def register(app: typer.Typer) -> None:
    app.command(hidden=True)(templates)
    app.command(hidden=True)(verify)
    app.command(hidden=True)(watch)
    app.command("list", hidden=True)(list_apps)
    app.command("tunnel", hidden=True)(tunnel_app)
    app.command(rich_help_panel=START, short_help="Start from a template or image")(init)
    app.command(
        rich_help_panel=START,
        short_help="Deploy · loopback by default",
        epilog="Use minibox watch for local edits or minibox check NAME to recheck a Cloudflare site.",
    )(deploy)
    app.command(
        "open",
        rich_help_panel=APPS,
        short_help="Open an app on this Mac",
        epilog="For a remote loopback app use minibox tunnel NAME --server ALIAS --open.",
    )(open_app)
    app.command(rich_help_panel=APPS, short_help="Read recent app logs")(logs)
    app.command(rich_help_panel=APPS, short_help="Remove an app on the selected Mac")(stop)
