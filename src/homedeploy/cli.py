"""One CLI for people and non-interactive agents."""

import json
import re
import shutil
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated

import typer
import yaml
from pydantic import ValidationError
from rich.console import Console
from rich.table import Table

from . import docker, runtime
from .config import App

app = typer.Typer(
    no_args_is_help=True,
    help="Host websites and apps on your Mac mini.",
    pretty_exceptions_enable=False,
    add_completion=False,
)
out = Console(highlight=False, markup=False)
err = Console(stderr=True, highlight=False, markup=False)
Json = Annotated[bool, typer.Option("--json", help="Write machine-readable JSON.")]
MANIFEST = Path("homedeploy.yaml")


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


@app.command()
def init(
    name: Annotated[str | None, typer.Argument(help="App name, defaults to this folder.")] = None,
    image: Annotated[
        str | None, typer.Option(help="Tagged Docker image. Omit for a static site.")
    ] = None,
    port: Annotated[int, typer.Option(help="HTTP port inside the image.")] = 8080,
    json_output: Json = False,
):
    """Create homedeploy.yaml and a starter site, or configure a Docker image."""
    with errors(json_output):
        default = re.sub("[^a-z0-9]+", "-", Path.cwd().name.lower()).strip("-")
        spec = App(name=name or default, image=image, port=port)
        if MANIFEST.exists():
            raise ValueError("homedeploy.yaml already exists. Edit it or run 'homedeploy deploy'.")
        fields = {"name": spec.name, "access": "local"}
        if image:
            fields.update(image=image, port=port)
        else:
            site = Path("public")
            if site.is_symlink():
                raise ValueError("Use a dedicated public directory.")
            site.mkdir(exist_ok=True)
            index = site / "index.html"
            if not index.exists():
                with index.open("x") as f:
                    f.write(
                        f'<!doctype html><meta charset="utf-8"><title>{spec.name}</title>\n'
                        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
                        "<style>body{font:1.2rem system-ui;max-width:38rem;margin:20vh auto;"
                        "padding:1rem;background:#f8f6ef;color:#143f35}code{color:#993f18}</style>\n"
                        f"<h1>{spec.name} is running.</h1><p>Edit <code>public/index.html</code> "
                        "and refresh to see your changes.</p>\n"
                    )
        with MANIFEST.open("x") as f:
            yaml.safe_dump(fields, f, sort_keys=False)
        emit(fields, json_output, f"Created {MANIFEST} for {spec.name}. Run homedeploy deploy.")


@app.command()
def deploy(
    manifest: Annotated[Path, typer.Argument(help="Path to homedeploy.yaml.")] = MANIFEST,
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
    json_output: Json = False,
):
    """Start or replace an app. Default access is loopback only."""
    with errors(json_output), runtime.lock():
        if not json_output and not dry_run:
            err.print("Checking images and starting the app…", style="dim")
        row = runtime.deploy(manifest, data, publish, share, dry_run, protect)
        message = (
            f"{row['name']}  {row['status']}  ·  {row['access']}  ·  {row['budget_mb']} MiB limit\n"
            f"{row['url']}"
        )
        if dry_run:
            message += f"\nImage: {row['image']}\nRead-only data: {row['data'] or 'none'}"
        elif row["domain"]:
            message += "\nConnector ready. Check DNS and access from a signed-out browser."
        emit(row, json_output, message)


@app.command("list")
def list_apps(
    stats: Annotated[bool, typer.Option("--stats", help="Sample live memory usage.")] = False,
    json_output: Json = False,
):
    """Show deployments, container status and memory limits including gateways."""
    with errors(json_output):
        capacity = docker.capacity()
        rows = runtime.listing(stats)
        if json_output:
            typer.echo(json.dumps(rows))
            return
        if not rows:
            out.print("No apps deployed. Start with homedeploy init.")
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
            f"Combined limits: {sum(r['budget_mb'] for r in rows)} MiB · Docker VM: {capacity} MiB",
            style="dim",
        )


@app.command()
def logs(
    name: str,
    lines: Annotated[int, typer.Option(min=1, max=2000)] = 50,
    gateway: Annotated[bool, typer.Option("--gateway", help="Show gateway logs instead.")] = False,
    json_output: Json = False,
):
    """Read recent logs without following them."""
    with errors(json_output):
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


@app.command()
def stop(name: str, json_output: Json = False):
    """Remove local containers and Serve route. Cloudflare DNS and credentials stay."""
    with errors(json_output), runtime.lock():
        docker.capacity()
        row = runtime.stop(name)
        message = f"Stopped {name}."
        if row["domain"]:
            message += f" Cloudflare still has the tunnel and DNS record for {row['domain']}."
        emit(row, json_output, message)


@app.command()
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
