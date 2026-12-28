const test = require('node:test');
const assert = require('node:assert/strict');
require('../../src/actions_tracker/templates/static/football-schedule.js');
const calendar = globalThis.FootballSchedule;

function el(tag, attrs, ...children) {
  return {
    tag, attrs, dataset: { round: attrs['data-round'] }, children: children.filter(Boolean),
    get text() { return [attrs.text, ...this.children.map(c => c.text || (typeof c === 'string' ? c : ''))].join(' '); },
    append(...items) { this.children.push(...items); },
    replaceChildren(...items) { this.children = items; },
    addEventListener(key, fn) { this[key] = fn; },
    setAttribute(key, value) { attrs[key] = value; },
  };
}
const helpers = { el, tr: (s, vars = {}) => s.replace(/\{(\w+)\}/g, (_, key) => vars[key]) };
const game = { league: 'ncaaf', event_id: '12', round: 'quarter', state: 'scheduled', time_valid: true,
  start_time: '2026-12-31T00:30:00.000Z', captured_at: '2026-12-28T06:48:02Z',
  headline: 'Fiesta Bowl', away_id: '7', home_id: '2', away_seed: 7, home_seed: 2,
  away_abbr: 'MIA', home_abbr: 'UTAH', tv: 'TNT', venue: 'State Farm Stadium', location: 'Glendale, AZ' };

test('calendar dates follow Eastern time across midnight and never invent an NFL flex time', () => {
  assert.deepEqual(calendar.timestamp(game.start_time), { date: '30/12', year: '2026', time: '19:30' });
  const flex = { ...game, league: 'nfl', round: 'week18', headline: 'Flex Game: 1/9 or 1/10',
    start_time: '2027-01-10T05:00:00Z', time_valid: false };
  const host = el('section', {});
  calendar.render(host, [flex], [], helpers);
  assert.match(host.text, /09\/01–10\/01\/2027/);
  assert.match(host.text, /Chưa chốt giờ/);
  assert.doesNotMatch(host.text, /00:00/);
  calendar.render(host, [], [], helpers);
  assert.ok(host.hidden);
});

test('CFP opens the next round, keeps the selected round and gives announced teams priority', () => {
  const host = el('section', {});
  const first = { ...game, event_id: '11', state: 'final', round: 'first', detail: 'Final/2OT',
    away_score: 33, home_score: 35, headline: '' };
  const semi = { ...game, event_id: '401874300', round: 'semi', headline: 'Orange Bowl',
    away_id: null, home_id: null, away_seed: null, home_seed: null };
  calendar.render(host, [first, game, semi], [], helpers);
  assert.match(host.text, /Fiesta Bowl/);
  assert.match(host.text, /19:30 ET/);
  assert.match(host.text, /TNT/);
  assert.match(host.text, /State Farm Stadium/);
  assert.doesNotMatch(host.text, /Final/);
  const nav = host.children[1];
  nav.children[0].click();
  assert.match(host.text, /Final\/2OT.*33.*35/);
  nav.children[2].click();
  assert.match(host.text, /Rose Bowl.*Peach Bowl/);
  calendar.render(host, [first, game, { ...semi, home_id: '2', home_abbr: 'UGA' }], [], helpers);
  assert.match(host.text, /Rose Bowl.*UGA/);
  assert.doesNotMatch(host.text, /Peach Bowl/);
});

test('NFL games with unannounced teams share a date but confirmed opponents get distinct cards', () => {
  const host = el('section', {});
  const wild = { ...game, event_id: '1', league: 'nfl', round: 'wildcard', headline: 'Wild Card Playoffs',
    time_valid: false, away_id: null, home_id: null, start_time: '2027-01-16T05:00:00Z' };
  calendar.render(host, [wild, { ...wild, event_id: '2' }, { ...wild, event_id: '3', away_id: '4', home_id: '5' }], [], helpers);
  assert.equal(host.children[2].children.length, 2);
  assert.match(host.text, /2 trận/);
});
