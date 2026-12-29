const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const { createI18n } = require('../../src/actions_tracker/templates/static/i18n.js');
const source = fs.readFileSync(path.resolve(__dirname, '../../src/actions_tracker/templates/static/scoreboard.js'), 'utf8');
const BASE = Date.parse('2026-11-15T16:10:00Z');

function harness(ActionsI18n = null) {
  let now = BASE, nextTimer = 0;
  const timers = new Map(), listeners = new Map();
  class Element {
    constructor(tag) { this.tagName = tag; this.className = ''; this.dataset = {}; this.attributes = {}; this.children = []; this.parentNode = null; this.hidden = false; this.ownText = ''; }
    set textContent(v) { this.ownText = String(v); this.children = []; }
    get textContent() { return this.ownText + this.children.map(x => x.textContent).join(''); }
    get classList() { return { add: (...names) => { this.className = [...new Set(this.className.split(/\s+/).filter(Boolean).concat(names))].join(' '); } }; }
    setAttribute(k, v) { this.attributes[k] = String(v); }
    append(...items) { for (const item of items) { item.parentNode = this; this.children.push(item); } }
    replaceChildren(...items) { for (const old of this.children) old.parentNode = null; this.children = []; this.ownText = ''; this.append(...items); }
    get isConnected() { return this === doc.root || !!this.parentNode?.isConnected; }
    getClientRects() { for (let p = this; p; p = p.parentNode) if (p.hidden) return []; return this.isConnected ? [{}] : []; }
  }
  const walk = (node) => [node, ...node.children.flatMap(walk)];
  const doc = {
    hidden: false,
    createElement: tag => new Element(tag),
    createElementNS: (ns, tag) => new Element(tag),
    addEventListener: (event, fn) => { const a = listeners.get(event) || []; a.push(fn); listeners.set(event, a); },
    querySelectorAll: () => walk(doc.root).filter(n => n.className.split(/\s+/).includes('asb-halftime') && n.dataset.halftimeEndsAt),
  };
  doc.root = new Element('root');
  const host = new Element('div'); doc.root.append(host);
  class ClockDate extends Date { constructor(...args) { super(...(args.length ? args : [now])); } static now() { return now; } }
  const context = vm.createContext({ document: doc, Date: ClockDate, ActionsI18n,
    setInterval: (fn, ms) => { assert.equal(ms, 1000); timers.set(++nextTimer, fn); return nextTimer; }, clearInterval: id => timers.delete(id) });
  context.window = context;
  vm.runInContext(source, context);
  return {
    api: context.ActionsScoreboard, doc, host, timers,
    nodes: cls => walk(doc.root).filter(n => n.className.split(/\s+/).includes(cls)),
    advance: ms => { now += ms; for (const fn of [...timers.values()]) fn(); },
    hide: hidden => { doc.hidden = hidden; for (const fn of listeners.get('visibilitychange') || []) fn(); },
  };
}
const game = (extra = {}) => ({ game_id: 1, league: 'nfl', state: 'live', detail: 'Halftime', away_abbr: 'NE', home_abbr: 'DET', away_score: 3, home_score: 21,
  situation: { is_halftime: true, period: 2, clock: '0:00', halftime_ends_at: new Date(BASE + 532000).toISOString(), possession: 'home', possession_text: 'NE 8', down_distance: '2nd & 2' }, ...extra });

