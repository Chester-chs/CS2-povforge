import shutil
import subprocess
from pathlib import Path
import pytest


@pytest.mark.skipif(not shutil.which('node'), reason='Node required')
def test_event_modes_chronology_opponent_swap_and_queue_payload():
    script = r'''
const fs = require('fs'), vm = require('vm'), assert = require('assert');
let factory;
vm.runInNewContext(['text.js','app.js'].map(f=>fs.readFileSync(require('path').join(require('path').dirname(process.argv[2]),f),'utf8')).join(';'), {
  document:{addEventListener:(_,fn)=>fn()}, Alpine:{data:(_,fn)=>factory=fn}, setTimeout, clearTimeout
});
async function test() {
  const app=factory(); app.lang='en'; app.toast=()=>{};
  const a={steamid:'a', name:'A', rounds_k:[1,0,3], rounds_died:[true,true,false]};
  const b={steamid:'b', name:'B', rounds_k:[0,1,0], rounds_died:[true,false,false]};
  const c={steamid:'c', name:'Teammate', rounds_k:[0,0,0]};
  const info={map_pretty:'Dust II',teams:[{players:[a,c]},{players:[b]}],duels:[
    {round:1,tick:100,attacker:'a',victim:'b'}, {round:2,tick:300,attacker:'b',victim:'a'}]};
  const src={path:'match.dem',info,steamid:'a',opponent:'b'};
  app.reel.sources=[src]; app.reel.steamid='a';
  app.setReelContent('kills_deaths');
  assert.deepStrictEqual(Array.from(app.reel.items,x=>x.round),[1,2,3]);
  assert.strictEqual(app.reel.items[1].died,true);
  app.moveReelItem(0,1);
  assert.strictEqual(app.reel.items[0].round,1,'event chronology cannot be reordered');
  app.setReelContent('kill_events');
  assert.deepStrictEqual(Array.from(app.reel.items,x=>x.round),[1,3]);
  app.setReelContent('duel');
  assert.deepStrictEqual(Array.from(app.duelOpponents(src),p=>p.steamid),['b']);
  assert.deepStrictEqual(Array.from(app.reel.items,x=>x.round),[1,2]);
  assert.ok(app.reel.items.every(x=>x.opponent==='b'));
  app.swapDuel(src);
  assert.strictEqual(app.srcPlayerId(src),'b');
  assert.strictEqual(src.opponent,'a');
  assert.ok(app.reel.items.every(x=>x.steamid==='b' && x.opponent==='a'));
  let payload; app.post=async(url,body)=>{payload=body;return {queue:{}}};
  app.fx={camera:{victim:true}};
  await app.startReel(false);
  assert.ok(payload.items.every(x=>x.mode==='duel' && x.opponent==='a'));
  assert.strictEqual(payload.effects.camera.victim,false,'duels ignore saved victim replay opt-ins');
  assert.strictEqual(app.fx.camera.victim,true,'other modes retain the saved choice');
  assert.strictEqual(payload.effects.camera.placement,'after_kill');
  app.setReelContent('kills');
  app.reel.steamid='a'; src.steamid='a'; app.recompute();
  assert.deepStrictEqual(Array.from(app.reel.items,x=>x.round),[3],'default highlights stay intact');
  app.removeReelItem(0);
  app.addReelItem(app.reelCandidates.find(c=>c.round===1));
  app.post=async()=>info; app.loadDemos=()=>{};
  await app.addSources(Array.from({length:11},(_,i)=>'additional-'+i+'.dem'),app.reel);
  assert.strictEqual(new Set(app.reel.items.map(c=>c.path)).size,12);
  assert.deepStrictEqual(Array.from(app.reel.items.filter(c=>c.path===src.path),c=>c.round),[1],
    'adding more matches must preserve the rounds already chosen in the first one');
}
test().catch(e=>{console.error(e);process.exitCode=1});
'''
    result = subprocess.run(['node', '-', str(Path(__file__).parents[1] / 'povforge/gui/static/app.js')],
                            input=script, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr


@pytest.mark.skipif(not shutil.which('node'), reason='Node required')
def test_page_groups_adjacent_events_at_eight_seconds_and_keeps_highlights_whole():
    script = r'''
const fs = require('fs'), vm = require('vm'), assert = require('assert'), path = require('path');
let factory;
vm.runInNewContext(['text.js','app.js'].map(f=>fs.readFileSync(path.join(path.dirname(process.argv[2]),f),'utf8')).join(';'), {
  document:{addEventListener:(_,fn)=>fn()}, Alpine:{data:(_,fn)=>factory=fn}, setTimeout, clearTimeout
});
const app=factory(), player={steamid:'a',name:'A',rounds_k:[4,2,1],rounds_clutch:[0,0,1]};
const kill=(round,tick,victim)=>({round,tick,time:tick/10,attacker:'a',victim,pov:true});
const info={tickrate:10,teams:[{players:[player]}],recording_details:{
  rounds:[1,2,3].map(number=>({number,end:80})),seconds:{},events:[
    kill(1,100,'b'),kill(1,180,'c'),kill(1,260,'d'),kill(1,341,'e'),
    {round:1,tick:421,time:42.1,attacker:'f',victim:'a',pov:true},
    kill(2,100,'b'),kill(2,400,'c'),kill(3,100,'b')
  ]}};
app.reel.sources=[{path:'match.dem',info,steamid:'a'}];app.reel.steamid='a';
const item={path:'match.dem',steamid:'a',round:1};
app.reel.items=[item];
const {tight,normal,long}=app.cutRules.paces;
for (const mode of ['kill_events','kills_deaths']) {
  app.reel.content=mode;
  for (const [pace,firstEnd,nextStart] of [[tight,26.8,32.1],[normal,mode==='kill_events'?28:29,29.1],
                                          [long,28,28.1],[[10,5],27,27.1]]) {
    app.cutRules.paces.normal=pace;
    const shots=app.reelShots;
    assert.deepStrictEqual(Array.from(shots,s=>Array.from(s.events,e=>e.tick)),
      [[100,180,260],mode==='kill_events'?[341]:[341,421]]);
    assert.ok(Math.abs(shots[0].end-firstEnd)<1e-9);
    assert.ok(Math.abs(shots[1].start-nextStart)<1e-9);
    assert.ok(shots[0].end<shots[1].start,'even a one-tick excess is cut');
  }
}
// At 64 ticks/s a tight 0.8s tail ends 51 ticks after the event.
app.reel.content='kills_deaths';app.cutRules.paces.normal=tight;
info.tickrate=64;
const original=info.recording_details.events;
info.recording_details.events=[kill(1,640,'b'),kill(1,1152,'c'),kill(1,1665,'d')].map(e=>({...e,time:e.tick/64}));
assert.deepStrictEqual(Array.from(app.reelShots,s=>[s.start*64,s.end*64]),[[0,1203],[1537,1716]]);
info.tickrate=10;info.recording_details.events=original;
app.cutRules.paces.normal=normal;
app.reel.content='kills';app.recompute();
assert.deepStrictEqual(Array.from(app.reel.items,x=>x.round).sort(),[1,3],'3+ kills or a won clutch');
app.addReelItem(app.reelOthers.find(x=>x.round===2));
for (const pace of ['tight','normal','long']) {
  app.fx={pace};
  const pair=app.reelShots.filter(s=>s.item.round===2);
  assert.strictEqual(pair.length,1,'even a manually added double kill stays together');
  assert.deepStrictEqual(Array.from(pair[0].events,e=>e.time),[10,40]);
}
'''
    result = subprocess.run(['node', '-', str(Path(__file__).parents[1] / 'povforge/gui/static/app.js')],
                            input=script, text=True, capture_output=True, encoding='utf-8', timeout=20)
    assert result.returncode == 0, result.stderr
