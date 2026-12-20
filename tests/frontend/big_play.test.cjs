const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const source = fs.readFileSync(path.resolve(__dirname, '../../src/actions_tracker/templates/static/big-play.js'), 'utf8');

function load(extra = {}) {
  const ctx = { document: { addEventListener() {} }, setTimeout, clearTimeout, ...extra };
  ctx.window = ctx;
  vm.createContext(ctx);
  vm.runInContext(source, ctx);
  return ctx.ActionsBigPlay;
}
const card = (extra = {}) => ({ game_id: 1, state: 'live', away_score: 14, home_score: 14, drive: { big_plays: [] }, ...extra });
const pick = { id: '9001', kind: 'interception', side: 'home', text: 'Pass intercepted.' };
const plain = (events) => JSON.parse(JSON.stringify(events));

test('detect: NBA score changes never become football touchdown or field-goal notices', () => {
  const { detect } = load(), m = new Map();
  let t = 1e6;
  detect(m, [card({ league: 'nba', away_score: 100, home_score: 100 })], t);
  assert.deepEqual(plain(detect(m, [card({ league: 'nba', away_score: 103, home_score: 100 })], t += 5000)), []);
  assert.deepEqual(plain(detect(m, [card({ league: 'nba', away_score: 103, home_score: 107 })], t += 5000)), []);
});

test('detect: first look only records, then score jumps and new big plays become events', () => {
  const { detect } = load(), m = new Map();
  let t = 1e6;
  assert.deepEqual(plain(detect(m, [card({ drive: { big_plays: [pick] } })], t)), []);
  assert.deepEqual(plain(detect(m, [card({ home_score: 21, drive: { big_plays: [pick] } })], t += 5000)),
    [{ game_id: 1, kind: 'touchdown', side: 'home' }]);
  assert.deepEqual(plain(detect(m, [card({ home_score: 21, away_score: 17 })], t += 5000)),
    [{ game_id: 1, kind: 'field_goal', side: 'away' }]);
  assert.deepEqual(plain(detect(m, [card({ home_score: 22, away_score: 17 })], t += 5000)), []);  // extra point
  assert.deepEqual(plain(detect(m, [card({ home_score: 24, away_score: 17 })], t += 5000)), []);  // two-point try
  assert.deepEqual(plain(detect(m, [card({ home_score: 21, away_score: 17 })], t += 5000)), []);  // ESPN correction
  const lost = { id: '9102', kind: 'fumble_lost', side: 'away', text: null };
  assert.deepEqual(plain(detect(m, [card({ home_score: 21, away_score: 17, drive: { big_plays: [pick, lost] } })], t += 5000)),
    [{ game_id: 1, kind: 'fumble_lost', side: 'away' }]);
  assert.deepEqual(plain(detect(m, [card({ home_score: 21, away_score: 17, drive: null })], t += 5000)), []);
  assert.deepEqual(plain(detect(m, [card({ home_score: 21, away_score: 17, drive: { big_plays: [lost] } })], t += 5000)), []);
});

test('detect: back after more than 60 s, one catch-up of the score change (no replay of plays); a walk-off field goal still counts at final', () => {
  const { detect } = load(), m = new Map();
  const t = 1e6;
  detect(m, [card()], t);
  assert.deepEqual(plain(detect(m, [card({ home_score: 21, drive: { big_plays: [pick] } })], t + 61000)),
    [{ game_id: 1, kind: 'catch_up', away: 0, home: 7 }]);
  assert.deepEqual(plain(detect(m, [card({ home_score: 24, state: 'final', drive: { big_plays: [pick] } })], t + 66000)),
    [{ game_id: 1, kind: 'field_goal', side: 'home' }]);
});

