"""Read-only snapshots of this Mac and its managed apps."""

import time

import psutil
from rich import box
from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from . import server


def snapshot() -> dict:
    report = server.overview(stats=True)
    report["model"] = server.read("/usr/sbin/sysctl", "-n", "hw.model") or None
    report["chip"] = server.read("/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string") or None
    report["cpu_percent"] = psutil.cpu_percent(interval=0.2)
    report["memory_percent"] = psutil.virtual_memory().percent
    return report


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
    if not apps:
        return Text("No apps deployed. Start with minibox init.")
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
    host = " · ".join(filter(None, (report["model"], report["chip"]))) or "Local host"
    info = Text(host, style="bold")
    info.append(f"\nUptime {uptime(report['uptime_seconds'])}", style="dim")
    if report["docker_error"]:
        info.append("\nDocker unavailable · run minibox doctor", style="yellow")
    else:
        count = f"{running}/{len(apps)} running" if apps else "Idle"
        info.append(
            f"\nDocker ready · {count}",
            style="green" if running == len(apps) else "yellow",
        )
    if portrait:
        header.add_row(portrait, info)
    else:
        header.add_row(info)
    body = Group(header, Text(""), resources(report, width), Text(""), deployments(apps, width))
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
    if out.width >= 44:
        hint += "  ·  minibox server status"
    out.print(hint, style="dim")


def watch(out: Console, interval: int, *, mascot: bool) -> None:
    try:
        with Live(console=out, auto_refresh=False, screen=True) as live:
            while True:
                start = time.monotonic()
                view = panel(out, snapshot(), mascot=mascot)
                hint = Text(f"  Live · {interval}s · Ctrl+C to exit", style="dim")
                live.update(Group(view, hint), refresh=True)
                time.sleep(max(0, interval - (time.monotonic() - start)))
    except KeyboardInterrupt:
        return
