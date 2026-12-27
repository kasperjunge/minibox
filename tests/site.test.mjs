import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { runInNewContext } from "node:vm";

const html = readFileSync(
  new URL("../docs/index.html", import.meta.url),
  "utf8",
);
const script = readFileSync(
  new URL("../docs/site.js", import.meta.url),
  "utf8",
);

// Exercise the same handlers as the static file, without a browser or network.
function planner() {
  const element = () => ({
    setAttribute(key, value) {
      this[key] = value;
    },
  });
  const elements = Object.fromEntries(
    [...html.matchAll(/\bid="([^"]+)"/g)].map(([, id]) => [id, element()]),
  );
  const links = [...html.matchAll(/data-path="(\w+)"/g)].map(([, path]) => ({
    ...element(),
    dataset: { path },
  }));
  const { options } = elements;
  options.reset = () => {
    options.elements = {
      profile: { value: "personal" },
      recovery: { checked: false },
    };
  };
  options.reset();
  runInNewContext(script, {
    document: {
      getElementById: (id) => elements[id],
      querySelectorAll: () => links,
    },
    FormData: class {
      get(name) {
        return options.elements[name].value;
      }
      has(name) {
        return options.elements[name]?.checked ?? false;
      }
    },
    navigator: {
      clipboard: {
        writeText(text) {
          elements.copied = text;
        },
      },
    },
  });
  return {
    elements,
    select: (path) =>
      links.find((link) => link.dataset.path === path).onclick(),
    output: () => elements.output.textContent,
    plan: () => decodeURIComponent(elements.download.href.split(",")[1]),
  };
}

test("a fresh visit gives an agent a local, approval-based walkthrough", async () => {
  const { elements, output, plan, select } = planner();
  assert.equal(elements.agent["aria-pressed"], "true");
  assert.match(html, /href="#instructions" id="ai"/);
  assert.equal(elements.copy.textContent, "Copy prompt");
  assert.equal(
    plan(),
    "profile: personal\nssh: false\nprivate: false\ndomain: false\nrecovery: false\n",
  );
  for (const path of [null, "new", "own"]) {
    if (path) select(path);
    const prompt = output();
    assert.ok(prompt.includes("https://github.com/kasperjunge/minibox"));
    assert.ok(prompt.includes("skills/minibox/SKILL.md"));
    assert.match(prompt, /read-only dashboard.*minibox --local ui/);
    assert.match(
      prompt,
      /Focus timer.*minibox --local deploy --dry-run --json/,
    );
    assert.match(prompt, /wait for my approval.*verify.*stop/);
    assert.doesNotMatch(prompt, /--share|--publish|--protect|--apply/);
    assert.ok(prompt.endsWith(plan()));
    assert.ok(
      plan().includes(
        path === "new" ? "profile: dedicated" : "profile: personal",
      ),
    );
    assert.ok(plan().includes("recovery: " + (path === "new")));
    await elements.copy.onclick();
    assert.equal(elements.copied, prompt);
    assert.equal(elements.feedback.textContent, "Copied!");
  }
});

test("sharing goals stay checks in both modes and copy the downloadable plan", async () => {
  const { elements, plan, output } = planner();
  const { options, terminal, copy, ai } = elements;
  for (const name of ["ssh", "domain", "private"]) {
    options.elements[name] = { checked: true };
  }
  options.onchange();
  assert.match(plan(), /ssh: true\nprivate: true\ndomain: true/);
  assert.ok(output().endsWith(plan()));
  terminal.onclick();
  assert.equal(elements.demo.hidden, false);
  assert.equal(
    output(),
    "minibox --local setup --dry-run --json --plan - <<'PLAN'\n" +
      plan() +
      "PLAN",
  );
  await copy.onclick();
  assert.equal(elements.copied, output());
  ai.onclick();
  assert.equal(elements.agent["aria-pressed"], "true");
  assert.ok(output().endsWith(plan()));
  assert.doesNotMatch(output(), /--share|--publish|--protect|--apply/);
  assert.equal(elements.feedback.textContent, "");
});

test("an existing server gets only read-only checks and a buyer gets advice", () => {
  const { elements, select, output, plan } = planner();
  select("run");
  assert.match(output(), /Read-only audit/);
  assert.match(output(), /without saving/);
  assert.match(output(), /minibox --local ui/);
  elements.terminal.onclick();
  assert.match(
    output(),
    /minibox --local server inventory\nminibox --local server routes/,
  );
  assert.match(output(), /minibox --local setup --dry-run/);
  assert.doesNotMatch(output(), /deploy|--apply|--share|--publish|--protect/);
  assert.equal(elements.demo.hidden, true);
  assert.equal(elements.install.hidden, true);
  select("buy");
  assert.equal(output(), plan());
  assert.equal(elements.demo.hidden, true);
  elements.agent.onclick();
  assert.match(output(), /Advice only/);
  assert.doesNotMatch(output(), /minibox --local|deploy/);
});
