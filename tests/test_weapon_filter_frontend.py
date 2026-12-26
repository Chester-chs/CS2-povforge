import shutil
import subprocess
from pathlib import Path

import pytest
from test_workspace_browser import workspace_site


@pytest.mark.skipif(not shutil.which('node'),reason='Node required')
def test_mixed_weapon_preview_estimate_and_request_keep_same_windows():
    script=r'''
const fs=require('fs'),vm=require('vm'),assert=require('assert');let factory;
vm.runInNewContext(['text.js','app.js'].map(f=>fs.readFileSync(require('path').join(require('path').dirname(process.argv[2]),f),'utf8')).join(';'),{
 document:{addEventListener:(_,fn)=>fn()},Alpine:{data:(_,fn)=>factory=fn},setTimeout,clearTimeout});
async function main(){
 const app=factory();app.lang='en';app.toast=()=>{};app.scrollContentTop=()=>{};
 const player={steamid:'a',name:'A',rounds_k:[3],rounds_event_k:[3]};
 const info={map_pretty:'Dust2',tickrate:10,teams:[{players:[player]}],recording_details:{rounds:[{number:1,end:50}],
  seconds:{a:[50]},events:[{round:1,time:10,tick:100,attacker:'a',victim:'b',weapon:'ak47',pov:true},
  {round:1,time:15,tick:150,attacker:'a',victim:'c',weapon:'awp',pov:true},
  {round:1,time:35,tick:350,attacker:'a',victim:'d',weapon:'ak47',pov:true}]}};
 app.reel.sources=[{path:'x.dem',info,steamid:'a'}];app.reel.steamid='a';app.reel.content='kill_events';
 info.duels=info.recording_details.events.map(e=>({...e}));
 app.reel.weapons=['awp'];app.recompute();
 assert.strictEqual(app.reel.items.length,1);
 assert.strictEqual(app.reel.items[0].k,1,'round label counts only the chosen kills');
 // The AK kill at 10s bounds the opening at 11s. The AWP kill at 15s gets the final 8s.
 assert.strictEqual(app.reelEstimate.seconds,12);assert.strictEqual(app.reelEstimate.segments,1);
 assert.doesNotMatch(app.weaponSummary(app.reel.items[0]),/AK-47/);assert.match(app.weaponSummary(app.reel.items[0]),/AWP ×1/);
 assert.deepStrictEqual(Array.from(app.itemEvents(app.reel.items[0]),e=>e.time),[15]);
 let sent;app.post=async(url,body)=>{sent=body;return {queue:{items:[]},state:'idle'}};
 app.fx={kill_counter:true};await app.startReel(false);
 assert.deepStrictEqual(Array.from(sent.items[0].weapons),['awp']);
 assert.strictEqual(sent.effects.kill_counter,true);
 assert.match(fs.readFileSync(require('path').join(require('path').dirname(process.argv[2]),'index.html'),'utf8'),/x-model="fx.kill_counter"/);
 app.reel.weapons=['deagle'];app.recompute();assert.strictEqual(app.reel.items.length,0);
 app.reel.weapons=[];app.recompute();assert.strictEqual(app.reelEstimate.seconds,43);
 assert.strictEqual(app.reel.items[0].k,3);
 assert.match(app.weaponSummary(app.reel.items[0]),/AK-47 ×2/);
 assert.deepStrictEqual(Array.from(app.itemEvents(app.reel.items[0]),e=>e.time),[10,15,35]);
 assert.deepStrictEqual(Array.from(app.reelShots,s=>[s.start,s.end]),[[0,43]]);
 const death={round:1,time:40,tick:400,attacker:'b',victim:'a',weapon:'awp',pov:true};
 info.recording_details.events.push(death);
 assert.strictEqual(app.reelEstimate.seconds,40.5,'dying inside the last 8s ends the video half a second after the fall');
 death.time=45;death.tick=450;assert.strictEqual(app.reelEstimate.seconds,45.5,'a death up to 2s after the planned cut is still shown');
 death.time=45.1;death.tick=451;assert.strictEqual(app.reelEstimate.seconds,43);
 app.reel.content='kills_deaths';app.recompute();
 const near=(got,want)=>assert.ok(Math.abs(got-want)<1e-9,`${got} is not ${want}`);
 assert.strictEqual(app.reelEstimate.segments,1,'the distant kill and death stay in the same shot');
 near(app.reelEstimate.seconds,48.1);
 app.reel.weapons=['awp'];app.recompute();
 assert.strictEqual(app.reelEstimate.segments,2);near(app.reelEstimate.seconds,15);
 assert.deepStrictEqual(Array.from(app.reelShots,s=>[s.start,s.end]),[[11,18],[40.1,48.1]]);
 const middle=info.recording_details.events[1];
 middle.weapon='ak47';app.recompute();
 assert.strictEqual(app.reel.items.length,0,'being killed by the chosen weapon does not pass the filter');
 middle.weapon='awp';
 app.reel.weapons=[];middle.teamkill=true;app.recompute();
 assert.strictEqual(app.reelEstimate.segments,1);
 assert.deepStrictEqual(Array.from(app.itemEvents(app.reel.items[0]),e=>e.time),[10,35,45.1],'a team kill is excluded');
 middle.teamkill=false;
 app.reel.content='kills';app.recompute();assert.strictEqual(app.reelEstimate.seconds,38);
 app.reel.weapons=['awp'];app.recompute();assert.strictEqual(app.reelEstimate.seconds,7);
 const previous=app.reel.items[0];
 app.toggleWeapon('awp');
 assert.strictEqual(app.itemEvents(previous).length,0);
 assert.strictEqual(app.eventWindows(previous).length,0);
 assert.strictEqual(app.itemEvents(previous,info,'match').length,4);
}
main().catch(e=>{console.error(e);process.exitCode=1});
'''
    result=subprocess.run(['node','-',str(Path(__file__).parents[1]/'povforge/gui/static/app.js')],
        input=script,text=True,encoding='utf-8',capture_output=True)
    assert result.returncode==0,result.stderr


