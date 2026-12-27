"""Test one video with individual lineups, synchronized throws and the entry POV."""
import shutil
import subprocess
from pathlib import Path

import pytest

from povforge import cdp
from test_workspace_browser import workspace_site


@pytest.mark.skipif(not shutil.which('node'), reason='Node required')
def test_execute_repeated_throws_durations_and_keyboard_gate():
    script = r"""
const fs = require('fs'), vm = require('vm'), assert = require('assert'), path = require('path');
let factory;
vm.runInNewContext(['text.js','utility.js','execute.js','app.js'].map(f=>fs.readFileSync(path.join(process.argv[2],f),'utf8')).join(';'), {
  document:{addEventListener:(_,fn)=>fn()}, Alpine:{data:(_,fn)=>factory=fn}
});
async function test() {
  const app=factory(), submitted=[];
  app.lang='en'; app.executeOpen=true; app.libraryOpen=false; app.scrollContentTop=()=>{};
  app.prefs={folders_set:true,keyboard:true,reel_keyboard:false,utility_keyboard:false};
  app.setup={placeholder:true}; app.demos=[{path:'one.dem'}];
  const rows=['a','b','c','a'].map((player,i)=>({id:'t'+i,steamid:player,player,kind:'flash',tick:110+i*10}));
  const plan={id:'group',site:'A',round:1,entry:'d',throw_ids:rows.map(r=>r.id),start_tick:100,split_tick:150,
    entry_tick:150,tutorial_seconds:20,players:[{steamid:'d',player:'D',end_tick:180},{steamid:'a',player:'A',end_tick:200},
      {steamid:'b',player:'B',end_tick:190}]};
  app.post=async (url,body)=>{
    if(url==='/api/execute/analyze') return {map:'de_ancient',revision:'r1',tickrate:10,throws:[...rows].reverse(),executes:[plan]};
    if(url==='/api/prefs') return {...body};
    if(url==='/api/preflight') { assert.strictEqual(body.mode,'execute'); return {ok:true}; }
    assert.strictEqual(url,'/api/queue/add-execute'); submitted.push({...body});return {...app.job,queue:app.queue};
  };
  await app.pickUtility('one.dem','execute');
  app.selectExecute(app.visibleExecutes()[0]);
  assert.strictEqual(app.executeCounts(app.execute.selected),'3 players · 4 throws');
  assert.deepStrictEqual(Array.from(app.execute.selected.throws,r=>r.id),plan.throw_ids);
  assert.deepStrictEqual(Array.from(app.executePanels(),p=>p.kinds.length),[2,1,1,0]);
  assert.deepStrictEqual({...app.executeTimes()}, {tutorial:20,split:5,push:3,total:28});
  assert.match(app.executeLayoutHelp(),/fourth panel/);
  app.execute.entry='b';
  assert.deepStrictEqual(Array.from(app.executePanels(),p=>p.steamid),['b','a','c']);
  assert.match(app.executeLayoutHelp(),/large left panel/);
  app.execute.entry='a';
  assert.strictEqual(app.executePanels().length,3);
  assert.strictEqual(app.executeTimes().total,30);
  app.reviewExecute(true);
  const cancelled=app.startExecute();
  assert.strictEqual(app.keyEditor.setting,'execute_keyboard');
  assert.strictEqual(app.keyEditor.keys.WALK,'SHIFT');
  app.closeKeyEditor(); await cancelled;
  assert.ok(app.execute.review && !submitted.length);
  const waiting=app.startExecute();
  app.keyEditor.keys.WALK='ALT';
  await app.saveKeys('execute_keyboard',true); await waiting;
  assert.deepStrictEqual(submitted,[{path:'one.dem',revision:'r1',id:'group',entry:'a',title:'Ancient · Round 1 · Site A · Team executes'}]);
  assert.ok(app.prefs.execute_keyboard && !app.prefs.reel_keyboard && !app.prefs.utility_keyboard && app.prefs.keyboard);
  app.prefs.execute_keyboard=false;app.prefs.key_bindings={};
  assert.strictEqual(await app.checkRecording(app.executeTask()),true);
  assert.strictEqual(app.keyEditor,null);
  app.reviewExecute(true);
  let release;
  app.checkRecording=()=>new Promise(resolve=>release=resolve);
  const stale=app.startExecute();
  app.execute.entry='d';release(true);await stale;
  assert.strictEqual(submitted.length,1,'entry changed during preflight');
  app.reviewExecute(false);
  const previews=[];
  app.post=(url,body)=>{
    assert.strictEqual(url,'/api/execute/preview');
    return new Promise((resolve,reject)=>previews.push({resolve,reject,body}));
  };
  const first=app.toggleExecute(['t1'],false);
  assert.ok(!app.executeReady());
  app.reviewExecute(true);
  assert.ok(!app.execute.review);
  const second=app.toggleExecute(['t2'],false);
  await second;
  assert.ok(!app.executeReady() && previews.length===1,'only one thrower left');
  const third=app.toggleExecute(['t1'],true);
  const chosen=['t0','t1','t3'];
  previews[1].resolve({plan:{...plan,entry:'b',players:plan.players.slice(1),throw_ids:chosen,order:'teach',landing:false},
    throws:rows.filter(r=>chosen.includes(r.id))});
  await third;
  previews[0].reject(Error('obsolete'));
  await first;
  assert.ok(app.executeReady() && app.execute.entry==='b' && app.execute.entryChanged && !app.execute.previewError);
  assert.deepStrictEqual(Array.from(app.execute.selected.throw_ids),chosen);
  app.reviewExecute(true);
  const edited=app.startExecute();
  app.execute.names.t0='new'; release(true); await edited;
  assert.strictEqual(submitted.length,1,'label changed during preflight');
  app.reviewExecute(false);
  const obsolete=app.previewExecute();
  app.selectExecute(null);app.selectExecute(app.visibleExecutes()[0]);
  previews[2].resolve({plan:{...plan,throw_ids:chosen},throws:rows});
  await obsolete;
  assert.strictEqual(app.execute.selected.throws.length,4,'returning to the same group starts a fresh edit');
  // Restoring a player cannot keep a stale snapshot after editing individual throws.
  app.previewExecute=()=>{};
  app.execute.ids=['t0','t1','t2'];
  const player=app.executePeople().find(p=>p.steamid==='a');
  app.toggleExecutePlayer(player);app.toggleExecutePlayer(player);
  app.toggleExecute(['t3'],true);app.toggleExecute(['t0'],false);app.toggleExecute(['t3'],false);
  app.toggleExecutePlayer(player);
  assert.deepStrictEqual(Array.from(app.execute.ids),['t1','t2','t3']);
  app.execute.order='quick';
  assert.match(app.executeTitle(), /Quick cut$/);
  app.execute.order='watch';app.execute.landing=true;
  assert.match(app.executeTitle(), /Action first · Landing shots$/);

}
test().then(()=>console.log('ok')).catch(e=>{console.error(e);process.exitCode=1});
"""
    static = Path(__file__).resolve().parents[1] / 'povforge/gui/static'
    result = subprocess.run(['node', '-', str(static)], input=script, encoding='utf-8', timeout=15,
                            capture_output=True)
    assert result.returncode == 0 and result.stdout.strip() == 'ok', result.stderr


