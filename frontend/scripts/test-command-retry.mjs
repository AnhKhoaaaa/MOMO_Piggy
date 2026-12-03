import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { test, after } from "node:test";
const load = createRequire(import.meta.url);
const ts = load("typescript");
const originalLoader = load.extensions[".ts"];
load.extensions[".ts"] = (module, filename) => {
  module._compile(ts.transpileModule(readFileSync(filename, "utf8"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText, filename);
};
const path = (file) => fileURLToPath(new URL("../src/core/api/" + file, import.meta.url));
const { configureApi } = load(path("client.ts"));
configureApi({ mode: "live", baseUrl: "https://example.test/api/v1", timeoutMs: 1000 });
const originalFetch = globalThis.fetch;
const originalStorage = Object.getOwnPropertyDescriptor(globalThis, "sessionStorage");
const storage = new Map();
Object.defineProperty(globalThis, "sessionStorage", { configurable: true, value: {
  getItem: (key) => storage.get(key) ?? null, setItem: (key, value) => storage.set(key, value),
  removeItem: (key) => storage.delete(key),
} });
const payload = { rawText: "Lập mục tiêu", preview: true, riskLevel: 2 };
const ok = () => new Response(JSON.stringify({ status: "PREVIEW" }), { status: 200 });
const planner = () => load(path("planner.ts")).plannerApi;

test("chat lost response survives API reload and sends same command header", async () => {
  const ids = [];
  globalThis.fetch = async (_url, options) => { ids.push(options.headers["Idempotency-Key"]); throw new Error("response lost"); };
  await assert.rejects(planner()("lost-chat").generate(payload, false));
  for (const name of ["planner.ts", "command-retry.ts"]) delete load.cache[path(name)];
  globalThis.fetch = async (_url, options) => { ids.push(options.headers["Idempotency-Key"]); return ok(); };
  await planner()("lost-chat").generate(payload, false);
  assert.ok(ids[0]); assert.equal(ids[0], ids[1]);
});

test("concurrent same command coalesces; intentional next turn is new", async () => {
  const ids = []; let finish, started;
  const firstFetch = new Promise((resolve) => { started = resolve; });
  globalThis.fetch = async (_url, options) => {
    ids.push(options.headers["Idempotency-Key"]);
    if (ids.length === 1) return new Promise((resolve) => { finish = resolve; started(); });
    return ok();
  };
  const a = planner()("double-chat").generate(payload, false);
  const b = planner()("double-chat").generate(payload, false);
  await firstFetch; assert.equal(ids.length, 1); finish(ok());
  assert.deepEqual(await a, await b);
  await planner()("double-chat").generate(payload, false);
  assert.notEqual(ids[0], ids[1]);
});

test("uncertain create-expense retry preserves ID; successful next expense gets new one", async () => {
  const { expenseApi } = load(path("expense.ts")); const ids = [];
  globalThis.fetch = async (_url, options) => { ids.push(options.headers["Idempotency-Key"]); return new Response("{}", { status: 503 }); };
  await assert.rejects(expenseApi("expense").preview({ amountVnd: 1000000, dueDate: "2026-12-03" }, null));
  globalThis.fetch = async (_url, options) => { ids.push(options.headers["Idempotency-Key"]); return ok(); };
  await expenseApi("expense").preview({ amountVnd: 1000000, dueDate: "2026-12-03" }, null);
  await expenseApi("expense").preview({ amountVnd: 1000000, dueDate: "2026-12-03" }, null);
  assert.equal(ids[0], ids[1]); assert.notEqual(ids[1], ids[2]);
});

test("save consent, payload and session are distinct commands", async () => {
  const ids = [];
  globalThis.fetch = async (_url, options) => { ids.push(options.headers["Idempotency-Key"]); throw new Error("unknown"); };
  for (const [sid, body, apply] of [["scope", payload, false], ["scope", payload, true], ["other", payload, false], ["scope", { ...payload, rawText: "Khác" }, false]]) {
    await assert.rejects(planner()(sid).generate(body, apply));
  }
  assert.equal(new Set(ids).size, 4);
});

test("expense confirmation conflict loads the stale card without resubmitting", async () => {
  const { expenseApi } = load(path("expense.ts"));
  const view = { caseId: "case", revision: 1, receipt: null, requiresRefresh: false };
  const calls = [];
  globalThis.fetch = async (_url, { method }) => {
    calls.push(method);
    return method === "POST"
      ? new Response("{}", { status: 409 })
      : new Response(JSON.stringify({ ...view, requiresRefresh: true }));
  };
  const returned = await expenseApi("stale-expense").confirm(view);
  assert.equal(returned.requiresRefresh, true);
  assert.equal(returned.receipt, null);
  assert.deepEqual(await expenseApi("stale-expense").confirm(returned), returned);
  assert.deepEqual(calls, ["POST", "GET"]);
});

test("reordered payload keys keep the unresolved command ID", async () => {
  const ids = [];
  globalThis.fetch = async (_url, options) => { ids.push(options.headers["Idempotency-Key"]); throw new Error("lost"); };
  await assert.rejects(planner()("order").generate({ rawText: "Mua xe", preview: true, riskLevel: 2 }, false));
  globalThis.fetch = async (_url, options) => { ids.push(options.headers["Idempotency-Key"]); return ok(); };
  await planner()("order").generate({ riskLevel: 2, preview: true, rawText: "Mua xe" }, false);
  assert.equal(ids[0], ids[1]);
});

after(() => {
  globalThis.fetch = originalFetch;
  if (originalStorage) Object.defineProperty(globalThis, "sessionStorage", originalStorage); else delete globalThis.sessionStorage;
  if (originalLoader) load.extensions[".ts"] = originalLoader; else delete load.extensions[".ts"];
});
