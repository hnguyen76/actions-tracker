const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.resolve(__dirname, '../../src/actions_tracker/templates/index.html'), 'utf8');
const schedule = html.slice(html.indexOf('  const fixtureStatusLabels'), html.indexOf('  // game-day decision:'));
const tr = (value, vars = {}) => String(value).replace(/\{(\w+)\}/g, (_, key) => vars[key]);

function element(tag, attrs = {}, ...children) {
  return {
    tag, attrs, children: children.filter(Boolean), listeners: {}, open: false,
    classList: { contains: (className) => (attrs.class || '').split(' ').includes(className) },
    get textContent() { return [attrs.text, ...this.children.map(child => child.textContent || child)].filter(Boolean).join(' '); },
    append(...items) { this.children.push(...items.filter(Boolean)); },
    replaceChildren(...items) { this.children = items; },
    setAttribute(name, value) { attrs[name] = value; },
    addEventListener(type, fn) { this.listeners[type] = fn; },
  };
}

function dashboard(sources = {}) {
  const list = element('div'), host = element('section'), charts = [];
  const context = {
    tr, document: { getElementById: id => id === 'today-fixtures' ? host : list },
    el: element, scoreOf: () => null, leagueName: value => value.toUpperCase(),
    splitTime: String, num: String, numberFormat: () => ({ format: String }), T: () => [], state: {day:'2026-12-08'},
    crowdDetails(markets, key, open) {
      charts.push({markets, key, open});
      return element('details', {text:'SPLIT CHART'});
    },
    signalText: row => JSON.stringify(row.signal_args),
    playerComparison: () => null,
    detailBlock: (key, value) => element('section', {}, key, value),
    LABEL: {over:'Over', under:'Under'}, MARKET_LABEL: {spread:'Spread', ml:'Moneyline', total:'Total'},
    venueDetails: () => '', expertCommentsCell: () => element('span', {class:'news-empty'}),
    matchNewsCell() {}, atsPicksCell() {}, mediaPicksCell() {}, playoffContextCell() {}, weatherCell() {},
    ...sources,
  };
  const api = vm.runInNewContext(schedule + '\n({renderTodayFixtures, fixtureScore, fixtureExpertText, historicalMarkets, fixtureHistory, addTop10Watches})', context);
  return { api, list, host, charts };
}

// Season numbers sit in a folded "Số liệu mùa · ESPN" section, built when it is opened.
function openSeason(row) {
  const season = row.children[1].children.find(item => item.classList?.contains('fixture-season'));
  season.open = true;
  season.listeners.toggle();
  return season;
}

function game(id, league, start, overrides = {}) {
  return {game_id:id, league, et_date:'2026-12-08', start_time:start, state:'scheduled',
    away_name:'Away ' + id, home_name:'Home ' + id, away_abbr:'A', home_abbr:'H',
    markets:['spread', 'total', 'ml'].map(market => ({market, splits:{}, experts:[], issued:null, lines:[]})), ...overrides};
}

test('an entire slate remains browsable without picks; charts and player details are lazy per fixture', () => {
  const {api, list, host, charts} = dashboard();
  const first = game(1, 'ncaaf', '2026-12-08T22:00:00Z');
  const second = game(2, 'nba', '2026-12-09T02:00:00Z');
  const third = game(3, 'nfl', '2026-12-09T03:00:00Z', {player_rankings_checked_at:'2026-12-08T13:15:00Z'});
  api.renderTodayFixtures([second, first, third], '2026-12-08');
  assert.equal(host.hidden, false);
  assert.deepEqual(list.children.map(row => row.children[0].children[0].attrs.text), ['NCAAF', 'NBA', 'NFL']);
  assert.equal(charts.length, 0);
  assert.ok(list.children.every(row => row.children.length === 1));
  assert.match(list.children[1].textContent, /Chưa có picks xác minh/);
  const row = list.children[1];
  row.open = true;
  row.listeners.toggle();
  assert.equal(charts.length, 1);
  assert.equal(charts[0].key, 'fixture:nba:2');
  assert.equal(charts[0].open, true);
  assert.deepEqual(Array.from(charts[0].markets, m => m.market), ['spread', 'total', 'ml']);
  assert.ok(charts[0].markets.every(m => m.away_abbr === 'A' && m.home_abbr === 'H' && m.league === 'nba'));
  assert.doesNotMatch(row.textContent, /Không có dữ liệu top 10/);      // folded until opened
  openSeason(row);
  assert.match(row.textContent, /Không có dữ liệu top 10/);
  assert.doesNotMatch(row.textContent, /Kèo đã phát/);
  row.open = false;
  row.listeners.toggle();
  row.open = true;
  row.listeners.toggle();
  assert.equal(charts.length, 1);
  const verified = list.children[2];
  verified.open = true;
  verified.listeners.toggle();
  openSeason(verified);
  assert.match(verified.textContent, /Chưa có cầu thủ của hai đội trong top 10/);
  assert.match(verified.textContent, /2026-12-08T13:15:00Z/);
});

