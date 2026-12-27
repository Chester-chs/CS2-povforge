"""Exercise the utility workflow without reading real demos or starting the game."""
import shutil
import subprocess
from pathlib import Path

import pytest

from povforge import cdp
from test_workspace_browser import workspace_site


@pytest.mark.skipif(not shutil.which('node'), reason='Node required')
def test_change_match_ignores_old_analysis_and_preflight():
    script = r"""
const fs = require('fs'), vm = require('vm'), assert = require('assert'), path = require('path');
let factory;
vm.runInNewContext(['text.js','utility.js','app.js'].map(f=>fs.readFileSync(path.join(process.argv[2],f),'utf8')).join(';'), {
  document:{addEventListener:(_,fn)=>fn()}, Alpine:{data:(_,fn)=>factory=fn}
});
async function test() {
  const app=factory(), reads=[];
  app.prefs.key_bindings={FORWARD:'A', LEFT:'W', BACK:'S', RIGHT:'D', JUMP:'SPACE', DUCK:'CTRL'};
  assert.deepStrictEqual([...app.keyActions.slice(0,4)], ['FORWARD','LEFT','BACK','RIGHT']);
  assert.match(app.keyLabels, /静步 Shift/, 'upgrade the current six-key preference');
  const technique=(instruction,...actions)=>app.utilityInstruction({instruction,motion:{known:true,actions}});
  assert.strictEqual(technique('左键 · W 走一步投掷','FORWARD'),'左键 · A 走一步投掷');
  assert.strictEqual(technique('双键 · A 左跳投','LEFT','JUMP'),'双键 · W 左跳投');
  assert.strictEqual(technique('右键 · 蹲跳投','DUCK','JUMP'),'右键 · 蹲跳投');
  app.prefs.key_bindings = {...app.prefs.key_bindings,WALK:'ALT'};
  assert.match(app.keyLabels, /静步 Alt/);
  assert.strictEqual(technique('左键 · W 走一步投掷','FORWARD','WALK'),'左键 · A 走一步投掷');
  assert.strictEqual(app.utilityInstruction({motion:{known:false},instruction:'右键 · 动作未确认'}),'右键 · 动作未确认');
  app.utilityOpen=true; app.libraryOpen=false;
  app.demos=[{path:'a'},{path:'b'}]; app.prefs={folders_set:true}; app.setup={placeholder:true};
  app.post=(url,body)=>new Promise((resolve,reject)=>reads.push({url,body,resolve,reject}));
  const old=app.pickUtility('a'), failed=app.pickUtility('b'), current=app.pickUtility('a');
  const data={map:'de_ancient',revision:'new',throws:['x','y'].map(id=>({id,kind:'smoke',round:1,steamid:'p',player:'Test'}))};
  reads[2].resolve(data); await current;
  reads[0].resolve({...data,revision:'old'}); await old;
  reads[1].reject(Error('stale error')); await failed;
  assert.strictEqual(app.utility.revision,'new'); assert.ok(!app.utility.loading && !app.utility.error);
  app.selectUtilityResults();
  await app.startUtility(); assert.strictEqual(reads.length,3,'needs review');
  app.selectOnlyUtility('x');
  app.utility.review=true;
  let finish; app.checkRecording=()=>new Promise(resolve=>finish=resolve);
  const post=app.post, queued=[];
  app.post=async (url,body)=>{queued.push(body);return {queue:{paused:false}}};
  const changed=app.startUtility();
  app.utility.chosen.clear(); app.utility.chosen.add('y'); finish(true); await changed;
  assert.deepStrictEqual(queued,[],'same player and count, but a different throw during preflight');
  assert.ok(!app.utility.submitting && app.utility.review);
  app.post=post;
  const pending=app.startUtility();
  await app.startUtility();
  const next=app.pickUtility('b'); finish(true); await pending;
  assert.strictEqual(reads.length,4); assert.strictEqual(reads[3].url,'/api/utility/analyze');
  assert.ok(!app.utility.review && !app.utility.chosen.size && !app.utility.rows.length);
  reads[3].reject(Error('unreadable')); await next;
  assert.strictEqual(app.utility.error,'unreadable'); assert.ok(!app.utility.loading);
  app.setDemoRows([{path:'a'}]); assert.strictEqual(app.utility.path,'');
}
test().catch(e=>{console.error(e);process.exitCode=1});
"""
    static = Path(__file__).resolve().parents[1] / 'povforge/gui/static'
    result = subprocess.run(['node', '-', str(static)], input=script, encoding='utf-8', timeout=15,
                            capture_output=True)
    assert result.returncode == 0, result.stderr


