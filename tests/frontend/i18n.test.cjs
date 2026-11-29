const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { createI18n } = require('../../src/actions_tracker/templates/static/i18n.js');

const INDEX_PATH = path.join(__dirname, '../../src/actions_tracker/templates/index.html');

function tabContract() {
  const source = fs.readFileSync(INDEX_PATH, 'utf8');
  const tabs = [...source.matchAll(
    /<button\b(?=[^>]*\brole="tab")(?=[^>]*\bdata-tab="([^"]+)")[^>]*>([^<]+)<\/button>/g,
  )].map((match) => ({ id: match[1], label: match[2].trim() }));
  const helpMatch = source.match(/\bconst TAB_HELP = (\{[\s\S]*?\n  \});/);
  assert.ok(helpMatch, 'index.html must expose the literal TAB_HELP contract');
  const help = vm.runInNewContext(`(${helpMatch[1]})`, Object.create(null));
  return { tabs, help };
}

function environment(saved, search = '', languages = []) {
  const values = new Map(saved ? [['actions-language', saved]] : []);
  const documentElement = { lang: '' };
  const location = { search, pathname: '/actions-tracker/', hash: '', reloads: 0, reload() { this.reloads += 1; } };
  const history = {
    state: null, replacements: [],
    replaceState(_state, _title, url) {
      this.replacements.push(url);
      const query = String(url).match(/\?([^#]*)/); location.search = query ? `?${query[1]}` : '';
    },
  };
  return {
    values,
    root: {
      document: { documentElement },
      localStorage: { getItem: (key) => values.get(key) || null, setItem: (key, value) => values.set(key, value) },
      location, history, navigator: { languages, language: languages[0] || '' },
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

test('a shared lang URL opens directly in that language and overrides the saved locale', () => {
  const { root, values } = environment('en', '?source=friend&lang=hi');
  const i18n = createI18n(root);
  assert.equal(i18n.locale(), 'hi');
  assert.equal(i18n.localeTag(), 'hi-IN');
  assert.equal(root.document.documentElement.lang, 'hi');
  assert.equal(i18n.text('Kèo sắp tới'), 'आगामी पिक्स');
  assert.equal(values.get('actions-language'), 'hi');

  i18n.setLocale('en');
  assert.equal(values.get('actions-language'), 'en');
  assert.equal(root.history.replacements.at(-1), '/actions-tracker/?source=friend&lang=en');
  assert.equal(createI18n(root).locale(), 'en', 'refresh follows the visitor\'s latest selection, not the old shared language');

  const malformed = environment('en', '?broken=%E0%A4%A&lang=hi');
  const malformedI18n = createI18n(malformed.root);
  malformedI18n.setLocale('ko');
  assert.match(malformed.root.history.replacements.at(-1), /[?&]lang=ko(?:&|$)/);

  const invalid = environment('ko', '?lang=not-a-language');
  assert.equal(createI18n(invalid.root).locale(), 'ko');
});

test('a first-time visitor defaults to a supported phone language without overriding a saved choice', () => {
  assert.equal(createI18n(environment(null, '', ['ko-KR', 'en-US']).root).locale(), 'ko');
  assert.equal(createI18n(environment(null, '', ['fr-FR', 'hi-IN']).root).locale(), 'hi');
  assert.equal(createI18n(environment('en', '', ['ko-KR']).root).locale(), 'en');
  assert.equal(createI18n(environment('en', '?lang=es', ['ko-KR']).root).locale(), 'es');
});

test('every navigation tab and tab guide has a direct translation in all six locales', () => {
  const i18n = createI18n({});
  const { tabs, help } = tabContract();
  assert.ok(tabs.length >= 15, 'the complete primary navigation is being audited');
  assert.deepEqual(tabs.map((tab) => tab.id), Object.keys(help), 'every tab must have exactly one guide');

  const phrases = [
    ...tabs.map((tab) => [`tab:${tab.id}`, tab.label]),
    ...Object.entries(help).flatMap(([id, values]) => values.slice(1).map((value, index) =>
      [`guide:${id}:${['title', 'purpose', 'reading'][index]}`, value])),
  ];
  for (const locale of i18n.LOCALES) {
    for (const [where, source] of phrases) {
      assert.ok(Object.prototype.hasOwnProperty.call(i18n.dictionaries[locale], source),
        `${locale} is missing ${where}: ${source}`);
      const translated = i18n.dictionaries[locale][source];
      assert.ok(typeof translated === 'string' && translated.trim(), `${locale} has an empty ${where}`);
      if (locale !== 'vi') assert.notEqual(translated, source, `${locale} did not translate ${where}`);
    }
  }
});

test('translateDOM changes every navigation tab label for each non-Vietnamese locale', () => {
  const { tabs } = tabContract();
  for (const locale of ['en', 'zh', 'es', 'hi', 'ko']) {
    const { root } = environment(locale);
    const nodes = tabs.map((tab) => ({ nodeValue: tab.label, parentElement: { closest: () => null } }));
    root.document.nodeType = 9;
    root.document.querySelectorAll = () => [];
    root.document.createTreeWalker = () => {
      let index = 0; return { nextNode: () => nodes[index++] || null };
    };
    const i18n = createI18n(root);
    assert.equal(i18n.translateDOM(root.document), tabs.length, `${locale} must update every tab node`);
    for (let index = 0; index < tabs.length; index += 1) {
      assert.equal(nodes[index].nodeValue, i18n.dictionaries[locale][tabs[index].label],
        `${locale} tab ${tabs[index].id}`);
      assert.notEqual(nodes[index].nodeValue, tabs[index].label, `${locale} tab ${tabs[index].id} stayed Vietnamese`);
    }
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
  assert.equal(i18n.text('Bet của bạn · Total · Under 47,5'), 'Your bet · Total · Under 47,5');
  assert.equal(i18n.text('Line pregame cố định'), 'Fixed pregame line');
  assert.equal(i18n.text('Vé của bạn · Parlay'), 'Your ticket · Parlay');
  assert.equal(i18n.text('Parlay 4 đội'), '4-leg Parlay');
  assert.equal(i18n.text('3 vé · Risk $130.00 · To win $400.00'), '3 tickets · Risk $130.00 · To win $400.00');
  assert.equal(i18n.text('Cần xem lại'), 'Review');
  assert.equal(i18n.text('THEO BÊN ĐÔNG'), 'FOLLOW THE MAJORITY');
  assert.equal(i18n.text('vào'), 'vào', 'short translation keys must not corrupt a longer word');
  for (const [locale, expected] of [['zh', '赢'], ['es', 'Ganada'], ['hi', 'जीत'], ['ko', '승']]) {
    i18n.setLocale(locale); assert.equal(i18n.text('Thắng'), expected);
  }
});

test('every dynamic template prefers its most specific translation in all non-Vietnamese locales', () => {
  const i18n = createI18n({});
  const templateKeys = Object.keys(i18n.dictionaries.vi).filter((key) => key.includes('{'));
  assert.ok(templateKeys.length >= 80);
  const fill = (template) => template.replace(/\{([A-Za-z0-9_]+)\}/g, (_all, key) => `V_${key}`);
  for (const locale of i18n.LOCALES.filter((code) => code !== 'vi')) {
    i18n.setLocale(locale);
    for (const key of templateKeys) {
      assert.equal(i18n.text(fill(key)), fill(i18n.dictionaries[locale][key]), `${locale}: ${key}`);
    }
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

test('locale changes translate in place, preserve sources and accept later external content', () => {
  const { root, values } = environment('vi');
  const parent = { closest: () => null };
  const textNode = { nodeType: 3, nodeValue: 'Kèo sắp tới', parentElement: parent };
  const aria = {
    attrs: { 'aria-label': 'Mở bộ lọc' }, closest: () => null,
    hasAttribute(key) { return Object.prototype.hasOwnProperty.call(this.attrs, key); },
    getAttribute(key) { return this.attrs[key]; }, setAttribute(key, value) { this.attrs[key] = value; },
  };
  root.document.nodeType = 9;
  root.document.querySelectorAll = (selector) => selector === '[aria-label],[title],[placeholder],[data-label]' ? [aria] : [];
  root.document.createTreeWalker = () => {
    let sent = false; return { nextNode: () => sent ? null : (sent = true, textNode) };
  };
  const events = [];
  root.CustomEvent = class { constructor(type, options) { this.type = type; this.detail = options.detail; } };
  root.dispatchEvent = (event) => { events.push({ event, text: textNode.nodeValue, aria: aria.attrs['aria-label'] }); return true; };
  const i18n = createI18n(root);
  i18n.translateDOM(root.document); // record the original Vietnamese source

  assert.equal(i18n.setLocale('en'), true);
  assert.equal(textNode.nodeValue, 'Upcoming picks');
  assert.equal(aria.attrs['aria-label'], 'Open filters');
  assert.equal(i18n.setLocale('zh'), true);
  assert.equal(textNode.nodeValue, '即将开始');
  assert.equal(aria.attrs['aria-label'], '打开筛选');
  assert.equal(i18n.setLocale('vi'), true);
  assert.equal(textNode.nodeValue, 'Kèo sắp tới');
  assert.equal(aria.attrs['aria-label'], 'Mở bộ lọc');
  assert.equal(root.location.reloads, 0);
  assert.deepEqual(events.map(({ event }) => event.detail.locale), ['en', 'zh', 'vi']);
  assert.deepEqual(events.map(({ text }) => text), ['Upcoming picks', '即将开始', 'Kèo sắp tới'],
    'localechange fires synchronously after the DOM is translated');
  assert.equal(values.get('actions-language'), 'vi');

  i18n.setLocale('en');
  textNode.nodeValue = 'Thua'; aria.attrs['aria-label'] = 'Đóng bộ lọc';
  i18n.translateDOM(root.document);
  assert.equal(textNode.nodeValue, 'Loss');
  assert.equal(aria.attrs['aria-label'], 'Close filters');
  i18n.setLocale('zh');
  assert.equal(textNode.nodeValue, '输');
  assert.equal(aria.attrs['aria-label'], '关闭筛选');
  i18n.setLocale('vi');
  assert.equal(textNode.nodeValue, 'Thua');
  assert.equal(aria.attrs['aria-label'], 'Đóng bộ lọc');
});

test('explicit i18n nodes never retranslate Experts into repeated suffixes', () => {
  const { root } = environment('en');
  let marked;
  const child = { nodeType: 3, nodeValue: 'Expert', parentElement: null };
  marked = {
    attrs: { 'data-i18n': 'Expert' }, firstChild: child,
    get textContent() { return child.nodeValue; }, set textContent(value) { child.nodeValue = value; },
    getAttribute(key) { return this.attrs[key]; },
  };
  child.parentElement = { closest: (selector) => selector === '[data-i18n]' ? marked : null };
  root.document.nodeType = 9;
  root.document.querySelectorAll = (selector) => selector === '[data-i18n]' ? [marked] : [];
  root.document.createTreeWalker = () => {
    let sent = false; return { nextNode: () => sent ? null : (sent = true, child) };
  };
  const i18n = createI18n(root);
  for (let pass = 0; pass < 25; pass += 1) i18n.translateDOM(root.document);
  assert.equal(marked.textContent, 'Experts');
  i18n.setLocale('zh'); assert.equal(marked.textContent, '专家');
  i18n.setLocale('vi'); assert.equal(marked.textContent, 'Expert');
});

test('bindSelector creates options, updates accessible labels and switches without reload', () => {
  const { root, values } = environment('vi');
  values.set('actions-active-tab', 'second-half');
  values.set('actions-nav-mode', 'tab');
  const listeners = {};
  const select = {
    options: [], value: '', attrs: {},
    append(option) { this.options.push(option); }, setAttribute(key, value) { this.attrs[key] = value; },
    getAttribute(key) { return this.attrs[key]; },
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
  assert.equal(select.attrs['aria-label'], '语言');
  assert.equal(select.attrs.title, '语言');
  assert.equal(root.location.reloads, 0);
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

test('observer treats an external live-text mutation as the new source for later locales', () => {
  const { root } = environment('en');
  let callback;
  const queued = [];
  root.queueMicrotask = (fn) => queued.push(fn);
  root.MutationObserver = class {
    constructor(fn) { callback = fn; }
    observe() {}
    disconnect() {}
  };
  const body = { nodeType: 1, querySelectorAll: () => [], closest: () => null };
  const textNode = { nodeType: 3, nodeValue: 'Thắng', parentElement: body };
  body.ownerDocument = root.document; root.document.body = body; root.document.nodeType = 9;
  root.document.createTreeWalker = () => {
    let sent = false; return { nextNode: () => sent ? null : (sent = true, textNode) };
  };
  const i18n = createI18n(root);
  i18n.observe(body);
  assert.equal(textNode.nodeValue, 'Win');

  textNode.nodeValue = 'Thua';
  callback([{ type: 'characterData', target: textNode, addedNodes: [] }]);
  assert.equal(queued.length, 1);
  queued.shift()();
  assert.equal(textNode.nodeValue, 'Loss');
  i18n.setLocale('zh'); assert.equal(textNode.nodeValue, '输');
  i18n.setLocale('vi'); assert.equal(textNode.nodeValue, 'Thua');
});

test('observe watches dynamic data-label changes', () => {
  const { root } = environment('en');
  let options;
  root.MutationObserver = class {
    constructor() {}
    observe(_target, value) { options = value; }
    disconnect() {}
  };
  root.document.body = { querySelectorAll: () => [] };
  const observer = createI18n(root).observe();
  assert.ok(options.attributeFilter.includes('data-label'), 'data-label must trigger translation');
  observer.disconnect();
});
