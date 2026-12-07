const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const script = path.resolve(__dirname, '../../src/actions_tracker/templates/static/crowd-splits.js');

class Element {
  constructor(tag) {
    this.tagName = tag.toUpperCase(); this.children = []; this.attributes = {};
    this.dataset = {}; this.style = {}; this.className = ''; this.text = ''; this.events = {};
  }
  set textContent(value) { this.text = String(value); this.children = []; }
  get textContent() { return this.text + this.children.map(c => typeof c === 'string' ? c : c.textContent).join(''); }
  append(...items) { this.children.push(...items); }
  replaceChildren(...items) { this.text = ''; this.children = [...items]; }
  setAttribute(name, value) {
    this.attributes[name] = String(value);
    if (name.startsWith('data-')) this.dataset[name.slice(5)] = String(value);
  }
  getAttribute(name) { return this.attributes[name]; }
  addEventListener(name, fn) { this.events[name] = fn; }
  click() { if (!this.disabled) (this.events.click || this.onclick)?.({currentTarget:this}); }
}
function walk(root) {
  return [root, ...root.children.filter(child => typeof child !== 'string').flatMap(walk)];
}
function byClass(root, name) { return walk(root).filter(e => e.className.split(/\s+/).includes(name)); }

const at = '2026-12-07T23:30:00Z';
const side = (label, line, tickets_pct, money_pct, extra={}) => ({label, line, tickets_pct, money_pct, ...extra});
const quote = (sides, meta={}) => ({sides, captured_at:at, ...meta});
function example() {
  return [
    {game_id:291021, market:'spread', away_name:'Dallas Cowboys', home_name:'Seattle Seahawks', splits:{
      draftkings: quote([side('DAL', 6, 48, 43), side('SEA', -6, 52, 57)]),
      // Source order is intentionally reversed; team labels define the columns.
      circa: quote([side('SEA', -6, 56, 43), side('DAL', 6, 44, 57)],
        {source_label:'VSiN', provider:'Circa Sports', sample_type:'sportsbook'}),
      fliff: quote([{label:'DAL', picks_pct:58, coins_pct:64}, {label:'SEA', picks_pct:42, coins_pct:36}]),
      covers: quote([side('DAL', 6.5, null, null, {picks_pct:43, pick_count:53}),
                     side('SEA', -6.5, null, null, {picks_pct:57, pick_count:70})],
                    {source_label:'Covers', sample_type:'community'}),
    }},
    {game_id:291021, market:'total', away_name:'Dallas Cowboys', home_name:'Seattle Seahawks', splits:{
      draftkings: quote([side('Over', 50.5, 50, 100), side('Under', 50.5, 50, 0)]),
      yahoo: quote([side('Over', 51.5, 70, 81), side('Under', 51.5, 30, 19)]),
      wagertalk: quote([side('Over', null, null, 64),
        side('Under', null, null, 36, {money_derived:true})], {source_label:'WagerTalk', sample_type:'unattributed'}),
    }},
  ];
}

function board(markets = example()) {
  const document = {createElement: tag => new Element(tag)};
  const ctx = {window:{}, document};
  vm.runInNewContext(fs.readFileSync(script, 'utf8'), ctx);
  const host = new Element('section');
  const options = {
    tr:(value,vars={})=>value.replace(/\{(\w+)\}/g, (_,key)=>vars[key] ?? key),
    splitPct:value=>value == null ? '–' : value+'%',
    splitSide:(label,market,line)=>line==null ? label : label+' '+(market==='spread' && line>0 ? '+' : '')+line,
    splitObservedAt:()=>'', splitTime:value=>value || '', numberFormat:()=>new Intl.NumberFormat('en'),
    sourceNames:new Map([['draftkings','DraftKings'],['yahoo','Yahoo Sports'],['fliff','Fliff']]), selection:{},
  };
  const render=items=>ctx.window.CrowdSplits.render(host,items,options);
  render(markets);
  const button=(key,value)=>walk(host).find(e=>e.tagName==='BUTTON' && e.dataset[key]===value);
  const rows=()=>Object.fromEntries(byClass(host,'crowd-chart-row').map(n=>[n.dataset.source,n]));
  const values=node=>byClass(node,'crowd-bar-value').map(v=>v.textContent);
  const tableRow=source=>walk(host).find(e=>e.tagName==='TR' && e.dataset.source===source);
  return {host, render, button, rows, values, tableRow};
}

