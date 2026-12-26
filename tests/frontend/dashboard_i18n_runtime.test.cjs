const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { createI18n } = require('../../src/actions_tracker/templates/static/i18n.js');

const source = fs.readFileSync(path.resolve(__dirname, '../../src/actions_tracker/templates/index.html'), 'utf8');

test('halftime ESPN performance augments WagerHub only for a fresh matching live score', () => {
  const block = source.slice(source.indexOf('  function halftimePerformanceForScore('), source.indexOf('  function scoreboardFixtures('));
  const resolve = vm.runInNewContext(`${block}\n halftimePerformanceForScore`);
  const now = Date.parse('2026-12-05T18:40:00Z');
  const wager = {state: 'live', source: 'WagerHub', away_score: 17, home_score: 21};
  const fresh = {state: 'live', updated_at: '2026-12-05T18:39:55Z', away_score: 17, home_score: 21,
    situation: {is_halftime: true, period: 2}, halftime_performance: {away: {stats: {}}, home: {stats: {}}}};
  assert.ok(resolve(wager, fresh, now));
  assert.equal(resolve({...wager, home_score: 24}, fresh, now), null);
  assert.equal(resolve(wager, {...fresh, updated_at: '2026-12-05T18:39:00Z'}, now), null);
  assert.equal(resolve(wager, {...fresh, situation: {is_halftime: false, period: 3}}, now), null);
  assert.equal(resolve({...wager, state: 'final'}, fresh, now), null);
});

