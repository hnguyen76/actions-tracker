const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const file = path.join(__dirname, '../../src/actions_tracker/templates/static/second-half.js');
const context = { globalThis: {} };
vm.runInNewContext(fs.readFileSync(file, 'utf8'), context);
const api = context.globalThis.ActionsSecondHalf;

const halftime = (extra = {}) => ({
  state: 'live', detail: 'Halftime', away_score: 42, home_score: 51,
  situation: { is_halftime: true, period: 2 },
  second_half: { away: 3.5, home: -3.5, total: 109.5, first_away: 5.5, first_home: -5.5, first_total: 101.5 },
  ...extra,
});

test('2H spread backs the same first-half ATS loser again; total reverses Under to Over', () => {
  const result = api.decide(halftime());
  assert.equal(result.spread.side, 'away');
  assert.deepEqual(JSON.parse(JSON.stringify(result)), {
    spread: { side: 'away', line: 3.5, first_line: 5.5 }, total: { side: 'over', line: 109.5 },
    first_points: 93, first_total: 101.5, first_result: 'under', first_spread_result: 'away_loss', implied: false,
  });
});

test('active strategy normalizes backend metadata and allows NFL spread only', () => {
  const strategy = api.activeStrategy({ strategy_id: 'nfl_spread_ats_rebound_v1',
    effective_from: '2026-11-29T05:00:00.000Z', leagues: '["nfl"]', markets: 'spread', stake_u: 0.5,
    label: 'NFL spread rebound' });
  assert.deepEqual(JSON.parse(JSON.stringify(strategy.leagues)), ['nfl']);
  assert.deepEqual(JSON.parse(JSON.stringify(strategy.markets)), ['spread']);
  assert.equal(strategy.stake_u, 0.5);
  assert.equal(api.strategyAllows(strategy, 'nfl', 'spread'), true);
  assert.equal(api.strategyAllows(strategy, 'nfl', 'total'), false);
  assert.equal(api.strategyAllows(strategy, 'nba', 'spread'), false);
  assert.equal(api.strategyAllows(strategy, 'ncaaf', 'spread'), false);
  assert.equal(api.DEFAULT_STRATEGY.strategy_id, 'nfl_spread_ats_rebound_v1');
});

test('a recommendation must be an explicit active-strategy bet', () => {
  const strategy = api.activeStrategy();
  const play = { strategy_id: strategy.strategy_id, league: 'nfl', market: 'spread', action: 'bet', recommended: true };
  assert.equal(api.isRecommendation(play, strategy), true);
  for (const changed of [
    { action: 'track' }, { recommended: false }, { strategy_id: 'old_strategy' },
    { league: 'nba' }, { market: 'total' },
  ]) assert.equal(api.isRecommendation({ ...play, ...changed }, strategy), false, JSON.stringify(changed));
});

test('report filtering uses the exact selected day and never falls back to an older day', () => {
  const plays = [
    { et_date: '2026-11-28', league: 'nfl', market: 'spread' },
    { et_date: '2026-11-29', league: 'nfl', market: 'spread' },
    { et_date: '2026-11-29', league: 'nba', market: 'spread' },
    { et_date: '2026-11-29', league: 'nfl', market: 'total' },
  ];
  assert.deepEqual(api.filterPlays(plays, { day: '2026-11-30', league: 'ALL', market: 'ALL' }), []);
  assert.equal(api.filterPlays(plays, { day: '2026-11-29', league: 'nfl', market: 'spread' }).length, 1);
  assert.equal(api.filterPlays(plays, { league: 'nfl', market: 'ALL' }).length, 3);
});

test('2H history renders first-half result from locale-neutral metadata', () => {
  const messages = {
    '{team} thua ATS 1H': '{team} lost first-half ATS',
    '1H Under': 'First-half Under',
    '1H Over': 'First-half Over',
  };
  context.globalThis.ActionsI18n = { text: (source, vars) => String(messages[source] || source).replace(/\{(\w+)\}/g,
    (all, key) => vars && key in vars ? vars[key] : all) };
  assert.equal(api.firstResultLabel({ first_result_code: 'spread_loss', first_result_team: 'NYJ' }),
    'NYJ lost first-half ATS');
  assert.equal(api.firstResultLabel({ first_result_code: 'under' }), 'First-half Under');
  assert.equal(api.firstResultLabel({ first_result_code: 'over' }), 'First-half Over');
  assert.equal(api.firstResultLabel({ first_result: 'legacy audit text' }), 'legacy audit text');
  delete context.globalThis.ActionsI18n;
});

