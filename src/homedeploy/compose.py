"""Build the complete Compose model without accepting arbitrary Docker options."""

import os
from pathlib import Path

from .config import App

CADDY = "caddy:2-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0"
TUNNEL = "cloudflare/cloudflared:2026.12.0@sha256:cfe98613e211b393c5dd7dfd7adc4d302a16d87d7601b5f193edf343cc1e0254"
CURL = "curlimages/curl@sha256:7e4453d5b75226300a567e6b7b865d8c0da503d1550bbf5cd57849d69c8d9d4c"


def bind(path: Path, target: str) -> dict:
    return {
        "type": "bind",
        "source": str(path),
        "target": target,
        "read_only": True,
        "bind": {"create_host_path": False},
    }


def service(image: str, memory: int, cpus: float) -> dict:
    return {
        "image": image,
        "user": "10001:10001",
        "read_only": True,
        "tmpfs": ["/tmp:size=32m,mode=1777,noexec,nosuid,nodev"],
        "cap_drop": ["ALL"],
        "security_opt": ["no-new-privileges:true"],
        "mem_limit": f"{memory}m",
        "memswap_limit": f"{memory}m",
        "cpus": cpus,
        "pids_limit": 128,
        "restart": "unless-stopped",
        "logging": {"driver": "json-file", "options": {"max-size": "2m", "max-file": "2"}},
        "networks": ["inside"],
    }


def render(app: App, data: Path | None, local_port: int, tunnel_dir: Path | None) -> dict:
    web = service(app.image or CADDY, app.memory_mb, app.cpus)
    if data:
        web["volumes"] = [bind(data, "/data")]
    caddy_env = {"XDG_DATA_HOME": "/tmp", "XDG_CONFIG_HOME": "/tmp"}
    if not app.image:
        web["command"] = ["caddy", "file-server", "--root", "/data", "--listen", ":8080"]
        web["environment"] = caddy_env
    if app.domain:
        if not tunnel_dir or os.getuid() == 0:
            raise ValueError("Run cloud deployments as your Mac login user.")
        gateway = service(TUNNEL, 128, 0.5)
        gateway["user"] = f"{os.getuid()}:{os.getgid()}"
        gateway["volumes"] = [
            bind(tunnel_dir / file, f"/etc/homedeploy/{file}")
            for file in ("credentials.json", "config.yml")
        ]
        gateway["command"] = ["tunnel", "--config", "/etc/homedeploy/config.yml", "run"]
        gateway["healthcheck"] = {
            "test": ["CMD", "cloudflared", "tunnel", "--metrics", "127.0.0.1:2000", "ready"],
            "interval": "3s",
            "timeout": "2s",
            "retries": 12,
        }
    else:
        gateway = service(CADDY, 64, 0.25)
        gateway["environment"] = caddy_env
        gateway["command"] = [
            "caddy",
            "reverse-proxy",
            "--from",
            ":8080",
            "--to",
            f"http://app:{app.port}",
        ]
        gateway["ports"] = [f"127.0.0.1:{local_port}:8080"]
    gateway["networks"] = ["inside", "outside"]
    return {
        "services": {"app": web, "gateway": gateway},
        "networks": {"inside": {"internal": True}, "outside": {}},
    }
