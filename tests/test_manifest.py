import os
from pathlib import Path

import pytest

from homedeploy.compose import render
from homedeploy.config import App, load, mount


@pytest.mark.parametrize(
    "line",
    [
        "name: ../bad",
        "name: evil",
        "volumes: /etc",
        "image: demo",
        "port: true",
        "access: private",
        "access: public",
        "access: protected\ndomain: test.example.org",
        "access: public\ndomain: '*.example.org'",
        "memory_mb: 80000",
        "cpus: .inf",
        "data: true",
        "domain: test.example.org",
        "https_port: 9000",
        "team: me",
    ],
)
def test_bad_manifest(tmp_path, line):
    path = tmp_path / "test.yml"
    path.write_text(f"name: demo\n{line}\n")
    with pytest.raises(ValueError):
        load(path)


def test_static(tmp_path):
    app = App(name="site")
    public = tmp_path / "public"
    public.mkdir()
    (public / "index.html").touch()
    path = tmp_path / "homedeploy.yaml"
    data = mount(app, path, None)
    model = render(app, data, 8111, None)
    server = model["services"]["app"]
    assert server["volumes"][0]["read_only"]
    assert server["networks"] == ["inside"]
    assert model["networks"]["inside"]["internal"]
    assert model["services"]["gateway"]["ports"] == ["127.0.0.1:8111:8080"]
    (public / "alias").symlink_to(tmp_path)
    with pytest.raises(ValueError):
        mount(app, path, None)


def test_tensorboard(tmp_path):
    manifest = Path("examples/tensorboard/homedeploy.yaml")
    app = load(manifest)
    with pytest.raises(ValueError):
        mount(app, manifest, None)
    server = render(app, mount(app, manifest, tmp_path), 6009, None)["services"]["app"]
    assert server["user"] == "10001:10001"
    assert server["mem_limit"] == "384m"
    assert server["cap_drop"] == ["ALL"]
    assert server["read_only"]
    assert server["volumes"][0]["target"] == "/data"


def test_public(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "getuid", lambda: 501)
    app = App(name="demo", access="public", domain="demo.example.org")
    services = render(app, tmp_path, 0, tmp_path / "tunnel")["services"]
    assert all("ports" not in s for s in services.values())
    assert len(services["gateway"]["volumes"]) == 2
    assert "tunnel" not in str(services["app"])
