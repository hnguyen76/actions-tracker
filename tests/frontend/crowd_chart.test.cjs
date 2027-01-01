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
  append(...items) {
    for (const item of items) if (typeof item !== 'string') item.parentNode = this;
    this.children.push(...items);
  }
  replaceChildren(...items) { this.text = ''; this.children = []; this.append(...items); }
  replaceWith(item) {
    const list = this.parentNode.children;
    list[list.indexOf(this)] = item;
    item.parentNode = this.parentNode;
  }
  // A test sets `box` to say how wide an element is drawn right now.
  getBoundingClientRect() { Element.measured?.(this); return {width: this.box ?? 0}; }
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
const game = {game_id:291021, away_abbr:'DAL', home_abbr:'SEA', start_time:'2026-12-08T01:15:00Z'};
const markets = ['spread', 'total', 'ml'];
const catalog = [
  {id:'draftkings', label:'DraftKings', markets},
  {id:'yahoo', label:'Yahoo Sports', markets},
  {id:'circa', label:'Circa Sports (VSiN)', markets},
  {id:'scoresandodds', label:'ScoresAndOdds', markets},
  {id:'sbd', label:'Sports Betting Dime', markets},
  {id:'wagertalk', label:'WagerTalk', markets:['total']},
  {id:'covers', label:'Covers', markets},
  {id:'fliff', label:'Fliff', markets},
];
const side = (label, line, tickets_pct, money_pct, extra={}) => ({label, line, tickets_pct, money_pct, ...extra});
const quote = (sides, meta={}) => ({sides, captured_at:at, ...meta});
function example() {
  return [
    {...game, market:'spread', splits:{
      draftkings: quote([side('DAL', 6, 47, 40), side('SEA', -6, 53, 60)]),
      yahoo: quote([side('DAL', 6, 64.2, 59.41), side('SEA', -6, 35.8, 40.59)], {provider:'Action Network'}),
      // The source lists Seattle first. The chart must keep the Dallas/Seattle orientation.
      circa: quote([side('SEA', -6, 56, 43), side('DAL', 6, 44, 57)], {source_label:'VSiN', provider:'Circa Sports'}),
      fliff: quote([{label:'DAL', picks_pct:58, coins_pct:64}, {label:'SEA', picks_pct:42, coins_pct:36}]),
      covers: quote([side('DAL', 5.5, null, null, {picks_pct:43, pick_count:515}),
                     side('SEA', -5.5, null, null, {picks_pct:57, pick_count:677})], {sample_type:'community'}),
    }},
    {...game, market:'total', splits:{
      draftkings: quote([side('Over', 50.5, 50, 100), side('Under', 50.5, 50, 0)]),
      yahoo: quote([side('Over', 51.5, 69.86, 81), side('Under', 51.5, 30.14, 19)]),
      circa: quote([side('Under', 50.5, 60, 51), side('Over', 50.5, 40, 49)], {provider:'Circa Sports'}),
      scoresandodds: quote([side('Over', 51.5, 71, 79), side('Under', 51.5, 29, 21)]),
      sbd: quote([side('Over', 51, 67, 72), side('Under', 51, 33, 28)], {source_type:'article', published_at:at}),
      wagertalk: quote([side('Over', null, null, 64), side('Under', null, null, 36, {money_derived:true})]),
      covers: quote([side('Under', 51.5, null, null, {picks_pct:34,pick_count:307}),
                     side('Over', 51.5, null, null, {picks_pct:66,pick_count:585})], {sample_type:'community'}),
      fliff: quote([{label:'Over',picks_pct:63,coins_pct:68},{label:'Under',picks_pct:37,coins_pct:32}]),
    }},
    {...game, market:'ml', splits:{
      yahoo: quote([side('SEA', null, 82, 59), side('DAL', null, 18, 41)]),
      fliff: quote([{label:'DAL',picks_pct:34,coins_pct:43},{label:'SEA',picks_pct:66,coins_pct:57}]),
    }},
  ];
}

function board(initial = example()) {
  const documentEvents = {}, windowEvents = {};
  const document = {createElement: tag => new Element(tag), createElementNS: (_, tag) => new Element(tag), addEventListener: (name, fn) => { documentEvents[name] = fn; }};
  const ctx = {window:{addEventListener: (name, fn) => { windowEvents[name] = fn; }}, document};
  vm.runInNewContext(fs.readFileSync(script, 'utf8'), ctx);
  const host = new Element('section');
  const options = {
    tr:(value,vars={}) => value.replace(/\{(\w+)\}/g, (_,key)=>vars[key] ?? key),
    splitPct:value=>value == null ? '–' : value+'%',
    splitSide:(label,market,line)=>line==null ? label : label+' '+(market==='spread' && line>0 ? '+' : '')+line,
    splitObservedAt:()=>'', splitTime:value=>value || '', numberFormat:()=>new Intl.NumberFormat('en'),
    sourceNames:new Map(catalog.map(s=>[s.id,s.label])), sourceCatalog:catalog, selection:{},
  };
  const render=items=>ctx.window.CrowdSplits.render(host,items,options);
  render(initial);
  const buttons = () => walk(host).filter(e=>e.tagName==='BUTTON');
  const button = market => buttons().find(e=>e.dataset.market===market);
  const groups = () => byClass(host, 'crowd-source-group');
  const source = id => groups().find(group=>group.dataset.source===id);
  const metrics = id => byClass(source(id), 'crowd-metric-row');
  const row = (id,key) => metrics(id).find(el=>el.dataset.metric===key);
  const values = (id,key) => byClass(row(id,key), 'crowd-bar-value').map(el=>el.textContent);
  const range = () => walk(host).find(e=>e.tagName==='INPUT');
  const hour = () => byClass(host, 'crowd-timeline-label')[0].textContent;
  return {host, options, render, documentEvents, windowEvents, buttons, button, groups, source, metrics, row, values, range, hour};
}

