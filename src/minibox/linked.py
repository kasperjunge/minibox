"""Read-only observation of explicitly linked Docker Compose services."""

import json
import re
from http.client import HTTPConnection, HTTPException
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from . import activity, docker
from .config import NAME, Port

LABEL = r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$"


class Link(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str = Field(pattern=NAME)
    project: str = Field(pattern=LABEL)
    service: str = Field(pattern=LABEL)
    route_service: str | None = Field(default=None, pattern=LABEL)
    engine: str = Field(min_length=1)
    port: Port
    health_path: str = Field(pattern=r"^/[a-zA-Z0-9._/-]*$", max_length=160)
    budget_mb: int = Field(ge=0)

    def row(self) -> dict:
        return {
            "name": self.name,
            "project": f"compose:{self.project}:{self.service}",
            "compose_project": self.project,
            "compose_service": self.service,
            "route_service": self.route_service,
            "engine": self.engine,
            "budget_mb": self.budget_mb,
            "access": "external",
            "domain": None,
            "local_port": self.port,
            "health_path": self.health_path,
            "url": f"http://127.0.0.1:{self.port}{self.health_path}",
        }


def rows(root: Path) -> list[dict]:
    result = []
    for path in sorted((root / "compose").glob("*.json")):
        link = Link.model_validate_json(path.read_bytes())
        if link.name != path.stem:
            raise ValueError("Compose registration name mismatch.")
        result.append(link.row())
    return result


def inspect_service(project: str, service: str, engine: str) -> dict:
    if not all(re.fullmatch(LABEL, s) for s in (project, service)) or project.startswith("hd-"):
        raise ValueError("Choose an external Compose project and service.")
    docker.check_local()
    if docker.engine_id() != engine:
        raise RuntimeError("Docker engine changed. Check the original context.")
    ids = docker.run(
        "ps",
        "--no-trunc",
        "--quiet",
        "--filter",
        f"label=com.docker.compose.project={project}",
        "--filter",
        f"label=com.docker.compose.service={service}",
    ).splitlines()
    if len(ids) != 1 or not re.fullmatch("[a-f0-9]{64}", ids[0]):
        raise RuntimeError(f"Expected one running container for {project}/{service}.")
    # Never request environment variables, mount sources or credentials.
    raw = docker.run(
        "inspect",
        "--type",
        "container",
        "--format",
        "{{.Name}} {{.HostConfig.Memory}} {{.State.Running}} {{json .NetworkSettings.Ports}}",
        ids[0],
    )
    name, memory, running, ports = raw.split(" ", 3)
    bindings = [(key, b) for key, items in (json.loads(ports) or {}).items() for b in items or []]
    if (
        running != "true"
        or len(bindings) != 1
        or not bindings[0][0].endswith("/tcp")
        or bindings[0][1]["HostIp"] != "127.0.0.1"
    ):
        raise RuntimeError("Expected one published TCP port bound to 127.0.0.1 only.")
    return {
        "id": ids[0],
        "container": name.lstrip("/"),
        "port": int(bindings[0][1]["HostPort"]),
        "budget_mb": (int(memory) + 2**20 - 1) // 2**20,
    }


def resolve(row: dict) -> dict:
    live = inspect_service(row["compose_project"], row["compose_service"], row["engine"])
    if live["port"] != row["local_port"]:
        raise RuntimeError("Compose binding changed. Review and register the service again.")
    return live


def probe(row: dict):
    http = HTTPConnection("127.0.0.1", row["local_port"], timeout=3)
    try:
        http.request("GET", row["health_path"])
        if not 200 <= http.getresponse().status < 300:
            raise RuntimeError("Compose health endpoint did not return HTTP 2xx.")
    except (HTTPException, OSError) as exc:
        raise RuntimeError("Compose health endpoint unavailable.") from exc
    finally:
        http.close()


def register(
    name: str,
    project: str,
    service: str,
    health_path: str,
    remove: bool,
    apply: bool,
    route_service: str | None = None,
) -> dict:
    from . import runtime

    folder = runtime.directory(name)
    path = runtime.ROOT / "compose" / f"{name}.json"
    if remove:
        if not path.is_file():
            raise ValueError("No matching Compose registration.")
        if apply:
            path.unlink()
            activity.record(runtime.ROOT, "unlinked", name)
        return {"name": name, "status": "unlinked" if apply else "would unlink"}
    if any((folder / f).exists() for f in ("state.json", "pending.json")):
        raise ValueError("Name already used by a native deployment.")
    docker.check_local()
    engine = docker.engine_id()
    live = inspect_service(project, service, engine)
    link = Link(
        name=name,
        project=project,
        service=service,
        route_service=route_service,
        engine=engine,
        port=live["port"],
        health_path=health_path,
        budget_mb=live["budget_mb"],
    )
    if route_service:
        if route_service == service:
            raise ValueError("Choose a separate proxy service.")
        inspect_service(project, route_service, engine)
    changed = not path.exists()
    for other in rows(runtime.ROOT):
        if other["name"] == name:
            if other == link.row():
                continue
            if route_service and other == dict(link.row(), route_service=None):
                changed = True
                continue
            raise ValueError("Registration differs. Review before unlinking the existing service.")
        if other["compose_project"] == project:
            claimed = {other["compose_service"], other["route_service"]} - {None}
            if claimed.intersection((service, route_service)):
                raise ValueError("Compose service already registered.")
    probe(link.row())
    if apply and changed:
        path.parent.mkdir(mode=0o700, exist_ok=True)
        runtime.write(path, link.model_dump(exclude_none=True))
        activity.record(runtime.ROOT, "linked", name)
    return {**link.row(), "status": "linked" if apply else "planned", "http": "passed"}