function fakeDom() {
  const all = [];
  class El {
    constructor(tag) { this.tagName = tag.toUpperCase(); this.className = ''; this.children = []; this.parentNode = null; this.attributes = {};
      this.listeners = {}; this.style = {}; this.ownText = ''; all.push(this); }
    get classList() { return { add: (...n) => { this.className = [...new Set(this.className.split(' ').filter(Boolean).concat(n))].join(' '); },
      contains: (n) => this.className.split(' ').includes(n) }; }
    set textContent(v) { this.ownText = String(v); this.children = []; }
    get textContent() { return this.ownText + this.children.map((c) => c.textContent).join(''); }
    append(...items) { for (const i of items) { i.parentNode = this; this.children.push(i); } }
    prepend(...items) { for (const i of items) i.parentNode = this; this.children.unshift(...items); }
    remove() { if (this.parentNode) this.parentNode.children = this.parentNode.children.filter((c) => c !== this); this.parentNode = null; }
    setAttribute(k, v) { this.attributes[k] = String(v); }
    addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); }
    getContext() { return null; }
  }
  const body = new El('body');
  const connected = (n) => { for (let p = n; p; p = p.parentNode) if (p === body) return true; return false; };
  return {
    document: { body, head: body, createElement: (t) => new El(t), addEventListener() {} },
    find: (cls) => all.filter((n) => connected(n) && n.className.split(' ').includes(cls)),
    click: (n) => (n.listeners.click || []).forEach((fn) => fn({})),
  };
}
function page(bet = { state: 'win', pick: 'CIN -4,5' }) {
  const env = fakeDom(), vib = [];
  const api = load({ document: env.document, navigator: { vibrate: (p) => vib.push(p) }, matchMedia: () => ({ matches: false }),
    requestAnimationFrame: () => 0, setTimeout: () => 0, clearTimeout() {}, ActionsScoreboard: { betStatus: () => bet } });
  return { env, vib, api };
}
const live = (extra = {}) => card({ away_abbr: 'PIT', home_abbr: 'CIN', bet_side: 'home', market: 'spread', line: -4.5, ...extra });

test('observe: a new touchdown for the bet side shows one overlay with the score and the bet line', () => {
  const { env, vib, api } = page();
  api.observe([live()]);
  assert.equal(env.find('bp-overlay').length, 0);
  api.observe([live({ home_score: 21 })]);
  const shown = env.find('bp-overlay');
  assert.equal(shown.length, 1);
  assert.match(shown[0].textContent, /TOUCHDOWN/);
  assert.match(shown[0].textContent, /PIT 14 – 21 CIN/);
  assert.match(shown[0].textContent, /Bạn đặt CIN -4,5 · đang thắng/);
  assert.ok(shown[0].classList.contains('bp-good'));
  assert.equal(vib.length, 1);
});

test('observe: generated alert copy uses the selected locale immediately', () => {
  const env = fakeDom(), values = {
    TOUCHDOWN: 'Touchdown translated', thắng: 'winning',
    'Bạn đặt {pick} · đang {state}': 'Bet {pick} · {state}', 'Chạm để tắt': 'Tap to dismiss',
  };
  const localize = (key, vars) => String(values[key] || key).replace(/\{(\w+)\}/g,
    (all, name) => vars && name in vars ? vars[name] : all);
  const api = load({ document: env.document, ActionsI18n: { text: localize },
    navigator: { vibrate() {} }, matchMedia: () => ({ matches: false }), requestAnimationFrame: () => 0,
    setTimeout: () => 0, clearTimeout() {}, ActionsScoreboard: { betStatus: () => ({ state: 'win', pick: 'CIN -4,5' }) } });
  api.observe([live()]); api.observe([live({ home_score: 21 })]);
  const copy = env.find('bp-overlay')[0].textContent;
  assert.match(copy, /Touchdown translated/);
  assert.match(copy, /Bet CIN -4,5 · winning/);
  assert.match(copy, /Tap to dismiss/);
  assert.doesNotMatch(copy, /Bạn đặt|Chạm để tắt/);
});

test('observe: a new alert stacks above the earlier score and tapping closes only that alert', () => {
  const { env, api } = page({ state: 'loss', pick: 'CIN -4,5' });
  api.observe([live()]);
  api.observe([live({ home_score: 17, drive: { big_plays: [{ id: '7', kind: 'interception', side: 'away', text: null }] } })]);
  const [newest, earlier] = env.find('bp-tray')[0].children;
  assert.match(earlier.textContent, /FIELD GOAL/);
  assert.match(newest.textContent, /INTERCEPTION/);
  assert.match(newest.textContent, /PIT cướp banh/);
  assert.ok(newest.classList.contains('bp-bad'));
  env.click(newest);
  assert.deepEqual(env.find('bp-overlay'), [earlier]);
  env.click(earlier);
  assert.equal(env.find('bp-overlay').length, 0);
});

test('observe: an NBA three-pointer updates without showing a FIELD GOAL overlay', () => {
  const { env, api } = page();
  api.observe([live({ league: 'nba', away_score: 100, home_score: 100 })]);
  api.observe([live({ league: 'nba', away_score: 103, home_score: 100 })]);
  assert.equal(env.find('bp-overlay').length, 0);
});

