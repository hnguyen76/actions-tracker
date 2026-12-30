const { test } = require('node:test');
const assert = require('node:assert/strict');
global.window = globalThis;
require('../../src/actions_tracker/templates/static/scoreboard.js');
require('../../src/actions_tracker/templates/static/live-scores.js');
const api = global.ActionsLiveScores;
const event = () => ({
  id:'401873053',date:'2026-11-15T14:30:00Z',
  status:{period:2,displayClock:'5:47',type:{state:'in',completed:false,shortDetail:'5:47 - 2nd'}},
  competitions:[{situation:{possession:'17',possessionText:'NE 39',yardLine:61,shortDownDistanceText:'1st & 10'},competitors:[
    {homeAway:'away',team:{id:'17',displayName:'New England Patriots',color:'123ABC'},score:'3',linescores:[{period:1,value:3},{period:2,value:0}]},
    {homeAway:'home',team:{id:'8',displayName:'Detroit Lions',color:'C8102E'},score:'14',linescores:[{period:1,value:7},{period:2,value:7}]},
  ]}],
});
const game = {game_id:290823,league:'nfl',start_time:'2026-11-15T14:30:00Z',home_name:'Detroit Lions',away_name:'New England Patriots'};

test('halftime performance accepts only verified halftime box scores for both teams', () => {
  const raw=event(); raw.status={period:2,type:{name:'STATUS_HALFTIME',state:'in',shortDetail:'Halftime'}};
  raw.competitions[0].status=raw.status;
  const e=api.parseEvent(raw);
  const summary={header:{id:e.event_id,competitions:[{status:raw.status,competitors:[
    {homeAway:'away',team:{id:'17'}},{homeAway:'home',team:{id:'8'}}]}]},boxscore:{teams:[
    {team:{id:'17'},statistics:[{name:'totalYards',displayValue:'172'},{name:'turnovers',displayValue:'0'}, {name:'avgPoints',displayValue:'41'}]},
    {team:{id:'8'},statistics:[{name:'totalYards',displayValue:'198'},{name:'thirdDownEff',displayValue:'4-7'}]},
  ]}};
  const result=api.parseHalftimePerformance(summary,e,e.event_id,'nfl');
  assert.deepEqual(result.away.stats,{totalYards:'172',turnovers:'0'});
  assert.deepEqual(result.home.stats,{totalYards:'198',thirdDownEff:'4-7'});
  assert.equal(api.parseHalftimePerformance(summary,e,'other','nfl'),null);
  assert.equal(api.parseHalftimePerformance(summary,{...e,is_halftime:false},e.event_id,'nfl'),null);
  const q3=structuredClone(summary); q3.header.competitions[0].status={period:3,type:{name:'STATUS_IN_PROGRESS',state:'in'}};
  assert.equal(api.parseHalftimePerformance(q3,e,e.event_id,'nfl'),null);
  const wrong=structuredClone(summary); wrong.boxscore.teams[1].team.id='99';
  assert.equal(api.parseHalftimePerformance(wrong,e,e.event_id,'nfl'),null);
  const misidentified=structuredClone(summary); misidentified.header.competitions[0].competitors[0].team.id='99';
  assert.equal(api.parseHalftimePerformance(misidentified,e,e.event_id,'nfl'),null);
});

test('NBA halftime filters season averages while retaining live box score stats', () => {
  const raw=event(); raw.status={period:2,type:{name:'STATUS_HALFTIME',state:'in',shortDetail:'Halftime'}};
  raw.competitions[0].status=raw.status; const e=api.parseEvent(raw);
  const box=(id)=>({team:{id},statistics:[{name:'totalRebounds',displayValue:'24'},
    {name:'fieldGoalsMade-fieldGoalsAttempted',displayValue:'19-41'},{name:'avgPoints',displayValue:'112.0'}]});
  const summary={header:{id:e.event_id,competitions:[{status:raw.status,competitors:[
    {homeAway:'away',team:{id:'17'}},{homeAway:'home',team:{id:'8'}}]}]},boxscore:{teams:[box('17'),box('8')]}};
  assert.deepEqual(api.parseHalftimePerformance(summary,e,e.event_id,'nba').home.stats,
    {totalRebounds:'24','fieldGoalsMade-fieldGoalsAttempted':'19-41'});
});

test('fetchGames attaches verified ESPN halftime team performance without altering scores', async () => {
  const raw=event(); raw.id='401873199'; raw.status={period:2,type:{name:'STATUS_HALFTIME',state:'in',shortDetail:'Halftime'}};
  raw.competitions[0].status=raw.status; raw.season={type:3};
  const box=(id,yards)=>({team:{id},statistics:[{name:'totalYards',displayValue:yards}]});
  const summary={header:{id:raw.id,competitions:[{status:raw.status,competitors:[
    {homeAway:'away',team:{id:'17'}},{homeAway:'home',team:{id:'8'}}]}]},boxscore:{teams:[box('17','172'),box('8','198')]}};
  const fetcher=async (url)=> url.includes('/scoreboard?') ? {ok:true,json:async()=>({events:[raw]})}
    : url.includes('/summary?') ? {ok:true,json:async()=>summary} : {ok:false,status:404};
  const out=await api.fetchGames([{...game,espn_event_id:raw.id}],fetcher);
  assert.equal(out.scores[0].away_score,3);
  assert.equal(out.scores[0].home_score,14);
  assert.equal(out.scores[0].halftime_performance.away.stats.totalYards,'172');
  assert.equal(out.scores[0].halftime_performance.home.stats.totalYards,'198');
});

