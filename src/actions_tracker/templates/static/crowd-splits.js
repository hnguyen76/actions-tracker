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

  // Boards that republish another board's numbers are one sample, not several (measured 2026-12-31 on 14 games,
  // every recorded hour): ScoresAndOdds, FOX and Yahoo carry Action Network's numbers (median gap 0-1 point) and
  // WagerTalk carries DraftKings' (0 points), while DraftKings and Action Network differ by 11-25 points.
  // Keep in step with SPLIT_FEEDS in analysis/split_results.py.
  const FEEDS = { wagertalk: "draftkings", scoresandodds: "action_network", fox: "action_network", yahoo: "action_network" };
  const STALE_MS = 3 * 3600e3;

  function median(values) {
    const sorted = [...values].sort((x, y) => x - y);
    return (sorted[(sorted.length - 1) >> 1] + sorted[sorted.length >> 1]) / 2;
  }

  // When a board's numbers were first seen. An hourly reading carries that time; a live reading only has its
  // scan time, so the newest hourly reading gives it when the numbers are the same. NaN without history.
  function changedAt(source, history) {
    const series = history?.[source.id], quote = source.quote;
    if (!series?.length || !quote) return NaN;
    const numbers = reading => JSON.stringify((reading.sides || [])
      .map(side => [side.label, side.tickets_pct ?? null, side.money_pct ?? null]).sort());
    const point = series.find(entry => entry[1] === quote)
      || (numbers(series.at(-1)[1]) === numbers(quote) ? series.at(-1) : null);
    return Date.parse(point ? point[1].captured_at || point[0] : quote.captured_at);
  }

  // Side A's share per independent feed: within a feed, the median of the boards whose numbers changed within
  // three hours of the feed's newest change (a mirror that stopped updating is left out).
  function feedShares(books, metric, history) {
    const feeds = new Map();
    for (const source of books) {
      const value = shareA(source.sides, metric);
      if (value == null) continue;
      const feed = FEEDS[source.id] || source.id;
      if (!feeds.has(feed)) feeds.set(feed, []);
      feeds.get(feed).push({ value, changed: changedAt(source, history) });
    }
    const shares = new Map();
    for (const [feed, members] of feeds) {
      const newest = Math.max(...members.map(member => member.changed).filter(Number.isFinite));
      const fresh = members.filter(member => !Number.isFinite(member.changed) || newest - member.changed <= STALE_MS);
      shares.set(feed, median(fresh.map(member => member.value)));
    }
    return shares;
  }

  const mean = values => values.reduce((sum, value) => sum + value, 0) / values.length;

  // Every independent feed counts once. No board publishes how much is bet with it, so feeds weigh the same.
  function summaryShares(books, history) {
    const out = { feeds: {}, sources: 0 };
    for (const metric of FIELDS.book) {
      const count = books.filter(source => shareA(source.sides, metric) != null).length;
      const feeds = feedShares(books, metric, history);
      out.feeds[metric] = feeds;
      out[metric] = count >= 2 ? mean([...feeds.values()]) : null;
      out.sources = Math.max(out.sources, count);
    }
    return out;
  }

  // Money share less ticket share, per feed (both numbers from the same sample), and how many times larger the
  // average bet on the money side is: (money/tickets of that side) / (money/tickets of the other side).
  function moneyEdge(feeds) {
    const gaps = [], ratios = [];
    for (const [feed, tickets] of feeds.tickets_pct) {
      const money = feeds.money_pct.get(feed);
      if (money != null) gaps.push([tickets, money]);
    }
    if (!gaps.length) return null;
    const gap = mean(gaps.map(([tickets, money]) => money - tickets));
    for (const [t, m] of gaps) {
      const [tickets, money] = gap >= 0 ? [t, m] : [100 - t, 100 - m];
      if (tickets > 0 && tickets < 100 && money > 0 && money < 100) ratios.push((money / tickets) / ((100 - money) / (100 - tickets)));
    }
    const ratio = ratios.length ? Math.exp(mean(ratios.map(Math.log))) : null;
    return { gap, ratio };
  }

  // Side A's tickets and money share at each recorded hour (every board's latest reading so far), one vote per feed.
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
      const share = summaryShares(books, history);
      // DraftKings' spread (side A) or total at that hour, the line the rest of the page shows; without it the
      // boards' median. Marks the hours the line moved.
      const lineOf = source => source.sides[0]?.line;
      const lines = market.market === "ml" ? [] : books.map(lineOf).filter(Number.isFinite).sort((x, y) => x - y);
      const book = market.market === "ml" ? null : lineOf(books.find(source => source.id === "draftkings") || { sides: [] });
      const line = Number.isFinite(book) ? book
        : lines.length ? (lines[(lines.length - 1) >> 1] + lines[lines.length >> 1]) / 2 : null;
      points.push({ time, tickets_pct: share.tickets_pct, money_pct: share.money_pct, line });
    }
    return points.filter(point => FIELDS.book.some(metric => point[metric] != null)).length >= 2 ? points : null;
  }

  const SVG = "http://www.w3.org/2000/svg";
  function shape(tag, cls, attributes) {
    const item = document.createElementNS(SVG, tag);
    item.setAttribute("class", cls);
    for (const [name, value] of Object.entries(attributes)) item.setAttribute(name, value);
    return item;
  }

  // The hours the line moved: index in the series -> [line before, line from that hour].
  function lineSteps(points) {
    const steps = new Map();
    let before = null;
    points.forEach((point, index) => {
      if (!Number.isFinite(point.line)) return;
      if (before != null && point.line !== before) steps.set(index, [before, point.line]);
      before = point.line;
    });
    return steps;
  }

  const lineLabel = (value, market, opts) => (market === "spread" && value > 0 ? "+" : "") + opts.numberFormat(1, 0).format(value);

  // Where the label of each line move goes: beside its edge, on the first of three rows that is free there, and
  // left of the edge when the chart ends before the label would. The newest move chooses first; a move that finds
  // no free row keeps its coloured edge only (the list under the chart names every move).
  const FLAG_WIDTH = 14, FLAG_ROWS = 3;     // % of the chart's width one label takes on a phone

  function flagPlaces(indexes, count) {
    const rows = Array.from({ length: FLAG_ROWS }, () => []), places = new Map();
    for (const index of [...indexes].reverse()) {
      const edge = index / count * 100, left = edge + FLAG_WIDTH > 100;
      const span = left ? [edge - FLAG_WIDTH, edge] : [edge, edge + FLAG_WIDTH];
      const row = rows.findIndex(taken => taken.every(([from, to]) => span[1] <= from || span[0] >= to));
      if (row < 0) continue;
      rows[row].push(span);
      places.set(index, { row, left });
    }
    return places;
  }

  // The hourly flow in one chart: money as a filled area either side of 50% (side A up, side B down), tickets as
  // a dashed line, a coloured edge on the hours the line moved, and the slider's hour marked.
  function flowChart(series, labels, opts, at, market = "spread") {
    const shown = series.filter(point => FIELDS.book.some(metric => point[metric] != null));
    if (shown.length < 2) return null;
    const row = node("div", "crowd-metric-row crowd-flow-row");
    row.title = opts.tr("Σ theo giờ");
    const key = node("span", "crowd-metric-label crowd-flow-key");
    key.append(node("span", "crowd-flow-key-money", opts.tr(METRICS.money_pct)),
      node("span", "crowd-flow-key-tickets", opts.tr(METRICS.tickets_pct)));
    row.append(key);
    const bar = node("div", "crowd-bar");
    const flow = node("div", "crowd-flow");
    // The largest lean of the game fills the chart (at least 15 points, so noise stays small).
    const reach = Math.max(15, ...shown.flatMap(point => FIELDS.book.map(metric =>
      point[metric] == null ? 0 : Math.abs(point[metric] - 50))));
    const fixed = value => Math.round(value * 100) / 100;
    const x = index => fixed((index + 0.5) / shown.length * 100);
    const y = value => fixed(50 - (value - 50) / reach * 46);
    const pct = value => opts.splitPct(Math.round(value));
    const current = (at ? shown.filter(point => point.time <= at).at(-1) : shown.at(-1)) || shown[0];
    const picture = shape("svg", "crowd-flow-svg", { viewBox: "0 0 100 100", preserveAspectRatio: "none", "aria-hidden": "true" });
    const path = metric => shown.map((point, index) => [x(index), point[metric]]).filter(([, value]) => value != null);
    const money = path("money_pct"), tickets = path("tickets_pct");
    if (money.length >= 2) {
      for (const [side, clamp] of [["a", Math.max], ["b", Math.min]]) {
        const edge = [];
        money.forEach(([px, value], index) => {
          const before = money[index - 1];
          // where money crosses 50% between two hours, the area ends exactly on the line
          if (before && (before[1] - 50) * (value - 50) < 0) {
            edge.push([fixed(before[0] + (px - before[0]) * (50 - before[1]) / (value - before[1])), 50]);
          }
          edge.push([px, clamp(value, 50)]);
        });
        picture.append(shape("path", "crowd-flow-area-" + side, { d: "M" + money[0][0] + "," + y(50) +
          edge.map(([px, value]) => "L" + px + "," + y(value)).join("") + "L" + money.at(-1)[0] + "," + y(50) + "Z" }));
      }
      picture.append(shape("polyline", "crowd-flow-money", { points: money.map(([px, value]) => px + "," + y(value)).join(" ") }));
    }
    if (tickets.length >= 2) {
      picture.append(shape("polyline", "crowd-flow-tickets", { points: tickets.map(([px, value]) => px + "," + y(value)).join(" ") }));
    }
    flow.append(picture, node("i", "crowd-flow-mid"));
    const first = metric => shown.find(point => point[metric] != null), last = metric => [...shown].reverse().find(point => point[metric] != null);
    flow.setAttribute("role", "img");
    flow.setAttribute("aria-label", opts.tr("Σ theo giờ") + " · " + opts.tr(labels[0]) + " · " + FIELDS.book
      .filter(metric => first(metric)).map(metric => opts.tr(METRICS[metric]) + " " + pct(first(metric)[metric]) + " → " +
        pct(last(metric)[metric])).join(" · "));
    const lineText = value => lineLabel(value, market, opts);
    const columns = node("div", "crowd-flow-cols");
    const steps = lineSteps(shown), flags = flagPlaces(steps.keys(), shown.length);
    shown.forEach((point, index) => {
      // the hour the market's spread or total moved: green edge when the number went up, red when it went down
      const before = steps.get(index)?.[0];
      const moved = steps.has(index) ? (point.line > before ? " crowd-flow-up" : " crowd-flow-down") : "";
      const column = node("span", "crowd-flow-col" + (point === current ? " crowd-flow-now" : "") + moved);
      column.title = opts.splitTime(point.time) + " · " + opts.tr(labels[0]) + " · " + FIELDS.book
        .filter(metric => point[metric] != null).map(metric => opts.tr(METRICS[metric]) + " " + pct(point[metric])).join(" · ") +
        (moved ? " · " + opts.tr(market === "total" ? "Total" : "Spread") + " " + lineText(before) + " → " + lineText(point.line) : "");
      if (moved) {
        column.setAttribute("data-line-move", lineText(before) + "→" + lineText(point.line));
        const place = flags.get(index);
        if (place) {
          column.append(node("b", "crowd-flow-flag" + (place.row ? " crowd-flow-flag-row" + place.row : "") +
            (place.left ? " crowd-flow-flag-left" : ""), lineText(point.line)));
        }
      }
      if (point === current) {
        for (const metric of FIELDS.book) {
          if (point[metric] == null) continue;
          const dot = node("i", "crowd-flow-dot crowd-flow-dot-" + (metric === "money_pct" ? "money" : "tickets"));
          dot.style.top = y(point[metric]) + "%";
          column.append(dot);
        }
      }
      columns.append(column);
    });
    flow.append(columns);
    // which way is which: side A above the 50% line, side B below
    bar.append(node("span", "crowd-bar-value crowd-side-a crowd-flow-end", opts.tr(labels[0]) + " ↑"), flow,
      node("span", "crowd-bar-value crowd-side-b crowd-flow-end", opts.tr(labels[1]) + " ↓"));
    row.append(bar);
    return row;
  }

  // What each line move says, under the flow chart. A move makes one side dearer: the spread shown is side A's, so
  // a higher number is a dearer side B; a higher total is a dearer Over (side A). Money and tickets are read
  // before the move (since the previous move) and after it (until the next): how far the share went and whether
  // that was to the side the line moved to (✓) or away from it (✗). The hour a move is first seen counts as
  // before, because that hour's bets are mostly the ones that moved the line.
  const FLOW_MIN = 3;       // points of share; the two feeds wobble 1-2 points from hour to hour
  const MOVES_SHOWN = 4;
  const ICONS = { money_pct: "💰", tickets_pct: "🎟" };

  function lineMoves(series, labels, opts, at, market) {
    if (market === "ml") return null;
    const shown = series.filter(point => FIELDS.book.some(metric => point[metric] != null));
    if (shown.length < 2 || !shown.some(point => Number.isFinite(point.line))) return null;
    const steps = [...lineSteps(shown)];
    const box = node("div", "crowd-moves");
    box.setAttribute("data-moves", String(steps.length));
    const head = node("div", "crowd-moves-head");
    box.append(head);
    if (!steps.length) {
      head.append(node("span", "crowd-moves-title", opts.tr("Line chưa đổi")));
      return box;
    }
    head.append(node("span", "crowd-moves-title", opts.tr("Line đổi") + " ×" + steps.length),
      node("small", "crowd-moves-key", opts.tr("✓ cùng chiều line · ✗ ngược chiều")));
    // ET clock, with the day (in the page's day/month order) when the readings span more than one
    const days = new Set(shown.map(point => eastern.format(new Date(point.time)).split(", ")[0]));
    const stamp = new Intl.DateTimeFormat(opts.numberFormat(1, 0).resolvedOptions().locale, {
      timeZone: "America/New_York", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
    const clock = time => {
      const parts = stamp.formatToParts(new Date(time)), value = type => parts.find(part => part.type === type)?.value;
      const day = parts.filter(part => part.type === "day" || part.type === "month").map(part => part.value).join("/");
      return (days.size > 1 ? day + " " : "") + value("hour") + ":" + value("minute");
    };
    // side A's share went from the first to the last reading of the window, in the whole points the rows show
    const change = (metric, from, to) => {
      const values = shown.slice(from, to + 1).map(point => point[metric]).filter(value => value != null);
      return values.length < 2 ? null : Math.round(values.at(-1)) - Math.round(values[0]);
    };
    const flow = (name, from, to, dear) => {
      const part = node("span", "crowd-move-flow");
      part.append(node("small", "crowd-move-when", opts.tr(name)));
      for (const metric of ["money_pct", "tickets_pct"]) {
        const moved = change(metric, from, to);
        const item = node("span", "crowd-move-item");
        const icon = node("span", "crowd-move-icon", ICONS[metric]);
        icon.title = opts.tr(METRICS[metric]);
        item.append(icon);
        item.setAttribute("data-flow", metric + ":" + (moved == null ? "" : moved));
        if (moved == null) item.append(node("b", "crowd-trend-flat", "–"));
        else if (moved === 0) item.append(node("b", "crowd-trend-flat", "="));
        else {
          const side = moved > 0 ? 0 : 1;
          item.append(node("b", "crowd-side-" + "ab"[side], opts.tr(labels[side]) + " ▲" + Math.abs(moved)));
          if (Math.abs(moved) >= FLOW_MIN) {
            item.append(node("i", "crowd-move-mark crowd-move-" + (side === dear ? "with" : "against"), side === dear ? "✓" : "✗"));
          }
        }
        part.append(item);
      }
      return part;
    };
    const current = at ? shown.findLastIndex(point => point.time <= at) : -1;
    if (steps.length > MOVES_SHOWN) head.append(node("small", "crowd-moves-more", "+" + (steps.length - MOVES_SHOWN)));
    steps.forEach(([index, [before, after]], order) => {
      if (order < steps.length - MOVES_SHOWN) return;
      const up = after > before;
      const dear = (market === "total") === up ? 0 : 1;
      const start = order ? steps[order - 1][0] : 0, end = order + 1 < steps.length ? steps[order + 1][0] : shown.length - 1;
      const row = node("div", "crowd-move" + (current >= index && current < (order + 1 < steps.length ? end : Infinity) ? " crowd-move-now" : ""));
      row.setAttribute("data-move", lineLabel(before, market, opts) + "→" + lineLabel(after, market, opts));
      const what = node("span", "crowd-move-line");
      const time = node("time", "crowd-time", clock(shown[index].time));
      time.dateTime = shown[index].time;
      what.append(time, node("b", up ? "crowd-move-up" : "crowd-move-down",
        opts.tr(market === "total" ? "Total" : labels[0]) + " " + lineLabel(before, market, opts) + " → " + lineLabel(after, market, opts)),
        node("b", "crowd-move-to crowd-side-" + "ab"[dear], opts.tr("về {side}", { side: opts.tr(labels[dear]) })));
      row.append(what, flow("Trước đó", start, index, dear), flow("Sau đó", index, end, dear));
      box.append(row);
    });
    return box;
  }

  // One row on top: tickets and money over every independent feed, the move since the first reading, the money
  // edge (money less tickets) and the hourly flow.
  function summaryGroup(sources, baseline, labels, opts, bars, series, history) {
    const books = sources.filter(contributes);
    const now = summaryShares(books, history);
    const rows = [];
    for (const metric of FIELDS.book) {
      if (now[metric] == null) continue;
      const moves = [];
      for (const [feed, value] of now.feeds[metric]) {
        const first = books.filter(source => (FEEDS[source.id] || source.id) === feed && baseline.sides.has(source.id))
          .map(source => shareA(baseline.sides.get(source.id), metric)).filter(before => before != null);
        if (first.length) moves.push(value - median(first));
      }
      rows.push({ metric, share: Math.round(now[metric]), move: moves.length ? mean(moves) : null, count: now.feeds[metric].size });
    }
    if (!rows.length) return null;
    const group = node("section", "crowd-source-group crowd-summary");
    group.setAttribute("data-source", "all");
    const head = node("div", "crowd-source-details crowd-summary-head");
    const feeds = Math.max(...rows.map(row => row.count));
    head.append(node("span", "crowd-source-name", "Σ " + opts.tr(sources.some(s => s.excluded) ? "Trung bình trừ FOX" : "Tất cả nguồn")),
      node("small", "crowd-line", opts.tr(feeds < now.sources ? "{n} nguồn độc lập" : "{n} nguồn", { n: feeds })));
    const edge = moneyEdge(now.feeds);
    // The gap is the difference of the two shares as the row shows them (41% and 58% read +17, never +18).
    if (edge && now.tickets_pct != null && now.money_pct != null) edge.gap = Math.round(now.money_pct) - Math.round(now.tickets_pct);
    if (edge && Math.abs(Math.round(edge.gap)) >= 5) {
      const side = edge.gap > 0 ? 0 : 1;
      const times = edge.ratio ? opts.numberFormat(1, 1).format(Math.round(edge.ratio * 10) / 10) : null;
      const chip = node("b", "crowd-edge crowd-side-" + "ab"[side], "💰 " + opts.tr(labels[side]) + " +" + Math.abs(Math.round(edge.gap)) +
        (times ? " · ×" + times : ""));
      chip.setAttribute("data-edge", String(Math.round(edge.gap)));
      chip.title = opts.tr("Tiền nhiều hơn vé {gap} điểm", { gap: Math.abs(Math.round(edge.gap)) }) +
        (times ? " · " + opts.tr("vé trung bình lớn gấp {times} lần bên kia", { times }) : "");
      head.append(chip);
    }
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
      const flow = flowChart(series, labels, opts, opts.selection.hour, opts.selection.market);
      if (flow) group.append(flow);
      const moves = flow && lineMoves(series, labels, opts, opts.selection.hour, opts.selection.market);
      if (moves) group.append(moves);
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
    const summary = labels.length === 2 ? summaryGroup(sources, baseline, labels, opts, bars, series, market.timeline?.history) : null;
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
    const lines = points.slice(0, index + 1).map(point => point.line);
    // "Latest" is the reading the rows show now, which can be newer than the last recorded hour.
    const live = hour ? null : shown.market.splits?.draftkings?.sides?.[0]?.line;
    if (Number.isFinite(live) && live !== lines.at(-1)) lines.push(live);
    const now = lines.at(-1), before = lines.length > 1 ? lines.at(-2) : null;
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
