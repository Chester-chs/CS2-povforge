"""What an update waits for, said in its sheet: a recording, a check of a finished video or
a demo being read. Before 0.35.1 all three were reported as a recording."""
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from povforge.gui import updater
from povforge.gui.server import App
from test_gui import _release_api


@pytest.mark.parametrize('reason, said', [('recording', 'recording'), ('checking', 'checking'),
                                          ('reading', 'reading'), (True, 'recording')])
def test_the_updater_says_what_it_waits_for(monkeypatch, reason, said):
    _release_api(monkeypatch, updater.DOWNLOADS + "v9.9.9/PovForge-Setup.exe")
    up = updater.Updater("0.8.4", busy=lambda: reason, quit_app=lambda: None)
    up.check()
    st = up.install()
    assert (st["state"], st["error"], st["busy"]) == ("available", "busy", said)
    assert up.check()["busy"] == "", 'a new look forgets the old reason'


def test_the_app_names_the_first_thing_an_update_would_interrupt():
    def app(job=False, checker=False, inspecting=0):
        return SimpleNamespace(job=SimpleNamespace(busy=job), checker=SimpleNamespace(busy=checker), inspecting=inspecting)
    assert App._update_waits_for(app()) == ""
    assert App._update_waits_for(app(inspecting=1)) == "reading"
    assert App._update_waits_for(app(checker=True, inspecting=2)) == "checking"
    assert App._update_waits_for(app(job=True, checker=True, inspecting=1)) == "recording"


@pytest.mark.skipif(not shutil.which('node'), reason='Node required')
def test_the_update_sheet_says_what_it_waits_for():
    script = r'''
const fs=require('fs'), vm=require('vm'), assert=require('assert'), path=require('path');
let factory;
vm.runInNewContext(['text.js','app.js'].map(f=>fs.readFileSync(path.join(path.dirname(process.argv[2]),f),'utf8')).join(';'), {
 document:{addEventListener:(_,fn)=>fn(),getElementById:()=>({}),documentElement:{},querySelector:()=>({scrollTo:()=>{}})},
 Alpine:{data:(_,fn)=>factory=()=>Object.assign(fn(),{$nextTick:callback=>callback(),$refs:{}})}, navigator:{language:'en'}, window:{addEventListener:()=>{}},
 fetch:async()=>({text:async()=>''}), setTimeout:()=>1, clearTimeout:()=>{}
});
async function sheet(lang, answer) {
 const a=factory(); a.lang=lang; a.upd={state:'available',info:{version:'9.9.9',setup:'x'},can_install:true};
 a.post=async()=>answer; await a.installUpdate(); return [a.upd.state, a.upd.error];
}
(async()=>{
 const busy=reason=>({state:'available',error:'busy',busy:reason}), zh=factory();
 zh.lang='zh';
 assert.deepStrictEqual(await sheet('zh',busy('reading')),['error','正在读取 demo，读完再更新。']);
 assert.deepStrictEqual(await sheet('zh',busy('checking')),['error','正在检查成片，检查完再更新。']);
 assert.deepStrictEqual(await sheet('zh',busy('recording')),['error','正在录制，录完再更新。']);
 assert.deepStrictEqual(await sheet('en',busy('reading')),['error',"A demo is being read; update when that's done."]);
 assert.deepStrictEqual(await sheet('zh',busy('')),['error','软件正在忙，稍后再更新。'],'an answer without a reason');
 assert.deepStrictEqual(await sheet('zh',busy('elsewhere')),['error','软件正在忙，稍后再更新。'],'a reason the page does not know');
 assert.deepStrictEqual(await sheet('zh',{state:'available',error:''}),['error',zh.t('upNotStarted')],'not busy: as before');
 console.log('ok');
})().catch(e=>{console.error(e);process.exit(1);});
'''
    app = Path(__file__).resolve().parents[1] / 'povforge' / 'gui' / 'static' / 'app.js'
    result = subprocess.run(['node', '-', str(app)], input=script, capture_output=True, text=True, encoding='utf-8', timeout=20)
    assert result.returncode == 0 and result.stdout.strip() == 'ok', result.stderr