test('official score and situation preserve possession, field label, clock and zero quarter', () => {
  const e=api.parseEvent(event());
  assert.equal(e.state,'live');
  assert.equal(e.away_score,3);
  assert.equal(e.situation.possession,'away');
  assert.equal(e.situation.possession_text,'NE 39');
  assert.equal(e.situation.clock,'5:47');
  assert.deepEqual(e.situation.away_period_scores,[3,0]);
  assert.equal(e.situation.away_color,'#123abc');
  assert.equal(e.situation.home_color,'#c8102e');
});
const driveSummary = (eventId='401873053', side='home') => ({
  header:{id:eventId},
  drives:{current:{
    id:'drive-24',description:'3 plays, 11 yards, 1:28',
    team:{id:side==='home'?'8':'17',abbreviation:side==='home'?'DET':'NE',logos:[{href:'https://a.espncdn.com/i/teamlogos/nfl/500/det.png'}]},
    plays:[{clock:{displayValue:'2:12'},type:{text:'Penalty'},statYardage:-5,
      text:'Illegal Formation, 5 yards, enforced at DET 37 - No Play.',
      end:side==='home'
        ?{down:3,distance:6,yardsToEndzone:68,shortDownDistanceText:'3rd & 6',possessionText:'DET 32'}
        :{down:1,distance:10,yardsToEndzone:61,shortDownDistanceText:'1st & 10',possessionText:'NE 39'},
    }],
  }},
});
test('current drive becomes a normalized field position with the first-down line', () => {
  const e=api.parseEvent(event());
  const home=api.parseDrive(driveSummary(),e,e.event_id);
  assert.equal(home.team_side,'home');
  assert.equal(home.ball_x,68);
  assert.equal(home.first_down_x,62);
  assert.equal(home.down_distance,'3rd & 6');
  assert.equal(home.spot,'DET 32');
  assert.equal(home.play_yards,-5);
  const away=api.parseDrive(driveSummary(e.event_id,'away'),e,e.event_id);
  assert.equal(away.team_side,'away');
  assert.equal(away.ball_x,39);
  assert.equal(away.first_down_x,49);
  const headerOnly=driveSummary();
  headerOnly.header.competitions=[{competitors:[{homeAway:'away',team:{id:'17'}},{homeAway:'home',team:{id:'8'}}]}];
  assert.equal(api.parseDrive(headerOnly,{event_id:e.event_id,situation:null},e.event_id).team_side,'home');
});
test('drive start is the first scrimmage play of the drive, kickoffs left out', () => {
  const e=api.parseEvent(event());
  const home=driveSummary();
  home.drives.current.plays.unshift(
    {type:{text:'Kickoff'},start:{team:{id:'17'},yardsToEndzone:65},end:{yardsToEndzone:75}},
    {type:{text:'Rush'},start:{team:{id:'8'},down:1,distance:10,yardsToEndzone:79},end:{yardsToEndzone:75}});
  assert.equal(api.parseDrive(home,e,e.event_id).start_x,79);
  const away=driveSummary(e.event_id,'away');
  away.drives.current.plays.unshift({type:{text:'Pass Reception'},start:{team:{id:'17'},yardsToEndzone:75},end:{yardsToEndzone:70}});
  assert.equal(api.parseDrive(away,e,e.event_id).start_x,25);
  assert.equal(api.parseDrive(driveSummary(),e,e.event_id).start_x,null);
});
test('big plays come from the last two drives and name the team that gained', () => {
  const e=api.parseEvent(event());
  const play=(id,type,text)=>({id,type:{text:type},text:text||type});
  const summary={header:{id:e.event_id},drives:{
    previous:[
      {team:{id:'8'},plays:[play('8001','Pass Interception Return')]},
      {team:{id:'17'},plays:[play('9000','Rush'),play('9001','Pass Interception Return','Pass intercepted by DET.')]}],
    current:{team:{id:'8'},plays:[play('9101','Fumble Recovery (Own)'),play('9102','Fumble Recovery (Opponent)'),
      play('9103','Blocked Field Goal'),play('9104','Field Goal Missed'),play('9105','Field Goal Good'),
      play('9106','Interception Return Touchdown'),{type:{text:'Field Goal Missed'}}]}}};
  assert.deepEqual(api.parseBigPlays(summary,e,e.event_id),[
    {id:'9001',kind:'interception',side:'home',text:'Pass intercepted by DET.'},
    {id:'9102',kind:'fumble_lost',side:'away',text:'Fumble Recovery (Opponent)'},
    {id:'9103',kind:'field_goal_missed',side:'away',text:'Blocked Field Goal'},
    {id:'9104',kind:'field_goal_missed',side:'away',text:'Field Goal Missed'}]);
  assert.deepEqual(api.parseBigPlays(summary,e,'other'),[]);
});
test('big plays: a return touchdown is left to the score jump; a play listed twice counts once', () => {
  const e=api.parseEvent(event());
  const drive={team:{id:'17'},plays:[
    {id:'9201',type:{text:'Pass Interception Return'},scoringPlay:true,text:'Pass intercepted, returned 40 yards.'},
    {id:'9202',type:{text:'Fumble Recovery (Opponent)'},text:'Fumble recovered by DET, returned for a TOUCHDOWN.'},
    {id:'9203',type:{text:'Pass Interception Return'},text:'Pass intercepted by DET.'}]};
  const summary={header:{id:e.event_id},drives:{previous:[drive],current:drive}};
  assert.deepEqual(api.parseBigPlays(summary,e,e.event_id),[{id:'9203',kind:'interception',side:'home',text:'Pass intercepted by DET.'}]);
});
test('a timeout as the last play keeps the down, distance and spot of the latest snap', () => {
  const e=api.parseEvent(event()), s=driveSummary();
  s.drives.current.plays.push({id:'777',type:{text:'Official Timeout'},text:'Official Timeout at 05:28.',
    clock:{displayValue:'5:28'},end:{yardsToEndzone:68}});
  const d=api.parseDrive(s,e,e.event_id);
  assert.equal(d.down_distance,'3rd & 6');
  assert.equal(d.spot,'DET 32');
  assert.equal(d.ball_x,68);
  assert.equal(d.first_down_x,62);
  assert.equal(d.play_type,'Official Timeout');
  assert.equal(d.last_play,'Official Timeout at 05:28.');
});
test('drive parser rejects the wrong event, unknown offense and unusable positions', () => {
  const e=api.parseEvent(event());
  assert.equal(api.parseDrive(driveSummary('other'),e,e.event_id),null);
  const unknown=driveSummary(); unknown.drives.current.team.id='999';
  assert.equal(api.parseDrive(unknown,e,e.event_id),null);
  const bad=driveSummary(); delete bad.drives.current.plays[0].end.yardsToEndzone;
  assert.equal(api.parseDrive(bad,e,e.event_id),null);
});
test('zero score is valid, absent score does not become zero', () => {
  const raw=event(), side=raw.competitions[0].competitors[0];
  side.score='0'; assert.equal(api.parseEvent(raw).away_score,0);
  for (const value of [null,undefined,'',false,'-1','3.5']) { side.score=value; assert.equal(api.parseEvent(raw).away_score,null); }
});
test('pregame and abnormal post states never masquerade as live or final', () => {
  const raw=event(); raw.status.type={state:'pre',completed:false,shortDetail:'Postponed'};
  assert.equal(api.parseEvent(raw).state,'scheduled');
  raw.status.type={state:'post',completed:false,shortDetail:'Canceled'};
  assert.equal(api.parseEvent(raw).state,'scheduled');
  raw.status.type={state:'post',completed:true,shortDetail:'Final'};
  assert.equal(api.parseEvent(raw).state,'final');
});
test('match requires both full teams, orientation, bounded time and an unambiguous event', () => {
  const e=api.parseEvent(event());
  assert.equal(api.matchEvent(game,[e]),e);
  assert.equal(api.matchEvent({...game,away_name:'New England College'},[e]),null);
  assert.equal(api.matchEvent({...game,home_name:game.away_name,away_name:game.home_name},[e]),null);
  assert.equal(api.matchEvent({...game,start_time:'2026-11-16T14:30:00Z'},[e]),null);
  assert.equal(api.matchEvent(game,[e,{...e,event_id:'duplicate'}]),null);
  assert.equal(api.matchEvent({...game,espn_event_id:e.event_id},[e,{...e,event_id:'duplicate'}]),e);
});
test('known college full-name aliases are matched, abbreviations are not guessed', () => {
  const e={...api.parseEvent(event()),home_name:'NC State Wolfpack',away_name:'Miami Hurricanes'};
  assert.equal(api.matchEvent({...game,home_name:'North Carolina State Wolfpack',away_name:'Miami (FL) Hurricanes'},[e]),e);
  assert.equal(api.matchEvent({...game,home_name:'NCST',away_name:'MIA'},[e]),null);
});
test('scoreboard date uses Eastern time through midnight and DST', () => {
  assert.equal(api.dateKey('2026-11-16T02:00:00Z'),'20261115');
  assert.equal(api.dateKey('2026-07-16T03:00:00Z'),'20260715');
});
test('fetch groups games by league/date and returns scores without modifying original games', async () => {
  const calls=[];
  const result=await api.fetchGames([game,{...game,game_id:290824}],async (url,opts) => {
    calls.push({url,opts}); return {ok:true,json:async()=>({events:[event()]})};
  });
  const scoreboardCalls=calls.filter(x=>x.url.includes('/scoreboard?')),oddsCalls=calls.filter(x=>x.url.includes('/odds?'));
  assert.equal(scoreboardCalls.length,1);
  assert.equal(oddsCalls.length,1);  // both rows share the unique team-matched ESPN event and its odds cache
  assert.match(scoreboardCalls[0].url,/football\/nfl\/scoreboard\?dates=20261115&live=\d+$/);
  assert.equal(scoreboardCalls[0].opts.credentials,'omit');
  assert.equal(scoreboardCalls[0].opts.cache,'no-store');
  assert.equal(result.scores.length,2);
  assert.equal(result.scores[0].graded,false);
  assert.equal(game.away_score,undefined);
});
test('fast polling returns score and clock before slower drive and odds enrichment', async () => {
  const raw=event();raw.id='401899999';
  const target={...game,start_time:raw.date,espn_event_id:raw.id};
  let releaseSummary;
  const summaryReady=new Promise(resolve=>{releaseSummary=resolve;});
  let updateReady;
  const updated=new Promise(resolve=>{updateReady=resolve;});
  const result=await api.fetchGames([target],async url => {
    if(url.includes('/summary?')) { await summaryReady; return {ok:true,json:async()=>driveSummary(raw.id)}; }
    if(url.includes('/odds?')) return {ok:true,json:async()=>({items:[]})};
    return {ok:true,json:async()=>({events:[raw]})};
  },{fast:true,onUpdate:scores=>updateReady(scores)});
  assert.equal(result.scores[0].away_score,3);
  assert.equal(result.scores[0].detail,raw.status.type.shortDetail);
  assert.equal(result.scores[0].drive,undefined);
  releaseSummary();
  const [full]=await updated;
  assert.equal(full.drive.spot,'DET 32');
});
test('live football fetches current drive by verified event id and caches it for ten seconds', async () => {
  const raw=event();raw.id='401873071';
  const target={...game,start_time:raw.date,espn_event_id:raw.id},calls=[];
  const mock=async (url,opts) => {
    calls.push({url,opts});
    return {ok:true,json:async()=>url.includes('/summary?')?driveSummary(raw.id):url.includes('/odds?')?{items:[]}:{events:[raw]}};
  };
  const first=await api.fetchGames([target],mock),second=await api.fetchGames([target],mock);
  assert.equal(calls.filter(x=>x.url.includes('/summary?')).length,1);
  assert.equal(first.scores[0].drive.spot,'DET 32');
  assert.equal(second.scores[0].drive.ball_x,68);
  assert.deepEqual(first.scores[0].drive.big_plays,[]);
  const summaryCall=calls.find(x=>x.url.includes('/summary?'));
  assert.equal(summaryCall.opts.credentials,'omit');
  assert.equal(summaryCall.opts.cache,'no-store');
});
test('a unique football team match gets its field graphic before the ESPN id is persisted', async () => {
  const raw=event();raw.id='401873070';
  const target={...game,start_time:raw.date},calls=[];  // no espn_event_id yet
  const mock=async (url,opts)=>{calls.push({url,opts});return {ok:true,json:async()=>url.includes('/summary?')
    ?driveSummary(raw.id):url.includes('/odds?')?{items:[]}:{events:[raw]}};};
  const result=await api.fetchGames([target],mock);
  assert.equal(result.scores[0].drive.spot,'DET 32');
  assert.equal(calls.filter(x=>x.url.includes('/summary?')).length,1);
  assert.equal(result.failed.length,0);
});
test('college request includes all FBS groups; one league failure preserves successful scores', async () => {
  const urls=[];
  const result=await api.fetchGames([game,{...game,game_id:3,league:'ncaaf'}],async url => {
    urls.push(url);
    if(url.includes('college-football')) return {ok:false,status:503};
    return {ok:true,json:async()=>({events:[event()]})};
  });
  assert.ok(urls.some(x=>x.includes('groups=80&limit=300')));
  assert.deepEqual(result.failed,[3]);
  assert.equal(result.scores.length,1);
});
test('offline, malformed data, missing teams and missing scores fail safely', async () => {
  for(const response of [()=>{throw new TypeError('offline');},()=>({ok:true,json:async()=>({})}),()=>({ok:true,json:async()=>({events:[]})}),()=>{
    const raw=event(); raw.competitions[0].competitors[0].score=null;
    return {ok:true,json:async()=>({events:[raw]})};
  }]) {
    const result=await api.fetchGames([game],async()=>response());
    assert.deepEqual(result.failed,[game.game_id]);
    assert.equal(result.scores.length,0);
  }
});