test('ticket and money charts preserve source-specific percentages and orient both teams consistently', () => {
  const b=board();
  assert.deepEqual(Object.keys(b.rows()).sort(),['circa','draftkings']);
  assert.deepEqual(b.values(b.rows().draftkings), ['48%', '52%']);
  assert.deepEqual(b.values(b.rows().circa), ['44%', '56%']);
  b.button('metric','money_pct').click();
  assert.equal(b.button('metric','money_pct').getAttribute('aria-pressed'),'true');
  assert.deepEqual(b.values(b.rows().circa), ['57%', '43%']);
  assert.deepEqual(Object.keys(b.rows()).sort(),['circa','draftkings']);
  assert.ok(b.tableRow('covers'));
  assert.ok(b.tableRow('fliff'));
  assert.match(b.tableRow('covers').textContent,/6[.,]5/);
});

test('community selections and Fliff Coins have their own chart metrics', () => {
  const b=board();
  b.button('metric','picks_pct').click();
  assert.deepEqual(Object.keys(b.rows()).sort(),['covers','fliff']);
  assert.deepEqual(b.values(b.rows().fliff),['58%','42%']);
  assert.deepEqual(b.values(b.rows().covers),['43%','57%']);
  b.button('metric','coins_pct').click();
  assert.deepEqual(Object.keys(b.rows()),['fliff']);
  assert.deepEqual(b.values(b.rows().fliff),['64%','36%']);
});

test('total charts preserve ties, zero, derived percentages and different market lines', () => {
  const b=board();
  b.button('market','total').click();
  assert.deepEqual(b.values(b.rows().draftkings),['50%','50%']);
  assert.deepEqual(b.values(b.rows().yahoo),['70%','30%']);
  assert.match(b.tableRow('draftkings').textContent,/50[.,]5/);
  assert.match(b.tableRow('yahoo').textContent,/51[.,]5/);
  assert.equal(b.rows().wagertalk,undefined);
  b.button('metric','money_pct').click();
  assert.deepEqual(b.values(b.rows().draftkings),['100%','0%']);
  assert.equal(b.values(b.rows().wagertalk)[1], '36%*');
  assert.equal(byClass(b.rows().draftkings, 'crowd-bar-a')[0].style.flexGrow, 100);
  assert.equal(byClass(b.rows().draftkings, 'crowd-bar-b')[0].style.flexGrow, 0);
  const updated=example();
  updated[1].splits.yahoo.sides[0].money_pct=83;
  updated[1].splits.yahoo.sides[1].money_pct=17;
  b.render(updated);
  assert.equal(b.button('market','total').getAttribute('aria-pressed'),'true');
  assert.equal(b.button('metric','money_pct').getAttribute('aria-pressed'),'true');
  assert.deepEqual(b.values(b.rows().yahoo),['83%','17%']);
});


test('an unpublished opposite side stays missing, while a documented zero remains visible', () => {
  const markets = example();
  markets[0].splits.draftkings.sides[0].tickets_pct = null;
  markets[0].splits.draftkings.sides[1].tickets_pct = 0;
  // A malformed pair is also ineligible to drive the money chart.
  markets[0].splits.circa.sides[1].money_pct = 40;
  const b = board(markets);
  assert.equal(b.rows().draftkings, undefined);
  assert.match(byClass(b.tableRow('draftkings'), 'crowd-cell-value')[0].textContent, /– \/ 43%/);
  assert.match(byClass(b.tableRow('draftkings'), 'crowd-cell-value')[1].textContent, /^0% \/ 57%/);
  b.button('metric', 'money_pct').click();
  assert.deepEqual(Object.keys(b.rows()), ['draftkings']);
  assert.equal(byClass(b.tableRow('covers'), 'crowd-pick-count')[0].textContent, '53');
  b.render([]);
  assert.equal(byClass(b.host, 'crowd-chart-row').length, 0);
  assert.equal(byClass(b.host, 'crowd-empty').length, 1);
});

test('moneyline-only game uses its own teams, preserves complementary labels and has no spread control', () => {
  const b = board([{market:'ml', away_abbr:'DAL', home_abbr:'SEA', splits:{
    circa:quote([side('SEA', null, 28, 12), side('DAL', null, 72, 88)], {provider:'Circa Sports'}),
    wagertalk:quote([side('DAL', null, 31, 55), side('SEA', null, 69, 45, {tickets_derived:true})]),
  }}]);
  assert.equal(b.button('market', 'ml').getAttribute('aria-pressed'), 'true');
  assert.equal(b.button('market', 'spread'), undefined);
  assert.deepEqual(b.values(b.rows().circa), ['72%', '28%']);
  assert.deepEqual(b.values(b.rows().wagertalk), ['31%', '69%*']);
  assert.equal(b.button('metric', 'coins_pct').disabled, true);
});