test('halftime countdown derives remaining time from the absolute deadline', () => {
  const h = harness(); h.api.render(h.host, [game()]);
  assert.equal(h.nodes('asb-clock')[0].textContent, 'Halftime · 08:52');
  assert.equal(h.nodes('asb-clock')[0].attributes['aria-live'], 'off');
  assert.equal(h.nodes('asb-possession').length, 0);
  assert.equal(h.nodes('asb-situation').length, 0);
  h.advance(5500);
  assert.equal(h.nodes('asb-clock')[0].textContent, 'Halftime · 08:47');
  assert.equal(h.timers.size, 1);
});
test('expired estimate waits for official third-quarter status and stops its ticker', () => {
  const h = harness(); h.api.render(h.host, [game()]); h.advance(532000);
  assert.equal(h.nodes('asb-clock')[0].textContent, 'Halftime · chờ 3rd');
  assert.equal(h.timers.size, 0);
  h.advance(60000);
  assert.equal(h.nodes('asb-clock')[0].textContent, 'Halftime · chờ 3rd');
});
test('hidden pages pause and resume immediately from wall-clock time', () => {
  const h = harness(); h.api.render(h.host, [game()]); h.hide(true);
  assert.equal(h.timers.size, 0); h.advance(30000);
  assert.equal(h.nodes('asb-clock')[0].textContent, 'Halftime · 08:52');
  h.hide(false);
  assert.equal(h.nodes('asb-clock')[0].textContent, 'Halftime · 08:22');
  assert.equal(h.timers.size, 1);
});
test('rerenders share one ticker and removing cards clears the ticker', () => {
  const h = harness(); h.api.render(h.host, [game()]); const old = h.nodes('asb-clock')[0];
  for (let i = 0; i < 4; i++) h.api.render(h.host, [game()]);
  assert.equal(h.timers.size, 1); assert.equal(old.isConnected, true);
  h.api.render(h.host, []); assert.equal(h.timers.size, 0);
});
test('live updates reuse the card and preserve its pregame subtree', () => {
  const h = harness(); h.api.render(h.host, [game({ detail: '5:47 - 2nd', situation: { period: 2, clock: '5:47' } })]);
  const card = h.nodes('asb-card')[0], pregame = h.doc.createElement('section');
  pregame.className = 'live-card-pregame'; pregame.textContent = 'pregame'; card.append(pregame);
  h.api.render(h.host, [game({ detail: '5:12 - 2nd', away_score: 10, situation: { period: 2, clock: '5:12' } })]);
  assert.equal(h.nodes('asb-card')[0], card);
  assert.equal(h.nodes('live-card-pregame')[0], pregame);
  assert.equal(pregame.isConnected, true);
  assert.equal(h.nodes('asb-score')[0].textContent, '10');
  assert.equal(h.nodes('asb-clock')[0].textContent, '5:12 · 2nd');
});
test('neutral venue is shown only when confirmed and updates on the live card', () => {
  const i18n = createI18n({}); i18n.setLocale('en');
  const h = harness(i18n);
  h.api.render(h.host, [game({neutral_site: null, venue: 'Ford Field'})]);
  assert.equal(h.nodes('asb-neutral-venue').length, 0);
  h.api.render(h.host, [game({neutral_site: true, venue: 'Ford Field', venue_city: 'Detroit', venue_state: 'MI'})]);
  assert.equal(h.nodes('asb-neutral-venue')[0].textContent, 'Neutral · Ford Field · Detroit, MI');
  h.api.render(h.host, [game({neutral_site: 1, venue: null})]);
  assert.equal(h.nodes('asb-neutral-venue')[0].textContent, 'Neutral');
  h.api.render(h.host, [game({neutral_site: false, venue: 'Ford Field'})]);
  assert.equal(h.nodes('asb-neutral-venue').length, 0);
});
test('TV schedule appears on a compact live card when ESPN sends networks', () => {
  const i18n = createI18n({}); i18n.setLocale('en');
  const h = harness(i18n);
  h.api.render(h.host, [game({ collapsed: true })]);
  const card = h.nodes('asb-card')[0];
  assert.equal(h.nodes('asb-broadcast').length, 0);
  const situation = h.api.parseSituation({ competitions: [{
    broadcasts: [{ names: [' CBS ', 'Paramount+'] }, { names: ['cbs', null] }],
    geoBroadcasts: [{ type: { shortName: 'Radio' }, media: { shortName: 'ESPN Radio' } }],
    broadcast: 'CBS',
  }] });
  h.api.render(h.host, [game({ collapsed: true, situation })]);
  assert.equal(h.nodes('asb-card')[0], card);
  assert.equal(h.nodes('asb-broadcast')[0].textContent, 'Broadcast · CBS / Paramount+');
  const fallback = h.api.parseSituation({ competitions: [{ broadcast: 'ESPN' }] });
  h.api.render(h.host, [game({ collapsed: false, situation: fallback })]);
  assert.equal(h.nodes('asb-broadcast')[0].textContent, 'Broadcast · ESPN');
  h.api.render(h.host, [game({ state: 'final', situation })]);
  assert.equal(h.nodes('asb-broadcast').length, 0);
});
test('ordinary game clock, final and third-quarter status never become a countdown', () => {
  const h = harness();
  h.api.render(h.host, [game({ detail: '5:47 - 2nd', situation: { period: 2, clock: '5:47', halftime_ends_at: new Date(BASE + 10000).toISOString() } })]);
  assert.equal(h.nodes('asb-clock')[0].textContent, '5:47 · 2nd'); h.advance(5000);
  assert.equal(h.nodes('asb-clock')[0].textContent, '5:47 · 2nd'); assert.equal(h.timers.size, 0);
  h.api.render(h.host, [game({ situation: { ...game().situation, period: 3, clock: '15:00' } })]);
  assert.equal(h.nodes('asb-clock')[0].textContent, '15:00 · 3rd'); assert.equal(h.timers.size, 0);
  h.api.render(h.host, [game({ state: 'final' })]);
  assert.equal(h.nodes('asb-clock')[0].textContent, 'Hết trận · chờ chấm'); assert.equal(h.timers.size, 0);
});
test('invalid or missing estimates retain the official halftime label without a ticker', () => {
  const h = harness();
  for (const end of [null, '', 'invalid']) {
    h.api.render(h.host, [game({ situation: { ...game().situation, halftime_ends_at: end } })]);
    assert.equal(h.nodes('asb-clock')[0].textContent, 'Halftime'); assert.equal(h.timers.size, 0);
  }
});
test('only visible countdown nodes run a ticker', () => {
  const h = harness(); h.doc.root.hidden = true; h.api.render(h.host, [game()]);
  assert.equal(h.timers.size, 0);
  h.doc.root.hidden = false; h.hide(false); assert.equal(h.timers.size, 1);
});
test('official halftime status alone is retained while an empty status remains null', () => {
  const h = harness();
  assert.equal(h.api.parseSituation({ competitions: [{}] }), null);
  const s = h.api.parseSituation({ status: { type: { name: 'STATUS_HALFTIME' } }, competitions: [{}] });
  assert.equal(s.is_halftime, true);
});
test('halftime team stats open below the scoreboard and update without replacing the card', () => {
  const h = harness();
  h.api.render(h.host, [game({ detail: '0:03 - 2nd', situation: { period: 2, clock: '0:03' } })]);
  const card = h.nodes('asb-card')[0];
  const perf = { captured_at: '2026-11-15T16:09:58Z',
    away: {stats: {totalYards: '172', turnovers: '1', thirdDownEff: '2-5'}},
    home: {stats: {totalYards: '198', turnovers: '0'}} };
  h.api.render(h.host, [game({ halftime_performance: perf })]);
  assert.equal(h.nodes('asb-card')[0], card);
  const summary = h.nodes('asb-half-performance')[0];
  assert.ok(summary);
  assert.equal(card.children.indexOf(summary), card.children.findIndex(n => n.className === 'asb-main') + 1);
  assert.match(summary.textContent, /Thống kê hiệp 1 · ESPN/);
  assert.match(summary.textContent, /172Tổng yards198/);
  assert.match(summary.textContent, /1Mất bóng0/);
  assert.match(summary.textContent, /2-5Third down–/);
  h.api.render(h.host, [game({detail: '14:55 - 3rd', situation: {period: 3, clock: '14:55'}, halftime_performance: perf})]);
  assert.equal(h.nodes('asb-half-performance').length, 0);
});
test('halftime summary tolerates missing data and renders NBA statistics', () => {
  const i18n = createI18n({}); i18n.setLocale('en');
  const h = harness(i18n);
  h.api.render(h.host, [game({ halftime_performance: null })]);
  assert.equal(h.nodes('asb-half-performance').length, 0);
  h.api.render(h.host, [game({ league: 'nba', halftime_performance: {
    away: {stats: {totalRebounds: '22', totalTurnovers: '4'}},
    home: {stats: {totalRebounds: '18', totalTurnovers: '2'}},
  } })]);
  const summary = h.nodes('asb-half-performance')[0];
  assert.match(summary.textContent, /First-half stats · ESPN/);
  assert.match(summary.textContent, /22Rebounds18/);
  assert.match(summary.textContent, /4Turnovers2/);
});
test('halftime summary labels use the selected language', () => {
  for (const [locale, title] of [['vi', 'Thống kê hiệp 1 · ESPN'], ['en', 'First-half stats · ESPN'],
    ['zh', '上半场数据 · ESPN'], ['es', 'Estadísticas del primer tiempo · ESPN'],
    ['hi', 'पहले हाफ के आँकड़े · ESPN'], ['ko', '전반전 통계 · ESPN']]) {
    const i18n = createI18n({}); i18n.setLocale(locale);
    const h = harness(i18n);
    h.api.render(h.host, [game({ halftime_performance: { away: {stats: {totalYards: '100'}}, home: {stats: {totalYards: '120'}} } })]);
    assert.equal(h.nodes('asb-half-performance-title')[0].textContent, title);
  }
});
test('scoreboard localizes generated labels directly and a timestamp never references an undeclared root', () => {
  const interpolate = (value, vars) => String(value).replace(/\{(\w+)\}/g, (all, key) => vars && key in vars ? vars[key] : all);
  const messages = {
    'Hết trận · chờ chấm': 'Final · awaiting grade',
    '{league} {away} tại {home}': '{league} {away} at {home}',
    'Điểm từng hiệp {away} và {home}': 'Period scores: {away} and {home}',
  };
  const h = harness({ localeTag: () => 'en-US', text: (key, vars) => interpolate(messages[key] || key, vars) });
  assert.doesNotThrow(() => h.api.render(h.host, [game({ state: 'final', detail: '', updated_at: '2026-11-15T16:09:58Z',
    situation: { period: 4, away_period_scores: [3, 0, 7, 0], home_period_scores: [7, 14, 0, 0] } })]));
  assert.equal(h.nodes('asb-clock')[0].textContent, 'Final · awaiting grade');
  assert.equal(h.nodes('asb-card')[0].attributes['aria-label'], 'NFL NE at DET');
  assert.equal(h.nodes('asb-quarter-table')[0].attributes['aria-label'], 'Period scores: NE and DET');
  assert.match(h.nodes('asb-updated')[0].textContent, /^ESPN · /);
});
test('structured live status, periods and total sides localize without ESPN detail prose', () => {
  const i18n = createI18n({ navigator: { language: 'zh-CN' }, location: { search: '' } });
  const h = harness(i18n);
  const third = game({ detail: 'End of 3rd', situation: { period: 3, clock: '0:00' },
    market: 'total', bet_side: 'under', line: 46.5, away_score: 20, home_score: 17 });
  h.api.render(h.host, [third]);
  assert.equal(h.nodes('asb-clock')[0].textContent, '0:00 · 第3节');
  assert.equal(h.nodes('asb-bet-pick')[0].textContent, '小分 46.5');
  assert.doesNotMatch(h.nodes('asb-card')[0].textContent, /End of 3rd/);
  assert.equal(h.api.statusLabel({ state: 'scheduled', detail: 'Postponed' }), '延期');
  assert.equal(i18n.text('TOUCHDOWN'), '达阵');
  assert.equal(i18n.text('FIELD GOAL MISSED'), '射门未中');
});
test('live football renders an accessible drive field and hides it when drive data is absent', () => {
  const h = harness();
  h.api.render(h.host, [game({
    detail: '2:12 - 4th',
    situation: { period: 4, clock: '2:12', possession: 'home', possession_text: 'DET 32', down_distance: '3rd & 6' },
    drive: { team_side: 'home', team_abbr: 'DET', team_logo: 'https://a.espncdn.com/i/teamlogos/nfl/500/det.png',
      description: '3 plays, 11 yards, 1:28', down_distance: '3rd & 6', spot: 'DET 32', ball_x: 68, start_x: 79,
      first_down_x: 62, distance: 6, play_yards: -5, play_clock: '2:12', play_type: 'Penalty', last_play: 'Illegal Formation.' },
  })]);
  assert.equal(h.nodes('asb-drive').length, 1);
  // header: only the logo of the team with the ball, no "ĐỢT TẤN CÔNG HIỆN TẠI" text
  assert.equal(h.nodes('asb-drive-team')[0].textContent, '');
  assert.equal(h.nodes('asb-drive-logo')[0].attributes.alt, 'DET cầm banh');
  assert.equal(h.nodes('asb-field')[0].attributes['aria-label'], 'DET cầm banh, 3rd & 6, banh tại DET 32');
  // perspective field: 120 yards incl. end zones, the top edge 92.5% of the bottom; marker and drive bar at mid height
  assert.equal(h.nodes('asb-ball-marker')[0].attributes.style, 'left:64.44%');
  const first = h.nodes('asb-first-down')[0].attributes;
  assert.deepEqual([first.x1, first.x2], ['711', '720']);
  assert.equal(h.nodes('asb-drive-progress')[0].attributes.style, 'left:64.44%;width:8.82%');
  assert.equal(h.nodes('asb-yard-number').length, 9);
  assert.equal(h.nodes('asb-yard-number')[0].attributes.style, 'left:16.67%');
  assert.equal(h.nodes('asb-yardline').length, 9);
  assert.equal(h.nodes('asb-drive-facts')[0].textContent, '3rd & 6 · DET 32');
  assert.match(h.nodes('asb-last-play')[0].textContent, /Illegal Formation/);
  h.api.render(h.host, [game({ detail: '2:05 - 4th', situation: { period: 4, clock: '2:05' }, drive: null })]);
  assert.equal(h.nodes('asb-drive').length, 0);
});

