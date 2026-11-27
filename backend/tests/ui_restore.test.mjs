import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { runInNewContext } from 'node:vm';

const html = readFileSync(new URL('../app/static/test-ui.html', import.meta.url), 'utf8');
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
const draftKey = 'piggy-core-draft:session-a';
const draft = {session_id: 'session-a', plan_id: 'plan-v1', plan_version: 1, total_vnd: 100_000};
const plan = {
  plan_id: 'plan-v1', version: 1, status: 'DRAFT', progress_ratio: null,
  simulation: {
    safe_surplus_vnd: 200_000, budget_vnd: 100_000,
    feasibility: {status: 'FEASIBLE', options: []}, allocations_by_product: [],
  },
};

function element() {
  return {
    dataset: {}, children: [], max: 0,
    append(...nodes) { this.children.push(...nodes); },
    addEventListener() {},
    getContext() { return {clearRect() {}}; },
  };
}

async function reload(activePlan, storedDraft = draft, fail = false) {
  const nodes = new Map();
  const document = {
    getElementById(id) {
      if (!nodes.has(id)) nodes.set(id, element());
      return nodes.get(id);
    },
    createElement: element,
  };
  const confirm = document.getElementById('confirm');
  confirm.disabled = /<button id="confirm" disabled\b/.test(html);
  const storage = new Map([['piggy-core-session', 'session-a'], [draftKey, JSON.stringify(storedDraft)]]);
  runInNewContext(script, {
    document,
    crypto: {randomUUID: () => 'default-goal'},
    localStorage: {
      getItem: key => storage.get(key) ?? null,
      setItem: (key, value) => storage.set(key, value),
      removeItem: key => storage.delete(key),
    },
    async fetch(url) {
      assert.equal(url, '/api/v1/planner/sessions/session-a/state');
      if (fail) throw new Error('Connection lost');
      return {ok: true, json: async () => ({active_plan: activePlan, wallet_balance_vnd: 0, buckets: []})};
    },
  });
  assert.equal(confirm.disabled, true);
  await new Promise(resolve => setImmediate(resolve));
  return {confirm, storage, info: document.getElementById('draftInfo').textContent};
}

test('restores a pending draft only when it matches the active plan', async () => {
  const {confirm, storage, info} = await reload(plan);
  assert.equal(confirm.disabled, false);
  assert.equal(storage.has(draftKey), true);
  assert.match(info, /Phiếu chờ xác nhận/);
});

test('clears executed, missing and superseded drafts after reloading', async () => {
  for (const active of [{...plan, status: 'EXECUTED'}, {...plan, version: 2}, {...plan, plan_id: 'different'}, null]) {
    const {confirm, storage, info} = await reload(active);
    assert.equal(confirm.disabled, true);
    assert.equal(storage.has(draftKey), false);
    assert.equal(info, '');
  }
  const foreign = await reload(plan, {...draft, session_id: 'other-session'});
  assert.equal(foreign.confirm.disabled, true);
  assert.equal(foreign.storage.has(draftKey), false);
});

test('keeps confirmation disabled until the server can verify a saved draft', async () => {
  const {confirm, storage} = await reload(plan, draft, true);
  assert.equal(confirm.disabled, true);
  assert.equal(storage.has(draftKey), true);
});
