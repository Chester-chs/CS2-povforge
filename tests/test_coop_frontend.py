import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(not shutil.which("node"), reason="Node required")
def test_select_clutch_pair_edit_cuts_and_queue_tail_replays():
    js = r"""
const fs = require('fs'), vm = require('vm'), assert = require('node:assert/strict');
let factory;
vm.runInNewContext(['text.js','app.js'].map(f=>fs.readFileSync(require('path').join(require('path').dirname(process.argv[2]),f),'utf8')).join(';'), {
  document:{documentElement:{},addEventListener:(_,fn)=>fn()}, Alpine:{data:(_,fn)=>factory=fn},
});
async function run() {
  const app = factory();
  app.toast=()=>{}; app.savePrefs=()=>{}; app.loadDemos=()=>{}; app.checkRecording=async()=>true;
  const source = {path:'long.dem',info:{teams:[{players:[
    {steamid:'a',name:'A'},{steamid:'b',name:'B'},{steamid:'x',name:'X'},
  ]}]}};
  const kills = [
    {tick:130,attacker:'a',victim:'x',weapon:'awp'},
    {tick:130,attacker:'a',victim:'z',weapon:'hegrenade'},
    {tick:530,attacker:'b',victim:'y',weapon:'ak47'},
  ];
  const rounds = [1,3].map(round => ({round,players:['b','a'],start_tick:100,end_tick:700,
    opponents:3,deaths:{b:550},kills:round===1?kills:[]}));
  app.reel.sources=[source,{path:'second.dem',info:source.info}]; app.reel.steamid='a';
  let inspectCount=0;
  app.post=async (url,data)=>{
    assert.equal(url,'/api/inspect'); assert.equal(data.coop,true); inspectCount++;
    return {...source.info,coop_version:2,tickrate:10,coop_rounds:rounds.map(r => ({...r,
      primary:'b',teammate:'a',body_seconds:82.5,body_start_tick:20,banner_end_tick:740,round_end_tick:699}))};
  };
  await app.setReelContent('coop');
  assert.equal(inspectCount,2);
  const clutchSource=app.reel.sources[0];
  assert.equal(source.info.coop_version,undefined,'clutch analysis and player picks belong to their own draft');
  assert.equal(app.reel.autoDirector,true);
  app.toggleCoopRound(app.reelCandidates[0]);
  assert.equal(app.reel.items[0].steamid,'b');
  assert.equal(app.reelEstimate.seconds,82.5);
  app.setCoopDirector(false);
  assert.deepEqual(Array.from(app.coopTeammates(clutchSource),p=>p.steamid),['b']);
  clutchSource.teammate='b'; app.recompute();
  assert.deepEqual(Array.from(app.reelCandidates,c=>c.round),[1,3]);
  assert.equal(app.reel.items.length,0);
  app.toggleCoopRound(app.reelCandidates[0]); app.toggleCoopRound(app.reelCandidates[1]);
  const item=app.reel.items[0];
  item.cutSeconds='10';item.cutPlayer='b'; app.addCoopCut(item);
  assert.equal(JSON.stringify(item.switches),'[[200,"b"]]');
  item.cutSeconds='50';item.cutPlayer='b'; app.addCoopCut(item);
  assert.equal(item.switches.length,1,'cannot select an already dead teammate');
  item.cutSeconds='12';item.cutPlayer='a'; app.addCoopCut(item);
  assert.equal(JSON.stringify(item.switches),'[[200,"b"],[220,"a"]]');
  assert.equal(app.reelEstimate.seconds,120,'include waiting and rounds with no kills');
  assert.equal(item.replayKeys.length,3);
  assert.notEqual(item.replayKeys[0],item.replayKeys[1]);
  item.replayKeys.splice(0,2);
  assert.match(app.reel.title,/A & B/);
  app.setLang('en');
  assert.equal(app.reel.title,'A & B Clutch teamwork');
  app.setReelContent('kills');
  assert.equal(app.reel.sources.length,2,'switching to a clutch must not discard other matches');
  await app.setReelContent('coop');
  assert.equal(inspectCount,2,'returning to already analyzed clutches does not reparse');
  assert.equal(app.reel.sources.length,2);
  assert.equal(app.reel.items[0].switches.length,2);
  app.fx={camera:{placement:'after_kill',victim:false}};
  let submitted;
  app.post=async (url,body)=>{assert.equal(url,'/api/queue/add-reel');submitted=body;return {queue:{}};};
  await app.startReel(false);
  assert.equal(submitted.items[0].teammate,'b');
  assert.equal(JSON.stringify(submitted.items[0].switches),'[[200,"b"],[220,"a"]]');
  assert.equal(submitted.effects.camera.placement,'end');
  assert.equal(submitted.effects.camera.victim,true);
  assert.equal(JSON.stringify(submitted.effects.camera.selected),JSON.stringify([app.victimKey('long.dem','b',530,'y')]));
  assert.equal(app.fx.camera.placement,'after_kill');
  app.reel.steamid='x'; app.recompute();
  assert.equal(app.reel.items.length,0);
  assert.equal(clutchSource.teammate,'');
}
run().catch(e=>{console.error(e);process.exitCode=1});
"""
    script = Path(__file__).parents[1] / "povforge/gui/static/app.js"
    result = subprocess.run(["node", "-", str(script)], input=js, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
