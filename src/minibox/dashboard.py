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


def snapshot(*, local: bool = False) -> dict:
    report = server.overview(stats=True)
    report.update(metrics())
    report["next"] = next_action(report, local=local)
    return report


def selected_snapshot(target: str | None, *, local: bool = False) -> dict:
    if target is None:
        return snapshot(local=local)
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


def next_action(report: dict, *, local: bool = False) -> dict[str, str]:
    """Suggest one action without probing apps or refreshing setup."""
    # Keep an explicit local selection even when the user has a saved SSH default.
    cli = "minibox --local" if local else "minibox"

    def suggest(reason: str, args: str) -> dict[str, str]:
        return {"reason": reason, "command": f"{cli} {args}"}

    apps = report["apps"]
    if report["docker_error"]:
        return suggest("Check Docker Desktop", "check")
    for app in apps:
        if app["status"] != "running":
            return suggest("Inspect the first unavailable app", f"logs {app['name']}")
    if report["disk_free_gib"] < 5:
        return suggest("Low disk space", "check")
    if report.get("server"):
        if len(apps) == 1 and apps[0]["access"] == "local":
            return suggest("Open through SSH", f"tunnel {apps[0]['name']} --open")
        return suggest("See server details", "status")
    if not apps:
        if default_manifest().is_file():
            return suggest("Preview this project", "deploy --dry-run --json")
        return suggest("Try a local timer in a fresh directory", "init --template focus")
    if len(apps) == 1 and apps[0]["access"] == "local":
        return suggest("Open on this Mac", f"open {apps[0]['name']}")
    return suggest("See app URLs", "status")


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
        access = row.get("exposure", row["access"])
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
            compact.append(f"{access} · {memory}")
        else:
            table.add_row(row["name"], Text(status, style=color), access, memory)
    return compact or table


def mochi(info: Text, *, awake: bool, visible: bool) -> Text | Table:
    if not visible:
        return info
    eyes = "• ᴥ •" if awake else "ᵕ ᴥ ᵕ"
    portrait = Text(f"  ◖ ⚡ ◗\n ( {eyes} )\n ╰─ᵕ──ᵕ─╯", style="bold yellow")
    header = Table.grid(padding=(0, 2))
    header.add_column(no_wrap=True)
    header.add_column()
    header.add_row(portrait, info)
    return header


def host_header(report: dict, host: str, *, mascot: bool) -> Text | Table:
    apps = report["apps"]
    running = sum(row["status"] == "running" for row in apps)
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
    return mochi(info, awake=bool(apps), visible=mascot)


def panel(out: Console, report: dict, *, mascot: bool) -> Panel:
    apps = report["apps"]
    width = min(out.width, 78)
    host = " · ".join(filter(None, (report["model"], report["chip"]))) or (
        "Remote host" if report.get("server") else "Local host"
    )
    if report.get("server"):
        host = f"Server {report['server']} · {host}"
    sections = [host_header(report, host, mascot=mascot and width >= 50)]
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
    if out.width >= 48:
        target = f"ui --server {report['server']}" if report.get("server") else "--local ui"
        hint += f"  ·  minibox {target}"
    out.print(hint, style="dim")


def watch(
    out: Console, interval: int, *, mascot: bool, target: str | None = None, local: bool = False
) -> None:
    try:
        with Live(console=out, auto_refresh=False, screen=True) as live:
            while True:
                start = time.monotonic()
                view = panel(out, selected_snapshot(target, local=local), mascot=mascot)
                hint = Text(f"  Live · {interval}s · Ctrl+C to exit", style="dim")
                live.update(Group(view, hint), refresh=True)
                time.sleep(max(0, interval - (time.monotonic() - start)))
    except KeyboardInterrupt:
        return


def servers_panel(
    out: Console, servers: dict[str, str], default: str | None, *, mascot: bool
) -> Panel:
    width = min(out.width, 68)
    count = len(servers)
    info = Text("Default  ", style="dim")
    info.append(default or "this Mac", "bold green not dim")
    info.append(f"\n{count} saved SSH server{'s' if count != 1 else ''}\n")
    action = "minibox server use NAME" if count else "minibox server discover"
    if default:
        action = "minibox connect"
    info.append(action, "cyan not dim")
    sections = [mochi(info, awake=bool(count), visible=mascot and width >= 46)]
    if servers:
        sections.append(Text(""))
        for name, alias in servers.items():
            active = name == default
            row = Text("★ " if active else "○ ", "bold yellow" if active else "dim")
            row.append(name, "bold default not dim")
            row.append("  →  " if row.cell_len + len(alias) + 5 <= width - 6 else "\n  ↳ ", "dim")
            row.append(alias, "cyan not bold not dim")
            sections.append(row)
    return Panel(
        Group(*sections),
        title=" minibox · servers ",
        title_align="left",
        border_style="cyan",
        width=width,
        padding=(1, 2),
    )