const hours = ['2026-12-07T20:00:00Z', '2026-12-07T21:00:00Z', '2026-12-07T22:00:00Z'];
function withHistory() {
  const input = example();
  input[0].timeline = {history:{draftkings: hours.map((time, i) =>
    [time, quote([side('DAL', 6, 30 + 10 * i, 20 + 10 * i), side('SEA', -6, 70 - 10 * i, 80 - 10 * i)])])}};
  return input;
}

function allSources(b) {
  const ids=b.groups().map(g=>g.dataset.source).filter(id=>id!=='all');
  assert.deepEqual([...ids].sort(),catalog.map(s=>s.id).sort());
  // Sources with numbers keep the catalog order and come first; the rest are folded into one closing line.
  const folded=new Set(byClass(b.host,'crowd-pending-list').flatMap(fold=>byClass(fold,'crowd-source-group').map(g=>g.dataset.source)));
  const shown=ids.filter(id=>!folded.has(id));
  assert.deepEqual(shown,catalog.map(s=>s.id).filter(id=>shown.includes(id)));
  assert.deepEqual(ids,[...shown,...ids.filter(id=>folded.has(id))]);
  for (const id of folded) assert.equal(b.metrics(id).length,0);
  for (const source of catalog) assert.equal(byClass(b.source(source.id),'crowd-source-name')[0].textContent,source.label);
  assert.equal(walk(b.host).some(e=>e.tagName==='TABLE'),false,'the panel must display graphs, not a duplicate table');
  assert.equal(b.buttons().some(e=>e.dataset.metric),false,'source families must never require switching metric tabs');
}

test('spread shows sportsbook tickets and money, Covers picks and Fliff Coins on the initial chart', () => {
  const b=board();
  allSources(b);
  assert.deepEqual(b.values('draftkings','tickets_pct'),['47%','53%']);
  assert.deepEqual(b.values('draftkings','money_pct'),['40%','60%']);
  assert.deepEqual(b.values('yahoo','tickets_pct'),['64.2%','35.8%']);
  assert.deepEqual(b.values('circa','tickets_pct'),['44%','56%']);
  assert.deepEqual(b.values('circa','money_pct'),['57%','43%']);
  assert.deepEqual(b.values('fliff','picks_pct'),['58%','42%']);
  assert.deepEqual(b.values('fliff','coins_pct'),['64%','36%']);
  assert.deepEqual(b.values('covers','picks_pct'),['43%','57%']);
  assert.equal(b.row('fliff','money_pct'),undefined);
  assert.equal(b.row('covers','tickets_pct'),undefined);
  assert.match(b.source('covers').textContent,/515/);
  assert.match(b.source('covers').textContent,/677/);
  assert.match(b.source('covers').textContent,/5[.,]5/);
  assert.ok(!b.source('fliff').textContent.includes('+6'),'a Fliff screenshot has no spread line');
});

test('total draws all eight sources and preserves each market line, a tie, zero and known complements', () => {
  const b=board();
  b.button('total').click();
  allSources(b);
  for (const source of catalog) assert.ok(b.metrics(source.id).length > 0,source.id);
  assert.deepEqual(b.values('draftkings','tickets_pct'),['50%','50%']);
  assert.deepEqual(b.values('draftkings','money_pct'),['100%','0%']);
  const extremes = b.row('draftkings','money_pct');
  assert.equal(byClass(extremes,'crowd-bar-a')[0].style.width,'100%');
  assert.equal(byClass(extremes,'crowd-bar-b')[0].style.width,'0%');
  assert.deepEqual(b.values('scoresandodds','money_pct'),['79%','21%']);
  assert.deepEqual(b.values('sbd','tickets_pct'),['67%','33%']);
  assert.deepEqual(b.values('circa','tickets_pct'),['40%','60%']);
  assert.deepEqual(b.values('fliff','coins_pct'),['68%','32%']);
  assert.deepEqual(b.values('covers','picks_pct'),['66%','34%']);
  assert.deepEqual(b.values('wagertalk','money_pct'),['64%','36%*']);
  assert.equal(b.row('wagertalk','tickets_pct'),undefined);
  assert.match(b.source('draftkings').textContent,/50[.,]5/);
  assert.match(b.source('yahoo').textContent,/51[.,]5/);
});