test('scoreboard situation renders a fallback field when ESPN drive summary is unavailable', () => {
  const h = harness();
  h.api.render(h.host, [game({ detail: '5:47 - 3rd', situation: { period: 3, clock: '5:47',
    possession: 'away', possession_text: 'NE 39', down_distance: '1st & 10' } })]);
  assert.equal(h.nodes('asb-drive').length, 1);
  assert.equal(h.nodes('asb-drive-facts')[0].textContent, '1st & 10 · NE 39');
});
test('drive bar is left out when the start of the drive is unknown', () => {
  const h = harness();
  h.api.render(h.host, [game({ detail: '2:12 - 4th', situation: { period: 4, clock: '2:12' },
    drive: { team_side: 'away', team_abbr: 'NE', down_distance: '1st & 10', spot: 'NE 39', ball_x: 39, first_down_x: 49, distance: 10 } })]);
  assert.equal(h.nodes('asb-ball-marker')[0].attributes.style, 'left:41.18%');
  assert.equal(h.nodes('asb-drive-progress').length, 0);
  assert.equal(h.nodes('asb-drive-team')[0].textContent, 'NE');  // no logo: the abbreviation stands in
});
test('quarter labels read 1st 2nd 3rd 4th and overtime stays OT', () => {
  const h = harness();
  for (const [period, label] of [[1, '1st'], [2, '2nd'], [3, '3rd'], [4, '4th'], [5, 'OT'], [6, 'OT2']]) {
    h.api.render(h.host, [game({ detail: '9:58', situation: { period, clock: '9:58' } })]);
    assert.equal(h.nodes('asb-clock')[0].textContent, '9:58 · ' + label);
  }
});