def status_app(row: dict, width: int) -> Group:
    state = row["status"]
    color = {"running": "green", "degraded": "yellow", "unknown": "yellow"}.get(state, "red")
    line = Text()
    line.append("● ", color)
    line.append(row["name"], "bold")
    line.append(f"  {state}", color)
    access = row.get("exposure", row["access"])
    if access == "unknown":
        access = "unverified"
    line.append(f"  {access}", "magenta" if access == "public" else "cyan")
    used, limit = row["used_mb"], row["budget_mb"]
    amount = "—" if used is None else str(used)
    memory = f"{amount} / {limit} MiB" if limit else f"{amount} MiB · uncapped"
    gap = width - line.cell_len - len(memory)
    line.append(" " * gap if gap >= 2 else "\n  ")
    line.append(memory, "dim")
    details = []
    for route in row.get("routes", []):
        detail = Text("  ╰─ ", "dim")
        detail.append(route["url"], "cyan not dim")
        detail.append(" · " + route["provider"])
        if route["restricted"]:
            detail.append(" · restricted paths", "yellow not dim")
        details.append(detail)
    if row.get("route_drift"):
        details.append(Text("  ╰─ Check private route", "yellow"))
    elif not details and row["access"] == "external":
        details.append(Text(f"  ╰─ No matched route · minibox inspect {row['name']}", "dim"))
    elif not details and row.get("url"):
        details.append(Text("  ╰─ " + row["url"], "cyan"))
    if row.get("managed_by"):
        owner = "Compose" if row["managed_by"] == "compose" else "Minibox"
        if details and details[-1].cell_len + len(owner) + 3 <= width:
            details[-1].append(" · " + owner, "dim")
        else:
            details.append(Text("     Managed by " + owner, "dim"))
    return Group(line, *details)


def status_panel(out: Console, report: dict, *, mascot: bool) -> Panel:
    width = min(out.width, 84)
    inner = width - 6
    target = report.get("server")
    host = f"Server {target}" if target else "This Mac"
    header = host_header(report, host, mascot=mascot and width >= 46)
    ram = report["memory_mb"]
    load = report["load_1m"]
    hardware = Text("Load ", "dim")
    hardware.append(str(load if load is not None else "—"), "bold not dim")
    hardware.append(" (1m)  ·  RAM ")
    hardware.append(f"{ram / 1024:g} GiB" if ram else "—", "bold not dim")
    free, total = report["disk_free_gib"], report["disk_total_gib"]
    disk = Text("Disk  ")
    space = f"{free:g} / {total:g} GiB free"
    size = min(20, inner - len(space) - 19)
    if total and size >= 5:
        used = 1 - free / total
        filled = round(size * used)
        disk.append("█" * filled, "yellow" if free < 5 else "cyan")
        disk.append("░" * (size - filled) + "  ", "dim")
        disk.append(f"{used:.0%} used  ", "bold")
    disk.append(space)
    docker = Text(f"Docker VM {report['docker_mb'] or '—'} MiB", "dim")
    limits = f"Limits {report['limits_mb']} MiB"
    docker.append("  ·  " if docker.cell_len + len(limits) + 5 <= inner else "\n")
    docker.append(limits)
    sections = [header, Text(""), hardware, disk, docker]
    if report["docker_error"]:
        sections.append(Text(report["docker_error"], "yellow"))
    if report["apps"]:
        sections.append(Text(""))
    for row in report["apps"]:
        sections.append(status_app(row, inner))
    if target and any(
        row["access"] == "local"
        and not row.get("routes")
        and (row.get("url") or "").startswith("http://127.0.0.1:")
        for row in report["apps"]
    ):
        sections.extend([Text(""), Text(f"127.0.0.1 URLs open on {target}.", "dim")])
    for warning in report.get("route_warnings", []):
        sections.append(Text(warning, "yellow"))
    return Panel(
        Group(*sections),
        title=" minibox · status ",
        title_align="left",
        border_style="cyan",
        width=width,
        padding=(1, 2),
    )