test('Top 10 adds a watch without expert picks and preserves an opposite issued spread', () => {
  const {api, list} = dashboard({lineFmt: n => '+' + n, inRangeAhead: () => true});
  const first = game(1, 'nfl', '2026-12-08T22:00:00Z', {top10_watch:'away'});
  first.markets[0].lines = [{side:'away', line:3.5}];
  const second = game(2, 'nba', first.start_time, {top10_watch:'home', top10_public_side:'home'});
  const live = game(3, 'ncaaf', first.start_time, {top10_watch:'away', state:'live'});
  const plays = [{game_id:2, market:'spread', action:'mine', pick:'A -4', stake_u:1}];
  api.addTop10Watches(plays, [first, second, live]);
  assert.equal(plays.length, 2);
  assert.equal(plays[0].pick, 'A -4');
  assert.equal(plays[0].watchGame.top10_watch, 'home');
  assert.equal(plays[1].action, 'watch');
  assert.equal(plays[1].pick, 'A +3.5');
  api.renderTodayFixtures([first, second], first.et_date);
  assert.match(list.textContent, /Top 10 ngược phía public\s+·\s+A \+3\.5/);
  assert.match(list.textContent, /Top 10 cùng phía public\s+·\s+H/);
});

test('fixture scores display confirmed zeroes, honor final and suspended states, and do not invent scores', () => {
  let latest = null;
  const {api} = dashboard({scoreOf: () => latest});
  const time = '2026-12-09T02:00:00Z';
  const old = { state:'live', away_score:0, home_score:12, detail:'Q2', updated_at:time };
  assert.equal(api.fixtureScore(old), 'Đang đá · 0–12 · Q2');
  latest = {...old, home_score:7, updated_at:'2026-12-09T01:00:00Z'};
  assert.equal(api.fixtureScore(old), 'Đang đá · 0–12 · Q2');
  assert.equal(api.fixtureScore({...old, state:'final'}), 'Đã kết thúc · 0–12');
  assert.equal(api.fixtureScore({...old, state:'suspended'}), 'Tạm dừng · 0–12');
  latest = null;
  assert.equal(api.fixtureScore({state:'scheduled', start_time:'2020-01-01T00:00:00Z', away_score:0, home_score:0}), 'Chờ cập nhật tỷ số');
  assert.equal(api.fixtureScore({state:'scheduled', start_time:'2099-01-01T00:00:00Z', away_score:0, home_score:0}), 'Chưa bắt đầu');
});

test('pick and unit counts retain side identity, known zero and missing-unit data', () => {
  const {api} = dashboard();
  const market = {market:'spread', experts:[{side:'home', count:0, units:0, missing:0}, {side:'away', count:3, units:1.5, missing:1}]};
  assert.deepEqual(JSON.parse(api.fixtureExpertText({away_abbr:'ATL', home_abbr:'BOS'}, market)), {
    a_label:'ATL', a_count:3, a_units:1.5, a_missing:1, b_label:'BOS', b_count:0, b_units:0, b_missing:0,
  });
  assert.equal(api.fixtureExpertText({}, {market:'ml', experts:[]}), '');
});

test("five-game history grades the chosen team's closing spread and displays the winner's moneyline", () => {
  const { api } = dashboard();
  const event = { id: "401", homeTeamScore: "107", awayTeamScore: "98" };
  const competition = { id: "401", status: { type: { completed: true } },
    competitors: [{ homeAway: "home", team: { abbreviation: "ATL" } }] };
  const summary = { header: { competitions: [competition] }, pickcenter: [{
    provider: { name: "DraftKings" }, pointSpread: {
      home: { close: { line: "+1.5" } }, away: { close: { line: "-1.5" } },
    }, total: { over: { close: { line: "o226.5" } } },
    moneyline: { home: { close: { odds: "-103" } } },
  }] };
  const home = api.historicalMarkets(summary, event, "home");
  assert.equal(home.spread, "+1.5 W");
  assert.equal(home.total, "U 226.5");
  assert.equal(home.moneyline, "ATL -103");
  assert.equal(api.historicalMarkets(summary, event, "away").spread, "-1.5 L");
  competition.status.type.completed = false;
  assert.equal(api.historicalMarkets(summary, event, "home").spread, undefined);
});

