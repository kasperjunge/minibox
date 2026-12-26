"""One foreground OpenSSH connection for a remote loopback deployment."""

import re
import signal
import subprocess
import time
from contextlib import ExitStack, contextmanager
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from tempfile import TemporaryDirectory

from . import remote, runtime
from .config import NAME


def destination(target: str, name: str) -> int:
    if not re.fullmatch(NAME, name):
        raise ValueError("Invalid app name.")
    rows = remote.call(target, "list")
    row = next((item for item in rows if item["name"] == name), None)
    if row is None:
        raise ValueError(f"No deployment named {name} on {target}.")
    if row["access"] != "local":
        raise ValueError("Only local apps support tunnels. Use the existing shared URL.")
    if row["status"] != "running":
        raise RuntimeError(f"{name} is not running on {target}.")
    port = row.get("local_port")
    if (
        not isinstance(port, int)
        or not 1024 <= port <= 65535
        or row.get("url") != f"http://127.0.0.1:{port}"
    ):
        raise ValueError("Expected a managed loopback URL.")
    return port


def check(port: int):
    client = HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        client.request("GET", "/")
        if not 200 <= client.getresponse().status < 400:
            raise RuntimeError("The app did not return HTTP 2xx or 3xx.")
    except (OSError, HTTPException) as exc:
        raise RuntimeError(
            "Cannot reach the app. Check SSH forwarding permissions and app logs."
        ) from exc
    finally:
        client.close()


def interrupt(signum, frame):
    raise KeyboardInterrupt


@contextmanager
def forward(alias: str, destination_port: int, port: int | None):
    # Use a private master so SSH config forwards stay disabled and cleanup only
    # affects this command. Short paths avoid the macOS Unix socket length limit.
    with TemporaryDirectory(dir="/tmp") as tmp, ExitStack() as cleanup:
        for sig in (signal.SIGTERM, signal.SIGHUP):
            previous = signal.signal(sig, interrupt)
            cleanup.callback(signal.signal, sig, previous)
        control = Path(tmp) / "ctl"
        proc = subprocess.Popen(
            [
                *remote.SSH,
                "-N",
                "-M",
                "-S",
                str(control),
                "-oControlPersist=no",
                "-oForkAfterAuthentication=no",
                "-oServerAliveInterval=15",
                "-oServerAliveCountMax=3",
                "--",
                alias,
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
        )
        try:
            deadline = time.monotonic() + 15
            while not control.is_socket():
                if proc.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError("SSH tunnel failed to start. Check the server connection.")
                time.sleep(0.05)
            local = port or runtime.free_port()
            mapping = f"127.0.0.1:{local}:127.0.0.1:{destination_port}"
            try:
                subprocess.run(
                    [
                        "ssh",
                        "-F",
                        "/dev/null",
                        "-S",
                        str(control),
                        "-O",
                        "forward",
                        "-L",
                        mapping,
                        "--",
                        alias,
                    ],
                    check=True,
                    capture_output=True,
                    timeout=10,
                )
            except subprocess.SubprocessError as exc:
                raise RuntimeError("Cannot bind the tunnel. Try another local port.") from exc
            check(local)
            if proc.poll() is not None:
                raise RuntimeError("SSH disconnected while opening the tunnel.")
            yield f"http://127.0.0.1:{local}", proc
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