@pytest.mark.skipif(cdp.find_browser() is None, reason='Chromium required')
def test_review_filtered_throws_and_record_with_default_utility_keyboard(workspace_site):
    url, state = workspace_site
    # Older preferences have no utility switch. The ordinary reel switch must stay off.
    state['prefs'].update(reel_keyboard=False, player_look=False)
    with cdp.Browser(size=(1264, 812)) as browser:
        page = browser.page()
        try:
            page.call('Page.enable')
            page.call('Page.addScriptToEvaluateOnNewDocument',
                      source="window.errors=[];window.addEventListener('error',e=>errors.push(e.message))")
            page.call('Page.navigate', url=url)
            assert page.wait_for("window.Alpine && document.querySelectorAll('.demo-card').length===5", 30)
            page.evaluate("""
              window.app=Alpine.$data(document.body); window.q=s=>document.querySelector(s);
              window.rows=()=>[...document.querySelectorAll('.utility-row')];
              window.choose=(s,v)=>{q(s).value=v;q(s).dispatchEvent(new Event('change',{bubbles:true}))};
              window.sent=[];const post=app.post.bind(app);
              app.post=async (url,body)=>{
                if(url==='/api/utility/analyze') return {map:'de_ancient',revision:'abc',ticks:64,
                  throws:['flash','smoke','decoy','fire','he'].map((kind,i)=>({
                    id:'throw'+i,kind,round:i+1,tick:500-i,time:i+1.25,player:i?'Alice':'Bob',steamid:i?'1':'2',
                    team:i?'T':'CT',origin:[1,2,3],place:'Mid',target:i?[4,5,6]:null,
                    target_place:i?'T Main':'',location:i?'匪口':'',spawn:i?[7,8,9]:null
                  }))};
                if(url==='/api/preflight') window.check=body;
                if(url==='/api/queue/add-utility') {sent.push(body);return {...app.job,queue:app.queue}};
                return post(url,body);
              };
              app.toggleMatchBatch(); app.matchBatch.steamid='retained';
              q('button[data-mode=utility]').click();
            """)
            assert page.wait_for("q('#utility-demo')?.options.length===6", 3)
            page.evaluate("choose('#utility-demo',app.demos[3].path)")
            assert page.wait_for('rows().length===4', 4), page.evaluate('[errors,app.utility.error]')
            assert page.evaluate("rows().map(el=>el.dataset.kind)") == ['he', 'fire', 'smoke', 'flash']
            page.evaluate("""choose('#utility-player','1');choose('#utility-round','2');choose('#utility-team','T');
                q('.utility-kinds [data-kind=smoke]').click();q('#utility-place').value='匪口';
                q('#utility-place').dispatchEvent(new Event('input',{bubbles:true}))""")
            assert page.wait_for("rows().length===1 && rows()[0].innerText.includes('遗迹匪口烟')", 3)
            page.evaluate("q('.utility-all').click()")
            assert page.wait_for("rows()[0].querySelector('input').checked", 3)
            page.evaluate("q('.utility-clear').click()")
            assert page.wait_for("q('.utility-review').disabled", 3)
            page.evaluate("q('.utility-row input').click(); q('.utility-reset').click()")
            assert page.wait_for("rows().length===4", 3)
            page.evaluate("choose('#utility-team','CT')")
            assert page.wait_for("rows().length===1 && rows()[0].innerText.includes('Bob')", 3)
            page.evaluate("q('.utility-all').click(); q('.utility-review').click()")
            assert page.wait_for("rows().length===2 && q('#opt-utility-keyboard')?.checked", 3)
            text = page.evaluate("rows().map(r=>r.innerText)")
            assert all(s in text[0] for s in ('遗迹匪口烟', 'Alice', '第 2 回合', 'Mid', '(1, 2, 3)', '匪口', '(7, 8, 9)'))
            assert '未知' in text[1] and 'Bob' in text[1] and '动作未确认' in text[1]
            assert page.evaluate('app.destinationPlayers.length===2 && !!app.multiFolderPath && !sent.length')
            page.evaluate("q('.utility-record').click()")
            assert page.wait_for("q('.key-sheet').open && app.keyEditor.setting==='utility_keyboard'", 3)
            assert page.evaluate("q('#keys-help').innerText.includes('鼠标左右键') && document.querySelectorAll('.key-fields select').length===7")
            assert page.evaluate("q('[data-action=WALK]').value==='SHIFT'")
            page.evaluate("q('.key-cancel').click()")
            assert page.wait_for("!app.utility.submitting && !sent.length", 3)
            page.evaluate("q('.utility-record').click()")
            assert page.wait_for("q('.key-sheet').open", 3)
            page.evaluate("q('.key-confirm').click()")
            assert page.wait_for('sent.length===1', 4), page.evaluate("errors")
            assert page.evaluate('check.kind') == 'reel' and page.evaluate('check.mode') == 'utility'
            assert state['prefs']['utility_keyboard'] and not state['prefs']['reel_keyboard']
            assert state['prefs']['key_bindings']['WALK'] == 'SHIFT'
            assert page.evaluate('sent[0]') == {'path': 'C:/Demos/match-3.dem', 'revision': 'abc',
                                                'ids': ['throw1', 'throw0'], 'title': '遗迹 · 对局道具'}
            page.evaluate("app.lang='en'; app.prefs.appearance='dark'; app.applyTheme()")
            assert page.wait_for("q('.utility h1').innerText==='Match utility'", 3)
            assert page.evaluate("q('.utility').scrollWidth <= q('.utility').clientWidth")
            page.evaluate("q('button[data-mode=match]').click()")
            assert page.wait_for("!q('.utility') && app.libraryDraft?.steamid==='retained'", 3)
            assert page.evaluate('errors') == []
        finally:
            page.close()