test("five-game tabs follow the fixture's away-at-home order and load the selected team's results", async () => {
  const matchup = {
    header: { competitions: [{ competitors: [
      { homeAway: "home", team: { id: "9" } }, { homeAway: "away", team: { id: "15" } },
    ] }] },
    lastFiveGames: [
      { team: { id: "9" }, events: [{ id: "903", gameDate: "2026-12-06T19:00:00Z",
        atVs: "vs", opponent: { abbreviation: "BUF" }, gameResult: "L", score: "37-40",
        homeTeamId: "9", awayTeamId: "2", homeTeamScore: "37", awayTeamScore: "40" }] },
      { team: { id: "15" }, events: [{ id: "904", gameDate: "2026-12-06T19:00:00Z",
        atVs: "@", opponent: { abbreviation: "NYJ" }, gameResult: "W", score: "24-14",
        homeTeamId: "20", awayTeamId: "15", homeTeamScore: "14", awayTeamScore: "24" }] },
    ],
  };
  const { api } = dashboard({ AbortController, setTimeout, clearTimeout, localeTag: () => "en-US",
    fetch: async (url) => ({ ok: true, json: async () => url.endsWith("=800") ? matchup : {} }),
  });
  const history = api.fixtureHistory(game(1, "nfl", "2026-12-08T22:00:00Z",
    { espn_event_id: "800", away_name: "Miami Dolphins", home_name: "Green Bay Packers" }));
  const [, tabs, results] = history.panel.children;
  assert.deepEqual(tabs.children.map((button) => button.attrs.text), ["Miami Dolphins", "Green Bay Packers"]);
  await history.draw();
  assert.equal(tabs.children[0].attrs["aria-pressed"], "true");
  assert.match(results.textContent, /@NYJ W 24-14/);
  tabs.children[1].listeners.click();
  await new Promise(setImmediate);
  assert.equal(tabs.children[1].attrs["aria-pressed"], "true");
  assert.match(results.textContent, /BUF L 37-40/);
});

function comparisonPanel(league, technique, state = 'scheduled') {
  const {api, list} = dashboard({PLAYER_RANK_CATEGORY: {}, splitPct: value => value + '%', numberFormat: (max, min = max) =>
    new Intl.NumberFormat('en-US', {maximumFractionDigits:max, minimumFractionDigits:min})});
  api.renderTodayFixtures([game(1, league, '2026-12-27T01:00:00Z',
    {technique, state, away_abbr:'WAS', home_abbr:'MIN'})], '2026-12-26');
  const details = list.children[0];
  details.open = true;
  details.listeners.toggle();
  return openSeason(details).children.find(item => item.classList?.contains('football-comparison'));
}

test('football game info pairs all eight metrics by side and computes the exact pregame spread and total', () => {
  const away = {side:'away', team:'WSH', per_game:{
    totalPointsPerGame:22, yardsPerGame:338.1, passingYardsPerGame:214.9, rushingYardsPerGame:123.3,
    totalPointsPerGameAllowed:23.4, yardsPerGameAllowed:362.7, passingYardsPerGameAllowed:261.6, rushingYardsPerGameAllowed:101.1,
  }};
  const home = {side:'home', team:'MIN', per_game:{
    totalPointsPerGame:19.9, yardsPerGame:317.2, passingYardsPerGame:214.6, rushingYardsPerGame:102.6,
    totalPointsPerGameAllowed:16.3, yardsPerGameAllowed:305.4, passingYardsPerGameAllowed:195.6, rushingYardsPerGameAllowed:109.9,
  }};
  const panel = comparisonPanel('nfl', [home, away]);
  const [, tables, projection, explanation] = panel.children;
  const rows = tables.children.flatMap(table => {
    const [header, body] = table.children;
    assert.deepEqual(header.children[0].children.slice(1).map(cell => cell.textContent), ['WAS', 'MIN']);
    return body.children;
  });
  assert.deepEqual(rows.map(row => row.attrs['data-stat']), Object.keys(away.per_game));
  for (const row of rows) {
    const key = row.attrs['data-stat'];
    const [, a, h] = row.children;
    assert.equal(Number(a.textContent), away.per_game[key]);
    assert.equal(Number(h.textContent), home.per_game[key]);
    const awayBetter = key.endsWith('Allowed') ? away.per_game[key] < home.per_game[key] : away.per_game[key] > home.per_game[key];
    assert.equal(a.classList.contains('stat-best'), awayBetter);
    assert.equal(h.classList.contains('stat-best'), !awayBetter);
  }
  assert.match(projection.textContent, /WAS 19\.15 – MIN 21\.65 Spread dự kiến MIN -2\.5 Total dự kiến 40\.8/);
  assert.match(explanation.textContent, /WAS = \(22\.0 \+ 16\.3\) ÷ 2 = 19\.15/);
  assert.match(explanation.textContent, /Spread MIN = 19\.15 − 21\.65 = -2\.5/);
  assert.match(explanation.textContent, /Total = 19\.15 \+ 21\.65 = 40\.8/);
  assert.match(explanation.textContent, /MIN = \(19\.9 \+ 23\.4\) ÷ 2 = 21\.65/);
});

