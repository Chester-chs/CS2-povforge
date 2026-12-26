"""Exercise the real Alpine methods against an isolated recording index and fake queue."""
import pytest

from povforge import cdp
from test_reel_rounds import needs_node, run_node
from test_workspace_browser import workspace_site


INDEX = r"""
const shot=(tick,weapon,extra={})=>({...kill(1,weapon),tick,time:tick/10,...extra});
const setup=(events, mode='kill_events')=>{
  open('x.dem');
  const source=app.reel.sources[0], info=source.info;
  info.tickrate=10;
  info.recording_details.events=events;
  info.recording_details.rounds=Array.from({length:5},(_,i)=>({number:i+1,offset:i*55,end:50,buy_before:5,buy_seconds:5}));
  source.opponent='b';
  app.setReelContent(mode);
  return info;
};
const windows=()=>list(app.reelShots.map(w=>[w.start,w.end,w.events.map(e=>e.tick)]));
"""


@needs_node
def test_weapon_preview_allows_a_native_notice_to_clear_only_with_room_to_aim():
    run_node(INDEX + r"""
 const info=setup([shot(50,'ak47'),shot(100,'usp_silencer'),shot(204,'ak47')]);
 app.toggleWeapon('ak47');
 assert.deepStrictEqual(windows(),[[0,7,[50]],[18.4,28.4,[204]]]);
 info.recording_details.events=[shot(50,'ak47'),shot(100,'usp_silencer'),shot(101,'ak47')];
 app.recompute();
 assert.deepStrictEqual(windows(),[[0,7,[50]],[10.1,18.1,[101]]]);
""")


@needs_node
def test_weapon_windows_agree_with_marks_statistics_effects_and_trial():
    run_node(INDEX + r"""
 const info=setup([shot(90,'ak47',{headshot:true}),shot(120,'awp'),shot(123,'ak47'),shot(330,'ak47'),
   shot(333,'hegrenade',{pov:false,posthumous:true,weapon_filter:'utility_damage'}),
   shot(331,'world',{attacker:'',victim:'a',pov:false})]);
 app.fx={kill_counter:true,camera:{victim:true},skip_quiet:true};
 app.toggleWeapon('ak47');
 assert.deepStrictEqual(windows(),[[0,11,[90]],[12.2,15.3,[123]],[28,33.2,[330]]]);
 assert.deepStrictEqual(list(app.musicTimeline),{kills:[9,11.1,19.1],total:19.3});
 assert.deepStrictEqual(list(app.reelTotals),[{steamid:'a',name:'A',kills:3,deaths:0}]);
 assert.strictEqual(grid().rounds[0].k,3);
 assert.strictEqual(app.reel.items[0].hs,1);
 assert.deepStrictEqual(list(app.itemEvents(app.reel.items[0]).map(e=>e.tick)),[90,123,330]);
 assert.match(app.weaponSummary(app.reel.items[0]),/AK-47 ×3/);
 assert.doesNotMatch(app.weaponSummary(app.reel.items[0]),/AWP|高爆手雷/);
 await app.startReel(false,true);
 assert.ok(sent.trial && sent.effects.kill_counter && sent.effects.skip_quiet && sent.effects.camera.victim);
 assert.deepStrictEqual(list(sent.items.map(i=>i.weapons)),[['ak47']]);
 app.setReelContent('kills_deaths');
 assert.strictEqual(grid().rounds[0].died,true);
 assert.strictEqual(app.reelTotals[0].deaths,1);
 assert.deepStrictEqual(windows().at(-1),[28,33.2,[330,331]]);
 app.setReelContent('kills');
 app.fx={pace:'tight',kill_slowmo:true,kill_scope:'last'};
 assert.deepStrictEqual(windows(),[[0,9.8,[90]],[12.2,33.2,[123,330]]]);
 await app.startReel(false);
 assert.ok(sent.effects.kill_slowmo && sent.effects.kill_scope==='last');
 assert.deepStrictEqual(list(sent.items[0].weapons),['ak47']);
 app.toggleAllWeapons();
 assert.strictEqual(grid().rounds[0].k,1,'the counter comes from the unfiltered player table');
 assert.strictEqual(app.weaponConflicts,false);
""")