@pytest.mark.skipif(cdp.find_browser() is None, reason='Chromium required')
def test_single_player_shortcuts_replace_selection_and_keep_throws_editable(workspace_site):
    url, state = workspace_site
    state['prefs'].update(utility_keyboard=False, reel_keyboard=True, keyboard=True, player_look=False)
    with cdp.Browser(size=(1264, 812)) as browser:
        page = browser.page()
        try:
            page.call('Page.enable')
            page.call('Page.addScriptToEvaluateOnNewDocument',
                      source="window.errors=[];window.addEventListener('error',e=>errors.push(e.message))")
            page.call('Page.navigate', url=url)
            assert page.wait_for("window.Alpine && document.querySelectorAll('.demo-card').length===5", 30)
            page.evaluate("""
              window.app=Alpine.$data(document.body); window.q=s=>document.querySelector(s);
              window.rows=()=>[...document.querySelectorAll('.utility-row')];
              window.ids=()=>app.selectedUtility().map(r=>r.id);
              window.choose=(s,v)=>{q(s).value=v;q(s).dispatchEvent(new Event('change',{bubbles:true}))};
              window.sent=[];const post=app.post.bind(app);
              const alice={steamid:'1',player:'Alice',round:2,team:'T',time:9,location:'警家',location_en:'CT spawn'};
              const throws=[
                {...alice,id:'he',tick:400,round:3,team:'CT',kind:'he',instruction:'站投',instruction_en:'Standing throw'},
                {...alice,id:'fire',tick:300,kind:'fire',motion:{known:false}},
                {...alice,id:'smoke',tick:200,kind:'smoke',utility_name:'警家烟',utility_name_en:'CT smoke',
                  motion:{known:true,actions:['FORWARD'],mouse:'left',one_step:true},
                  instruction:'左键 · W 走一步投掷',instruction_en:'LMB · W one-step throw'},
                {...alice,id:'flash',tick:300,kind:'flash',motion:{known:true,actions:['FORWARD','LEFT','JUMP'],mouse:'both'},
                  instruction:'双键 · W + A 跳投',instruction_en:'LMB + RMB · W + A jump throw'},
                {...alice,id:'decoy',tick:250,kind:'decoy'},
                {...alice,id:'other',tick:100,round:1,kind:'he',steamid:'2',player:'Bob'}
              ];
              app.post=async (url,body)=>{
                if(url==='/api/utility/analyze') return {map:'de_ancient',revision:'abc',tickrate:64,throws};
                if(url==='/api/preflight') window.check=body;
                if(url==='/api/queue/add-utility') {sent.push(body);return {...app.job,queue:app.queue}};
                return post(url,body);
              };
              q('button[data-mode=utility]').click();
            """)
            assert page.wait_for("q('#utility-demo')?.options.length===6", 3)
            page.evaluate("choose('#utility-demo',app.demos[3].path)")
            assert page.wait_for("rows().length===5 && !q('.utility-scope').checkVisibility()", 3)
            page.evaluate("q('.utility-row input').click(); choose('#utility-player','1')")
            assert page.wait_for("q('.utility-scope').checkVisibility() && q('.utility-scope-round').disabled", 3)
            assert page.evaluate('ids()') == ['other']
            page.evaluate("choose('#utility-round','1')")
            assert page.wait_for("!rows().length && q('.utility-scope-round').disabled", 3)
            page.evaluate("""choose('#utility-round','2'); choose('#utility-team','CT');
              q('.utility-kinds [data-kind=smoke]').click(); app.utility.filters.place='nowhere'""")
            assert page.wait_for("!rows().length && !q('.utility-scope-round').disabled", 3)
            assert page.evaluate("q('.utility-scope-match .num').innerText") == '4'
            assert page.evaluate("q('.utility-scope-round .num').innerText") == '3'
            page.evaluate("q('.utility-scope-match').click()")
            assert page.wait_for("rows().length===4 && rows().every(el=>el.querySelector('input').checked)", 3)
            assert page.evaluate('ids()') == ['smoke', 'fire', 'flash', 'he']
            assert page.evaluate('({...app.utility.filters})') == dict(player='1', round='', team='', kind='', place='')
            assert page.evaluate("q('.utility-instruction').innerText") == '左键 · W 走一步投掷'
            page.evaluate("choose('#utility-round','2'); q('.utility-kinds [data-kind=smoke]').click()")
            assert page.wait_for("rows().length===1", 3)
            page.evaluate("q('.utility-scope-round').click()")
            assert page.wait_for("rows().length===3 && app.utility.filters.round==='2'", 3)
            assert page.evaluate('ids()') == ['smoke', 'fire', 'flash']
            page.evaluate("rows()[1].querySelector('input').click(); q('.utility-review').click()")
            assert page.wait_for("rows().length===2 && !q('#opt-utility-keyboard').checked", 3)
            assert page.evaluate("q('.utility-title input').placeholder") == '遗迹 · Alice · R2 · 对局道具'
            assert page.evaluate("q('.utility h1 + p').innerText.includes('放大准星附近的画面，定格 3 秒') && !sent.length")
            overlay = page.evaluate("q('.utility .key-option').innerText")
            assert all(s in overlay for s in ('键盘与鼠标可视化', '左下角', '静步', '鼠标左键、右键或双键同按'))
            page.evaluate("q('#opt-utility-keyboard').click()")
            assert page.wait_for("q('.key-sheet').open && app.keyEditor.setting==='utility_keyboard'", 3)
            page.evaluate("choose('[data-action=FORWARD]','A'); choose('[data-action=LEFT]','W'); choose('[data-action=WALK]','ALT')")
            assert page.wait_for("!q('.key-confirm').disabled", 3)
            page.evaluate("q('.key-confirm').click()")
            assert page.wait_for("!app.keySaving && q('#opt-utility-keyboard').checked", 3)
            assert '静步 Alt' in page.evaluate("q('.utility .key-option').innerText")
            assert state['prefs']['key_bindings']['WALK'] == 'ALT'
            assert page.evaluate("rows().map(el=>el.querySelector('.utility-instruction').innerText)") == [
                '左键 · A 走一步投掷', '双键 · A + W 跳投']
            page.evaluate("app.lang='en'; app.prefs.appearance='dark'; app.applyTheme(); q('.utility-back').click()")
            page.call('Emulation.setDeviceMetricsOverride', width=390, height=844, deviceScaleFactor=1, mobile=False)
            assert page.wait_for("rows().length===3 && q('.utility-scope').checkVisibility()", 3)
            assert page.evaluate("q('.content').scrollWidth<=q('.content').clientWidth")
            assert page.evaluate("q('.utility-only').innerText==='Only this throw' && rows().every(el=>el.scrollWidth<=el.clientWidth)")
            assert page.evaluate("rows().map(el=>el.querySelector('.utility-instruction').innerText)") == [
                'LMB · A one-step throw', 'Unconfirmed throw technique', 'LMB + RMB · A + W jump throw']
            assert page.evaluate("q('.utility-event b').innerText") == 'Ancient CT smoke'
            page.evaluate("q('.utility-review').click()")
            assert page.wait_for("rows().length===2 && q('.utility-record').checkVisibility()", 3)
            assert page.evaluate("q('.utility .key-option').innerText.includes('Keyboard and mouse overlay') && q('.utility h1 + p').innerText.includes('crosshair')")
            assert 'Walk Alt' in page.evaluate("q('.utility .key-option').innerText")
            page.evaluate("q('#opt-utility-keyboard').click()")
            assert page.wait_for("!app.keySaving && !q('#opt-utility-keyboard').checked", 3)
            assert not state['prefs']['utility_keyboard']
            assert state['prefs']['keyboard'] and state['prefs']['reel_keyboard']
            page.evaluate("q('.utility-record').click()")
            assert page.wait_for("sent.length===1", 4), page.evaluate('errors')
            assert page.evaluate('JSON.parse(JSON.stringify(check))') == {
                'kind': 'reel', 'mode': 'utility', 'items': [{'steamid': '1', 'name': 'Alice'}]}
            assert page.evaluate('sent[0].ids') == ['smoke', 'flash']
            assert page.evaluate('errors') == []
        finally:
            page.close()


