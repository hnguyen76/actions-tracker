const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { spawnSync } = require('node:child_process');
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
  assert.equal(i18n.text('Bet của bạn · Total · Under 47,5'), 'Your bet · Total · Under 47.5');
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
      if (i18n.DIRECT_ONLY.has(key)) {
        // called with its variables only: free text that merely holds its word is left alone
        const vars = Object.fromEntries([...key.matchAll(/\{([A-Za-z0-9_]+)\}/g)].map((m) => [m[1], `V_${m[1]}`]));
        assert.equal(i18n.text(key, vars), fill(i18n.dictionaries[locale][key]), `${locale}: ${key}`);
        continue;
      }
      assert.equal(i18n.text(fill(key)), fill(i18n.dictionaries[locale][key]), `${locale}: ${key}`);
    }
  }
});

test('sentences from the page are translated whole, never word by word', () => {
  const i18n = createI18n({});
  i18n.setLocale('en');
  // a text node between two tags keeps its leading space; "hiện tại" must not become "hiện at"
  const note = ' là mô hình 5.000 lần mô phỏng lịch còn lại, có tính record, point differential và độ khó đối thủ; '
    + 'vì vậy đội seed thấp hơn hiện tại vẫn có thể có xác suất cao hơn.';
  assert.match(i18n.text(note), /^ uses 5,000 simulations .* higher probability\.$/);
  const rules = fs.readFileSync(path.join(__dirname, '../../src/actions_tracker/rules.py'), 'utf8');
  const names = [...rules.matchAll(/"name": "([^"]+)"/g)].map((m) => m[1]);
  assert.equal(names.length, 6);
  // whole, and as the page shortens them: without the league, followed by a pick
  for (const name of names) for (const shown of [name, `${name.replace(/^(NCAAF|NFL) /, '')} · PIT +3`])
    assert.doesNotMatch(i18n.text(shown), /[ạảậầấẩẫăắằặẳẵđẹẻẽệềếểễịỉĩọỏộồốổỗơờớợởỡụủũưừứựửữỵỷỹ]|\bkhi\b/i, shown);
  for (const [source, expected] of [
    ['Trận đá trước 19:00 giờ miền Đông, kèo total có đa số expert (≥ 3) về một bên → đặt bên còn lại.',
      'Kickoff before 19:00 ET and the total has an expert majority (≥ 3) on one side → bet the other side.'],
    ['Kèo total có % tiền cao hơn % số bet từ 15 điểm ở một bên → đặt bên đó.',
      'One side of the total has a money % at least 15 points above its bet % → bet that side.'],
    ['over: 45% số bet · 64% tiền', 'Over: 45% of bets · 64% of money'],
    ['đa số UCLA 5/5 · Mon–Fri: theo', 'majority UCLA 5/5 · Mon–Fri: follow'],
    ['đa số MINN 4/7 · Sat–Sun: đánh ngược', 'majority MINN 4/7 · Sat–Sun: fade'],
    ['đa số PIT 12/17', 'majority PIT 12/17'],
    ['consensus under 3/3 · đá 14h ET', 'consensus Under 3/3 · kickoff 14:00 ET'],
    ['ARMY: mở +1.5 → hiện tại -6.5; close phải giữ dấu âm', 'ARMY: opened +1.5 → now -6.5; must still be minus at close'],
    ['NCAAF · Mon–Fri · không đồng thuận (58 kèo)', 'NCAAF · Mon–Fri · split (58 picks)'],
    ['Sat–Sun · đánh ngược bên đông', 'Sat–Sun · fade the majority'],
    ['đánh ngược bên đông', 'fade the majority'],
    ['Trang 1/3 · 71 dòng', 'Page 1/3 · 71 rows'],
    ['Trang 1/1 · kèo 1–13/13', 'Page 1/1 · picks 1–13 of 13'],
    ['#1 vs đội thắng 8/9', '#1 vs winner of 8/9'],
    ['Trên hòa vốn (đặt)', 'Above break-even (bet)'],
  ]) assert.equal(i18n.text(source), expected, source);
});