test('all names stay visible on each tab, with no bars for missing or unsupported markets', () => {
  const b=board();
  for (const market of ['spread','ml']) {
    b.button(market).click();
    allSources(b);
    const unsupported = ['wagertalk'];
    for (const id of unsupported) {
      assert.equal(b.metrics(id).length,0);
      assert.match(b.source(id).textContent,/Total/);
    }
    // ScoresAndOdds supports both markets, but has no observation in this fixture.
    assert.match(b.source('scoresandodds').textContent,/Chưa có dữ liệu/);
    assert.equal(b.metrics('scoresandodds').length,0);
  }
  assert.deepEqual(b.values('yahoo','money_pct'),['41%','59%']);
  assert.deepEqual(b.values('fliff','picks_pct'),['34%','66%']);
});

test('Covers consensus without odds or counts is still a community moneyline pick', () => {
  const data = example();
  data[2].splits.covers = quote([{label:'DAL',picks_pct:78},{label:'SEA',picks_pct:22}],
                                {sample_type:'community',provider:'Covers Consensus Picks'});
  const b=board(data);
  b.button('ml').click();
  assert.deepEqual(b.values('covers','picks_pct'),['78%','22%']);
  assert.equal(b.row('covers','tickets_pct'),undefined);
  assert.equal(b.row('covers','money_pct'),undefined);
  assert.doesNotMatch(b.source('covers').textContent,/null|undefined|NaN/);
});

test('a refresh preserves the selected market and replaces the previous percentages', () => {
  const b = board();
  b.button('total').click();
  const updated = example();
  updated[1].splits.yahoo.sides[0].money_pct=83;
  updated[1].splits.yahoo.sides[1].money_pct=17;
  b.render(updated);
  assert.equal(b.button('total').getAttribute('aria-pressed'),'true');
  assert.deepEqual(b.values('yahoo','money_pct'),['83%','17%']);
  assert.deepEqual(b.values('fliff','coins_pct'),['68%','32%']);
});

test('a missing opposite share stays unknown even when the reported side is zero', () => {
  const input = example();
  input[0].splits.draftkings.sides[0].tickets_pct=null;
  input[0].splits.draftkings.sides[1].tickets_pct=0;
  const b=board(input);
  assert.deepEqual(b.values('draftkings','tickets_pct'),['–','0%']);
  assert.equal(byClass(b.row('draftkings','tickets_pct'),'crowd-bar-a')[0].style.width,'0%');
  assert.equal(b.row('draftkings','tickets_pct').textContent.includes('100%'),false);
  assert.deepEqual(b.values('draftkings','money_pct'),['40%','60%']);
  b.render([{...game,market:'total',splits:{}}]);
  allSources(b);
  for (const source of catalog) assert.equal(b.metrics(source.id).length,0);
});

test('the hour slider redraws the chart while it is held, glides between hours and rests on the nearest', () => {
  const b = board(withHistory());
  const range = b.range();
  assert.equal(range.value, '3', 'starts on the latest reading');
  range.events.pointerdown();
  assert.equal(range.step, 'any', 'a held thumb follows the finger between hours');
  range.value = '0.2';
  range.events.input();
  assert.deepEqual(b.values('draftkings','tickets_pct'), ['30%','70%']);
  assert.ok(b.hour().includes(hours[0]));
  assert.equal(range.getAttribute('aria-valuetext'), b.hour());
  range.value = '1.4';
  range.events.input();
  assert.deepEqual(b.values('draftkings','tickets_pct'), ['40%','60%']);
  assert.deepEqual(b.values('draftkings','money_pct'), ['30%','70%']);
  assert.ok(b.hour().includes(hours[1]));
  assert.equal(b.range(), range, 'the slider must not be rebuilt under the finger');
  range.events.change();
  assert.equal(range.step, '1', 'released: keys move a whole hour again');
  assert.equal(range.value, '1');
  range.value = '3';
  range.events.input();
  assert.deepEqual(b.values('draftkings','tickets_pct'), ['47%','53%']);
  assert.ok(b.hour().includes('Mới nhất'));
  assert.equal(b.button('spread').getAttribute('aria-pressed'), 'true');
});

test('bars slide from the width they show now to the share of the new hour', () => {
  const b = board(withHistory());
  const range = b.range();
  const bar = () => byClass(b.row('draftkings','tickets_pct'), 'crowd-bar-a')[0];
  range.value = '0';
  range.events.input();
  bar().box = 45;                       // caught mid-slide: 45 of a 300 wide track
  bar().parentNode.box = 300;
  let start;
  Element.measured = element => { if (element.className === 'crowd-chart') start = bar().style.width; };
  range.value = '1';
  range.events.input();
  Element.measured = null;
  assert.equal(start, '15%', 'the new bar is first drawn where the old one was');
  assert.equal(bar().style.width, '40%');
});

const trend = (b, key) => byClass(b.row('all', key), 'crowd-trend')[0];

