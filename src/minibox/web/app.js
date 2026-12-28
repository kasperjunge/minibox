"use strict";
const byId = (id) => document.getElementById(id);
const server = document.body.dataset.server;
const sharedView = location.hostname !== "127.0.0.1";
const targetFlag = server ? " --server " + server : "";
const cli = server ? "minibox" : "minibox --local";
const target = server
  ? "the saved Minibox server " + server + " via SSH"
  : "this Mac with minibox --local";
if (sharedView) byId("location").textContent = "Hosting Mac";
if (server) {
  byId("location").textContent = "SSH · " + server;
  byId("machine").textContent = "SSH · " + server;
  document.title = "Minibox · " + server;
}
function node(tag, text, cls) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  if (cls) item.className = cls;
  return item;
}

// Requests are plain text. The user chooses what to paste into their agent.
function request(id, title, prompt) {
  const box = byId(id);
  if (box.dataset.prompt === prompt) return;
  box.dataset.prompt = prompt;
  box.classList.add("request");
  const text = node("p", prompt);
  const copy = node("button", "Copy request");
  copy.type = "button";
  const note = node("small", "Paste into your agent. Nothing runs here.");
  note.setAttribute("role", "status");
  copy.onclick = async () => {
    try {
      await navigator.clipboard.writeText(prompt);
      note.textContent = "Copied. Paste into your agent to review.";
    } catch {
      const selection = window.getSelection();
      selection.selectAllChildren(text);
      note.textContent =
        "Request selected. Copy it, then paste into your agent.";
    }
  };
  box.replaceChildren(node("b", title), text, copy, note);
}

function renderRequests(data) {
  const first = byId("first-app");
  first.hidden = sharedView || !!server || data.apps.length > 0;
  if (!first.hidden) {
    const ready = data.docker_ready && !data.issues.length;
    request(
      "first-app",
      ready
        ? "Try a Focus timer with your agent"
        : "Check this Mac with your agent",
      ready
        ? "Check that focus is unused on this Mac. Create the Focus starter in a fresh folder. Run minibox --local deploy --dry-run --json. Show me the source, access, memory limit and how to stop it. Wait for my approval before deploying. Keep it local."
        : "Use minibox --local to check Docker and explain what needs attention. Show me a plan without changing anything.",
    );
  }
  byId("setup-request").hidden = sharedView;
  if (!sharedView) {
    request(
      "setup-request",
      "Review setup with your agent",
      "Use Minibox to review setup on " +
        target +
        ". Explain what is ready and suggest one next step. Do not change anything.",
    );
  }
  const event = historyRows.find((row) => row.source === "agent");
  const link = byId("latest-agent");
  link.hidden = !event;
  if (event) {
    link.textContent =
      ["Latest agent activity", event.app, activityLabels[event.kind]]
        .filter(Boolean)
        .join(" · ") + " ↓";
  }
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
    if (app.route_drift) return null;
    if (app.routes?.length) {
      const route = app.routes.find((item) => !item.restricted);
      if (!route) return null;
      const link = new URL(route.url);
      return link.protocol === "https:" &&
        !link.username &&
        !link.password &&
        link.pathname === "/" &&
        !link.search &&
        !link.hash
        ? link
        : null;
    }
    if (app.access === "external") return null;
    const url = new URL(app.url);
    if (url.username || url.password) return null;
    if (app.access === "local") {
      if (server || sharedView) return null;
      return url.protocol === "http:" && url.hostname === "127.0.0.1"
        ? url
        : null;
    }
    return url.protocol === "https:" ? url : null;
  } catch {
    return null;
  }
}

