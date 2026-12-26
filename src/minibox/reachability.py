"""One-shot observations from the invoking computer, outside the deployment lock."""

import json
import re
import socket
from contextlib import closing
from http.client import HTTPException, HTTPSConnection
from ipaddress import ip_address

from .config import HOST


def public_dns(host: str) -> str:
    try:
        for kind, number, version in (("A", 1, 4), ("AAAA", 28, 6)):
            with closing(HTTPSConnection("cloudflare-dns.com", timeout=4)) as conn:
                conn.request(
                    "GET",
                    f"/dns-query?name={host}&type={kind}",
                    headers={"Accept": "application/dns-json"},
                )
                response = conn.getresponse()
                if response.status != 200:
                    return "unknown"
                data = json.loads(response.read(65536))
            if data["Status"] == 3:
                return "unresolved"
            if data["Status"] != 0:
                return "unknown"
            for record in data.get("Answer", []):
                if record["type"] == number and ip_address(record["data"]).version == version:
                    return "resolved"
        return "unresolved"
    except (OSError, HTTPException, ValueError, KeyError, TypeError):
        return "unknown"


def local_dns(host: str) -> str:
    try:
        return (
            "resolved" if socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM) else "unresolved"
        )
    except socket.gaierror as exc:
        return "unresolved" if exc.errno == socket.EAI_NONAME else "unknown"
    except OSError:
        return "unknown"


def https_status(host: str) -> int | None:
    try:
        with closing(HTTPSConnection(host, timeout=5)) as conn:
            conn.request("GET", "/")
            return conn.getresponse().status
    except (OSError, HTTPException, ValueError):
        return None


def check(host: str, access: str) -> dict:
    if not isinstance(host, str) or len(host) > 253 or not re.fullmatch(HOST, host):
        raise ValueError("Invalid deployment hostname.")
    public = public_dns(host)
    local = local_dns(host)
    code = https_status(host) if local == "resolved" else None
    return {
        "public_dns": public,
        "local_dns": local,
        "https_status": code,
        "live": access == "public"
        and public == "resolved"
        and code is not None
        and 200 <= code < 300,
    }


def describe(report: dict, access: str, retry: str) -> str:
    public, local = report["public_dns"], report["local_dns"]
    code = report["https_status"]
    https = str(code) if code else "failed" if local == "resolved" else "skipped"
    lines = [f"Public DNS (Cloudflare) {public} · Local DNS {local} · HTTPS {https}"]
    if report["live"]:
        lines.append("Live from this computer. Verify anonymous access from another network.")
    elif public == "resolved" and local == "unresolved":
        lines.append("This network may have cached an earlier DNS failure. Wait a few minutes.")
    elif public == "unresolved":
        lines.append("Public DNS is pending. Check the DNS record if this persists.")
    elif "unknown" in (public, local):
        lines.append("DNS verification was inconclusive.")
    elif not code or code >= 500 or (access == "public" and code >= 400):
        lines.append("Check HTTPS and the tunnel logs.")
    elif access == "public":
        lines.append("The site redirected. Check the destination in a signed-out browser.")
    if access == "protected":
        lines.append("Verify Access manually when signed out and as an allowed user.")
    if not report["live"]:
        lines.append(f"Recheck with {retry}")
    return "\n".join(lines)