@needs_node
def test_mixed_ticks_and_weapon_plus_trait_with_utility_groups():
    run_node(INDEX + r"""
 setup([shot(99,'hegrenade',{weapon_filter:'utility_impact',traits:['air']}),
   shot(99,'ak47',{victim:'z'}),shot(110,'inferno',{weapon_filter:'utility_damage'}),
   shot(150,'hegrenade',{weapon_filter:'utility_damage',traits:['smoke']}),
   shot(150,'hegrenade',{weapon_filter:'utility_damage',victim:'x',traits:['smoke']}),
   shot(151,'awp',{teamkill:true}),shot(152,'ak47',{attacker:'a',victim:'a'})]);
 app.toggleWeapon('utility_impact');
 assert.strictEqual(app.weaponConflicts,true);
 assert.deepStrictEqual(rounds(),[]);
 assert.strictEqual(grid().rounds[0].usable,false);
 assert.match(app.reelRoundTitle(grid().rounds[0]),/tick/);
 await app.startReel(false);
 assert.strictEqual(sent,undefined,'empty filters cannot submit');
 app.toggleAllWeapons();
 app.toggleTrait('smoke');
 assert.ok(app.itemEvents(app.reel.items[0]).some(e=>e.weapon==='ak47'),'type alone keeps the round');
 app.toggleWeapon('utility_damage');
 assert.deepStrictEqual(windows(),[[12,15.7,[150,150]]]);
 assert.strictEqual(app.reelTotals[0].kills,2);
 assert.match(app.weaponSummary(app.reel.items[0]),/道具击杀（高爆手雷） ×2/);
 await app.startReel(false);
 assert.deepStrictEqual(list([sent.items[0].weapons,sent.items[0].traits]),[['utility_damage'],['smoke']]);
 app.toggleTrait('air');
 app.toggleWeapon('utility_impact');
 assert.strictEqual(app.weaponConflicts,true);
 assert.strictEqual(app.reel.items[0].k,2);
 app.toggleWeapon('ak47');
 assert.strictEqual(app.weaponConflicts,true,'the AK kill still fails both selected types');
 app.toggleTrait('air');app.toggleTrait('smoke');
 assert.strictEqual(app.weaponConflicts,false);
 assert.strictEqual(app.reel.items[0].k,5);
""")


@needs_node
def test_duel_excludes_other_fights_from_both_views_and_counts_each_side():
    run_node(INDEX + r"""
 const duel=shot(200,'ak47',{attacker:'b',victim:'a'});
 const info=setup([shot(150,'ak47',{victim:'c'}),duel,shot(220,'awp',{attacker:'b',victim:'d'})]);
 info.duels=[duel];app.setReelContent('duel');
 app.toggleWeapon('ak47');
 assert.deepStrictEqual(windows(),[[16,21,[200]]]);
 assert.deepStrictEqual(list(app.reelEstimate),{seconds:10,segments:2});
 assert.deepStrictEqual(list(app.musicTimeline),{kills:[9],total:10});
 assert.deepStrictEqual(list(app.reelTotals.map(c=>[c.kills,c.deaths])),[[0,1],[1,0]]);
 assert.ok(grid().rounds[0].k===0 && grid().rounds[0].died);
 app.swapDuel(app.reel.sources[0]);
 assert.ok(grid().rounds[0].k===1 && !grid().rounds[0].died);
 assert.deepStrictEqual(list(app.musicTimeline),{kills:[4],total:10});
 app.toggleAllWeapons();
 assert.deepStrictEqual(list(app.reelEstimate),{seconds:21,segments:2});
""")


@needs_node
def test_selection_changed_during_preflight_cannot_submit_old_items():
    run_node(INDEX + r"""
 setup([shot(100,'ak47'),shot(650,'ak47',{time:10,round:2})]);
 app.toggleWeapon('ak47');
 let finish;
 app.checkRecording=()=>new Promise(resolve=>finish=resolve);
 assert.deepStrictEqual(rounds(),[1,2]);
 let task=app.startReel(false);
 app.removeReelItem(0);finish(true);await task;
 assert.deepStrictEqual(rounds(),[2]);assert.strictEqual(sent,undefined);
 app.setReelContent('kills');
 task=app.startReel(false,true);
 app.moveReelItem(1,-1);finish(true);await task;
 assert.strictEqual(sent,undefined);
 task=app.startReel(false,true);finish(true);await task;
 assert.deepStrictEqual(list(sent.items.map(i=>i.round)),[2,1]);
""")


