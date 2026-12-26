import json
import subprocess
from unittest.mock import Mock, call

import pytest

from homedeploy import tailscale

HOST = "mini.example.ts.net"
ENDPOINT = f"{HOST}:8888"
TARGET = "http://127.0.0.1:18080"
SET = ("serve", "--bg", "--https=8888", TARGET)
STATUS = {"BackendState": "Running", "Self": {"DNSName": HOST + "."}}


def route(port=8888, target=TARGET):
    return {
        "TCP": {str(port): {"HTTPS": True}},
        "Web": {f"{HOST}:{port}": {"Handlers": {"/": {"Proxy": target}}}},
    }


@pytest.fixture
def serve(monkeypatch):
    state = {}
    calls = Mock()

    def run(*args):
        if args == ("status", "--json"):
            return json.dumps(STATUS)
        if args == ("serve", "status", "--json"):
            return json.dumps(state)
        calls(*args)
        if args == SET:
            state.update(route())
        if args == (*SET, "off"):
            state.clear()

    monkeypatch.setattr(tailscale, "_run", run)
    return state, calls


def test_lifecycle(serve):
    _, calls = serve
    assert tailscale.check(443, 18080, owned=False) == f"https://{HOST}"
    for _ in range(2):
        assert tailscale.enable(8888, 18080) == f"https://{ENDPOINT}"
    assert tailscale.check(8888, 18080, owned=True) == f"https://{ENDPOINT}"
    with pytest.raises(RuntimeError, match="in use"):
        tailscale.check(8888, 18080, owned=False)
    tailscale.disable(8888, 18080)
    tailscale.disable(8888, 18080)
    assert calls.call_args_list == [call(*SET), call(*SET, "off")]


@pytest.mark.parametrize(
    "collision",
    [
        route(target="http://127.0.0.1:9999"),
        {"TCP": {"8888": {"TCPForward": "localhost:9999"}}},
        {"Foreground": {"session": route()}},
        route() | {"AllowFunnel": {ENDPOINT: True}},
        {"AllowFunnel": {ENDPOINT: True}},
        {
            "TCP": route()["TCP"],
            "Web": {ENDPOINT: {"Handlers": {"/": {"Proxy": TARGET}, "/x": {}}}},
        },
        route(port=443, target="http://localhost:18080/other"),
        {"TCP": {"443": {"TCPForward": "127.0.0.1:18080"}}},
    ],
)
def test_refuse_to_modify_collisions(serve, collision):
    state, calls = serve
    state.update(collision)
    for operation in (tailscale.enable, tailscale.disable):
        with pytest.raises(RuntimeError):
            operation(8888, 18080)
    calls.assert_not_called()


def test_unrelated_route_is_left_alone(serve):
    state, calls = serve
    state.update(route(443, "http://127.0.0.1:9999"))
    state["AllowFunnel"] = {f"{HOST}:443": True}
    assert tailscale.check(8888, 18080, owned=False) == f"https://{ENDPOINT}"
    tailscale.disable(8888, 18080)
    calls.assert_not_called()


@pytest.mark.parametrize("error", [FileNotFoundError(), subprocess.TimeoutExpired("tailscale", 20)])
def test_cli_unavailable(monkeypatch, error):
    monkeypatch.setattr(subprocess, "run", Mock(side_effect=error))
    with pytest.raises(RuntimeError, match="Tailscale"):
        tailscale.check(8888, 18080, owned=False)
