"""Read-only snapshots of this Mac and its managed apps."""

import time

import psutil
from rich import box
from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from . import remote, server
from .config import default_manifest


def metrics() -> dict:
    report = {}
    report["model"] = server.read("/usr/sbin/sysctl", "-n", "hw.model") or None
    report["chip"] = server.read("/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string") or None
    report["cpu_percent"] = psutil.cpu_percent(interval=0.2)
    report["memory_percent"] = psutil.virtual_memory().percent
    return report


def snapshot() -> dict:
    report = server.overview(stats=True)
    report.update(metrics())
    report["next"] = next_action(report)
    return report


def selected_snapshot(target: str | None) -> dict:
    if target is None:
        return snapshot()
    report = dict(remote.call(remote.ssh_alias(target), "top"), server=target)
    if not SNAPSHOT_FIELDS.issubset(report):
        raise RuntimeError("Update Minibox on the server to show its dashboard.")
    report["next"] = next_action(report)
    return report


SNAPSHOT_FIELDS = {
    "apps",
    "model",
    "chip",
    "cpu_percent",
    "memory_percent",
    "memory_mb",
    "uptime_seconds",
    "docker_error",
    "disk_free_gib",
    "disk_total_gib",
}


def next_action(report: dict) -> dict[str, str]:
    """Suggest one action without probing apps or refreshing setup."""
    apps = report["apps"]
    if report["docker_error"]:
        return {"reason": "Check Docker Desktop", "command": "minibox check"}
    for app in apps:
        if app["status"] != "running":
            return {
                "reason": "Inspect the first unavailable app",
                "command": f"minibox logs {app['name']}",
            }
    if report["disk_free_gib"] < 5:
        return {"reason": "Low disk space", "command": "minibox check"}
    if report.get("server"):
        if len(apps) == 1 and apps[0]["access"] == "local":
            return {
                "reason": "Open through SSH",
                "command": f"minibox tunnel {apps[0]['name']} --open",
            }
        return {"reason": "See server details", "command": "minibox status"}
    if not apps:
        if default_manifest().is_file():
            return {"reason": "Preview this project", "command": "minibox deploy --dry-run --json"}
        return {
            "reason": "Try a local timer in a fresh directory",
            "command": "minibox init --template focus",
        }
    if len(apps) == 1 and apps[0]["access"] == "local":
        return {"reason": "Open on this Mac", "command": f"minibox open {apps[0]['name']}"}
    return {"reason": "See app URLs", "command": "minibox status"}


def uptime(seconds: int | None) -> str:
    if seconds is None:
        return "unavailable"
    days, minutes = divmod(seconds // 60, 1440)
    hours, minutes = divmod(minutes, 60)
    return (f"{days}d " if days else "") + f"{hours}h {minutes}m"


def resources(report: dict, width: int) -> Table:
    table = Table.grid(padding=(0, 1))
    total = report["disk_total_gib"]
    free = report["disk_free_gib"]
    ram = report["memory_mb"]
    for label, percent, detail in (
        ("CPU", report["cpu_percent"], ""),
        ("Memory", report["memory_percent"], f"{ram / 1024:g} GiB total" if ram else ""),
        ("Disk", 100 * (1 - free / total) if total else None, f"{free:g} GiB free"),
    ):
        size = min(22, max(0, width - 36))
        filled = round(size * (percent or 0) / 100)
        bar = Text("█" * filled, style="bold cyan")
        bar.append("░" * (size - filled), style="dim")
        value = f"{percent:3.0f}%" if percent is not None else "   —"
        table.add_row(label, bar, Text(value, style="bold"), Text(detail, style="dim"))
    return table


def deployments(apps: list[dict], width: int) -> Table | Text:
    table = Table(
        "App",
        "Status",
        "Access",
        "Used / limit",
        box=box.SIMPLE,
        expand=True,
        padding=(0, 1),
        show_edge=False,
    )
    table.columns[-1].justify = "right"
    compact = Text()
    for row in apps:
        status = row["status"]
        color = {"running": "green", "degraded": "yellow"}.get(status, "dim")
        used = row["used_mb"]
        memory = f"{used if used is not None else '—'} / {row['budget_mb']} MiB"
        if not row["budget_mb"]:
            memory = f"{used} MiB / uncapped" if used is not None else "uncapped"
        if width < 56:
            if compact:
                compact.append("\n")
            compact.append(row["name"], style="bold")
            compact.append(f"  {status}\n", style=color)
            compact.append(f"{row['access']} · {memory}")
        else:
            table.add_row(row["name"], Text(status, style=color), row["access"], memory)
    return compact or table


def panel(out: Console, report: dict, *, mascot: bool) -> Panel:
    apps = report["apps"]
    running = sum(row["status"] == "running" for row in apps)
    width = min(out.width, 78)
    header = Table.grid(padding=(0, 2))
    if mascot and width >= 50:
        eyes = "• ᴥ •" if apps else "ᵕ ᴥ ᵕ"
        header.add_column()
        portrait = Text(f"  ◖ ⚡ ◗\n ( {eyes} )\n ╰─ᵕ──ᵕ─╯", style="bold yellow")
    else:
        portrait = None
    header.add_column()
    host = " · ".join(filter(None, (report["model"], report["chip"]))) or (
        "Remote host" if report.get("server") else "Local host"
    )
    if report.get("server"):
        host = f"Server {report['server']} · {host}"
    info = Text(host, style="bold")
    info.append(f"\nUptime {uptime(report['uptime_seconds'])}", style="dim")
    if report["docker_error"]:
        info.append("\nDocker unavailable", style="yellow")
    else:
        count = f"{running}/{len(apps)} running" if apps else "No apps deployed"
        info.append(
            f"\nDocker ready · {count}",
            style="green" if running == len(apps) else "yellow",
        )
    if portrait:
        header.add_row(portrait, info)
    else:
        header.add_row(info)
    sections = [header]
    if apps:
        sections.extend([Text(""), deployments(apps, width), Text(""), resources(report, width)])
    action = report["next"]
    prompt = Text(action["reason"] + "\n", style="dim")
    prompt.append(action["command"], style="bold cyan not dim")
    sections.extend([Text(""), prompt])
    body = Group(*sections)
    return Panel(
        body,
        title=" minibox ",
        title_align="left",
        border_style="cyan",
        width=width,
        padding=(1, 2),
    )


def show(out: Console, report: dict, *, mascot: bool) -> None:
    out.print(panel(out, report, mascot=mascot))
    hint = "  minibox --help"
    if out.width >= 48 and report["next"]["command"] != "minibox check":
        hint += "  ·  " + ("minibox check" if report["apps"] else "minibox setup guide")
    out.print(hint, style="dim")


def watch(out: Console, interval: int, *, mascot: bool, target: str | None = None) -> None:
    try:
        with Live(console=out, auto_refresh=False, screen=True) as live:
            while True:
                start = time.monotonic()
                view = panel(out, selected_snapshot(target), mascot=mascot)
                hint = Text(f"  Live · {interval}s · Ctrl+C to exit", style="dim")
                live.update(Group(view, hint), refresh=True)
                time.sleep(max(0, interval - (time.monotonic() - start)))
    except KeyboardInterrupt:
        return