test('an all-sources row comes first with the average sportsbook tickets and money', () => {
  const b=board();
  assert.equal(b.groups()[0].dataset.source,'all');
  assert.match(b.source('all').textContent,/Tất cả nguồn/);
  assert.match(b.source('all').textContent,/3 nguồn/);
  // DraftKings, Yahoo and Circa only: Fliff Coins and Covers picks are not sportsbook tickets or money.
  assert.deepEqual(b.values('all','tickets_pct'),['52%','48%']);
  assert.deepEqual(b.values('all','money_pct'),['52%','48%']);
  assert.equal(trend(b,'tickets_pct'),undefined,'no trend without a first reading');
  b.button('total').click();
  // Six boards, four independent feeds: DraftKings + WagerTalk (money 100 and 64 -> 82), Yahoo + ScoresAndOdds
  // (Action Network's numbers: 70.4 tickets, 80 money), Circa (40, 49) and Sports Betting Dime (67, 72).
  assert.deepEqual(b.values('all','tickets_pct'),['57%','43%']);
  assert.deepEqual(b.values('all','money_pct'),['71%','29%']);
  assert.match(b.source('all').textContent,/4 nguồn độc lập/);
  b.button('ml').click();
  assert.equal(b.source('all'),undefined,'one sportsbook is not a summary');
});

test('the all-sources row shows which side tickets and money moved to since the first reading', () => {
  const input=withHistory();
  input[0].timeline.history.yahoo=[[hours[0], quote([side('DAL',6,70,70),side('SEA',-6,30,30)])]];
  const b=board(input);
  // DraftKings DAL 30 -> 47 and Yahoo 70 -> 64.2: on average DAL +5.6 tickets; money 20 -> 40 and 70 -> 59.41: +4.7.
  assert.equal(trend(b,'tickets_pct').textContent,'DAL ▲6');
  assert.equal(trend(b,'tickets_pct').className,'crowd-trend crowd-side-a');
  assert.equal(trend(b,'money_pct').textContent,'DAL ▲5');
  assert.equal(trend(b,'money_pct').title,'Thay đổi từ '+hours[0]);
  input[0].timeline.history.yahoo=[[hours[0], quote([side('DAL',6,80,80),side('SEA',-6,20,20)])]];
  b.render(input);
  // DraftKings +17 and Yahoo -15.8: +0.6 rounds to 1; money +20 and -20.59 rounds to 0.
  assert.equal(trend(b,'tickets_pct').textContent,'DAL ▲1');
  assert.equal(trend(b,'money_pct').textContent,'=');
  input[0].timeline.history.yahoo=[[hours[0], quote([side('DAL',6,90,90),side('SEA',-6,10,10)])]];
  b.render(input);
  assert.equal(trend(b,'tickets_pct').textContent,'SEA ▲4');
  assert.equal(trend(b,'tickets_pct').className,'crowd-trend crowd-side-b');
});

test('the all-sources row follows the history slider', () => {
  const input=withHistory();
  input[0].timeline.history.yahoo=hours.map((time,i)=>[time, quote([side('DAL',6,60-5*i,60),side('SEA',-6,40+5*i,40)])]);
  const b=board(input);
  const r=b.range();
  r.value='1'; r.events.input();
  // At 21:00: DraftKings 40 and Yahoo 55 tickets (47.5 -> 48); moved from 30 and 60: +2.5 rounds to 3.
  assert.deepEqual(b.values('all','tickets_pct'),['48%','52%']);
  assert.equal(trend(b,'tickets_pct').textContent,'DAL ▲3');
});

const flowParts = b => {
  const flow=byClass(b.source('all'),'crowd-flow')[0];
  const drawn=name=>walk(flow).find(e=>e.attributes.class===name);
  return {flow, drawn, cols:byClass(flow,'crowd-flow-col')};
};

test('the all-sources row charts the hourly flow: money as an area around 50%, tickets as a line', () => {
  const input=withHistory();
  input[0].timeline.history.yahoo=hours.map((time,i)=>[time, quote([side('DAL',6,60-5*i,60),side('SEA',-6,40+5*i,40)])]);
  const b=board(input);
  const {flow, drawn, cols}=flowParts(b);
  assert.equal(cols.length,3);
  // DAL tickets (30+60)/2=45, 47.5, 50 and money (20+60)/2=40, 45, 50. The biggest lean is under 15 points,
  // so 15 points fill the chart: 40% sits 10/15 of 46 below the middle (80.67), 50% on it.
  assert.equal(drawn('crowd-flow-money').attributes.points,'16.67,80.67 50,65.33 83.33,50');
  assert.equal(drawn('crowd-flow-tickets').attributes.points,'16.67,65.33 50,57.67 83.33,50');
  assert.match(drawn('crowd-flow-area-b').attributes.d,/^M16\.67,50L16\.67,80\.67L50,65\.33L83\.33,50L83\.33,50Z$/);
  assert.match(drawn('crowd-flow-area-a').attributes.d,/^M16\.67,50L16\.67,50L50,50L83\.33,50L83\.33,50Z$/,'no money above 50%: a flat area');
  assert.deepEqual(cols.map(c=>c.className.includes('crowd-flow-now')),[false,false,true]);
  assert.match(flow.getAttribute('aria-label'),/DAL · Vé 45% → 50% · Tiền 40% → 50%/);
  assert.match(cols[0].title,/Vé 45% · Tiền 40%/);
  const r=b.range();
  r.value='0'; r.events.input();
  const held=flowParts(b);
  assert.deepEqual(held.cols.map(c=>c.className.includes('crowd-flow-now')),[true,false,false]);
  // the slider's hour carries a dot on each line
  assert.deepEqual(byClass(held.cols[0],'crowd-flow-dot').map(d=>d.style.top),['65.33%','80.67%']);
  assert.equal(byClass(board(example()).host,'crowd-flow').length,0,'no history, no chart');
});