const rz = (red, extra = {}) => live({ situation: { red_zone: red, possession: 'home', possession_text: 'PIT 18', down_distance: '1st & 10' }, ...extra });

test('detect: entering the red zone is one event; staying in, or the same team back in within 3 minutes, is not', () => {
  const { detect } = load(), m = new Map();
  let t = 1e6;
  assert.deepEqual(plain(detect(m, [rz(true)], t)), []);                       // first look only records
  assert.deepEqual(plain(detect(m, [rz(false)], t += 5000)), []);
  assert.deepEqual(plain(detect(m, [rz(true)], t += 5000)), [{ game_id: 1, kind: 'red_zone', side: 'home' }]);
  assert.deepEqual(plain(detect(m, [rz(true)], t += 5000)), []);
  assert.deepEqual(plain(detect(m, [rz(null)], t += 5000)), []);                // ESPN without the flag: unknown, not "left"
  assert.deepEqual(plain(detect(m, [rz(true)], t += 5000)), []);
  assert.deepEqual(plain(detect(m, [rz(false)], t += 5000)), []);
  assert.deepEqual(plain(detect(m, [rz(true)], t += 5000)), []);               // penalty out and back in: same drive
  for (let i = 0; i < 36; i++) detect(m, [rz(false)], t += 5000);              // three minutes later
  assert.deepEqual(plain(detect(m, [rz(true)], t += 5000)), [{ game_id: 1, kind: 'red_zone', side: 'home' }]);
});

test('observe: red zone is a small top line for 3 seconds, no overlay, no vibration', () => {
  const env = fakeDom(), vib = [], timers = [];
  const api = load({ document: env.document, navigator: { vibrate: (p) => vib.push(p) }, matchMedia: () => ({ matches: false }),
    requestAnimationFrame: () => 0, setTimeout: (fn, ms) => { timers.push([fn, ms]); return timers.length; }, clearTimeout() {},
    ActionsScoreboard: { betStatus: () => null } });
  api.observe([rz(false)]);
  api.observe([rz(true)]);
  const toast = env.find('bp-toast');
  assert.equal(toast.length, 1);
  assert.match(toast[0].textContent, /RED ZONE/);
  assert.match(toast[0].textContent, /CIN · 1st & 10 · PIT 18/);
  assert.equal(env.find('bp-overlay').length, 0);
  assert.equal(vib.length, 0);
  const [hide, ms] = timers.find(([, d]) => d === 3000) || [];
  assert.equal(ms, 3000);
  hide();
  assert.equal(env.find('bp-toast').length, 0);
});

test('detect: cards whose data is older than 30 s are skipped; the next fresh look sums up what changed', () => {
  const { detect } = load(), m = new Map(), t = 1e6, at = (ms) => new Date(ms).toISOString();
  detect(m, [card({ updated_at: at(t) })], t);
  // phone wakes up after 10 minutes, the first poll fails and only the old data is there
  assert.deepEqual(plain(detect(m, [card({ updated_at: at(t) })], t + 600000)), []);
  assert.deepEqual(plain(detect(m, [card({ home_score: 24, away_score: 21, updated_at: at(t + 610000), drive: { big_plays: [pick] } })], t + 610000)),
    [{ game_id: 1, kind: 'catch_up', away: 7, home: 10 }]);
  assert.deepEqual(plain(detect(m, [card({ home_score: 31, away_score: 21, updated_at: at(t + 615000), drive: { big_plays: [pick] } })], t + 615000)),
    [{ game_id: 1, kind: 'touchdown', side: 'home' }]);
});

test('detect: the same play listed twice in one poll is one alert', () => {
  const { detect } = load(), m = new Map();
  detect(m, [card()], 1e6);
  assert.deepEqual(plain(detect(m, [card({ drive: { big_plays: [pick, pick] } })], 1e6 + 5000)),
    [{ game_id: 1, kind: 'interception', side: 'home' }]);
});

test('observe never throws, so a bad card cannot slow the live score polling', () => {
  const { api } = page();
  assert.doesNotThrow(() => api.observe([{ game_id: 1, get situation() { throw new Error('bad ESPN data'); } }]));
});

