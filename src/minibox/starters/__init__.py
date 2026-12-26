"""Self-contained sites bundled with minibox."""

from importlib.resources import files

CATALOG = {
    "static": "A simple page to edit in public/index.html.",
    "links": "A bookmark dashboard saved in this browser.",
    "focus": "A 25-minute focus timer with five-minute breaks.",
}


def describe(name: str) -> dict[str, str]:
    if name not in CATALOG:
        raise ValueError("Unknown template. Run 'minibox init --list' to see available starters.")
    return {
        "name": name,
        "description": CATALOG[name],
        "command": f"minibox init --template {name}",
    }


def render(template: str, app_name: str) -> str:
    describe(template)
    page = files(__package__).joinpath(f"{template}.html")
    return page.read_text(encoding="utf-8").replace("{{name}}", app_name)