@pytest.mark.skipif(cdp.find_browser() is None, reason='Chromium required')
def test_executes_are_independent_single_selections_with_entry_review(workspace_site):
    url, state = workspace_site
    state['prefs'].update(reel_keyboard=True, keyboard=True, utility_keyboard=False, player_look=False)
    with cdp.Browser(size=(1420, 920)) as browser:
        page = browser.page()
        try:
            page.call('Page.enable')
            page.call('Page.addScriptToEvaluateOnNewDocument',
                      source="window.errors=[];window.addEventListener('error',e=>errors.push(e.message))")
            page.call('Page.navigate', url=url)
            assert page.wait_for("""window.Alpine && Alpine.$data(document.body).booted &&
                !document.querySelector('.launch') && !Alpine.$data(document.body).libraryRefreshing &&
                document.querySelectorAll('.demo-card').length===5 && document.querySelector('button[data-mode=execute]')""", 30)
            page.evaluate("""
              window.app=Alpine.$data(document.body);window.q=s=>document.querySelector(s);
              window.choices=()=>[...document.querySelectorAll('.execute-choice')];
              window.choose=(s,v)=>{q(s).value=v;q(s).dispatchEvent(new Event('change',{bubbles:true}))};
              window.submissions=[]; window.blocked=true;
              const post=app.post.bind(app), base={start_tick:100,split_tick:155,entry_tick:146,flash_tick:150,
                anchor_tick:150,end_tick:220,entry:'3',team:'T',throw_ids:['s','f'],round:6,site:'A',tutorial_seconds:24.5,
                players:[{steamid:'3',player:'Carol',end_tick:220},{steamid:'4',player:'Dan',end_tick:195},
                         {steamid:'1',player:'Alice',end_tick:200},{steamid:'2',player:'Bob',end_tick:190}]};
              const data={map:'de_ancient',tickrate:10,revision:'revision',throws:[
                {id:'f',tick:130,kind:'flash',steamid:'2',player:'Bob',round:6,time:3,location:'A包点',
                  instruction:'双键 · 跳投',instruction_en:'LMB + RMB · jump throw'},
                {id:'s',tick:110,kind:'smoke',steamid:'1',player:'Alice',round:6,time:1,location:'匪口',
                  utility_name:'匪口烟',utility_name_en:'Elbow smoke',instruction:'左键 · W 走一步投掷',
                  instruction_en:'LMB · W one-step throw',motion:{known:true,actions:['FORWARD']}},
                {id:'m',tick:137,kind:'fire',steamid:'1',player:'Alice',round:6,time:3.7,location:'A包点',
                  utility_name:'A包点燃烧弹',utility_name_en:'A site incendiary',origin:[100,200,300]},
                {id:'h',tick:152,kind:'he',steamid:'5',player:'Eve',round:6,time:5.2,target:[11,22,33]},
                {id:'d',tick:108,kind:'decoy',steamid:'5',player:'Not included',round:6,time:.8}
              ], executes:[{...base,id:'first',throw_ids:['s','f','m','h']},{...base,id:'second',entry_tick:150,split_tick:150},
                {...base,id:'third',site:'B',round:7,throw_ids:['s','h'],flash_tick:null,entry_tick:155,anchor_tick:155},
                {...base,id:'ignored',throw_ids:['s','d']}]};
              app.post=async (url,body)=>{
                if(url==='/api/utility/analyze') return {...data,revision:'independent'};
                if(url==='/api/execute/analyze') return body.path===app.demos[0].path?{...data,executes:[]}:data;
                if(url==='/api/queue/add-execute') {submissions.push(body); return {...app.job,queue:app.queue}};
                if(url==='/api/preflight'){window.check=body;return {ok:!blocked, checks:[]}};
                return post(url,body);
              };
              q('button[data-mode=utility]').click();
            """)
            assert page.wait_for("q('#utility-demo:enabled')?.options.length===6", 5)
            page.evaluate("choose('#utility-demo',app.demos[3].path)")
            assert page.wait_for("q('.utility-row')", 3)
            page.evaluate("q('.utility-row input').click(); q('button[data-mode=execute]').click()")
            assert page.wait_for("q('#execute-demo:enabled')?.options.length===6 && !q('.utility-row')", 5)
            page.evaluate("choose('#execute-demo',app.demos[0].path)")
            assert page.wait_for("q('.execute').innerText.includes('没有可录制的爆弹配合')", 3)
            page.evaluate("choose('#execute-demo',app.demos[3].path)")
            assert page.wait_for("choices().length===3", 4), page.evaluate("[errors,app.execute.error]")
            assert page.evaluate("!q('.execute .key-option') && !q('.execute-preview')")
            assert '3 人 · 4 投' in page.evaluate("choices()[0].innerText")
            page.evaluate("q('[data-site=B]').click()")
            assert page.wait_for("choices().length===1", 3)
            page.evaluate("choices()[0].click()")
            assert page.wait_for("q('.execute-cut')?.innerText.includes('最后一件道具生效')", 3)
            assert '闪爆' not in page.evaluate("q('.execute-preview').innerText")
            page.evaluate("q('[data-site=A]').click(); choose('#execute-round','7')")
            assert page.wait_for("!choices().length && !q('.execute-preview')", 3)
            page.evaluate("choose('#execute-round','6')")
            assert page.wait_for("choices().length===2 && !q('.execute-preview')", 3)
            page.evaluate("choices()[1].click()")
            assert page.wait_for("app.execute.selected?.id==='second' && q('#execute-entry')?.value==='3'", 3)
            assert '回看' not in page.evaluate("q('.execute-preview').innerText")
            assert page.evaluate("""q('.execute-preview').innerText.includes('左右分屏') &&
                document.querySelectorAll('.execute-panels li').length===2""")
            page.evaluate("choices()[0].click()")
            assert page.wait_for("app.execute.selected.id==='first' && q('.execute-entry').innerText.includes('0.4 秒')", 3)
            assert page.evaluate("choices().map(b=>b.querySelector('.tick svg').checkVisibility({visibilityProperty:true}))") == [True, False]
            text = page.evaluate("q('.execute-preview').innerText")
            assert text.index('Alice') < text.index('Bob')
            assert all(s in text for s in ['遗迹匪口烟', '遗迹A包点闪', '+1.00 s', '+3.00 s', '+5.00 s', '+5.50 s', '+4.60 s'])
            assert all(s in text for s in ['遗迹A包点燃烧弹', '左键 · W 走一步投掷', '双键 · 跳投', '定格 3 秒',
                                           '游戏原声', '不加配乐', '第四格同步显示突破手', '放大窗同步显示瞄点'])
            assert '(100, 200, 300)' not in text and '(11, 22, 33)' not in text
            assert page.evaluate("[...document.querySelectorAll('.execute-timeline li > b')].map(b=>b.innerText)") == [
                'Alice', 'Bob', 'Alice', 'Eve']
            assert page.evaluate("[...document.querySelectorAll('.execute-panels b')].map(b=>b.innerText)") == [
                'Alice', 'Bob', 'Eve', 'Carol']
            assert page.evaluate("q('.execute-panels li').innerText.includes('烟 → 火')")
            page.evaluate("choose('#execute-entry','1')")
            assert page.wait_for("""document.querySelectorAll('.execute-panels li').length===3 &&
                q('.execute-layout-help').innerText.includes('一大两小')""", 3)
            assert '第四格' not in page.evaluate("q('.execute-preview').innerText")
            page.evaluate("choose('#execute-entry','2')")
            assert page.wait_for("q('.execute-panels b').innerText==='Bob'", 3)
            assert page.evaluate("[...document.querySelectorAll('.execute-panels b')].map(b=>b.innerText)") == [
                'Bob', 'Alice', 'Eve']
            assert page.evaluate("""(()=>{
                const [left,top,bottom]=[...document.querySelectorAll('.execute-panels li')].map(el=>el.getBoundingClientRect());
                return left.right<=top.left && top.left===bottom.left && top.bottom<=bottom.top &&
                  left.top===top.top && left.bottom===bottom.bottom && Math.abs(left.width-top.width)<1 &&
                  Math.abs(top.height-bottom.height)<1;
            })()""")
            page.evaluate("choose('#execute-entry','4')")
            assert page.wait_for("""app.execute.entry==='4' && q('.utility-bar').innerText.includes('34.9 秒')
                && q('.execute-layout-help').innerText.includes('第四格') &&
                q('.execute-panels li:last-child b')?.innerText==='Dan'""", 3)
            assert page.evaluate("app.destinationPlayers.map(p=>p.name)") == ['Alice', 'Bob', 'Eve', 'Dan']
            page.evaluate("q('.utility-review').click()")
            assert page.wait_for("q('#execute-entry').disabled && q('.utility-record').checkVisibility() && q('#opt-execute-keyboard')?.checked", 5)
            assert page.evaluate("[...document.querySelectorAll('.execute-stages h3 small')].map(el=>el.innerText)") == [
                '约 24.5 秒', '约 5.5 秒', '约 4.9 秒']
            page.evaluate("""q('.utility-title input').value='A hit';
              q('.utility-title input').dispatchEvent(new Event('input',{bubbles:true}));
              q('.utility-record').click()""")
            assert page.wait_for("q('.key-sheet').open && app.keyEditor.setting==='execute_keyboard'", 4)
            assert page.evaluate("document.querySelectorAll('.key-fields select').length===7 && q('[data-action=WALK]').value==='SHIFT'")
            page.evaluate("q('.key-cancel').click()")
            assert page.wait_for("!app.execute.submitting && !app.keyEditor && !window.check && !submissions.length", 4)
            assert 'execute_keyboard' not in state['prefs'] and 'key_bindings' not in state['prefs']
            page.evaluate("q('.utility-record').click()")
            assert page.wait_for("q('.key-sheet').open", 4)
            page.evaluate("choose('[data-action=WALK]','ALT');choose('[data-action=FORWARD]','X');q('.key-confirm').click()")
            assert page.wait_for("app.recordChecks?.ok===false && !app.execute.submitting", 3)
            assert page.evaluate("check.kind==='reel' && check.mode==='execute' && check.items.length===4 && !submissions.length && !app.keyEditor")
            assert page.evaluate("q('.execute .key-option').innerText.includes('静步 Alt') && q('.execute .utility-instruction').innerText.includes('X 走一步投掷')")
            page.evaluate("q('#opt-execute-keyboard').click()")
            assert page.wait_for("!app.keySaving && !q('#opt-execute-keyboard').checked", 4)
            assert state['prefs']['keyboard'] and state['prefs']['reel_keyboard']
            assert not state['prefs']['execute_keyboard'] and not state['prefs']['utility_keyboard']
            page.evaluate("q('#opt-execute-keyboard').click()")
            assert page.wait_for("q('.key-sheet').open && q('[data-action=WALK]').value==='ALT'", 4)
            page.evaluate("q('.key-confirm').click()")
            assert page.wait_for("!app.keySaving && q('#opt-execute-keyboard').checked", 4)
            page.evaluate("window.blocked=false; q('.utility-record').click(); q('.utility-record').click()")
            assert page.wait_for("submissions.length===1 && !app.execute.submitting", 4)
            assert page.evaluate("submissions[0]") == {'path': 'C:/Demos/match-3.dem', 'id': 'first',
                                                      'revision': 'revision', 'entry': '4', 'title': 'A hit'}
            assert state['prefs']['execute_keyboard'] and state['prefs']['key_bindings']['WALK'] == 'ALT'
            assert state['prefs']['reel_keyboard'] and not state['prefs']['utility_keyboard']
            page.evaluate("app.lang='en';app.prefs.appearance='dark';app.applyTheme()")
            page.call('Emulation.setDeviceMetricsOverride', width=390, height=844, deviceScaleFactor=1, mobile=False)
            assert page.wait_for("q('.execute-preview').innerText.includes('Full-screen entry POV')", 3)
            text = page.evaluate("q('.execute-preview').innerText")
            assert all(s in text for s in ['Full-screen throw guide', 'Synchronized split screen', 'A site incendiary',
                                           'LMB · X one-step throw', 'no added music', '3 seconds', 'fourth panel'])
            page.evaluate("q('.utility-review').click()")
            assert page.wait_for("q('#opt-execute-keyboard')?.checked && q('.execute .key-option').innerText.includes('Walk Alt')", 4)
            assert page.evaluate("q('.content').scrollWidth<=q('.content').clientWidth")
            assert page.evaluate("""[...document.querySelectorAll('.execute-stages, .execute-timeline li, .execute-panels li, .execute .key-option')]
                .every(el=>el.scrollWidth<=el.clientWidth+1)""")
            page.evaluate("""app.execute.selected={...app.execute.selected,
              throwers:['A','B','C','D','E'].map(n=>({steamid:n,name:n,kinds:['smoke']}))}""")
            assert page.wait_for("document.querySelectorAll('.execute-panels li').length===5", 3)
            assert page.evaluate("""(()=>{
              const [a,b,c,d,e]=[...document.querySelectorAll('.execute-panels li')].map(el=>el.getBoundingClientRect());
              return a.top===b.top && a.bottom<c.top && c.top===d.top && d.top===e.top &&
                a.left===c.left && b.right===e.right && Math.abs(a.width-b.width)<1 &&
                Math.abs(a.height/c.height-1.5)<.03 && Math.abs(c.width-e.width)<1;
            })()""")
            page.evaluate("q('button[data-mode=utility]').click()")
            assert page.wait_for("q('.utility-row input')?.checked && app.utility.revision==='independent'", 3)
            assert page.evaluate("errors") == []
        finally:
            page.close()


