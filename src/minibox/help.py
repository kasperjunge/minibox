"""Offline command guide built from the public Typer command tree."""

import typer
from rich.console import Group
from rich.panel import Panel
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

from .commands.common import ADVANCED, APPS, HOST, START
from .dashboard import mochi


def section(title: str, items: list[tuple[str, str]]) -> Group:
    rows = Table.grid(padding=(0, 2))
    rows.add_column(style="bold cyan", no_wrap=True, min_width=7)
    rows.add_column()
    for name, description in items:
        rows.add_row(Text(name), Text(description))
    return Group(Text(title, "bold yellow"), rows)


def guide(ctx: typer.Context, width: int) -> Panel:
    width = min(width, 104)
    groups = {}
    for name, command in ctx.command.commands.items():
        if not command.hidden:
            title = command.rich_help_panel or ADVANCED
            groups.setdefault(title, []).append((name, command.short_help or command.help or ""))
    options = [
        (option.opts[0], option.help or "")
        for option in ctx.command.get_params(ctx)
        if not option.hidden
    ]

    intro = Text("minibox", "bold cyan")
    intro.append("  ·  Your own little cloud.", "default not bold")
    intro.append("\nHost apps on your Mac mini.", "default not bold")
    intro.append("\nminibox [OPTIONS] COMMAND [ARGS]...", "dim default not bold")
    header = mochi(intro, awake=True, visible=width >= 53 and not ctx.params.get("no_mascot"))

    sections = {title: section(title, items) for title, items in groups.items()}
    footer = section("Options", options)
    agents = Group(
        Text("For agents", "bold yellow"),
        Text("minibox status --json", "cyan"),
        Text("minibox server inventory --json", "cyan"),
        Text("minibox deploy --dry-run --json", "cyan"),
        Text("Put --json after the command.", "dim"),
    )
    wide = width >= 94
    if wide:
        columns = Table.grid(expand=True, padding=(0, 3))
        columns.add_column(ratio=1)
        columns.add_column(ratio=1)
        columns.add_row(sections[START], sections[HOST])
        columns.add_row("", "")
        columns.add_row(sections[APPS], sections[ADVANCED])
        columns.add_row(Rule(style="dim cyan"), Rule(style="dim cyan"))
        columns.add_row(footer, agents)
        commands = columns
    else:
        commands = Group(
            *(Group(item, Text("")) for item in sections.values()), footer, Text(""), agents
        )

    examples = Table.grid(padding=(0, 2))
    examples.add_column(style="bold cyan", min_width=22 if width >= 40 else 0)
    examples.add_column(style="dim")
    examples.add_row("minibox", "Dashboard")
    examples.add_row("minibox status --watch", "Live status")
    examples.add_row("minibox ui", "Web dashboard" if width >= 41 else "Web UI")
    if wide:
        banner = Table.grid(expand=True, padding=(0, 2))
        banner.add_column(ratio=5)
        banner.add_column(ratio=4)
        banner.add_row(header, examples)
    else:
        banner = Group(header, Text(""), examples)
    body = Group(
        banner,
        Rule(style="dim cyan"),
        commands,
    )
    return Panel(
        body,
        title=" minibox · help ",
        title_align="left",
        border_style="cyan",
        subtitle=" minibox COMMAND --help ",
        subtitle_align="right",
        padding=(1, 2 if width >= 50 else 1),
        width=width,
    )