@needs_node
def test_reordered_sources_keep_manual_order_including_hidden_clips():
    run_node(r"""
 open('x.dem','y.dem');app.demos=app.reel.sources.map(({path})=>({path}));
 app.setReelContent('kills');
 for (const g of app.reelGrids) app.pickReelRounds(g,'all');
 const order=()=>list(app.reel.items.map(c=>c.path[0]+c.round));
 app.moveReelItem(1,-1);
 assert.deepStrictEqual(order(),['x4','x1','x3','y1','y4','y3']);
 app.toggleWeapon('ak47');app.moveDemo('x.dem','y.dem','library');await app.orderSave;
 assert.deepStrictEqual(order(),['y1','y3','x1','x3']);
 app.toggleAllWeapons();
 const expected=['y1','y4','y3','x4','x1','x3'];
 assert.deepStrictEqual(order(),expected);
 await app.startReel(false);
 assert.deepStrictEqual(list(sent.items.map(i=>i.demo[0]+i.round)),expected);
""")


@needs_node
def test_custom_highlight_order_survives_empty_filter_and_mode_changes():
    run_node(r"""
 open('x.dem');app.setReelContent('kills');
 app.pickReelRounds(grid(),'all');
 app.moveReelItem(2,-1);app.moveReelItem(1,-1);
 assert.deepStrictEqual(rounds(),[3,1,4]);
 app.toggleWeapon('ak47');
 assert.deepStrictEqual(rounds(),[3,1]);
 app.toggleTrait('air');assert.deepStrictEqual(rounds(),[]);
 app.toggleTrait('air');assert.deepStrictEqual(rounds(),[3,1]);
 app.setReelContent('kill_events');assert.deepStrictEqual(rounds(),[1,3]);
 app.setReelContent('kills');app.toggleAllWeapons();
 assert.deepStrictEqual(rounds(),[3,1,4]);
 app.pickReelRounds(grid(),'auto');assert.deepStrictEqual(rounds(),[3]);
""")


COMMENTARY = INDEX + r"""
const info=setup([shot(100,'ak47',{traits:['air']}),shot(200,'awp'),shot(300,'ak47',{traits:['air']}),
  shot(650,'ak47',{time:10,round:2}),shot(1200,'awp',{time:10,round:3})]);
info.path='x.dem';app.demo=info;app.player=a;
app.closeVideo=()=>{};
app.toggleWeapon('awp');
const regular=app.reel;
app.openReel(true,'commentary');
const src=app.commentarySource;
src.commentaryPath='test.mp4';
click(1);click(2);click(3);
const edit=()=>{app.openCommentaryEditor(false);return app.commentaryEditor.rows[0]};
"""


@needs_node
def test_commentary_intersects_selected_ranges_and_keeps_draft_isolated():
    run_node(COMMENTARY + r"""
 assert.deepStrictEqual(list(app.reelEstimate),{seconds:165,segments:1});
 let row=edit();
 app.switchCommentaryUnit(row,false);row.start='11';row.end='25';
 await app.confirmCommentaryEditor();
 assert.strictEqual(app.reelEstimate.seconds,124);
 app.toggleWeapon('ak47');
 assert.deepStrictEqual(rounds(),[1,2]);
 assert.deepStrictEqual(windows(),[[21,105,[300,650]]]);
 assert.strictEqual(app.reelTotals[0].kills,2);
 assert.strictEqual(grid().rounds[2].usable,false);
 row=edit();assert.strictEqual(row.start,'11');assert.strictEqual(row.end_round,3);
 row.start='';
 assert.match(app.commentaryReview().text,/匹配 3 杀/);
 await app.confirmCommentaryEditor();
 assert.deepStrictEqual(windows(),[[-5,13,[100]],[21,105,[300,650]]]);
 assert.deepStrictEqual(list(app.reelEstimate),{seconds:102,segments:2});
 assert.deepStrictEqual(list(sent.items.map(i=>[i.round,i.end_round,i.cut_end,i.weapons])),[[1,3,25,['ak47']]]);
 assert.deepStrictEqual(list(sent.effects),{});
 app.toggleTrait('air');
 assert.deepStrictEqual(rounds(),[1]);
 assert.deepStrictEqual(windows(),[[-5,13,[100]],[21,50,[300]]]);
 row=edit();await app.confirmCommentaryEditor();
 assert.deepStrictEqual(list(sent.items[0].traits),['air']);
 app.toggleAllWeapons();
 assert.deepStrictEqual(list(app.reel.traits),[]);
 assert.deepStrictEqual(rounds(),[1,2,3]);
 assert.strictEqual(app.reelEstimate.seconds,140);
 app.toggleWeapon('ak47');
 app.openReel(false,'kill_events');
 assert.strictEqual(app.reel,regular);
 assert.deepStrictEqual(list(app.reel.weapons),['awp']);
 app.openReel(false,'commentary');
 assert.deepStrictEqual(list(app.reel.weapons),['ak47']);
 assert.deepStrictEqual(rounds(),[1,2]);
""")


