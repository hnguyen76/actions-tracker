// Read-only calendar. Never populate real fixtures from simulated seeds.
(function (root) {
  "use strict";
  const chosen = new Map();
  const et = new Intl.DateTimeFormat("en-GB", {
    timeZone: "America/New_York", day: "2-digit", month: "2-digit", year: "numeric",
    hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  });
  function timestamp(iso) {
    const parts = Object.fromEntries(et.formatToParts(new Date(iso)).map(p => [p.type, p.value]));
    return { date: parts.day + "/" + parts.month, year: parts.year, time: parts.hour + ":" + parts.minute };
  }
  function dates(game) {
    // The timestamp of an NFL flex slot is the last possible date at midnight ET.
    const flex = !game.time_valid && /^Flex Game:\s*(\d+)\/(\d+) or (\d+)\/(\d+)/i.exec(game.headline);
    if (!flex) return [timestamp(game.start_time).date];
    const fmt = (day, month) => day.padStart(2, "0") + "/" + month.padStart(2, "0");
    return [fmt(flex[2], flex[1]), fmt(flex[4], flex[3])];
  }
  // Verified paths for the 2026 CFP bracket. Announced participants always take precedence.
  const paths = {
    "401874300": ["Rose Bowl", "Peach Bowl"],
    "401874301": ["Cotton Bowl", "Fiesta Bowl"],
    "401874322": ["Orange Bowl", "Sugar Bowl"],
  };
  const unassigned = game => !game.away_id && !game.home_id;
  function rounds(games) {
    const groups = new Map();
    for (const game of games) {
      if (!groups.has(game.round)) groups.set(game.round, []);
      groups.get(game.round).push(game);
    }
    return groups;
  }
  function render(host, games, standings, { el, tr }) {
    host.hidden = !games.length;
    host.replaceChildren();
    if (!games.length) return;
    const league = games[0].league, college = league === "ncaaf";
    const teams = new Map(standings.map(t => [String(t.team_id), t]));
    const groups = rounds(games);
    const labels = { first: "Vòng đầu", quarter: "Tứ kết", semi: "Bán kết", title: "Chung kết",
      wildcard: "Wild Card", divisional: "Divisional", conference: "AFC / NFC", superbowl: "Super Bowl" };
    const roundName = key => key.startsWith("week") ? tr("Tuần {week}", { week: key.slice(4) }) : tr(labels[key] || key);
    const teamLine = (game, side) => {
      const team = teams.get(game[side + "_id"]), seed = game[side + "_seed"];
      const source = paths[game.event_id]?.[side === "away" ? 0 : 1];
      const name = game[side + "_id"] ? (team?.team || game[side + "_abbr"])
        : source ? tr("Đội thắng {bowl}", { bowl: source }) : tr("Chờ xác định");
      const score = game[side + "_score"], other = game[side === "away" ? "home_score" : "away_score"];
      const winner = game.state === "final" && score != null && other != null && score > other;
      const logo = team?.logo ? el("img", { src: team.logo, alt: "", loading: "lazy" }) : null;
      if (logo) logo.onerror = () => logo.remove();
      return el("div", { class: "fs-team" + (winner ? " fs-winner" : "") },
        logo,
        seed ? el("small", { text: "#" + seed }) : null, el("b", { text: name }),
        score == null ? null : el("strong", { text: String(score) }));
    };
    const gameCard = (game, count) => {
      const when = timestamp(game.start_time);
      const day = dates(game).join("–") + "/" + when.year;
      const status = game.state === "final" ? game.detail || tr("Hết trận")
        : game.state === "live" ? "LIVE · " + game.detail
          : game.state !== "scheduled" ? game.detail || game.state
            : game.time_valid ? when.time + " ET" : tr("Chưa chốt giờ");
      const bowl = college || ["conference", "superbowl"].includes(game.round) ? game.headline : "";
      const waiting = !college && unassigned(game);
      const venue = [game.venue, game.location].filter(Boolean).join(" · ");
      const block = el("article", { class: "fs-game", "data-event": game.event_id },
        el("div", { class: "fs-when" }, el("span", { text: day }), el("b", { text: status })),
        bowl ? el("div", { class: "fs-bowl", text: bowl }) : null,
        waiting ? el("b", { text: (count > 1 ? tr("{count} trận", { count }) + " · " : "") + tr("Chờ xác định") })
          : teamLine(game, "away"),
        waiting ? null : teamLine(game, "home"),
        el("div", { class: "fs-info" }, venue ? el("span", { text: venue }) : null,
          game.tv ? el("b", { text: game.tv }) : null));
      return block;
    };
    const updated = timestamp(games.map(g => g.captured_at).sort()[0]);
    const source = college ? "https://collegefootballplayoff.com/" : "https://www.nfl.com/schedules/";
    const nav = el("div", { class: "fs-rounds", role: "group", "aria-label": tr("Lịch thi đấu") });
    const list = el("div", { class: "fs-games" });
    const draw = key => {
      for (const button of nav.children) button.setAttribute("aria-pressed", String(button.dataset.round === key));
      const rows = groups.get(key), cards = new Map();
      // Combine identical unassigned NFL slots on one date. Never group named opponents.
      for (const game of rows) {
        const id = !college && unassigned(game) && !game.time_valid
          ? [game.start_time, game.headline, game.venue, game.tv].join("|") : game.event_id;
        if (!cards.has(id)) cards.set(id, { game, count: 0 });
        cards.get(id).count++;
      }
      const entries = [...cards.values()];
      const pending = entries.filter(r => r.game.state !== "final");
      const complete = entries.filter(r => r.game.state === "final");
      const renderCard = ({ game, count }) => gameCard(game, count);
      list.replaceChildren(...(pending.length ? pending : complete).map(renderCard));
      if (complete.length && pending.length) {
        const done = el("details", { class: "fs-done" },
          el("summary", { text: tr("Hết trận") + " (" + complete.length + ")" }),
          el("div", { class: "fs-games" }, ...complete.map(renderCard)));
        list.append(done);
      }
    };
    for (const [key, rows] of groups) {
      const days = [...new Set(rows.flatMap(dates))];
      const label = days.length > 1 ? days[0] + " – " + days.at(-1) : days[0];
      const button = el("button", { type: "button", "data-round": key },
        el("b", { text: roundName(key) }), el("small", { text: label }));
      button.addEventListener("click", () => { chosen.set(league, key); draw(key); });
      nav.append(button);
    }
    const active = games.find(g => g.state === "live") || games.find(g => g.state === "scheduled") || games.at(-1);
    draw(groups.has(chosen.get(league)) ? chosen.get(league) : active.round);
    host.append(el("div", { class: "playoff-head" },
      el("h2", {}, college ? "NCAAF · CFP" : "NFL", " · ", tr("Lịch thi đấu")),
      el("a", { href: source, target: "_blank", rel: "noopener noreferrer", text: college ? "CFP" : "NFL" })),
      nav, list, el("small", { class: "fs-stamp", text: "ESPN · " +
        tr("Cập nhật {time}", { time: updated.date + " · " + updated.time + " ET" }) }));
  }
  root.FootballSchedule = { render, dates, timestamp };
})(globalThis);
