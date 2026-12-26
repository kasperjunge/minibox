"""One locally managed Cloudflare Tunnel per hostname, with no DNS overwrites."""

import json
import os
import re
import subprocess
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID

import yaml

from .config import HOST


def _run(*args: str, config: Path, hint: str) -> None:
    # Never inherit TUNNEL_FORCE_PROVISIONING_DNS, tokens, or another tunnel's config.
    try:
        subprocess.run(
            ["cloudflared", "tunnel", "--config", str(config), *args],
            env={"HOME": str(Path.home()), "PATH": os.environ["PATH"]},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=45,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("Install cloudflared and run 'cloudflared tunnel login'.") from exc
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(f"Cloudflare {args[0]} failed. {hint}") from exc


def _manage(*args: str, hint: str) -> None:
    with NamedTemporaryFile(mode="w", suffix=".yml") as empty:
        empty.write("{}\n")
        empty.flush()
        _run(*args, config=Path(empty.name), hint=hint)


def _tunnel_id(path: Path) -> str:
    try:
        if path.is_symlink():
            raise ValueError
        credentials = json.loads(path.read_text())
        return str(UUID(str(credentials["TunnelID"])))
    except (OSError, KeyError, ValueError, TypeError) as exc:
        raise RuntimeError(f"Missing or invalid tunnel credentials in {path}.") from exc


def _check_host(hostname: str) -> None:
    if not re.fullmatch(HOST, hostname):
        raise RuntimeError("Use a single fully qualified hostname without wildcards.")


def prepare(
    directory: Path, hostname: str, app_port: int, team: str | None, audience: str | None
) -> None:
    """Provision credentials once and validate the connector config before installing it."""
    _check_host(hostname)
    rule = {"hostname": hostname, "service": f"http://app:{app_port}"}
    if team is not None or audience is not None:
        if not (team and team.strip() and audience and audience.strip()):
            raise RuntimeError("Cloudflare Access needs both a team name and an audience tag.")
        rule["originRequest"] = {
            "access": {"required": True, "teamName": team, "audTag": [audience]}
        }

    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    credentials = directory / "credentials.json"
    if not credentials.exists() and not credentials.is_symlink():
        _manage(
            "create",
            "--credentials-file",
            str(credentials),
            f"homedeploy-{hostname}",
            hint="Check 'cloudflared tunnel login' and 'cloudflared tunnel list'.",
        )
    tunnel_id = _tunnel_id(credentials)
    credentials.chmod(0o600)
    config = {
        "tunnel": tunnel_id,
        "credentials-file": "/etc/homedeploy/credentials.json",
        "metrics": "127.0.0.1:2000",
        "ingress": [rule, {"service": "http_status:404"}],
    }
    with NamedTemporaryFile(mode="w", dir=directory, suffix=".yml", delete_on_close=False) as tmp:
        yaml.safe_dump(config, tmp, sort_keys=False)
        tmp.flush()
        candidate = Path(tmp.name)
        _run(
            "ingress", "validate", config=candidate, hint="Check the hostname and Access settings."
        )
        candidate.replace(directory / "config.yml")


def publish(directory: Path, hostname: str) -> None:
    """Cloudflare accepts an unchanged CNAME and rejects a conflicting record."""
    _check_host(hostname)
    _manage(
        "route",
        "dns",
        _tunnel_id(directory / "credentials.json"),
        hostname,
        hint=f"Check the DNS zone and existing records for {hostname}. No overwrite requested.",
    )
