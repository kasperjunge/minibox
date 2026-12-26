"""Opt-in local acceptance test. Never changes DNS or tailnet routes."""

import json
import os
from http.client import HTTPConnection
from uuid import uuid4

import pytest
from typer.testing import CliRunner

from homedeploy import runtime
from homedeploy.cli import app


@pytest.mark.skipif(os.getenv("HOMEDEPLOY_SMOKE") != "1", reason="requires local Docker")
def test_site(tmp_path, monkeypatch):
    site = tmp_path / "site"
    site.mkdir()
    monkeypatch.chdir(site)
    monkeypatch.setattr(runtime, "ROOT", tmp_path / "state")
    runner = CliRunner()
    name = f"smoke-{uuid4().hex[:8]}"

    def run(*args):
        result = runner.invoke(app, [*args, "--json"])
        assert result.exit_code == 0, result.output
        return json.loads(result.stdout)

    run("init", name)
    try:
        row = run("deploy")
        assert run("list")[0]["status"] == "running"
        client = HTTPConnection("127.0.0.1", row["local_port"], timeout=5)
        client.request("GET", "/")
        assert name.encode() in client.getresponse().read()
        client.close()
    finally:
        if runtime.states():
            run("stop", name)
    assert not run("list")
