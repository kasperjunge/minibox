"""Coordinate dashboard reuse and lifetime for the CLI and the Mac launcher."""

import hashlib
import secrets
import sys
import threading
import time
import webbrowser
from contextlib import ExitStack, contextmanager
from pathlib import Path

from . import activity, hosting, runtime, ui
from .targets import Destination

IDLE = 300


def session_path(destination: Destination) -> Path:
    key = repr((destination.name, destination.alias)).encode()
    return runtime.ROOT / ("ui-" + hashlib.sha256(key).hexdigest() + ".json")


def running_url(destination: Destination) -> str | None:
    paths = [session_path(destination)]
    if not destination.name:
        paths.insert(0, hosting.settings())
    for path in paths:
        try:
            config = hosting.load(path)
        except FileNotFoundError:
            continue
        if hosting.ready(config):
            return f"http://127.0.0.1:{config['port']}/{config['token']}/"
    return None


@contextmanager
def dashboard_session(destination: Destination, *, background: bool):
    """Reuse a matching dashboard or own a temporary server until the caller exits."""
    path = session_path(destination)
    with ExitStack() as stack:
        with runtime.lock():
            url = running_url(destination)
            if url is None:
                http = start_session(stack, destination, path, background)

        if url is not None:
            if not webbrowser.open(url):
                raise RuntimeError("Browser unavailable. Try minibox ui --no-open.")
            yield None
        else:
            yield http


def start_session(stack: ExitStack, destination: Destination, path: Path, background: bool):
    """Bind the loopback server and register cleanup while holding the runtime lock."""
    token = secrets.token_urlsafe(24)
    instance = secrets.token_hex(16)
    http = stack.enter_context(
        ui.create_server(
            destination=destination,
            token=token,
            instance=instance,
            background=background,
        )
    )
    config = hosting.Settings(
        python=sys.executable,
        port=http.server_port,
        token=token,
        instance=instance,
        https=None,
        external=None,
    )
    # Only a validated, inactive session can reach this point.
    path.unlink(missing_ok=True)
    hosting.save_new(path, config.model_dump())
    stack.callback(forget_session, path, instance)
    return http


def forget_session(path: Path, instance: str):
    """A later session may already have taken over this destination."""
    with runtime.lock():
        if path.exists() and hosting.load(path)["instance"] == instance:
            path.unlink()


def launch(destination: Destination):
    with dashboard_session(destination, background=True) as http:
        if http is None:
            return
        if not webbrowser.open(http.url):
            raise RuntimeError("Browser unavailable.")
        http.timeout = 5
        while time.monotonic() - http.last_visit < IDLE:
            http.handle_request()


def serve(open_browser: bool, *, logs: bool = False, destination: Destination):
    session = (
        dashboard_session(destination, background=False)
        if open_browser and not logs
        else ui.create_server(logs=logs, destination=destination)
    )
    with session as http:
        if http is None:
            print("Opened the running Minibox dashboard.")
            return
        host = f"SSH · {destination.name}" if destination.name else "this Mac"
        # A browser launch by an agent must not put the bearer URL in its transcript.
        print(f"Minibox dashboard · {host} · Ctrl+C to stop", flush=True)
        if not open_browser or not activity.agent_requested():
            print(http.url, flush=True)

        def open_tab():
            if not webbrowser.open(http.url):
                print("Browser unavailable. Use ui --json for a read-only snapshot.", flush=True)

        try:
            if open_browser:
                threading.Thread(target=open_tab, daemon=True).start()
            http.serve_forever()
        except KeyboardInterrupt:
            pass