test('runtime table sorting follows the selected locale', () => {
  assert.match(source, /localeCompare\(String\(y\), localeTag\(\), \{ numeric: true \}\)/);
  assert.doesNotMatch(source, /localeCompare\(String\(y\), ["']vi["']/);
});

test('pick table labels only confirmed neutral venues and safely shows the stadium', () => {
  const block = source.slice(source.indexOf('  function neutralVenueFor('), source.indexOf('  // game-day decision:'));
  const venues = [{game_id: 1, neutral_site: 1, venue: 'Ford Field', city: 'Detroit', state: 'MI'},
    {game_id: 2, neutral_site: 0, venue: 'Home Stadium'}, {game_id: 3, neutral_site: null, venue: 'Unknown'}];
  const node = (tag, attrs, ...children) => ({tag, attrs, children: children.filter(Boolean)});
  const render = vm.runInNewContext(`${block}\n matchWithNeutralVenue`, {
    T: () => venues, el: node, leagueName: () => 'NCAAF', tr: text => text === 'Sân trung lập' ? 'Neutral' : text,
  });
  assert.equal(render({game_id: 1, match: 'TOL @ BUFF'}).children[1].attrs.text, 'Neutral · Ford Field · Detroit, MI');
  assert.equal(render({game_id: 2, match: 'A @ B'}).children.length, 1);
  assert.equal(render({game_id: 3, match: 'A @ B'}).children.length, 1);
  assert.equal(render({game_id: 4, match: 'A @ B'}).children.length, 1);
  venues[0].venue = null;
  assert.equal(render({game_id: 1, match: 'A @ B'}).children[1].attrs.text, 'Neutral · Detroit, MI');
  venues[0].city = null; venues[0].state = null;
  assert.equal(render({game_id: 1, match: 'A @ B'}).children[1].attrs.text, 'Neutral');
});

test('consensus verdict localizes the full template and its generated action', () => {
  assert.match(source, /tr\("Dễ dùng nhất: \{pct\}% expert cùng phía → \{action\}"/);
  assert.match(source, /action: tr\(best\.a\.action\)/);
  assert.doesNotMatch(source, /best\.a\.action\.toLowerCase\(\)/);
});

test('pregame signals render structured kinds and retain legacy text fallback', () => {
  assert.match(source, /const SIGNAL_TEMPLATES = Object\.freeze\(/);
  assert.match(source, /function signalText\(signal\)/);
  assert.match(source, /if \(!kind \|\| !args\) return fallback/);
  assert.match(source, /text: signalText\(x\)/);
  assert.equal((source.match(/\$\{signalText\(x\) \|\| "–"\}/g) || []).length, 3,
    'all three archived pregame-signal renderers must use structured localization');
});

test('unverified research lines are not shown as pending or graded', () => {
  const block = source.slice(source.indexOf('  function researchPlay('), source.indexOf('  function researchNote('));
  const node = (tag, attrs, ...children) => ({tag, attrs, children});
  const render = vm.runInNewContext(`${block}\n researchPlay`, {
    el: node, tr: text => text, waitPill: () => ({label: 'pending'}), resultPill: () => ({label: 'graded'}),
    leagueName: value => value, MARKET_LABEL: {spread: 'Spread'}, ln: () => '',
  });
  const result = render({status:'unverified', result:'unverified', league:'ncaaf', match:'WF@MIA', market:'spread'});
  assert.equal(result.children[0].children[1].attrs.text, 'Line chưa xác minh');
});

test('decision source uses actual ESPN/WagerHub label or unverified warning', () => {
  const block = source.slice(source.indexOf('  const decisionLineSource ='), source.indexOf('  const decisionDetail ='));
  const methods = [{game_id: 1, market: 'spread', line_source: 'ESPN'},
    {game_id: 2, market: 'spread', line_source: 'WagerHub'},
    {game_id: 3, market: 'spread', line_source: 'derived', status: 'unverified'},
    {game_id: 4, market: 'spread', line_source: 'owner_correction'}];
  const getSource = vm.runInNewContext(`${block}\n decisionLineSource`, {T: () => methods, tr: x => x});
  assert.equal(getSource({game_id: 1, market: 'spread', action: 'mine'}), 'ESPN');
  assert.equal(getSource({game_id: 2, market: 'spread', action: 'mine'}), 'WagerHub');
  assert.equal(getSource({game_id: 3, market: 'spread', action: 'mine'}), 'Line chưa xác minh');
  assert.equal(getSource({game_id: 4, market: 'spread', action: 'mine'}), 'Line điều chỉnh theo yêu cầu');
  assert.equal(getSource({game_id: 1, market: 'spread', action: 'paper'}), null);
});

test('owner-corrected line source is translated in all supported locales', () => {
  const block = source.slice(source.indexOf('  const decisionLineSource ='), source.indexOf('  const decisionDetail ='));
  const i18n = createI18n({});
  const getSource = vm.runInNewContext(`${block}\n decisionLineSource`, {
    T: () => [{game_id: 4, market: 'spread', line_source: 'owner_correction'}],
    tr: text => i18n.text(text),
  });
  for (const locale of i18n.LOCALES) {
    i18n.setLocale(locale);
    const value = getSource({game_id: 4, market: 'spread', action: 'mine'});
    assert.equal(value, i18n.dictionaries[locale]['Line điều chỉnh theo yêu cầu']);
    assert.ok(value);
  }
});

test('pick and unit signal shows both sides and discloses unavailable units across locales', () => {
  const block = source.slice(source.indexOf('  const SIGNAL_TEMPLATES ='), source.indexOf('  function signalsCell('));
  const i18n = createI18n({});
  const render = vm.runInNewContext(`${block}\n signalText`, {
    tr: (value, vars) => i18n.text(value, vars), localeTag: () => i18n.localeTag(),
  });
  const signal = { signal_kind: 'expert_pick_units', signal_args: JSON.stringify({
    a_label: 'WF', a_count: 12, a_units: 14.37, a_missing: 0,
    b_label: 'MIA', b_count: 4, b_units: 3.09, b_missing: 1,
  }) };
  i18n.setLocale('en');
  assert.match(render(signal), /WF: 12 picks \(75\.0%\) · 14\.37u/);
  assert.match(render(signal), /MIA: 4 picks \(25\.0%\) · 3\.09u \(1 picks missing units\)/);
  assert.doesNotMatch(render(signal), /u \(\d+(?:\.\d+)?%\)/, 'missing units on either side prevent unit percentages');
  const missing = { signal_kind: 'expert_pick_units', signal_args: {
    a_label: 'Over', a_count: 1, a_units: null, a_missing: 1,
    b_label: 'Under', b_count: 0, b_units: 0, b_missing: 0,
  } };
  assert.match(render(missing), /Over: 1 picks \(100\.0%\) · units unavailable/);
  assert.match(render(missing), /Under: 0 picks \(0\.0%\) · 0\.00u/);
  for (const locale of i18n.LOCALES) {
    i18n.setLocale(locale);
    const result = render(signal);
    assert.ok(result.includes('WF') && result.includes('MIA'), locale);
    assert.doesNotMatch(result, /\{\w+\}/, locale);
  }
});

test('pick and unit percentages use separate totals, and zero totals are never divided', () => {
  const block = source.slice(source.indexOf('  const SIGNAL_TEMPLATES ='), source.indexOf('  function signalsCell('));
  const i18n = createI18n({}); i18n.setLocale('en');
  const render = vm.runInNewContext(`${block}\n signalText`, {
    tr: (value, vars) => i18n.text(value, vars), localeTag: () => i18n.localeTag(),
  });
  const signal = {signal_kind: 'expert_pick_units', signal_args: {
    a_label: 'TEX', a_count: 3, a_units: 4.40, a_missing: 0,
    b_label: 'UGA', b_count: 8, b_units: 10.79, b_missing: 0,
  }};
  assert.match(render(signal), /TEX: 3 picks \(27\.3%\) · 4\.40u \(29\.0%\)/);
  assert.match(render(signal), /UGA: 8 picks \(72\.7%\) · 10\.79u \(71\.0%\)/);
  const empty = {signal_kind: 'expert_pick_units', signal_args: {
    a_label: 'TEX', a_count: 0, a_units: 0, a_missing: 0,
    b_label: 'UGA', b_count: 0, b_units: 0, b_missing: 0,
  }};
  assert.doesNotMatch(render(empty), /NaN|Infinity|%/);
  const zeroUnits = {signal_kind: 'expert_pick_units', signal_args: {...signal.signal_args, a_units: 0, b_units: 0}};
  assert.match(render(zeroUnits), /3 picks \(27\.3%\) · 0\.00u/);
  assert.doesNotMatch(render(zeroUnits), /u \(\d+(?:\.\d+)?%\)/);
  for (const locale of i18n.LOCALES) {
    i18n.setLocale(locale);
    const value = render(signal);
    assert.equal((value.match(/%/g) || []).length, 4, locale);
    assert.doesNotMatch(value, /\{\w+\}|NaN|Infinity/, locale);
  }
});

test('ESPN season player rankings specify category, league rank and update time in each locale', () => {
  const block = source.slice(source.indexOf('  const SIGNAL_TEMPLATES ='), source.indexOf('  function signalsCell('));
  const i18n = createI18n({});
  const render = vm.runInNewContext(`${block}\n signalText`, {
    tr: (value, vars) => i18n.text(value, vars), localeTag: () => i18n.localeTag(),
  });
  const signal = {signal_kind: 'player_rankings', text: 'fallback', signal_args: {items: [
    {team: 'MIA', player: 'Darian Mensah', rank: 2, category_key: 'passingYards', value: '3,748', season: '2026', captured_at: '2026-12-05T16:00:00Z'},
    {team: 'WF', player: 'Gio Lopez', rank: 6, category_key: 'passingTouchdowns', value: '23', season: '2026', captured_at: '2026-12-05T16:00:00Z'},
  ]}};
  for (const locale of i18n.LOCALES) {
    i18n.setLocale(locale);
    const result = render(signal);
    assert.ok(result.includes('ESPN') && result.includes('MIA') && result.includes('WF'), locale);
    assert.ok(result.includes('Darian Mensah') && result.includes('Gio Lopez') && result.includes('2026'), locale);
    assert.ok(result.includes('2') && result.includes('6') && result.includes('ET'), locale);
    assert.doesNotMatch(result, /\{\w+\}/, locale);
  }
  i18n.setLocale('en');
  assert.match(render(signal), /#2 Passing yards: 3,748/);
  signal.signal_args.items[0].captured_at = null;
  assert.match(render(signal), /update time unavailable/);
  assert.equal(render({signal_kind:'player_rankings', signal_args:{items:[]}, text:'fallback'}), 'fallback');
});

test('player comparison shows both teams by matching category and labels missing top-10 data', () => {
  const block = source.slice(source.indexOf('  const SIGNAL_TEMPLATES ='), source.indexOf('  function signalsCell('));
  const i18n = createI18n({});
  const el = (tag, attrs, ...children) => ({tag, attrs, children: children.filter((v) => v != null),
    append(...items) { this.children.push(...items.filter((v) => v != null)); }});
  const render = vm.runInNewContext(`${block}\n playerComparison`, {
    tr: (value, vars) => i18n.text(value, vars), localeTag: () => i18n.localeTag(),
    boardOf: () => null, el,
  });
  const signal = {signal_kind: 'player_rankings', signal_args: {items: [
    {team:'MIA', player:'Mensah', rank:2, category_key:'passingYards', value:'3748', season:'2026', captured_at:'2026-12-05T16:30:00Z'},
    {team:'WF', player:'Lopez', rank:6, category_key:'passingYards', value:'3100', season:'2026', captured_at:'2026-12-05T16:30:00Z'},
    {team:'MIA', player:'Toney', rank:5, category_key:'receivingTouchdowns', value:'13', season:'2026', captured_at:'2026-12-05T16:30:00Z'},
    {team:'OTHER', player:'Ignored', rank:1, category_key:'passingYards', value:'9999'},
  ]}};
  i18n.setLocale('en');
  const card = render(signal, {match:'WF@MIA', market:'spread', bet_side:'home'});
  assert.equal(card.children[2].children[0].attrs.text, 'WF');
  assert.equal(card.children[2].children[1].attrs.text, 'MIA · pick side');
  const passing = card.children[3];
  assert.equal(passing.children[0].attrs.text, 'Passing yards');
  assert.equal(passing.children[1].children[0].children[0].attrs.text, '#6 Lopez · 3100');
  assert.equal(passing.children[1].children[1].children[0].attrs.text, '#2 Mensah · 3748');
  const receiving = card.children[4];
  assert.equal(receiving.children[1].children[0].attrs.text, 'Không có dữ liệu top 10');
  assert.equal(receiving.children[1].children[1].children[0].attrs.text, '#5 Toney · 13');
  assert.equal(card.children.length, 6);
  assert.equal(render(signal, {match:'unknown', market:'total'}), null);
  for (const locale of i18n.LOCALES) {
    i18n.setLocale(locale);
    const result = render(signal, {match:'WF@MIA', market:'total', bet_side:'over'});
    assert.ok(result && result.children[0].attrs.text, locale);
    assert.equal(result.children[2].children[1].attrs.text, 'MIA', locale);
    assert.doesNotMatch(result.children[1].attrs.text, /\{\w+\}/, locale);
  }
});

test('team rankings identify poll or conference seed without inventing unavailable ranks', () => {
  const block = source.slice(source.indexOf('  function teamRankingSignalText('), source.indexOf('  function signalsCell('));
  const i18n = createI18n({});
  const render = vm.runInNewContext(`${block}\n teamRankingSignalText`, {
    tr: (value, vars) => i18n.text(value, vars), localeTag: () => i18n.localeTag(),
  });
  const rows = [
    {abbr:'MIA', rank_type:'CFP', rank:6, record:'11-1', captured_at:'2026-12-05T16:00:00Z', rank_published_at:'2026-12-01T20:00:00Z'},
    {abbr:'WF', rank_type:'CFP', rank:7, record:'11-1', captured_at:'2026-12-05T16:00:00Z'},
  ];
  i18n.setLocale('en');
  assert.match(render(rows), /MIA · CFP #6/);
  assert.match(render(rows), /WF · CFP #7/);
  assert.match(render(rows), /published .* ET/);
  assert.match(render(rows), /retrieved .* ET/);
  assert.match(render([{abbr:'BUF', rank_type:'conference_seed', conference:'AFC', rank:2}]), /AFC seed #2/);
  assert.match(render([{abbr:'UNR', rank_type:'AP', rank:null, is_stale:true}]), /AP rank unavailable.*stale data/);
  for (const locale of i18n.LOCALES) {
    i18n.setLocale(locale);
    assert.doesNotMatch(render(rows), /\{\w+\}/, locale);
  }
  assert.equal(render([]), '');
});

test('locale refresh preserves viewport and never starts a second live refresh', () => {
  const body = source.match(/function refreshLocaleUI\(\) \{([\s\S]*?)\n  \}/)?.[1] || '';
  assert.match(body, /window\.scrollX/);
  assert.match(body, /window\.scrollY/);
  assert.match(body, /render\(\{ refreshLive: false \}\)/);
  assert.match(body, /window\.scrollTo/);
  assert.doesNotMatch(body, /location\.reload|refreshLiveScores\s*\(/);
});

function publicSplitRenderer() {
  const block = source.slice(source.indexOf('  const SIGNAL_TEMPLATES ='), source.indexOf('  function signalsCell('));
  const i18n = createI18n({});
  const render = vm.runInNewContext(block + '\n signalText', {
    tr: (s, vars) => i18n.text(s, vars), localeTag: () => i18n.localeTag(),
    numberFormat: (max, min) => new Intl.NumberFormat(i18n.localeTag(), {maximumFractionDigits:max, minimumFractionDigits:min}),
  });
  return {render, i18n};
}

test('DraftKings signal preserves ticket versus money shares and the source time across languages', () => {
  const {render, i18n} = publicSplitRenderer();
  const args = {market:'spread', sides:[
    {label:'DAL', line:6, tickets_pct:0, money_pct:null}, {label:'SEA', line:-6, tickets_pct:100, money_pct:57},
  ], source_updated_at:'2026-12-07T23:05:00.000Z', captured_at:'2026-12-07T23:10:00Z'};
  for (const locale of i18n.LOCALES) {
    i18n.setLocale(locale);
    const output = render({signal_kind:'draftkings_public', signal_args:JSON.stringify(args)});
    assert.match(output, /DAL \+6.*0%.*–.*SEA -6.*100%.*57%/, locale);
    assert.match(output, /18:05.* ET/, locale);
    assert.doesNotMatch(output, /NaN|undefined|\{\w+\}|–%/, locale);
  }
});


test('Fliff signals localize picks and Coins without inheriting DraftKings odds or money', () => {
  const {render, i18n} = publicSplitRenderer();
  const args = {market:'total', captured_at:'2026-12-07T23:18:00Z', time_basis:'assumed_et', sides:[
    {label:'Under', picks_pct:37, coins_pct:32}, {label:'Over', picks_pct:63, coins_pct:68},
  ]};
  for (const locale of i18n.LOCALES) {
    i18n.setLocale(locale);
    const output = render({signal_kind:'fliff_public', signal_args:JSON.stringify(args)});
    assert.match(output, /Fliff.*37%.*Coins 32%.*63%.*Coins 68%.*18:18.*ET/, locale);
    assert.doesNotMatch(output, /money|DraftKings|undefined|NaN|51[.,]5/i, locale);
  }
});

test('Yahoo signals preserve Yahoo prices and both observation times in the screenshots', () => {
  const {render, i18n} = publicSplitRenderer();
  i18n.setLocale('en');
  const args = {market:'spread', captured_at:'2026-12-07T23:24:00Z', time_basis:'device_clock_et_assumed',
    bets_captured_at:'2026-12-07T23:23:00Z', money_captured_at:'2026-12-07T23:24:00Z', sides:[
      {label:'DAL', line:6.5, tickets_pct:49, money_pct:45}, {label:'SEA', line:-6.5, tickets_pct:51, money_pct:55},
    ]};
  const renderArgs = () => render({signal_kind:'yahoo_public', signal_args:JSON.stringify(args)});
  assert.match(renderArgs(), /Yahoo Sports.*DAL \+6\.5.*49%.*45%.*SEA -6\.5.*51%.*55%.*Bets recorded.*18:23.*money recorded.*18:24.*ET assumed/);
  args.time_basis = 'observed_utc';
  args.sides[0].money_pct = 44.37;
  args.sides[1].money_pct = 55.63;
  args.bets_captured_at = args.money_captured_at;
  const web = renderArgs();
  assert.match(web, /44\.37%.*55\.63%.*Recorded .*18:24.*ET/);
  assert.doesNotMatch(web, /ET assumed|money recorded|Coins|DraftKings/);
});

test('additional sources preserve missing values, article publication time, and source attribution', () => {
  const {render, i18n} = publicSplitRenderer();
  const quote = {market:'spread', source_label:'Example board', provider:'Example sportsbook', source_type:'article',
    published_at:'2026-12-07T17:00:00Z', captured_at:'2026-12-07T23:00:00Z',
    sides:[{label:'DAL',line:6.5,tickets_pct:0}, {label:'SEA',line:-6.5,tickets_pct:100}]};
  for (const locale of i18n.LOCALES) {
    i18n.setLocale(locale);
    const output = render({signal_kind:'public_split', signal_args:quote});
    assert.match(output, /Example board.*Example sportsbook.*DAL.*0%.*SEA.*100%.*12:00.*18:00/, locale);
    assert.ok(output.includes(i18n.text('Chưa công bố')), locale);
    assert.ok(output.includes(i18n.text('Số liệu trong bài viết')), locale);
    assert.doesNotMatch(output, /undefined|NaN|\{\w+\}/, locale);
  }
});

test('Covers sample remains member picks across all locales', () => {
  const {render, i18n} = publicSplitRenderer();
  const args = {source_label:'Covers', sample_type:'community', market:'spread',
    captured_at:'2026-12-07T23:00:00Z', sides:[
      {label:'DAL',line:6,picks_pct:64,pick_count:256}, {label:'SEA',line:-6,picks_pct:36,pick_count:144},
    ]};
  for (const locale of i18n.LOCALES) {
    i18n.setLocale(locale);
    const output = render({signal_kind:'public_split', signal_args:args});
    assert.ok(output.includes(i18n.text('% lượt chọn của thành viên')), locale);
    assert.match(output, /Covers.*DAL \+6 64% \(256\).*SEA -6 36% \(144\).*18:00/, locale);
    assert.doesNotMatch(output, /money|handle|vé |tiền |Coins|undefined|NaN|\{\w+\}/i, locale);
  }
});