const halfSummary = (id='401873053', wallclock='2026-11-15T16:05:48Z') => ({header:{id,competitions:[{status:{period:2,type:{name:'STATUS_HALFTIME'}}}]},drives:{current:{plays:[{
  type:{id:'65',text:'End of Half'},period:{number:2},clock:{displayValue:'0:00'},wallclock,
}]}}});
const halfNow=Date.parse('2026-11-15T16:12:00Z');
test('halftime ETA uses explicit end-of-half time plus verified league baseline', () => {
  assert.equal(api.halftimeEnd(halfSummary(),game,'401873053',halfNow),'2026-11-15T16:18:48.000Z');
  assert.equal(api.halftimeEnd(halfSummary(),{...game,league:'ncaaf'},'401873053',halfNow),'2026-11-15T16:25:48.000Z');
  assert.equal(api.halftimeEnd(halfSummary(),{...game,league:'nba'},'401873053',halfNow),null);
});
test('halftime ETA is absent without the explicit second-quarter end marker', () => {
  for (const field of ['wallclock','type','period','clock']) {
    const body=halfSummary(); delete body.drives.current.plays[0][field];
    assert.equal(api.halftimeEnd(body,game,'401873053',halfNow),null);
  }
  for (const stamp of ['bad','2026-11-15T16:30:00Z','2026-11-15T13:00:00Z']) {
    assert.equal(api.halftimeEnd(halfSummary('401873053',stamp),game,'401873053',halfNow),null);
  }
});
test('wrong game, final half or already resumed game cannot produce a halftime ETA', () => {
  assert.equal(api.halftimeEnd(halfSummary('other'),game,'401873053',halfNow),null);
  const body=halfSummary(); body.drives.current.plays[0].period.number=4;
  assert.equal(api.halftimeEnd(body,game,'401873053',halfNow),null);
  body.drives.current.plays[0].period.number=2; body.header.competitions[0].status.period=3;
  assert.equal(api.halftimeEnd(body,game,'401873053',halfNow),null);
});
test('duplicate corrected markers use latest timestamp, never the page opening time', () => {
  const body=halfSummary(); body.drives.previous=[{plays:[{...body.drives.current.plays[0],wallclock:'2026-11-15T16:06:00Z'}]}];
  assert.equal(api.halftimeEnd(body,game,'401873053',halfNow),'2026-11-15T16:19:00.000Z');
});
test('regular season halftime fetch is cached per event across score polls', async () => {
  const raw=event(), start=new Date(Date.now()-90*60000).toISOString(), ended=new Date(Date.now()-3*60000).toISOString();
  raw.id='401873054';raw.date=start;raw.season={type:2};raw.status.type={state:'in',name:'STATUS_HALFTIME',shortDetail:'Halftime'};
  raw.status.displayClock='0:00';
  const target={...game,start_time:start,espn_event_id:raw.id},calls=[];
  const mock=async url=>{calls.push(url);return {ok:true,json:async()=>url.includes('/summary?')?halfSummary(raw.id,ended):{events:[raw]}};};
  const first=await api.fetchGames([target],mock),second=await api.fetchGames([target],mock);
  assert.equal(calls.filter(x=>x.includes('/summary?')).length,1);
  assert.equal(first.scores[0].situation.halftime_ends_at,second.scores[0].situation.halftime_ends_at);
  assert.equal(first.scores[0].situation.is_halftime,true);
  assert.equal(first.failed.length,0);
});
test('missing summary does not hide the score or invent a fresh halftime start', async () => {
  const raw=event();raw.id='401873055';raw.season={type:2};raw.status.type={state:'in',name:'STATUS_HALFTIME',shortDetail:'Halftime'};
  const result=await api.fetchGames([game],async url=>url.includes('/summary?')?{ok:false,status:503}:{ok:true,json:async()=>({events:[raw]})});
  assert.equal(result.scores[0].away_score,3);
  assert.equal(result.scores[0].situation.halftime_ends_at,null);
  assert.equal(result.failed.length,0);
});
test('postseason has no generic halftime estimate; performance may fetch a summary', async () => {
  const raw=event();raw.season={type:3};raw.status.type={state:'in',name:'STATUS_HALFTIME',shortDetail:'Halftime'};
  const calls=[];const result=await api.fetchGames([game],async url=>{calls.push(url);return {ok:true,json:async()=>({events:[raw]})};});
  assert.equal(calls.filter(x=>x.includes('/scoreboard?')).length,1);
  assert.equal(calls.filter(x=>x.includes('/summary?')).length,1);
  assert.equal(result.scores[0].situation.halftime_ends_at,undefined);
});
const teamRef=id=>({$ref:`http://sports.core.api.espn.com/v2/sports/football/leagues/nfl/seasons/2026/teams/${id}?lang=en&region=us`});
const propBets=()=>({count:4,items:[
  {type:{id:'312',name:'2nd Half Spread'},team:teamRef('8'),current:{target:{value:1.5,displayValue:'1.5'}}},
  {type:{id:'312',name:'2nd Half Spread'},team:teamRef('17'),current:{target:{value:-1.5,displayValue:'-1.5'}}},
  {type:{id:'313',name:'2nd Half Total'},team:null,current:{target:{value:23.5,displayValue:'23.5'}}},
  {type:{id:'83',name:'3rd Quarter Spread'},team:teamRef('8'),current:{target:{value:0.5}}}]});
