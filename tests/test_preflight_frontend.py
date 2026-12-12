import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(not shutil.which('node'), reason='Node required')
def test_estimates_weapons_and_library_filter_follow_actual_selections():
    script = r'''
const fs=require('fs'),vm=require('vm'),assert=require('assert');let factory;
vm.runInNewContext(['text.js','app.js'].map(f=>fs.readFileSync(require('path').join(require('path').dirname(process.argv[2]),f),'utf8')).join(';'),{
 document:{addEventListener:(_,fn)=>fn()},Alpine:{data:(_,fn)=>factory=fn},
 navigator:{language:'en'},window:{},setTimeout:()=>1,clearTimeout:()=>{}});
const app=factory();app.lang='en';app.prefs={record_fps:60,intro:false};
const player={steamid:'a',name:'A',rounds_k:[2],rounds_died:[true]};
const info={rounds:1,teams:[{players:[player,{steamid:'b',name:'B'}]}],
 duels:[{round:1,tick:160,attacker:'b',victim:'a'}],recording_details:{version:1,
 rounds:[{number:1,start:0,end:20}],seconds:{a:[18]},events:[
 {round:1,tick:80,time:8,attacker:'a',victim:'c',weapon:'ak47',headshot:true,pov:true},
 {round:1,tick:100,time:10,attacker:'a',victim:'b',weapon:'m4a1',pov:true},
 {round:1,tick:160,time:16,attacker:'b',victim:'a',weapon:'awp',pov:true}]}};
app.demo=info;app.player=player;app.customRounds=false;
assert.strictEqual(app.matchEstimate.seconds,18);
assert.strictEqual(app.matchEstimate.segments,1);
info.recording_details.continuous_seconds=41;
assert.strictEqual(app.matchEstimate.seconds,41);
app.setCustom(false,true);assert.strictEqual(app.matchEstimate.seconds,18);
app.setCustom(false);assert.strictEqual(app.matchEstimate.seconds,41);
app.customRounds=true;app.chosenRounds=[];assert.strictEqual(app.matchEstimate.seconds,0);
app.reel.sources=[{path:'x.dem',info,steamid:'a',opponent:'b'}];
app.reel.items=[{path:'x.dem',steamid:'a',opponent:'b',round:1}];
app.reel.content='kill_events';
assert.strictEqual(app.reelEstimate.seconds,16.5,'the only shot opens at the round start, less than 10s before the first kill, and stays until the player has fallen at 16s');
assert.strictEqual(app.reelEstimate.segments,1);
assert.match(app.weaponSummary(app.reel.items[0]),/AK-47/);
assert.match(app.weaponSummary(app.reel.items[0]),/M4A4/);
assert.doesNotMatch(app.weaponSummary(app.reel.items[0]),/AWP/);
app.reel.content='kills_deaths';assert.strictEqual(app.reelEstimate.seconds,19,'opens with the round (the first kill is 8s in) and ends 3s after the death');
assert.match(app.weaponSummary(app.reel.items[0]),/AWP/);
app.reel.content='duel';assert.strictEqual(app.reelEstimate.seconds,21,"A's view opens 10s before the fight at 16s (6s to 19s), B's view keeps the pace (11s to 19s)");
assert.strictEqual(app.itemEvents(app.reel.items[0]).length,1);
app.reel.content='kills';assert.strictEqual(app.reelEstimate.seconds,13,'opens with the round, ends 3s after the last kill');
app.libraryVideos=[{name:'A highlight',players:['A'],maps:['Dust2'],mode:'kills',missing:false}];
app.videoQuery='dust';app.videoMode='all';assert.strictEqual(app.filteredVideos.length,1);
app.videoMode='duel';assert.strictEqual(app.filteredVideos.length,0);
app.reel.content='kills_deaths';
info.recording_details.events.push({round:1,tick:180,time:18,attacker:'a',victim:'a',weapon:'world',pov:false});
assert.doesNotMatch(app.weaponSummary(app.reel.items[0]),/Kills：[^；]*World/,'suicide is a death, not a kill');
app.libraryVideos=Array.from({length:3},()=>({missing:false,duration:20,elapsed:80,size:20000000,
 profile:{mode:'kill_events',fps:60,minimap:false}}));
assert.match(app.estimateResources({seconds:20},'kill_events'),/after 3/,'ignore older footage with an unknown radar setup');
app.libraryVideos.forEach(v=>{v.profile.native_radar=true;});
assert.match(app.estimateResources({seconds:20},'kill_events'),/1:04–1:36/);
app.prefs.record_fps=144;assert.match(app.estimateResources({seconds:20},'kill_events'),/after 3/);
app.prefs.record_fps=60;
app.setCustom(false);
app.libraryVideos.forEach(v=>{v.profile.mode='match';v.profile.keyboard=false;});
assert.match(app.estimateResources({seconds:20},'match'),/after 3/,'old per-round exports must not seed whole-match estimates');
app.setCustom(false,true);
assert.match(app.estimateResources({seconds:20},'match'),/1:04–1:36/,'legacy samples still count for shortened matches');
app.libraryVideos.forEach(v=>{v.profile.continuous_match=true;});
assert.match(app.estimateResources({seconds:20},'match'),/after 3/,'uninterrupted exports cannot seed shortened estimates');
app.setCustom(true);
assert.match(app.estimateResources({seconds:20},'match'),/after 3/,'selected rounds use the short recording path');
app.setCustom(false);
assert.match(app.estimateResources({seconds:20},'match'),/1:04–1:36/);
app.job={state:'running',kind:'match',stage:'record',step:[0,1],planned:[],continuous_match:true};
assert.strictEqual(app.recordingContinuous,true);
assert.strictEqual(app.progressPct,null,'do not show a fake 5% throughout the match');
assert.strictEqual(app.runRounds.length,0,'do not borrow the browsed demo’s rounds');
assert.match(app.stageLabel('record'),/full match/);
app.job.stage='compose';assert.strictEqual(app.recordingContinuous,false);
assert.strictEqual(app.progressPct,79);
app.job={state:'running',kind:'match',stage:'record',step:[1,2],planned:[2,3]};
assert.strictEqual(app.progressPct,36);
assert.strictEqual(app.runRounds.join(','),'2,3');
'''
    result = subprocess.run(['node', '-', str(Path(__file__).parents[1] / 'povforge/gui/static/app.js')],
                            input=script, text=True, encoding='utf-8', capture_output=True)
    assert result.returncode == 0, result.stderr
