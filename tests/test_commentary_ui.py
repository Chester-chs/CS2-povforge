"""Exercise commentary inputs without downloading a video, choosing real files or starting CS2."""
import shutil
import subprocess
from pathlib import Path

import pytest

from povforge import cdp, effects
from test_workspace_browser import workspace_site


@pytest.mark.skipif(not shutil.which("node"), reason="Node required")
def test_commentary_queue_payload_is_bound_to_one_demo():
    script = r"""
const fs = require('fs'), vm = require('vm'), path = require('path'), assert = require('assert');
let factory;
vm.runInNewContext(['text.js', 'app.js'].map(f => fs.readFileSync(path.join(process.argv[1], f), 'utf8')).join(';'), {
  document: {addEventListener: (_, fn) => fn()}, Alpine: {data: (_, fn) => factory = fn}, URLSearchParams
});
(async () => {
  const app = factory(), sent = [], src = {path:'match-m3-inferno.dem'};
  app.lang = 'en';
  app.reelOpen = true; app.libraryOpen = false;
  assert.match(app.t('commentaryMix'), /mixed with your original POV game audio/);
  assert.match(app.t('commentaryMix'), /downloads a voice separation model/);
  app.reel.sources = [src];
  app.reel.items = [{path:src.path, steamid:'a', round:21}];
  app.fx = {music:'song.mp3', camera:{victim:true}, pace:'tight', skip_quiet:true, kill_slowmo:true};
  const original = JSON.stringify(app.fx);
  app.checkRecording = async () => true;
  app.toast = () => {};
  let selected = null;
  app.post = async (url, body) => {
    if (url === '/api/pick') {
      assert.deepStrictEqual(JSON.parse(JSON.stringify(body)), {kind:'video', purpose:'commentary'});
      return {path:selected};
    }
    assert.strictEqual(url, '/api/queue/add-reel');
    sent.push(JSON.parse(JSON.stringify(body)));
    return {queue:{paused:false}};
  };
  for (const value of ['C:/local.mp4', 'file:///local.mp4', 'https://bilibili.com.example/video/BV1234567890']) {
    app.setCommentaryUrl(value);
    assert.ok(app.commentaryError);
    await app.startReel(false);
  }
  const link = 'https://www.bilibili.com/video/BV1234567890/?p=3';
  for (const query of ['p=0','p=1&p=2','p=','p=-1','p=10000','p=1.5','%70=not-a-part']) {
    app.setCommentaryUrl(link.replace('p=3',query));
    assert.strictEqual(app.commentaryError, app.t('commentaryPart'));
    await app.startReel(false);
  }
  app.setCommentaryUrl(' ' + link + ' ');
  await app.pickCommentary();  // cancelling the native chooser preserves the link
  await app.startReel(true, true);
  assert.strictEqual(sent.length, 0);
  assert.strictEqual(app.reelPace, 'normal');
  assert.strictEqual(app.skipsQuiet, false);
  await app.startReel(false);
  assert.strictEqual(sent[0].commentary, link);
  assert.strictEqual(sent[0].commentary_subtitles, 'auto');
  assert.deepStrictEqual(sent[0].effects, {});
  assert.ok(!('trial' in sent[0]));
  selected = 'C:/video/final.mkv';
  await app.pickCommentary();
  src.subtitles = 'off';
  await app.startReel(false);
  assert.strictEqual(sent[1].commentary, selected);
  assert.strictEqual(sent[1].commentary_subtitles, 'off');
  assert.deepStrictEqual(sent[1].effects, {});
  app.reel.content = 'kill_events';
  assert.strictEqual(app.commentary, '');
  app.reel.content = 'kills';
  app.reel.sources.push({path:'other.dem'});
  await app.startReel(false);
  assert.ok(!('commentary' in sent[2]));
  assert.ok(!('commentary_subtitles' in sent[2]));
  app.reel.sources.shift();
  assert.strictEqual(app.commentary, '');
  app.reel.sources = [src];
  app.setCommentaryUrl('');
  await app.startReel(false, true);
  assert.ok(!('commentary' in sent[3]));
  assert.ok(sent[3].trial && sent[3].effects.camera.victim && sent[3].effects.skip_quiet);
  assert.strictEqual(sent[3].effects.music, 'song.mp3');
  assert.strictEqual(JSON.stringify(app.fx), original);
  app.setCommentaryUrl(link);
  let finish;
  app.checkRecording = () => new Promise(resolve => { finish = resolve; });
  const stale = app.startReel(true);
  src.subtitles = 'en';
  finish(true);
  await stale;
  assert.strictEqual(sent.length, 4, 'a late preflight cannot submit a different subtitle selection');
  const switched = app.startReel(true);
  app.reelOpen = false;
  finish(true);
  await switched;
  assert.strictEqual(sent.length, 4, 'leaving highlights cancels the pending submission');
})().catch(e => {console.error(e); process.exitCode = 1});
"""
    static = Path(__file__).resolve().parents[1] / "povforge" / "gui" / "static"
    subprocess.run(["node", "-e", script, str(static)], check=True, timeout=30)


