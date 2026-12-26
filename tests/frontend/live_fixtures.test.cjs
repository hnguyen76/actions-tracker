const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.resolve(__dirname, '../../src/actions_tracker/templates/index.html'), 'utf8');
const section = (start, end) => html.slice(html.indexOf(start), html.indexOf(end, html.indexOf(start)));
const fixture = { league: 'nfl', game_id: 291060, away_abbr: 'CIN', home_abbr: 'IND',
  start_time: '2026-12-26T21:30:00Z' };
const live = { state: 'live', away_score: 10, home_score: 13 };

function board(tables, scores) {
  const host = { dataset: {}, addEventListener() {}, querySelectorAll: () => [] };
  const panel = { hidden: true };
  const ctx = {
    Date: { now: () => Date.parse('2026-12-26T22:30:00Z'), parse: Date.parse },
    document: { getElementById: id => id === 'inplay-card' ? panel : host },
    T: key => tables[key] || [], state: { league: 'ALL' }, currentTab: () => 'upcoming',
    scoreOf: row => scores[row.game_id], neutralVenueFor: () => null, liveGraphicsOpen: () => false,
    browserLive: { scores: new Map() }, halftimePerformanceForScore: () => null,
    withBroadcastFallback: s => s, isOwnerBet: () => false, toggleLiveCard() {},
    ActionsScoreboard: { render: (_, games) => { ctx.games = games; } }, panel,
  };
  ctx.window = ctx;
  vm.runInNewContext([
    section('function scoreboardFixtures()', 'const livePlayLabel'),
    section('function renderLiveScoreboards(', 'function inPlayCard('),
    section('function liveInPlayRows()', 'function scheduleLiveScores('),
  ].join('\n'), ctx);
  return ctx;
}

test('a lone live NFL game stays visible without a qualifying bet and exits when final', () => {
  const scores = { [fixture.game_id]: live };
  const b = board({ Live_Games: [fixture], Today_Games: [{ ...fixture, state: 'scheduled' }] }, scores);
  assert.equal(b.liveInPlayRows().length, 0);
  assert.equal(b.liveCandidateGames().length, 1);
  b.renderLiveScoreboards([]);
  assert.equal(b.panel.hidden, false);
  assert.equal(b.games.length, 1);
  assert.equal(b.games[0].plays.length, 0);
  assert.equal(b.games[0].home_score, 13);
  b.state.league = 'nba';
  b.renderLiveScoreboards([]);
  assert.equal(b.panel.hidden, true);
  b.state.league = 'nfl';
  scores[fixture.game_id] = { ...live, home_score: 20 };
  b.renderLiveScoreboards([]);
  assert.equal(b.games[0].home_score, 20);
  scores[fixture.game_id].state = 'final';
  b.renderLiveScoreboards([]);
  assert.equal(b.panel.hidden, true);
  assert.equal(b.liveCandidateGames().length, 0);
});

test('a game with picks gets one card with all its real plays', () => {
  const b = board({ Live_Games: [fixture], Today_Games: [fixture] }, { [fixture.game_id]: live });
  const plays = ['total', 'spread'].map(market => ({ ...fixture, market }));
  b.renderLiveScoreboards(plays);
  assert.equal(b.games.length, 1);
  assert.equal(b.games[0].plays.length, 2);
});

test('poll schedule-only games from kickoff, showing only confirmed live scores', () => {
  const games = [
    { ...fixture, game_id: 1, league: 'nba', ...live, away_score: 0 },
    { ...fixture, game_id: 2, league: 'ncaaf', state: 'scheduled' },
    { ...fixture, game_id: 3, start_time: '2026-12-27T01:00:00Z' },
    { ...fixture, game_id: 4, state: 'postponed' },
    { ...fixture, game_id: 5, ...live, home_score: null },
    { ...fixture, game_id: 6, ...live, graded: true },
  ];
  const b = board({ Today_Games: games }, {});
  assert.deepEqual(Array.from(b.liveCandidateGames(), g => g.game_id), [1, 2, 5]);
  b.renderLiveScoreboards([]);
  assert.deepEqual(Array.from(b.games, g => g.game_id), [1]);
});
