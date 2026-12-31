"""Exercise the page's actual polling code with deterministic clocks and fake APIs."""
import shutil
import subprocess
from pathlib import Path

import pytest

from povforge import cdp
from test_workspace_browser import workspace_site


_HARNESS = r"""
const fs = require('fs'), vm = require('vm'), assert = require('assert').strict;
const path = require('path');
const timers = new Map(), calls = [], watches = [];
let factory, respond, serial = 0;
const state = () => ({
  prefs:{lang:'en', notes_seen:true, folders_set:true, demo_order:['one.dem']},
  setup:{cs2:true, hlae:true, ffmpeg:true}, job:{state:'idle', lines:[]},
  queue:{items:[], paused:false}, screen:[1920,1080], sizes:['1080'],
  effects:{defaults:{}, presets:{}}, auto:{enabled:false, recent:[]}
});
vm.runInNewContext(['text.js','app.js'].map(
  name => fs.readFileSync(path.join(process.argv[2],name),'utf8')).join(';'), {
  document:{addEventListener:(_,fn)=>fn(), getElementById:()=>({}), documentElement:{}},
  Alpine:{data:(_,fn)=>factory=fn}, navigator:{language:'en'}, window:{addEventListener:()=>{}},
  AbortController, setTimeout(fn,ms) {timers.set(++serial,{fn,ms}); return serial;},
  clearTimeout(id) {timers.delete(id);},
  async fetch(url, options = {}) {
    if (url.endsWith('icons.svg')) return {text:async()=>''};
    calls.push(url);
    return respond(url,options);
  }
});
const app = factory(), yieldTurn = () => new Promise(resolve=>setImmediate(resolve));
app.$watch = key => watches.push(key);
app.applyTheme = () => {};
function nextTimer() {
  const [[id,{fn,ms}]] = [...timers].sort((a,b)=>a[1].ms-b[1].ms);
  timers.delete(id);
  assert.ok(ms>0 && Number.isFinite(ms));
  return fn();
}
function stalled({signal}) {
  return new Promise((_,reject) => signal?.addEventListener('abort',()=>reject(signal.reason)));
}
function answer(data) {return {ok:true, json:async()=>data};}
"""


def run_page(script):
    if not shutil.which('node'):
        pytest.skip('Node required')
    static = Path(__file__).parents[1] / 'povforge/gui/static'
    script = _HARNESS + '\n(async()=>{\n' + script + """
      console.log('finished');
    })().catch(error=>{console.error(error);process.exitCode=1;});
    """
    result = subprocess.run(['node', '-', str(static)], input=script, text=True,
                            encoding='utf-8', capture_output=True, timeout=15)
    assert result.returncode == 0, result.stderr
    assert 'finished' in result.stdout, 'the page was left waiting with no timer'


def test_startup_recovers_and_only_initializes_once():
    run_page(r"""
    let attempts = 0;
    respond = (url,options) => {
      if (url === '/api/library') return answer({items:[]});
      if (url === '/api/demos/refresh') return answer({demos:[{path:'one.dem'}]});
      assert.equal(url, '/api/state');
      if (++attempts === 1) throw new Error('not ready');
      if (attempts === 2) return stalled(options);
      if (attempts === 3) return {ok:false, json:async()=>({error:'unavailable'})};
      return answer(state());
    };
    await app.boot();
    assert.equal(app.booted,false);
    assert.equal(timers.size,1);
    const blocked = nextTimer();
    await yieldTurn();
    assert.equal(timers.size,1,'one deadline and no overlapping poll');
    nextTimer();
    await blocked;
    await nextTimer();
    assert.equal(app.offline,true);
    await nextTimer();
    await yieldTurn();
    assert.equal(app.booted,true);
    assert.equal(app.lang,'en');
    assert.equal(app.demoOrder[0],'one.dem');
    assert.equal(app.demos.length,1);
    assert.equal(app.offline,false);
    assert.equal(app.failures,0);
    await nextTimer();
    assert.equal(attempts,5);
    assert.equal(calls.filter(url=>url==='/api/demos/refresh').length,1);
    assert.equal(watches.filter(key=>key==='job.lines').length,1);
    assert.equal(timers.size,1);
    """)


@pytest.mark.parametrize('extract', [False, True])
def test_library_body_timeout_releases_controls_and_allows_retry(extract):
    run_page('const extract = ' + str(extract).lower() + r""";
    app.demos = [{path:'previous.dem'}];
    respond = (url,options) => ({ok:true, json:()=>stalled(options)});
    const waiting = app.loadDemos(extract);
    await yieldTurn();
    assert.equal(timers.size,1,'the deadline must include the response body');
    nextTimer();
    await waiting;
    assert.ok(app.libraryError);
    assert.equal(app.demosLoaded,true);
    assert.equal(app.libraryRefreshing,false);
    assert.equal(app.demos[0].path,'previous.dem');
    assert.equal(calls.length,1,'no automatic extraction retry');
    respond = () => answer({demos:[{path:'new.dem'}],issues:[]});
    await app.loadDemos(true);
    assert.equal(app.demos[0].path,'new.dem');
    assert.equal(app.libraryError,'');
    assert.equal(timers.size,0);
    """)