test('a recorded live recommendation takes precedence over a recomputed Q3 decision', () => {
  const strategy = api.activeStrategy();
  const game = halftime({ league: 'nfl', detail: '8:00 - 3rd',
    situation: { period: 3, clock: '8:00', away_period_scores: [21, 21, 3], home_period_scores: [24, 27, 0] } });
  const pending = [{ strategy_id: strategy.strategy_id, league: 'nfl', market: 'spread', action: 'bet', recommended: true }];
  assert.equal(api.signalState(game, api.decide(game), pending, strategy, 'spread'), 'live');
  assert.equal(api.signalState(halftime({ league: 'nfl' }), api.decide(halftime({ league: 'nfl' })), [], strategy, 'spread'), 'recommend');
  assert.equal(api.signalState(halftime({ league: 'nba' }), api.decide(halftime({ league: 'nba' })), [], strategy, 'spread'), 'track');
  assert.equal(api.signalState({ ...game, situation: { period: 2, clock: '5:00' } }, null, [], strategy, 'spread'), 'wait');
});

test('2H total reverses an Over to Under and stays off after a push', () => {
  const over = api.decide(halftime({ away_score: 55, home_score: 51 }));
  assert.equal(over.first_result, 'over');
  assert.deepEqual(JSON.parse(JSON.stringify(over.total)), { side: 'under', line: 109.5 });
  const push = api.decide(halftime({ away_score: 50, home_score: 51.5 }));
  assert.equal(push.first_result, 'push');
  assert.equal(push.total, null);
});

test('a first-half spread push has no spread play and non-halftime games are ignored', () => {
  const push = halftime({ away_score: 50, home_score: 50, second_half: {
    away: 2.5, home: -2.5, total: 100.5, first_away: 0, first_home: 0, first_total: 100.5 } });
  assert.equal(api.decide(push).spread, null);
  assert.equal(api.decide(push).first_spread_result, 'push');
  assert.equal(api.decide(halftime({ detail: '8:00 - 3rd', situation: { period: 3 } })), null);
});

test('a locked halftime decision remains visible after the third quarter starts', () => {
  const game = halftime({ away_score: 24, home_score: 28, detail: '8:00 - 3rd',
    situation: { period: 3, clock: '8:00', away_period_scores: [7, 10, 7], home_period_scores: [14, 7, 7] } });
  const result = api.decide(game);
  assert.equal(result.spread.side, 'home');
  assert.equal(result.total.side, 'over');
  assert.equal(result.first_points, 38);
});

test('raw score leader is ignored when ESPN first-half spread says that team lost ATS', () => {
  const result = api.decide(halftime({ second_half: {
    away: 3.5, home: -3.5, total: 109.5, first_away: 10.5, first_home: -10.5, first_total: 101.5 } }));
  assert.equal(result.spread.side, 'home');
  assert.equal(result.spread.first_line, -10.5);
  assert.equal(result.first_spread_result, 'home_loss');
});

test('missing ESPN half lines never invents a pick', () => {
  const result = api.decide(halftime({ second_half: {} }));
  assert.equal(result.spread, null);
  assert.equal(result.total, null);
  assert.equal(result.first_result, 'missing');
  assert.equal(result.first_spread_result, 'missing');
});

test('an implied 2H line (no real ESPN 2H market) shows the 1H result but no pick', () => {
  const result = api.decide(halftime({ second_half: {
    away: 3.5, home: -3.5, total: 109.5, first_away: 5.5, first_home: -5.5, first_total: 101.5, implied: true } }));
  assert.equal(result.spread, null);
  assert.equal(result.total, null);
  assert.equal(result.first_result, 'under');
  assert.equal(result.first_spread_result, 'away_loss');
  assert.equal(result.implied, true);
});

test('1H score: the saved snapshot, the halftime score, or Q1+Q2 only once the second half has begun', () => {
  const live = (period, away, home) => ({ state: 'live', detail: `3:55 - ${period}`, away_score: 50, home_score: 48,
    situation: { period, away_period_scores: away, home_period_scores: home } });
  const plain = (v) => JSON.parse(JSON.stringify(v));
  assert.deepEqual(plain(api.firstHalfScore(live(2, [26, 22], [29, 19]), { away_score_1h: 40, home_score_1h: 41 })), [40, 41]);
  assert.deepEqual(plain(api.firstHalfScore(halftime(), null)), [42, 51]);
  assert.equal(api.firstHalfScore(live(2, [26, 24], [29, 19]), null), null);       // Q2 still running: no 1H yet
  assert.deepEqual(plain(api.firstHalfScore(live(3, [26, 24, 5], [29, 19, 2]), null)), [50, 48]);
  assert.equal(api.firstHalfScore(live(3, [26], [29]), null), null);                // quarters missing
});

