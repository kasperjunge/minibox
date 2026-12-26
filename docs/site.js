const el = (id) => document.getElementById(id);
const paths = {
  buy: [
    "Would a Mac mini fit?",
    "Static sites and self-contained Docker apps fit well. Apps needing writable storage, outbound APIs or root need another approach. Consider home internet uptime and power costs before buying. Save a plan for later.",
  ],
  new: [
    "Set up your Mac mini",
    "Dedicated mode checks idle sleep, power recovery and Docker at login. Start on your Mac mini. You can connect a laptop later.",
  ],
  own: [
    "Try your first local app",
    "Start with a local app. Personal mode keeps your Mac’s power settings.",
  ],
  run: [
    "Check your home server",
    "Start with a health check. Minibox lists its own deployments and leaves other containers alone. Review your existing routes before adding apps.",
  ],
};
let path = "own";
let agent = false;
const options = el("options");
function render() {
  const values = new FormData(options);
  const plan =
    [
      "profile: " + values.get("profile"),
      ...["ssh", "private", "domain", "recovery"].map(
        (key) => key + ": " + values.has(key),
      ),
    ].join("\n") + "\n";
  el("download").href =
    "data:text/yaml;charset=utf-8," + encodeURIComponent(plan);
  el("terminal").setAttribute("aria-pressed", String(!agent));
  el("agent").setAttribute("aria-pressed", String(agent));
  el("feedback").textContent = "";
  el("copy").textContent = agent ? "Copy prompt" : "Copy commands";
  const audit = path === "run";
  const preview =
    "minibox setup --dry-run --json --plan - <<'PLAN'\n" + plan + "PLAN";
  el("step").textContent = agent
    ? "With the Minibox skill installed, paste this prompt into your agent on the Mac."
    : "After installing Minibox, preview the checklist in Terminal on the Mac. This leaves saved preferences unchanged.";
  el("output").textContent = agent
    ? "Use $minibox on this Mac. " +
      (audit
        ? "Review existing Minibox services without changing them. "
        : "") +
      "Preview this setup plan and explain the next steps. Keep apps local. Wait for my approval before making changes.\n\n" +
      plan
    : (audit ? "minibox status\nminibox check\n" : "") + preview;
  el("after").textContent = agent
    ? "The agent can verify progress and guide you through sign-ins and manual tests."
    : "To save these preferences, repeat without --dry-run. Run minibox setup next for the next task. Sharing checks never publish an app.";
}
function mode(ai) {
  agent = ai;
  render();
}
for (const link of document.querySelectorAll("[data-path]")) {
  link.onclick = () => {
    path = link.dataset.path;
    for (const item of document.querySelectorAll("[data-path]"))
      item.classList.toggle("chosen", item === link);
    [el("heading").textContent, el("context").textContent] = paths[path];
    options.reset();
    if (path === "new") {
      options.elements.profile.value = "dedicated";
      options.elements.recovery.checked = true;
    }
    render();
  };
}
el("ai").onclick = () => mode(true);
el("agent").onclick = () => mode(true);
el("terminal").onclick = () => mode(false);
options.onchange = render;
el("copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText(el("output").textContent);
    el("feedback").textContent = "Copied!";
  } catch {
    const range = document.createRange();
    range.selectNodeContents(el("output"));
    window.getSelection().removeAllRanges();
    window.getSelection().addRange(range);
    el("feedback").textContent = "Selected. Press ⌘C to copy.";
  }
};
render();