def test_unchanged_polls_keep_reactive_objects_and_local_changes_are_compared():
    run_page(r"""
    app.get = async()=>state();
    await app.refresh();
    const keys = ['prefs','setup','job','queue','screen','sizes','fxMeta','auto'];
    const previous = keys.map(key=>app[key]);
    await app.refresh();
    const changed = keys.filter((key,i)=>app[key]!==previous[i]);
    assert.deepEqual(changed, [],'unchanged polls replaced '+changed.join(', '));
    app.prefs.lang = 'zh';
    app.get = async()=>({...state(),queue:{items:[{id:1}],paused:false}});
    await app.refresh();
    assert.equal(app.prefs.lang,'en','compare with the current view, including local edits');
    assert.equal(app.queue.items[0].id,1);
    assert.equal(app.job,previous[2]);
    """)


def test_stale_state_cannot_undo_a_newer_poll_or_queue_action():
    run_page(r"""
    const pending = [];
    app.get = () => new Promise(resolve=>pending.push(resolve));
    const first = app.refresh(), second = app.refresh();
    pending[1]({...state(), version:'new', job:{state:'running'},queue:{items:[{id:1}]}});
    await second;
    pending[0]({...state(), version:'old'});
    await first;
    assert.equal(app.version,'new');
    assert.equal(app.job.state,'running');
    const third = app.refresh();
    app.post = async()=>({state:'cancelled', queue:{items:[]}});
    await app.cancel();
    pending[2]({...state(),version:'latest',job:{state:'running'},queue:{items:[{id:1}]}});
    await third;
    assert.equal(app.version,'latest');
    assert.equal(app.job.state,'cancelled');
    assert.equal(app.queue.items.length,0);
    """)


def test_job_poll_continues_during_video_checks_and_respects_cancellation():
    run_page(r"""
    respond = url=>answer(url==='/api/library' ? {items:[]} : state());
    app.loadDemos = () => {};
    await app.boot();
    app.job = {state:'running'};
    app.videosOpen = true;
    app.libraryVideos = [{quality:{state:'checking'}}];
    let finishJob;
    respond = (url, options) => url==='/api/library' ? stalled(options)
        : new Promise(resolve=>finishJob=()=>resolve(answer({state:'running',queue:{items:[{id:1}]}})));
    const tick = nextTimer();
    finishJob();
    await yieldTurn();
    assert.equal(timers.size,2,'a slow video scan must not hold the next job poll');
    await tick;
    const later = nextTimer();
    assert.equal(calls.at(-1),'/api/job');
    app.post = async()=>({state:'cancelled',queue:{items:[]}});
    await app.cancel();
    finishJob();
    await later;
    assert.equal(app.job.state,'cancelled');
    assert.equal(app.queue.items.length,0);
    assert.equal(calls.filter(url=>url==='/api/library').length,2,'one initial read and one scan');
    """)


@pytest.mark.parametrize('get_first', [True, False])
def test_second_video_check_survives_previous_library_read(get_first):
    run_page('const getFirst = ' + str(get_first).lower() + r""";
    const videos = (first, second) => ({items:[
      {path:'A.mp4',quality:{state:first}}, {path:'B.mp4',quality:{state:second}}
    ]});
    let snapshot = videos('checking','unavailable');
    respond = url=>answer(url==='/api/library' ? snapshot : state());
    app.loadDemos = () => {};
    await app.boot();
    await yieldTurn();
    app.videosOpen = true;
    let finishGet, finishPost;
    respond = url=>{
      if (url === '/api/library/check') return new Promise(r=>finishPost=()=>r(answer({accepted:true})));
      if (url === '/api/library' && !finishGet)
        return new Promise(r=>finishGet=()=>r(answer(videos('ok','unavailable'))));
      return answer(url==='/api/library' ? snapshot : state());
    };
    const old = app.loadVideos();
    const submit = app.checkVideo(app.libraryVideos[1]);
    snapshot = videos('ok','checking');
    if (getFirst) {finishGet(); await old; finishPost(); await submit;}
    else {finishPost(); await submit; finishGet(); await old;}
    await yieldTurn();
    assert.equal(app.libraryVideos[1].quality.state,'checking');
    assert.equal(app.videosLoading,false);
    snapshot = videos('ok','warning');
    await nextTimer();
    await yieldTurn();
    assert.equal(app.libraryVideos[1].quality.state,'warning');
    const reads = calls.filter(url=>url==='/api/library').length;
    await nextTimer();
    assert.equal(calls.filter(url=>url==='/api/library').length,reads,'polling stops once both checks finish');
    assert.equal(calls.filter(url=>url==='/api/library/check').length,1);
    """)


