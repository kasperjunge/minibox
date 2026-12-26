import json
import socket
from unittest.mock import Mock

import pytest

from minibox import reachability

HOST = "demo.example.org"


@pytest.fixture
def connection(monkeypatch):
    factory = Mock()
    monkeypatch.setattr(reachability, "HTTPSConnection", factory)
    monkeypatch.setattr(socket, "getaddrinfo", Mock(return_value=[object()]))
    return factory.return_value


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ({"Status": 3}, "unresolved"),
        ({"Status": 2}, "unknown"),
        ({"Status": 0, "Answer": [{"type": 5}]}, "unresolved"),
        ({"Status": 0, "Answer": [{"type": 1, "data": "invalid"}]}, "unknown"),
        (None, "unknown"),
    ],
)
def test_no_public_address(connection, answer, expected):
    response = connection.getresponse.return_value
    response.status = 200
    response.read.return_value = json.dumps(answer)
    report = reachability.check(HOST, "public")
    assert report["public_dns"] == expected
    assert report["https_status"] == 200 and not report["live"]


def test_ipv6_only(connection):
    response = connection.getresponse.return_value
    response.status = 200
    response.read.side_effect = [
        b'{"Status":0}',
        b'{"Status":0,"Answer":[{"type":28,"data":"2001:db8::1"}]}',
    ]
    assert reachability.check(HOST, "public")["live"]
    connection.request.assert_called_with("GET", "/")


def test_lookup_failures(connection):
    connection.request.side_effect = TimeoutError
    socket.getaddrinfo.side_effect = socket.gaierror(socket.EAI_NONAME, "missing")
    report = reachability.check(HOST, "public")
    assert report["public_dns"] == "unknown"
    assert report["local_dns"] == "unresolved"
    assert report["https_status"] is None
    connection.request.assert_called_once()


@pytest.mark.parametrize("code", [302, 403, 502, None])
def test_https_failure_or_redirect(connection, monkeypatch, code):
    monkeypatch.setattr(reachability, "public_dns", lambda host: "resolved")
    if code is None:
        connection.request.side_effect = TimeoutError
    else:
        connection.getresponse.return_value.status = code
    report = reachability.check(HOST, "public")
    assert report["https_status"] == code and not report["live"]
    connection.request.assert_called_once_with("GET", "/")
