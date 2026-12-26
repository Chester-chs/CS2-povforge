"""Rounds chosen by hand for highlight, kill and kill-and-death reels."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from povforge import cdp
from test_workspace_browser import workspace_site

STATIC = Path(__file__).parents[1] / 'povforge/gui/static'
LOAD = r'''
const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');let factory;
vm.runInNewContext(['text.js','commentary.js','app.js'].map(f=>fs.readFileSync(path.join(process.argv[2],f),'utf8')).join(';'),{
 document:{addEventListener:(_,fn)=>fn()},Alpine:{data:(_,fn)=>factory=fn},setTimeout,clearTimeout,URLSearchParams});
const app=factory();app.lang='zh';app.toast=()=>{};app.scrollContentTop=()=>{};app.loadDemos=()=>{};app.fx={};
let sent;app.post=async(url,body)=>{sent=body;return {queue:{items:[]},state:'idle'}};app.checkRecording=async()=>true;
const list=x=>JSON.parse(JSON.stringify(x));
const kill=(round,weapon,attacker='a',victim='b')=>({round,tick:round*1000,time:20,attacker,victim,weapon,weapon_filter:weapon,pov:true});
const a={steamid:'a',name:'A',rounds_k:[1,0,3,2,0],rounds_event_k:[1,0,3,2,0],rounds_died:[false,true,false,false,false]};
const b={steamid:'b',name:'B',rounds_k:[0,1,0,0,0],rounds_event_k:[0,1,0,0,0],rounds_died:[true,false,true,true,false]};
const match=()=>({map_pretty:'Dust II',rounds:5,tickrate:64,teams:[{players:[a]},{players:[b]}],
 duels:[1,3].map(round=>({round,tick:round*1000,attacker:'a',victim:'b'})).concat({round:2,tick:2000,attacker:'b',victim:'a'}),
 recording_details:{seconds:{},rounds:[1,2,3,4,5].map(number=>({number,end:60})),
  events:[kill(1,'ak47'),kill(2,'ak47','b','a'),kill(3,'ak47'),kill(4,'awp')]}});
const open=(...paths)=>{app.reel.sources=paths.map(path=>({path,info:match(),steamid:'a'}));app.reel.steamid='a';};
const rounds=(file)=>list(app.reel.items.filter(i=>!file||i.path===file).map(i=>i.round));
const grid=(i=0)=>app.reelGrids[i];
const click=(round,i=0)=>app.toggleReelRound(grid(i).rounds[round-1].c);
'''


def run_node(script):
    result = subprocess.run(['node', '-', str(STATIC)], input=LOAD + 'async function main(){' + script +
                            '}\nmain().catch(e=>{console.error(e);process.exitCode=1});',
                            text=True, encoding='utf-8', capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr


needs_node = pytest.mark.skipif(not shutil.which('node'), reason='Node required')


@needs_node
@pytest.mark.parametrize('mode, automatic, usable', [
    ('kill_events', [1, 3, 4], [1, 3, 4]),
    ('kills_deaths', [1, 2, 3, 4], [1, 2, 3, 4]),
    ('kills', [3], [1, 3, 4]),
])
def test_one_round_can_be_recorded_alone(mode, automatic, usable):
    run_node(f"const mode='{mode}',automatic={json.dumps(automatic)},usable={json.dumps(usable)};" + r'''
 open('x.dem');app.setReelContent(mode);
 assert.deepStrictEqual(rounds(),automatic,'the automatic choice is unchanged');
 assert.strictEqual(grid().rounds.length,5);
 assert.deepStrictEqual(list(grid().usable),usable);
 app.pickReelRounds(grid(),'none');
 assert.deepStrictEqual(rounds(),[]);
 click(4);
 assert.deepStrictEqual(rounds(),[4]);
 assert.deepStrictEqual(list(grid().rounds.filter(r=>r.on).map(r=>r.round)),[4]);
 await app.startReel(false);
 assert.deepStrictEqual(list(sent.items.map(i=>[i.demo,i.round,i.mode])),[['x.dem',4,mode]],'only that round is sent');
 app.pickReelRounds(grid(),'all');
 assert.deepStrictEqual(rounds().sort(),usable);
 click(1);
 assert.deepStrictEqual(rounds().sort(),usable.filter(r=>r!==1));
''')


@needs_node
def test_filters_players_and_modes_do_not_bring_back_rounds_taken_out():
    run_node(r'''
 open('x.dem');app.setReelContent('kill_events');
 app.pickReelRounds(grid(),'none');click(1);click(4);
 app.toggleWeapon('ak47');
 assert.deepStrictEqual(rounds(),[1],'a filter only narrows the chosen rounds');
 assert.strictEqual(grid().rounds[3].usable,false);
 assert.strictEqual(grid().rounds[3].k,0,'a hidden round has no matching dots');
 app.toggleAllWeapons();
 assert.strictEqual(grid().rounds[3].k,2,'all weapons restores the round dots');
 assert.deepStrictEqual(rounds(),[1,4],'round 4 returns, round 3 stays out');
 app.removeReelItem(0);
 app.toggleTrait('smoke');app.toggleTrait('smoke');
 assert.deepStrictEqual(rounds(),[4],'a round removed from the list stays out');
 app.addReelItem(app.reelOthers.find(c=>c.round===3));
 app.recompute();
 assert.deepStrictEqual(rounds(),[3,4],'a round added from the other rounds stays in');
 // Another player and another mode have their own choice.
 app.reel.steamid='b';app.recompute();
 assert.deepStrictEqual(rounds(),[2]);
 app.reel.steamid='a';app.recompute();
 assert.deepStrictEqual(rounds(),[3,4]);
 app.setReelContent('kills_deaths');
 assert.deepStrictEqual(rounds(),[1,2,3,4]);
 app.setReelContent('kill_events');
 assert.deepStrictEqual(rounds(),[3,4]);
''')


@needs_node
@pytest.mark.parametrize('mode, automatic', [('kill_events', [1, 3, 4]), ('kills_deaths', [1, 2, 3, 4]), ('kills', [3])])
def test_rounds_hidden_by_a_filter_are_not_lost(mode, automatic):
    run_node(f"const mode='{mode}',automatic={json.dumps(automatic)};" + r'''
 const fresh=()=>{open('x.dem');app.reel.weapons=[];app.reel.traits=[];app.setReelContent(mode);};
 // Taking a round out under a filter says nothing about the rounds it hides.
 fresh();app.toggleWeapon('awp');assert.deepStrictEqual(rounds(),[4]);
 click(4);assert.deepStrictEqual(rounds(),[]);
 app.toggleAllWeapons();assert.deepStrictEqual(rounds(),automatic.filter(r=>r!==4));
 // All under a filter adds rounds and never takes any out, also when nothing matches it.
 fresh();app.toggleTrait('smoke');assert.deepStrictEqual(list(grid().usable),[]);
 app.pickReelRounds(grid(),'all');app.toggleTrait('smoke');assert.deepStrictEqual(rounds(),automatic);
 fresh();app.toggleAllWeapons();app.pickReelRounds(grid(),'all');app.toggleAllWeapons();
 assert.deepStrictEqual(rounds(),automatic);
 fresh();app.pickReelRounds(grid(),'none');click(4);app.toggleWeapon('ak47');app.pickReelRounds(grid(),'all');
 assert.deepStrictEqual(rounds().sort(),[1,3]);
 app.toggleAllWeapons();
 assert.deepStrictEqual([1,3,4].filter(r=>!rounds().includes(r)),[]);
''')


@needs_node
def test_a_kill_after_the_players_death_is_not_offered_as_a_highlight():
    run_node(r'''
 const player={...a,rounds_k:[1,0,3,2,1],rounds_event_k:[1,0,3,2,0],rounds_died:[false,true,false,false,true]};
 app.reel.sources=[{path:'x.dem',info:{...match(),teams:[{players:[player]},{players:[b]}]},steamid:'a'}];app.reel.steamid='a';
 app.setReelContent('kills');
 assert.deepStrictEqual(list(grid().usable),[1,3,4]);
 assert.strictEqual(grid().rounds[4].died,true);
''')


@needs_node
def test_a_state_poll_without_changes_does_not_plan_the_page_again():
    run_node(r'''
 let rules=list(app.cutRules);
 app.get=async()=>({prefs:{},setup:{},job:{state:'idle'},queue:{items:[]},cut_rules:rules});
 const before=app.cutRules;
 await app.refresh();
 assert.strictEqual(app.cutRules,before,'the same values keep the same object');
 rules={...rules,last_tail:6};
 await app.refresh();
 assert.strictEqual(app.cutRules.last_tail,6);
''')


@needs_node
def test_highlights_go_back_to_the_automatic_choice_and_keep_a_manual_order():
    run_node(r'''
 open('x.dem');app.setReelContent('kills');
 assert.strictEqual(grid().byHand,false);
 click(1);click(4);
 assert.deepStrictEqual(rounds(),[1,4,3],'best round last');
 app.moveReelItem(2,-1);
 assert.deepStrictEqual(rounds(),[1,3,4]);
 click(1);
 assert.deepStrictEqual(rounds(),[3,4],'taking a round out keeps the order set by hand');
 assert.strictEqual(grid().byHand,true);
 app.pickReelRounds(grid(),'all');
 assert.deepStrictEqual(rounds().filter(r=>r!==1),[3,4],'All keeps the order set by hand');
 assert.deepStrictEqual(rounds().sort(),[1,3,4]);
 app.pickReelRounds(grid(),'auto');
 assert.deepStrictEqual(rounds(),[3]);
 assert.strictEqual(grid().byHand,false);
''')


@needs_node
def test_each_match_has_its_own_rounds_and_a_duel_keeps_them_when_swapped():
    run_node(r'''
 open('x.dem','y.dem');app.setReelContent('kill_events');
 assert.deepStrictEqual(list(app.reelGrids.map(g=>[g.path,g.count])),[['x.dem',3],['y.dem',3]]);
 app.pickReelRounds(grid(1),'none');click(3,1);
 assert.deepStrictEqual([rounds('x.dem'),rounds('y.dem')],[[1,3,4],[3]]);
 app.recompute(['x.dem']);
 assert.deepStrictEqual([rounds('x.dem'),rounds('y.dem')],[[1,3,4],[3]]);
 app.reel.sources=app.reel.sources.slice(0,1);app.recompute(['y.dem']);
 for (const x of app.reel.sources) x.opponent='b';
 app.setReelContent('duel');
 assert.deepStrictEqual(rounds(),[1,2,3]);
 assert.deepStrictEqual(list(grid().usable),[1,2,3]);
 assert.deepStrictEqual(list(grid().rounds.map(r=>[r.k,r.died])),[[1,false],[0,true],[1,false],[0,false],[0,false]],
  'dots and the red line are about player A');
 click(2);
 app.swapDuel(app.reel.sources[0]);
 assert.strictEqual(app.srcPlayerId(app.reel.sources[0]),'b');
 assert.deepStrictEqual(rounds(),[1,3],'the same encounters, seen from the other side');
 // A match taken out entirely no longer counts its two players.
 app.libraryOpen=false;app.reelOpen=true;
 const c={steamid:'c',name:'C',rounds_k:[1]},d={steamid:'d',name:'D',rounds_k:[0]};
 app.reel.sources.push({path:'z.dem',steamid:'c',opponent:'d',info:{map_pretty:'Nuke',rounds:1,teams:[{players:[c]},{players:[d]}],
  duels:[{round:1,tick:9,attacker:'c',victim:'d'}]}});
 app.recompute(['z.dem']);
 assert.deepStrictEqual(list(app.lookPlayers.map(p=>p.steamid)).sort(),['a','b','c','d']);
 app.pickReelRounds(grid(1),'none');
 assert.deepStrictEqual(list(app.lookPlayers.map(p=>p.steamid)).sort(),['a','b']);
 // Clutch teamwork keeps its own list of rounds.
 app.setReelContent('coop');
 assert.deepStrictEqual(list(app.reelGrids),[]);
''')


@needs_node
def test_the_folder_shown_follows_the_matches_that_still_have_rounds():
    run_node(r'''
 open('x.dem','y.dem');app.reel.mode='each';app.reel.sources[1].steamid='b';app.reelOpen=true;
 app.setReelContent('kill_events');
 assert.deepStrictEqual(list(app.destinationPlayers.map(p=>p.steamid)),['a','b']);
 app.pickReelRounds(grid(1),'none');
 assert.deepStrictEqual(list(app.destinationPlayers.map(p=>p.steamid)),['a'],'as the recording side files it');
 assert.match(app.reel.title,/^A /,'the title names the only player left');
 app.addReelItem(app.reelOthers.find(c=>c.path==='y.dem'));
 assert.doesNotMatch(app.reel.title,/^A /,'adding from the other rounds renames it too');
 assert.notStrictEqual(grid(0).detail,grid(1).detail);
 app.pickReelRounds(grid(1),'none');
 app.pickReelRounds(grid(0),'none');
 assert.deepStrictEqual(list(app.destinationPlayers.map(p=>p.steamid)),['a','b']);
''')


@needs_node
def test_the_size_shown_counts_only_players_with_a_round():
    run_node(r'''
 open('x.dem','y.dem');app.reel.mode='each';app.reel.sources[1].steamid='b';app.reelOpen=true;app.libraryOpen=false;
 app.ownDisplays={a:{size:[2560,1440],window:[2560,1440],frame:[2560,1440],fit:'native'}};
 app.looks={a:{state:'own'},b:{state:'found'}};
 app.setReelContent('kill_events');
 assert.deepStrictEqual(rounds('y.dem'),[2]);
 assert.deepStrictEqual([list(app.videoPlan.frame),app.outputSize],[[1920,1080],'1080P'],'a pro is in the video');
 // Nothing of the pro's match is chosen, so the video is only the user's.
 app.reel.sources[1].info={...match(),teams:[{players:[a]},{players:[{...b,rounds_k:[0,0,0,0,0],rounds_event_k:[0,0,0,0,0]}]}]};
 app.recompute(['y.dem']);
 assert.deepStrictEqual(rounds('y.dem'),[]);
 assert.deepStrictEqual([list(app.videoPlan.frame),app.outputSize],[[2560,1440],'2560×1440']);
 // A duel records both sides.
 app.reel.sources=app.reel.sources.slice(0,1);app.reel.sources[0].opponent='b';app.setReelContent('duel');
 assert.deepStrictEqual(list(app.videoPlan.frame),[1920,1080]);
''')


@pytest.mark.skipif(cdp.find_browser() is None, reason='Chromium required')
def test_the_reel_page_records_only_the_round_clicked(workspace_site):
    url, state = workspace_site
    path = 'C:/Demos/match-0.dem'
    player = {'steamid': 'a', 'name': 'Example player', 'k': 6, 'd': 1, 'rounds_k': [3, 1, 0, 2],
              'rounds_event_k': [3, 1, 0, 2], 'rounds_died': [False, True, False, False],
              'rounds_hs': [0] * 4, 'rounds_clutch': [0] * 4, 'rounds_won': [True] * 4}
    events = [{'round': r, 'tick': r * 1000 + i, 'time': 20 + i, 'attacker': 'a', 'victim': 'b', 'weapon': 'ak47',
               'headshot': False, 'pov': True} for r, n in ((1, 3), (2, 1), (4, 2)) for i in range(n)]
    state['inspection_overrides'] = {path: {
        'rounds': 4, 'teams': [{'name': 'A', 'score': 1, 'players': [player]}, {'name': 'B', 'score': 1, 'players': []}],
        'recording_details': {'version': 1, 'seconds': {'a': [40] * 4}, 'events': events,
                              'rounds': [{'number': n, 'start': 0, 'end': 60} for n in range(1, 5)]}}}
    pressed = "[...document.querySelectorAll('.reel-grid .round')].map(b=>b.getAttribute('aria-pressed')).join()"
    with cdp.Browser(size=(1264, 811)) as browser:
        page = browser.page()
        try:
            page.call('Page.navigate', url=url)
            assert page.wait_for("document.querySelectorAll('.demo-card').length === 5", 15)
            page.evaluate(f"""window.app=Alpine.$data(document.body);app.openReel(false,'kill_events');
                app.libraryOpen=false;app.addSources([{json.dumps(path)}],app.reel)""")
            assert page.wait_for("document.querySelectorAll('.reel-grid .round').length === 4", 8)
            assert page.evaluate(pressed) == 'true,true,false,true'
            assert page.evaluate("document.querySelectorAll('.reel-grid .round')[2].disabled")
            page.evaluate("document.querySelector('.reel-grid [data-pick=none]').click()")
            assert page.wait_for(pressed + "==='false,false,false,false'", 4)
            assert page.evaluate("document.querySelector('.reel .toolbar .btn.primary').disabled")
            page.evaluate("document.querySelectorAll('.reel-grid .round')[3].click()")
            assert page.wait_for(pressed + "==='false,false,false,true'", 4)
            assert page.evaluate("document.querySelectorAll('.reel-list .idx').length") == 1
            # Keyboard focus stays on the round through clicks and the page's state polls. On a
            # busy PC the page that was just opened doesn't take focus right away.
            assert page.wait_for("(b=>{b.focus();return document.activeElement===b})(document.querySelectorAll('.reel-grid .round')[3])", 8)
            assert page.evaluate("""(async()=>{const b=document.querySelectorAll('.reel-grid .round')[3];b.focus();
                app.cutRules={...app.cutRules};await app.refresh();b.click();await Alpine.nextTick();b.click();await Alpine.nextTick();
                return document.activeElement===b && b.isConnected})()""", await_promise=True)
            assert page.evaluate(pressed) == 'false,false,false,true'
            assert not page.evaluate("document.querySelector('.reel-grid [data-pick=auto]').checkVisibility()")
            page.evaluate("document.querySelector('.reel .toolbar .btn.primary').click()")
            assert page.wait_for('app.showRun', 6)
            assert [(i['demo'], i['round'], i['mode']) for i in state['submitted'][-1]['items']] == [(path, 4, 'kill_events')]
            # Highlights start from the automatic choice and can return to it.
            page.evaluate("app.showRun=false;app.openReel(false,'kills')")
            assert page.wait_for(pressed + "==='true,false,false,false'", 4)
            page.evaluate("document.querySelectorAll('.reel-grid .round')[1].click()")
            assert page.wait_for("document.querySelector('.reel-grid [data-pick=auto]').checkVisibility()", 4)
            page.evaluate("document.querySelector('.reel-grid [data-pick=auto]').click()")
            assert page.wait_for(pressed + "==='true,false,false,false'", 4)
        finally:
            page.close()