test('bet strip: pick and margin, no state pill and no ATS explanation line', () => {
  const h = harness();
  h.api.render(h.host, [game({ detail: '0:00 - 2nd', away_abbr: 'PIT', home_abbr: 'CIN', away_score: 3, home_score: 24,
    bet_side: 'home', market: 'spread', line: -4.5 })]);
  assert.equal(h.nodes('asb-bet-pick')[0].textContent, 'CIN -4.5');
  assert.equal(h.nodes('asb-bet-state').length, 0);  // no "ĐANG THẮNG" pill: the colour says it
  assert.equal(h.nodes('asb-bet-margin')[0].textContent, '16.5');
  assert.equal(h.nodes('asb-bet-ats').length, 0);
});

test('an explicitly empty play list renders the score without a bet strip', () => {
  const h = harness();
  h.api.render(h.host, [game({ plays: [], market: 'spread', bet_side: 'away', line: 10 })]);
  assert.equal(h.nodes('asb-score').length, 2);
  assert.equal(h.nodes('asb-bet').length, 0);
});

test('one live game keeps every distinct spread and total bet strip', () => {
  const h = harness();
  h.api.render(h.host, [game({ plays: [
    { market: 'spread', bet_side: 'away', line: 10, pick: 'MICH' },
    { market: 'total', bet_side: 'over', line: 37.5, pick: 'Over' },
  ] })]);
  assert.deepEqual(h.nodes('asb-bet-pick').map((n) => n.textContent), ['NE +10', 'Over 37.5']);
  assert.equal(h.nodes('asb-bets').length, 1);
});
test('the halftime line stays visibly locked once the 2nd half starts', () => {
  const h = harness();
  const g = { away_abbr: 'PIT', home_abbr: 'CIN', second_half: { away: -1.5, home: 1.5, total: 23.5 } };
  h.api.render(h.host, [game(g)]);
  assert.equal(h.nodes('asb-2h')[0].textContent, '⏱ 2H · PIT -1.5 · CIN +1.5 · Total 23.5');
  h.api.render(h.host, [game({ ...g, detail: '15:00 - 3rd', situation: { period: 3, clock: '15:00' } })]);
  assert.equal(h.nodes('asb-2h').length, 1);
  assert.match(h.nodes('asb-2h-label')[0].textContent, /🔒 2H/);
});
test('an inferred second-half line is visibly marked as approximate', () => {
  const h = harness();
  h.api.render(h.host, [game({ away_abbr: 'BALL', home_abbr: 'OHIO', second_half: { away: 7.5, home: -7.5, total: 26.5, implied: true } })]);
  const row = h.nodes('asb-2h')[0];
  assert.equal(row.textContent, '⏱ ≈2H · BALL +7.5 · OHIO -7.5 · Total 26.5');
  assert.match(row.attributes.title, /suy ra/);
  assert.match(row.attributes['aria-label'], /Line hiệp 2 suy ra/);
});

