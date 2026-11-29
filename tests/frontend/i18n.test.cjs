const test = require('node:test');
const assert = require('node:assert/strict');
const { createI18n } = require('../../src/actions_tracker/templates/static/i18n.js');

function environment(saved) {
  const values = new Map(saved ? [['actions-language', saved]] : []);
  const documentElement = { lang: '' };
  return {
    values,
    root: {
      document: { documentElement },
      localStorage: { getItem: (key) => values.get(key) || null, setItem: (key, value) => values.set(key, value) },
      location: { reloads: 0, reload() { this.reloads += 1; } },
    },
  };
}

test('six locales expose tags and complete matching core dictionaries', () => {
  const i18n = createI18n({});
  assert.deepEqual(i18n.LOCALES, ['vi', 'en', 'zh', 'es', 'hi', 'ko']);
  assert.deepEqual(i18n.TAGS, { vi: 'vi-VN', en: 'en-US', zh: 'zh-CN', es: 'es-ES', hi: 'hi-IN', ko: 'ko-KR' });
  const keys = Object.keys(i18n.dictionaries.vi).sort();
  assert.ok(keys.length >= 100);
  for (const locale of i18n.LOCALES) {
    assert.deepEqual(Object.keys(i18n.dictionaries[locale]).sort(), keys);
    assert.ok(Object.values(i18n.dictionaries[locale]).every((value) => typeof value === 'string' && value.length));
  }
});

test('text translates source phrases, interpolates variables and safely falls back', () => {
  const { root } = environment('en');
  const i18n = createI18n(root);
  assert.equal(i18n.text('Thắng'), 'Win');
  assert.equal(i18n.text('Đặt {count} kèo · tổng {units} unit', { count: 4, units: '2.0' }),
    'Bet 4 picks · 2.0 units total');
  assert.equal(i18n.text('Unknown {value}', { value: 7 }), 'Unknown 7');
  assert.equal(i18n.text('Quét sau {time}'), 'Refresh in {time}');
  assert.equal(i18n.text('Quét sau 02:15'), 'Refresh in 02:15');
  assert.equal(i18n.text('Ngày · Kết quả'), 'Date · Result');
  assert.equal(i18n.text('THEO BÊN ĐÔNG'), 'FOLLOW THE MAJORITY');
  for (const [locale, expected] of [['zh', '赢'], ['es', 'Ganada'], ['hi', 'जीत'], ['ko', '승']]) {
    i18n.setLocale(locale); assert.equal(i18n.text('Thắng'), expected);
  }
});

test('2H strategy, states and interpolation are complete in all six locales', () => {
  const i18n = createI18n({});
  const keys = [
    'Chiến lược đang dùng', 'NFL spread · đội thua ATS 1H bật lại 2H',
    'Spread: đội thua ATS 1H', '→ chọn lại chính đội đó bằng line 2H',
    'NBA, NCAAF và Total chỉ theo dõi, không tính là kèo đề xuất. Push hoặc thiếu line 1H/2H thật → không có kèo.',
    'CHỜ HALFTIME', 'PUSH — KHÔNG KÈO', 'THIẾU LINE', 'BỎ QUA — THIẾU LINE',
    'ĐANG THEO DÕI', 'THEO DÕI — KHÔNG ĐẶT', 'ĐỀ XUẤT 2H · ĐẶT {stake}u',
    'Chưa có kèo đề xuất hôm nay.', 'Điểm ESPN/WagerHub · 2H WagerHub ưu tiên · ESPN/BetMGM dự phòng',
  ];
  for (const locale of i18n.LOCALES) for (const key of keys) {
    assert.ok(Object.prototype.hasOwnProperty.call(i18n.dictionaries[locale], key), `${locale}: ${key}`);
    assert.ok(i18n.dictionaries[locale][key]);
  }
  const strategyNames = { vi: 'Chiến lược đang dùng', en: 'Active strategy', zh: '当前策略',
    es: 'Estrategia activa', hi: 'सक्रिय रणनीति', ko: '현재 전략' };
  for (const [locale, expected] of Object.entries(strategyNames)) {
    i18n.setLocale(locale);
    assert.equal(i18n.text('Chiến lược đang dùng'), expected);
    assert.doesNotMatch(i18n.text('Áp dụng từ {date} · chỉ NFL Spread', { date: '29/11' }), /\{date\}/);
    assert.doesNotMatch(i18n.text('{live} live · {halftime} halftime · {recommendations} kèo đề xuất',
      { live: 3, halftime: 1, recommendations: 1 }), /\{(live|halftime|recommendations)\}/);
  }
  i18n.setLocale('en');
  const english = keys.map((key) => i18n.text(key)).join(' ');
  assert.doesNotMatch(english, /\b(đội|thua|chờ|kèo|ưu tiên|hiệp|không|theo dõi)\b/i);
});