test('sound: an interrupted audio context (iPhone after a lock or a call) is resumed on the next tap', () => {
  const listeners = {};
  let resumed = 0;
  class AC { constructor() { this.state = 'interrupted'; } resume() { resumed += 1; } }
  load({ document: { addEventListener: (type, fn) => { listeners[type] = fn; } }, AudioContext: AC });
  listeners.pointerdown();
  assert.equal(resumed, 1);
});

test('detect: back after a gap with the same score (or a lower one) says nothing', () => {
  const { detect } = load(), m = new Map(), t = 1e6;
  detect(m, [card({ home_score: 21 })], t);
  assert.deepEqual(plain(detect(m, [card({ home_score: 21 })], t + 120000)), []);
  assert.deepEqual(plain(detect(m, [card({ home_score: 14 })], t + 240000)), []);
});

test('observe: back after a gap, a short top line with the new score; the changed number flashes in the bet colour', () => {
  const env = fakeDom(), vib = [], timers = [];
  let now = 1e6;
  const api = load({ document: env.document, navigator: { vibrate: (p) => vib.push(p) }, matchMedia: () => ({ matches: false }),
    requestAnimationFrame: () => 0, setTimeout: (fn, ms) => { timers.push([fn, ms]); return timers.length; }, clearTimeout() {},
    ActionsScoreboard: { betStatus: () => null }, Date: class extends Date { static now() { return now; } } });
  api.observe([live({ away_score: 3, home_score: 31 })]);
  now += 120000;                                      // phone locked / another app: the page saw nothing for 2 minutes
  api.observe([live({ away_score: 11, home_score: 31 })]);
  const line = env.find('bp-toast');
  assert.equal(line.length, 1);
  assert.match(line[0].textContent, /^TD/);
  assert.match(line[0].textContent, /PIT 11 – 31 CIN$/);
  assert.doesNotMatch(line[0].textContent, /rời trang/);
  const flash = env.find('bp-flash');
  assert.equal(flash.length, 1);
  assert.equal(flash[0].textContent, '11');
  assert.ok(flash[0].classList.contains('bp-up-bad'));   // PIT scored, the bet is CIN
  assert.equal(env.find('bp-overlay').length, 0);
  assert.equal(vib.length, 0);
  const [hide, ms] = timers.find(([, d]) => d === 15000) || [];
  assert.equal(ms, 15000);
  hide();
  assert.equal(env.find('bp-toast').length, 0);
});

test('ordinary scores in different games each expire fifteen seconds after appearing', () => {
  const env = fakeDom(), timeouts = new Map();
  let now = 0, nextId = 0;
  const api = load({ document: env.document, matchMedia: () => ({ matches: true }),
    setTimeout(fn, ms) { timeouts.set(++nextId, { fn, at: now + ms }); return nextId; },
    clearTimeout(id) { timeouts.delete(id); } });
  const advance = (target) => {
    now = target;
    for (const timeout of [...timeouts.values()]) if (timeout.at <= now) timeout.fn();
  };
  api.announce({ kind: 'touchdown', side: 'home' }, live({ home_score: 21 }));
  advance(5000);
  api.announce({ kind: 'field_goal', side: 'away' }, live({ game_id: 2, away_abbr: 'BUF', home_abbr: 'CHI', away_score: 17 }));
  assert.match(env.find('bp-tray')[0].children[0].textContent, /BUF/);
  advance(14999);
  assert.equal(env.find('bp-overlay').length, 2);
  advance(15000);
  assert.equal(env.find('bp-overlay').length, 1);
  assert.match(env.find('bp-overlay')[0].textContent, /BUF/);
  advance(19999);
  assert.equal(env.find('bp-overlay').length, 1);
  advance(20000);
  assert.equal(env.find('bp-overlay').length, 0);
});

test('observe: an NBA catch-up score does not use the football FG label', () => {
  const env = fakeDom();
  let now = 1e6;
  const api = load({ document: env.document, matchMedia: () => ({ matches: false }), requestAnimationFrame: () => 0,
    setTimeout: () => 0, clearTimeout() {}, ActionsScoreboard: { betStatus: () => null },
    Date: class extends Date { static now() { return now; } } });
  api.observe([live({ league: 'nba', away_score: 100, home_score: 100 })]);
  now += 120000;
  api.observe([live({ league: 'nba', away_score: 103, home_score: 100 })]);
  const line = env.find('bp-toast');
  assert.equal(line.length, 1);
  assert.doesNotMatch(line[0].textContent, /^FG/);
  assert.match(line[0].textContent, /PIT 103 – 100 CIN$/);
});