test('the money area ends exactly where money crosses 50% between two hours', () => {
  const input=withHistory();
  // DraftKings money 20, 30, 40 with Yahoo 90, 70, 50: the average goes 55 -> 50 -> 45.
  input[0].timeline.history.yahoo=hours.map((time,i)=>[time, quote([side('DAL',6,50,90-20*i),side('SEA',-6,50,10+20*i)])]);
  const first=flowParts(board(input));
  assert.match(first.drawn('crowd-flow-area-a').attributes.d,/^M16\.67,50L16\.67,34\.67L50,50L83\.33,50/);
  // 60 -> 40 with nothing recorded at 50: the crossing is drawn half way between the two hours.
  input[0].timeline.history.draftkings=hours.slice(0,2).map((time,i)=>[time, quote([side('DAL',6,50,60-20*i),side('SEA',-6,50,40+20*i)])]);
  input[0].timeline.history.yahoo=hours.slice(0,2).map((time,i)=>[time, quote([side('DAL',6,50,60-20*i),side('SEA',-6,50,40+20*i)])]);
  const crossed=flowParts(board(input));
  assert.match(crossed.drawn('crowd-flow-area-a').attributes.d,/^M25,50L25,19\.33L50,50L75,50L75,50Z$/);
  assert.match(crossed.drawn('crowd-flow-area-b').attributes.d,/^M25,50L25,50L50,50L75,80\.67L75,50Z$/);
});

test('boards that republish one feed count once, and a mirror that stopped updating is left out', () => {
  const input=example();
  const q=(tickets,money,meta)=>quote([side('DAL',6,tickets,money),side('SEA',-6,100-tickets,100-money)],meta);
  // DraftKings 40/30. Action Network's numbers three times over (60/70): one vote, not three.
  input[0].splits={draftkings:q(40,30),action_network:q(60,70),scoresandodds:q(60,70),fox:q(60,70)};
  const b=board(input);
  assert.deepEqual(b.values('all','tickets_pct'),['50%','50%']);
  assert.deepEqual(b.values('all','money_pct'),['50%','50%']);
  assert.match(b.source('all').textContent,/2 nguồn độc lập/);
  // ScoresAndOdds still shows numbers first seen a day ago (90/90); FOX moved an hour ago. Only FOX counts.
  const day='2026-12-06T22:00:00Z', hour='2026-12-07T22:00:00Z';
  input[0].splits={draftkings:q(40,30),scoresandodds:q(90,90),fox:q(60,70)};
  input[0].timeline={history:{
    draftkings:[[hour,q(40,30,{captured_at:hour})]],
    scoresandodds:[[day,q(90,90,{captured_at:day})],[hour,q(90,90,{captured_at:day})]],
    fox:[[day,q(90,90,{captured_at:day})],[hour,q(60,70,{captured_at:hour})]],
  }};
  b.render(input);
  assert.deepEqual(b.values('all','tickets_pct'),['50%','50%']);
  assert.deepEqual(b.values('all','money_pct'),['50%','50%']);
  // Both mirrors changed within three hours of each other: their median.
  input[0].timeline.history.scoresandodds[1]=[hour,q(90,90,{captured_at:'2026-12-07T20:30:00Z'})];
  b.render(input);
  assert.deepEqual(b.values('all','tickets_pct'),['58%','42%']);
});

test('the summary names the side money backs harder than tickets, and how much larger its bets are', () => {
  const input=example();
  const q=(tickets,money)=>quote([side('DAL',6,tickets,money),side('SEA',-6,100-tickets,100-money)]);
  // SEA holds 36% of tickets and 59% of money on both feeds: +23, and its average bet is
  // (59/36) / (41/64) = 2.56 times a DAL bet.
  input[0].splits={draftkings:q(64,41),yahoo:q(64,41)};
  const chip=byClass(board(input).source('all'),'crowd-edge')[0];
  assert.equal(chip.textContent,'💰 SEA +23 · ×2.6');
  assert.equal(chip.className,'crowd-edge crowd-side-b');
  assert.match(chip.title,/23/);
  input[0].splits={draftkings:q(64,62),yahoo:q(64,61)};
  assert.equal(byClass(board(input).source('all'),'crowd-edge').length,0,'under 5 points is not an edge');
  // the chip is the difference of the two shares the row shows: DAL tickets 59.5 reads 60%, so SEA holds 40% of
  // tickets and 58% of money: +18 (the unrounded gap is 17.5)
  input[0].splits={draftkings:q(59,42),yahoo:q(60,42)};
  assert.match(byClass(board(input).source('all'),'crowd-edge')[0].textContent,/^💰 SEA \+18 /);
});

