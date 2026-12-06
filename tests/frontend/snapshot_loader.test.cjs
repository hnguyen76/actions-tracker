const { test } = require('node:test');
const assert = require('node:assert/strict');
const { create } = require('../../src/actions_tracker/templates/static/snapshot-loader.js');

test('shares an in-flight archive request, caches its result, and loads a new version', async () => {
  const calls = [];
  const load = create(async url => {
    calls.push(url);
    return { ok: true, json: async () => [{ url }] };
  });
  const a = 'pregame-snapshots-aaaaaaaaaaaaaaaaaaaa.json';
  const b = 'pregame-snapshots-bbbbbbbbbbbbbbbbbbbb.json';
  const [first, shared] = await Promise.all([load.load(a), load.load(a)]);
  assert.deepEqual(first, shared);
  assert.equal(calls.length, 1);
  assert.deepEqual(await load.load(a), first);
  assert.equal(calls.length, 1);
  assert.deepEqual(await load.load(b), [{ url: b }]);
  assert.equal(calls.length, 2);
});

test('failed or malformed requests can be retried; unsafe URLs are refused', async () => {
  let attempts = 0;
  const load = create(async () => {
    attempts++;
    if (attempts === 1) return { ok: false };
    if (attempts === 2) return { ok: true, json: async () => ({}) };
    return { ok: true, json: async () => [] };
  });
  const url = 'pregame-snapshots-aaaaaaaaaaaaaaaaaaaa.json';
  await assert.rejects(load.load(url));
  await assert.rejects(load.load(url));
  assert.deepEqual(await load.load(url), []);
  await assert.rejects(load.load('https://example.com/secret'));
  assert.equal(attempts, 3);
});

test('checks for a newer deployment after a missing archive and retries its new URL', async () => {
  let current = 'pregame-snapshots-aaaaaaaaaaaaaaaaaaaa.json';
  const latest = 'pregame-snapshots-bbbbbbbbbbbbbbbbbbbb.json';
  const requests = [];
  const loader = create(async url => {
    requests.push(url);
    return url === latest ? { ok: true, json: async () => [{ id: 1 }] } : { ok: false };
  });
  const result = await loader.loadLatest(() => current, async () => { current = latest; });
  assert.deepEqual(result, { url: latest, rows: [{ id: 1 }] });
  assert.deepEqual(requests, ['pregame-snapshots-aaaaaaaaaaaaaaaaaaaa.json', latest]);
});

test('does not repeatedly request an unavailable unchanged archive', async () => {
  let calls = 0, checks = 0;
  const loader = create(async () => { calls++; return { ok: false }; });
  const url = 'pregame-snapshots-aaaaaaaaaaaaaaaaaaaa.json';
  await assert.rejects(loader.loadLatest(() => url, async () => { checks++; }));
  assert.equal(calls, 1);
  assert.equal(checks, 1);
});