const firstHalfProps=()=>({count:5,items:[
  {type:{id:'310',name:'1st Half Total'},team:null,current:{target:{value:24.5,displayValue:'24.5'}}},
  {type:{id:'310',name:'1st Half Total'},team:null,current:{target:{value:24.5,displayValue:'24.5'}}},
  {type:{id:'311',name:'1st Half Spread'},team:teamRef('17'),current:{target:{value:3.5,displayValue:'3.5'}}},
  {type:{id:'311',name:'1st Half Spread'},team:teamRef('8'),current:{target:{value:-3.5,displayValue:'-3.5'}}},
  {type:{id:'83',name:'Team 1st Half Total Points'},team:teamRef('8'),current:{target:{value:14.5}}}]});
const liveMarket=(eventId='401873066')=>({
  provider:{id:'200',name:'DraftKings - Live Odds'},
  spread:-3.5,overUnder:44.5,overOdds:-110,underOdds:-112,
  awayTeamOdds:{spreadOdds:-112,current:{pointSpread:{american:'+3.5'}}},
  homeTeamOdds:{spreadOdds:-108,current:{pointSpread:{american:'-3.5'}}},
  propBets:{$ref:`http://sports.core.api.espn.com/v2/sports/football/leagues/nfl/events/${eventId}/competitions/${eventId}/odds/200/propBets?lang=en&region=us`},
});
test('full-game live spread and total are parsed separately with their prices', () => {
  assert.deepEqual(JSON.parse(JSON.stringify(api.parseLiveOdds(liveMarket()))),{
    provider:'DraftKings - Live Odds',
    spread:{away:{line:3.5,odds:-112},home:{line:-3.5,odds:-108}},
    total:{line:44.5,over_odds:-110,under_odds:-112},
  });
  assert.equal(api.parseLiveOdds({provider:{name:'DraftKings'},spread:-3.5}),null);
});
test('second-half lines are read per team from the live prop bets', () => {
  assert.deepEqual(JSON.parse(JSON.stringify(api.parseSecondHalf(propBets(),'17','8'))),{away:-1.5,home:1.5,total:23.5});
  const homeOnly = {items:[{type:{name:'2nd Half Spread'},team:teamRef('8'),current:{target:{value:2.5}}}]};
  const awayOnly = {items:[{type:{name:'2nd Half Spread'},team:teamRef('17'),current:{target:{value:-3}}}]};
  assert.deepEqual(JSON.parse(JSON.stringify(api.parseSecondHalf(homeOnly,'17','8'))),{away:null,home:2.5,total:null});
  assert.deepEqual(JSON.parse(JSON.stringify(api.parseSecondHalf(awayOnly,'17','8'))),{away:-3,home:null,total:null});
  assert.equal(api.parseSecondHalf({items:[]},'17','8'),null);
  assert.equal(api.parseSecondHalf({items:[{type:{name:'2nd Half Spread'},team:teamRef('17'),current:{target:{value:null}}}]},'17','8'),null);
});
test('the exact pregame ESPN first-half total is read without deriving it from the full-game total', () => {
  assert.equal(api.parseFirstHalfTotal(firstHalfProps()),24.5);
  assert.deepEqual(JSON.parse(JSON.stringify(api.parseFirstHalf(firstHalfProps(),'17','8'))),
    {away:3.5,home:-3.5,total:24.5});
  assert.equal(api.parseFirstHalfTotal({items:[]}),null);
  assert.equal(api.parseFirstHalfTotal({items:[{type:{name:'Team 1st Half Total Points'},current:{target:{value:14.5}}}]}),null);
  const homeOnly = {items:[{type:{name:'1st Half Spread'},team:teamRef('8'),current:{target:{value:2.5}}}]};
  assert.deepEqual(JSON.parse(JSON.stringify(api.parseFirstHalf(homeOnly,'17','8'))),{away:null,home:2.5,total:null});
});
const assertCapturedHalf = (actual, expected) => {
  const {captured_at, ...market} = JSON.parse(JSON.stringify(actual));
  assert.ok(Number.isFinite(Date.parse(captured_at)), 'exact 2H quote has its own capture timestamp');
  assert.deepEqual(market, expected);
};
test('halftime combines pregame 1H total with live 2H lines from ESPN', async () => {
  const raw=event();raw.id='401873065';raw.status.type={state:'in',name:'STATUS_HALFTIME',shortDetail:'Halftime'};
  raw.status.displayClock='0:00';
  const live=liveMarket(raw.id);
  const pre={provider:{id:'100',name:'DraftKings'},propBets:{$ref:`http://sports.core.api.espn.com/v2/sports/football/leagues/nfl/events/${raw.id}/competitions/${raw.id}/odds/100/propBets?lang=en&region=us`}};
  const result=await api.fetchGames([{...game,espn_event_id:raw.id}],async url=>({ok:true,json:async()=>
    url.includes('/odds/100/propBets')?firstHalfProps():url.includes('/odds/200/propBets')?propBets()
      :url.includes('/odds?')?{items:[pre,live]}:{events:[raw]}}));
  assertCapturedHalf(result.scores[0].second_half,
    {away:-1.5,home:1.5,total:23.5,first_away:3.5,first_home:-3.5,first_total:24.5});
});
test('NBA halftime reads the direct ESPN second-half spread and total', async () => {
  const raw=event();raw.id='401910012';raw.date=new Date(Date.now()-90*60000).toISOString();
  raw.status.type={state:'in',name:'STATUS_HALFTIME',shortDetail:'Halftime'};raw.status.displayClock='0:00';
  const target={...game,league:'nba',start_time:raw.date,espn_event_id:raw.id},calls=[];
  const live=liveMarket(raw.id);
  live.propBets.$ref=`http://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/events/${raw.id}/competitions/${raw.id}/odds/200/propBets?lang=en&region=us`;
  const mock=async url=>{calls.push(url);return {ok:true,json:async()=>url.includes('/propBets')?propBets()
    :url.includes('/odds?')?{items:[live]}:{events:[raw]}};};
  const result=await api.fetchGames([target],mock);
  assertCapturedHalf(result.scores[0].second_half,{away:-1.5,home:1.5,total:23.5});
  assert.ok(calls.some(x=>x.includes('/sports/basketball/leagues/nba/')));
  assert.equal(result.failed.length,0);
});
test('halftime live full-game odds imply a 2H line when ESPN omits propBets', () => {
  const live={spread:{away:{line:1.5},home:{line:-1.5}},total:{line:60.5}};
  assert.deepEqual(JSON.parse(JSON.stringify(api.impliedSecondHalf(live,{away_score:20,home_score:14}))),
    {away:7.5,home:-7.5,total:26.5,implied:true});
  assert.equal(api.impliedSecondHalf(null,{away_score:20,home_score:14}),null);
  assert.equal(api.impliedSecondHalf({total:{line:30}},{away_score:20,home_score:14}),null);
});
test('live full-game odds stay attached; second-half props are fetched only at halftime', async () => {
  const raw=event(), start=new Date(Date.now()-90*60000).toISOString(), ended=new Date(Date.now()-3*60000).toISOString();
  raw.id='401873066';raw.date=start;raw.season={type:2};raw.status.type={state:'in',name:'STATUS_HALFTIME',shortDetail:'Halftime'};
  raw.status.displayClock='0:00';
  const target={...game,start_time:start,espn_event_id:raw.id},calls=[];
  const live=liveMarket(raw.id);
  const pre={provider:{id:'100',name:'DraftKings'},propBets:{$ref:'http://example.invalid/odds/100/propBets'}};
  const mock=async url=>{calls.push(url);return {ok:true,json:async()=>url.includes('/propBets')?propBets()
    :url.includes('/odds?')?{items:[pre,live]}:url.includes('/summary?')?halfSummary(raw.id,ended):{events:[raw]}};};
  const first=await api.fetchGames([target],mock),second=await api.fetchGames([target],mock);
  assert.deepEqual(JSON.parse(JSON.stringify(first.scores[0].live_odds)),api.parseLiveOdds(live));
  assertCapturedHalf(first.scores[0].second_half,{away:-1.5,home:1.5,total:23.5});
  assertCapturedHalf(second.scores[0].second_half,{away:-1.5,home:1.5,total:23.5});
  raw.status.type={state:'in',name:'STATUS_IN_PROGRESS',shortDetail:'14:04 - 3rd'};
  raw.status.period=3;raw.status.displayClock='14:04';
  const resumed=await api.fetchGames([target],mock);
  assertCapturedHalf(resumed.scores[0].second_half,{away:-1.5,home:1.5,total:23.5});
  const props=calls.filter(x=>x.includes('/propBets'));
  assert.equal(props.length,1);
  assert.match(props[0],/^https:\/\/sports\.core\.api\.espn\.com\/.*\/odds\/200\/propBets\?.*limit=1000/);
  assert.ok(calls.some(x=>x.startsWith('https://sports.core.api.espn.com/v2/sports/football/leagues/nfl/events/401873066/competitions/401873066/odds?')));
  assert.match(calls.find(x=>x.includes('/odds?')), /[?&]live=\d+$/);
  const playing=event();playing.id='401873067';
  const calls2=[];
  const playingLive=liveMarket(playing.id);
  const third=await api.fetchGames([{...game,espn_event_id:playing.id}],async url=>{calls2.push(url);return {ok:true,json:async()=>url.includes('/odds?')?{items:[playingLive]}:url.includes('/summary?')?driveSummary(playing.id):{events:[playing]}};});
  assert.equal(calls2.filter(x=>x.includes('/odds?')).length,1);
  assert.deepEqual(JSON.parse(JSON.stringify(third.scores[0].live_odds)),api.parseLiveOdds(playingLive));
  assert.equal(third.scores[0].second_half,undefined);
});
test('halftime fetch falls back to the implied 2H line when the live provider has no propBets ref', async () => {
  const raw=event();raw.id='401873068';raw.status.type={state:'in',name:'STATUS_HALFTIME',shortDetail:'Halftime'};
  raw.status.displayClock='0:00';raw.competitions[0].competitors[0].score='20';raw.competitions[0].competitors[1].score='14';
  const live=liveMarket(raw.id);delete live.propBets;live.spread=-1.5;live.overUnder=60.5;
  live.awayTeamOdds.current.pointSpread.american='+1.5';live.homeTeamOdds.current.pointSpread.american='-1.5';
  const target={...game,start_time:raw.date,espn_event_id:raw.id};
  const result=await api.fetchGames([target],async url=>({ok:true,json:async()=>url.includes('/odds?')?{items:[live]}:{events:[raw]}}));
  assert.deepEqual(JSON.parse(JSON.stringify(result.scores[0].second_half)),{away:7.5,home:-7.5,total:26.5,implied:true});
});
test('a unique team match can fetch halftime odds before its ESPN id is persisted', async () => {
  const raw=event();raw.id='401866467';raw.status.type={state:'in',name:'STATUS_HALFTIME',shortDetail:'Halftime'};
  raw.status.displayClock='0:00';raw.competitions[0].competitors[0].score='20';raw.competitions[0].competitors[1].score='14';
  const live=liveMarket(raw.id);delete live.propBets;live.spread=-1.5;live.overUnder=60.5;
  live.awayTeamOdds.current.pointSpread.american='+1.5';live.homeTeamOdds.current.pointSpread.american='-1.5';
  const target={...game,start_time:raw.date},calls=[];  // no espn_event_id yet
  const result=await api.fetchGames([target],async url=>{calls.push(url);return {ok:true,json:async()=>url.includes('/odds?')?{items:[live]}:{events:[raw]}};});
  assert.deepEqual(JSON.parse(JSON.stringify(result.scores[0].second_half)),{away:7.5,home:-7.5,total:26.5,implied:true});
  assert.ok(calls.some(x=>x.includes(`/events/${raw.id}/competitions/${raw.id}/odds?`)));
  assert.equal(result.failed.length,0);
});
test('ESPN nickname and espncdn logo are kept on the situation', () => {
  const raw=event();
  raw.competitions[0].competitors[0].team={...raw.competitions[0].competitors[0].team,name:'Patriots',logo:'https://a.espncdn.com/i/teamlogos/nfl/500/scoreboard/ne.png'};
  raw.competitions[0].competitors[1].team={...raw.competitions[0].competitors[1].team,name:'Lions',logo:'http://example.com/det.png'};
  const s=api.parseEvent(raw).situation;
  assert.equal(s.away_nick,'Patriots');
  assert.equal(s.home_nick,'Lions');
  assert.equal(s.away_logo,'https://a.espncdn.com/i/teamlogos/nfl/500/scoreboard/ne.png');
  assert.equal(s.home_logo,null);
});
// Shape of the real ESPN data after a punt (PIT@CIN, 3rd 0:21): the current drive is still the kicking team's,
// the punt ends with the receiver in possession. Here DET (home) punts to NE (away) at NE 16.
const afterPunt=(eventId)=>({
  header:{id:eventId,competitions:[{competitors:[
    {homeAway:'away',team:{id:'17',abbreviation:'NE',logos:[{href:'https://a.espncdn.com/i/teamlogos/nfl/500/ne.png'}]}},
    {homeAway:'home',team:{id:'8',abbreviation:'DET',logos:[{href:'https://a.espncdn.com/i/teamlogos/nfl/500/det.png'}]}}]}]},
  drives:{current:{id:'d9',description:'3 plays, 8 yards, 2:21',
    team:{id:'8',abbreviation:'DET',logos:[{href:'https://a.espncdn.com/i/teamlogos/nfl/500/det.png'}]},
    plays:[
      {id:'1',type:{text:'Pass Reception'},text:'Pass to DET 45 for 6 yards.',
        start:{team:{id:'8'},yardsToEndzone:61,down:3,distance:8,possessionText:'DET 39',shortDownDistanceText:'3rd & 8'},
        end:{team:{id:'8'},yardsToEndzone:55,down:4,distance:2,possessionText:'DET 45',shortDownDistanceText:'4th & 2'}},
      {id:'2',type:{text:'Punt'},text:'Punts 39 yards to NE 16.',
        start:{team:{id:'8'},yardsToEndzone:45,down:4,distance:2,possessionText:'DET 45',shortDownDistanceText:'4th & 2'},
        end:{team:{id:'17'},yardsToEndzone:84,down:1,distance:10,possessionText:'NE 16',shortDownDistanceText:'1st & 10'}},
      {id:'3',type:{text:'Official Timeout'},text:'Official Timeout at 00:21.',clock:{displayValue:'0:21'},
        start:{team:{id:'17'},yardsToEndzone:0,down:1,distance:10,possessionText:'NE 16',shortDownDistanceText:'1st & 10'},
        end:{team:{id:'17'},yardsToEndzone:84,down:1,distance:10,possessionText:'NE 16',shortDownDistanceText:'1st & 10'}}]}}});
