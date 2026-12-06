(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.ActionsSnapshotLoader = factory();
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";
  function create(fetcher) {
    const cache = new Map(), pending = new Map();
    const api = {
      async load(url) {
        if (!/^pregame-snapshots-[0-9a-f]{20}\.json$/.test(url || "")) throw new Error("Invalid snapshot asset");
        if (cache.has(url)) return cache.get(url);
        if (!pending.has(url)) {
          const request = Promise.resolve().then(() => fetcher(url)).then((res) => {
            if (!res.ok) throw new Error("Snapshot asset unavailable");
            return res.json();
          }).then((rows) => {
            if (!Array.isArray(rows)) throw new Error("Invalid snapshot asset");
            cache.clear(); cache.set(url, rows);
            return rows;
          }).finally(() => pending.delete(url));
          pending.set(url, request);
        }
        return pending.get(url);
      },
    };
    // A new deployment may have removed the old immutable asset while this page was open.
    // Consult the version manifest once, then retry only if it points to a different asset.
    api.loadLatest = async (getUrl, refresh) => {
      const original = getUrl();
      try { return { url: original, rows: await api.load(original) }; }
      catch (error) {
        await refresh();
        const next = getUrl();
        if (!next || next === original) throw error;
        return { url: next, rows: await api.load(next) };
      }
    };
    return api;
  }
  return { create };
});