test('team names: ESPN logo and nickname replace the long name; full name until ESPN data arrives', () => {
  const h = harness();
  const logo = 'https://a.espncdn.com/i/teamlogos/nfl/500/scoreboard/pit.png';
  h.api.render(h.host, [game({ detail: '12:15 - 3rd', away_name: 'Pittsburgh Steelers', home_name: 'Cincinnati Bengals', away_abbr: 'PIT', home_abbr: 'CIN',
    situation: { period: 3, clock: '12:15', away_nick: 'Steelers', away_logo: logo, home_nick: 'Bengals', home_logo: 'http://evil.example/cin.png' } })]);
  const names = h.nodes('asb-name').map((n) => n.textContent);
  assert.deepEqual(names, ['Steelers', 'Bengals']);
  const logos = h.nodes('asb-logo');
  assert.equal(logos.length, 1);
  assert.equal(logos[0].attributes.src, logo);
  h.api.render(h.host, [game({ detail: '12:15 - 3rd', away_name: 'Pittsburgh Steelers', home_name: 'Cincinnati Bengals', situation: { period: 3, clock: '12:15' } })]);
  assert.deepEqual(h.nodes('asb-name').map((n) => n.textContent), ['Pittsburgh Steelers', 'Cincinnati Bengals']);
});
test('live ESPN odds show only the market and side of the play, using American decimals', () => {
  const h = harness(), market = {
    provider: 'DraftKings - Live Odds',
    spread: { away: { line: 6.5, odds: -112 }, home: { line: -6.5, odds: -108 } },
    total: { line: 44.5, over_odds: -110, under_odds: -112 },
  };
  const playing = { detail: '5:47 - 2nd', situation: { period: 2, clock: '5:47' }, live_odds: market };
  h.api.render(h.host, [game({ ...playing, away_abbr: 'PIT', home_abbr: 'CIN', market: 'spread', bet_side: 'home', line: -4.5 })]);
  let row = h.nodes('asb-live-odds')[0];
  assert.equal(row.textContent, '📡CIN -6.5 (-108)');
  assert.match(row.attributes['aria-label'], /Live odds CIN -6\.5 -108 qua ESPN/);
  h.api.render(h.host, [game({ ...playing, market: 'total', bet_side: 'under', line: 46.5 })]);
  row = h.nodes('asb-live-odds')[0];
  assert.equal(row.textContent, '📡Under 44.5 (-112)');
  assert.ok(!row.textContent.includes('CIN'));
  h.api.render(h.host, [game({ ...playing, market: 'ml', bet_side: 'home', line: null })]);
  assert.equal(h.nodes('asb-live-odds').length, 0);
});
test('live clock pulses in step with the TV dot; halftime and final clocks stay still', () => {
  const h = harness();
  h.api.render(h.host, [game({ detail: '1:14 - 3rd', situation: { period: 3, clock: '1:14' } })]);
  const clock = h.nodes('asb-clock')[0];
  assert.ok(clock.className.split(' ').includes('asb-live-clock'));
  assert.equal(clock.attributes.style, `animation-delay:-${BASE % 2400}ms`);  // same phase as every other pulse on the page
  assert.equal(h.api.pulseDelay(), `-${BASE % 2400}ms`);
  h.api.render(h.host, [game()]);
  assert.ok(!h.nodes('asb-clock')[0].className.split(' ').includes('asb-live-clock'));
  h.api.render(h.host, [game({ state: 'final' })]);
  assert.ok(!h.nodes('asb-clock')[0].className.split(' ').includes('asb-live-clock'));
});

