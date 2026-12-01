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
    addEventListener(event, fn) { this[event] = fn; },
    querySelector(selector) {
      const field = selector.split('"')[1];
      return this.children.find(node => node.dataset.field === field);
    },
    getContext() { return {clearRect() {}}; },
  };
}

async function reload(activePlan, storedDraft = draft, fail = false, onRequest) {
  const nodes = new Map();
  const document = {
    getElementById(id) {
      if (!nodes.has(id)) nodes.set(id, element());
      return nodes.get(id);
    },
    createElement: element,
    querySelectorAll() { return []; },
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
    async fetch(url, options) {
      if (!url.endsWith('/state') && onRequest) return onRequest(url, options);
      assert.equal(url, '/api/v1/planner/sessions/session-a/state');
      if (fail) throw new Error('Connection lost');
      return {ok: true, json: async () => ({active_plan: activePlan, wallet_balance_vnd: 0, buckets: []})};
    },
  });
  assert.equal(confirm.disabled, true);
  await new Promise(resolve => setImmediate(resolve));
  return {confirm, storage, document, info: document.getElementById('draftInfo').textContent};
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

test('sends zero budget to both roadmap and optimizer', async () => {
  const requests = [];
  const {document} = await reload(null, null, false, (url, options) => {
    requests.push([url, JSON.parse(options.body)]);
    return {ok: false, json: async () => ({detail: 'request recorded'})};
  });
  document.getElementById('budget').value = '0';
  await document.getElementById('roadmapBtn').click();
  await document.getElementById('optimizeBtn').click();
  assert.equal(requests.length, 2);
  assert.match(requests[0][0], /\/plan\/roadmap$/);
  assert.equal(requests[0][1].monthly_budget_vnd, 0);
  assert.match(requests[1][0], /\/plan\/optimize$/);
  assert.equal(requests[1][1].monthly_budget_override_vnd, 0);
});

test('revokes consent during manual mode and displays request failures', async () => {
  let requests = 0;
  const {document, storage} = await reload(null, null, false, (url, options) => {
    assert.match(url, /\/cashflow\/consent$/);
    assert.equal(options.method, 'DELETE');
    requests += 1;
    return {ok: false, json: async () => ({detail: 'Không thể thu hồi quyền'})};
  });
  document.getElementById('manual').checked = true;
  const consent = document.getElementById('consent');
  consent.checked = false;
  await consent.change();
  assert.equal(requests, 1);
  assert.equal(storage.get('piggy-core-consent:session-a'), 'false');
  assert.equal(document.getElementById('message').textContent, 'Không thể thu hồi quyền');
  assert.equal(document.getElementById('message').className, 'notice error');
});
