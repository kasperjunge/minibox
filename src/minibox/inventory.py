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
    if inventory:
        report["routes"] = entries
        report["containers"] = []
        if host.engine.ready:
            try:
                report["containers"] = containers(apps, entries)
            except (OSError, RuntimeError, ValueError, KeyError, TypeError):
                warnings.append("Docker inventory unavailable")
        else:
            warnings.append("Docker unavailable")
        report.pop("docker_error", None)
    return report


def containers(apps: tuple[health.AppState, ...], entries: list[dict]) -> list[dict]:
    """Read selected fields only. Group managed containers by project and service."""
    docker.check_local()
    template = '{{.Names}}|{{.Label "com.docker.compose.project"}}|{{.Label "com.docker.compose.service"}}|{{.Ports}}'
    result = []
    projects = {app.project: app.name for app in apps if app.project}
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
