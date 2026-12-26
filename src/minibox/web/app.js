"use strict";
const byId = (id) => document.getElementById(id);
function node(tag, text, cls) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  if (cls) item.className = cls;
  return item;
}

function metric(title, percent, detail) {
  const card = node("div", undefined, "metric");
  const label = node("div", title, "label");
  label.append(node("b", percent == null ? "—" : Math.round(percent) + "%"));
  const bar = node("progress");
  bar.max = 100;
  bar.value = percent ?? 0;
  bar.setAttribute("aria-label", title);
  card.append(label, bar, node("small", detail));
  return card;
}

function safeUrl(app) {
  try {
    const url = new URL(app.url);
    if (url.username || url.password) return null;
    if (["local", "external"].includes(app.access)) {
      return url.protocol === "http:" && url.hostname === "127.0.0.1"
        ? url
        : null;
    }
    return url.protocol === "https:" ? url : null;
  } catch {
    return null;
  }
}

function appRow(app) {
  const row = node("div", undefined, "row");
  const identity = node("div", undefined, "app");
  const name = node("b", app.name);
  const linked = app.access === "external";
  name.append(node("span", linked ? "Compose · external" : app.access, "tag"));
  identity.append(node("span", app.name[0].toUpperCase(), "initial"), name);
  const ok = app.status === "running";
  const used = app.used_mb == null ? "—" : app.used_mb + " MiB";
  const cap = app.budget_mb ? app.budget_mb + " MiB" : "uncapped";
  row.append(
    identity,
    node(
      "span",
      ok ? "Healthy" : app.status === "unknown" ? "Unknown" : "Degraded",
      ok ? "health ok" : "health",
    ),
    node("small", used + " / " + cap),
  );
  const url = safeUrl(app);
  if (ok && url) {
    const link = node("a", linked ? "Health check ↗" : "Open app ↗");
    link.href = url.href;
    link.title = url.href;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.setAttribute("aria-label", link.textContent + " · " + app.name);
    row.append(link);
  }
  return row;
}

function render(data) {
  const n = data.apps.length;
  const healthy = data.apps.filter((app) => app.status === "running").length;
  const problems = data.issues.length > 0;
  const load = data.load_1m;
  const minutes = Math.floor(data.uptime_seconds / 60);
  byId("machine").textContent =
    [data.model, data.chip].filter(Boolean).join(" · ") || "This Mac";
  byId("hero").className = problems ? "bad" : "good";
  byId("summary").textContent = !data.docker_ready
    ? "Docker unavailable"
    : problems
      ? "Your Mac needs attention"
      : !n
        ? "Ready for your first app"
        : n === 1
          ? "Your app is healthy"
          : "All " + n + " apps healthy";
  byId("details").textContent = [
    data.uptime_seconds == null
      ? null
      : "Up " + Math.floor(minutes / 60) + "h " + (minutes % 60) + "m",
    data.docker_ready ? "Docker ready" : "Run minibox check",
    n && data.docker_ready ? healthy + " of " + n + " checks passed" : null,
  ]
    .filter(Boolean)
    .join(" · ");
  byId("metrics").replaceChildren(
    metric(
      "CPU",
      data.cpu_percent,
      load == null ? "Current usage" : "1 min load · " + load,
    ),
    metric(
      "Memory",
      data.memory_percent,
      data.memory_mb
        ? (data.memory_mb / 1024).toFixed(1) + " GiB total"
        : "Current usage",
    ),
    metric(
      "Disk",
      data.disk_total_gib
        ? 100 * (1 - data.disk_free_gib / data.disk_total_gib)
        : null,
      data.disk_free_gib + " GiB free",
    ),
  );
  byId("count").textContent = n;
  byId("apps").replaceChildren(...data.apps.map(appRow));
  if (!n)
    byId("apps").append(
      node(
        "p",
        data.docker_ready
          ? "Try a local timer in a fresh directory. Run minibox init --template focus in Terminal."
          : "Start Docker Desktop to check your apps.",
        "empty",
      ),
    );
  byId("attention").hidden = !problems;
  byId("issues").replaceChildren(
    ...data.issues.map((text) => node("li", text)),
  );
  byId("recommendations").hidden = !data.review.length;
  byId("total").textContent = data.review.length;
  byId("review").replaceChildren(
    ...data.review.map((text) => node("li", text)),
  );
  byId("report").hidden = false;
  byId("time").textContent = new Date(
    data.checked_at * 1000,
  ).toLocaleTimeString();
}

let timer;
async function refresh() {
  clearTimeout(timer);
  byId("refresh").disabled = true;
  try {
    const response = await fetch("snapshot", {
      signal: AbortSignal.timeout(25000),
    });
    if (!response.ok) throw new Error();
    render(await response.json());
    byId("error").hidden = true;
  } catch {
    byId("error").hidden = false;
    byId("error").textContent =
      "Could not refresh. Check that minibox ui is running in Terminal.";
    byId("hero").className = "bad";
    byId("summary").textContent = byId("report").hidden
      ? "Dashboard unavailable"
      : "Showing the last snapshot";
    byId("details").textContent = "Retrying in 30 seconds.";
  } finally {
    byId("refresh").disabled = false;
    timer = setTimeout(refresh, 30000);
  }
}
byId("refresh").onclick = refresh;
refresh();