test('2H strategy, states and interpolation are complete in all six locales', () => {
  const i18n = createI18n({});
  const keys = [
    'Chiến lược đang dùng', 'NFL spread · đội thua ATS 1H bật lại 2H',
    'Spread: đội thua ATS 1H', '→ chọn lại chính đội đó bằng line 2H',
    'NBA, NCAAF và Total chỉ theo dõi, không tính là kèo đề xuất. Push hoặc thiếu line 1H/2H thật → không có kèo.',
    'CHỜ HALFTIME', 'PUSH — KHÔNG KÈO', 'THIẾU LINE', 'BỎ QUA — THIẾU LINE',
    'ĐANG THEO DÕI', 'THEO DÕI — KHÔNG ĐẶT', 'ĐỀ XUẤT 2H · ĐẶT {stake}u',
    'Kết quả 2H hôm nay', 'Kết quả 2H',
    'Bao gồm kèo đề xuất và theo dõi nghiên cứu. Kèo theo dõi được tính 1u ở odds -110.',
    'Chưa có record 2H hôm nay.', 'Chưa có record 2H phù hợp bộ lọc.',
    'Điểm ESPN/WagerHub · 2H WagerHub ưu tiên · ESPN/BetMGM dự phòng',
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

test('pick signals, consensus decisions and trend states stay complete and unambiguous', () => {
  const i18n = createI18n({});
  const keys = [
    'Tín hiệu', 'Chưa có tín hiệu', 'Tín hiệu cho bên bạn đặt', 'Tín hiệu trước trận',
    'Bỏ qua — tín hiệu ngược nhau', 'Không nên dùng Consensus làm tín hiệu riêng lúc này.',
    'Tín hiệu lịch sử rõ', 'Có lợi, nhưng chưa chắc', 'Chưa thấy lợi thế',
    'Theo bên đông', 'Đánh ngược', 'Chưa đủ mẫu', 'Tránh',
    '{count} kèo chỉ có consensus — bỏ qua',
    '{wins} thắng · {losses} thua trong {count} pick tương tự.',
    '{wins} thắng · {losses} thua · {pushes} hòa trong {count} pick tương tự.',
    '↗ Tăng', '↘ Giảm', '→ Ngang', '● Mới', '○ Hết', 'Xếp hạng tín hiệu', '🔥 Tín hiệu',
    'Đang thắng', 'Đang thua', 'Đang hòa',
  ];
  for (const locale of i18n.LOCALES) for (const key of keys) {
    assert.ok(Object.prototype.hasOwnProperty.call(i18n.dictionaries[locale], key), `${locale}: ${key}`);
    assert.ok(i18n.dictionaries[locale][key].trim(), `${locale} has an empty translation: ${key}`);
    if (locale !== 'vi') assert.notEqual(i18n.dictionaries[locale][key], key, `${locale} left ${key} untranslated`);
  }

  const actionWords = {
    en: { Theo: 'Follow', Ngược: 'Fade', 'Theo dõi': 'Track' },
    zh: { Theo: '跟随', Ngược: '反向', 'Theo dõi': '跟踪' },
    es: { Theo: 'Seguir', Ngược: 'Ir en contra', 'Theo dõi': 'Seguimiento' },
    hi: { Theo: 'फ़ॉलो', Ngược: 'विपरीत', 'Theo dõi': 'ट्रैक' },
    ko: { Theo: '따르기', Ngược: '반대', 'Theo dõi': '추적' },
  };
  for (const [locale, expected] of Object.entries(actionWords)) {
    i18n.setLocale(locale);
    for (const [source, translated] of Object.entries(expected)) assert.equal(i18n.text(source), translated);
  }

  i18n.setLocale('en');
  assert.equal(i18n.text('Expert'), 'Experts');
  assert.equal(i18n.text('Experts'), 'Experts', 'an already translated label must not grow another suffix');
  assert.equal(i18n.text('3 kèo chỉ có consensus — bỏ qua'), '3 consensus-only picks — skip');
  assert.equal(i18n.text('12 thắng · 4 thua · 2 hòa trong 18 pick tương tự.'),
    '12 wins · 4 losses · 2 pushes in 18 similar picks.');
});

test('structured pregame-signal templates exist in every locale and interpolate cleanly', () => {
  const i18n = createI18n({});
  const keys = [
    'Đúng số then chốt {number} — dễ hòa (push)',
    '{period} · pick tương đương {bucket}%: {games} trận · {wins} thắng · {losses} thua',
    'Lịch sử mùa NFL/NCAAF ({period}, pick_count) · {bucket}%: {games} trận · {wins} thắng · {losses} thua',
    'PLAYOFF NÓNG · Đội bạn {mine_abbr} {mine_record} · {mine_place}{mine_chance} | Đối thủ {opponent_abbr} {opponent_record} · {opponent_place}{opponent_chance}',
    'EXPERT THEO NGÀY · {name} đang thua {streak} liên tiếp · lịch sử {rate} (n={sample})',
    'ĐÁM ĐÔNG ĐANG XANH · {bucket}% expert cùng phía · {wins}-{losses} · Win {rate} · ROI {roi}',
    'TREND RADAR · {group} {record} · ROI {roi}{prior}{change}{freshness} · {verdict}',
    'Dự báo cover {pick}{line}: {chance} ({count} kèo tương tự) — chưa kiểm chứng',
    'Line chạy về phía bạn: mở {opened} → nay {current}',
    'Đội bạn nghỉ nhiều hơn: {own} so với {opponent} ngày',
    'CẦU THỦ CHỦ CHỐT · {label}: {detail}',
    'Expert cùng bên bạn: {count} người · {hot} đang lời, {cold} đang lỗ (30 ngày)',
    '{label}: vé {tickets} · tiền {money}',
  ];
  for (const locale of i18n.LOCALES) for (const key of keys) {
    assert.ok(Object.hasOwn(i18n.dictionaries[locale], key), `${locale}: ${key}`);
  }
  i18n.setLocale('en');
  const rendered = i18n.text('Line chạy về phía bạn: mở {opened} → nay {current}',
    { opened: '+4.5', current: '+3.5' });
  assert.equal(rendered, 'Line moved toward your side: opened +4.5 → now +3.5');
  assert.equal(i18n.text('Đội bạn sau tuần nghỉ ({own} ngày, đối thủ {opponent})',
    { own: 14, opponent: 7 }), 'Your team is coming off a bye (14 days, opponent 7)');
  assert.equal(i18n.text('ngoài field'), 'outside the playoff field');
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
  assert.equal(textNode.nodeValue, '即将开始的投注');
  assert.equal(aria.attrs['aria-label'], '打开筛选');
  assert.equal(i18n.setLocale('vi'), true);
  assert.equal(textNode.nodeValue, 'Kèo sắp tới');
  assert.equal(aria.attrs['aria-label'], 'Mở bộ lọc');
  assert.equal(root.location.reloads, 0);
  assert.deepEqual(events.map(({ event }) => event.detail.locale), ['en', 'zh', 'vi']);
  assert.deepEqual(events.map(({ text }) => text), ['Upcoming picks', '即将开始的投注', 'Kèo sắp tới'],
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

test('past summaries translate an empty nested record in every non-Vietnamese locale', () => {
  const source = fs.readFileSync(INDEX_PATH, 'utf8');
  assert.match(source, /tr\("Kết quả theo bên đông: \{record\}"[\s\S]*?tr\("Chưa có dữ liệu"\)/);
  assert.match(source, /tr\("Kết quả đánh ngược bên đông: \{record\}"[\s\S]*?tr\("Chưa có dữ liệu"\)/);

  const expected = {
    en: 'Follow-majority result: No data yet',
    zh: '跟随多数结果：暂无数据',
    es: 'Resultado siguiendo a la mayoría: Aún no hay datos',
    hi: 'बहुमत फ़ॉलो नतीजा: अभी डेटा नहीं है',
    ko: '다수 따르기 결과: 아직 데이터 없음',
  };
  for (const [locale, value] of Object.entries(expected)) {
    const { root } = environment(locale);
    const i18n = createI18n(root);
    const record = i18n.text('Chưa có dữ liệu');
    assert.equal(i18n.text('Kết quả theo bên đông: {record}', { record }), value);
  }
});

test('long archived player rankings do not block startup when translated again', () => {
  // This reproduces an archived ESPN ranking shown while building today's results.
  // The previous template matcher spent minutes backtracking on this input.
  // Isolate it so a regression fails with a timeout instead of hanging the suite.
  const script = `
    const assert = require('node:assert/strict');
    const { createI18n } = require(process.argv[1]);
    const input = '⚪ ESPN · League-wide top 10 by statistic: ' + Array.from({ length: 9 }, (_, n) =>
      'CIN · Player ' + n + ' · #1 Passing TD: 30 · season 2026 · updated 12/06/2026, 12:30 PM ET').join('; ');
    for (const locale of ['vi', 'en', 'zh', 'es', 'hi', 'ko']) {
      const i18n = createI18n({ navigator: { language: locale } });
      const translated = i18n.text(input);
      assert.equal(typeof translated, 'string');
      if (locale === 'en') assert.equal(translated, input);
      // A required literal is present, but does not leave enough characters
      // for all adjacent placeholders in the old catastrophic template.
      assert.equal(typeof i18n.text(input + ' · đã tải lúc a'), 'string');
      if (locale === 'en') {
        // Lots of possible earlier separators, but the final two placeholders
        // cannot both fit after the last literal. This previously took >4 s.
        assert.equal(typeof i18n.text(('a · a ').repeat(1500) + ' · đã tải lúc a'), 'string');
      }
    }
  `;
  const modulePath = path.resolve(__dirname, '../../src/actions_tracker/templates/static/i18n.js');
  const result = spawnSync(process.execPath, ['-e', script, modulePath], { encoding: 'utf8', timeout: 5000 });
  assert.ifError(result.error);
  assert.equal(result.status, 0, result.stderr);
});

// Tab switches froze ~2 s on phones (Dec 2026): every render rewrote <html lang> (a whole-page restyle) and
// walked the whole page; in English the 2048-entry cache was wiped on overflow and each string was matched
// against every phrase with freshly built patterns.
test('translateDOM never rewrites an unchanged html lang', () => {
  const { root } = environment('en');
  let writes = 0, lang = '';
  Object.defineProperty(root.document.documentElement, 'lang', { get: () => lang, set: (v) => { writes += 1; lang = v; } });
  root.document.querySelectorAll = () => [];
  const i18n = createI18n(root);
  for (let i = 0; i < 5; i += 1) i18n.translateDOM(root.document);
  assert.equal(lang, 'en');
  assert.equal(writes, 1);
});

test('in Vietnamese, before any other language was shown, a DOM pass reads nothing', () => {
  const { root } = environment('vi');
  root.document.querySelectorAll = () => { throw new Error('walked the DOM'); };
  root.document.createTreeWalker = () => { throw new Error('walked the DOM'); };
  const i18n = createI18n(root);
  assert.equal(i18n.translateDOM(root.document), 0);
  // after English was shown, going back to Vietnamese restores the page: the pass runs again
  root.document.querySelectorAll = () => [];
  root.document.createTreeWalker = () => ({ nextNode: () => null });
  i18n.setLocale('en'); i18n.setLocale('vi');
  let walked = false;
  root.document.createTreeWalker = () => { walked = true; return { nextNode: () => null }; };
  i18n.translateDOM(root.document);
  assert.equal(walked, true);
});

test('strings without letters come back unchanged and thousands of strings translate quickly', () => {
  const i18n = createI18n({});
  i18n.setLocale('en');
  for (const value of ['−110', '3–2', '26/11 13:00', '·']) assert.equal(i18n.text(value), value);
  // decimals follow the language: a point in English, the comma kept in Vietnamese and Spanish
  assert.deepEqual(['+0,45u', '55,6%', 'NEB +1,5', 'FLA -2,5 → -1,5', '50–52,4%', 'Over 2,25'].map((value) => i18n.text(value)),
    ['+0.45u', '55.6%', 'NEB +1.5', 'FLA -2.5 → -1.5', '50–52.4%', 'Over 2.25']);
  assert.equal(i18n.text('J. Allen 1,234 yards, 12 TD'), 'J. Allen 1,234 yards, 12 TD');   // thousands stay
  i18n.setLocale('es'); assert.equal(i18n.text('55,6%'), '55,6%');
  i18n.setLocale('vi'); assert.equal(i18n.text('NEB +1,5'), 'NEB +1,5');
  i18n.setLocale('en');
  const sources = Array.from({ length: 3000 }, (_, i) => `Kèo đã qua · Đang thắng · ${i} · Kết quả`);
  const start = Date.now();
  const out = sources.map((value) => i18n.text(value));
  assert.equal(out[7], 'Past picks · Winning · 7 · Result');   // the dictionary's wording; "picks" is not re-capitalised
  assert.ok(Date.now() - start < 3000, `3000 strings took ${Date.now() - start} ms`);   // ~0,1 s now, ~1,5 s before
});


test('"over" and "under" in an English sentence stay ordinary words; the bet names still translate', () => {
  const i18n = createI18n({}); i18n.setLocale('en');
  assert.equal(i18n.text('LOU turned the ball over during this stretch.'), 'LOU turned the ball over during this stretch.');
  assert.equal(i18n.text('Compare third-down conversions and rushing over the next two drives.'), 'Compare third-down conversions and rushing over the next two drives.');
  assert.equal(i18n.text('under pressure'), 'under pressure');
  assert.equal(i18n.text('Over 52.5'), 'Over 52.5');
  i18n.setLocale('es');
  assert.equal(i18n.text('Over 52.5'), 'Más de 52.5');
});

test('weather, injury news, rule names and forecast groups read in English', () => {
  const i18n = createI18n({}); i18n.setLocale('en');
  assert.equal(i18n.text('48°F · rain 0% · gió 6 mph (gusts 10)'), '48°F · rain 0% · wind 6 mph (gusts 10)');
  assert.equal(i18n.text('Michael Porter: chưa chắc ra sân; chờ quyết định sát giờ'), 'Michael Porter: questionable; game-time decision');
  assert.equal(i18n.text('James Peoples: được xác nhận sẵn sàng thi đấu'), 'James Peoples: cleared to play');
  assert.equal(i18n.text('NCAAF · Mon–Fri · không đồng thuận · 5-7 picks'), 'NCAAF · Mon–Fri · split · 5-7 picks');
  assert.match(i18n.text('Total: theo side có tiền lớn'), /follow the side with the bigger money/);
});

test('every label of the live game stats table has its own translation', () => {
  const match = fs.readFileSync(INDEX_PATH, 'utf8').match(/\bconst LIVE_STAT_ROWS = (\{[\s\S]*?\n  \});/);
  assert.ok(match, 'index.html holds the LIVE_STAT_ROWS table');
  const rows = vm.runInNewContext(`(${match[1]})`);
  const i18n = createI18n({});
  for (const [, label] of [...rows.football, ...rows.nba].filter(([, text]) => /[^\x00-\x7f]/.test(text)))
    for (const locale of i18n.LOCALES.filter((code) => code !== 'vi'))
      assert.ok(Object.hasOwn(i18n.dictionaries[locale], label), `${locale}: ${label}`);
});
