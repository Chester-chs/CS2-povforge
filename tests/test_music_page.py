"""The page's side of finding music: where the kills of the planned video fall, the
ranking of the user's tracks, and the online search that only works while its switch is on."""
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(not shutil.which('node'), reason='Node required')
def test_music_is_ranked_for_the_planned_video_and_searched_only_when_allowed():
    script = r'''
const fs=require('fs'), vm=require('vm'), assert=require('assert'), path=require('path');
let factory;
vm.runInNewContext(['text.js','app.js'].map(f=>fs.readFileSync(path.join(path.dirname(process.argv[2]),f),'utf8')).join(';'), {
 document:{addEventListener:(_,fn)=>fn(),getElementById:()=>({}),documentElement:{},querySelector:()=>({scrollTo:()=>{}})},
 Alpine:{data:(_,fn)=>factory=()=>Object.assign(fn(),{$nextTick:callback=>callback(),$refs:{}})}, navigator:{language:'en'}, window:{addEventListener:()=>{}},
 fetch:async()=>({text:async()=>''}), setTimeout:()=>1, clearTimeout:()=>{}
});
const same=(a,b,why)=>assert.strictEqual(JSON.stringify(a),JSON.stringify(b),why);
function page(prefs={}) {
 const a=factory(), toasts=[];
 a.lang='en'; a.toast=text=>toasts.push(text); a.toasts_=toasts; a.fx={pace:'normal',music:'',game_audio:'keep'}; a.saveFx=()=>{};
 a.prefs={music_recommend:true,music_online:false,music_library:[{path:'a.mp3',name:'A'},{path:'b.mp3',name:'B'},{path:'c.mp3',name:'C'}],...prefs};
 // Two rounds of one player: kills at 10 s and 12 s of a shot paced from 5 to 15, then one at 31 of
 // 30 to 34. Each round opens 10 s before its first kill, as eventWindows gives them (`paced` = the
 // start without the opening): round 1 from 0, round 2 from 21.
 a.reel.content='kill_events'; a.reel.items=[{key:'r1',steamid:'me',round:1},{key:'r2',steamid:'me',round:2},{key:'r1',steamid:'me',round:1}];
 a.itemInfo=()=>({recording_details:{seconds:{me:[40,40]},rounds:[{number:1,end:40},{number:2,end:40}],events:[]}});
 a.eventWindows=item=>item.round===1
   ? [{start:0,paced:5,end:15,events:[{time:10,attacker:'me',victim:'x'},{time:12,attacker:'me',victim:'y'},{time:13,attacker:'x',victim:'me'}]}]
   : [{start:21,paced:30,end:34,events:[{time:31,attacker:'me',victim:'z'}]}];
 return a;
}
async function test() {
 const a=page();
 same(a.musicTimeline,{kills:[10,12,25],total:33},'each round opens 10 s before its first kill and the video stays 8 s after the last; a repeated item and the deaths are left out');
 a.reel.content='duel';
 same(a.musicTimeline,{kills:[10,12,20,22,35,39],total:42},'a duel shows every window twice, the second view without the opening');
 a.reel.content='coop'; assert.strictEqual(a.musicTimeline,null);
 a.reel.content='kills'; a.eventWindows=()=>[];
 same(a.musicTimeline,{kills:[],total:16},'a round without kills still takes its closing seconds');
 a.itemInfo=()=>({}); assert.strictEqual(a.musicTimeline,null,'no timing index, no estimate');

 // Ranking: one request per track, in turn; the best is first and marked.
 const b=page(), asked=[];
 const answers={'a.mp3':{score:0.5,energy:0.2,kills:3,matched:1,bpm:120,start:4,repeats:false,seconds:200},
                'b.mp3':{score:1,energy:0.4,kills:3,matched:3,bpm:128,start:42,repeats:false,seconds:180}};
 b.post=async(url,body)=>{ asked.push([url,body.path,body.kills.length,body.total]);
   if(!answers[body.path]) throw new Error('unreadable'); return answers[body.path]; };
 assert.strictEqual(b.musicRanked,false); same(b.musicShown.map(m=>m.path),['a.mp3','b.mp3','c.mp3']);
 await b.recommendMusic();
 same(asked,[['/api/music/score','a.mp3',3,33],['/api/music/score','b.mp3',3,33],['/api/music/score','c.mp3',3,33]]);
 same(b.musicShown.map(m=>m.path),['b.mp3','a.mp3','c.mp3']); assert.strictEqual(b.musicBest,'b.mp3');
 assert.strictEqual(b.musicFitText('b.mp3'),'3 of 3 kills can land on a beat · about 128 BPM · starting at 0:42');
 assert.strictEqual(b.musicFitText('c.mp3'),'No music could be read from this file.');
 assert.strictEqual(b.musicFitText('unlisted.mp3'),'');
 answers['a.mp3']={...answers['a.mp3'],repeats:true}; await b.recommendMusic();
 assert.ok(b.musicFitText('a.mp3').endsWith('shorter than the video, will loop'));
 // A track nothing matched is never called the best fit.
 const none=page({music_library:[{path:'a.mp3',name:'A'}]});
 none.post=async()=>({score:0,energy:0.1,kills:3,matched:0,bpm:null,start:0,repeats:false,seconds:90});
 await none.recommendMusic(); assert.strictEqual(none.musicBest,'');

 // The plan changed while a track was analysed: its late answer is not kept.
 const c=page(); let release;
 c.post=()=>new Promise(resolve=>release=resolve);
 const running=c.recommendMusic();
 assert.strictEqual(c.musicScoring,true); assert.strictEqual(c.musicScores['a.mp3'].state,'working');
 const before=c.musicPlanKey; c.reel.items=[{key:'r2',steamid:'me',round:2}];
 assert.notStrictEqual(c.musicPlanKey,before);
 release({score:1,energy:1,kills:1,matched:1}); await running;
 same(c.musicScores,{}); assert.strictEqual(c.musicScoring,false);

 // With the switch off nothing is asked; without a plan the user is told why.
 const off=page({music_recommend:false}); off.post=async()=>{throw new Error('must not ask')};
 await off.recommendMusic(); same(off.musicScores,{});
 const empty=page(); empty.reel.items=[]; empty.post=off.post; await empty.recommendMusic();
 same(empty.toasts_,['Choose the clips to record first, then music can be recommended.']);

 // Online search.
 const s=page(); const sent=[];
 s.post=async(url,body)=>{ sent.push([url,body]); if(url==='/api/prefs') return {...s.prefs,...body};
   if(url==='/api/music/search') return {results:[{id:'1',title:'Night Drive',creator:'Some Artist',seconds:185,license:'CC BY 3.0',needs_credit:true,page:'https://www.jamendo.com/track/1',preview:'https://files.example.org/1.mp3'}],page:body.page,pages:3};
   if(url==='/api/music/add') return {prefs:{...s.prefs,music_library:[...s.prefs.music_library,{path:'D:/v/Night Drive.mp3',name:'Night Drive',license:'CC BY 3.0',credit:'credit line',link:'https://www.jamendo.com/track/1'}]},path:'D:/v/Night Drive.mp3'};
   throw new Error('unexpected '+url); };
 s.musicSearch.query='  synthwave '; await s.searchMusic(1);
 same(sent,[],'nothing is sent while the switch is off');
 await s.setMusicSwitch('music_online',true);
 same(sent,[['/api/prefs',{music_online:true}]]); assert.strictEqual(s.prefs.music_online,true);
 await s.searchMusic(2);
 same(sent[1],['/api/music/search',{query:'synthwave',length:'',page:2,wide:false}]);
 assert.strictEqual(s.musicSearch.results.length,1); assert.strictEqual(s.musicSearch.page,2); assert.strictEqual(s.musicSearchNote,'');
 const found=s.musicSearch.results[0];
 assert.strictEqual(s.musicResultLine(found),'Some Artist · 3:05 · CC BY 3.0 · credit required when published');
 assert.strictEqual(s.musicInLibrary(found),false);
 await s.addOnlineMusic(found);
 assert.strictEqual(s.musicInLibrary(found),true); assert.strictEqual(s.fx.music,'D:/v/Night Drive.mp3'); assert.strictEqual(s.musicAdding,'');
 assert.strictEqual(s.musicSourceLine(s.musicLibrary.at(-1)),'Night Drive.mp3 · CC BY 3.0 · credit required when published');
 assert.strictEqual(s.musicSourceLine({path:'C:\\m\\own.mp3'}),'own.mp3');
 // Listening needs an https address and plays in the page's one player.
 const played=[]; s.$refs.musicPreview={getAttribute(){return this.src||null},removeAttribute(){this.src=''},pause(){played.push('pause')},load(){},play(){played.push(this.src);return Promise.resolve()}};
 s.toggleMusicPreview(found); assert.strictEqual(s.musicPreviewing,'1'); same(played,['https://files.example.org/1.mp3']);
 s.toggleMusicPreview(found); assert.strictEqual(s.musicPreviewing,''); same(played.slice(1),['pause']);
 s.toggleMusicPreview({id:'2',preview:'http://plain.example.org/2.mp3'}); assert.strictEqual(s.musicPreviewing,'');
 assert.strictEqual(s.toasts_.at(-1),'This track cannot be played right now.');
 // What went wrong is said in words; an unknown code falls back to a general sentence.
 s.post=async()=>{throw new Error('busy')}; await s.searchMusic(1);
 assert.strictEqual(s.musicSearchNote,'Too many searches. Try again in a minute.'); same(s.musicSearch.results,[]);
 assert.strictEqual(s.musicError(new Error('something new')),'The music catalogue is not answering. Try again later.');
 // Turning the switch off clears what was found.
 s.post=async(url,body)=>({...s.prefs,...body}); s.musicSearch.results=[found]; await s.setMusicSwitch('music_online',false);
 same(s.musicSearch.results,[]); assert.strictEqual(s.musicSearch.state,'idle');
}
test().catch(e=>{console.error(e);process.exit(1)});
'''
    app = Path(__file__).parents[1] / 'povforge' / 'gui' / 'static' / 'app.js'
    result = subprocess.run(['node', '-', str(app)], input=script, capture_output=True, text=True, encoding='utf-8', timeout=20)
    assert result.returncode == 0, result.stderr


def test_every_error_the_music_requests_can_send_has_a_sentence_in_both_languages():
    import re
    from povforge import music_finder
    from povforge.gui import music
    root = Path(__file__).parents[1] / 'povforge'
    codes = set(re.findall(r'"error": "([a-z_]+)"', (root / 'gui' / 'music.py').read_text(encoding='utf-8')))
    codes |= set(re.findall(r'Unavailable\("([a-z_]+)"', Path(music_finder.__file__).read_text(encoding='utf-8')))
    assert {'off', 'offline', 'busy', 'too_large', 'failed'} <= codes and music
    text = (root / 'gui' / 'static' / 'text.js').read_text(encoding='utf-8')
    for code in codes:
        assert len(re.findall(rf'\bmusicErr_{code}:', text)) == 2, code