def test_weapon_filter_controls_switch_between_all_none_and_utility(workspace_site):
    from povforge import cdp
    if not cdp.find_browser():
        pytest.skip('Browser required')
    url, _ = workspace_site
    with cdp.Browser() as browser:
        page = browser.page()
        page.call('Page.navigate', url=url)
        assert page.wait_for("document.querySelectorAll('.demo-card').length===5",15)
        page.evaluate("window.app=Alpine.$data(document.body);app.pickDemo('C:/Demos/match-0.dem')",await_promise=True)
        page.evaluate("app.player=app.demo.teams[0].players[0];app.openReel(true,'kill_events')")
        assert page.wait_for("document.querySelector('[data-weapon=all]')?.getAttribute('aria-pressed')==='true'",3)
        page.evaluate("document.querySelector('[data-weapon=all]').click()")
        assert page.wait_for("app.reel.items.length===0 && document.querySelector('[data-weapon=all]').getAttribute('aria-pressed')==='false'",3)
        page.evaluate("document.querySelector('[data-weapon=ak47]').click()")
        assert page.wait_for("app.reel.items.length===1 && app.reel.weapons.join()==='ak47'",3)
        page.evaluate("document.querySelector('[data-weapon=all]').click()")
        assert page.wait_for("document.querySelector('[data-weapon=all]').getAttribute('aria-pressed')==='true'",3)
        assert page.evaluate("document.querySelector('[data-weapon=utility_impact]').textContent.trim()")=='道具砸死'
        assert page.evaluate("document.querySelector('[data-weapon=utility_damage]').textContent.trim()")=='道具击杀'
        page.evaluate("app.reel.sources[0].info.recording_details.events[0].weapon='hegrenade';app.reel.sources[0].info.recording_details.events[0].weapon_filter='utility_damage';document.querySelector('[data-weapon=utility_damage]').click()")
        assert page.wait_for("app.reel.weapons.join()==='utility_damage' && app.reel.items.length===1",3)
        assert '道具击杀（高爆手雷）' in page.evaluate("app.weaponSummary(app.reel.items[0])")
        page.evaluate("document.querySelector('[data-weapon=utility_damage]').click()")
        assert page.wait_for("app.reel.items.length===0",3)
        page.evaluate("document.querySelector('[data-weapon=utility_impact]').focus();document.activeElement.click()")
        assert page.evaluate("app.reel.items.length")==0
