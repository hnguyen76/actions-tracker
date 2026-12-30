// Each provider keeps its own sample, lines, time and metric definitions.
(function () {
  "use strict";
  const MARKETS = { spread: "Spread", total: "Total", ml: "Moneyline" };
  const METRICS = { tickets_pct: "Vé", money_pct: "Tiền", picks_pct: "Lượt chọn", coins_pct: "Fliff Coins",
    price_pct: "Xác suất" };
  const FIELDS = { book: ["tickets_pct", "money_pct"], community: ["picks_pct"], fliff: ["picks_pct", "coins_pct"],
    exchange: ["price_pct"] };
  const EXCHANGES = new Set(["kalshi", "polymarket"]);
  const dollars = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", notation: "compact",
    maximumSignificantDigits: 3 });
  const eastern = new Intl.DateTimeFormat("en-GB", {
    timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  });

  let activeDrag = null;
  function releaseHistoryDrag() {
    if (!activeDrag) return;
    const { release } = activeDrag;
    activeDrag = null;
    release();
  }
  document.addEventListener("visibilitychange", releaseHistoryDrag);
  for (const name of ["blur", "pagehide", "pageshow", "pointerup", "pointercancel"]) {
    window.addEventListener(name, releaseHistoryDrag);
  }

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
      const family = id === "fliff" ? "fliff" : EXCHANGES.has(id) ? "exchange"
        : id === "covers" || quote.sample_type === "community" ? "community" : "book";
      const metrics = FIELDS[family].filter(metric => {
        const left = sides[0]?.[metric], right = sides[1]?.[metric];
        if (valid(left) && valid(right)) return Math.abs(left + right - 100) < 0.02;
        return (valid(left) && right == null) || (valid(right) && left == null);
      });
      if (!metrics.length) continue;
      const label = id === "circa" ? "Circa Sports (VSiN)"
        : quote.source_label || sources.get(id)?.label || opts.sourceNames.get(id) || id;
      const excluded = excludedFromAverage(id, market);
      sources.set(id, { id, label, quote, family, sides, metrics, excluded });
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
      if (market.market === "ml") {
        const odds = side?.odds;
        return Number.isFinite(odds) ? (odds > 0 ? "+" : "") + opts.numberFormat(0, 0).format(odds) : "";
      }
      if (!Number.isFinite(line)) return "";
      return (market.market === "spread" && line > 0 ? "+" : "") + opts.numberFormat(2, 0).format(line);
    });
    if (lines.some(Boolean)) {
      const text = lines[0] === lines[1] ? lines[0] : lines.map(line => line || "–").join(" / ");
      header.append(node("small", "crowd-line", text));
    }
    if (source.family === "exchange" && Number.isFinite(q.volume_usd) && q.volume_usd > 0) {
      header.append(node("small", "crowd-volume", dollars.format(q.volume_usd)));
    }
    const time = sourceTime(source, market.start_time, opts);
    if (time) header.append(time);
    if (source.excluded) header.append(node("small", "crowd-flag",
      "⚠️ " + opts.tr("Đang kiểm tra Over/Under · Không tính vào trung bình")));
    const observed = opts.splitObservedAt(opts.sourceNames.has(source.id) ? source.id : "public_split", q);
    const meta = node("div", "crowd-source-meta");
    const parts = [q.provider && q.provider !== source.label ? q.provider : "", observed];
    if (source.family === "exchange") parts.push(opts.tr("Giá thị trường = xác suất thắng; số $ là tổng tiền giao dịch kèo thắng"));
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

  function metricRow(metric, sides, opts, bars, id, trend) {
    const values = sides.map(side => side?.[metric]);
    const row = node("div", "crowd-metric-row");
    row.setAttribute("data-metric", metric);
    const label = node("span", "crowd-metric-label", opts.tr(METRICS[metric]));
    if (trend) label.append(" ", trend);
    row.append(label);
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
      bars.set(id + " " + metric + " " + suffix, fill);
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

  function sourceGroup(source, market, opts, bars) {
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
    for (const metric of source.metrics) group.append(metricRow(metric, source.sides, opts, bars, source.id));
    return group;
  }

  // Side A's share in one sportsbook reading, or null.
  function shareA(sides, metric) {
    const [left, right] = sides.map(side => side?.[metric]);
    return valid(left) ? left : valid(right) ? 100 - right : null;
  }

  function excludedFromAverage(id, market) {
    return id === "fox" && market.market === "total";
  }

  function contributes(source) {
    return !source.excluded && source.family === "book" && source.metrics.length;
  }

  // Side A's average tickets and money share over every sportsbook at each recorded hour (latest reading so far).
  function summarySeries(market, opts) {
    const history = market.timeline?.history;
    if (!history) return null;
    const times = [...new Set(Object.entries(history)
      .filter(([id]) => !excludedFromAverage(id, market))
      .flatMap(([, series]) => series.map(point => point[0])))].sort();
    const points = [];
    for (const time of times) {
      const splits = {};
      for (const [id, series] of Object.entries(history)) {
        const point = series.filter(([at]) => at <= time).at(-1);
        if (point) splits[id] = point[1];
      }
      const books = orderedSources({ ...market, splits }, opts).sources
        .filter(contributes);
      const share = {};
      for (const metric of FIELDS.book) {
        const values = books.map(source => shareA(source.sides, metric)).filter(value => value != null);
        share[metric] = values.length >= 2 ? values.reduce((sum, value) => sum + value, 0) / values.length : null;
      }
      // the books' median spread (side A) or total at that hour, to mark the hours the line moved
      const lines = market.market === "ml" ? [] : books.map(source => source.sides[0]?.line)
        .filter(Number.isFinite).sort((x, y) => x - y);
      const line = lines.length ? (lines[(lines.length - 1) >> 1] + lines[lines.length >> 1]) / 2 : null;
      points.push({ time, ...share, line });
    }
    return points.filter(point => FIELDS.book.some(metric => point[metric] != null)).length >= 2 ? points : null;
  }

  // One strip per metric: a column per hour, above the 50% line toward side A, below toward side B.
  function summaryStrip(series, metric, labels, opts, at, market = "spread") {
    const shown = series.filter(point => point[metric] != null);
    if (shown.length < 2) return null;
    const row = node("div", "crowd-metric-row crowd-spark-row");
    row.setAttribute("data-metric", metric);
    row.title = opts.tr("Σ theo giờ");
    row.append(node("span", "crowd-metric-label", opts.tr(METRICS[metric]) + " ⏱"));
    const bar = node("div", "crowd-bar");
    const strip = node("div", "crowd-spark");
    // The largest lean of the game fills half the strip (at least 10 points, so noise stays small).
    const reach = Math.max(10, ...shown.map(point => Math.abs(point[metric] - 50)));
    const current = at ? shown.filter(point => point.time <= at).at(-1)?.time : shown.at(-1).time;
    const pct = value => opts.splitPct(Math.round(value));
    strip.setAttribute("role", "img");
    strip.setAttribute("aria-label", opts.tr("Σ theo giờ") + " · " + opts.tr(labels[0]) + " " +
      pct(shown[0][metric]) + " → " + pct(shown.at(-1)[metric]));
    const lineText = value => (market === "spread" && value > 0 ? "+" : "") + opts.numberFormat(1, 0).format(value);
    let before = null;
    for (const point of shown) {
      const share = point[metric], side = share >= 50 ? "a" : "b";
      // the hour the market's spread or total moved: green border when the number went up, red when it went down
      const moved = Number.isFinite(before) && Number.isFinite(point.line) && point.line !== before
        ? (point.line > before ? " crowd-spark-up" : " crowd-spark-down") : "";
      const column = node("span", "crowd-spark-col" + (point.time === current ? " crowd-spark-now" : "") + moved);
      const fill = node("i", "crowd-spark-" + side);
      fill.style.height = Math.max(2, Math.round(Math.abs(share - 50) / reach * 48)) + "%";
      column.append(fill);
      column.title = opts.splitTime(point.time) + " · " + opts.tr(labels[0]) + " " + pct(share) + " · " +
        opts.tr(labels[1]) + " " + pct(100 - share) +
        (moved ? " · " + opts.tr(market === "total" ? "Total" : "Spread") + " " + lineText(before) + " → " + lineText(point.line) : "");
      if (moved) column.setAttribute("data-line-move", lineText(before) + "→" + lineText(point.line));
      if (Number.isFinite(point.line)) before = point.line;
      strip.append(column);
    }
    strip.append(node("i", "crowd-spark-mid"));
    bar.append(node("span", "crowd-bar-value crowd-side-a"), strip, node("span", "crowd-bar-value crowd-side-b"));
    row.append(bar);
    return row;
  }

  // One row on top: the average of every sportsbook's tickets and money, with the move since the first reading.
  function summaryGroup(sources, baseline, labels, opts, bars, series) {
    const books = sources.filter(contributes);
    const rows = [];
    for (const metric of FIELDS.book) {
      const now = [], moves = [];
      for (const source of books) {
        const value = shareA(source.sides, metric);
        if (value == null) continue;
        now.push(value);
        const first = baseline.sides.get(source.id);
        const before = first ? shareA(first, metric) : null;
        if (before != null) moves.push(value - before);
      }
      if (now.length < 2) continue;
      const share = Math.round(now.reduce((sum, value) => sum + value, 0) / now.length);
      const move = moves.length ? moves.reduce((sum, value) => sum + value, 0) / moves.length : null;
      rows.push({ metric, share, move, count: now.length });
    }
    if (!rows.length) return null;
    const group = node("section", "crowd-source-group crowd-summary");
    group.setAttribute("data-source", "all");
    const head = node("div", "crowd-source-details crowd-summary-head");
    head.append(node("span", "crowd-source-name", "Σ " + opts.tr(sources.some(s => s.excluded) ? "Trung bình trừ FOX" : "Tất cả nguồn")),
      node("small", "crowd-line", opts.tr("{n} nguồn", { n: Math.max(...rows.map(row => row.count)) })));
    group.append(head);
    for (const { metric, share, move } of rows) {
      const sides = [{ [metric]: share }, { [metric]: 100 - share }];
      const step = move == null ? null : Math.round(move);
      const trend = step == null ? node("b", "crowd-trend", "")
        : step === 0 ? node("b", "crowd-trend crowd-trend-flat", "=")
        : node("b", "crowd-trend " + (step > 0 ? "crowd-side-a" : "crowd-side-b"),
          opts.tr(labels[step > 0 ? 0 : 1]) + " ▲" + Math.abs(step));
      trend.setAttribute("data-move", step == null ? "" : String(step));
      if (step != null && baseline.time) trend.title = opts.tr("Thay đổi từ {time}", { time: opts.splitTime(baseline.time) });
      group.append(metricRow(metric, sides, opts, bars, "all", step == null ? null : trend));
    }
    if (series) {
      for (const metric of FIELDS.book) {
        const strip = summaryStrip(series, metric, labels, opts, opts.selection.hour, opts.selection.market);
        if (strip) group.append(strip);
      }
    }
    return group;
  }

  function historyControls(host, markets, market, opts, redraw, lineFor = () => null) {
    if (!market.timeline && !opts.historyStatus) return null;
    const { history = {}, forecasts = {} } = market.timeline || {};
    const times = [...new Set(Object.values(history).flatMap(series => series.map(point => point[0])))].sort();
    const selected = times.indexOf(opts.selection.hour);
    const wrap = node("div", "crowd-timeline");
    const caption = node("label", "crowd-timeline-label");
    const title = hour => opts.tr("Lịch sử split theo giờ") + " · " + (hour ? opts.splitTime(hour) : opts.tr("Mới nhất"));
    const status = opts.historyStatus === "loading" ? "Đang tải dữ liệu…"
      : opts.historyStatus === "error" ? "Không tải được dữ liệu." : "Chưa có dữ liệu";
    const hourText = node("span", "", times.length ? title(times[selected])
      : opts.tr("Lịch sử split theo giờ") + " · " + opts.tr(status));
    const words = node("span");
    words.append(hourText);
    // the line at that hour, green/red when it moved into that hour (the bordered column)
    const lineNote = node("span", "crowd-timeline-line");
    const showLine = hour => {
      const line = times.length ? lineFor(hour) : null;
      lineNote.textContent = line ? " · " + line.text : "";
      lineNote.className = "crowd-timeline-line" + (line?.move ? " crowd-line-" + line.move : "");
    };
    showLine(times[selected] || null);
    const range = node("input");
    range.type = "range";
    range.min = "0";
    range.max = String(Math.max(1, times.length));
    range.step = "1";
    range.value = String(selected < 0 ? Math.max(1, times.length) : selected);
    range.disabled = !times.length;
    range.setAttribute("aria-label", opts.tr("Lịch sử split theo giờ"));
    range.setAttribute("aria-valuetext", words.textContent);
    if (times.length) {
      const nearest = () => Math.round(Number(range.value));
      // A held thumb follows the finger between hours; the chart shows the nearest hour while it moves.
      const syncHour = () => {
        const hour = times[nearest()] || null;
        if (hour === opts.selection.hour) return;
        opts.selection.hour = hour;
        hourText.textContent = title(hour);
        redraw();
        showLine(hour);
        range.setAttribute("aria-valuetext", words.textContent);
      };
      const snap = () => {
        const index = times.indexOf(opts.selection.hour);
        range.step = "1";
        range.value = String(index < 0 ? times.length : index);
      };
      const finish = () => {
        if (activeDrag?.range === range) releaseHistoryDrag();
        else snap();
      };
      range.addEventListener("pointerdown", () => {
        releaseHistoryDrag();
        activeDrag = { range, release: snap };
        range.step = "any";
      });
      range.addEventListener("input", syncHour);
      // Some touch browsers deliver the new value only at the end of the gesture.
      range.addEventListener("change", () => { syncHour(); finish(); });
      for (const name of ["pointerup", "pointercancel", "lostpointercapture", "blur"]) {
        range.addEventListener(name, finish);
      }
    }
    words.append(lineNote);
    range.setAttribute("aria-valuetext", words.textContent);
    caption.append(words, range);
    wrap.append(caption);
    if (opts.historyStatus === "error" && opts.retryHistory) {
      const retry = node("button", "crowd-tab", opts.tr("Thử lại"));
      retry.type = "button";
      retry.addEventListener("click", opts.retryHistory);
      wrap.append(retry);
    }
    if (!market.timeline) return wrap;
    const details = node("details", "crowd-forecast");
    details.open = Boolean(opts.selection.forecastOpen);
    details.addEventListener("toggle", () => { opts.selection.forecastOpen = details.open; });
    details.append(node("summary", "", opts.tr("Forecast sát giờ đấu")));
    const horizons = [60, 30, 15].filter(h => Object.keys(forecasts[h] || {}).length);
    if (!horizons.length) {
      details.append(node("p", "crowd-empty", opts.tr("Chưa có forecast vượt mốc giữ nguyên.")));
    } else {
      const chosen = horizons.includes(opts.selection.horizon) ? opts.selection.horizon : horizons.at(-1);
      const select = node("select");
      select.setAttribute("aria-label", opts.tr("Mốc trước giờ đấu"));
      for (const h of horizons) {
        const option = node("option", "", "T−" + h);
        option.value = String(h);
        select.append(option);
      }
      select.value = String(chosen);
      select.addEventListener("change", () => {
        opts.selection.horizon = Number(select.value);
        render(host, markets, opts);
        host.querySelector(".crowd-forecast select")?.focus({ preventScroll: true });
      });
      details.append(select);
      const side = market.market === "total" ? "Over" : market.away_abbr;
      const fmt = opts.numberFormat(2, 0);
      const labels = { ...METRICS, line: market.market === "total" ? "Total" : "Spread",
        implied_pct: "Xác suất ngụ ý Moneyline" };
      for (const [source, byMetric] of Object.entries(forecasts[chosen])) {
        const sourceLabel = opts.sourceCatalog.find(item => item.id === source)?.label || opts.sourceNames.get(source) || source;
        const group = node("section", "crowd-forecast-source");
        group.append(node("strong", "", [sourceLabel, side].filter(Boolean).join(" · ")));
        for (const [metric, estimate] of Object.entries(byMetric)) {
          const format = (value) => metric === "line"
            ? (market.market === "spread" && value > 0 ? "+" : "") + fmt.format(value)
            : opts.splitPct(value);
          group.append(node("div", "", opts.tr(labels[metric]) + " · " + format(estimate.current) + " → " +
            format(estimate.value) + " [" + format(estimate.low) + " – " + format(estimate.high) + "]"));
          const values = [estimate.low, estimate.current, estimate.value, estimate.high];
          const min = Math.min(...values), span = Math.max(...values) - min || 1;
          const position = value => 3 + 94 * (value - min) / span;
          const track = node("div", "crowd-forecast-track");
          const band = node("span", "crowd-forecast-band");
          band.style.left = position(estimate.low) + "%";
          band.style.width = Math.max(1, position(estimate.high) - position(estimate.low)) + "%";
          const actual = node("i", "crowd-forecast-actual");
          actual.style.left = position(estimate.current) + "%";
          const forecast = node("i", "crowd-forecast-estimate");
          forecast.style.left = position(estimate.value) + "%";
          track.setAttribute("aria-hidden", "true");
          track.append(band, actual, forecast);
          group.append(track);
          group.append(node("small", "crowd-empty", opts.tr("Kiểm chứng {n} trận · sai số {model} / {baseline} khi giữ nguyên",
            { n: estimate.n, model: fmt.format(estimate.mae), baseline: fmt.format(estimate.baseline_mae) })));
        }
        details.append(group);
      }
    }
    wrap.append(details);
    return wrap;
  }

  // The market tabs and the chart at the chosen hour; null when no market has a reading.
  function chart(host, markets, opts) {
    const available = new Map();
    for (const market of markets || []) {
      if (!Object.hasOwn(MARKETS, market.market)) continue;
      const history = market.timeline?.history;
      const at = opts.selection.hour;
      let shown = market;
      // The first reading of each source, the start of the trend on the summary row.
      const firstSplits = {};
      let firstTime = null;
      for (const [id, series] of Object.entries(history || {})) {
        const point = series[0];
        if (!point || (at && point[0] > at)) continue;
        firstSplits[id] = point[1];
        if (!excludedFromAverage(id, market) && (!firstTime || point[0] < firstTime)) firstTime = point[0];
      }
      if (at && history && Object.values(history).some(series => series.some(([time]) => time === at))) {
        const splits = {};
        for (const [id, series] of Object.entries(history)) {
          const point = series.filter(([time]) => time <= at).at(-1);
          if (point) splits[id] = point[1];
        }
        shown = { ...market, splits };
      }
      const parsed = orderedSources(shown, opts);
      const first = orderedSources({ ...market, splits: firstSplits }, opts);
      const baseline = { time: firstTime, sides: new Map(first.sources.filter(source => source.quote).map(source => [source.id, source.sides])) };
      if (parsed.sources.length || market.timeline || opts.historyStatus) {
        available.set(market.market, { market: shown, baseline, series: summarySeries(market, opts), ...parsed });
      }
    }
    if (!available.size) return null;
    const selection = opts.selection;
    const { market, labels, sources, baseline, series } = available.get(selection.market) || available.get("spread") || available.values().next().value;
    selection.market = market.market;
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
        selection.hour = null;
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
    const rows = node("div", "crowd-chart-rows"), bars = new Map();
    const summary = labels.length === 2 ? summaryGroup(sources, baseline, labels, opts, bars, series) : null;
    if (summary) rows.append(summary);
    // Sources with numbers first; the ones without (not published yet, or another market only) fold into one
    // closing line, so the chart shows what can be read (owner, 2026-12-30).
    const pending = [];
    for (const source of sources) {
      const group = sourceGroup(source, market, opts, bars);
      if (source.metrics.length) rows.append(group); else pending.push(group);
    }
    if (pending.length) {
      const fold = node("details", "crowd-pending-list");
      fold.append(node("summary", "crowd-pending-summary", opts.tr("+{n} nguồn chưa có số", { n: pending.length })), ...pending);
      rows.append(fold);
    }
    figure.append(rows);
    return { market, switches, figure, bars, series, labels };
  }

  // The market's spread (left side) or total at the slider's hour, and the move into that hour if the line changed.
  function lineAt(shown, hour, opts) {
    const kind = shown.market.market;
    if (kind === "ml" || !shown.series) return null;
    const points = shown.series.filter(point => Number.isFinite(point.line));
    const index = hour ? points.findLastIndex(point => point.time <= hour) : points.length - 1;
    if (index < 0) return null;
    const text = value => (kind === "spread" && value > 0 ? "+" : "") + opts.numberFormat(1, 0).format(value);
    const now = points[index].line, before = index > 0 ? points[index - 1].line : null;
    const head = kind === "total" ? opts.tr("Total") : opts.tr("Spread") + " " + opts.tr(shown.labels[0]);
    const moved = before != null && before !== now;
    return { text: head + " " + text(now) + (moved ? " (" + text(before) + " → " + text(now) + ")" : ""),
      move: moved ? (now > before ? "up" : "down") : null };
  }

  // Each new bar is first drawn as wide as the old one is right now, then slides to its own share (CSS transition).
  function slide(before, after) {
    const moves = [];
    for (const [key, bar] of after.bars) {
      const old = before.bars.get(key), room = old?.parentNode.getBoundingClientRect().width;
      if (!room) continue;
      const share = bar.style.width;
      bar.style.width = old.getBoundingClientRect().width / room * 100 + "%";
      moves.push(() => { bar.style.width = share; });
    }
    before.switches.replaceWith(after.switches);
    before.figure.replaceWith(after.figure);
    after.figure.getBoundingClientRect();           // the starting widths are laid out before they change
    for (const move of moves) move();
  }

  function render(host, markets, opts) {
    let shown = chart(host, markets, opts);
    if (!shown) {
      host.replaceChildren(node("p", "crowd-empty", opts.tr("Chưa có dữ liệu")));
      return;
    }
    // While the slider is held only the tabs and the chart are replaced, so the slider stays under the finger.
    const redraw = () => {
      const next = chart(host, markets, opts);
      if (!next || next.market.market !== shown.market.market) return render(host, markets, opts);
      slide(shown, next);
      shown = next;
    };
    const root = node("div", "crowd-splits");
    root.append(shown.switches);
    const controls = historyControls(host, markets, shown.market, opts, redraw, hour => lineAt(shown, hour, opts));
    if (controls) root.append(controls);
    root.append(shown.figure);
    host.replaceChildren(root);
  }

  window.CrowdSplits = { render, isDragging: () => Boolean(activeDrag?.range.isConnected) };
})();
