"""Summarize live app checks and read-only hosting advice."""

from . import health, maintenance, server

LABELS = {
    "sleep": "Idle sleep",
    "autorestart": "Power recovery",
    "filevault": "FileVault",
    "docker_at_login": "Docker at login",
}


def collect(personal: bool) -> dict:
    return evaluate(
        server.observe_host(probe=True), server.observe_startup(), maintenance.audit(), personal
    )


def evaluate(
    state: health.Host, startup: health.Startup, audit: health.Audit, personal: bool
) -> dict:
    host = health.diagnose(state, startup, personal)
    engine = state.engine
    issues = []
    review = []
    manual = ["Verify app recovery after the next planned restart."]
    if not engine.ready:
        issues.append("Docker unavailable. Check the engine and local Docker context.")
    elif not engine.fits:
        issues.append("App limits exceed Docker memory. Reduce limits or increase VM memory.")
    if state.disk_free_gib < 5:
        issues.append("Low disk space. Keep at least 5 GiB free on the home volume.")
    for app in engine.apps:
        if engine.ready and not app.running:
            issues.append(f"{app.name} failed its local check. Inspect the app and gateway logs.")
    if any(app.access != "local" for app in engine.apps):
        manual.append("Shared routes untested. Verify access from another device.")
    for key, label in LABELS.items():
        check = host["checks"].get(key)
        if not check:
            continue
        if check["status"] == "unknown":
            review.append(f"{label} unknown. Verify manually.")
        elif check["status"] == "review":
            if key == "filevault":
                review.append("FileVault off. Review disk protection in Privacy & Security.")
            elif key == "docker_at_login":
                review.append("Docker startup off. Review Docker Desktop → General.")
            else:
                review.append(check["message"])
    if audit["permission_warnings"]:
        review.append(
            f"Permission warnings: {audit['permission_warnings']}. Check file ownership and access."
        )
    if audit["firewall"] != "enabled":
        review.append(f"Firewall {audit['firewall']}. Check Network settings.")
    if audit["remote_login"] == "unknown":
        review.append("Remote Login unknown. Check Sharing settings.")
    return {
        "status": "issues" if issues else "review" if review else "ok",
        "profile": host["profile"],
        "docker_mb": host["docker_mb"],
        "limits_mb": host["limits_mb"],
        "disk_free_gib": host["disk_free_gib"],
        "apps": host["apps"],
        "firewall": audit["firewall"],
        "remote_login": audit["remote_login"],
        "issues": issues,
        "review": review,
        "manual": manual,
    }


def summary(report: dict) -> str:
    title = {"ok": "Local checks passed", "review": "Settings to review", "issues": "Issues found"}
    capacity = report["docker_mb"]
    memory = f"{report['limits_mb']} / {capacity} MiB in app limits" if capacity else "unavailable"
    lines = [
        f"{title[report['status']]} · {report['profile']} Mac",
        f"Docker {memory} · {report['disk_free_gib']} GiB free on disk",
        f"Firewall {report['firewall']} · Remote Login {report['remote_login']}",
        "",
    ]
    for row in report["apps"]:
        probe = "tunnel" if row["access"] in ("public", "protected") else "loopback"
        result = "passed" if row["status"] == "running" else row["status"]
        lines.append(f"{row['name']} · {row['access']} · {probe} {result}")
    if not report["apps"]:
        lines.append("No managed deployments.")
    for key, label in (
        ("issues", "Needs attention"),
        ("review", "Review"),
        ("manual", "Manual checks"),
    ):
        if report[key]:
            lines.extend(["", label, *(f"  • {item}" for item in report[key])])
    return "\n".join(lines)
