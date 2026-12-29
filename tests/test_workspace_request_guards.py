"""Delayed UI requests must not record an earlier selection or restore old permissions."""
import json
import shutil
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

from povforge.gui import server
from test_gui_security import http_app, session_token  # noqa: F401


@pytest.mark.parametrize('operation', ['setup', 'lyrics'])
def test_update_waits_for_work_that_needs_the_app(monkeypatch, operation):
    from povforge.lyric_video import JOBS
    monkeypatch.setattr(JOBS, 'busy', lambda: operation == 'lyrics')
    app = SimpleNamespace(job=SimpleNamespace(busy=False), inspecting=0,
                          setup=SimpleNamespace(installing='hlae' if operation == 'setup' else ''))
    assert server.App._update_waits_for(app) == operation


def test_cannot_enable_external_control_or_overwrite_preferences_on_failed_save(http_app, monkeypatch):
    app, _, _, request = http_app
    prefs = app.prefs
    prefs.update(record_fps=60, agent_access=False, agent_http=False, music_online=False, commentary_review=True)
    before = prefs.copy()
    changes = dict(record_fps=144, agent_access=True, agent_http=True, music_online=True, commentary_review=False)
    calls = []
    app.agent = SimpleNamespace(sync=lambda: calls.append(prefs['agent_access']))

    def fail(_):
        raise OSError('disk full')

    monkeypatch.setattr(server, 'save_prefs', fail)
    status, _ = request('/api/prefs', 'POST', {'X-Povforge-Token': session_token(request)}, json.dumps(changes))
    assert status == 500 and not calls
    assert app.prefs is prefs and prefs == before


def test_profile_save_cannot_restore_permissions_revoked_in_another_window(monkeypatch):
    from povforge import record_profiles
    from povforge.gui.prefs import _PREFS_WRITE_LOCK

    profile_row = {"name": "one", "mode": "match"}
    app = SimpleNamespace(prefs=dict(agent_access=True, music_online=True, record_profiles=[profile_row]))
    writes = []
    monkeypatch.setattr(server, "save_prefs", lambda data: writes.append(dict(data)))
    handler = server.make_handler(app)

    def post(path, body):
        request = handler.__new__(handler)
        request.path, request.headers = path, {}
        request._same_origin = lambda: True
        request._body_length = lambda: 1
        request._body = lambda: body
        request._json = lambda data: data
        return request.do_POST()

    removing, proceed = threading.Event(), threading.Event()
    remove = record_profiles.remove

    def delayed_remove(prefs, name):
        remove(prefs, name)
        removing.set()
        assert proceed.wait(5)

    monkeypatch.setattr(record_profiles, "remove", delayed_remove)
    with ThreadPoolExecutor(max_workers=1) as pool:
        profile = pool.submit(post, "/api/profiles/remove", {"name": "one"})
        try:
            assert removing.wait(5)
            # If the profile owns the write lock, let it commit before the second window.
            # Otherwise exercise a revocation between its snapshot and its write.
            if _PREFS_WRITE_LOCK.acquire(blocking=False):
                _PREFS_WRITE_LOCK.release()
            else:
                proceed.set()
            post("/api/prefs", {"agent_access": False, "music_online": False})
        finally:
            proceed.set()
        profile.result(timeout=5)
    assert len(writes) == 2
    for prefs in (app.prefs, writes[-1]):
        assert prefs["agent_access"] is False and prefs["music_online"] is False
        assert prefs["record_profiles"] == []


def test_preference_read_error_never_arms_a_watcher_or_breaks_launch(tmp_path, monkeypatch):
    monkeypatch.setenv('POVFORGE_STATE', str(tmp_path))
    server.save_prefs(dict(assistant_provider=[], auto_mm=True, auto_mm_since="bad", auto_mm_folder=[],
                           agent_access=1, player_folders=["stale"], demo_folders="not a list", output=None,
                           folders_set=True, record_fps=120))
    loaded = server.load_prefs()
    assert loaded["record_fps"] == 120 and isinstance(loaded["assistant_provider"], str)
    assert not loaded["auto_mm"] and not loaded["agent_access"]
    assert not loaded["folders_set"] and isinstance(loaded["output"], str)
    assert isinstance(loaded["demo_folders"], list) and loaded["player_folders"] == {}


def test_private_error_detail_is_not_returned_to_automated_clients(http_app, monkeypatch, capsys):
    from povforge.agent import service
    app, _, _, request = http_app
    app.agent = SimpleNamespace(enabled=lambda: True, token='local-fixture')

    def fail(*a, **kw):
        raise RuntimeError("private diagnostic for the local log only")

    monkeypatch.setattr(service, "call", fail)
    status, body = request('/agent/v1/status', 'POST', {'Authorization': 'Bearer local-fixture'}, '{}')
    assert status == 500 and b'private diagnostic' not in body
    assert 'private diagnostic' not in capsys.readouterr().out


@pytest.mark.parametrize('api,header', [('/agent/v1/status','Authorization'),('/api/prefs','X-Povforge-Token')])
def test_invalid_token_encoding_is_a_normal_refusal(http_app, api, header):
    app, _, _, request = http_app
    app.agent = SimpleNamespace(enabled=lambda: True, token='local-fixture')
    assert request(api, 'POST', {header:'Bearer \xff'})[0] == 403