test('with ESPN win chances the spread comes from them, the total from the scoring averages, and the fold shows both with their error', () => {
  const pair = (awayWin, homeWin) => [
    {side:'away', team:'WSH', espn_win_pct:awayWin, per_game:{totalPointsPerGame:22, totalPointsPerGameAllowed:23.4}},
    {side:'home', team:'MIN', espn_win_pct:homeWin, per_game:{totalPointsPerGame:19.9, totalPointsPerGameAllowed:16.3}},
  ];
  // NFL: 6.5 points per unit of log-odds; 61.9 of 99.9 (ESPN keeps a tie chance) = 62.0% -> 6.5 x ln(0.62 / 0.38) = 3.2
  const [, , projection, explanation] = comparisonPanel('nfl', pair(38, 61.9)).children;
  assert.match(projection.textContent, /WAS 18\.8 – MIN 22\.0 Spread dự kiến MIN -3\.2 Total dự kiến 40\.8/);
  assert.match(explanation.textContent, /Spread MIN: ESPN 62\.0% → -3\.2/);
  assert.match(explanation.textContent, /Total = \(22\.0 \+ 16\.3 \+ 19\.9 \+ 23\.4\) ÷ 2 = 40\.8/);
  assert.match(explanation.textContent, /WAS = \(40\.8 − 3\.2\) ÷ 2 = 18\.8/);
  assert.match(explanation.textContent, /MIN = \(40\.8 \+ 3\.2\) ÷ 2 = 22\.0/);
  assert.match(explanation.textContent, /Sai số trung bình mùa 2026: Spread 9\.2 \(line 8\.9\) · Total 11\.0 \(line 10\.2\)/);
  // the away side favoured, an even game, a certain one (capped at 99.5%), and each league's own scale
  assert.match(comparisonPanel('nfl', pair(70, 30)).textContent, /WAS 23\.2 – MIN 17\.7 Spread dự kiến WAS -5\.5 /);
  assert.match(comparisonPanel('nfl', pair(50, 50)).textContent, /WAS 20\.4 – MIN 20\.4 Spread dự kiến PK .*Spread: ESPN 50\.0% → PK/);
  assert.match(comparisonPanel('ncaaf', pair(0, 100)).textContent, /Spread dự kiến MIN -40\.8 .*ESPN 100\.0% → -40\.8.*Spread 12\.3 \(line 11\.8\)/);
  assert.match(comparisonPanel('ncaaf', pair(38, 61.9)).textContent, /Spread dự kiến MIN -3\.8 /);
  // no ESPN number for one side: the scoring-average formula as before
  for (const wins of [[null, 61.9], [38, undefined], [NaN, NaN], [0, 0]])
    assert.match(comparisonPanel('nfl', pair(...wins)).textContent, /WAS 19\.15 – MIN 21\.65 Spread dự kiến MIN -2\.5 .*WAS = \(22\.0 \+ 16\.3\) ÷ 2 = 19\.15/);
});