test('the line under the slider is DraftKings\' line, the one the game card shows, not the boards\' median', () => {
  const input=withHistory();
  const book=[6, 7, 6.5], mirror=[5, 5, 5.5];     // FOX and Yahoo republish an older number
  input[0].timeline.history.draftkings=hours.map((time,i)=>[time, quote([side('DAL',book[i],30+10*i,20+10*i),side('SEA',-book[i],70-10*i,80-10*i)])]);
  for (const id of ['yahoo','fox']) input[0].timeline.history[id]=hours.map((time,i)=>[time, quote([side('DAL',mirror[i],60-5*i,60),side('SEA',-mirror[i],40+5*i,40)])]);
  input[0].splits.draftkings=input[0].timeline.history.draftkings.at(-1)[1];
  const b=board(input);
  assert.match(b.hour(), /Spread DAL \+6[.,]5 \(\+7 → \+6[.,]5\)$/);
  // "Latest" follows the reading shown now when it is newer than the last recorded hour
  input[0].splits.draftkings=quote([side('DAL',7.5,50,40),side('SEA',-7.5,50,60)]);
  const live=board(input);
  assert.match(live.hour(), /Spread DAL \+7[.,]5 \(\+6[.,]5 → \+7[.,]5\)$/);
  const r=live.range(); r.value='1'; r.events.input();
  assert.match(live.hour(), /Spread DAL \+7 \(\+6 → \+7\)$/, 'an earlier hour keeps its own line');
  delete input[0].timeline.history.draftkings;                  // without DraftKings: the median of the others
  input[0].splits={yahoo:input[0].splits.yahoo};
  assert.match(board(input).hour(), /Spread DAL \+5[.,]5/);
});

test('Kalshi and Polymarket show each team\'s price and the dollars traded, outside the sportsbook average', () => {
  const input=example();
  input[2].splits.kalshi=quote([{label:'DAL',price_pct:31.5},{label:'SEA',price_pct:68.5}], {volume_usd:787000, provider:'Kalshi'});
  input[2].splits.polymarket=quote([{label:'SEA',price_pct:66},{label:'DAL',price_pct:34}], {volume_usd:1250000});
  input[2].splits.draftkings=quote([side('DAL',null,40,30),side('SEA',null,60,70)]);
  const b=board(input);
  b.button('ml').click();
  assert.deepEqual(b.values('kalshi','price_pct'),['31.5%','68.5%']);
  assert.deepEqual(b.values('polymarket','price_pct'),['34%','66%']);
  assert.equal(byClass(b.source('kalshi'),'crowd-volume')[0].textContent,'$787K');
  assert.equal(byClass(b.source('polymarket'),'crowd-volume')[0].textContent,'$1.25M');
  assert.match(b.source('kalshi').textContent,/xác suất thắng/);
  assert.equal(b.row('kalshi','tickets_pct'),undefined);
  // DraftKings 30 and Yahoo 18 tickets for Dallas; the market prices are not tickets or money.
  assert.deepEqual(b.values('all','tickets_pct'),['29%','71%']);
  assert.match(b.source('all').textContent,/2 nguồn/);
});

test('fixture history keeps its slider visible while loading, missing or retrying', () => {
  const {host, options, render} = board();
  const label = () => byClass(host, 'crowd-timeline-label')[0];
  let attempts = 0;
  options.retryHistory = () => { attempts++; };
  for (const [state, message] of [['loading', 'Đang tải dữ liệu…'], ['empty', 'Chưa có dữ liệu'],
    ['error', 'Không tải được dữ liệu.']]) {
    options.historyStatus = state;
    render(example());
    assert.match(label().textContent, new RegExp(message));
    assert.equal(walk(label()).find(element => element.tagName === 'INPUT').disabled, true);
    assert.ok(byClass(host, 'crowd-bar').length > 0);
  }
  byClass(host, 'crowd-timeline').flatMap(walk).find(element => element.tagName === 'BUTTON').click();
  assert.equal(attempts, 1);
});

test('app switching restores a held slider and its first value change redraws the chart', () => {
  const b = board(withHistory());
  const range = b.range();
  range.events.pointerdown();
  range.value = '1.3';
  range.events.input();
  b.documentEvents.visibilitychange();
  assert.equal(range.step, '1');
  assert.equal(range.value, '1');

  range.events.pointerdown();
  b.windowEvents.pagehide();
  b.windowEvents.pageshow();
  assert.equal(range.step, '1');
  range.value = '2';
  range.events.change();
  assert.deepEqual(b.values('draftkings', 'tickets_pct'), ['50%', '50%']);
  assert.equal(b.range(), range);
});

test('FOX totals keep their labels but never move the average, baseline or hourly chart', () => {
  const input=example(), total=input[1];
  const q=(a)=>quote([side('Over',51,a,a),side('Under',51,100-a,100-a)]);
  total.splits={fox:q(10),yahoo:q(80),draftkings:q(70)};
  total.timeline={history:{
    fox:[[hours[0],q(40)],[hours[1],q(15)]],
    yahoo:[[hours[1],q(60)],[hours[2],q(80)]],
    draftkings:[[hours[1],q(60)],[hours[2],q(70)]],
  }};
  input[0].splits.fox=quote([side('DAL',6,90,90),side('SEA',-6,10,10)]);
  input[2].splits.fox=input[0].splits.fox;
  const b=board(input);
  // FOX carries Action Network's numbers, like Yahoo: DraftKings, that feed and Circa.
  assert.match(b.source('all').textContent,/3 nguồn độc lập/);
  assert.doesNotMatch(b.source('fox').textContent,/⚠/);
  b.button('total').click();
  assert.match(b.source('fox').textContent,/⚠/);
  assert.deepEqual(b.values('fox','tickets_pct'),['10%','90%']);
  assert.deepEqual(b.values('all','money_pct'),['75%','25%']);
  assert.match(b.source('all').textContent,/2 nguồn/);
  assert.equal(trend(b,'tickets_pct').textContent,'Over ▲15');
  assert.match(byClass(b.source('all'),'crowd-flow')[0].getAttribute('aria-label'),/Vé 60% → 75%/);
  const slider=b.range();
  slider.value='1';slider.events.input();
  assert.deepEqual(b.values('all','tickets_pct'),['60%','40%']);
  assert.deepEqual(b.values('fox','tickets_pct'),['15%','85%']);
  b.button('ml').click();
  assert.doesNotMatch(b.source('fox').textContent,/⚠/);
  assert.deepEqual(b.values('all','tickets_pct'),['54%','46%']);
});