test('translateDOM also localizes unmarked static and live text without touching skipped content', () => {
  const { root } = environment('en');
  const plainParent = { closest: () => null };
  const skippedParent = { closest: (selector) => selector.includes('[data-i18n-skip]') ? {} : null };
  const plainText = { nodeValue: 'Kèo sắp tới', parentElement: plainParent };
  const liveText = { nodeValue: 'Đang thắng · Kết quả', parentElement: plainParent };
  const skippedText = { nodeValue: 'Tiếng Việt', parentElement: skippedParent };
  const nodes = [plainText, liveText, skippedText];
  const aria = {
    attrs: { 'aria-label': 'Mở bộ lọc' }, closest: () => null,
    hasAttribute(key) { return Object.prototype.hasOwnProperty.call(this.attrs, key); },
    getAttribute(key) { return this.attrs[key]; }, setAttribute(key, value) { this.attrs[key] = value; },
  };
  root.document.nodeType = 9;
  root.document.querySelectorAll = (selector) => selector === '[aria-label],[title],[placeholder],[data-label]' ? [aria] : [];
  root.document.createTreeWalker = () => {
    let index = 0; return { nextNode: () => nodes[index++] || null };
  };
  const i18n = createI18n(root);
  assert.equal(i18n.translateDOM(root.document), 3);
  assert.equal(plainText.nodeValue, 'Upcoming picks');
  assert.equal(liveText.nodeValue, 'Winning · Result');
  assert.equal(skippedText.nodeValue, 'Tiếng Việt');
  assert.equal(aria.attrs['aria-label'], 'Open filters');
});

test('saved locale initializes language and setLocale persists only valid selections', () => {
  const { root, values } = environment('ko-KR');
  const i18n = createI18n(root);
  assert.equal(i18n.locale(), 'ko');
  assert.equal(i18n.localeTag(), 'ko-KR');
  assert.equal(root.document.documentElement.lang, 'ko');
  assert.equal(i18n.setLocale('es'), true);
  assert.equal(values.get('actions-language'), 'es');
  assert.equal(root.document.documentElement.lang, 'es');
  assert.equal(i18n.setLocale('invalid'), false);
  assert.equal(i18n.locale(), 'es');
});

test('translateDOM translates text, aria, title and placeholder with no-op loop protection', () => {
  const { root } = environment('en');
  const make = (attrs) => ({
    attrs: { ...attrs }, textContent: '',
    getAttribute(key) { return this.attrs[key]; }, setAttribute(key, value) { this.attrs[key] = value; },
  });
  const label = make({ 'data-i18n': 'Kèo sắp tới' });
  const button = make({ 'data-i18n-aria': 'Mở bộ lọc', 'data-i18n-title': 'Lọc' });
  const input = make({ 'data-i18n-placeholder': 'Chưa có dữ liệu' });
  root.document.querySelectorAll = (selector) => ({
    '[data-i18n]': [label], '[data-i18n-aria]': [button], '[data-i18n-title]': [button],
    '[data-i18n-placeholder]': [input],
  }[selector] || []);
  const i18n = createI18n(root);
  assert.equal(i18n.translateDOM(), 4);
  assert.equal(i18n.translateDOM(), 0);
  assert.equal(label.textContent, 'Upcoming picks');
  assert.equal(button.attrs['aria-label'], 'Open filters');
  assert.equal(button.attrs.title, 'Filter');
  assert.equal(input.attrs.placeholder, 'No data yet');
});