test('bet strip: the pick in the state colour, the margin pulsing beside it while live; still at final', () => {
  const h = harness();
  const bet = { away_abbr: 'PIT', home_abbr: 'CIN', bet_side: 'home', market: 'spread', line: -4.5 };
  h.api.render(h.host, [game({ ...bet, detail: '13:02 - 4th', away_score: 3, home_score: 31, situation: { period: 4, clock: '13:02' } })]);
  let strip = h.nodes('asb-bet')[0];
  assert.ok(strip.className.split(' ').includes('asb-bet-win'));
  assert.equal(strip.attributes['aria-label'], 'CIN -4.5 đang thắng 23.5');
  let margin = h.nodes('asb-bet-margin')[0];
  assert.equal(margin.textContent, '23.5');
  assert.ok(margin.className.split(' ').includes('asb-bet-flash'));
  assert.equal(margin.attributes.style, `animation-delay:-${BASE % 2400}ms`);  // same rhythm as the clock and the TV dot
  h.api.render(h.host, [game({ ...bet, detail: '13:02 - 4th', away_score: 21, home_score: 17, situation: { period: 4, clock: '13:02' } })]);
  strip = h.nodes('asb-bet')[0];
  assert.ok(strip.className.split(' ').includes('asb-bet-loss'));
  assert.equal(strip.attributes['aria-label'], 'CIN -4.5 đang thua 8.5');
  h.api.render(h.host, [game({ ...bet, state: 'final', away_score: 3, home_score: 31 })]);
  margin = h.nodes('asb-bet-margin')[0];
  assert.ok(!margin.className.split(' ').includes('asb-bet-flash'));
  assert.equal(h.nodes('asb-bet')[0].attributes['aria-label'], 'CIN -4.5 thắng 23.5');
});