test('an hour when the books moved the spread gets a green (up) or red (down) edge and the new line', () => {
  const input=withHistory();
  const lines=[6, 7, 6.5];     // DAL +6 -> +7 (up) -> +6.5 (down), the same on both books
  input[0].timeline.history.draftkings=hours.map((time,i)=>[time, quote([side('DAL',lines[i],30+10*i,20+10*i),side('SEA',-lines[i],70-10*i,80-10*i)])]);
  input[0].timeline.history.yahoo=hours.map((time,i)=>[time, quote([side('DAL',lines[i],60-5*i,60),side('SEA',-lines[i],40+5*i,40)])]);
  const {cols}=flowParts(board(input));
  assert.deepEqual(cols.map(c=>c.className.includes('crowd-flow-up')),[false,true,false]);
  assert.deepEqual(cols.map(c=>c.className.includes('crowd-flow-down')),[false,false,true]);
  assert.equal(cols[1].getAttribute('data-line-move'),'+6→+7');
  assert.equal(byClass(cols[1],'crowd-flow-flag')[0].textContent,'+7');
  assert.match(cols[2].title,/Spread \+7 → \+6[.,]5/);
  const still=board(withHistory());     // the line never moved: no edges
  assert.equal(byClass(still.host,'crowd-flow-up').length+byClass(still.host,'crowd-flow-down').length,0);
});

test('under the flow chart each line move shows money and tickets before and after, marked with or against it', () => {
  const input=withHistory();
  const lines=[6, 7, 6.5];     // DAL +6 -> +7 (SEA dearer) -> +6.5 (DAL dearer)
  input[0].timeline.history.draftkings=hours.map((time,i)=>[time, quote([side('DAL',lines[i],30+10*i,20+10*i),side('SEA',-lines[i],70-10*i,80-10*i)])]);
  input[0].timeline.history.yahoo=hours.map((time,i)=>[time, quote([side('DAL',lines[i],60-5*i,60),side('SEA',-lines[i],40+5*i,40)])]);
  const b=board(input);
  const box=byClass(b.source('all'),'crowd-moves')[0];
  assert.equal(box.getAttribute('data-moves'),'2');
  const rows=byClass(box,'crowd-move');
  assert.deepEqual(rows.map(r=>r.getAttribute('data-move')),['+6→+7','+7→+6.5']);
  // Σ per hour (one vote per feed): money 40, 45, 50 and tickets 45, 47.5 (shown 48), 50 on DAL.
  const read=row=>byClass(row,'crowd-move-flow').map(part=>byClass(part,'crowd-move-item').map(item=>
    item.getAttribute('data-flow')+(byClass(item,'crowd-move-mark')[0]?.textContent || '')));
  // +6 -> +7 makes SEA dearer, yet money and tickets went to DAL: against the move, before and after it.
  assert.match(byClass(rows[0],'crowd-move-to')[0].textContent,/SEA/);
  assert.deepEqual(read(rows[0]),[['money_pct:5✗','tickets_pct:3✗'],['money_pct:5✗','tickets_pct:2']]);
  // +7 -> +6.5 makes DAL dearer after money went to DAL: with the move. Two points of tickets are too few to mark,
  // and nothing was recorded after the last hour.
  assert.match(byClass(rows[1],'crowd-move-to')[0].textContent,/DAL/);
  assert.deepEqual(read(rows[1]),[['money_pct:5✓','tickets_pct:2'],['money_pct:','tickets_pct:']]);
  assert.match(rows[0].textContent,/DAL \+6 → \+7/);
  // the slider's hour marks the move whose line was the market then
  const r=b.range(); r.value='1'; r.events.input();
  assert.deepEqual(byClass(b.source('all'),'crowd-move').map(row=>row.className.includes('crowd-move-now')),[true,false]);
  const flat=withHistory();     // the spread stayed +6 on both books
  flat[0].timeline.history.yahoo=hours.map(time=>[time, quote([side('DAL',6,60,60),side('SEA',-6,40,40)])]);
  const still=byClass(board(flat).source('all'),'crowd-moves')[0];
  assert.equal(still.getAttribute('data-moves'),'0');
  assert.match(still.textContent,/Line chưa đổi/);
  assert.equal(byClass(still,'crowd-move').length,0);
  // a total: a higher number makes the Over dearer, and here money went to the Under
  const totals=example();
  totals[1].timeline={history:{
    draftkings:hours.map((time,i)=>[time, quote([side('Over',50.5+i,50,60-10*i),side('Under',50.5+i,50,40+10*i)])]),
    yahoo:hours.map((time,i)=>[time, quote([side('Over',51.5,70,80),side('Under',51.5,30,20)])])}};
  const t=board(totals);
  t.button('total').click();
  const total=byClass(t.source('all'),'crowd-move');
  assert.deepEqual(total.map(r=>r.getAttribute('data-move')),['50.5→51.5','51.5→52.5']);
  assert.match(total[0].textContent,/Total 50[.,]5 → 51[.,]5/);
  assert.match(byClass(total[0],'crowd-move-to')[0].textContent,/Over/);
  assert.deepEqual(read(total[0])[0],['money_pct:-5✗','tickets_pct:0']);
  t.button('ml').click();
  assert.equal(byClass(t.host,'crowd-moves').length,0,'the moneyline has no line');
});