@needs_node
def test_filtered_commentary_keeps_explicit_clip_boundaries_after_hiding_a_round():
    run_node(COMMENTARY + r"""
 app.moveReelItem(2,-1);assert.deepStrictEqual(rounds(),[1,3,2]);
 app.toggleWeapon('ak47');
 assert.deepStrictEqual(rounds(),[1,2]);
 assert.strictEqual(app.commentarySegments().length,2);
 edit();await app.confirmCommentaryEditor();
 assert.deepStrictEqual(list(sent.items.map(c=>[c.round,c.end_round])),[[1,1],[2,2]]);
 app.toggleAllWeapons();
 edit();await app.confirmCommentaryEditor();
 assert.ok(sent.items.every(c=>!('end_round' in c)));
""")


@needs_node
def test_commentary_empty_custom_range_can_be_edited_again():
    run_node(COMMENTARY + r"""
 app.pickReelRounds(grid(),'none');click(1);
 let row=edit();app.switchCommentaryUnit(row,false);row.start='17';row.end='24';
 await app.confirmCommentaryEditor();
 app.toggleWeapon('ak47');
 assert.deepStrictEqual(rounds(),[]);
 assert.strictEqual(grid().rounds[0].usable,false);
 assert.deepStrictEqual(windows(),[]);
 row=edit();assert.ok(app.commentaryReview().invalid);
 app.resetCommentaryRow(row);
 assert.ok(!app.commentaryReview().invalid);
 await app.confirmCommentaryEditor();
 assert.deepStrictEqual(rounds(),[1]);
 assert.deepStrictEqual(windows(),[[-5,13,[100]],[21,50,[300]]]);
""")


@needs_node
def test_commentary_automatic_end_keeps_late_exit_kills_without_next_spawn():
    run_node(COMMENTARY + r"""
 const details=info.recording_details;
 Object.assign(details.rounds[1],{result:45,highlight_end:48});
 Object.assign(details.rounds[4],{result:42,highlight_end:45,end:65});
 details.events.push(shot(2690,'ak47',{round:5,time:49}));
 app.pickReelRounds(grid(),'none');click(2);click(5);
 app.toggleWeapon('ak47');
 assert.deepStrictEqual(windows(),[[-5,49.8,[650]],[-5,52,[2690]]]);
 const row=edit();row.keepOutro=true;row.outroSeconds='2';
 await app.confirmCommentaryEditor();
 assert.deepStrictEqual(windows(),[[-5,52,[650]],[-5,52,[2690]]]);
 assert.strictEqual(sent.items[0].outro_seconds,2);
""")


@needs_node
def test_commentary_start_excludes_round_end_and_late_final_kill_extends_end_limit():
    run_node(COMMENTARY + r"""
 const details=info.recording_details;
 Object.assign(details.rounds[4],{result:42,highlight_end:44,end:65});
 details.events.push(shot(2690,'ak47',{round:5,time:49}));
 app.pickReelRounds(grid(),'none');click(1);click(2);click(5);
 app.toggleWeapon('ak47');
 const first=edit(), last=app.commentaryEditor.rows[1];
 app.switchCommentaryUnit(first,false);first.start='50';
 assert.ok(app.commentaryTiming(first).error && app.commentaryReview().invalid);
 first.start='49.99';assert.ok(!app.commentaryTiming(first).error);
 app.switchCommentaryUnit(last,false);last.end='50';
 assert.strictEqual(last.max,51);assert.ok(!app.commentaryReview().invalid);
 last.end='51.01';assert.ok(app.commentaryReview().invalid);
 last.end='50';await app.confirmCommentaryEditor();
 assert.strictEqual(sent.items[1].cut_end,50);
 assert.deepStrictEqual(windows().at(-1),[-5,50,[2690]]);
""")