test('live NBA renders the latest ESPN shot on a stable full court and patches it in place', () => {
  const h = harness(), visual = {
    play_id:'4',team_side:'home',team_abbr:'LAL',team_logo:'https://a.espncdn.com/i/teamlogos/nba/500/lal.png',
    made:true,points_attempted:3,label:'3PT Shot Made',text:'LeBron James makes 25-foot three point jumper.',
    clock:'5:25',period:2,court_x:78.72,court_y:50,hoop_side:'right',
    run:{team_side:'home',team_abbr:'LAL',points:8,seconds:45},
    win_probability:{team_side:'home',team_abbr:'LAL',pct:61.7},
  };
  const base={league:'nba',detail:'5:25 - 2nd',away_abbr:'CHA',home_abbr:'LAL',away_name:'Charlotte Hornets',home_name:'Los Angeles Lakers',
    away_score:42,home_score:50,situation:{period:2,clock:'5:25',away_color:'#1d1160',home_color:'#552583'},nba_visual:visual};
  h.api.render(h.host,[game(base)]);
  const card=h.nodes('asb-card')[0];
  assert.equal(h.nodes('asb-nba-visual').length,1);
  assert.equal(h.nodes('asb-court').length,1);
  assert.equal(h.nodes('asb-shot-arc').length,1);
  assert.equal(h.nodes('asb-shot-marker').length,1);
  assert.equal(h.nodes('asb-nba-wp')[0].textContent,'WP LAL 61.7%');
  assert.equal(h.nodes('asb-nba-run')[0].textContent,'↑ LAL 8–0 · 0:45');
  assert.match(h.nodes('asb-nba-play')[0].textContent,/LeBron James/);
  h.api.render(h.host,[game({...base,detail:'5:02 - 2nd',nba_visual:{...visual,play_id:'6',made:false,label:'Missed 3PT',clock:'5:02',
    text:'LaMelo Ball misses 27-foot three point jumper.',team_side:'away',team_abbr:'CHA',team_logo:null,court_x:22,court_y:38,hoop_side:'left',run:null}})]);
  assert.equal(h.nodes('asb-card')[0],card);
  assert.equal(h.nodes('asb-nba-visual').length,1);
  assert.ok(h.nodes('asb-nba-visual')[0].className.includes('asb-shot-missed'));
  assert.equal(h.nodes('asb-shot-x').length,1);
  assert.match(h.nodes('asb-nba-play')[0].textContent,/LaMelo Ball/);
});