test('college projections use only scoring averages, preserve zeroes, handle PK and stay isolated from other leagues', () => {
  const pair = (a, b, c, d) => [
    {side:'away', per_game:{totalPointsPerGame:a, totalPointsPerGameAllowed:b}},
    {side:'home', per_game:{totalPointsPerGame:c, totalPointsPerGameAllowed:d}},
  ];
  const teams = pair(19.9, 16.3, 26.5, 24.5);
  const live = comparisonPanel('ncaaf', teams, 'live');
  assert.match(live.textContent, /WAS 22\.2 – MIN 21\.4 Spread dự kiến WAS -0\.8 Total dự kiến 43\.6/);
  assert.match(comparisonPanel('ncaaf', pair(0, 0, 0, 0), 'final').textContent, /Spread dự kiến PK Total dự kiến 0\.0/);
  assert.match(comparisonPanel('nfl', pair(20.1, 19.9, 20.2, 20)).textContent, /Spread dự kiến PK/);
  assert.equal(comparisonPanel('soccer', teams), undefined);
  assert.doesNotMatch(comparisonPanel('nba', teams).textContent, /Spread dự kiến|yards/);
  for (const partial of [[], teams.slice(1), pair(15, null, 20, 21), pair(12, 10, '—', 22), pair(10, 12, 23, NaN)]) {
    const panel = comparisonPanel('nfl', partial);
    assert.match(panel.textContent, /Chưa đủ số liệu điểm để dự báo/);
    assert.doesNotMatch(panel.textContent, /Spread dự kiến|Total dự kiến|NaN/);
    assert.ok(panel.children[1].children.every(table => table.children[1].children.every(row =>
      row.children.every(cell => !cell.classList.contains('stat-best')) || row.children.every(cell => cell.textContent !== '—'))));
  }
});

test('NBA uses ESPN scoring averages, compares NBA stats by direction, and keeps the scheduled sides', () => {
  const away = {side:'away', team:'WSH', per_game:{
    avgPoints:108.4, fieldGoalPct:45, threePointFieldGoalPct:37.5, avgAssists:25.6,
    avgPointsAgainst:116.1, avgRebounds:41, avgSteals:8.4, avgBlocks:4.4, avgTeamTurnovers:0.6, avgTotalTurnovers:16.2,
  }};
  const home = {side:'home', team:'MIN', per_game:{
    avgPoints:113.5, fieldGoalPct:46, threePointFieldGoalPct:36, avgAssists:25.6,
    avgPointsAgainst:113.1, avgRebounds:45, avgSteals:7.3, avgBlocks:4.1, avgTeamTurnovers:0.9, avgTotalTurnovers:12.9,
  }};
  for (const state of ['scheduled', 'live', 'final']) {
    const panel = comparisonPanel('nba', [home, away], state);
    const [, tables, projection, explanation] = panel.children;
    const rows = tables.children.flatMap(table => {
      const [header, body] = table.children;
      assert.deepEqual(header.children[0].children.slice(1).map(cell => cell.textContent), ['WAS', 'MIN']);
      return body.children;
    });
    assert.deepEqual(rows.map(row => row.attrs['data-stat']), Object.keys(away.per_game).filter(key => key !== 'avgTeamTurnovers'));
    for (const row of rows) {
      const key = row.attrs['data-stat'];
      const [, a, h] = row.children;
      const suffix = key.endsWith('Pct') ? '%' : '';
      assert.equal(a.textContent, away.per_game[key] + suffix);
      assert.equal(h.textContent, home.per_game[key] + suffix);
      const diff = (away.per_game[key] - home.per_game[key]) * (['avgPointsAgainst','avgTotalTurnovers'].includes(key) ? -1 : 1);
      assert.equal(a.classList.contains('stat-best'), diff > 0);
      assert.equal(h.classList.contains('stat-best'), diff < 0);
    }
    assert.doesNotMatch(panel.textContent, /yards|NaN/);
    assert.match(projection.textContent, /WAS 110\.75 – MIN 114\.8 Spread dự kiến MIN -4\.05 Total dự kiến 225\.55/);
    assert.match(explanation.textContent, /WAS = \(108\.4 \+ 113\.1\) ÷ 2 = 110\.75/);
    assert.match(explanation.textContent, /MIN = \(113\.5 \+ 116\.1\) ÷ 2 = 114\.8/);
  }
});