test('after a punt the receiving team has the ball: spot, direction and logo follow possession, not the old drive', () => {
  const e=api.parseEvent(event());
  const d=api.parseDrive(afterPunt(e.event_id),e,e.event_id);
  assert.equal(d.team_side,'away');
  assert.equal(d.team_abbr,'NE');
  assert.equal(d.team_logo,'https://a.espncdn.com/i/teamlogos/nfl/500/ne.png');
  assert.equal(d.ball_x,16);              // NE 16: 16 yards from NE's own goal line (left side)
  assert.equal(d.first_down_x,26);        // NE attacks to the right
  assert.equal(d.down_distance,'1st & 10');
  assert.equal(d.spot,'NE 16');
  assert.equal(d.start_x,null);           // NE's drive has not had a snap yet: no drive bar
  assert.equal(d.description,null);       // "3 plays, 8 yards" belongs to DET's drive
  assert.equal(d.last_play,'Official Timeout at 00:21.');
});
test('the spot text decides the ball position when the yard count is missing or bogus', () => {
  const e=api.parseEvent(event()), s=afterPunt(e.event_id);
  s.drives.current.plays[2].end={team:{id:'17'},yardsToEndzone:0,down:1,distance:10,possessionText:'NE 16',shortDownDistanceText:'1st & 10'};
  assert.equal(api.parseDrive(s,e,e.event_id).ball_x,16);
  s.drives.current.plays[2].end={down:1,distance:10,possessionText:'DET 30',shortDownDistanceText:'1st & 10'};
  const home=api.parseDrive(s,e,e.event_id);
  assert.equal(home.ball_x,70);          // DET 30 = 30 yards from DET's goal line on the right
  assert.equal(home.team_side,'home');   // no team on the point: the drive's team (DET) keeps the ball; the spot names the side of the field, not the offense
});

