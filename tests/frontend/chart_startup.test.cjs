const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { createI18n } = require('../../src/actions_tracker/templates/static/i18n.js');

const html = fs.readFileSync(path.resolve(__dirname, '../../src/actions_tracker/templates/index.html'), 'utf8');

function queueContext() {
  const start = html.indexOf('  const pendingCharts = new Map();');
  const end = html.indexOf('\n  const ', start + 8);
  assert.ok(start > 0 && end > start);
  const window = { Chart: null };
  const state = { tab: 'past' };
  const api = vm.runInNewContext(html.slice(start, end) + '\n({whenChartAvailable, drawPendingCharts, pendingCharts})', {
    window, currentTab: () => state.tab,
  });
  return { window, state, ...api };
}

test('late chart library draws only latest canvas data in the still-active tab', () => {
  const { window, state, whenChartAvailable, drawPendingCharts, pendingCharts } = queueContext();
  const calls = [];
  whenChartAvailable('wk', 'past', () => calls.push('old filter'));
  whenChartAvailable('wk', 'past', () => calls.push('latest filter'));
  whenChartAvailable('equity', 'trend', () => calls.push('other tab'));
  state.tab = 'past'; window.Chart = function Chart() {};
  drawPendingCharts();
  assert.deepEqual(calls, ['latest filter']);
  assert.equal(pendingCharts.size, 0);
  whenChartAvailable('wk', 'past', () => calls.push('immediate'));
  assert.deepEqual(calls, ['latest filter', 'immediate']);
});

test('switching tabs before charts load discards old canvas work', () => {
  const { window, state, whenChartAvailable, drawPendingCharts, pendingCharts } = queueContext();
  const calls = [];
  whenChartAvailable('wk', 'past', () => calls.push('past'));
  state.tab = 'upcoming'; window.Chart = function Chart() {};
  drawPendingCharts();
  assert.deepEqual(calls, []);
  assert.equal(pendingCharts.size, 0);
});

test('chart error is shown on the active chart tab and retry creates a fresh script', () => {
  const start = html.indexOf('  function showChartError() {');
  const end = html.indexOf('\n  function render(', start);
  assert.ok(start > 0 && end > start);
  let tab = 'past';
  const window = { actionsChartFailed: true };
  const removed = [];
  let notice, newScript;
  const script = { attributes: [{ name: 'src', value: 'https://example.com/chart.js' }, { name: 'async', value: '' }],
    replaceWith: value => { newScript = value; } };
  const panel = { querySelectorAll: () => [], prepend: value => { notice = value; } };
  const document = {
    querySelectorAll: () => [{ remove: () => removed.push(true) }],
    getElementById: id => id === 'chartjs-script' ? script : id === 'tab-past' ? panel : null,
    createElement: name => ({ name, attrs: {}, setAttribute(key, value) { this.attrs[key] = value; } }),
  };
  const el = (tag, attrs, ...children) => ({ tag, attrs, children, addEventListener(type, fn) { this[type] = fn; } });
  const show = vm.runInNewContext(html.slice(start, end) + '\nshowChartError', { document, window, currentTab: () => tab, el });
  show();
  assert.equal(notice.attrs.role, 'status');
  notice.children[2].click();
  assert.equal(window.actionsChartFailed, false);
  assert.equal(newScript.name, 'script');
  assert.equal(newScript.attrs.src, 'https://example.com/chart.js');
  assert.equal(removed.length, 1);
  notice = null; tab = 'upcoming'; window.actionsChartFailed = true; show();
  assert.equal(notice, null);
});

test('chart error and retry are translated in all supported languages', () => {
  const i18n = createI18n({});
  for (const locale of i18n.LOCALES) {
    i18n.setLocale(locale);
    assert.ok(i18n.text('Không tải được biểu đồ.'));
    assert.ok(i18n.text('Thử lại'));
    if (locale !== 'vi') assert.notEqual(i18n.text('Không tải được biểu đồ.'), 'Không tải được biểu đồ.');
  }
});