@needs_node
def test_commentary_minimum_clip_uses_actual_automatic_stop_but_allows_explicit_end():
    run_node(COMMENTARY + r"""
 info.tickrate=64;
 const details=info.recording_details;
 details.rounds[0].result=46;
 details.events=[shot(3188,'ak47',{time:49.8125})];
 app.pickReelRounds(grid(),'none');click(1);app.toggleWeapon('ak47');
 const row=edit();app.switchCommentaryUnit(row,false);row.start='49.74';
 assert.strictEqual(row.automaticStop,49.96875);
 assert.ok(app.commentaryTiming(row).error && app.commentaryReview().invalid);
 row.end='50';
 assert.ok(!app.commentaryReview().invalid);await app.confirmCommentaryEditor();
 assert.deepStrictEqual(windows(),[[49.74,50,[3188]]]);
""")


@needs_node
def test_broadcast_anchor_and_actual_kill_round_remain_distinct():
    run_node(COMMENTARY + r"""
 app.pickReelRounds(grid(),'none');click(1);
 app.toggleWeapon('ak47');
 app.post=async(url,body)=>{
   if(url==='/api/commentary/windows')return {windows:[{index:0,seconds:8,ticks:[650]}]};
   sent=body;return {state:'idle',queue:{paused:false}};
 };
 const row=edit();app.setCommentaryClock(row,true);row.broadcastStart='100';row.broadcastEnd='150';
 await app.matchCommentaryWindows();await app.confirmCommentaryEditor();
 assert.strictEqual(sent.items[0].round,1,'keep the sync anchor in the queue');
 assert.strictEqual(grid().rounds[0].k,0,'the anchor has no kill in this clip');
 assert.ok(grid().rounds[0].on && grid().rounds[1].matched);
 assert.strictEqual(grid().rounds[1].k,1);
 assert.strictEqual(app.reelTotals[0].kills,1);
 assert.deepStrictEqual(list(app.itemEvents(app.reel.items[0]).map(e=>e.round)),[2]);
 assert.match(app.commentaryRoundSummary(),/定位.*1.*击杀.*2/);
 assert.strictEqual(edit().round,1);app.closeCommentaryEditor();
 app.removeReelItem(0);
 assert.deepStrictEqual(rounds(),[]);assert.deepStrictEqual(list(app.commentarySegments()),[]);
""")


@needs_node
def test_broadcast_requires_explicit_matching_and_ignores_stale_responses():
    run_node(COMMENTARY + r"""
 app.toggleWeapon('ak47');
 let requests=[], resolve;
 app.post=async(url,body)=>{
   requests.push([url,list(body)]);
   if(url==='/api/commentary/windows')return new Promise(done=>resolve=done);
   sent=body;return {state:'idle',queue:{paused:false}};
 };
 let row=edit();app.setCommentaryClock(row,true);row.broadcastStart='100';row.broadcastEnd='150';
 assert.ok(app.commentaryReview().invalid && /匹配/.test(app.commentaryReview().text));
 assert.strictEqual(requests.length,0);
 let task=app.matchCommentaryWindows();
 assert.strictEqual(requests[0][0],'/api/commentary/windows');
 assert.deepStrictEqual(requests[0][1].items[0].weapons,['ak47']);
 row.broadcastEnd='160';
 resolve({windows:[{index:0,seconds:4,ticks:[100]}]});await task;
 assert.ok(app.commentaryReview().invalid,'the old range no longer matches');
 task=app.matchCommentaryWindows();resolve({windows:[]});await task;
 assert.ok(app.commentaryReview().invalid && /没有符合/.test(app.commentaryReview().text));
 task=app.matchCommentaryWindows();
 resolve({windows:[{index:0,seconds:2,ticks:[100]},{index:0,seconds:6.5,ticks:[300,650]}]});await task;
 assert.ok(!app.commentaryReview().invalid);
 await app.confirmCommentaryEditor();
 assert.deepStrictEqual(list(app.reelEstimate),{seconds:8.5,segments:2});
 assert.deepStrictEqual(list(sent.items),requests.at(-2)[1].items);
 assert.strictEqual(app.reelTotals[0].kills,3);
 app.toggleTrait('air');
 assert.strictEqual(app.reelEstimate.seconds,null);
 assert.ok(app.reel.items.every(c=>c.pending));
 row=edit();
 task=app.matchCommentaryWindows();app.closeCommentaryEditor();
 resolve({windows:[{index:0,seconds:2,ticks:[100]}]});await task;
 assert.strictEqual(app.reelEstimate.seconds,null);
 assert.strictEqual(requests.filter(r=>r[0]==='/api/queue/add-reel').length,1);
""")