const nbaEvent = (id='401990001') => ({
  id,date:'2026-11-18T03:00:00Z',
  status:{period:2,displayClock:'5:25',type:{state:'in',completed:false,shortDetail:'5:25 - 2nd'}},
  competitions:[{status:{period:2,displayClock:'5:25',type:{state:'in',completed:false,shortDetail:'5:25 - 2nd'}},competitors:[
    {homeAway:'away',team:{id:'30',displayName:'Charlotte Hornets',name:'Hornets',abbreviation:'CHA',color:'1D1160'},score:'42'},
    {homeAway:'home',team:{id:'13',displayName:'Los Angeles Lakers',name:'Lakers',abbreviation:'LAL',color:'552583'},score:'50'},
  ]}],
});
const nbaSummary = (id='401990001') => ({
  header:{id,competitions:[{competitors:[
    {homeAway:'away',team:{id:'30',abbreviation:'CHA',logos:[{href:'https://a.espncdn.com/i/teamlogos/nba/500/cha.png'}]}},
    {homeAway:'home',team:{id:'13',abbreviation:'LAL',logos:[{href:'https://a.espncdn.com/i/teamlogos/nba/500/lal.png'}]}},
  ]}]},
  plays:[
    {id:'1',team:{id:'30'},period:{number:2},clock:{displayValue:'6:30'},scoringPlay:true,scoreValue:2},
    {id:'2',team:{id:'13'},period:{number:2},clock:{displayValue:'6:10'},scoringPlay:true,scoreValue:2},
    {id:'3',team:{id:'13'},period:{number:2},clock:{displayValue:'5:45'},scoringPlay:true,scoreValue:3},
    {id:'4',team:{id:'13'},period:{number:2},clock:{displayValue:'5:25'},shootingPlay:true,scoringPlay:true,scoreValue:3,pointsAttempted:3,
      shortDescription:'3PT Shot Made',text:'LeBron James makes 25-foot three point jumper.',coordinate:{x:25,y:17},awayScore:'42',homeScore:'50'},
    {id:'5',team:{id:'30'},period:{number:2},clock:{displayValue:'5:20'},shootingPlay:true,scoringPlay:false,scoreValue:0,
      text:'Corrected play with no verified coordinate.',coordinate:{x:null,y:null}},
  ],
  winprobability:[{homeWinPercentage:.58},{homeWinPercentage:.617}],
});
test('NBA play-by-play becomes a full-court shot, scoring run and win probability', () => {
  const e=api.parseEvent(nbaEvent()), visual=api.parseNbaVisual(nbaSummary(),e,e.event_id);
  assert.equal(visual.play_id,'4');
  assert.equal(visual.team_side,'home');
  assert.equal(visual.team_abbr,'LAL');
  assert.equal(visual.team_logo,'https://a.espncdn.com/i/teamlogos/nba/500/lal.png');
  assert.equal(visual.made,true);
  assert.equal(visual.hoop_side,'right');
  assert.equal(visual.court_x,78.72);
  assert.equal(visual.court_y,50);
  assert.deepEqual(JSON.parse(JSON.stringify(visual.run)),{team_side:'home',team_abbr:'LAL',points:8,seconds:45});
  assert.deepEqual(JSON.parse(JSON.stringify(visual.win_probability)),{team_side:'home',team_abbr:'LAL',pct:61.7});
  assert.equal(visual.updated_at,undefined);
});
test('NBA visual rejects another event and unusable shot coordinates', () => {
  const e=api.parseEvent(nbaEvent());
  assert.equal(api.parseNbaVisual(nbaSummary('other'),e,e.event_id),null);
  const bad=nbaSummary(); bad.plays=bad.plays.map(p=>({...p,coordinate:{x:-9999,y:-9999}}));
  assert.equal(api.parseNbaVisual(bad,e,e.event_id),null);
});
test('a unique NBA team match fetches and caches the shot graphic before its ESPN id is persisted', async () => {
  const raw=nbaEvent('401990002'), target={game_id:990002,league:'nba',start_time:raw.date,
    away_name:'Charlotte Hornets',home_name:'Los Angeles Lakers'}, calls=[];
  const mock=async (url,opts)=>{calls.push({url,opts});return {ok:true,json:async()=>url.includes('/summary?')
    ?nbaSummary(raw.id):url.includes('/odds?')?{items:[]}:{events:[raw]}};};
  const first=await api.fetchGames([target],mock), second=await api.fetchGames([target],mock);
  assert.equal(first.scores[0].nba_visual.team_abbr,'LAL');
  assert.equal(second.scores[0].nba_visual.play_id,'4');
  const summaries=calls.filter(x=>x.url.includes('/basketball/nba/summary?'));
  assert.equal(summaries.length,1);
  assert.equal(summaries[0].opts.credentials,'omit');
  assert.equal(summaries[0].opts.cache,'no-store');
  assert.equal(first.failed.length,0);
});
test('a compact card fetches no graphics: no NBA court, and the football drive only every 30 s', async () => {
  const raw=event();raw.id='401873072';
  const target={...game,start_time:raw.date,espn_event_id:raw.id},calls=[];
  const mock=async (url,opts) => {
    calls.push(url);
    return {ok:true,json:async()=>url.includes('/summary?')?driveSummary(raw.id):url.includes('/odds?')?{items:[]}:{events:[raw]}};
  };
  const compact={graphics:()=>false};
  const realNow=Date.now; let now=realNow();
  Date.now=()=>now;
  try {
    await api.fetchGames([target],mock,compact);
    now+=15000; await api.fetchGames([target],mock,compact);           // 15 s later: not yet due for a compact card
    assert.equal(calls.filter(x=>x.includes('/summary?')).length,1);
    await api.fetchGames([target],mock,{graphics:()=>true});            // opened: a 15 s old drive is refreshed now
    assert.equal(calls.filter(x=>x.includes('/summary?')).length,2);
  } finally { Date.now=realNow; }
  // NBA: an opened card reads the summary every 5 s (court); a compact one every 30 s, only for the stats table
  for (const [id,open,expected] of [['401873073',true,1],['401873074',false,1]]) {
    const nbaRaw={id,date:'2026-11-15T14:30:00Z',status:{period:2,displayClock:'5:47',type:{state:'in',completed:false,shortDetail:'5:47 - 2nd'}},
      competitions:[{competitors:[{homeAway:'away',team:{id:'2',displayName:'Boston Celtics'},score:'30',linescores:[]},
        {homeAway:'home',team:{id:'8',displayName:'Detroit Pistons'},score:'34',linescores:[]}]}]};
    const nbaGame={game_id:5,league:'nba',start_time:nbaRaw.date,home_name:'Detroit Pistons',away_name:'Boston Celtics',espn_event_id:id};
    const nbaCalls=[];
    await api.fetchGames([nbaGame],async (url)=>{nbaCalls.push(url);return {ok:true,json:async()=>url.includes('/odds?')?{items:[]}:url.includes('/summary?')?{}:{events:[nbaRaw]}};},{graphics:()=>open});
    assert.equal(nbaCalls.filter(x=>x.includes('/summary?')).length,expected,`graphics ${open}`);
  }
});