test('bindSelector creates options, sets accessible labels, saves and reloads', () => {
  const { root, values } = environment('vi');
  values.set('actions-active-tab', 'second-half');
  values.set('actions-nav-mode', 'tab');
  const listeners = {};
  const select = {
    options: [], value: '', attrs: {},
    append(option) { this.options.push(option); }, setAttribute(key, value) { this.attrs[key] = value; },
    addEventListener(type, fn) { listeners[type] = fn; }, removeEventListener(type) { delete listeners[type]; },
  };
  root.document.getElementById = (id) => id === 'language-select' ? select : null;
  root.document.querySelector = () => null;
  root.document.createElement = () => ({});
  const i18n = createI18n(root);
  const dispose = i18n.bindSelector('language-select');
  assert.deepEqual(select.options.map((option) => option.value), i18n.LOCALES);
  assert.equal(select.attrs['aria-label'], 'Ngôn ngữ');
  assert.equal(select.attrs.title, 'Ngôn ngữ');
  select.value = 'zh'; listeners.change();
  assert.equal(values.get('actions-language'), 'zh');
  assert.equal(values.get('actions-active-tab'), 'second-half');
  assert.equal(values.get('actions-nav-mode'), 'tab');
  assert.equal(root.location.reloads, 1);
  dispose(); assert.equal(listeners.change, undefined);
});

test('observe batches mutation storms and disconnects while translating to prevent recursive loops', () => {
  const { root } = environment('en');
  let callback, observed, active = false, observeCalls = 0, disconnectCalls = 0;
  const queued = [];
  root.queueMicrotask = (fn) => queued.push(fn);
  root.MutationObserver = class {
    constructor(fn) { callback = fn; }
    observe(target, options) { observed = { target, options }; active = true; observeCalls += 1; }
    disconnect() { active = false; disconnectCalls += 1; }
    takeRecords() { return []; }
  };
  const body = { querySelectorAll: () => [] };
  root.document.body = body;
  let content = '';
  const node = {
    nodeType: 1, attrs: { 'data-i18n': 'Thắng', 'data-i18n-aria': 'Mở bộ lọc', 'aria-label': 'Mở bộ lọc' },
    matches(selector) { return Object.prototype.hasOwnProperty.call(this.attrs, selector.slice(1, -1)); },
    querySelectorAll: () => [],
    get textContent() { return content; },
    set textContent(value) {
      content = value;
      if (active) callback([{ type: 'characterData', target: { nodeType: 3, parentElement: this }, addedNodes: [] }]);
    },
    getAttribute(key) { return this.attrs[key]; },
    setAttribute(key, value) {
      this.attrs[key] = value;
      if (active) callback([{ type: 'attributes', target: this, attributeName: key, addedNodes: [] }]);
    },
  };
  const i18n = createI18n(root);
  const observer = i18n.observe();
  assert.equal(observed.target, body);
  assert.equal(observed.options.subtree, true);
  assert.equal(observed.options.characterData, true);
  assert.equal(observeCalls, 1);
  callback([{ type: 'childList', target: node, addedNodes: [node] }]);
  callback(Array.from({ length: 50 }, () => ({ type: 'attributes', target: node, attributeName: 'aria-label', addedNodes: [] })));
  callback(Array.from({ length: 50 }, () => ({ type: 'characterData', target: { nodeType: 3, parentElement: node }, addedNodes: [] })));
  assert.equal(queued.length, 1, 'all mutations in one tick share one translation flush');
  assert.equal(node.textContent, '');
  queued.shift()();
  assert.equal(node.textContent, 'Win');
  assert.equal(node.attrs['aria-label'], 'Open filters');
  assert.equal(disconnectCalls, 1);
  assert.equal(observeCalls, 2);
  assert.equal(queued.length, 0, 'translation mutations do not recursively schedule another flush');
  observer.disconnect();
  assert.equal(disconnectCalls, 2);
});
