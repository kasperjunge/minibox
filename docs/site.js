const el = (id) => document.getElementById(id);
const paths = {
  buy: [
    "Would a Mac mini fit?",
    "Minibox hosts static sites and self-contained Docker apps. Check storage, network and uptime requirements before buying.",
  ],
  new: [
    "Set up your Mac mini",
    "Start with a local Focus timer. Dedicated mode adds checks for power and Docker startup at sign-in.",
  ],
  own: [
    "Try your first local app",
    "Start with a Focus timer on this Mac. Keep your existing power settings.",
  ],
  run: [
    "Check your home server",
    "Review existing services, health and routes without changing what’s running. Keep the results private.",
  ],
};

const repo = "https://github.com/kasperjunge/minibox";
const dashboard =
  "Use minibox --local throughout. Open the private read-only dashboard in my browser with minibox --local ui. Keep its URL out of chat.";

function promptFor(path) {
  if (path === "buy") {
    return `I’m considering a Mac mini. Review ${repo} and my goals below. Ask what I want to host, then explain which apps fit, what might need another host and what recovery would involve. Advice only. Don’t install anything or inspect my Mac.`;
  }
  if (path === "run") {
    return `Read-only audit of this Mac. Read skills/minibox/SKILL.md in ${repo}. If Minibox is missing, explain what you need and stop. ${dashboard}

Preview this plan without saving. Summarize existing services, health, routes and unknowns. Keep private details out of chat. Don’t install, deploy, link or change anything.`;
  }
  return `Set up Minibox on this Mac from ${repo}. Read skills/minibox/SKILL.md and check prerequisites. Ask before installing anything or changing settings.

${dashboard}

Preview the checklist below without saving. Preview a new local Focus timer with minibox --local deploy --dry-run --json. Show me what will change and wait for my approval. Never replace an app or enable sharing. After approval, deploy, verify the page, open the timer and show me how to stop it.`;
}

const options = el("options");
let path = "own";
let agent = true;

function render() {
  const values = new FormData(options);
  const plan =
    [
      "profile: " + values.get("profile"),
      ...["ssh", "private", "domain", "recovery"].map(
        (key) => key + ": " + values.has(key),
      ),
    ].join("\n") + "\n";
  const buy = path === "buy";
  const audit = path === "run";
  el("download").href =
    "data:text/yaml;charset=utf-8," + encodeURIComponent(plan);
  el("terminal").textContent = buy ? "Plan YAML" : "Terminal";
  el("terminal").setAttribute("aria-pressed", String(!agent));
  el("agent").setAttribute("aria-pressed", String(agent));
  el("feedback").textContent = "";
  el("install").hidden = el("demo").hidden = agent || buy || audit;

  if (agent) {
    el("copy").textContent = "Copy prompt";
    el("step").textContent = buy
      ? "Ask your agent for advice before buying a Mac."
      : "Paste this into your agent on the hosting Mac. It can read the instructions directly from the repository.";
    el("output").textContent = promptFor(path) + "\n\n" + plan;
    el("after").textContent = buy
      ? "Download your plan to use later."
      : "Review the proposed checks in chat. The dashboard shows the saved checklist and recent activity.";
  } else if (buy) {
    el("copy").textContent = "Copy plan";
    el("step").textContent = "Save your preferences for a future Mac.";
    el("output").textContent = plan;
    el("after").textContent = "You can preview this plan once you have a Mac.";
  } else {
    el("copy").textContent = "Copy commands";
    el("step").textContent =
      "With Minibox installed, preview the checklist on this Mac without saving.";
    const inventory =
      "minibox --local server inventory\nminibox --local server routes\nminibox --local check\n";
    el("output").textContent =
      (audit ? inventory : "") +
      "minibox --local setup --dry-run --json --plan - <<'PLAN'\n" +
      plan +
      "PLAN";
    el("after").textContent = audit
      ? "Run minibox --local ui for a private read-only dashboard. Press Ctrl+C to stop the dashboard."
      : "To replace saved checklist preferences, repeat the setup command without --dry-run. Then run minibox --local setup next.";
  }
}

function mode(ai) {
  agent = ai;
  render();
}
for (const link of document.querySelectorAll("[data-path]")) {
  link.onclick = () => {
    path = link.dataset.path;
    for (const item of document.querySelectorAll("[data-path]"))
      item.setAttribute("aria-current", String(item === link));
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
