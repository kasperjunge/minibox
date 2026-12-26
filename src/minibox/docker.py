"""Small, non-interactive Docker boundary. Only target a local Docker socket."""

import json
import os
import re
import subprocess
import time
from http.client import HTTPConnection, HTTPException
from pathlib import Path

from . import lima
from .compose import CURL


def run(*args: str, timeout: int = 60, merge_stderr: bool = False) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith("COMPOSE_")}
    if lima.active.get():
        for key in ("DOCKER_CONTEXT", "DOCKER_TLS", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH"):
            env.pop(key, None)
        env["DOCKER_HOST"] = lima.endpoint()
    env["COMPOSE_DISABLE_ENV_FILE"] = "1"
    try:
        proc = subprocess.run(
            ["docker", *args],
            check=False,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT if merge_stderr else subprocess.PIPE,
            text=True,
            timeout=timeout,
        )
    except FileNotFoundError as e:
        raise RuntimeError("Install Docker Desktop and enable its CLI.") from e
    except subprocess.TimeoutExpired as e:
        raise RuntimeError(f"Docker {args[0]} timed out. Check Docker Desktop.") from e
    if proc.returncode:
        raise RuntimeError((proc.stderr or "").strip()[-1000:] or f"Docker {args[0]} failed.")
    return proc.stdout.strip()


def check_local():
    if lima.active.get():
        lima.endpoint()
        return
    endpoint = os.getenv("DOCKER_HOST") or run(
        "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"
    )
    if not endpoint.startswith("unix://") or (
        os.getenv("DOCKER_CONTEXT") and os.getenv("DOCKER_HOST")
    ):
        raise RuntimeError("Select a local Docker Desktop context and unset DOCKER_HOST.")


def capacity() -> int:
    check_local()
    run("compose", "version")
    return int(run("info", "--format", "{{.MemTotal}}")) // 2**20


def ensure_image(image: str) -> None:
    def volumes():
        return run("image", "inspect", image, "--format", "{{json .Config.Volumes}}")

    try:
        declared = volumes()
    except RuntimeError as err:
        if image.endswith(":local"):
            raise RuntimeError(f"Build {image} first with docker build -t {image} .") from err
        run("pull", image, timeout=300)
        declared = volumes()
    if json.loads(declared):
        raise RuntimeError("Use an image without VOLUME declarations. Those create writable disks.")


def compose(directory: Path, project: str, *args: str) -> str:
    return run(
        "compose",
        "--project-name",
        project,
        "--file",
        str(directory / "compose.json"),
        *args,
        timeout=120,
    )


def probe(project: str, port: int) -> None:
    # Test the origin on its internal network before attaching any route.
    try:
        run(
            "run",
            "--rm",
            "--network",
            f"{project}_inside",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--memory=32m",
            "--pids-limit=16",
            CURL,
            "--fail",
            "--silent",
            "--show-error",
            "--max-time",
            "2",
            "--retry",
            "12",
            "--retry-delay",
            "1",
            "--retry-all-errors",
            "--output",
            "/dev/null",
            f"http://app:{port}/",
        )
    except RuntimeError as e:
        raise RuntimeError(
            f"App did not return HTTP 2xx/3xx on port {port} at /. Check its image and port. {str(e).splitlines()[-1]}"
        ) from e


def wait_local(port: int) -> None:
    for _ in range(25):
        http = HTTPConnection("127.0.0.1", port, timeout=2)
        try:
            http.request("GET", "/")
            if 200 <= http.getresponse().status < 400:
                return
        except (OSError, HTTPException):
            pass
        finally:
            http.close()
        time.sleep(0.2)
    raise RuntimeError(f"The local gateway on port {port} did not become ready.")


def engine_id() -> str:
    engine = run("info", "--format", "{{.ID}}")
    if not engine:
        raise RuntimeError("Docker did not report an engine ID.")
    return engine


def memory() -> dict[str, float]:
    """Docker stats reports binary sizes, with one line per running container."""
    values = {}
    stats = run("stats", "--no-stream", "--format", "{{.Name}} {{.MemUsage}}")
    for line in stats.splitlines():
        match = re.match(r"^(\S+) ([0-9.]+)([KMGT]?)i?B ", line)
        if not match:
            raise RuntimeError("Unexpected output from docker stats.")
        name, size, unit = match.groups()
        values[name] = float(size) * 1024 ** (" KMGT".index(unit or " ") - 2)
    return values
