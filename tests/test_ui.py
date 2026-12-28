import json
import threading
from http.client import HTTPConnection
from unittest.mock import ANY, Mock
from urllib.parse import urlsplit

import pytest
from typer.testing import CliRunner

from minibox import dashboard_sessions, health, ui
from minibox.cli import app


@pytest.fixture
def request_ui(request):
    with ui.create_server(logs=getattr(request, "param", False)) as http:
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


def test_json_uses_one_observation_and_hides_raw_errors(monkeypatch, tmp_path):
    monkeypatch.setattr(ui.runtime, "ROOT", tmp_path)
    ui.activity.record(tmp_path, "linked", "demo")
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
    monkeypatch.setattr(dashboard_sessions, "serve", Mock(side_effect=AssertionError))
    result = CliRunner().invoke(app, ["ui", "--json"])
    assert result.exit_code == 0 and "internal detail" not in result.stdout
    report = json.loads(result.stdout)
    assert report["activity"][0]["kind"] == "linked"
    assert not report["docker_ready"] and report["issues"] and not report["apps"]
    setup = report["setup"]
    assert setup["next"] == "docker.ready"
    assert setup["tasks"][1]["status"] == "blocked"
    assert setup["tasks"][1]["requires"] == ["docker.ready"]
    observe.assert_called_once_with(stats=True, probe=True)


@pytest.mark.parametrize("options,launch", [([], True), (["--no-open"], False)])
def test_launch(monkeypatch, options, launch):
    serve = Mock(return_value=None)
    monkeypatch.setattr(dashboard_sessions, "serve", serve)
    assert CliRunner().invoke(app, ["ui", *options]).exit_code == 0
    serve.assert_called_once_with(launch, logs=False, destination=ANY)


def test_logs_disabled_by_default(request_ui, monkeypatch):
    logs = Mock(side_effect=AssertionError)
    monkeypatch.setattr(ui.Destination, "logs", logs)
    monkeypatch.setattr(ui, "snapshot", lambda: {"apps": [{"name": "demo", "access": "local"}]})
    assert "logs_enabled" not in json.loads(request_ui("snapshot")[1])
    assert request_ui("logs/demo/app", headers={"X-Minibox-Logs": "summary"})[0].status == 404
    logs.assert_not_called()


@pytest.mark.parametrize("request_ui", [True], indirect=True)
def test_logs_scoped_and_redacted(request_ui, monkeypatch):
    lines = ["info"] * 40 + [
        "ERROR private message",
        'GET /private HTTP/1.1" 503',
        "private message",
    ]
    logs = Mock(return_value={"lines": lines})
    monkeypatch.setattr(ui.Destination, "logs", logs)
    monkeypatch.setattr(
        ui,
        "snapshot",
        lambda: {
            "apps": [{"name": "demo", "access": "local"}, {"name": "other", "access": "external"}]
        },
    )
    header = {"X-Minibox-Logs": "summary"}
    assert request_ui("logs/demo/app", headers=header)[0].status == 404
    assert json.loads(request_ui("snapshot")[1])["logs_enabled"]
    assert request_ui("logs/demo/app")[0].status == 404
    for route in [
        "logs/missing/app",
        "logs/other/gateway",
        "logs/demo/app?lines=100",
        "logs/../gateway",
    ]:
        assert request_ui(route, headers=header)[0].status == 404
    logs.assert_not_called()
    response, body = request_ui("logs/demo/gateway", headers=header)
    assert response.status == 200 and b"private" not in body
    assert json.loads(body) == {
        "lines": 30,
        "events": [
            {"label": "Info", "count": 27},
            {"label": "Error", "count": 1},
            {"label": "HTTP 503", "count": 1},
            {"label": "Unclassified", "count": 1},
        ],
    }
    logs.assert_called_once_with("demo", 30, True)
    logs.side_effect = RuntimeError("private message")
    response, body = request_ui("logs/other/app", headers=header)
    assert response.status == 503 and b"private" not in body


def test_logs_flag(monkeypatch):
    serve = Mock(return_value=None)
    monkeypatch.setattr(dashboard_sessions, "serve", serve)
    assert CliRunner().invoke(app, ["ui", "--logs", "--no-open"]).exit_code == 0
    serve.assert_called_once_with(False, logs=True, destination=ANY)


@pytest.mark.parametrize(
    "agent,open_browser,expect_url", [(True, True, False), (False, True, True), (True, False, True)]
)
def test_dashboard_link_in_terminal_only(monkeypatch, capsys, agent, open_browser, expect_url):
    monkeypatch.setenv("MINIBOX_ACTOR", "agent" if agent else "cli")
    opened = threading.Event()

    def launch(url):
        assert url == http.url
        opened.set()
        return True

    with ui.create_server() as http:
        monkeypatch.setattr(ui, "create_server", lambda **kwargs: http)
        monkeypatch.setattr(http, "serve_forever", lambda: None)
        monkeypatch.setattr(dashboard_sessions.webbrowser, "open", launch)
        dashboard_sessions.serve(open_browser, destination=ui.Destination(None))
        if open_browser:
            assert opened.wait(1)
        else:
            assert not opened.is_set()
        output = capsys.readouterr().out
        assert "this Mac" in output and (http.url in output) == expect_url
