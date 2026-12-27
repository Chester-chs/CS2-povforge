"""Exercise keyboard overlays with the real page, an isolated API and no game."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from povforge import cdp
from povforge.key_bindings import DEFAULT_BINDINGS, KEYS
from test_workspace_browser import workspace_site


@pytest.mark.skipif(not shutil.which('node'), reason='Node required')
def test_seven_keys_follow_the_renderer_and_guard_new_jobs():
    script = r"""
const fs = require('fs'), vm = require('vm'), path = require('path'), assert = require('assert');
let factory;
vm.runInNewContext(['text.js','app.js'].map(f=>fs.readFileSync(path.join(process.argv[2],f),'utf8')).join(';'), {
  document:{addEventListener:(_,fn)=>fn()}, Alpine:{data:(_,fn)=>factory=fn}, setTimeout, clearTimeout
});
async function test() {
  const app = factory(), defaults = JSON.parse(process.argv[3]), calls = [];
  app.lang = 'en';
  app.toast = () => {};
  app.post = async (url, body) => { calls.push(url); return url === '/api/prefs' ? {...body} : {ok:true}; };
  assert.deepStrictEqual([...app.keyChoices].sort(), JSON.parse(process.argv[4]).sort());
  assert.deepStrictEqual([...app.keyActions], Object.keys(defaults), 'all seven keyboard labels are configurable');
  assert.deepStrictEqual([...app.keyActions], ['FORWARD','LEFT','BACK','RIGHT','JUMP','DUCK','WALK']);
  assert.strictEqual(defaults.WALK, 'SHIFT');
  const checkMouseHints = () => {
    app.lang = 'zh';
    assert.match(app.t('keysHelp'), /静步默认显示 Shift/);
    assert.match(app.t('keysQuestion'), /七个按键/);
    assert.match(app.t('utilityOverlayHelp'), /静步/);
    assert.match(app.t('optKeyboardHelp'), /鼠标左右键.*默认.*主、副攻击.*同时点亮/);
    assert.match(app.keySummary, /鼠标左右键可同时点亮/);
    assert.match(app.t('keysMouseHelp'), /主攻击和副攻击.*双键一起点亮.*无需设置.*实际绑定可能不同/);
    app.lang = 'en';
    assert.match(app.t('keysHelp'), /Walk defaults to Shift/);
    assert.match(app.t('keysQuestion'), /seven keys/);
    assert.match(app.t('utilityOverlayHelp'), /walk/);
    assert.match(app.t('optKeyboardHelp'), /mouse buttons.*left and right by default.*light up together/);
    assert.match(app.keySummary, /Left and right mouse buttons can light up together/);
    assert.match(app.t('keysMouseHelp'), /primary and secondary attack.*Both light up.*No setup.*different bindings/);
  };
  for (const invalid of [{}, {JUMP:'SPACE'}, {...defaults,JUMP:'W'}, {...defaults,DUCK:'MOUSE1'},
                          {...defaults,FIRE:'K'}, {...defaults,WALK:'MOUSE1'}, {...defaults,WALK:'CTRL'}])
    assert.ok(app.keyProblem(invalid));
  assert.match(app.keyProblem({...defaults,DUCK:'SHIFT'}), /Crouch and Walk.*Shift/);
  const {WALK, ...legacy} = defaults;
  for (const [old, walk] of [[legacy, 'SHIFT'], [{...legacy,DUCK:'SHIFT'}, 'CTRL'],
                            [{...legacy,DUCK:'SHIFT',JUMP:'CTRL',FORWARD:'SPACE'}, 'W']]) {
    app.prefs = {key_bindings:old};
    assert.ok(app.keysConfirmed);
    assert.deepStrictEqual({...app.currentKeyBindings}, {...old,WALK:walk});
    const opened = app.openKeyEditor('keyboard');
    assert.strictEqual(app.keyEditor.keys.WALK, walk);
    app.closeKeyEditor(); await opened;
    assert.ok(!('WALK' in old), 'reading an old layout must not mutate it');
  }
  for (const old of [{...legacy,DUCK:'W'}, {...legacy,JUMP:'MOUSE1'}, {...legacy,DUCK:'SHIFT',JUMP:'SHIFT'}]) {
    app.prefs = {key_bindings:old};
    assert.ok(!app.keysConfirmed && !('WALK' in app.currentKeyBindings));
  }
  app.prefs = {keyboard:true, reel_keyboard:true, key_bindings:{}};
  checkMouseHints();
  assert.match(app.keySummary, /seven keys/);
  const batch = app.checkRecording([{kind:'match'}, {kind:'match'}]);
  assert.strictEqual(app.keyEditor.setting, 'keyboard');
  assert.deepStrictEqual({...app.keyEditor.keys}, defaults);
  app.keyEditor.keys.WALK = 'CTRL';
  await app.saveKeys('keyboard', true);
  assert.ok(app.keyEditor && !app.keysConfirmed, 'a duplicate walk binding cannot be saved');
  app.resetKeyEditor();
  assert.strictEqual(app.keyEditor.keys.WALK, 'SHIFT');
  app.closeKeyEditor();
  assert.strictEqual(await batch, false);
  assert.deepStrictEqual(calls, [], 'cancelled before prefs, preflight or queue writes');
  const reel = app.checkRecording({kind:'reel', trial:true});
  assert.strictEqual(app.keyEditor.setting, 'reel_keyboard');
  const post = app.post;
  app.post = async () => {throw new Error('offline')};
  await app.saveKeys('reel_keyboard', true);
  assert.ok(app.keyEditor.error && !app.keysConfirmed);
  assert.strictEqual(await app.checkRecording({kind:'match'}), false, 'no second submission while waiting');
  app.post = post;
  app.keyEditor.keys.JUMP = 'F12';
  app.keyEditor.keys.WALK = 'ALT';
  await app.saveKeys('reel_keyboard', true);
  assert.strictEqual(await reel, true);
  assert.deepStrictEqual(calls, ['/api/prefs','/api/preflight']);
  assert.strictEqual(app.prefs.key_bindings.JUMP, 'F12');
  assert.strictEqual(app.prefs.key_bindings.WALK, 'ALT');
  checkMouseHints();
  assert.match(app.keySummary, /Jump F12/);
  assert.match(app.keySummary, /Walk Alt/);
  app.lang = 'zh';
  assert.match(app.keySummary, /静步 Alt/);
  app.lang = 'en';
  assert.strictEqual(await app.checkRecording({kind:'match'}), true, 'reuse confirmed layout');
  app.libraryVideos = Array.from({length:3}, () => ({duration:20,elapsed:80,size:1000000,
    profile:{mode:'duel',fps:60,native_radar:true,keyboard:true,key_bindings:{...defaults}}}));
  const estimate = () => app.estimateResources({seconds:20},'duel');
  assert.match(estimate(), /after 3/, 'different key layout');
  app.prefs.key_bindings = defaults;
  assert.match(estimate(), /Based on/);
  app.prefs.key_bindings = legacy;
  assert.match(estimate(), /Based on/, 'the active preference is upgraded before estimating');
  for (const labels of [legacy, undefined, {...defaults,WALK:'ALT'}]) {
    app.libraryVideos[0].profile.key_bindings = labels;
    assert.match(estimate(), /after 3/, 'past videos keep the labels actually rendered');
  }
  app.libraryVideos[0].profile.key_bindings = defaults;
  app.prefs.key_bindings = defaults;
  app.prefs.reel_keyboard = false;
  assert.match(estimate(), /after 3/, 'the match switch must not affect reel estimates');
  app.prefs.key_bindings = {};
  assert.strictEqual(await app.checkRecording({kind:'match',trial_source:'old'}), true, 'use the sample snapshot');

  // A slow state response must keep its job status, but never undo a saved
  // overlay switch. Check reads starting both before and during the write.
  for (const during of [false, true]) {
    const view = factory();
    const old = {execute_keyboard:false, utility_keyboard:true};
    view.prefs = {...old};
    let finishRead, finishWrite;
    view.get = () => new Promise(r => finishRead = r);
    let notify;
    const started = new Promise(r => notify = r);
    view.post = (_, body) => new Promise(r => { finishWrite = () => r({...body}); notify(); });
    let reading;
    if (!during) reading = view.refresh();
    Object.assign(view.prefs, {execute_keyboard:true, utility_keyboard:false});
    const saving = view.savePrefs();
    if (during) reading = view.refresh();
    await started;
    finishWrite();
    await saving;
    finishRead({prefs:{...old}, job:{state:'running'}});
    await reading;
    assert.strictEqual(view.job.state, 'running');
    assert.strictEqual(view.prefs.execute_keyboard, true);
    assert.strictEqual(view.prefs.utility_keyboard, false);
    view.get = async () => ({prefs:{...old}, job:{state:'done'}});
    await view.refresh();
    assert.strictEqual(view.prefs.execute_keyboard, false, 'a fresh poll still applies');
  }
}
test().catch(e => {console.error(e);process.exitCode=1});
"""
    static = Path(__file__).resolve().parents[1] / 'povforge/gui/static'
    result = subprocess.run(['node', '-', str(static), json.dumps(DEFAULT_BINDINGS), json.dumps(KEYS)],
                            input=script, text=True, encoding='utf-8', capture_output=True, timeout=15)
    assert result.returncode == 0, result.stderr


@pytest.mark.skipif(cdp.find_browser() is None, reason='Edge/Chrome required')
def test_overlay_editor_for_player_reels_and_batch(workspace_site):
    url, state = workspace_site
    state['prefs']['keyboard'] = True  # an earlier install, no confirmed layout
    with cdp.Browser(size=(960, 740)) as browser:
        page = browser.page()
        try:
            page.call('Page.enable')
            page.call('Page.addScriptToEvaluateOnNewDocument',
                      source="window.errors=[];window.addEventListener('error',e=>errors.push(e.message))")
            page.call('Page.navigate', url=url)
            assert page.wait_for("window.Alpine && document.querySelectorAll('.demo-card').length===5", 15)
            page.evaluate("""window.app=Alpine.$data(document.body);window.q=s=>document.querySelector(s);
              window.choose=(action,key)=>{const el=q('[data-action='+action+']');el.value=key;
                el.dispatchEvent(new Event('change',{bubbles:true}))};
              app.pickDemo(app.demos[0].path)""", await_promise=True)
            page.evaluate("app.pickPlayer(app.playersOf(app.demo)[0])")
            assert page.wait_for("q('#opt-keyboard')?.checkVisibility() && q('#opt-keyboard').checked", 3)
            assert '鼠标左右键可同时点亮' in page.evaluate("q('#opt-keyboard').closest('.key-option').innerText")
            assert '七个按键' in page.evaluate("q('#opt-keyboard').closest('.key-option').innerText")
            page.evaluate("q('.sample-match').click()")
            assert page.wait_for("q('.key-sheet').open && q('.key-disable')?.checkVisibility()", 3)
            assert not state.get('submitted')
            page.evaluate("q('.key-cancel').click()")
            assert page.wait_for("!app.recordChecking && !q('.key-sheet').open", 3)
            assert not state.get('submitted') and 'key_bindings' not in state['prefs']
            page.evaluate("q('.sample-match').click()")
            assert page.wait_for("q('.key-sheet').open", 3)
            page.evaluate("q('.key-disable').click()")
            assert page.wait_for('app.showRun', 4)
            assert state['submitted'][0]['trial'] and not state['prefs']['keyboard']

            page.evaluate("app.showRun=false")
            assert page.wait_for("q('#opt-keyboard').closest('.key-option').innerText.includes('主、副攻击')", 3)
            assert '静步' in page.evaluate("q('#opt-keyboard').closest('.key-option').innerText")
            page.evaluate("q('#opt-keyboard').click()")
            assert page.wait_for("q('.key-sheet').open && !q('#opt-keyboard').checked", 3)
            assert page.evaluate("Array.from(document.querySelectorAll('.key-fields select'),s=>s.value)") == list(DEFAULT_BINDINGS.values())
            assert page.evaluate("""(()=>{const fields=[...document.querySelectorAll('.key-fields label')];
                return fields.length===7 && fields.slice(0,4).every(f=>f.offsetTop===fields[0].offsetTop)
                  && fields[4].offsetTop>fields[0].offsetTop && fields.slice(4).every(f=>f.offsetTop===fields[4].offsetTop)
                  && fields[4].offsetWidth>fields[5].offsetWidth})()""")
            help_text = page.evaluate("q('#keys-help').innerText")
            assert all(text in help_text for text in ('滚轮', '鼠标左右键', '双键一起点亮', '无需设置'))
            page.evaluate("choose('JUMP','W')")
            assert page.wait_for("q('.key-confirm').disabled && q('.key-error').innerText.includes('跳跃')", 3)
            page.evaluate("q('.key-reset').click()")
            assert page.wait_for("!q('.key-confirm').disabled && q('[data-action=JUMP]').value==='SPACE'", 3)
            page.evaluate("choose('DUCK','SHIFT')")
            assert page.wait_for("q('.key-confirm').disabled && q('.key-error').innerText.includes('静步')", 3)
            page.evaluate("choose('WALK','CTRL')")
            assert page.wait_for("!q('.key-confirm').disabled", 3)
            page.evaluate("q('.key-confirm').click()")
            assert page.wait_for("!q('.key-sheet').open && q('#opt-keyboard').checked", 3)
            assert '鼠标左右键可同时点亮' in page.evaluate("q('#opt-keyboard').closest('.key-option').innerText")
            assert '静步 Ctrl' in page.evaluate("q('#opt-keyboard').closest('.key-option').innerText")
            custom = {**DEFAULT_BINDINGS, 'DUCK': 'SHIFT', 'WALK': 'CTRL'}
            assert state['prefs']['key_bindings'] == custom

            page.evaluate("app.lang='en';app.openReel(true,'kill_events')")
            assert page.wait_for("q('#opt-reel-keyboard')?.checkVisibility() && !q('#opt-reel-keyboard').checked", 4)
            assert 'left and right by default' in page.evaluate("q('#opt-reel-keyboard').closest('.key-option').innerText")
            page.evaluate("q('#opt-reel-keyboard').click()")
            assert page.wait_for("q('.key-sheet').open && q('[data-action=DUCK]').value==='SHIFT'", 3)
            assert 'seven keys' in page.evaluate("q('#keys-title').textContent")
            assert 'Both light up' in page.evaluate("q('#keys-help').innerText")
            assert page.evaluate("document.querySelectorAll('.key-fields select').length") == 7
            assert page.evaluate("q('[data-action=WALK]').value==='CTRL'")
            page.call('Emulation.setDeviceMetricsOverride', width=360, height=720, deviceScaleFactor=1, mobile=False)
            assert page.wait_for("""innerWidth===360 && q('.key-sheet').scrollWidth<=q('.key-sheet').clientWidth &&
                [...document.querySelectorAll('.key-fields select')].every(el=>el.offsetWidth<=el.parentElement.clientWidth)""", 3)
            page.call('Emulation.clearDeviceMetricsOverride')
            page.evaluate("q('.key-confirm').click()")
            assert page.wait_for("!q('.key-sheet').open && q('#opt-reel-keyboard').checked", 4)
            assert 'mouse buttons can light up together' in page.evaluate("q('#opt-reel-keyboard').closest('.key-option').innerText")
            assert 'Walk Ctrl' in page.evaluate("q('#opt-reel-keyboard').closest('.key-option').innerText")
            for mode in ('kills', 'kills_deaths', 'duel', 'coop', 'kill_events'):
                page.evaluate(f"app.setReelContent('{mode}')", await_promise=True)
                assert page.wait_for("q('.reel .key-edit')?.checkVisibility() && q('#opt-reel-keyboard').checked", 3)
            page.evaluate("q('.reel .key-edit').click()")
            assert page.wait_for("q('.key-sheet').open", 3)
            page.evaluate("choose('DUCK','X'); q('.key-cancel').click()")
            assert page.wait_for("!q('.key-sheet').open && app.prefs.key_bindings.DUCK==='SHIFT'", 3)
            page.evaluate("q('#opt-reel-keyboard').click()")
            assert page.wait_for("!app.keySaving && !q('#opt-reel-keyboard').checked", 3)
            assert not state['prefs']['reel_keyboard'] and state['prefs']['keyboard']
            assert state['prefs']['key_bindings'] == custom
            page.evaluate("app.openMatchMode(); app.toggleMatchBatch()")
            assert page.wait_for("q('.match-batch-toggle')?.getAttribute('aria-pressed')==='true'", 3)
            page.evaluate("q('.demo-card').click()")
            assert page.wait_for("q('#opt-batch-keyboard')?.checkVisibility() && q('#opt-batch-keyboard').checked", 4)
            assert 'Walk Ctrl' in page.evaluate("q('#opt-batch-keyboard').closest('.key-option').innerText")
            assert page.evaluate('errors') == []
        finally:
            page.close()
