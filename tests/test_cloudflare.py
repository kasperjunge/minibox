import json
import shutil
import stat
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml

from homedeploy import cloudflare

HOST = "board.example.org"
ID = "22222222-2222-4222-8222-222222222222"
CREDS = json.dumps({"TunnelID": ID, "TunnelSecret": "private-value"})


@pytest.fixture
def commands(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("TUNNEL_FORCE_PROVISIONING_DNS", "true")
    monkeypatch.setenv("TUNNEL_CRED_FILE", "other.json")
    calls = []

    def fake_run(argv, **kwargs):
        assert argv[:3] == ["cloudflared", "tunnel", "--config"]
        config = yaml.safe_load(Path(argv[3]).read_text())
        args = argv[4:]
        calls.append(args)
        assert set(kwargs["env"]) == {"HOME", "PATH"}
        assert kwargs["check"]
        if args[0] != "ingress":
            assert config == {}
        if args[0] == "create":
            Path(args[2]).write_text(CREDS)

    monkeypatch.setattr(subprocess, "run", fake_run)
    return calls


def test_redeploy_reuses_credentials_and_never_forces_dns(commands, tmp_path):
    directory = tmp_path / HOST
    for _ in range(2):
        cloudflare.prepare(directory, HOST, 8080, None, None)
        cloudflare.publish(directory, HOST)
    credentials = directory / "credentials.json"
    assert stat.S_IMODE(credentials.stat().st_mode) == 0o600
    assert commands == [
        ["create", "--credentials-file", str(credentials), f"homedeploy-{HOST}"],
        ["ingress", "validate"],
        ["route", "dns", ID, HOST],
        ["ingress", "validate"],
        ["route", "dns", ID, HOST],
    ]
    config = directory / "config.yml"
    assert stat.S_IMODE(config.stat().st_mode) == 0o600
    assert yaml.safe_load(config.read_text()) == {
        "tunnel": ID,
        "credentials-file": "/etc/homedeploy/credentials.json",
        "metrics": "127.0.0.1:2000",
        "ingress": [
            {"hostname": HOST, "service": "http://app:8080"},
            {"service": "http_status:404"},
        ],
    }


def test_access_requires_a_signed_token(commands, tmp_path):
    cloudflare.prepare(tmp_path, HOST, 8080, "demo", "a" * 64)
    config = yaml.safe_load((tmp_path / "config.yml").read_text())
    assert config["ingress"][0]["originRequest"]["access"] == {
        "required": True,
        "teamName": "demo",
        "audTag": ["a" * 64],
    }


@pytest.mark.parametrize("team,audience", [(None, "abc"), ("test", None), (" ", ""), ("", None)])
def test_no_partial_access_configuration(commands, tmp_path, team, audience):
    with pytest.raises(RuntimeError, match="Access"):
        cloudflare.prepare(tmp_path, HOST, 8080, team, audience)
    assert commands == []


@pytest.mark.parametrize("hostname", ["*.example.org", "--overwrite-dns", "https://example.org"])
def test_only_exact_hosts(commands, tmp_path, hostname):
    with pytest.raises(RuntimeError, match="hostname"):
        cloudflare.prepare(tmp_path, hostname, 8080, None, None)
    with pytest.raises(RuntimeError, match="hostname"):
        cloudflare.publish(tmp_path, hostname)
    assert commands == []


def test_invalid_credentials_do_not_create_a_new_tunnel(commands, tmp_path):
    (tmp_path / "credentials.json").write_text('{"TunnelID":"--overwrite-dns"}')
    with pytest.raises(RuntimeError, match="credentials"):
        cloudflare.prepare(tmp_path, HOST, 8080, None, None)
    assert commands == []


def test_validation_failure_keeps_previous_config(tmp_path, monkeypatch):
    (tmp_path / "credentials.json").write_text(CREDS)
    config = tmp_path / "config.yml"
    config.write_text("previous")
    monkeypatch.setattr(subprocess, "run", Mock(side_effect=subprocess.TimeoutExpired("test", 45)))
    with pytest.raises(RuntimeError, match="ingress"):
        cloudflare.prepare(tmp_path, HOST, 8080, None, None)
    assert config.read_text() == "previous"
    assert list(tmp_path.glob("*.yml")) == [config]


@pytest.mark.skipif(not shutil.which("cloudflared"), reason="cloudflared not installed")
def test_offline_ingress_validation(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(cloudflare, "_manage", Mock(side_effect=AssertionError))
    (tmp_path / "credentials.json").write_text(CREDS)
    cloudflare.prepare(tmp_path, HOST, 8080, "demo", "a" * 64)
