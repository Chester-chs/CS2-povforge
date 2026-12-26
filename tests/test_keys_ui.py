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
def test_six_keys_follow_the_renderer_and_guard_new_jobs():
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
  for (const invalid of [{}, {JUMP:'SPACE'}, {...defaults,JUMP:'W'}, {...defaults,DUCK:'MOUSE1'}, {...defaults,FIRE:'K'}])
    assert.ok(app.keyProblem(invalid));
  app.prefs = {keyboard:true, reel_keyboard:true, key_bindings:{}};
  const batch = app.checkRecording([{kind:'match'}, {kind:'match'}]);
  assert.strictEqual(app.keyEditor.setting, 'keyboard');
  assert.deepStrictEqual({...app.keyEditor.keys}, defaults);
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
  await app.saveKeys('reel_keyboard', true);
  assert.strictEqual(await reel, true);
  assert.deepStrictEqual(calls, ['/api/prefs','/api/preflight']);
  assert.strictEqual(app.prefs.key_bindings.JUMP, 'F12');
  assert.strictEqual(await app.checkRecording({kind:'match'}), true, 'reuse confirmed layout');
  app.libraryVideos = Array.from({length:3}, () => ({duration:20,elapsed:80,size:1000000,
    profile:{mode:'duel',fps:60,native_radar:true,keyboard:true,key_bindings:{...defaults}}}));
  const estimate = () => app.estimateResources({seconds:20},'duel');
  assert.match(estimate(), /after 3/, 'different key layout');
  app.prefs.key_bindings = defaults;
  assert.match(estimate(), /Based on/);
  app.prefs.reel_keyboard = false;
  assert.match(estimate(), /after 3/, 'the match switch must not affect reel estimates');
  app.prefs.key_bindings = {};
  assert.strictEqual(await app.checkRecording({kind:'match',trial_source:'old'}), true, 'use the sample snapshot');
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

            page.evaluate("app.showRun=false; q('#opt-keyboard').click()")
            assert page.wait_for("q('.key-sheet').open && !q('#opt-keyboard').checked", 3)
            assert page.evaluate("Array.from(document.querySelectorAll('.key-fields select'),s=>s.value)") == list(DEFAULT_BINDINGS.values())
            assert '滚轮' in page.evaluate("q('#keys-help').textContent")
            page.evaluate("choose('JUMP','W')")
            assert page.wait_for("q('.key-confirm').disabled && q('.key-error').innerText.includes('跳跃')", 3)
            page.evaluate("q('.key-reset').click()")
            assert page.wait_for("!q('.key-confirm').disabled && q('[data-action=JUMP]').value==='SPACE'", 3)
            page.evaluate("choose('DUCK','SHIFT'); q('.key-confirm').click()")
            assert page.wait_for("!q('.key-sheet').open && q('#opt-keyboard').checked", 3)
            custom = {**DEFAULT_BINDINGS, 'DUCK': 'SHIFT'}
            assert state['prefs']['key_bindings'] == custom

            page.evaluate("app.lang='en';app.openReel(true,'kill_events')")
            assert page.wait_for("q('#opt-reel-keyboard')?.checkVisibility() && !q('#opt-reel-keyboard').checked", 4)
            page.evaluate("q('#opt-reel-keyboard').click()")
            assert page.wait_for("q('.key-sheet').open && q('[data-action=DUCK]').value==='SHIFT'", 3)
            assert 'six keys' in page.evaluate("q('#keys-title').textContent")
            page.evaluate("q('.key-confirm').click()")
            assert page.wait_for("!q('.key-sheet').open && q('#opt-reel-keyboard').checked", 4)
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
            assert page.evaluate('errors') == []
        finally:
            page.close()
