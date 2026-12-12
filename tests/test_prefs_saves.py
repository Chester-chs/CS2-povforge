"""Settings are saved one request at a time, in the order they were changed.

Moving two sliders quickly used to send two saves at once. The local server answers
them on separate threads, so the older one could be stored and answered last: the
page then showed, and the server kept, the value from before the second slider moved.
"""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(not shutil.which('node'), reason='Node required')
def test_two_sliders_moved_quickly_keep_both_values():
    script = r'''
const fs=require('fs'), vm=require('vm'), assert=require('assert'), path=require('path');
let factory;
vm.runInNewContext(['text.js','app.js'].map(f=>fs.readFileSync(path.join(path.dirname(process.argv[2]),f),'utf8')).join(';'), {
 document:{addEventListener:(_,fn)=>fn(),getElementById:()=>({}),documentElement:{},querySelector:()=>({scrollTo:()=>{}})},
 Alpine:{data:(_,fn)=>factory=()=>Object.assign(fn(),{$nextTick:callback=>callback(),$refs:{}})}, navigator:{language:'en'}, window:{addEventListener:()=>{}},
 fetch:async()=>({text:async()=>''}), setTimeout:(fn)=>{fn();return 1}, clearTimeout:()=>{}
});
const tick=()=>new Promise(r=>setImmediate(r));
async function test() {
 const server={popup_radius:14, glass_transparency:0, appearance:'auto', lang:'en',
               music_library:[{path:'C:/Music/a.mp3',name:'A'}], reel_fx:{music:'x'}, fx_presets:[], demo_order:['C:/a.dem'], mode_order:[]};
 const a=factory(), calls=[], sent=[];
 let most=0;
 a.applyTheme=()=>{};
 a.prefs=JSON.parse(JSON.stringify(server));
 a.post=(url,body)=>new Promise(resolve=>{ calls.push({body,resolve}); sent.push(body); most=Math.max(most,calls.length); });
 const radius=a.saveAppearanceValue('popup_radius',24);
 const glass=a.saveAppearanceValue('glass_transparency',60);
 await tick();
 // The threaded server may store and answer the newer of two waiting requests first.
 while (calls.length) {
   const call=calls.length>1 ? calls.pop() : calls.shift();
   Object.assign(server,call.body);
   call.resolve(JSON.parse(JSON.stringify(server)));
   await tick(); await tick();
 }
 await Promise.all([radius,glass]);
 assert.strictEqual(most,1,'one save at a time');
 assert.strictEqual(server.glass_transparency,60,'the server keeps the last change');
 assert.strictEqual(server.popup_radius,24);
 assert.strictEqual(a.prefs.glass_transparency,60,'the page shows the last change');
 assert.strictEqual(a.prefs.popup_radius,24);
 assert.strictEqual(Object.keys(a.appearanceDraft).length,0,'no slider is left waiting');
 // A full save never sends the parts other requests own: the match order, the music,
 // the reel style and the saved styles.
 for (const body of sent) for (const key of ['demo_order','mode_order','music_library','reel_fx','fx_presets'])
   assert.ok(!(key in body), key);
 // A state poll that arrives while a save is under way does not put older values back.
 let answer;
 a.post=(url,body)=>new Promise(resolve=>{ answer=()=>resolve({...server,...body}); });
 a.get=async()=>({version:'0',prefs:{...server,lang:'zh'},setup:{},job:{},queue:{items:[]},auto:null});
 a.prefs.lang='en';
 const saving=a.savePrefs();
 await tick();
 await a.refresh();
 assert.strictEqual(a.prefs.lang,'en','a poll during a save keeps the change being saved');
 answer(); await saving;
 assert.strictEqual(a.prefs.lang,'en');
 await a.refresh();
 assert.strictEqual(a.prefs.lang,'zh','once saved, polls show the server again');
 // Rapid keyboard reorders: a failed old request cannot undo the next, a final
 // failure restores the most recent order that actually reached the server.
 const writes=[];
 a.post=async (url,body)=>{ writes.push(body.mode_order); if(writes.length!==2) throw new Error('offline'); };
 a.toast=()=>{};
 a.moveMode('kills','match');
 a.moveMode('auto','kills');
 await a.modeSave;
 assert.strictEqual(writes[0][0],'kills');
 assert.strictEqual(writes[1][0],'auto');
 assert.strictEqual(a.sidebarModes[0].value,'auto');
 a.setModeOrder([]);
 await a.modeSave;
 assert.strictEqual(a.sidebarModes[0].value,'auto');
 console.log('ok');
}
test().catch(e=>{console.error(e);process.exit(1)});
'''
    result = subprocess.run(['node', '-', str(ROOT / 'povforge/gui/static/app.js')], input=script,
                            capture_output=True, text=True, encoding='utf-8')
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip().endswith('ok')