// Live cards collapse (owner request, Dec 2026): compact = clock, both teams and scores, bet strips; ▾ opens the
// graphics. Cards without the flag (Today's results) stay complete and have no toggle.
test('a compact live card keeps the score and bets, and ▾ opens the quarters and graphics', () => {
  const live = game({ detail: '7:00 - 3rd', bet_side: 'home', market: 'spread', line: -3.5,
    situation: { period: 3, clock: '7:00', possession: 'home', possession_text: 'NE 30', down_distance: '1st & 10' } });
  const h = harness();
  h.api.render(h.host, [{ ...live, collapsed: true }]);
  const card = h.nodes('asb-card')[0];
  assert.ok(card.className.split(' ').includes('asb-collapsed'));
  const toggle = h.nodes('asb-toggle')[0];
  assert.equal(toggle.textContent, '▾');
  assert.equal(toggle.attributes['aria-expanded'], 'false');
  assert.equal(h.nodes('asb-score').length, 2);
  assert.equal(h.nodes('asb-bet').length, 1);
  for (const graphic of ['asb-quarters', 'asb-situation', 'asb-drive', 'asb-live-odds', 'asb-2h', 'asb-abbr'])
    assert.equal(h.nodes(graphic).length, 0, graphic);
  h.api.render(h.host, [{ ...live, collapsed: false }]);            // the same card, opened in place
  assert.equal(h.nodes('asb-card').length, 1);
  assert.ok(!h.nodes('asb-card')[0].className.split(' ').includes('asb-collapsed'));
  assert.equal(h.nodes('asb-toggle')[0].attributes['aria-expanded'], 'true');
  assert.equal(h.nodes('asb-situation').length, 1);
  assert.equal(h.nodes('asb-quarters').length, 1);
});
test('a card without the collapse flag is complete and has no toggle', () => {
  const h = harness(); h.api.render(h.host, [game()]);
  assert.equal(h.nodes('asb-toggle').length, 0);
  assert.ok(!h.nodes('asb-card')[0].className.split(' ').includes('asb-collapsed'));
});

test('the tracked-only 2H forecast sits under the 2H line in the same form', () => {
  const h = harness();
  const forecast = { away_2h: 9.56, home_2h: 15.34, spread_home_2h: -5.79, total_2h: 24.9, away_plays_1h: 39, home_plays_1h: 42 };
  h.api.render(h.host, [game({ away_abbr: 'ECU', home_abbr: 'SC', second_half: { away: 8.5, home: -8.5, total: 27.5 },
    half_projection: forecast })]);
  assert.equal(h.nodes('asb-2h')[0].textContent, '⏱ 2H · ECU +8.5 · SC -8.5 · Total 27.5');
  const row = h.nodes('asb-2h-forecast')[0];
  assert.equal(row.textContent, '🧪 2H · ECU 9.6 – SC 15.3 · SC -5.8 · Total 24.9');
  assert.match(row.attributes.title, /chỉ theo dõi.*ECU 39 · SC 42/);
  const card = h.nodes('asb-card')[0];
  assert.ok(card.children.indexOf(h.nodes('asb-2h')[0]) < card.children.indexOf(row));   // right under the 2H line
  h.api.render(h.host, [game({ away_abbr: 'ECU', home_abbr: 'SC', half_projection: { ...forecast, spread_home_2h: 2 } })]);
  assert.match(h.nodes('asb-2h-forecast')[0].textContent, /· ECU -2 ·/);      // the away team favored after the break
  h.api.render(h.host, [game({ away_abbr: 'ECU', home_abbr: 'SC', half_projection: { away_2h: null } })]);
  assert.equal(h.nodes('asb-2h-forecast').length, 0);
});
