"""Read-only views of services and ingress on the selected Mac."""

import json
from pathlib import Path

import typer

from .. import inventory
from ..targets import Destination
from .common import APPS, Json, Target, emit, errors


def route_line(route: dict) -> str:
    access = route["access"] if route["access"] != "unknown" else "access unverified"
    suffix = " · restricted paths" if route["restricted"] else ""
    return f"{route['url']}  ·  {route['provider']} · {access}{suffix}"


def review_lines(row: dict) -> list[str]:
    review = row.get("route_review")
    if not review:
        return []
    label = "Possible proxy" if review["suggested_service"] else "Review routing"
    lines = []
    for candidate in review["candidates"]:
        suffix = " (restricted paths)" if candidate["restricted"] else ""
        lines.append(
            f"{label} · {review['project']}/{candidate['service']} · {candidate['url']}{suffix} · unverified"
        )
    return lines


def routes(target: Target = None, against: Path | None = None, json_output: Json = False):
    """Show ingress routes. Compare with a previous JSON snapshot using --against FILE."""
    with errors(json_output):
        report = Destination(target).services()
        result = {key: report[key] for key in ("routes", "route_warnings")}
        result["server"] = target
        lines = []
        for route in result["routes"]:
            owner = (
                route.get("app")
                or route.get("container")
                or ("ambiguous" if route["ambiguous"] else "unmatched")
            )
            origin = f" → :{route['port']}" if route["port"] else ""
            lines.append(f"{owner}  {route_line(route)}{origin}")
        if not lines:
            lines.append("No routes discovered.")
        reviews = {
            row["name"]: row["route_review"] for row in report["apps"] if row.get("route_review")
        }
        if reviews:
            result["route_reviews"] = reviews
            for row in report["apps"]:
                lines.extend(f"{row['name']} · {line}" for line in review_lines(row))
        lines.extend(result["route_warnings"])
        if against:
            changes = inventory.compare(json.loads(against.read_text()), result)
            result["changes"] = changes
            lines.append(
                f"Changes · {len(changes['added'])} added · {len(changes['removed'])} removed"
            )
            for kind in ("added", "removed"):
                for entry in changes[kind]:
                    lines.append(
                        f"{kind}  {entry['url']} · {entry['provider']} · {entry['access']}"
                    )
        emit(result, json_output, "\n".join(lines))


def services(target: Target = None, json_output: Json = False):
    """List managed apps, running containers and unmatched routes."""
    with errors(json_output):
        report = Destination(target).services()
        containers = report["containers"]
        free = [row for row in containers if not row["app"]]
        lines = [
            f"{target or 'This Mac'} · {len(report['apps'])} apps · {len(free)} unregistered containers"
        ]
        for row in report["apps"]:
            lines.append(
                f"● {row['name']}  {row['managed_by']} · {row['status']} · {row['exposure']}"
            )
            lines.extend(review_lines(row))
        for item in free:
            lines.append(
                f"○ {item['container']}  {item['project'] or 'Docker'} · {item['service'] or 'standalone'}"
            )
        for route in report["routes"]:
            if not route["app"]:
                lines.append(f"{route.get('container', 'unmatched')}  {route_line(route)}")
        emit(report, json_output, "\n".join(lines + report["route_warnings"]))


def inspect_app(name: str, target: Target = None, json_output: Json = False):
    """Inspect one app, its local health check and every matched route."""
    with errors(json_output):
        result = Destination(target).inspect(name)
        lines = [
            f"{name} · {result['managed_by']} · {result['exposure']}",
            f"Container {result['container_status']} · Health {result['health']}",
        ]
        if result.get("health_url"):
            lines.append(f"Host probe  {result['health_url']}")
        lines.extend(route_line(route) for route in result["routes"])
        lines.extend(review_lines(result))
        if result["route_drift"]:
            lines.append("Check the configured private route.")
        emit(result, json_output, "\n".join(lines + result["route_warnings"]))


def register(app: typer.Typer, server: typer.Typer):
    server.command("routes")(routes)
    server.command("inventory")(services)
    app.command("inspect", rich_help_panel=APPS, short_help="See app health and routes")(
        inspect_app
    )