@pytest.mark.skipif(cdp.find_browser() is None, reason='Chromium required')
def test_browser_kill_marks_commentary_matching_and_queue_payload(workspace_site):
    url, state = workspace_site
    with cdp.Browser(size=(1264, 810)) as browser:
        page = browser.page()
        try:
            page.call('Page.enable')
            page.call('Page.addScriptToEvaluateOnNewDocument', source="""
              window.uiErrors=[];window.addEventListener('error',e=>uiErrors.push(e.message));
              window.q=s=>document.querySelector(s);
            """)
            page.call('Page.navigate', url=url)
            assert page.wait_for("document.querySelectorAll('.demo-card').length===5", 15)
            page.evaluate("window.app=Alpine.$data(document.body);app.pickDemo('C:/Demos/match-0.dem')", await_promise=True)
            page.evaluate("app.player=app.demo.teams[0].players[0];app.openReel(true,'kill_events')")
            assert page.wait_for("q('[data-weapon=ak47]')?.checkVisibility()", 5)
            page.evaluate("q('[data-weapon=ak47]').click()")
            assert page.wait_for("""q('.reel-grid .round .kills').querySelectorAll('i').length===1 &&
              q('.reel-totals').textContent.includes('1') && q('.reel .weapon-details').textContent.includes('AK-47') &&
              !q('.reel .weapon-details').textContent.includes('M4A4') && app.reelEstimate.seconds===14""", 5)
            page.evaluate("""app.openReel(true,'commentary');app.commentarySource.commentaryPath='test.mp4';
              window.realPost=app.post.bind(app);window.matches=0;
              app.post=async(url,body)=>{
                if(url!=='/api/commentary/windows')return realPost(url,body);
                matches++;return {windows:[{index:0,seconds:3.5,ticks:[100]}]};
              }""")
            assert page.wait_for("q('.reel-commentary')?.checkVisibility() && app.allWeaponsSelected", 5)
            page.evaluate("q('.reel-grid .round').click();q('[data-weapon=ak47]').click()")
            assert page.wait_for("""q('.trait-filter').checkVisibility() && app.reel.items.length===1 &&
              app.reelEstimate.seconds===13 && q('.reel .weapon-details').checkVisibility()""", 4)
            page.evaluate("q('.reel .toolbar .btn.primary').click()")
            assert page.wait_for("q('.cc-editor').open", 5)
            page.evaluate("""const row=app.commentaryEditor.rows[0];app.setCommentaryClock(row,true);
              row.broadcastStart='0:10';row.broadcastEnd='0:20'""")
            assert page.wait_for("q('.cc-match').checkVisibility() && !q('.cc-match').disabled && q('.cc-confirm').disabled && matches===0", 5)
            page.evaluate("q('.cc-match').click()")
            assert page.wait_for("!q('.cc-confirm').disabled && matches===1 && q('.cc-estimate').textContent.includes('1 杀')", 4), \
                page.evaluate("JSON.stringify([matches,app.commentaryReview(),app.commentaryEditor.matchError,uiErrors])")
            page.evaluate("q('.cc-confirm').click()")
            assert page.wait_for("app.showRun", 5)
            item, = state['submitted'][-1]['items']
            assert (item['weapons'], item['commentary_start'], item['commentary_end']) == (['ak47'], 10, 20)
            page.evaluate("app.showRun=false;app.openReel(false,'kill_events');app.lang='en'")
            assert page.wait_for("q('.weapon-filter').textContent.includes('only matching kills') && app.reelEstimate.seconds===14", 4)
            assert page.evaluate("uiErrors") == []
        finally:
            page.close()