@pytest.mark.skipif(not shutil.which("node"), reason="Node required")
@pytest.mark.parametrize("scenario", ["unrelated", "library", "match", "rounds", "batch", "search",
                                      "search-failed-save", "search-toggle", "search-refresh"])
def test_frontend_delayed_replies(scenario):
    script = r"""
const fs=require("fs"), vm=require("vm"), assert=require("assert"), path=require("path");
let make;
vm.runInNewContext(['text.js','app.js'].map(f=>fs.readFileSync(path.join(process.argv[2],f),'utf8')).join(';'), {
 document:{addEventListener:(_,fn)=>fn(),getElementById:()=>({}),documentElement:{},querySelector:()=>null},
 Alpine:{data:(_,fn)=>make=()=>Object.assign(fn(),{$nextTick:cb=>cb(),$refs:{}})}, navigator:{language:'en'},
 window:{addEventListener:()=>{}},crypto:{randomUUID:()=>'id'},setTimeout:()=>1, clearTimeout:()=>{}
});
const a=make(), requests=[];
a.toast=()=>{};
a.post=async(url,body)=>{requests.push([url,body]);return {queue:{items:[]}}};
let reply;
const waiting=new Promise(r=>reply=r);
async function run(which){
  if(which==='unrelated'){
    a.prefs={agent_access:true,agent_http:true,agent_http_port:12345,music_online:true,music_recommend:true,lang:"zh"};
    await a.savePrefs();
    for(const key of ['agent_access','agent_http','agent_http_port','music_online','music_recommend'])
      assert.ok(!(key in requests[0][1]),key);
    assert.strictEqual(requests[0][1].lang,'zh');
  }else if(which==='library'){
    a.get=()=>waiting;
    const old=a.loadVideos();
    a.get=async()=>({items:[{path:'latest.mp4'}],free_bytes:123});
    await a.loadVideos();
    reply({items:[{path:'old.mp4'}],free_bytes:0});await old;
    assert.strictEqual(a.libraryVideos[0].path,'latest.mp4');
    assert.strictEqual(a.videoFreeBytes,123);
  }else if(which.startsWith('search')){
    a.prefs={music_online:true};
    a.musicSearch.query='first';a.post=()=>waiting;
    const old=a.searchMusic();
    const html=fs.readFileSync(path.join(process.argv[2],'index.html'),'utf8');
    const lengthButton=html.match(/<button [^>]*:aria-checked="musicSearch.length === o"[^>]*>/)[0];
    const disabled=lengthButton.match(/:disabled="([^"]+)"/)[1];
    assert.strictEqual(vm.runInNewContext(disabled,{musicSearch:a.musicSearch}),true);
    a.post=async(_,body)=>({...a.prefs,...body});
    if(which==='search-failed-save'){
      a.post=async()=>{throw new Error('save failed')};
      await a.setMusicSwitch('music_online',false);
    }else if(which==='search-toggle'){
      await Promise.all([a.setMusicSwitch('music_online',false),a.setMusicSwitch('music_online',true)]);
    }else if(which==='search-refresh'){
      a.musicPreviewing='online';
      a.get=async()=>({prefs:{music_online:false}});await a.refresh();
      assert.strictEqual(a.musicPreviewing,'');
      a.get=async()=>({prefs:{music_online:true}});await a.refresh();
    }else{
      await a.setMusicSwitch('music_online',false);
      await a.setMusicSwitch('music_online',true);
    }
    assert.strictEqual(a.prefs.music_online,true);
    assert.strictEqual(a.musicSearch.state,'idle');
    assert.strictEqual(vm.runInNewContext(disabled,{musicSearch:a.musicSearch}),false);
    a.musicSearch.query='second';a.post=async()=>({results:['new'],page:1,pages:1});await a.searchMusic();
    reply({results:['old'],page:1,pages:1});await old;
    assert.strictEqual(a.musicSearch.results[0],'new');
  }else{
    a.checkRecording=()=>waiting;
    a.demo={path:'one.dem',map_pretty:'Mirage'};
    a.player={steamid:'1',name:'One'};a.chosenRounds=[1,2];a.customRounds=true;
    if(which==='batch'){
      Object.defineProperty(a,'batchReady',{value:true});
      a.matchBatch={sources:[{path:'one.dem',steamid:'1',info:{map_pretty:'Mirage'}}]};
      a.playerIn=(_,id)=>({name:id});
      const pending=a.queueMatchBatch();a.matchBatch.sources[0].steamid='2';
      reply(true);await pending;
    }else{
      const pending=a.start(true);
      if(which==='rounds') a.chosenRounds.pop(); else a.player={steamid:'2',name:'Two'};
      reply(true);await pending;
    }
    assert.strictEqual(requests.length,0, 'must not queue after selection changed');
  }
}
run(process.argv[3]).catch(e=>{console.error(e);process.exitCode=1});
"""
    static = Path(__file__).resolve().parents[1] / "povforge/gui/static"
    result = subprocess.run(["node", "-", str(static), scenario], input=script, capture_output=True,
                            text=True, encoding="utf-8", timeout=25)
    assert result.returncode == 0, result.stdout + result.stderr