@pytest.mark.skipif(cdp.find_browser() is None, reason="Edge/Chrome required")
def test_commentary_controls_restore_original_options(workspace_site):
    url, state = workspace_site
    state["effects"] = {"defaults": effects.normalize({}), "presets": {}}
    with cdp.Browser(size=(1000, 800)) as browser:
        page = browser.page()
        try:
            page.call("Page.navigate", url=url)
            assert page.wait_for("window.Alpine && document.querySelectorAll('.demo-card').length === 5", 16)
            page.evaluate("window.app=Alpine.$data(document.body);app.openMatchMode()")
            page.evaluate("app.pickDemo(app.demos[0].path)", await_promise=True)
            page.evaluate("app.pickPlayer(app.playersOf(app.demo)[0]);app.openReel(true)")
            assert page.wait_for("document.querySelector('.reel-commentary input:enabled')?.checkVisibility()", 5)
            note = page.evaluate("document.querySelector('.reel-commentary').innerText")
            assert "与原 POV 游戏声混音" in note and "下载人声分离模型" in note and "可能残留" in note
            page.evaluate("""window.field=document.querySelector('.reel-commentary input');
                field.value='https://bilibili.com/video/BV1234567890/';
                field.dispatchEvent(new Event('input', {bubbles:true}))""")
            assert page.wait_for("""!document.querySelector('.sample-reel').checkVisibility()
                && !document.querySelector('.reel-style').checkVisibility()
                && !document.querySelector('.camera-options, .music-list, .quiet-option')""", 5)
            page.evaluate("app.startReel(false)", await_promise=True)
            assert state["submitted"][-1]["commentary"] == "https://bilibili.com/video/BV1234567890/"
            assert state["submitted"][-1]["commentary_subtitles"] == "zh"
            assert page.evaluate("document.querySelector('#commentary-subtitles').value") == "zh"
            page.evaluate("""const cc=document.querySelector('#commentary-subtitles');
                cc.value='en';cc.dispatchEvent(new Event('change',{bubbles:true}))""")
            page.evaluate("app.startReel(false)", await_promise=True)
            assert state["submitted"][-1]["commentary_subtitles"] == "en"
            page.evaluate("document.querySelector('.reel-commentary button').click()")
            assert page.wait_for("""field.value === '' && document.querySelector('.sample-reel').checkVisibility()
                && !document.querySelector('#commentary-subtitles')
                && document.querySelector('.camera-options')?.checkVisibility()
                && document.querySelector('.music-list')?.checkVisibility()
                && document.querySelector('.quiet-option')?.checkVisibility()""", 5)
            page.evaluate("""window.realPost=app.post.bind(app);
                app.post=(url,body)=>url==='/api/pick' ? Promise.resolve({path:'C:/test/final.mkv'}) : realPost(url,body);
                document.querySelector('.reel-commentary button:last-child').click()""")
            assert page.wait_for("""!field.checkVisibility()
                && document.querySelector('.reel-commentary .row-main b').textContent === 'final.mkv'""", 5)
            page.evaluate("document.querySelector('.reel-commentary button').click()")
            assert page.wait_for("!app.commentary && field.checkVisibility() && !field.disabled", 5)
        finally:
            page.close()
