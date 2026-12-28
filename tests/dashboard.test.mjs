import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { runInNewContext } from "node:vm";

const web = new URL("../src/minibox/web/", import.meta.url);
const html = readFileSync(new URL("index.html", web), "utf8");
const script = readFileSync(new URL("app.js", web), "utf8");

// Model only the DOM used by the dashboard. Never open a socket or use the real clipboard.
function dashboard({ server = "", shared = false } = {}) {
  const element = () => ({
    dataset: {},
    children: [],
    classList: { add() {} },
    setAttribute() {},
    append(...items) {
      this.children.push(...items);
    },
    replaceChildren(...items) {
      this.children = items;
    },
    showModal() {
      this.open = true;
    },
  });
  const ids = Object.fromEntries(
    [...html.matchAll(/\bid="([^"]+)"/g)].map(([, id]) => [id, element()]),
  );
  const writes = [];
  const requests = [];
  const context = {
    document: {
      body: { dataset: { server } },
      createElement: element,
      getElementById: (id) => ids[id],
    },
    location: { hostname: shared ? "example.invalid" : "127.0.0.1" },
    navigator: { clipboard: { writeText: (text) => writes.push(text) } },
    fetch(path, options) {
      requests.push([path, options.method || "GET"]);
      return new Promise(() => {});
    },
    AbortSignal,
    URL,
    clearTimeout,
  };
  runInNewContext(script, context);
  const show = (data) =>
    context.render({
      docker_ready: true,
      checked_at: 1,
      apps: [],
      issues: [],
      review: [],
      activity: [],
      ...data,
    });
  return { ids, show, writes, requests };
}

const focus = {
  name: "focus",
  access: "local",
  container_status: "running",
  status: "running",
  url: "http://127.0.0.1:8080",
};

test("a local walkthrough is copy-only and retains no diagnostic data in the request", async () => {
  const { ids, show, writes, requests } = dashboard();
  show({ docker_ready: false, issues: ["sensitive diagnostics"] });
  const first = ids["first-app"];
  assert.equal(first.hidden, false);
  assert.match(first.dataset.prompt, /check Docker/);
  assert.doesNotMatch(first.dataset.prompt, /sensitive|deploy/);
  show({});
  assert.match(first.dataset.prompt, /minibox --local deploy --dry-run --json/);
  assert.match(first.dataset.prompt, /approval/);
  assert.deepEqual(writes, []);
  await first.children[2].onclick();
  assert.deepEqual(writes, [first.dataset.prompt]);
  show({
    apps: [focus],
    activity: [{ source: "agent", app: "focus", kind: "deployed", time: 1 }],
  });
  assert.equal(first.hidden, true);
  assert.match(ids["latest-agent"].textContent, /focus · Deployed/);
  ids.apps.children[0].children[0].onclick();
  const control = ids["app-request"];
  assert.equal(ids.inspector.open, true);
  assert.match(
    control.dataset.prompt,
    /minibox --local stop focus --dry-run --json/,
  );
  assert.doesNotMatch(control.dataset.prompt, /http|--apply/);
  await control.children[2].onclick();
  assert.equal(writes.length, 2);
  assert.deepEqual(requests, [["snapshot", "GET"]]);
});

test("SSH and Compose requests respect the host and service owner", () => {
  const { ids, show } = dashboard({ server: "mini" });
  show({});
  assert.equal(ids["first-app"].hidden, true);
  assert.match(ids["setup-request"].dataset.prompt, /server mini/);
  show({ apps: [{ ...focus, access: "external" }] });
  ids.apps.children[0].children[0].onclick();
  assert.match(ids["app-request"].dataset.prompt, /server mini.*Compose/);
  assert.doesNotMatch(ids["app-request"].dataset.prompt, /stop|--local/);
});

test("a shared dashboard never offers local instructions or an app loopback link", () => {
  const { ids, show } = dashboard({ shared: true });
  show({});
  assert.equal(ids["first-app"].hidden, true);
  assert.equal(ids["setup-request"].hidden, true);
  show({ apps: [focus] });
  const row = ids.apps.children[0];
  row.children[0].onclick();
  assert.equal(ids["app-request"].hidden, true);
  assert.equal(
    row.children.some((item) => item.href),
    false,
  );
  assert.equal(ids.location.textContent, "Hosting Mac");
});

test("possible Compose proxies remain unlinked until verified", () => {
  const { ids, show } = dashboard();
  const url = "https://proxy.example.org";
  const review = {
    suggested_service: "edge",
    candidates: [{ service: "edge", url }],
  };
  show({ apps: [{ ...focus, access: "external", route_review: review }] });
  const row = ids.apps.children[0];
  assert.equal(row.children.at(-1).textContent, "Possible proxy");
  assert.equal(row.children.some((item) => item.href), false);
  row.children[0].onclick();
  assert.ok(ids.facts.children.some((item) => item.textContent.includes(url)));
  assert.match(ids["app-request"].dataset.prompt, /--route-service/);
  assert.doesNotMatch(ids["app-request"].dataset.prompt, /https|--apply/);
});