test('ESPN "End of 2nd Quarter" during the break is halftime; the end of other quarters is not', () => {
  const at = (period, name, detail) => { const raw = event(); raw.status = { period, type: { name, state: 'in', shortDetail: detail, detail } };
    raw.competitions[0].status = raw.status; return api.parseEvent(raw); };
  assert.equal(at(2, 'STATUS_END_PERIOD', 'End of 2nd Quarter').is_halftime, true);
  assert.equal(at(2, 'STATUS_HALFTIME', 'Halftime').is_halftime, true);
  assert.equal(at(1, 'STATUS_END_PERIOD', 'End of 1st Quarter').is_halftime, false);
  assert.equal(at(3, 'STATUS_END_PERIOD', 'End of 3rd Quarter').is_halftime, false);
  assert.equal(at(2, 'STATUS_IN_PROGRESS', '0:33 - 2nd').is_halftime, false);
  const e = at(2, 'STATUS_END_PERIOD', 'End of 2nd Quarter');
  const summary = { header: { id: e.event_id, competitions: [{ status: { period: 2, type: { name: 'STATUS_END_PERIOD', state: 'in', shortDetail: 'End of 2nd Quarter' } },
    competitors: [{ homeAway: 'away', team: { id: '17' } }, { homeAway: 'home', team: { id: '8' } }] }] },
    boxscore: { teams: [{ team: { id: '17' }, statistics: [{ name: 'totalYards', displayValue: '286' }] },
      { team: { id: '8' }, statistics: [{ name: 'totalYards', displayValue: '319' }] }] } };
  assert.deepEqual(api.parseHalftimePerformance(summary, e, e.event_id, 'ncaaf').away.stats, { totalYards: '286' });
});


