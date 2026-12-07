// Display only percentages actually supplied by each source. Community picks and
// Fliff Coins have their own controls and are never combined with tickets or handle.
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

  function sourcesFor(market, names) {
    const entries = Object.entries(market.splits || {}).filter(([, quote]) =>
      Array.isArray(quote?.sides) && quote.sides.length === 2 &&
      quote.sides.every(side => typeof side?.label === "string" && side.label.trim()));
    // The tracker emits away/home in that order for spread. Normalize each provider
    // against the team's labels even if the provider sent its rows in reverse.
    const labels = market.market === "total" ? ["Over", "Under"]
      : market.away_abbr && market.home_abbr ? [market.away_abbr, market.home_abbr]
      : entries[0]?.[1].sides.map(side => side.label) || [];
    const sources = [];
    for (const [id, quote] of entries) {
      const sides = labels.map(label => quote.sides.find(side => side.label.toLowerCase() === label.toLowerCase()));
      if (sides.length !== 2 || sides.includes(undefined) || sides[0] === sides[1]) continue;
      const family = id === "fliff" ? "fliff" : quote.sample_type === "community" ? "community" : "book";
      sources.push({ id, quote, family, label: quote.source_label || names.get(id) || id, sides });
    }
    return { labels, sources };
  }

  function chartable(source, metric) {
    if (!FIELDS[source.family].includes(metric)) return false;
    const [left, right] = source.sides.map(side => side[metric]);
    return valid(left) && valid(right) && Math.abs(left + right - 100) < 0.02;
  }

  function valueText(side, metric, opts) {
    if (!valid(side[metric])) return "–";
    const derived = (metric === "tickets_pct" && side.tickets_derived) || (metric === "money_pct" && side.money_derived);
    return opts.splitPct(side[metric]) + (derived ? "*" : "");
  }

  function lineText(market, line, opts) {
    if (line == null || !Number.isFinite(line)) return "";
    return (market === "spread" && line > 0 ? "+" : "") + opts.numberFormat(2, 0).format(line);
  }

  function switches(attribute, options, selected, enabled, label, opts, onSelect) {
    const group = node("div", "crowd-" + attribute + "-switch");
    group.setAttribute("role", "group");
    group.setAttribute("aria-label", opts.tr(label));
    for (const [key, text] of Object.entries(options)) {
      const button = node("button", "crowd-tab", opts.tr(text));
      button.type = "button";
      button.setAttribute("data-" + attribute, key);
      button.setAttribute("aria-pressed", String(key === selected));
      button.disabled = !enabled.has(key);
      button.addEventListener("click", () => {
        if (key !== selected && !button.disabled) onSelect(key, document.activeElement === button);
      });
      group.append(button);
    }
    return group;
  }

  function chart(market, labels, sources, metric, opts) {
    const figure = node("figure", "crowd-chart");
    figure.setAttribute("aria-label", opts.tr(MARKETS[market]) + " · " + opts.tr(METRICS[metric]));
    const caption = node("figcaption", "crowd-caption crowd-side-key");
    const mid = node("span", "crowd-key-mid", "50%");
    mid.title = opts.tr("Vạch giữa 50%");
    caption.append(node("span", "crowd-side-a", opts.tr(labels[0])), mid, node("span", "crowd-side-b", opts.tr(labels[1])));
    figure.append(caption);
    const rows = node("div", "crowd-chart-rows");
    for (const source of sources) {
      if (!chartable(source, metric)) continue;
      const row = node("div", "crowd-chart-row");
      row.setAttribute("data-source", source.id);
      const label = node("div", "crowd-source");
      label.append(node("span", "crowd-source-name", source.label));
      const lines = [...new Set(source.sides.map(side => lineText(market, side.line, opts)).filter(Boolean))];
      if (lines.length) label.append(node("small", "crowd-line", lines.join(" / ")));
      const bar = node("div", "crowd-bar");
      const track = node("div", "crowd-bar-track");
      track.setAttribute("aria-hidden", "true");
      const [left, right] = source.sides;
      const first = node("span", "crowd-bar-a"), second = node("span", "crowd-bar-b");
      first.style.flexGrow = left[metric];
      second.style.flexGrow = right[metric];
      track.append(first, second, node("i", "crowd-midline"));
      bar.append(node("span", "crowd-bar-value crowd-side-a", valueText(left, metric, opts)), track,
        node("span", "crowd-bar-value crowd-side-b", valueText(right, metric, opts)));
      row.append(label, bar);
      rows.append(row);
    }
    if (!sources.some(source => chartable(source, metric))) {
      rows.append(node("p", "crowd-empty", opts.tr("Chưa có tỷ lệ cho chỉ số này")));
    }
    figure.append(rows);
    return figure;
  }

  function sourceTime(source, kickoff, opts) {
    const q = source.quote;
    const stamp = q.last_published_at || q.published_at ||
      (source.id === "draftkings" && (q.last_source_updated_at || q.source_updated_at)) ||
      q.last_captured_at || q.captured_at || q.source_updated_at;
    if (!Number.isFinite(Date.parse(stamp))) return null;
    const full = opts.splitObservedAt(opts.sourceNames.has(source.id) ? source.id : "public_split", q);
    const [date, clock] = eastern.format(new Date(stamp)).split(", ");
    const sameDay = Number.isFinite(Date.parse(kickoff)) && eastern.format(new Date(kickoff)).startsWith(date + ",");
    const time = node("time", "crowd-time", sameDay && clock ? clock + " ET" : opts.splitTime(stamp));
    time.dateTime = stamp;
    if (!full) return time;
    const details = node("details", "crowd-timestamp");
    const summary = node("summary");
    summary.append(time);
    details.append(summary, node("small", "crowd-time-info", full));
    return details;
  }

  function table(market, labels, sources, opts) {
    const wrap = node("div", "crowd-table-wrap");
    const grid = node("table", "crowd-table");
    grid.append(node("caption", "crowd-heading", opts.tr("Bảng so sánh nguồn")));
    const head = node("thead"), heading = node("tr");
    for (const text of ["Nguồn", ...labels]) {
      const th = node("th", "", opts.tr(text));
      th.setAttribute("scope", "col");
      heading.append(th);
    }
    head.append(heading);
    const body = node("tbody");
    for (const source of sources) {
      const q = source.quote, row = node("tr");
      row.setAttribute("data-source", source.id);
      const name = node("th", "crowd-source");
      name.setAttribute("scope", "row");
      const link = typeof q.source_url === "string" && q.source_url.startsWith("https://");
      const tag = node(link ? "a" : "span", "crowd-source-name", source.label);
      if (link) {
        tag.href = q.source_url;
        tag.target = "_blank";
        tag.rel = "noopener noreferrer";
      }
      name.append(tag);
      if (q.provider && q.provider !== source.label) name.append(node("small", "crowd-provider", q.provider));
      if (q.source_type === "article") name.append(node("small", "crowd-provider", opts.tr("Số liệu trong bài viết")));
      const units = source.family === "fliff" ? "Picks / Coins" : source.family === "community" ? "% lượt chọn của thành viên" : "Vé / tiền";
      name.append(node("small", "crowd-unit", opts.tr(units)));
      const time = sourceTime(source, market.start_time, opts);
      if (time) name.append(time);
      row.append(name);
      const fields = FIELDS[source.family];
      for (const side of source.sides) {
        const cell = node("td", "crowd-side-cell");
        const values = node("span", "crowd-cell-value", fields.map(key => valueText(side, key, opts)).join(" / "));
        if (fields.some(key => !valid(side[key]))) {
          values.title = opts.tr("Chưa công bố");
          values.setAttribute("aria-label", fields.map(key => valid(side[key]) ? valueText(side, key, opts) : values.title).join(" / "));
        }
        cell.append(values);
        const line = lineText(market.market, side.line, opts);
        if (line) cell.append(node("small", "crowd-line", line));
        if (source.family === "community" && Number.isInteger(side.pick_count)) {
          const count = node("small", "crowd-pick-count", opts.numberFormat(0, 0).format(side.pick_count));
          count.title = opts.tr("Số lượt chọn");
          count.setAttribute("aria-label", count.title + " " + count.textContent);
          cell.append(count);
        }
        row.append(cell);
      }
      body.append(row);
    }
    grid.append(head, body);
    wrap.append(grid);
    return wrap;
  }

  function render(host, markets, opts) {
    const available = new Map();
    for (const market of markets || []) {
      if (!Object.hasOwn(MARKETS, market.market)) continue;
      const parsed = sourcesFor(market, opts.sourceNames);
      if (parsed.sources.length) available.set(market.market, { market, ...parsed });
    }
    if (!available.size) {
      host.replaceChildren(node("p", "crowd-empty", opts.tr("Chưa có dữ liệu")));
      return;
    }
    const selection = opts.selection;
    const { market, labels, sources } = available.get(selection.market) || available.get("spread") || available.values().next().value;
    const possible = new Set(Object.keys(METRICS).filter(key => sources.some(source => chartable(source, key))));
    selection.market = market.market;
    if (!possible.has(selection.metric)) selection.metric = possible.values().next().value || "tickets_pct";

    const root = node("div", "crowd-splits");
    function select(attribute, value, focus) {
      selection[attribute] = value;
      render(host, markets, opts);
      if (focus) host.querySelector('button[data-' + attribute + '="' + value + '"]')?.focus({ preventScroll: true });
    }
    const choices = Object.fromEntries(Object.entries(MARKETS).filter(([key]) => available.has(key)));
    root.append(switches("market", choices, selection.market, available, "Loại kèo", opts,
      (value, focus) => select("market", value, focus)));
    root.append(switches("metric", METRICS, selection.metric, possible, "Chỉ số", opts,
      (value, focus) => select("metric", value, focus)));
    root.append(chart(market.market, labels, sources, selection.metric, opts), table(market, labels, sources, opts));
    if (sources.some(source => source.sides.some(side => side.tickets_derived || side.money_derived))) {
      root.append(node("p", "crowd-footnote", opts.tr("* Tính bằng 100% trừ tỷ lệ phía được công bố.")));
    }
    if (sources.some(source => source.id === "covers")) {
      root.append(node("p", "crowd-footnote", opts.tr("Lượt chọn cộng dồn qua các lần đổi line.")));
    }
    host.replaceChildren(root);
  }

  window.CrowdSplits = { render };
})();