@pytest.mark.parametrize('outcome', ['success', 'timeout', 'read-error', 'picker-cancel'])
def test_downloads_during_library_work_are_coalesced_into_one_read(outcome):
    run_page("const outcome = '" + outcome + "';" + r"""
    const server = state();
    let finish, writes = 0, reads = 0;
    app.booted = true;
    app.demos = [{path:'previous.dem'}];
    app.get = async url=>{
      if (url === '/api/state') return JSON.parse(JSON.stringify(server));
      assert.equal(url,'/api/demos');
      reads++;
      if (outcome === 'read-error') throw new Error('current scan failed');
      return [{path:'download.dem'}];
    };
    app.post = url=>{
      assert.equal(url,outcome==='picker-cancel' ? '/api/browse' : '/api/demos/refresh');
      writes++;
      return new Promise((resolve,reject)=>finish=()=>{
        if (outcome==='timeout') return reject(Object.assign(new Error(),{name:'AbortError'}));
        if (outcome==='picker-cancel') return resolve({paths:[]});
        resolve({demos:[{path:'archive.dem'}],issues:[{archive:'damaged.zip'}]});
      });
    };
    await app.refresh();
    const work = outcome==='picker-cancel' ? app.browse() : app.loadDemos(true);
    for (const name of ['first','second']) {
      server.auto.recent.push({name,state:'done'});
      await app.refresh();
    }
    assert.equal(reads,0,'do not interrupt the picker or archive scan');
    finish(); await work;
    await yieldTurn();
    assert.equal(app.libraryRefreshing,false);
    assert.equal(reads,1);
    if (outcome==='read-error') {
      assert.equal(app.demos[0].path,'archive.dem');
      assert.equal(app.libraryError,'current scan failed');
    } else assert.equal(app.demos[0].path,'download.dem');
    if (outcome==='timeout') assert.equal(app.libraryError,app.t('libraryTimeout'));
    if (outcome==='success') assert.equal(app.libraryIssues[0].archive,'damaged.zip');
    await app.refresh();
    assert.equal(reads,1);
    assert.equal(writes,1);
    """)


def test_library_filename_lookup_uses_one_index_and_preserves_duplicate_labels():
    run_page(r"""
    let reads = 0;
    const rows = Array.from({length:300},(_,i)=>({
      get path() {reads++; return 'C:/Match/test-' + i + '.dem';}, name:'display ' + i
    }));
    rows.push({path:'D:\\other\\TEST-0.dem',name:'duplicate'});
    app.setDemoRows(rows);
    const labels = app.demos.map(d=>app.sourceFilename(d.path,app.demos,d.name));
    assert.ok(reads < rows.length*10,'a row must not read the whole library: '+reads);
    assert.equal(labels[0],'C:/Match/test-0.dem');
    assert.equal(labels.at(-1),'D:\\other\\TEST-0.dem');
    assert.equal(labels[1],'display 1');
    assert.equal(app.sourceFilename('D:/draft/test-1.dem',app.demos),'D:/draft/test-1.dem');
    assert.equal(app.sourceFilename(rows[0].path,[rows[0]]),'test-0.dem');
    app.setDemoRows(rows.slice(0,-1));
    assert.equal(app.sourceFilename(rows[0].path,app.demos,rows[0].name),'display 0');
    const previous = app.demos;
    app.setDemoRows(JSON.parse(JSON.stringify(previous)));
    assert.equal(app.demos,previous,'an unchanged scan must not recreate every row');
    """)


@pytest.mark.skipif(cdp.find_browser() is None, reason='Chromium required')
def test_page_recovers_after_failed_first_poll_and_disambiguates_matches(workspace_site):
    url, state = workspace_site
    state['demos'] = [
        {'path': 'C:/one/a.dem', 'name': 'a.dem'},
        {'path': 'D:/two/A.dem', 'name': 'A.dem'},
        {'path': 'D:/two/b.dem', 'name': 'Game B'},
    ]
    with cdp.Browser() as browser:
        page = browser.page()
        try:
            page.call('Page.enable')
            page.call('Page.addScriptToEvaluateOnNewDocument', source="""
                window.failures = []; window.reads = 0; window.scans = 0;
                window.addEventListener('error', e=>failures.push(e.message));
                window.addEventListener('unhandledrejection', e=>failures.push(String(e.reason)));
                const originalFetch = window.fetch.bind(window);
                window.fetch = (url,options) => {
                  if (url === '/api/state' && ++reads === 1) return Promise.reject(new Error('starting'));
                  if (url === '/api/demos/refresh') scans++;
                  return originalFetch(url,options);
                };
            """)
            page.call('Page.navigate', url=url)
            assert page.wait_for("window.reads >= 2 && document.querySelectorAll('.demo-filename').length === 3", 20)
            assert page.evaluate("[...document.querySelectorAll('.demo-filename')].map(el=>el.textContent)") == [
                'C:/one/a.dem', 'D:/two/A.dem', 'Game B']
            assert page.evaluate("""(async()=>{
              const app = Alpine.$data(document.body);
              const job=app.job, prefs=app.prefs, demos=app.demos;
              await app.refresh();
              await app.loadDemos();
              await Alpine.nextTick();
              return [app.booted, app.offline, job===app.job, prefs===app.prefs, demos===app.demos, scans, failures];
            })()""", await_promise=True) == [True, False, True, True, True, 1, []]
        finally:
            page.close()