@pytest.mark.skipif(cdp.find_browser() is None, reason='Chromium required')
def test_execute_editor_modes_candidates_and_preview(workspace_site):
    url, state = workspace_site
    state['prefs'].update(execute_keyboard=False)
    with cdp.Browser(size=(1250, 940)) as browser:
        page = browser.page()
        try:
            page.call('Page.enable')
            page.call('Page.navigate', url=url)
            assert page.wait_for("window.Alpine && Alpine.$data(document.body).booted && "
                                 "document.querySelectorAll('.demo-card').length===5", 30)
            page.evaluate("""
              window.app=Alpine.$data(document.body); window.q=s=>document.querySelector(s);
              window.errors=[];window.addEventListener('error',e=>errors.push(e.message));
              window.stages=()=>[...document.querySelectorAll('[data-stage]')].map(el=>el.dataset.stage).join(',');
              window.ready=()=>!q('.utility-review').disabled;
              window.rename=value=>{
                const input=q('[data-throw=s] .text-input'); input.value=value;
                input.dispatchEvent(new Event('input',{bubbles:true}));
              };
              const post=app.post.bind(app), rows=[
                {id:'s',player:'Alice',steamid:'a',kind:'smoke',tick:110,utility_name:'匪口烟'},
                {id:'f',player:'Bob',steamid:'b',kind:'flash',tick:110},
                {id:'h',player:'Carol',steamid:'c',kind:'he',tick:112},
                {id:'m',player:'Alice',steamid:'a',kind:'fire',tick:125}];
              const base={id:'one',round:6,site:'A',entry:'c',start_tick:100,split_tick:150,entry_tick:150,
                flash_tick:150,throw_ids:['s','f','m'],candidate_ids:['s','f','h','m'],tutorial_seconds:12,
                players:[{steamid:'c',player:'Carol',end_tick:210},{steamid:'b',player:'Bob',end_tick:190}]};
              window.submissions=[];window.failPreview=false;
              app.post=async (url,body)=>{
                if(url==='/api/execute/analyze')return {revision:'r6',map:'de_ancient',tickrate:10,throws:rows,executes:[base]};
                if(url==='/api/execute/preview'){
                  if(failPreview)throw Error('Invalid cut');
                  window.lastPreview=body;
                  const {ids,landing,names,order}=body.edit;
                  const selected=rows.filter(r=>ids.includes(r.id)).map(r=>({...r,utility_name:names[r.id] || r.utility_name}));
                  return {plan:{...base,throw_ids:ids,order,entry:body.entry,landing,
                    tutorial_seconds:order==='quick'?0:4*ids.length,landing_seconds:landing?ids.length:0,
                    landings:landing?ids.map(throw_id=>({throw_id})):[]},throws:selected};
                }
                if(url==='/api/queue/add-execute'){submissions.push(body);return {...app.job,queue:app.queue}}
                return post(url,body);
              };
              q('button[data-mode=execute]').click();
            """)
            assert page.wait_for("q('#execute-demo:enabled')", 5)
            page.evaluate("app.pickUtility(app.demos[0].path,'execute')")
            assert page.wait_for("q('.execute-choice')", 5)
            page.evaluate("q('.execute-choice').click()")
            assert page.wait_for("stages()==='tutorial,split,push' && !q('.execute-landing input').checked", 4)
            page.evaluate("q('[data-order=watch]').click();q('.execute-landing input').click()")
            assert page.wait_for("ready() && stages()==='split,push,tutorial' && app.executeTimes().total===26", 4)
            assert page.wait_for("q('[data-stage=tutorial]').innerText.includes('3/3')", 3), page.evaluate('errors')
            page.evaluate("q('[data-order=quick]').click()")
            assert page.wait_for("ready() && stages()==='split,push' && app.executeTimes().total===11 && "
                                 "q('.execute-landing input:disabled') && !lastPreview.edit.landing", 4)
            page.evaluate("q('.execute-editor summary').click();q('[data-thrower=a]').click()")
            assert page.wait_for("!ready() && app.execute.ids.join(',')==='f'", 4)
            page.evaluate("q('[data-thrower=a]').click();q('[data-throw=h] input').click()")
            assert page.wait_for("ready() && q('.execute-cues').innerText.includes('几乎同时')", 4)
            assert '同时出手' in page.evaluate("q('.execute-cues').innerText")
            assert page.evaluate("document.querySelectorAll('.execute-panels li').length") == 3
            page.evaluate("failPreview=true;q('[data-throw=m] input').click()")
            assert page.wait_for("!ready() && q('.execute-options').innerText.includes('Invalid cut')", 4)
            page.evaluate("failPreview=false;q('.execute-options .utility-message button').click()")
            assert page.wait_for("ready() && lastPreview.edit.ids.join(',')==='s,f,h'", 4)
            page.evaluate("q('[data-thrower=a]').click();q('[data-thrower=a]').click()")
            assert page.wait_for("ready() && lastPreview.edit.ids.join(',')==='s,f,h'", 4)
            page.evaluate("rename(' <b>甜甜圈</b> ')")
            assert page.wait_for("ready() && q('.execute-cues').innerText.includes('<b>甜甜圈</b>')", 4)
            page.evaluate("q('[data-throw=s] button').click()")
            assert page.wait_for("ready() && !lastPreview.edit.names.s && q('.execute-cues').innerText.includes('遗迹匪口烟')", 4)
            page.evaluate("rename('甜甜圈'); app.lang='en'")
            page.call('Emulation.setDeviceMetricsOverride', width=390, height=844, deviceScaleFactor=1, mobile=False)
            assert page.wait_for("ready() && lastPreview.edit.names.s==='甜甜圈' && "
                                 "q('.execute-cues').innerText.includes('Nearly together')", 4)
            assert page.evaluate("""[...document.querySelectorAll('.execute-options, .execute-candidate, .execute-cues li, .content')]
                .every(el=>el.scrollWidth<=el.clientWidth+1)""")
            page.evaluate("q('#execute-entry').value='b';q('#execute-entry').dispatchEvent(new Event('change',{bubbles:true}))")
            assert page.wait_for("ready() && lastPreview.entry==='b' && app.executeTimes().total===9", 4)
            page.evaluate("q('.utility-review').click()")
            assert page.wait_for("q('.utility-record').checkVisibility() && !q('.execute-editor').checkVisibility()", 4)
            page.evaluate("q('.utility-record').click()")
            assert page.wait_for("submissions.length===1", 5), page.evaluate("[app.execute.submitError,errors]")
            assert page.evaluate("submissions[0].edit") == {
                'order': 'quick', 'landing': False, 'ids': ['s', 'f', 'h'], 'names': {'s': '甜甜圈'}}
            assert page.evaluate("submissions[0].entry==='b' && submissions[0].revision==='r6'")
            assert page.evaluate('errors') == []
        finally:
            page.close()