test('NBA missing averages never imply zero and other missing stats do not block the forecast', () => {
  const pair = (a, b, c, d) => [
    {side:'away', per_game:{avgPoints:a, avgPointsAgainst:b, fieldGoalPct:45}},
    {side:'home', per_game:{avgPoints:c, avgPointsAgainst:d, fieldGoalPct:101}},
  ];
  const pk = comparisonPanel('nba', pair(110.1,109.9,110.2,110));
  assert.match(pk.textContent, /Spread dự kiến PK Total dự kiến 220\.1/);
  const fg = pk.children[1].children[0].children[1].children[1];
  assert.equal(fg.children[2].textContent, '—');
  assert.ok(!fg.children[1].classList.contains('stat-best'));
  assert.match(comparisonPanel('nba',pair(122,108,106,114)).textContent, /WAS -11\.0 Total dự kiến 225\.0/);
  for (const partial of [[], pair(106, 110, 100, 114).slice(1), pair(100, null, 99, 108),
    pair(100, 115, '—', 111), pair(-1, 115, 98, 111), pair(105, 104, 99, NaN)]) {
    const panel = comparisonPanel('nba', partial);
    assert.match(panel.textContent, /Chưa đủ số liệu điểm để dự báo/);
    assert.doesNotMatch(panel.textContent, /Spread dự kiến|Total dự kiến|NaN/);
  }
});

test('the book, 🧪 the own line and the projection sit side by side, one market per row', () => {
  const {api, list} = dashboard({lineFmt: n => (n > 0 ? '+' : '') + n,
    T: name => name === 'Own_Line_Summary' ? [{league:'ncaaf', games:12, spread_error:11.5, close_spread_error:11, spread_wins:2, spread_losses:3}] : []});
  const lines = (market, rows) => ({market, splits:{}, experts:[], issued:null, lines:rows});
  const card = (overrides) => game(7, 'ncaaf', '2026-12-08T22:00:00Z', {away_abbr:'IOWA', home_abbr:'ND',
    markets:[lines('spread', [{side:'home', line:-10.5}, {side:'away', line:10.5}]),
      lines('total', [{side:'over', line:44.5}, {side:'under', line:44.5}]),
      lines('ml', [{side:'away', odds:310}, {side:'home', odds:-395}])],
    technique:[{side:'away', team:'IOWA', espn_win_pct:26.3, per_game:{totalPointsPerGame:24, totalPointsPerGameAllowed:18}},
      {side:'home', team:'ND', espn_win_pct:73.7, per_game:{totalPointsPerGame:36, totalPointsPerGameAllowed:15.5}}],
    own_line:{spread_home:-8.65, total:42.2, p_home:0.76, ml_home:-315, ml_away:315, basis:'espn'}, ...overrides});
  const box = (row) => { row.open = true; row.listeners.toggle(); return row.children[1].children.find(item => item.attrs.class === 'fixture-lines'); };
  api.renderTodayFixtures([card({})], '2026-12-08');
  const shown = box(list.children[0]);
  const [head, body] = shown.children[0].children;
  assert.deepEqual(head.children[0].children.map(cell => cell.attrs.text), [undefined, 'Nhà cái', '🧪 Line mình', 'Dự kiến']);
  const rows = body.children.map(row => row.children.map(cell => cell.textContent));
  // 7.7 x ln(0.737 / 0.263) = 7.9; total (24 + 15.5 + 36 + 18) / 2 = 46.75
  assert.deepEqual(rows[0], ['Spread', 'ND -10.5', 'ND -8.7', 'ND -7.9']);
  assert.deepEqual(rows[1], ['Total', '44.5', '42.2', '46.75']);
  assert.deepEqual(rows[2], ['ML', 'ND -395 IOWA +310', 'ND -315 IOWA +315', 'ND -280 IOWA +280']);
  const note = shown.children.find(item => item.attrs.class === 'own-line-note');
  assert.match(note.textContent, /chỉ theo dõi.*Lệch line không phải tín hiệu đặt kèo.*2\.6.*12\.5.*12\.1.*55-57.*12.*11\.5.*11.*2-3/);
  // the away side favoured, a pick'em, and no own line yet: the column and its note are left out
  list.children = [];
  api.renderTodayFixtures([card({own_line:{spread_home:3.04, total:null, p_home:0.4, ml_home:150, ml_away:-150}})], '2026-12-08');
  const away = box(list.children[0]).children[0].children[1].children.map(row => row.children[2].textContent);
  assert.deepEqual(away, ['IOWA -3', '–', 'IOWA -150 ND +150']);
  list.children = [];
  api.renderTodayFixtures([card({own_line:null, technique:[]})], '2026-12-08');
  const plain = box(list.children[0]);
  assert.deepEqual(plain.children[0].children[0].children[0].children.map(cell => cell.attrs.text), [undefined, 'Nhà cái']);
  assert.equal(plain.children.some(item => item.attrs.class === 'own-line-note'), false);
});