// live 2H win chance from the 2H score so far and the time left (normal model around the 2H line)
const inTwoH = (league, period, clock, away, home) => ({ league, state: 'live', away_score: away, home_score: home,
  situation: { period, clock } });

test('2H win chance starts at 50% for both markets when the second half kicks off', () => {
  const spread = api.winChance({ market: 'spread', pick_side: 'home', line: 3.5 }, [10, 14], inTwoH('nfl', 3, '15:00', 10, 14));
  const total = api.winChance({ market: 'total', pick_side: 'over', line: 21.5 }, [10, 14], inTwoH('nfl', 3, '15:00', 10, 14));
  assert.equal(spread.p, 0.5);
  assert.equal(total.p, 0.5);
  assert.equal(spread.minutes, 30);
  assert.deepEqual([spread.away_2h, spread.home_2h], [0, 0]);
});

test('2H win chance follows the 2H score and grows surer as time runs out', () => {
  const pick = { market: 'spread', pick_side: 'home', line: 3.5 };
  const early = api.winChance(pick, [10, 14], inTwoH('nfl', 3, '10:00', 17, 14));   // home 2H 0-7 down, Q3 10:00
  const late = api.winChance(pick, [10, 14], inTwoH('nfl', 4, '1:00', 17, 14));     // same score, 1:00 left
  assert.ok(early.p < 0.5 && late.p < early.p && late.p < 0.05, `${early.p} ${late.p}`);
  assert.equal(late.now, -3.5);                                                     // 0-7 + 3.5 if it ended now
  const ahead = api.winChance(pick, [10, 14], inTwoH('nfl', 4, '2:00', 10, 21));    // home 2H 7-0 up
  assert.ok(ahead.p > 0.95, String(ahead.p));
  const over = api.winChance({ market: 'total', pick_side: 'over', line: 109.5 }, [52, 51], inTwoH('nba', 4, '5:00', 110, 105));
  assert.ok(over.p > 0.99, String(over.p));                                          // 112 already past 109.5
  const under = api.winChance({ market: 'total', pick_side: 'under', line: 109.5 }, [52, 51], inTwoH('nba', 4, '5:00', 110, 105));
  assert.ok(Math.abs(over.p + under.p - 1) < 1e-9);
});

test('2H win chance reads NBA sub-minute clocks and overtime, and needs the second half', () => {
  assert.ok(Math.abs(api.minutesLeft('nba', 4, '45.3') - 45.3 / 60) < 1e-9);
  assert.equal(api.minutesLeft('nba', 3, '6:00'), 18);
  assert.equal(api.minutesLeft('nfl', 5, '8:00'), 8);                              // overtime: what is left of it
  assert.equal(api.minutesLeft('nfl', 3, ''), null);
  const pick = { market: 'spread', pick_side: 'away', line: -0.5 };
  assert.equal(api.winChance(pick, [52, 51], inTwoH('nba', 2, '3:00', 52, 51)), null);   // still the first half
  assert.equal(api.winChance(pick, [null, 51], inTwoH('nba', 3, '9:00', 60, 58)), null);
  assert.equal(api.winChance(pick, [52, 51], { ...inTwoH('nba', 4, '0:00', 101, 99), state: 'final' }).p, 1);  // 2H 49-48
});

test('at halftime the lines the phone locked (and sent on Telegram) win over the browser\'s newer line', () => {
  const game = halftime({ second_half: { away: 4.5, home: -4.5, total: 111.5, first_away: 5.5, first_home: -5.5,
    first_total: 101.5, implied: true } });
  const snapshot = { second_spread_away: 3.5, second_spread_home: -3.5, second_total: null,
    first_spread_away: 5.5, first_spread_home: -5.5, first_total: 101.5 };
  const locked = api.withLockedLines(game, snapshot);
  assert.deepEqual(JSON.parse(JSON.stringify(locked.second_half)), { away: 3.5, home: -3.5,
    first_away: 5.5, first_home: -5.5, first_total: 101.5, implied: false, spread_source: '?' });
  assert.equal(api.decide(locked).spread.line, 3.5);
  assert.equal(api.decide(locked).total, null);                           // inferred/unlocked total stays off
  assert.equal(api.withLockedLines(game, null), game);                        // nothing locked yet: unchanged
});

test('a locked total cannot promote an inferred browser spread into a real recommendation', () => {
  const game = halftime({ second_half: { away: 4.5, home: -4.5, total: 111.5,
    first_away: 5.5, first_home: -5.5, first_total: 101.5, implied: true } });
  const snapshot = { second_spread_away: null, second_spread_home: null, second_total: 109.5,
    first_spread_away: 5.5, first_spread_home: -5.5, first_total: 101.5 };
  const locked = api.withLockedLines(game, snapshot);
  assert.deepEqual(JSON.parse(JSON.stringify(locked.second_half)), { total: 109.5,
    first_away: 5.5, first_home: -5.5, first_total: 101.5, implied: false, total_source: '?' });
  const decision = api.decide(locked);
  assert.equal(decision.spread, null);
  assert.deepEqual(JSON.parse(JSON.stringify(decision.total)), { side: 'over', line: 109.5 });
});