test('the slider caption names the line at the chosen hour and colours a move into it', () => {
  const input=withHistory();
  const lines=[6, 7, 6.5];
  input[0].timeline.history.draftkings=hours.map((time,i)=>[time, quote([side('DAL',lines[i],30+10*i,20+10*i),side('SEA',-lines[i],70-10*i,80-10*i)])]);
  input[0].timeline.history.yahoo=hours.map((time,i)=>[time, quote([side('DAL',lines[i],60-5*i,60),side('SEA',-lines[i],40+5*i,40)])]);
  input[0].splits.draftkings=input[0].timeline.history.draftkings.at(-1)[1];     // the reading shown now is the last hour's
  const b=board(input);
  const note=()=>byClass(b.host,'crowd-timeline-line')[0];
  assert.match(b.hour(), /Spread DAL \+6[.,]5 \(\+7 → \+6[.,]5\)$/);       // latest: moved down into it
  assert.match(note().className, /crowd-line-down/);
  const r=b.range();
  r.value='1'; r.events.input();
  assert.match(b.hour(), /2026-12-07T21:00:00Z · Spread DAL \+7 \(\+6 → \+7\)$/);
  assert.match(note().className, /crowd-line-up/);
  r.value='0'; r.events.input();
  assert.match(b.hour(), /Spread DAL \+6$/);                                 // first hour: no move
  assert.doesNotMatch(note().className, /crowd-line-(up|down)/);
  assert.match(r.getAttribute('aria-valuetext'), /Spread DAL \+6$/);
});

test('labels of line moves close together take separate rows, and turn left at the end of the chart', () => {
  const times=Array.from({length:12},(_,i)=>`2026-11-22T${String(8+i).padStart(2,'0')}:00:00Z`);
  const lines=[6,6,6,6,6,6,6,6,6,7,6.5,6.5];        // two moves an hour apart, near the right end
  const input=withHistory();
  input[0].timeline.history.draftkings=times.map((time,i)=>[time, quote([side('DAL',lines[i],40,45),side('SEA',-lines[i],60,55)])]);
  input[0].timeline.history.yahoo=times.map((time,i)=>[time, quote([side('DAL',lines[i],50,50),side('SEA',-lines[i],50,50)])]);
  const {cols}=flowParts(board(input));
  const flags=cols.map(c=>byClass(c,'crowd-flow-flag')[0]).filter(Boolean);
  assert.deepEqual(flags.map(f=>f.textContent.replace(',','.')),['+7','+6.5']);
  const row=f=>(f.className.match(/crowd-flow-flag-row(\d)/)||[,'0'])[1];
  assert.notEqual(row(flags[0]),row(flags[1]));
  assert.equal(row(flags[1]),'0');                                    // the newest keeps the top row
  assert.ok(!flags[0].className.includes('crowd-flow-flag-left'));
  const late=withHistory();                                            // a move in the last hour: label left of its edge
  late[0].timeline.history.draftkings=times.map((time,i)=>[time, quote([side('DAL',i<11?6:7,40,45),side('SEA',i<11?-6:-7,60,55)])]);
  late[0].timeline.history.yahoo=times.map((time,i)=>[time, quote([side('DAL',i<11?6:7,50,50),side('SEA',i<11?-6:-7,50,50)])]);
  const end=flowParts(board(late)).cols.at(-1);
  assert.ok(byClass(end,'crowd-flow-flag')[0].className.includes('crowd-flow-flag-left'));
  const busy=withHistory();                                            // five moves in a row on a long day: three labels, five edges
  const long=Array.from({length:36},(_,i)=>new Date(Date.UTC(2026,10,22,8,20*i)).toISOString());
  for (const [feed,tickets] of [['draftkings',40],['yahoo',50]]) {
    busy[0].timeline.history[feed]=long.map((time,i)=>[time, quote([side('DAL',6+Math.min(i,5)/2,tickets,45),side('SEA',-6-Math.min(i,5)/2,100-tickets,55)])]);
  }
  const many=flowParts(board(busy)).cols;
  assert.equal(many.filter(c=>c.getAttribute('data-line-move')).length,5);
  const shown=many.flatMap(c=>byClass(c,'crowd-flow-flag'));
  assert.equal(shown.length,3);
  assert.equal(new Set(shown.map(row)).size,3);
  assert.equal(shown.at(-1).textContent.replace(',','.'),'+8.5');      // the newest line is always named
});