@pytest.mark.skipif(cdp.find_browser() is None, reason='Chromium required')
def test_only_this_throw_clears_hidden_selection_and_submits_exact_smoke_id(workspace_site):
    url, state = workspace_site
    state['prefs'].update(utility_keyboard=False, player_look=False)
    with cdp.Browser(size=(1264, 812)) as browser:
        page = browser.page()
        try:
            page.call('Page.enable')
            page.call('Page.navigate', url=url)
            assert page.wait_for("window.Alpine && document.querySelectorAll('.demo-card').length===5", 30)
            page.evaluate("""
              window.app=Alpine.$data(document.body); window.q=s=>document.querySelector(s);
              window.rows=()=>[...document.querySelectorAll('.utility-row')];
              window.sent=[]; window.checks=0;
              const post=app.post.bind(app);
              app.post=async (url,body)=>{
                if(url==='/api/utility/analyze') return {map:'de_ancient',revision:'abc',tickrate:64,
                  throws:['smoke','flash','fire','smoke'].map((kind,i)=>({
                    id:'throw'+i,kind,round:4,tick:500+i*64,time:5+i,steamid:'1',player:'Alice',team:'T',location:'警家'
                  }))};
                if(url==='/api/preflight') window.checks++;
                if(url==='/api/queue/add-utility') {sent.push(body);return {...app.job,queue:app.queue}};
                return post(url,body);
              };
              q('button[data-mode=utility]').click();
            """)
            assert page.wait_for("q('#utility-demo')?.options.length===6", 3)
            page.evaluate("app.pickUtility(app.demos[3].path)", await_promise=True)
            assert page.wait_for("rows().length===4", 3)
            page.evaluate("rows().forEach(el=>el.querySelector('label').click()); q('.utility-kinds [data-kind=smoke]').click()")
            assert page.wait_for("rows().length===2 && app.utility.chosen.size===4", 3)
            assert page.evaluate("rows().map(el=>el.querySelector('b').innerText)") == ['遗迹警家烟', '遗迹警家烟']
            assert page.evaluate("q('.utility-only').innerText==='只选这颗' && !q('.utility-only').closest('label')")
            page.evaluate("rows()[1].querySelector('.utility-only').click()")
            assert page.wait_for("app.utility.chosen.size===1 && app.utility.chosen.has('throw3')", 3)
            assert page.evaluate("rows().map(el=>el.querySelector('input').checked)") == [False, True]
            assert page.evaluate("!app.utility.review && !sent.length && !checks")
            page.evaluate("q('.utility-review').click()")
            # Alpine updates the list and the x-show controls on separate render steps.
            assert page.wait_for("""rows().length===1 && rows()[0].innerText.includes('+8.0 s')
                && q('.utility-only').disabled && !q('.utility-only').checkVisibility()
                && q('.utility-record').checkVisibility()""", 3)
            assert page.evaluate("!sent.length && !checks")
            page.evaluate("q('.utility-record').click()")
            assert page.wait_for("checks===1 && sent.length===1", 4)
            assert page.evaluate('sent[0]') == {'path': 'C:/Demos/match-3.dem', 'revision': 'abc',
                                                'ids': ['throw3'], 'title': '遗迹警家烟 · Alice · R4'}
        finally:
            page.close()
