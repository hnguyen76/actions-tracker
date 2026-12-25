const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.resolve(__dirname, '../../src/actions_tracker/templates/index.html'), 'utf8');
const start = html.indexOf('  const SPLIT_METHODS');
const tabStart = html.indexOf('  function researchTab()');
const body = html.slice(start, html.indexOf('\n  function ', tabStart + 10));
const record = html.slice(html.indexOf('  function researchRecord('), html.indexOf('\n  }\n', html.indexOf('  function researchRecord(')) + 4);
const sources = html.slice(html.indexOf('  const splitSources'), html.indexOf('  const splitDates'));
const ids = new Set(Array.from(html.matchAll(/\sid="([^"]+)"/g), m => m[1]));

function run(rows) {
  const made = new Map();
  const node = () => ({ hidden: false, children: [], replaceChildren(...c) { this.children = c; } });
  const document = { getElementById: id => (ids.has(id) ? (made.get(id) || made.set(id, node()).get(id)) : null) };
  const context = {
    document, researchState: { rows }, renderSplitGames() {}, el: () => node(), kpiTile: () => node(),
    researchRecord: () => ({ wins: 0, losses: 0, pushes: 0, pct: null, units: 0 }), num: String, pct: String,
    emptyText: () => '', researchNote: () => node(), MARKET_LABEL: {}, tr: (s) => s, BREAKEVEN: 0.5238,
  };
  vm.runInNewContext(`${sources}\n${body}\nresearchTab();`, context);
  return made;
}

test('locked research tab opens with every split source on the page', () => {
  assert.doesNotThrow(() => run(null));
});

test('unlocked research tab skips sources that have no research card', () => {
  const made = run([{ kind: 'kalshi', game_id: 1 }, { kind: 'draftkings', game_id: 2 }]);
  assert.equal(made.get('research-draftkings').hidden, false);
  assert.equal(made.has('research-kalshi'), false);
});

function tableText(rows, filter) {
  const element = (tag, attrs = {}, ...children) => ({ tag, attrs, children: children.filter(Boolean) });
  const ctx = { el: element, tr: (s) => s, num: (v, d) => Number(v).toFixed(d), pct: (v) => v == null ? '–' : `${(v * 100).toFixed(1)}%`, BREAKEVEN: 0.5238 };
  const table = vm.runInNewContext(`${record}\n${body.slice(0, body.indexOf('  function renderSplitResults'))}\nsplitResultsTable`, ctx)(rows, filter);
  const flat = (n) => typeof n === 'string' ? n : [n.attrs.text, ...(n.children || []).map(flat)].filter(Boolean).join(' ');
  const lines = (n) => n.tag === 'tr' ? [flat(n)] : (n.children || []).flatMap(lines);
  const classes = (n) => n.tag === 'td' ? [n.attrs.class] : (n.children || []).flatMap(classes);
  return { lines: lines(table), classes: classes(table), text: flat(table) };
}

test('split results table shows tickets, money, the sharp gap and the 🔥 crowd per source with an all-sources row', () => {
  const r = (source, method, result, units, extra = {}) => ({ kind: 'split_result', split_source: source,
    source_label: source === 'dk' ? 'DraftKings' : 'Circa Sports', method, result, units, league: 'nfl', market: 'spread', day_group: 'T7-CN', ...extra });
  const rows = [r('dk', 'tickets', 'win', 0.91), r('dk', 'tickets', 'loss', -1), r('dk', 'money', 'win', 0.91),
    r('circa', 'sharp', 'push', 0), r('circa', 'tickets', 'win', 0.91, { league: 'nba' }), r('dk', 'crowd', 'loss', -1)];
  const all = tableText(rows);
  assert.deepEqual(all.lines, [
    'Nguồn Theo vé Theo tiền Tiền > vé 10+ 🔥 Vé & tiền ≥ 70%',
    'Tất cả nguồn 2-1 · 66.7% +0.82u · n=3 1-0 · 100.0% +0.91u · n=1 0-0-1 · – +0.00u · n=0 0-1 · 0.0% -1.00u · n=1',
    'DraftKings 1-1 · 50.0% -0.09u · n=2 1-0 · 100.0% +0.91u · n=1 – 0-1 · 0.0% -1.00u · n=1',
    'Circa Sports 1-0 · 100.0% +0.91u · n=1 – 0-0-1 · – +0.00u · n=0 –',
  ]);
  assert.ok(all.classes.every((c) => c === 'muted'), 'n < 20 stays grey');
  assert.deepEqual(tableText(rows, { league: 'nba' }).lines.slice(1),
    ['Tất cả nguồn 1-0 · 100.0% +0.91u · n=1 – – –', 'Circa Sports 1-0 · 100.0% +0.91u · n=1 – – –']);
  assert.equal(tableText(rows, { market: 'ml' }).text, 'Chưa có trận nào đã chấm');
});

test('FOX watch and disputed totals stay out of pooled results while raw FOX grading remains', () => {
  const r={split_source:'fox',source_label:'FOX Sports',method:'tickets',result:'loss',units:-1,market:'total'};
  const rows=[r,{...r,market:'spread',method:'fox_fade60',result:'win',units:0.9091}];
  assert.match(tableText(rows).lines[1],/^Tất cả nguồn – – – –$/);
  assert.match(tableText(rows).lines[2],/FOX Sports ⚠️ .*0-1/);
  assert.equal(tableText(rows,{market:'spread'}).lines.length,0);
});

test('FOX forward record filters by league and excludes pending rows from ROI', () => {
  const node = (tag, attrs = {}, ...children) => [attrs.text, ...children].filter(Boolean).join(' ');
  const ctx = { el: node, tr: s=>s, num: String, pct: v=>v==null?'–':(v*100).toFixed(1)+'%',
    splitSide: (p,l,n)=>p+' '+n, splitTime:String, splitPct:v=>v+'%', resultPill:String, waitPill:()=> 'pending' };
  const watch = vm.runInNewContext(`${record}\n${body.slice(0,body.indexOf('  function splitResultsTable'))}\nfoxWatch`,ctx);
  const row = {method:'fox_fade60',league:'nfl',market:'spread',match:'A@B',public_team:'A',public_pct:60,
    pick:'B',line:4,result:'win',units:0.9091};
  const rows = [row,{...row,result:'pending'},{...row,result:'push',units:0},{...row,league:'nba',result:'loss'}];
  const text = watch(rows,{league:'nfl'});
  assert.match(text,/W–L–P 1–0–1 · 100.0% .*ROI 45.5% · Chờ 1/);
  assert.match(text,/A 60% Vé → B 4/);
  assert.doesNotMatch(text,/NBA/);
});
