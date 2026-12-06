const test = require("node:test");
const assert = require("node:assert/strict");
const { check } = require("../../src/actions_tracker/templates/static/data-refresh.js");

const old = { generated_at: "2026-12-06T12:00:00Z", data_version: "old", tables: {} };
const fresh = { generated_at: "2026-12-06T12:05:00Z", data_version: "new", tables: { Upcoming: [1] } };
const makeFetch = (manifest, data = fresh) => {
  const calls = [];
  return { calls, fetcher: async (url, options) => {
    calls.push(url);
    assert.equal(options.cache, "no-store");
    return { ok: true, json: async () => url === "data-version.json" ? manifest : data };
  } };
};

test("unchanged data checks only the small manifest", async () => {
  const mock = makeFetch({ site_version: "0123456789", data_version: "old", generated_at: old.generated_at });
  assert.equal(await check(mock.fetcher, old, "0123456789"), null);
  assert.deepEqual(mock.calls, ["data-version.json"]);
});

test("a newer timestamp with the same data does not download the snapshot", async () => {
  const mock = makeFetch({ site_version: "0123456789", data_version: "old", generated_at: fresh.generated_at });
  assert.deepEqual(await check(mock.fetcher, old, "0123456789"), { type: "timestamp", generatedAt: fresh.generated_at });
  assert.deepEqual(mock.calls, ["data-version.json"]);
});

test("changed data fetches the matching snapshot", async () => {
  const mock = makeFetch({ site_version: "0123456789", data_version: "new", generated_at: fresh.generated_at });
  assert.deepEqual(await check(mock.fetcher, old, "0123456789"), { type: "update", data: fresh });
  assert.deepEqual(mock.calls, ["data-version.json", "snapshot-data.json"]);
});

test("a changed site version triggers a reload before fetching data", async () => {
  const mock = makeFetch({ site_version: "9876543210", data_version: "new", generated_at: fresh.generated_at });
  assert.deepEqual(await check(mock.fetcher, old, "0123456789"), { type: "reload", siteVersion: "9876543210" });
  assert.deepEqual(mock.calls, ["data-version.json"]);
});

test("mixed builds, older snapshots, failed requests and malformed responses preserve current data", async () => {
  const manifest = { site_version: "0123456789", data_version: "new", generated_at: fresh.generated_at };
  assert.equal(await check(makeFetch(manifest, { ...fresh, data_version: "old" }).fetcher, old, "0123456789"), null);
  assert.equal(await check(makeFetch(manifest, { ...fresh, generated_at: old.generated_at }).fetcher, old, "0123456789"), null);
  assert.equal(await check(async () => ({ ok: false }), old, "0123456789"), null);
  assert.equal(await check(async () => { throw new Error("offline"); }, old, "0123456789"), null);
  assert.equal(await check(async () => ({ ok: true, json: async () => null }), old, "0123456789"), null);
});
