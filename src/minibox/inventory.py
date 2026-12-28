"""One host snapshot shared by the terminal, browser and inspection commands."""

import json
import re
from collections import Counter

from . import docker, health, routes


def overview(host: health.Host, *, include_urls: bool = True, inventory: bool = False) -> dict:
    report = host.overview(include_urls=include_urls)
    apps = host.engine.apps
    found, warnings = routes.discover() if apps or inventory else ([], [])
    entries = routes.resolve(apps, found)
    for row, app in zip(report["apps"], apps, strict=True):
        row.update(routes.describe(app, entries))
        if row["route_drift"] and (
            "Tailscale Serve unavailable" in warnings or app.container_status != "running"
        ):
            row["route_drift"] = None
    report["route_warnings"] = warnings
    pending = {
        app.name: app.compose_project
        for row, app in zip(report["apps"], apps, strict=True)
        if app.compose_project
        and not app.route_service
        and not row["routes"]
        and app.container_status == "running"
    }
    # Container names belong to the full inventory, not the dashboard's matched routes.
    if not inventory:
        entries = [route.copy() for route in entries if not route["app"]]
    observed = []
    if inventory or (pending and any(not r["app"] and not r["ambiguous"] for r in entries)):
        if host.engine.ready:
            try:
                observed = containers(apps, entries)
            except (OSError, RuntimeError, ValueError, KeyError, TypeError):
                warnings.append("Docker inventory unavailable")
        else:
            warnings.append("Docker unavailable")
    if observed and pending:
        reviews = proxy_reviews(apps, observed, entries)
        for row in report["apps"]:
            project = pending.get(row["name"])
            if project in reviews:
                row["route_review"] = reviews[project]
    if inventory:
        report["routes"] = entries
        report["containers"] = observed
        report.pop("docker_error", None)
    return report


def proxy_reviews(
    apps: tuple[health.AppState, ...], observed: list[dict], entries: list[dict]
) -> dict:
    """Group unmatched origins by Compose project without assigning ownership."""
    projects = Counter(app.compose_project for app in apps if app.compose_project)
    replicas = Counter((c["project"], c["service"]) for c in observed)
    by_name = {c["container"]: c for c in observed}
    candidates = {}
    for route in entries:
        container = by_name.get(route.get("container"))
        if route["app"] or route["ambiguous"] or not container or container["app"]:
            continue
        project, service = container["project"], container["service"]
        if project not in projects or not service:
            continue
        candidates.setdefault(project, []).append((container, route))

    reviews = {}
    for project, matches in candidates.items():
        container, _ = matches[0]
        service = container["service"]
        suggest = (
            projects[project] == 1
            and replicas[project, service] == 1
            and container["single_binding"]
            and all(c["service"] == service for c, _ in matches)
            and any(not route["restricted"] for _, route in matches)
        )
        reviews[project] = {
            "project": project,
            "suggested_service": service if suggest else None,
            "candidates": [
                {"service": c["service"], "url": r["url"], "restricted": r["restricted"]}
                for c, r in matches
            ],
        }
    return reviews


def containers(apps: tuple[health.AppState, ...], entries: list[dict]) -> list[dict]:
    """Read selected fields only. Group managed containers by project and service."""
    docker.check_local()
    template = '{{.Names}}|{{.Label "com.docker.compose.project"}}|{{.Label "com.docker.compose.service"}}|{{.Ports}}'
    result = []
    projects = {app.project: app.name for app in apps if app.project}
    for app in apps:
        if app.compose_project and app.route_service:
            projects[f"compose:{app.compose_project}:{app.route_service}"] = app.name
    for line in docker.run("ps", "--format", template).splitlines():
        name, project, service, ports = line.split("|", 3)
        if not all(re.fullmatch(r"[a-zA-Z0-9_.-]*", value) for value in (name, project, service)):
            continue
        owner = projects.get(f"compose:{project}:{service}") or projects.get(project)
        bindings = [int(p) for p in re.findall(r"(?:^|, )127\.0\.0\.1:(\d+)->\d+/tcp", ports)]
        result.append(
            {
                "container": name,
                "project": project or None,
                "service": service or None,
                "app": owner,
                "loopback_ports": bindings,
                "single_binding": len(bindings) == 1 and ports.count("->") == 1,
            }
        )
    counts = Counter(port for row in result for port in row["loopback_ports"])
    for row in result:
        for route in entries:
            port = route["port"]
            if port in row["loopback_ports"] and counts[port] == 1 and not route["ambiguous"]:
                route["container"] = row["container"]
    return result


def compare(before: dict, after: dict) -> dict:
    """Compare sanitized routes only. Ignore volatile resource readings."""

    def index(sample):
        if not (
            isinstance(sample, dict)
            and isinstance(sample.get("routes"), list)
            and all(
                isinstance(item, dict) and {"url", "access", "provider"} <= item.keys()
                for item in sample["routes"]
            )
        ):
            raise ValueError("Use a previous minibox server routes --json report.")
        return {json.dumps(item, sort_keys=True): item for item in sample["routes"]}

    old, new = index(before), index(after)
    if before.get("server") != after.get("server"):
        raise ValueError("Choose a snapshot from the same server.")
    if before.get("route_warnings") or after.get("route_warnings"):
        raise ValueError("Incomplete discovery. Check route warnings before comparing.")
    return {
        "added": [new[k] for k in sorted(new.keys() - old.keys())],
        "removed": [old[k] for k in sorted(old.keys() - new.keys())],
    }
