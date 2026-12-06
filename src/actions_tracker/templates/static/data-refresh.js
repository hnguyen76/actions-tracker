(function (root) {
  "use strict";

  // A small, uncached manifest lets an open page detect changes without repeatedly
  // transferring and parsing the entire dashboard. Never replace good data on errors.
  async function check(fetcher, current, siteVersion) {
    try {
      const response = await fetcher("data-version.json", { cache: "no-store" });
      if (!response.ok) return null;
      const version = await response.json();
      if (!version || typeof version !== "object") return null;
      if (/^[0-9a-f]{10}$/.test(version.site_version || "") &&
          /^[0-9a-f]{10}$/.test(siteVersion || "") && version.site_version !== siteVersion) {
        return { type: "reload", siteVersion: version.site_version };
      }
      if (!version.data_version || !version.generated_at) return null;
      if (version.data_version === current.data_version) {
        return Date.parse(version.generated_at) > Date.parse(current.generated_at)
          ? { type: "timestamp", generatedAt: version.generated_at } : null;
      }
      const snapshot = await fetcher("snapshot-data.json", { cache: "no-store" });
      if (!snapshot.ok) return null;
      const data = await snapshot.json();
      // During a deployment the manifest and snapshot might be from different builds.
      if (!data || data.data_version !== version.data_version || !data.tables) return null;
      if (Date.parse(data.generated_at) <= Date.parse(current.generated_at)) return null;
      return { type: "update", data };
    } catch (_) { return null; }
  }

  const api = Object.freeze({ check });
  if (typeof module === "object" && module.exports) module.exports = api;
  root.ActionsDataRefresh = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
