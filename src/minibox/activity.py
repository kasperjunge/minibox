"""Bounded host history. Only fixed event types and validated app names leave disk."""

import fcntl
import json
import os
import time
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from . import lima
from .config import NAME

LIMIT = 100


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    time: int = Field(ge=0, le=253402300799)
    kind: Literal[
        "deployed",
        "rollback",
        "deploy_failed",
        "rollback_failed",
        "stopped",
        "cleaned",
        "linked",
        "unlinked",
        "preferences",
        "check_recorded",
        "check_reset",
        "issues",
        "clear",
        "degraded",
        "healthy",
    ]
    app: str | None = Field(default=None, pattern=NAME)
    source: Literal["cli", "agent", "monitor"]
    lima: bool = False


def agent_requested() -> bool:
    return os.environ.get("MINIBOX_ACTOR") == "agent"


def validated(rows: object) -> list[dict]:
    if not isinstance(rows, list):
        return []
    events = []
    for row in rows[:LIMIT]:
        try:
            events.append(Event.model_validate(row).model_dump())
        except ValueError:
            continue
    return events


def recent(root: Path) -> list[dict]:
    path = root / "activity.json"
    try:
        if path.is_symlink() or path.stat().st_size > 65536:
            return []
        return validated(json.loads(path.read_bytes()))
    except (OSError, ValueError, RecursionError):
        return []


def _append(root: Path, events: list[dict]):
    if not events:
        return
    # History must never change the outcome of an operation or a scheduled check.
    try:
        with (root / "activity.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            rows = (validated(events) + recent(root))[:LIMIT]
            with NamedTemporaryFile(dir=root, delete_on_close=False) as tmp:
                tmp.write(json.dumps(rows).encode())
                tmp.close()
                Path(tmp.name).replace(root / "activity.json")
    except OSError:
        pass


def record(root: Path, kind: str, app: str | None = None):
    source = "agent" if agent_requested() else "cli"
    _append(
        root,
        [
            {
                "time": int(time.time()),
                "kind": kind,
                "app": app,
                "source": source,
                "lima": lima.active.get(),
            }
        ],
    )


def observed(root: Path, report: dict):
    """Compare adjacent scheduled samples, never assume a missing app recovered."""
    try:
        previous = json.loads((root / "monitor-last.json").read_bytes())
    except (OSError, ValueError, RecursionError):
        previous = None
    if not isinstance(previous, dict):
        previous = {}

    changes = []

    def add(kind, app=None):
        changes.append({"time": report["time"], "kind": kind, "app": app, "source": "monitor"})

    failed = bool(report["issues"])
    if failed and not previous.get("issues"):
        add("issues")
    elif not failed and previous.get("issues"):
        add("clear")

    def statuses(sample):
        apps = sample.get("apps")
        if not isinstance(apps, list):
            return {}
        return {
            row["name"]: row.get("status")
            for row in apps
            if isinstance(row, dict) and isinstance(row.get("name"), str)
        }

    before = statuses(previous)
    for name, status in statuses(report).items():
        if status == "degraded" and before.get(name) != "degraded":
            add("degraded", name)
        elif status == "running" and before.get(name) == "degraded":
            add("healthy", name)
    _append(root, changes)
