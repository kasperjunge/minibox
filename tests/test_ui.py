import json
import threading
from http.client import HTTPConnection
from unittest.mock import Mock
from urllib.parse import urlsplit

import pytest
from typer.testing import CliRunner

from minibox import health, ui
from minibox.cli import app


@pytest.fixture
def request_ui():
    with ui.create_server() as http:
        assert http.server_address[0] == "127.0.0.1"
        path = urlsplit(http.url).path
        thread = threading.Thread(target=http.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()

        def request(route="", method="GET", headers=None):
            client = HTTPConnection(*http.server_address, timeout=3)
            try:
                client.request(
                    method, route if route.startswith("/") else path + route, headers=headers or {}
                )
                response = client.getresponse()
                return response, response.read()
            finally:
                client.close()

        try:
            yield request
        finally:
            http.shutdown()
            thread.join()


def test_session_and_assets(request_ui, monkeypatch):
    sample = Mock(return_value={"apps": []})
    monkeypatch.setattr(ui, "snapshot", sample)
    for route in ui.ASSETS:
        response, body = request_ui(route)
        assert response.status == 200 and body
        assert response.getheader("Referrer-Policy") == "no-referrer"
        assert "frame-ancestors 'none'" in response.getheader("Content-Security-Policy")
    for route in ["/", "/snapshot", "../ui.py", "logs", "snapshot?name=demo"]:
        assert request_ui(route)[0].status == 404
    for headers in [
        {"Host": "example.org"},
        {"Origin": "https://example.org"},
        {"Sec-Fetch-Site": "cross-site"},
    ]:
        assert request_ui("snapshot", headers=headers)[0].status == 404
    assert request_ui("snapshot", "POST")[0].status == 501
    sample.assert_not_called()
    for _ in range(2):
        response, body = request_ui("snapshot")
        assert response.status == 200 and json.loads(body) == {"apps": []}
        assert response.getheader("Cache-Control") == "no-store"
    sample.assert_called_once()


def test_unavailable(request_ui, monkeypatch):
    monkeypatch.setattr(ui, "snapshot", Mock(side_effect=RuntimeError("internal detail")))
    response, body = request_ui("snapshot")
    assert response.status == 503 and b"internal detail" not in body


def test_json_uses_one_observation_and_hides_raw_errors(monkeypatch):
    engine = health.DockerState(None, error="internal detail")
    host = health.Host(engine, 40, 100, 100, 1, 4096)
    observe = Mock(return_value=host)
    monkeypatch.setattr(ui.server, "observe_host", observe)
    monkeypatch.setattr(ui.server, "observe_startup", health.Startup)
    monkeypatch.setattr(ui.dashboard, "metrics", dict)
    monkeypatch.setattr(ui.checklist, "saved_state", dict)
    monkeypatch.setattr(
        ui.maintenance,
        "audit",
        lambda: {"firewall": "enabled", "remote_login": "disabled", "permission_warnings": 0},
    )
    monkeypatch.setattr(ui, "serve", Mock(side_effect=AssertionError))
    result = CliRunner().invoke(app, ["ui", "--json"])
    assert result.exit_code == 0 and "internal detail" not in result.stdout
    report = json.loads(result.stdout)
    assert not report["docker_ready"] and report["issues"] and not report["apps"]
    observe.assert_called_once_with(stats=True, probe=True)


@pytest.mark.parametrize("options,launch", [([], True), (["--no-open"], False)])
def test_launch(monkeypatch, options, launch):
    serve = Mock(return_value=None)
    monkeypatch.setattr(ui, "serve", serve)
    assert CliRunner().invoke(app, ["ui", *options]).exit_code == 0
    serve.assert_called_once_with(launch)