test('exact ESPN 2H market fills only the missing market while preserving the locked book line', () => {
  const game = halftime({second_half: {away: 4.5, home: -4.5, total: 111.5,
    first_away: 5.5, first_home: -5.5, first_total: 101.5}});
  const snapshot = {second_spread_away: 3.5, second_spread_home: -3.5, second_total: null,
    second_source: 'WagerHub', first_spread_away: 5.5, first_spread_home: -5.5, first_total: 101.5};
  const result = api.withLockedLines(game, snapshot);
  assert.equal(result.second_half.away, 3.5);
  assert.equal(result.second_half.home, -3.5);
  assert.equal(result.second_half.total, 111.5);
  assert.equal(result.second_half.spread_source, 'WagerHub');
  assert.equal(result.second_half.total_source, undefined);
  assert.equal(api.decide(result).total.line, 111.5);
  const awayOnly = api.withLockedLines(game, {...snapshot, second_spread_home: null});
  assert.equal(awayOnly.second_half.away, 3.5);
  assert.equal(awayOnly.second_half.home, undefined);
  const homeOnly = api.withLockedLines(game, {...snapshot, second_spread_away: null});
  assert.equal(homeOnly.second_half.home, -3.5);
  assert.equal(homeOnly.second_half.away, undefined);
});

test('fresh matched ESPN halftime lines augment WagerHub without replacing score or exact market', () => {
  const now = Date.parse('2026-12-05T18:40:00Z');
  const score = {game_id: 42, state: 'live', detail: 'Live', source: 'WagerHub', away_score: 17, home_score: 21,
    second_half: {away: null, home: null, total: 23, total_source: 'WagerHub'}};
  const espn = {game_id: 42, state: 'live', away_score: 17, home_score: 21, updated_at: '2026-12-05T18:39:55Z',
    situation: {is_halftime: true, period: 2}, second_half: {away: 3, home: -3, total: 24, first_total: 28,
      captured_at: '2026-12-05T18:39:55Z'}};
  const result = api.withESPNHalftime(score, espn, now);
  assert.equal(result.source, 'WagerHub');
  assert.equal(result.away_score, 17);
  assert.equal(result.second_half.away, 3);
  assert.equal(result.second_half.total, 23);
  assert.equal(result.second_half.total_source, 'WagerHub');
  assert.equal(api.withESPNHalftime(score, {...espn, home_score: 24}, now), score);
  assert.equal(api.withESPNHalftime(score, {...espn, game_id: 43}, now), score);
  assert.equal(api.withESPNHalftime(score, {...espn, updated_at: '2026-12-05T18:39:00Z'}, now), score);
  assert.equal(api.withESPNHalftime(score, {...espn, second_half: {...espn.second_half,
    captured_at: '2026-12-05T18:39:00Z'}}, now), score);
  assert.equal(api.withESPNHalftime(score, {...espn, second_half: {away: 3, implied: true}}, now), score);
  assert.equal(api.withESPNHalftime({...score, detail: '3rd Quarter'}, espn, now).detail, '3rd Quarter');
  const impliedOld = api.withESPNHalftime({...score, second_half: {away: 9, total: 99, implied: true}}, espn, now);
  assert.equal(impliedOld.second_half.away, 3);
  assert.equal(impliedOld.second_half.total, 24);
  assert.notEqual(impliedOld.second_half.implied, true);
  const staleScore = {...espn, second_half: {...espn.second_half, captured_at: '2026-12-05T18:39:00Z'}};
  assert.equal(api.withESPNHalftime(staleScore, staleScore, now).second_half.away, undefined);
  const started = {...staleScore, detail:'3rd Quarter', situation:{period:3, clock:'13:00'}};
  assert.equal(api.withESPNHalftime(started, started, now).second_half.away, 3);
});

test('a game ESPN shows as "End of 2nd" counts as halftime for the 2H board', () => {
  const S = api;
  const g = { state: 'live', detail: 'End of 2nd', situation: { period: 2 } };
  assert.equal(S.isHalftime(g), true);
  assert.equal(S.isHalftime({ ...g, detail: 'End of 1st', situation: { period: 1 } }), false);
  assert.equal(S.isHalftime({ ...g, situation: { period: 3 } }), false);
});
