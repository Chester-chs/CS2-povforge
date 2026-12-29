"""The lyrics sheet's "AI 识别" in a real browser: it asks before the one-time download, follows the
background job and puts the recognised lines in the editor. The API is the workspace tests' fake one,
with the recognition answers stood in for; nothing is recognised or downloaded."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from povforge import cdp
from test_workspace_browser import workspace_site  # noqa: F401


@pytest.mark.skipif(not shutil.which("node"), reason="Node required")
def test_closed_song_cannot_put_a_late_recognition_into_another_lyrics_sheet():
    source = Path(__file__).resolve().parents[1] / "povforge/gui/static/lyrics.js"
    script = r"""
const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
const state=vm.runInNewContext(fs.readFileSync(process.argv[1],'utf8')+'\nlyricsState', {
  setTimeout:fn=>fn(), TextDecoder
});
(async()=>{
  let finish;
  const app=state(), prepared=[];
  app.$nextTick=()=>{};
  app.fx={music:'first.wav'};
  app.post=async(url,body)=>{
    if(url.endsWith('/recognize')) return {job:1};
    prepared.push(body.text);
    return {text:body.text,missing:0};
  };
  app.get=()=>new Promise(resolve=>{finish=resolve;});
  app.openLyrics();
  const pending=app.recognizeLyrics();
  await new Promise(done=>setImmediate(done));
  app.closeLyrics();
  app.fx.music='second.wav';
  app.openLyrics();
  app.lyricDraft.text='new draft';
  finish({state:'done',result:{lrc:'old draft'}});
  await pending;
  assert.equal(app.lyricDraft.text,'new draft');
  assert.deepEqual(prepared,[]);
  // Stopping translation does not cancel the next, unrelated file import.
  app.lyricDraft.stop=true;
  await app.importLyrics({files:[{size:4,arrayBuffer:async()=>Buffer.from('test')}]});
  assert.equal(app.lyricDraft.text,'test');
  assert.deepEqual(prepared,['test']);
})().catch(e=>{console.error(e);process.exitCode=1});
"""
    subprocess.run(["node", "-e", script, str(source)], check=True, timeout=15)

SUNG = "[00:00.50]Hello darkness, my old friend\n[00:02.00]I've come to talk with you again\n[00:03.50]"


@pytest.mark.skipif(cdp.find_browser() is None, reason='Edge/Chrome required')
def test_ai_recognition_asks_first_then_fills_the_editor(workspace_site):  # noqa: F811
    url, state = workspace_site
    state['prefs'].update(music_library=[{'path': 'C:/Music/silence.flac', 'name': 'The Sound of Silence'}])
    screenshots = os.environ.get('POVFORGE_UI_SHOTS')
    with cdp.Browser(size=(1264, 900)) as browser:
        page = browser.page()

        def shot(name):
            if screenshots:
                Path(screenshots).mkdir(parents=True, exist_ok=True)
                page.screenshot(Path(screenshots) / name)
        try:
            page.call('Page.enable')
            page.call('Page.addScriptToEvaluateOnNewDocument',
                      source="window.uiErrors=[];window.addEventListener('error',e=>uiErrors.push(e.message))")
            page.call('Page.navigate', url=url)
            assert page.wait_for("document.querySelectorAll('.demo-card').length === 5", 15)
            page.evaluate("""window.app = Alpine.$data(document.body); window.sent = []; window.polls = 0;
              app.reelOpen=true; app.libraryOpen=false; app.reel.content='kill_events'; app.reel.title='Test';
              app.fx={...app.fxMeta.defaults,transition:'cut',intro:'none',pace:'normal',music:'',music_volume:0.8,music_sync:false,game_audio:'keep'};
              const post=app.post.bind(app), get=app.get.bind(app);
              app.post=async (url,body)=>{ sent.push([url,body]);
                if(url==='/api/lyrics/recognize') return body.download ? {job:3} : {needs_download:557};
                if(url==='/api/lyrics/prepare') return {text:body.text,missing:0,count:2,original:'Hello darkness, my old friend',translation:'',error:''};
                return post(url,body); };
              app.get=async (url)=>{
                if(url==='/api/lyrics/job?id=3') return ++polls < 2
                  ? {id:3,state:'running',stage:'Recognising lyrics',fraction:0.5}
                  : {id:3,state:'done',stage:'',fraction:1,result:{lrc:""" + json.dumps(SUNG) + """,lines:2}};
                return get(url); };
              app.selectMusic('C:/Music/silence.flac');""")
            assert page.wait_for("document.querySelector('.reel-lyrics')?.checkVisibility()", 4)
            page.evaluate("document.querySelector('.reel-lyrics').click()")
            assert page.wait_for("document.querySelector('.lyric-recognize')?.checkVisibility()", 4)
            assert page.evaluate("document.querySelector('.lyric-recognize').textContent") == 'AI 识别'

            # First press: nothing is downloaded; the sheet says how much and the button asks again.
            page.evaluate("document.querySelector('.lyric-recognize').click()")
            assert page.wait_for("app.lyricDraft.asrDownload === 557 && !app.lyricDraft.busy", 4)
            assert page.evaluate("document.querySelector('.lyric-recognize').textContent") == '下载并识别'
            find = "[...document.querySelectorAll('.lyric-sheet .hint')].find(e => e.checkVisibility() && e.textContent.includes('557 MB'))"
            assert page.wait_for(find, 4), page.evaluate("[...document.querySelectorAll('.lyric-sheet .hint')].map(e => e.textContent)")
            hint = page.evaluate(find + ".textContent")
            assert '只下载一次' in hint and '不会上传' in hint
            shot('lyrics-asr-1-ask.png')

            # Second press: the download is allowed, the job is followed and its lines land in the editor.
            page.evaluate("document.querySelector('.lyric-recognize').click()")
            assert page.wait_for("app.lyricDraft.text.includes('Hello darkness') && !app.lyricDraft.busy", 8)
            assert page.evaluate("sent.filter(s => s[0] === '/api/lyrics/recognize').map(s => s[1])") == [
                {'path': 'C:/Music/silence.flac'}, {'path': 'C:/Music/silence.flac', 'download': True}]
            assert page.evaluate("app.lyricDraft.asrDownload") == 0
            assert page.wait_for("document.querySelector('.lyric-sample b')?.textContent === 'Hello darkness, my old friend'", 4)
            shot('lyrics-asr-2-done.png')
            assert page.evaluate('uiErrors') == []
        finally:
            page.close()
