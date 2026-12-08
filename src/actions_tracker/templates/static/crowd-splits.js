// Each provider keeps its own sample, lines, time and metric definitions.
(function () {
  "use strict";
  const MARKETS = { spread: "Spread", total: "Total", ml: "Moneyline" };
  const METRICS = { tickets_pct: "Vé", money_pct: "Tiền", picks_pct: "Lượt chọn", coins_pct: "Fliff Coins" };
  const FIELDS = { book: ["tickets_pct", "money_pct"], community: ["picks_pct"], fliff: ["picks_pct", "coins_pct"] };
  const eastern = new Intl.DateTimeFormat("en-GB", {
    timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  });

  function node(tag, cls, text) {
    const item = document.createElement(tag);
    if (cls) item.className = cls;
    if (text != null) item.textContent = text;
    return item;
  }

  function valid(value) {
    return typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= 100;
  }

  function orderedSources(market, opts) {
    const entries = Object.entries(market.splits || {}).filter(([, q]) =>
      Array.isArray(q?.sides) && q.sides.length > 0 && q.sides.length <= 2 &&
      q.sides.every(side => typeof side?.label === "string" && side.label.trim()));
    const complete = entries.find(([, q]) => q.sides.length === 2 && q.sides[0].label !== q.sides[1].label);
    const labels = market.market === "total" ? ["Over", "Under"]
      : market.away_abbr && market.home_abbr ? [market.away_abbr, market.home_abbr]
      : complete ? complete[1].sides.map(side => side.label)
      : market.away_name && market.home_name ? [market.away_name, market.home_name] : [];
    // Catalog order stays stable between markets, including providers with no reading.
    const sources = new Map((opts.sourceCatalog || []).map(entry => [entry.id, { ...entry, metrics: [] }]));
    for (const [id, quote] of entries) {
      if (labels.length !== 2) continue;
      const sides = labels.map(label => quote.sides.find(side => side.label.toLowerCase() === label.toLowerCase()));
      if (sides.filter(Boolean).length !== quote.sides.length) continue;
      const family = id === "fliff" ? "fliff" : id === "covers" || quote.sample_type === "community" ? "community" : "book";
      const metrics = FIELDS[family].filter(metric => {
        const left = sides[0]?.[metric], right = sides[1]?.[metric];
        if (valid(left) && valid(right)) return Math.abs(left + right - 100) < 0.02;
        return (valid(left) && right == null) || (valid(right) && left == null);
      });
      if (!metrics.length) continue;
      const label = id === "circa" ? "Circa Sports (VSiN)"
        : quote.source_label || sources.get(id)?.label || opts.sourceNames.get(id) || id;
      sources.set(id, { id, label, quote, family, sides, metrics });
    }
    return { labels, sources: Array.from(sources.values()) };
  }

  function sourceTime(source, kickoff, opts) {
    const q = source.quote;
    const stamp = q.last_published_at || q.published_at ||
      (source.id === "draftkings" && (q.last_source_updated_at || q.source_updated_at)) ||
      q.last_captured_at || q.captured_at || q.source_updated_at;
    if (!Number.isFinite(Date.parse(stamp))) return null;
    const [date, clock] = eastern.format(new Date(stamp)).split(", ");
    const sameDay = Number.isFinite(Date.parse(kickoff)) && eastern.format(new Date(kickoff)).startsWith(date + ",");
    const time = node("time", "crowd-time", sameDay && clock ? clock + " ET" : opts.splitTime(stamp));
    time.dateTime = stamp;
    return time;
  }

  function sourceHeader(source, market, opts) {
    const q = source.quote, details = node("details", "crowd-source-details");
    const header = node("summary", "crowd-source-header");
    header.append(node("span", "crowd-source-name", source.label));
    const lines = source.sides.map(side => {
      const line = side?.line;
      if (!Number.isFinite(line) || market.market === "ml") return "";
      return (market.market === "spread" && line > 0 ? "+" : "") + opts.numberFormat(2, 0).format(line);
    });
    if (lines.some(Boolean)) {
      const text = lines[0] === lines[1] ? lines[0] : lines.map(line => line || "–").join(" / ");
      header.append(node("small", "crowd-line", text));
    }
    const time = sourceTime(source, market.start_time, opts);
    if (time) header.append(time);
    const observed = opts.splitObservedAt(opts.sourceNames.has(source.id) ? source.id : "public_split", q);
    const meta = node("div", "crowd-source-meta");
    const parts = [q.provider && q.provider !== source.label ? q.provider : "", observed];
    if (source.family === "community") {
      parts.push(opts.tr("% lượt chọn của thành viên"));
      for (const side of source.sides) {
        if (Number.isInteger(side?.pick_count)) {
          parts.push(opts.tr(side.label) + " · " + opts.tr("Số lượt chọn") + " " + opts.numberFormat(0, 0).format(side.pick_count));
        }
      }
    }
    const derived = source.sides.some(side => side?.tickets_derived || side?.money_derived);
    const note = opts.tr("* Tính bằng 100% trừ tỷ lệ phía được công bố.");
    if (derived && !observed.includes(note)) parts.push(note);
    meta.append(node("span", "", parts.filter(Boolean).join(" · ")));
    if (typeof q.source_url === "string" && q.source_url.startsWith("https://")) {
      const link = node("a", "crowd-source-link", opts.tr("Nguồn"));
      link.href = q.source_url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      meta.append(link);
    }
    details.append(header, meta);
    return details;
  }

  function metricRow(metric, sides, opts) {
    const values = sides.map(side => side?.[metric]);
    const row = node("div", "crowd-metric-row");
    row.setAttribute("data-metric", metric);
    row.append(node("span", "crowd-metric-label", opts.tr(METRICS[metric])));
    const bar = node("div", "crowd-bar");
    const track = node("div", values.every(valid) ? "crowd-bar-track" : "crowd-bar-track crowd-partial");
    track.setAttribute("aria-hidden", "true");
    const displayed = [];
    for (const [index, value] of values.entries()) {
      const side = sides[index], suffix = index === 0 ? "a" : "b";
      const fill = node("span", "crowd-bar-" + suffix);
      fill.style.width = (valid(value) ? value : 0) + "%";
      if (index === 1) fill.style.marginInlineStart = "auto";
      track.append(fill);
      const derived = (metric === "tickets_pct" && side?.tickets_derived) || (metric === "money_pct" && side?.money_derived);
      const text = valid(value) ? opts.splitPct(value) + (derived ? "*" : "") : "–";
      const label = node("span", "crowd-bar-value crowd-side-" + suffix, text);
      if (!valid(value)) label.setAttribute("aria-label", opts.tr("Chưa công bố"));
      displayed.push(label);
    }
    track.append(node("i", "crowd-midline"));
    bar.append(displayed[0], track, displayed[1]);
    row.append(bar);
    return row;
  }

  function sourceGroup(source, market, opts) {
    const group = node("section", "crowd-source-group" + (source.metrics.length ? "" : " crowd-pending"));
    group.setAttribute("data-source", source.id);
    if (!source.metrics.length) {
      const tracked = (source.markets || []).filter(key => Object.hasOwn(MARKETS, key));
      const status = tracked.length && !tracked.includes(market.market)
        ? opts.tr("Theo dõi: {markets}", { markets: tracked.map(key => opts.tr(MARKETS[key])).join(" / ") })
        : opts.tr("Chưa có dữ liệu");
      group.append(node("span", "crowd-source-name", source.id === "circa" ? "Circa Sports (VSiN)" : source.label),
        node("small", "crowd-empty", status));
      return group;
    }
    group.append(sourceHeader(source, market, opts));
    for (const metric of source.metrics) group.append(metricRow(metric, source.sides, opts));
    return group;
  }

  function render(host, markets, opts) {
    const available = new Map();
    for (const market of markets || []) {
      if (!Object.hasOwn(MARKETS, market.market)) continue;
      const parsed = orderedSources(market, opts);
      if (parsed.sources.length) available.set(market.market, { market, ...parsed });
    }
    if (!available.size) {
      host.replaceChildren(node("p", "crowd-empty", opts.tr("Chưa có dữ liệu")));
      return;
    }
    const selection = opts.selection;
    const { market, labels, sources } = available.get(selection.market) || available.get("spread") || available.values().next().value;
    selection.market = market.market;
    const root = node("div", "crowd-splits");
    const switches = node("div", "crowd-market-switch");
    switches.setAttribute("role", "group");
    switches.setAttribute("aria-label", opts.tr("Loại kèo"));
    for (const [key, text] of Object.entries(MARKETS)) {
      if (!available.has(key)) continue;
      const button = node("button", "crowd-tab", opts.tr(text));
      button.type = "button";
      button.setAttribute("data-market", key);
      button.setAttribute("aria-pressed", String(key === selection.market));
      button.addEventListener("click", () => {
        if (key === selection.market) return;
        const focused = document.activeElement === button;
        selection.market = key;
        render(host, markets, opts);
        if (focused) host.querySelector('button[data-market="' + key + '"]')?.focus({ preventScroll: true });
      });
      switches.append(button);
    }
    const figure = node("figure", "crowd-chart");
    figure.setAttribute("aria-label", opts.tr("Tỷ lệ công chúng") + " · " + opts.tr(MARKETS[market.market]));
    if (labels.length === 2 && sources.some(source => source.metrics.length)) {
      const caption = node("figcaption", "crowd-caption crowd-side-key");
      const mid = node("span", "crowd-key-mid", "50%");
      mid.title = opts.tr("Vạch giữa 50%");
      caption.append(node("span", "crowd-side-a", opts.tr(labels[0])), mid, node("span", "crowd-side-b", opts.tr(labels[1])));
      figure.append(caption);
    }
    const rows = node("div", "crowd-chart-rows");
    for (const source of sources) rows.append(sourceGroup(source, market, opts));
    figure.append(rows);
    root.append(switches, figure);
    host.replaceChildren(root);
  }

  window.CrowdSplits = { render };
})();
