// Opens every tab of the live site (English desktop, English iPhone, Vietnamese desktop) and prints one
// "PROBLEM …" line per fault. Run by site_check.py; the visit counter is blocked so checks are not counted.
const { chromium, devices } = require('playwright');

const SITE = process.argv[2] || 'https://trapradar.pages.dev';
// Letters only Vietnamese uses: é, í, ó … also occur in player and club names.
const VIETNAMESE = '[ạảậầấẩẫăắằặẳẵđẹẻẽệềếểễịỉĩọỏộồốổỗơờớợởỡụủũưừứựửữỵỷỹ]';
const desktop = { viewport: { width: 1360, height: 900 } };
const VIEWS = [['desktop-en', desktop, 'en'], ['iphone-en', devices['iPhone 13'], 'en'], ['desktop-vi', desktop, 'vi']];

// Until the page has made no change for 400 ms (it waits for the parts it loads), at least `least` ms, at most 8 s.
const settle = (page, least) => page.evaluate(least => new Promise(done => {
  const start = performance.now(); let last = start;
  const watch = new MutationObserver(() => { last = performance.now(); });
  watch.observe(document.body, { childList: true, subtree: true, characterData: true });
  const timer = setInterval(() => {
    const now = performance.now();
    if ((now - start >= least && now - last >= 400) || now - start > 8000) { clearInterval(timer); watch.disconnect(); done(); }
  }, 100);
}), least);

(async () => {
  const browser = await chromium.launch();
  await Promise.all(VIEWS.map(async ([name, options, lang]) => {
    const context = await browser.newContext({ ...options, timezoneId: 'America/New_York' });
    const page = await context.newPage(), found = new Set();
    let tab = 'load';
    const problem = text => found.add(`PROBLEM ${name}/${tab}: ${text}`);
    await page.route(/gc\.zgo\.at/, route => route.abort());
    page.on('pageerror', e => problem(`script error ${e.message.slice(0, 200)}`));
    page.on('response', r => { if (r.url().startsWith(SITE) && r.status() >= 400) problem(`HTTP ${r.status()} ${r.url()}`); });
    await page.goto(`${SITE}/?lang=${lang}`, { waitUntil: 'load', timeout: 60000 });
    await settle(page, 3000);
    const tabs = await page.evaluate(() => [...document.querySelectorAll('nav.tabs button')].map(b => b.dataset.tab));
    if (!tabs.length) problem('no tabs');
    for (tab of tabs) {
      await page.evaluate(id => document.querySelector(`nav.tabs button[data-tab="${id}"]`).click(), tab);
      await settle(page, 600);
      for (let pass = 0; pass < 2; pass++) {       // open the folded parts, then the ones inside them
        await page.evaluate(() => document.querySelectorAll('section.panel.active details:not([open])').forEach(d => { d.open = true; }));
        await settle(page, tab === 'upcoming' ? 2500 : 300);
      }
      const seen = await page.evaluate(([letters, english]) => {
        const panel = document.querySelector('section.panel.active'), text = panel ? panel.innerText : '';
        const lines = text.split('\n').map(x => x.trim()).filter(Boolean), pick = re => [...new Set(lines.filter(x => re.test(x)))].slice(0, 5);
        return { empty: text.trim().length < 40, wide: document.documentElement.scrollWidth - innerWidth,
          bad: pick(/\b(NaN|undefined|null|Invalid Date|Infinity)\b|\[object /),
          vietnamese: english ? pick(new RegExp(letters, 'i')) : [], commas: english ? pick(/\d,\d{1,2}(?!\d)/) : [] };
      }, [VIETNAMESE, lang === 'en']);
      if (seen.empty) problem('tab is empty');
      if (seen.wide > 1) problem(`page is ${seen.wide}px wider than the screen`);
      for (const [label, list] of [['bad value', seen.bad], ['Vietnamese left in English', seen.vietnamese], ['decimal comma in English', seen.commas]])
        for (const line of list) problem(`${label}: ${line.slice(0, 160)}`);
    }
    console.log(`${name}: ${tabs.length} tabs`);
    for (const line of found) console.log(line);
    await context.close();
  }));
  await browser.close();
})().catch(e => { console.error(e.stack || String(e)); process.exit(1); });
