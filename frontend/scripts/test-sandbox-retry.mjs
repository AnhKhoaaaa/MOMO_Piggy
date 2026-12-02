import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { test, after } from "node:test";

// Execute the real API modules with the installed TypeScript compiler; no UI
// framework, additional dependency or real financial endpoint is involved.
const load = createRequire(import.meta.url);
const ts = load("typescript");
const originalLoader = load.extensions[".ts"];
load.extensions[".ts"] = (module, filename) => {
  const output = ts.transpileModule(readFileSync(filename, "utf8"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  });
  module._compile(output.outputText, filename);
};
const apiFile = fileURLToPath(new URL("../src/core/api/planner.ts", import.meta.url));
const helperFile = fileURLToPath(new URL("../src/core/api/sandbox-retry.ts", import.meta.url));
const clientFile = fileURLToPath(new URL("../src/core/api/client.ts", import.meta.url));
const { configureApi } = load(clientFile);
configureApi({ mode: "live", baseUrl: "https://example.test/api/v1", timeoutMs: 1000 });
const { plannerApi } = load(apiFile);
const originalFetch = globalThis.fetch;
const originalStorage = Object.getOwnPropertyDescriptor(globalThis, "sessionStorage");
const storage = new Map();
Object.defineProperty(globalThis, "sessionStorage", { configurable: true, value: {
  getItem: (key) => storage.get(key) ?? null,
  setItem: (key, value) => storage.set(key, value),
  removeItem: (key) => storage.delete(key),
} });
const success = () => new Response(JSON.stringify({ transaction_id: "tx", new_wallet_balance_vnd: 100 }), { status: 200 });
after(() => {
  globalThis.fetch = originalFetch;
  if (originalStorage) Object.defineProperty(globalThis, "sessionStorage", originalStorage);
  else delete globalThis.sessionStorage;
  if (originalLoader) load.extensions[".ts"] = originalLoader;
  else delete load.extensions[".ts"];
});

test("same pending expense coalesces concurrent clicks; confirmed next expense gets new ID", async () => {
  const payloads = [];
  let finish;
  globalThis.fetch = async (_url, options) => {
    payloads.push(JSON.parse(options.body));
    if (payloads.length === 1) return new Promise((resolve) => { finish = resolve; });
    return success();
  };
  const first = plannerApi("concurrent").simulate("OUTFLOW", 100_000, "Sửa xe", true);
  const second = plannerApi("concurrent").simulate("OUTFLOW", 100_000, "Sửa xe", true);
  assert.equal(payloads.length, 1);
  assert.ok(payloads[0].request_id);
  finish(success());
  assert.deepEqual(await first, await second);
  await plannerApi("concurrent").simulate("OUTFLOW", 100_000, "Sửa xe", true);
  assert.notEqual(payloads[0].request_id, payloads[1].request_id);
});

test("lost response retains ID through rerender and reload of API modules", async () => {
  const ids = [];
  globalThis.fetch = async (_url, options) => {
    ids.push(JSON.parse(options.body).request_id);
    if (ids.length === 1) throw new TypeError("response lost after commit");
    return success();
  };
  await assert.rejects(plannerApi("reload").simulate("OUTFLOW", 200_000, "Thuốc", true));
  delete load.cache[apiFile]; delete load.cache[helperFile];
  const reloaded = load(apiFile).plannerApi;
  await reloaded("reload").simulate("OUTFLOW", 200_000, "Thuốc", true);
  assert.equal(ids[0], ids[1]);
  assert.equal(storage.size, 0);
});

test("uncertain server failure retains ID, confirmed 4xx releases it", async () => {
  const ids = [];
  const statuses = [503, 409, 200];
  globalThis.fetch = async (_url, options) => {
    ids.push(JSON.parse(options.body).request_id);
    return new Response(JSON.stringify({ detail: "test" }), { status: statuses.shift() });
  };
  const api = plannerApi("errors");
  await assert.rejects(api.simulate("OUTFLOW", 300_000, "Học phí", false));
  await assert.rejects(api.simulate("OUTFLOW", 300_000, "Học phí", false));
  await api.simulate("OUTFLOW", 300_000, "Học phí", false);
  assert.equal(ids[0], ids[1]); assert.notEqual(ids[1], ids[2]);
});

test("pending IDs are isolated by session and payload", async () => {
  const ids = [];
  globalThis.fetch = async (_url, options) => {
    ids.push(JSON.parse(options.body).request_id);
    throw new TypeError("offline");
  };
  await assert.rejects(plannerApi("scope-a").simulate("OUTFLOW", 100, "A", true));
  await assert.rejects(plannerApi("scope-b").simulate("OUTFLOW", 100, "A", true));
  await assert.rejects(plannerApi("scope-a").simulate("OUTFLOW", 200, "A", true));
  await assert.rejects(plannerApi("scope-a").simulate("OUTFLOW", 100, "A", true));
  assert.equal(new Set(ids.slice(0, 3)).size, 3); assert.equal(ids[0], ids[3]);
});

test("blocked tab storage still retains an unresolved request in memory", async () => {
  const descriptor = Object.getOwnPropertyDescriptor(globalThis, "sessionStorage");
  const ids = [];
  Object.defineProperty(globalThis, "sessionStorage", { configurable: true, get() { throw new Error("blocked"); } });
  try {
    globalThis.fetch = async (_url, options) => {
      ids.push(JSON.parse(options.body).request_id);
      if (ids.length === 1) throw new TypeError("offline");
      return success();
    };
    await assert.rejects(plannerApi("no-storage").simulate("INFLOW", 1000, "Thu"));
    await plannerApi("no-storage").simulate("INFLOW", 1000, "Thu");
    assert.equal(ids[0], ids[1]);
  } finally { Object.defineProperty(globalThis, "sessionStorage", descriptor); }
});
