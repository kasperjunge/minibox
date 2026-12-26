"""Opt-in local acceptance test. Never changes DNS or tailnet routes."""

import json
import os
import time
from http.client import HTTPConnection, IncompleteRead
from uuid import uuid4

import pytest
from typer.testing import CliRunner

from minibox import runtime
from minibox.cli import app


@pytest.mark.skipif(os.getenv("MINIBOX_SMOKE") != "1", reason="requires local Docker")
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

    def page(row):
        client = HTTPConnection("127.0.0.1", row["local_port"], timeout=5)
        try:
            client.request("GET", "/")
            return client.getresponse().read()
        finally:
            client.close()

    def wait_for_edit(row, expected):
        # Docker Desktop can briefly serve stale metadata after either kind of save.
        for _ in range(20):
            try:
                if page(row) == expected:
                    return
            except IncompleteRead:
                pass
            time.sleep(0.1)
        pytest.fail("Edited content was not served within two seconds")

    assert run()["next"]["command"] == "minibox init --template focus"
    run("init", name, "--template", "focus")
    assert run()["next"]["command"] == "minibox deploy --dry-run --json"
    run("backup", "original.backup")
    try:
        assert run("deploy", "--dry-run")["access"] == "local"
        row = run("deploy")
        assert run("list")[0]["status"] == "running"
        assert run()["next"]["command"] == f"minibox open {name}"
        assert run("open", name, "--dry-run")["url"] == row["url"]
        assert run("check", name)["http"] == "passed"
        assert f"{name} · Focus".encode() in page(row)
        index = site / "public/index.html"
        index.write_text("replacement")
        wait_for_edit(row, b"replacement")
        staged = site / "next.html"
        staged.write_text("atomic replacement")
        staged.replace(index)
        wait_for_edit(row, b"atomic replacement")
        assert run("deploy", "--dry-run")["access"] == "local"
        assert page(run("deploy")) == b"atomic replacement"
        assert run("deploy", "--dry-run")["access"] == "local"
        assert run("rollback", name, "original.backup")["status"] == "planned"
        restored = run("rollback", name, "original.backup", "--apply")
        assert name.encode() in page(restored)
        assert not run("server", "monitor", "--require", name, "--min-free-gib", "0")["issues"]
    finally:
        if runtime.states():
            run("stop", name, "--dry-run")
            run("stop", name)
    assert not run("list")