function appRow(app, data) {
  const row = node("div", undefined, "row");
  const identity = node("button", undefined, "app");
  identity.type = "button";
  identity.setAttribute("aria-label", "View details for " + app.name);
  identity.setAttribute("aria-haspopup", "dialog");
  identity.onclick = () => inspect(app, data);
  const name = node("b", app.name + " ›");
  const linked = app.access === "external";
  const owner = linked ? "Compose" : "Minibox";
  const exposure = app.exposure ?? (linked ? "unknown" : app.access);
  const audience = exposure === "unknown" ? "Access unverified" : exposure;
  name.append(node("span", owner + " · " + audience, "tag"));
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
    const link = node("a", "Open app ↗");
    link.href = url.href;
    link.title = url.href;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.setAttribute("aria-label", link.textContent + " · " + app.name);
    row.append(link);
  } else if (app.route_review) {
    const label = app.route_review.suggested_service ? "Possible proxy" : "Review routes";
    row.append(node("small", label, "host-only"));
  } else if (app.route_drift) {
    row.append(node("small", "Check route", "host-only"));
  } else if (app.routes?.some((route) => route.restricted)) {
    const hint = node("small", "Restricted paths", "host-only");
    const route = app.routes.find((item) => item.restricted);
    hint.prepend(
      node("span", route.url.replace(/^https:\/\//, ""), "route-host"),
    );
    row.append(hint);
  } else if (
    (server || sharedView) &&
    ok &&
    ["external", "local"].includes(app.access)
  ) {
    row.append(node("small", linked ? "Host probe" : "Host only", "host-only"));
  }
  return row;
}

function renderSetup(setup) {
  const panel = byId("steps");
  const bar = byId("completion");
  panel.replaceChildren();
  bar.hidden = !setup;
  byId("progress").textContent = "";
  if (!setup) {
    byId("next").textContent = "Checklist unavailable";
    panel.append(
      node(
        "p",
        "Try " +
          cli +
          " setup --dry-run" +
          targetFlag +
          " in Terminal on the appropriate Mac.",
      ),
    );
    return;
  }
  const { completed, total } = setup.progress;
  bar.max = total;
  bar.value = completed;
  byId("progress").textContent = completed + " of " + total + " complete";
  const titles = new Map(setup.tasks.map((task) => [task.id, task.title]));
  const done = new Set(
    setup.tasks.filter((task) => task.status === "done").map((task) => task.id),
  );
  const next = setup.tasks.find((task) => task.id === setup.next);
  byId("next").textContent = next
    ? (next.verification === "manual" ? "Manual check · " : "Next · ") +
      next.title
    : completed === total
      ? "All required checks complete"
      : "Waiting on prerequisites";
  const goals = {
    ssh: "SSH",
    private: "Tailscale",
    domain: "Custom domain",
    recovery: "Recovery",
  };
  const profile =
    setup.profile === "dedicated" ? "Dedicated Mac" : "Personal Mac";
  panel.append(
    node(
      "b",
      [
        profile,
        ...Object.keys(goals)
          .filter((key) => setup.goals[key])
          .map((key) => goals[key]),
      ].join(" · "),
    ),
  );
  panel.append(
    node(
      "p",
      "Live checks use saved preferences or defaults. Review proposed changes with your agent. Run these steps on " +
        (server || "the hosting Mac") +
        ". Record manual checks only after verifying them.",
      "note",
    ),
  );
  const tasks = node("ol");
  for (const task of setup.tasks) {
    const row = node("li");
    const manual = task.verification === "manual";
    const labels = {
      done: manual ? "Recorded" : "Passed",
      blocked: "Blocked",
      unknown: "Unknown",
      pending: manual ? "Manual check" : "Pending",
    };
    if (task.id === setup.next) row.className = "current";
    const status = node(
      "span",
      labels[task.status],
      done.has(task.id) ? "passed" : "",
    );
    row.append(status, node("b", task.title));
    if (setup.reopened.includes(task.id)) status.append(" · Reopened");
    if (task.status === "blocked") {
      const missing = task.requires
        .filter((id) => !done.has(id))
        .map((id) => titles.get(id));
      row.append(node("p", "First complete · " + missing.join(", ")));
    } else if (!done.has(task.id)) {
      row.append(node("p", task.instruction));
    }
    tasks.append(row);
  }
  panel.append(tasks);
  if (setup.review.length) {
    const review = node("ul");
    review.append(...setup.review.map((text) => node("li", text)));
    panel.append(node("b", "Also review"), review);
  }
}

const activityLabels = {
  deployed: "Deployed",
  rollback: "Rolled back",
  deploy_failed: "Deployment failed",
  rollback_failed: "Rollback failed",
  stopped: "Stopped",
  cleaned: "Removed pending deployment",
  linked: "Linked Compose service",
  unlinked: "Unlinked Compose service",
  preferences: "Saved setup preferences",
  check_recorded: "Recorded manual check",
  check_reset: "Reset manual checks",
  issues: "Scheduled check reported issues",
  clear: "Scheduled check passed again",
  degraded: "App check failed",
  healthy: "App check passed again",
};
const sources = {
  cli: "CLI",
  agent: "Agent · self-reported",
  monitor: "Monitor",
};
const activityFilter = byId("activity-filter");
let historyRows = [];
let expanded = false;

function renderActivity() {
  const list = byId("timeline");
  const more = byId("more");
  const rows = historyRows.filter(
    (event) => !activityFilter.value || event.source === activityFilter.value,
  );
  list.replaceChildren();
  if (!rows.length) {
    list.append(
      node(
        "li",
        historyRows.length
          ? "No matching activity."
          : "No recorded activity yet. New deployments and scheduled check changes will appear here.",
        "empty",
      ),
    );
  }
  for (const event of rows.slice(0, expanded ? rows.length : 5)) {
    const row = node("li");
    const failed = [
      "issues",
      "degraded",
      "deploy_failed",
      "rollback_failed",
    ].includes(event.kind);
    const recovered = ["clear", "healthy"].includes(event.kind);
    row.className = failed ? "failed" : recovered ? "recovered" : "";
    const date = new Date(event.time * 1000);
    const when = node(
      "time",
      date.toLocaleString(undefined, {
        dateStyle: "medium",
        timeStyle: "short",
      }),
    );
    when.dateTime = date.toISOString();
    when.title = date.toLocaleString();
    const label = [event.app, activityLabels[event.kind]]
      .filter(Boolean)
      .join(" · ");
    row.append(
      node("b", label),
      node("small", sources[event.source] + (event.lima ? " · Lima" : "")),
      when,
    );
    list.append(row);
  }
  more.hidden = rows.length <= 5;
  more.textContent = expanded ? "Show fewer" : "Show all " + rows.length;
  more.setAttribute("aria-expanded", String(expanded));
}
activityFilter.onchange = () => {
  expanded = false;
  renderActivity();
};
byId("more").onclick = () => {
  expanded = !expanded;
  renderActivity();
};

function render(data) {
  byId("activity").hidden = !Array.isArray(data.activity);
  historyRows = data.activity || [];
  renderActivity();
  renderRequests(data);
  renderSetup(data.setup);
  const n = data.apps.length;
  const healthy = data.apps.filter((app) => app.status === "running").length;
  const problems = data.issues.length > 0;
  const load = data.load_1m;
  const minutes = Math.floor(data.uptime_seconds / 60);
  byId("machine").textContent =
    [byId("location").textContent, data.model, data.chip]
      .filter(Boolean)
      .join(" · ") || "This Mac";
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
    data.docker_ready ? "Docker ready" : "Run " + cli + " check" + targetFlag,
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
  byId("apps").hidden = !byId("first-app").hidden;
  byId("app-note").textContent = n
    ? "Select an app for details. Checks run on the hosting Mac. Test shared access separately."
    : "Only Minibox apps and linked services appear here. Ask your agent to check for other running containers.";
  byId("apps").replaceChildren(...data.apps.map((app) => appRow(app, data)));
  if (!n && byId("first-app").hidden)
    byId("apps").append(
      node(
        "p",
        data.docker_ready
          ? "No managed apps yet. Confirm the hosting Mac with your agent before previewing a project."
          : "Start Docker Desktop on the hosting Mac to check your apps.",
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
    byId("error").textContent = server
      ? "Could not refresh " +
        server +
        ". Check SSH, the dashboard process and the Minibox version on both Macs."
      : "Could not refresh. Check the dashboard on the hosting Mac.";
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

const dialog = byId("inspector");
const accessNotes = {
  local:
    "Bound to loopback on the hosting Mac. Other proxies may forward this port.",
  private: "Private via Tailscale. Verify access from an allowed device.",
  public: "Public route. Check the URL from another network.",
  protected:
    "Cloudflare Access. Verify both signed-out denial and authorized access.",
  external:
    "Compose controls the routes. The health URL does not establish who can reach the app.",
};
let pending;
byId("close").onclick = () => dialog.close();
dialog.onclose = () => {
  pending?.abort();
  byId("events").replaceChildren();
};

function inspect(app, data) {
  const linked = app.access === "external";
  const tunnel = ["public", "protected"].includes(app.access);
  const probe = tunnel
    ? "Cloudflare tunnel"
    : linked
      ? "Compose endpoint"
      : "Loopback HTTP";
  const available = app.container_status === "running";
  const healthy = app.status === "running";
  const used =
    app.used_mb == null ? "Usage unavailable" : app.used_mb + " MiB used";
  const budget = !app.budget_mb
    ? "no container limit"
    : app.budget_mb +
      (linked ? " MiB limit" : " MiB combined app and gateway limit");
  byId("app-name").textContent = app.name;
  byId("sample-time").textContent =
    "Snapshot at " + new Date(data.checked_at * 1000).toLocaleTimeString();
  const facts = byId("facts");
  facts.replaceChildren();
  function fact(label, text) {
    facts.append(node("dt", label), node("dd", text));
  }
  fact(
    "Managed by",
    linked
      ? "Docker Compose · Minibox monitors only"
      : "Minibox · app and gateway",
  );
  if (server) fact("SSH server", server);
  fact(
    "Access",
    app.exposure === "unknown"
      ? "Audience unverified"
      : (accessNotes[app.exposure ?? app.access] ?? app.exposure),
  );
  for (const route of app.routes ?? []) {
    fact(
      route.provider,
      route.url +
        " · " +
        route.access +
        (route.restricted ? " · restricted paths" : "") +
        " · " +
        route.source,
    );
  }
  for (const candidate of app.route_review?.candidates ?? []) {
    fact(
      app.route_review.suggested_service ? "Possible proxy" : "Review routes",
      candidate.service +
        " · " +
        candidate.url +
        (candidate.restricted ? " · restricted paths" : "") +
        " · Verify the proxy forwards to this app.",
    );
  }
  if (app.route_drift)
    fact("Route change", "Expected private route missing or changed");
  for (const warning of data.route_warnings ?? []) fact("Discovery", warning);
  if (server && app.access === "local")
    fact(
      "Open here",
      "Run minibox tunnel " + app.name + targetFlag + " --open in Terminal.",
    );
  if (server && linked)
    fact(
      "Health URL",
      "Loopback on " +
        server +
        " only. Use the existing Compose route for client access.",
    );
  const url = safeUrl(app);
  if (url && !app.routes?.length) fact("App URL", url.href);
  fact("Memory", used + " · " + budget);
  fact(
    "Containers",
    !data.docker_ready
      ? "Unknown · check Docker Desktop"
      : available
        ? "Running"
        : linked
          ? "Unavailable or binding changed. Check docker compose ps."
          : "App or gateway unavailable. Inspect both logs.",
  );
  fact(
    probe,
    !available
      ? "Not checked"
      : healthy
        ? "Passed on the host"
        : linked
          ? "Failed. Verify the configured path returns HTTP 2xx."
          : tunnel
            ? "Failed. Inspect gateway logs for connection errors."
            : "Failed. Verify the app listens on its configured port and responds at /.",
  );
  const appRequest = byId("app-request");
  appRequest.hidden =
    sharedView || !/^[a-z](?:[a-z0-9-]{0,38}[a-z0-9])?$/.test(app.name);
  if (!appRequest.hidden) {
    const review =
      "Use Minibox to inspect " +
      app.name +
      " on " +
      target +
      ". Explain any known routes and what access is unverified. ";
    request(
      "app-request",
      linked ? "Review with your agent" : "Preview a stop with your agent",
      review +
        (linked
          ? (app.route_review
              ? "Check which proxy forwards to this app and preview the registration with --route-service. "
              : "") + "Keep the Compose service and its registration unchanged."
          : (server ? "In an SSH shell on that host, run " : "Run ") +
            "minibox --local stop " +
            app.name +
            " --dry-run --json. Explain what would be removed and what would remain. Do not stop it."),
    );
  }
  const sources = byId("sources");
  sources.replaceChildren();
  byId("log-hint").textContent = data.logs_enabled
    ? "Last 30 lines by category, oldest first. Messages and request details stay hidden."
    : "Start " +
      cli +
      " ui" +
      targetFlag +
      " --logs to enable on-demand summaries. For full output use " +
      cli +
      " logs " +
      app.name +
      targetFlag +
      " in Terminal.";
  if (data.logs_enabled) {
    for (const source of linked ? ["app"] : ["app", "gateway"]) {
      const button = node(
        "button",
        source === "app" ? "App logs" : "Gateway logs",
      );
      button.onclick = () => showLogs(app.name, source);
      sources.append(button);
    }
  }
  dialog.showModal();
  dialog.scrollTop = 0;
}

async function showLogs(name, source) {
  pending?.abort();
  const controller = new AbortController();
  pending = controller;
  const output = byId("events");
  output.textContent = "Reading " + source + " logs…";
  try {
    const response = await fetch(
      "logs/" + encodeURIComponent(name) + "/" + source,
      {
        headers: { "X-Minibox-Logs": "summary" },
        signal: controller.signal,
      },
    );
    if (!response.ok) throw new Error();
    const result = await response.json();
    if (controller.signal.aborted) return;
    output.replaceChildren(
      node("strong", source + " · " + result.lines + " lines"),
    );
    for (const event of result.events) {
      output.append(
        node("div", event.label + (event.count > 1 ? " × " + event.count : "")),
      );
    }
  } catch {
    if (!controller.signal.aborted)
      output.textContent =
        "Could not read logs. Check the deployment in Terminal.";
  }
}