test('the running box score is read from the summary the card already loads, in the phone analysis keys', async () => {
  const e=api.parseEvent(event());
  const header={id:e.event_id,competitions:[{competitors:[{homeAway:'away',team:{id:'17'}},{homeAway:'home',team:{id:'8'}}]}]};
  const stat=(name,displayValue)=>({name,displayValue});
  const summary={header,boxscore:{teams:[
    {team:{id:'17'},statistics:[stat('totalYards','212'),stat('totalOffensivePlays','41'),stat('rushingYards','88'),
      stat('totalDrives','6'),stat('turnovers','1'),stat('thirdDownEff','4-9'),stat('sacksYardsLost','2-15'),stat('avgPoints','41')]},
    {team:{id:'8'},statistics:[stat('totalYards','198'),stat('thirdDownEff','3-8'),stat('sacksYardsLost','0-0')]},
  ]}};
  const live=api.parseLiveStats(summary,e,'nfl');
  assert.deepEqual(live.away,{yards:212,plays:41,rush:88,drives:6,turnovers:1,third:[4,9],sacks:2});
  assert.deepEqual(live.home,{yards:198,third:[3,8],sacks:0});
  assert.ok(Number.isFinite(Date.parse(live.captured_at)));
  assert.equal(api.parseLiveStats({...summary,header:{...header,id:'1'}},e,'nfl'),null);          // another game
  const swapped=structuredClone(summary); swapped.header.competitions[0].competitors[0].team.id='99';
  assert.equal(api.parseLiveStats(swapped,e,'nfl'),null);                                           // teams not verified
  const nba={header,boxscore:{teams:[
    {team:{id:'17'},statistics:[stat('fieldGoalsMade-fieldGoalsAttempted','20-41'),stat('threePointFieldGoalsMade-threePointFieldGoalsAttempted','7-18'),
      stat('totalRebounds','22'),stat('assists','12'),stat('pointsInPaint','24'),stat('totalTurnovers','5'),stat('fieldGoalPct','48.8')]},
    {team:{id:'8'},statistics:[stat('fieldGoalsMade-fieldGoalsAttempted','18-40'),stat('totalRebounds','25')]},
  ]}};
  assert.deepEqual(api.parseLiveStats(nba,e,'nba').away,{fg:[20,41],three:[7,18],rebounds:22,assists:12,paint:24,turnovers:5,fg_pct:48.8});
});

test('fetchGames attaches the live box score for open and compact cards alike', async () => {
  const raw=event(); raw.id='401873301';
  const target={...game,start_time:raw.date,espn_event_id:raw.id};
  const header={id:raw.id,competitions:[{competitors:[{homeAway:'away',team:{id:'17'}},{homeAway:'home',team:{id:'8'}}]}]};
  let yards=100;
  const summary=()=>({...driveSummary(raw.id),header:{...driveSummary(raw.id).header,...header},boxscore:{teams:[
    {team:{id:'17'},statistics:[{name:'totalYards',displayValue:String(yards)}]},
    {team:{id:'8'},statistics:[{name:'totalYards',displayValue:'90'}]}]}});
  const mock=async url=>({ok:true,json:async()=>url.includes('/summary?')?summary():url.includes('/odds?')?{items:[]}:{events:[raw]}});
  const realNow=Date.now; let now=realNow();
  Date.now=()=>now;
  try {
    let out=await api.fetchGames([target],mock,{graphics:()=>false});
    assert.equal(out.scores[0].live_stats.away.yards,100);
    yards=140; now+=31000;                                       // the next compact read, 30 s later
    out=await api.fetchGames([target],mock,{graphics:()=>false});
    assert.equal(out.scores[0].live_stats.away.yards,140);
    assert.equal(out.scores[0].live_stats.home.yards,90);
  } finally { Date.now=realNow; }
});


test('a live reading carries the scoring flow, timeline, TD drives and QB like a phone reading, only at the scoreboard score', () => {
  const e=api.parseEvent(event());                       // NE 3 at DET 14
  const header={id:e.event_id,competitions:[{competitors:[{homeAway:'away',id:'17',score:'3',team:{id:'17'}},{homeAway:'home',id:'8',score:'14',team:{id:'8'}}]}]};
  const box=(id)=>({team:{id},statistics:[{name:'totalYards',displayValue:'150'}]});
  const summary={header,boxscore:{teams:[box('17'),box('8')],players:[{team:{id:'8'},statistics:[{name:'passing',keys:['completions/passingAttempts','sacks-sackYardsLost'],
      athletes:[{athlete:{displayName:'Jared Goff'},stats:['12/18','2-11']}]}]}]},
    scoringPlays:[
      {type:{text:'Rushing Touchdown'},team:{id:'8'},period:{number:1},clock:{displayValue:'9:12'},awayScore:0,homeScore:7,text:'Jahmyr Gibbs 12 Yd Run (Jake Bates Kick)'},
      {type:{text:'Field Goal Good'},team:{id:'17'},period:{number:1},clock:{displayValue:'3:40'},awayScore:3,homeScore:7,text:'Andy Borregales 41 Yd Field Goal'},
      {type:{text:'Passing Touchdown'},team:{id:'8'},period:{number:2},clock:{displayValue:'11:02'},awayScore:3,homeScore:14,text:'Amon-Ra St. Brown 25 Yd pass from Jared Goff (Jake Bates Kick)'}],
    drives:{previous:[
      {team:{id:'8'},result:'TD',yards:75,plays:[{scoringPlay:true,type:{text:'Rushing Touchdown'},statYardage:12}]},
      {team:{id:'17'},result:'INT',yards:20,end:{period:{number:1},clock:{displayValue:'6:00'}}},
      {team:{id:'8'},result:'TD',yards:60,plays:[]}]}};
  const live=api.parseLiveStats(summary,e,'nfl');
  assert.deepEqual(live.score,[3,14]);
  assert.deepEqual(live.home.td_drives,[75,60]);
  assert.deepEqual(live.home.td_runs,[12]);
  assert.deepEqual(live.home.passing,{name:'Jared Goff',made:12,attempts:18,sacks:2});
  assert.deepEqual(live.flow,{away:[3,7],home:[3,14]});
  assert.deepEqual(live.timeline.map(x=>x.kind),['rush_td','int','fg','pass_td']);
  assert.equal(live.timeline[3].passer,'Jared Goff');
  const behind=structuredClone(summary); behind.header.competitions[0].competitors[1].score='7';
  const stale=api.parseLiveStats(behind,e,'nfl');
  assert.equal(stale.home.yards,150); assert.equal(stale.score,undefined); assert.equal(stale.timeline,undefined);
});
