const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.resolve(__dirname, '../../src/actions_tracker/templates/index.html'), 'utf8');
const start = html.indexOf('  function researchTab()');
const body = html.slice(start, html.indexOf('\n  function ', start + 10));
const sources = html.slice(html.indexOf('  const splitSources'), html.indexOf('  const splitDates'));
const ids = new Set(Array.from(html.matchAll(/\sid="([^"]+)"/g), m => m[1]));

function run(rows) {
  const made = new Map();
  const node = () => ({ hidden: false, children: [], replaceChildren(...c) { this.children = c; } });
  const document = { getElementById: id => (ids.has(id) ? (made.get(id) || made.set(id, node()).get(id)) : null) };
  const context = {
    document, researchState: { rows }, renderSplitGames() {}, el: () => node(), kpiTile: () => node(),
    researchRecord: () => ({ wins: 0, losses: 0, pushes: 0, pct: null, units: 0 }), num: String, pct: String,
    emptyText: () => '', researchNote: () => node(), MARKET_LABEL: {},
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
