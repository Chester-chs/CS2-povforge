"""Exercise commentary inputs without downloading a video, choosing real files or starting CS2."""
import shutil
import subprocess
from pathlib import Path

import pytest

from povforge import cdp, effects
from test_workspace_browser import workspace_site


@pytest.mark.skipif(not shutil.which("node"), reason="Node required")
def test_full_round_grouping_order_elapsed_times_and_payload():
    script = r"""
const fs=require('fs'), vm=require('vm'), path=require('path'), assert=require('assert');
let factory;
vm.runInNewContext(['text.js','commentary.js','app.js'].map(f=>fs.readFileSync(path.join(process.argv[1],f),'utf8')).join(';'), {
  document:{addEventListener:(_,fn)=>fn()}, Alpine:{data:(_,fn)=>factory=fn}, URLSearchParams
});
(async()=>{
  const app=factory(), sent=[], checked=[];
  const player={steamid:'a',name:'NiKo',rounds_k:Array(12).fill(0),rounds_event_k:Array(12).fill(0)};
  const rows=Array.from({length:12},(_,i)=>({number:i+1,end:100,result:95,buy_before:20,buy_seconds:20,offset:i*120}));
  rows[11].buy_seconds=0;rows[11].highlight_end=96;rows[11].end=490;
  const info={path:'m.dem',rounds:12,teams:[{players:[player]}],recording_details:{
    rounds:rows,events:[],pov_seconds:{a:Array(12).fill(3)}}};
  app.closeVideo=app.scrollContentTop=app.toast=()=>{};
  app.lang='zh';app.fx={};app.demo=info;app.player=player;
  app.post=async(url,body)=>{assert.strictEqual(url,'/api/queue/add-reel');sent.push(body);return {state:'idle',queue:{paused:false}}};
  app.checkRecording=async body=>{checked.push(body.items);return true};
  app.openReel(true,'commentary');
  app.setCommentaryUrl('https://bilibili.com/video/BV1234567890');
  assert.ok(!app.reel.items.length && app.reelGrids[0].rounds.every(r=>r.usable));
  const pick=(...ns)=>ns.forEach(n=>app.toggleReelRound(app.reelGrids[0].rounds[n-1].c));
  const clear=()=>app.pickReelRounds(app.reelGrids[0],'none');
  const shape=()=>JSON.stringify(app.commentarySegments().map(item=>[item.round,item.end_round??item.round]));
  const edit=()=>{app.startReel(false);return app.commentaryEditor.rows};
  pick(10,8,9);
  assert.strictEqual(shape(),'[[8,10]]');
  assert.strictEqual(app.reelEstimate.seconds,360);
  assert.strictEqual(app.reelEstimate.segments,1);
  assert.strictEqual(edit()[0].offset,240);
  await app.confirmCommentaryEditor();
  const first=sent[0].items[0];
  assert.ok(sent[0].items.length===1 && first.mode==='kills' && first.round===8 && first.end_round===10);
  assert.ok(!['cut_start','cut_end','keep_outro','commentary_start'].some(k=>k in first));
  assert.strictEqual(JSON.stringify(checked[0]),JSON.stringify(sent[0].items));
  let [row]=edit();
  row.start='0:52.70'; row.end='1:35';
  // Local end is before local start, but two full rounds elapsed in between.
  assert.strictEqual(app.commentaryTiming(row).to,260);
  assert.ok(!app.commentaryReview().invalid);
  await app.confirmCommentaryEditor();
  assert.ok(sent[1].items[0].cut_start===62.3 && sent[1].items[0].cut_end===20);
  assert.strictEqual(app.reelEstimate.seconds,260-62.3);
  [row]=edit();row.end='';row.keepOutro=true;row.outroSeconds='18';
  await app.confirmCommentaryEditor();
  assert.strictEqual(app.reelEstimate.seconds,240+100+18-62.3);
  assert.ok(sent[2].items[0].keep_outro && sent[2].items[0].outro_seconds===18);
  [row]=edit();app.setCommentaryClock(row,true);row.broadcastStart='18:35.42';row.broadcastEnd='19:46.77';
  await app.confirmCommentaryEditor();
  assert.ok(Math.abs(app.reelEstimate.seconds-71.35)<1e-7);
  assert.ok(sent[3].items[0].end_round===10 && !('keep_outro' in sent[3].items[0]));
  app.moveReelItem(2,-1);
  assert.strictEqual(shape(),'[[8,8],[10,10],[9,9]]');
  assert.ok(edit().every(row=>!row.broadcast && !row.start));
  app.closeCommentaryEditor();
  app.moveReelItem(1,-1);
  assert.strictEqual(shape(),'[[10,10],[8,9]]');
  app.recompute();
  assert.strictEqual(shape(),'[[10,10],[8,9]]');
  info.teams[0].players.push({...player,name:'Second player',steamid:'b'});
  app.reel.steamid='b';app.recompute();
  assert.ok(!app.reel.items.length);
  pick(8,9,10);
  assert.strictEqual(shape(),'[[8,10]]');
  assert.ok(edit().every(row=>!row.broadcast && !row.start));app.closeCommentaryEditor();
  app.reel.steamid='a';app.recompute();
  assert.strictEqual(shape(),'[[10,10],[8,9]]','restoring a player restores their explicit order');
  clear();pick(7,1,5);
  assert.strictEqual(shape(),'[[1,1],[5,5],[7,7]]');
  pick(6);
  assert.strictEqual(shape(),'[[1,1],[5,7]]');
  assert.strictEqual(app.reelEstimate.seconds,480);
  rows[6].offset+=2.5;
  assert.strictEqual(app.reelEstimate.seconds,482.5);
  delete rows[6].offset;
  assert.strictEqual(app.reelEstimate.seconds,480);
  assert.strictEqual(edit().length,2);
  await app.confirmCommentaryEditor();
  assert.ok(!('end_round' in sent[4].items[0]) && sent[4].items[1].end_round===7);
  clear();pick(12);
  assert.strictEqual(app.reelEstimate.seconds,116);
  [row]=edit();assert.strictEqual(row.outroBlock,'commentaryNoBuy');
  assert.strictEqual(row.max,96);assert.strictEqual(row.startMax,96);
  app.switchCommentaryUnit(row,false);
  row.end='96.01';assert.ok(app.commentaryReview().invalid);
  row.start='95.75';row.end='96';assert.ok(!app.commentaryReview().invalid);
  app.closeCommentaryEditor();
  clear();
  assert.strictEqual(app.reel.items.length,0);
  app.pickReelRounds(app.reelGrids[0],'all');
  assert.strictEqual(shape(),'[[1,12]]');
  [row]=edit();assert.strictEqual(row.startMax,100);assert.strictEqual(row.max,96);
  app.switchCommentaryUnit(row,false);row.end='110';assert.ok(app.commentaryReview().invalid);
  app.closeCommentaryEditor();clear();pick(12);
  app.setCommentaryUrl('');
  assert.strictEqual(shape(),'[[12,12]]');
  await app.startReel(false);
  assert.strictEqual(sent.length,5);
})().catch(e=>{console.error(e);process.exitCode=1});
"""
    static = Path(__file__).resolve().parents[1] / "povforge" / "gui" / "static"
    subprocess.run(["node", "-e", script, str(static)], check=True, timeout=30)


@pytest.mark.skipif(not shutil.which("node"), reason="Node required")
def test_broadcast_editor_preview_and_draft_isolation():
    script = r"""
const fs = require('fs'), vm = require('vm'), path = require('path'), assert = require('assert');
let factory, frame;
vm.runInNewContext(['text.js', 'commentary.js', 'app.js'].map(f => fs.readFileSync(path.join(process.argv[1], f), 'utf8')).join(';'), {
  document: {addEventListener: (_, fn) => fn()}, Alpine: {data: (_, fn) => factory = fn}, URLSearchParams,
  requestAnimationFrame:fn=>{frame=fn;return 1}, cancelAnimationFrame:()=>{frame=null}
});
(async () => {
  const app = factory(), sent = [], checked = [], requests = [];
  const link = 'https://bilibili.com/video/BV1234567890', media = '/api/commentary/media/preview-key_1';
  let preview = {src:media,duration:1200.238}, resolve;
  const audio = {currentTime:0, paused:true, play(){this.paused=false}, pause(){this.paused=true},
    removeAttribute(k){delete this[k]}, load(){}};
  const player = {steamid:'a',name:'NiKo',rounds_k:[3,0,3],rounds_event_k:[3,0,3],rounds_hs:[0,0,0]};
  const info = {path:'a.dem',teams:[{players:[player]}],rounds:3,recording_details:{
    rounds:[{number:1,end:20,result:15,buy_seconds:15},{number:2,end:20,buy_seconds:20},{number:3,end:20,result:16,buy_seconds:0}],
    pov_seconds:{a:[20,20,20]},seconds:{a:[23,23,23]},
    events:[1,3].map(round=>({round,time:12,attacker:'a',victim:'b',pov:true}))}};
  const pick = n => app.toggleReelRound(app.reelGrids[0].rounds[n-1].c);
  app.$refs = {commentaryAudio:audio};
  app.toast=app.closeVideo=app.scrollContentTop=app.loadVideos=app.loadDemos=app.setAuto=app.scrollChat=()=>{};
  app.loadAssistant=async()=>{};
  app.fx={pace:'tight',skip_quiet:true,camera:{victim:true}};
  app.post=async(url,body)=>{
    if(url==='/api/commentary/preview'){requests.push(JSON.stringify(body));return preview}
    if(url==='/api/inspect')return {...info,path:body.path};
    if(url==='/api/profiles/apply')return {prefs:{},profile:{mode:'kills',weapons:[],traits:[]}};
    if(url==='/api/prefs')return {};
    assert.strictEqual(url,'/api/queue/add-reel');
    sent.push(body);
    return {state:'idle',queue:{paused:false}};
  };
  app.checkRecording=async body=>{checked.push(body);return true};
  app.player=player; app.demo=info;
  app.openReel(true);
  const regular=app.reel;
  regular.title='Keep my original draft'; regular.titleEdited=true;
  app.moveReelItem(0,1);
  const ids=app.sidebarModes.map(m=>m.value);
  assert.strictEqual(ids[ids.indexOf('kills')+1],'commentary');
  app.openMode('commentary');
  assert.ok(app.reel!==regular && app.libraryOpen);
  await app.selectLibraryDemo('a.dem');
  assert.ok(!app.reel.items.length && app.reelGrids[0].rounds[1].usable);
  pick(3);pick(1);
  assert.ok(app.reel.sources.length===1 && app.reel.items.length===2 && !app.libraryOpen);
  assert.notStrictEqual(app.reel.sources[0],regular.sources[0]);
  assert.ok(app.reelWhyNot);
  await app.startReel(false);
  assert.strictEqual(sent.length,0);
  app.setCommentaryUrl(link);
  app.profileName='Do not store broadcasts';
  await app.saveRecordingProfile();
  const broadcast=app.reel;
  const open = () => { app.startReel(false); return app.commentaryEditor.rows[0]; };
  let row=open();
  row.start='110'; row.keepOutro=true; row.outroSeconds='10';
  app.setCommentaryClock(row,true);
  assert.ok(!requests.length && app.commentaryReview().invalid);
  row.broadcastStart='18:35.42';
  for (const bad of ['','18:35.41','18:35.66','19:46.777','1:61:21','1:02:63','Infinity','24:00:01','-1']) {
    row.broadcastEnd=bad; assert.ok(app.commentaryReview().invalid,bad);
  }
  row.broadcastEnd='19:46.77';
  const absolute=app.commentaryTiming(row);
  assert.strictEqual(JSON.stringify(absolute.cut),JSON.stringify({commentary_start:1115.42,commentary_end:1186.77}));
  assert.ok(!absolute.error && !requests.length && app.commentaryLength(row).includes('71.35'));
  await app.confirmCommentaryEditor();
  assert.ok(sent[0].items.every(i=>i.mode==='kills') && sent[0].commentary===link);
  const item=sent[0].items[0];
  assert.ok(item.commentary_start===1115.42 && item.commentary_end===1186.77);
  assert.ok(!['cut_start','cut_end','keep_outro','outro_seconds'].some(k=>k in item));
  assert.ok(!('commentary_start' in sent[0].items[1]));
  assert.strictEqual(JSON.stringify(checked[0].items),JSON.stringify(sent[0].items));
  assert.ok(Math.abs(app.reelEstimate.seconds-91.35)<1e-6);
  row=open();
  assert.ok(row.broadcast && row.broadcastStart==='18:35.42' && row.broadcastEnd==='19:46.77');
  row.broadcastStart='1:01:00.30'; row.broadcastEnd='3660.55';
  assert.strictEqual(app.commentaryTiming(row).from,3660.3);
  assert.ok(!app.commentaryReview().invalid);
  await app.loadCommentaryPreview();
  assert.strictEqual(requests[0],JSON.stringify({demo:'a.dem',commentary:link}));
  assert.ok(audio.src===media && audio.paused && app.commentaryReview().invalid);
  audio.currentTime=1115.42;app.useCommentaryPosition(row,'broadcastStart');
  audio.currentTime=1186.77;app.useCommentaryPosition(row,'broadcastEnd');
  assert.strictEqual(row.broadcastStart,'18:35.42');
  assert.strictEqual(row.broadcastEnd,'19:46.77');
  await app.playCommentaryCut(row);
  assert.ok(!audio.paused && audio.currentTime===1115.42);
  audio.currentTime=1186.82;frame();
  assert.ok(audio.paused && audio.currentTime===1186.77 && !frame);
  await app.playCommentaryCut(row);
  app.setCommentaryClock(row,false);
  assert.ok(audio.paused && !frame);
  app.setCommentaryClock(row,true);
  await app.playCommentaryCut(row);
  app.openMode('kills');
  assert.ok(audio.paused && !audio.src && !app.commentaryEditor && !frame);
  assert.strictEqual(app.reel,regular);
  assert.ok(!app.commentary && app.skipsQuiet && app.reel.items[0].round===3);
  await app.startReel(false);
  assert.ok(!('commentary' in sent[1]) && sent[1].effects.camera.victim);
  assert.ok(sent[1].items.every(i=>!('commentary_start' in i) && !('keep_outro' in i)));
  app.openMode('commentary');
  assert.strictEqual(app.reel,broadcast);
  assert.strictEqual(app.commentary,link);
  app.moveMode('commentary','match');
  await app.modeSave;
  assert.ok(app.sidebarModes[0].value==='commentary' && app.reel===broadcast);
  row=open();
  preview=new Promise(r=>{resolve=r});
  const pending=app.loadCommentaryPreview();
  app.closeCommentaryEditor();
  open();
  resolve({src:media,duration:1});await pending;
  assert.ok(!audio.src && !app.commentaryEditor.media && app.commentaryEditor.duration===1200.238);
  preview={src:'https://example.org/audio',duration:5000};
  await app.loadCommentaryPreview();
  assert.ok(!audio.src && app.commentaryEditor.audioError);
  app.openMode('auto');
  assert.ok(!app.commentary && !app.commentaryEditor);
  app.openMode('assistant');
  assert.ok(!app.commentary);
  app.openMode('commentary');
  app.profileSelected='preset';
  await app.applyRecordingProfile();
  assert.ok(app.activeMode==='kills' && app.reel===regular && !app.commentary);
  app.openMode('commentary');app.openMatchMode();app.openReel(true);
  assert.ok(app.activeMode==='kills' && !app.commentary && !app.reel.sources[0].commentaryUrl);
  app.openMode('commentary');
  assert.ok(app.reel===broadcast && app.commentary===link);
  app.openLibrary();
  await app.selectLibraryDemo('b.dem');
  assert.ok(app.reel.sources.length===1 && app.reel.sources[0].path==='b.dem' && !app.commentary);
  assert.ok(!app.reel.items.length);
  pick(1);
  app.setCommentaryUrl(link);
  row=open();
  assert.ok(!row.broadcast && !row.keepOutro && !row.start && !app.commentaryEditor.duration);
  app.closeCommentaryEditor();
  await app.toggleSource('b.dem');
  assert.ok(app.libraryOpen && !app.commentary && !app.reel.sources.length);
})().catch(e => {console.error(e); process.exitCode=1});
"""
    static = Path(__file__).resolve().parents[1] / "povforge" / "gui" / "static"
    subprocess.run(["node", "-e", script, str(static)], check=True, timeout=30)


@pytest.mark.skipif(not shutil.which("node"), reason="Node required")
def test_post_round_commentary_clock_and_exact_bounds():
    script = r"""
const fs = require('fs'), vm = require('vm'), path = require('path'), assert = require('assert');
let factory;
vm.runInNewContext(['text.js', 'commentary.js', 'app.js'].map(f => fs.readFileSync(path.join(process.argv[1], f), 'utf8')).join(';'), {
  document: {addEventListener: (_, fn) => fn()}, Alpine: {data: (_, fn) => factory = fn}, URLSearchParams
});
(async () => {
  const app = factory(), sent = [];
  const round = {number:8, start:0, end:116.25, result:111.25, buy_before:20, buy_seconds:20};
  const details = {rounds:[round], pov_seconds:{a:Array(8).fill(116.25)},
    events:[87.1875,100,111.25].map(time=>({round:8,time,attacker:'a',victim:'c',pov:true}))};
  const src = {path:'match.dem', info:{recording_details:details}};
  app.closeVideo = app.scrollContentTop = () => {};
  app.lang = 'zh'; app.openMode('commentary'); app.libraryOpen = false; app.reel.sources = [src];
  app.reel.items = [{path:src.path, name:'NiKo', steamid:'a', round:8}];
  app.fx = {};
  app.setCommentaryUrl('https://bilibili.com/video/BV1234567890');
  app.checkRecording = async () => true;
  app.toast = () => {};
  app.post = async (url, body) => {
    assert.strictEqual(url, '/api/queue/add-reel');
    sent.push(body.items[0]);
    return {queue:{paused:false}};
  };
  const open = () => { app.startReel(false); return app.commentaryEditor.rows[0]; };
  let row = open();
  assert.strictEqual(row.autoStart,-20);
  assert.strictEqual(row.autoEnd,116.25);
  assert.ok(row.countdown && !row.keepOutro && !row.outroBlock);
  assert.match(app.commentaryAutoWindow(row),/完整回合.*买枪时间/);
  row.start = '50';
  assert.strictEqual(app.commentaryTiming(row).cut.cut_start,65);
  row.start = '0:52.70'; row.end = '1';
  assert.match(app.commentaryTiming(row).error,/胜负已分/);
  app.switchCommentaryUnit(row,false);
  assert.strictEqual(row.end,'114');
  app.switchCommentaryUnit(row,true);
  assert.strictEqual(row.countdown,false);
  row.end = ''; app.switchCommentaryUnit(row,true);
  assert.strictEqual(row.start,'0:52.70');
  row.keepOutro = true;
  assert.strictEqual(app.commentaryTiming(row).to,136.25);
  row.end = '8';
  assert.ok(app.commentaryTiming(row).error);
  await app.confirmCommentaryEditor();
  assert.ok(!sent.length);
  row.end = '';
  for (const bad of ['0','-1','20.01','18.123','1:20','NaN','abc','1e1']) {
    row.outroSeconds = bad;
    assert.ok(app.commentaryReview().invalid,bad);
  }
  for (const valid of ['0.01','18.75','20']) {
    row.outroSeconds = valid;
    assert.strictEqual(app.commentaryTiming(row).to,116.25+Number(valid));
  }
  row.outroSeconds = '';
  await app.confirmCommentaryEditor();
  assert.ok(sent[0].keep_outro && sent[0].cut_start===62.3);
  assert.ok(!('cut_end' in sent[0]) && !('outro_seconds' in sent[0]));
  assert.strictEqual(app.reelEstimate.seconds,136.25-62.3);
  row = open();
  assert.ok(row.keepOutro && row.outroSeconds==='' && row.start==='0:52.70');
  row.outroSeconds = '18';
  await app.confirmCommentaryEditor();
  assert.ok(sent[1].keep_outro && sent[1].outro_seconds===18 && sent[1].cut_start===62.3);
  assert.strictEqual(app.reelEstimate.seconds,134.25-62.3);
  row = open();
  assert.strictEqual(row.outroSeconds,'18');
  row.keepOutro = false;
  await app.confirmCommentaryEditor();
  assert.ok(!('keep_outro' in sent[2]) && !('outro_seconds' in sent[2]));
  assert.strictEqual(app.reelEstimate.seconds,116.25-62.3);
  row = open(); app.resetCommentaryRow(row); await app.confirmCommentaryEditor();
  assert.strictEqual(app.reelEstimate.seconds,136.25);
  // A player's death no longer truncates a commentary round or its buy phase.
  round.end = details.pov_seconds.a[7] = 116.265625;
  assert.ok(!open().outroBlock); app.closeCommentaryEditor();
  details.pov_seconds.a[7] = round.end - 0.001;
  row = open(); assert.ok(!row.outroBlock); row.keepOutro=true;
  assert.ok(!app.commentaryReview().invalid); app.closeCommentaryEditor();
  round.buy_seconds = 0;
  assert.strictEqual(open().outroBlock,'commentaryNoBuy'); app.closeCommentaryEditor();
  round.buy_seconds = 20; delete details.pov_seconds;
  assert.ok(!open().outroBlock);
})().catch(e => {console.error(e); process.exitCode = 1});
"""
    static = Path(__file__).resolve().parents[1] / "povforge" / "gui" / "static"
    subprocess.run(["node", "-e", script, str(static)], check=True, timeout=30)


@pytest.mark.skipif(not shutil.which("node"), reason="Node required")
def test_commentary_queue_payload_is_bound_to_one_demo():
    script = r"""
const fs = require('fs'), vm = require('vm'), path = require('path'), assert = require('assert');
let factory;
vm.runInNewContext(['text.js', 'commentary.js', 'app.js'].map(f => fs.readFileSync(path.join(process.argv[1], f), 'utf8')).join(';'), {
  document: {addEventListener: (_, fn) => fn()}, Alpine: {data: (_, fn) => factory = fn}, URLSearchParams
});
(async () => {
  const app = factory(), sent = [], src = {path:'match-m3-inferno.dem'};
  app.lang = 'en';
  app.reelOpen = true; app.libraryOpen = false;
  app.closeVideo = app.scrollContentTop = () => {};
  const ordinary = app.reel;
  ordinary.sources = [{path:src.path}, {path:'other.dem'}];
  ordinary.items = [{path:src.path, steamid:'a', round:21}];
  app.openMode('commentary');
  assert.strictEqual(app.activeMode,'commentary');
  assert.strictEqual(app.currentModeTitle,'Commentary & subtitles');
  assert.ok(app.libraryOpen && app.reel!==ordinary && !app.reel.sources.length);
  app.libraryOpen = false;
  assert.match(app.t('commentaryMix'), /original game audio/);
  assert.match(app.t('commentaryMix'), /78 MB/);
  assert.doesNotMatch(app.t('commentaryHelp'), /m1|m2|p=3/);
  app.reel.sources = [src];
  app.reel.items = [{path:src.path, steamid:'a', round:21}];
  app.fx = {music:'song.mp3', camera:{victim:true}, pace:'tight', skip_quiet:true, kill_slowmo:true};
  const original = JSON.stringify(app.fx);
  app.checkRecording = async () => true;
  app.toast = () => {};
  function confirmDefault(watch) {
    app.startReel(watch);
    assert.strictEqual(app.commentaryEditor.watch, watch);
    return app.confirmCommentaryEditor();
  }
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
  await confirmDefault(false);
  assert.strictEqual(sent[0].commentary, link);
  assert.strictEqual(sent[0].commentary_subtitles, 'auto');
  assert.deepStrictEqual(sent[0].effects, {});
  assert.ok(!('commentary_style' in sent[0]));
  assert.ok(!('cut_start' in sent[0].items[0]) && !('cut_end' in sent[0].items[0]));
  assert.ok(!('keep_outro' in sent[0].items[0]) && !('outro_seconds' in sent[0].items[0]));
  assert.ok(!('trial' in sent[0]));
  selected = 'C:/video/final.mkv';
  await app.pickCommentary();
  src.subtitles = 'off';
  await confirmDefault(false);
  assert.strictEqual(sent[1].commentary, selected);
  assert.strictEqual(sent[1].commentary_subtitles, 'off');
  assert.deepStrictEqual(sent[1].effects, {});
  app.reel.content = 'kill_events';
  assert.strictEqual(app.commentary, '');
  app.reel.content = 'kills';
  app.reel.sources.push({path:'other.dem'});
  await app.startReel(false);
  assert.strictEqual(sent.length,2,'commentary cannot submit multiple demos');
  app.openMode('kills');
  assert.strictEqual(app.reel,ordinary);
  await app.startReel(false);
  assert.ok(!('commentary' in sent[2]));
  assert.ok(!('commentary_subtitles' in sent[2]));
  app.openMode('commentary');
  app.reel.sources.shift();
  assert.strictEqual(app.commentary, '');
  app.reel.sources = [src];
  app.setCommentaryUrl('');
  await app.startReel(false, true);
  await app.startReel(false);
  assert.strictEqual(sent.length,3,'clearing the broadcast must not submit a silent reel');
  app.openMode('kills');
  await app.startReel(false, true);
  assert.ok(!('commentary' in sent[3]));
  assert.ok(sent[3].trial && sent[3].effects.camera.victim && sent[3].effects.skip_quiet);
  assert.strictEqual(sent[3].effects.music, 'song.mp3');
  assert.strictEqual(JSON.stringify(app.fx), original);
  app.openMode('commentary');
  app.setCommentaryUrl(link);
  let finish;
  app.checkRecording = () => new Promise(resolve => { finish = resolve; });
  const stale = confirmDefault(true);
  src.subtitles = 'en';
  finish(true);
  await stale;
  assert.strictEqual(sent.length, 4, 'a late preflight cannot submit a different subtitle selection');
  const replaced = confirmDefault(false);
  app.setCommentaryUrl('');
  app.setCommentaryUrl(link);
  finish(true);
  await replaced;
  assert.strictEqual(sent.length, 4, 're-entering the original link cannot revive the old preflight');
  const switched = confirmDefault(true);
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
            assert page.wait_for("window.Alpine && document.querySelectorAll('.demo-card').length === 5", 30)
            page.evaluate("window.app=Alpine.$data(document.body);app.openMatchMode()")
            page.evaluate("app.pickDemo(app.demos[0].path)", await_promise=True)
            page.evaluate("app.pickPlayer(app.playersOf(app.demo)[0]);app.openReel(true)")
            assert page.wait_for("app.activeMode==='kills' && !document.querySelector('.reel-commentary') && document.querySelector('.sample-reel').checkVisibility()", 5)
            page.evaluate("document.querySelector('button[data-mode=commentary]').click();app.selectLibraryDemo(app.demos[0].path)", await_promise=True)
            assert page.evaluate("!app.reel.items.length")
            page.evaluate("app.toggleReelRound(app.reelGrids[0].rounds[0].c)")
            assert page.wait_for("document.querySelector('.reel-commentary input:enabled')?.checkVisibility()", 5)
            note = page.evaluate("document.querySelector('.reel-commentary').innerText")
            assert "多地图比赛会自动匹配对应分集" in note and "与游戏原声合成" in note and "78 MB" in note
            assert all(term not in note for term in ("m1", "m2", "?p=3"))
            page.evaluate("""window.field=document.querySelector('.reel-commentary input');
                field.value='https://bilibili.com/video/BV1234567890/';
                field.dispatchEvent(new Event('input', {bubbles:true}))""")
            assert page.wait_for("""!document.querySelector('.sample-reel').checkVisibility()
                && !document.querySelector('.reel-style').checkVisibility()
                && !document.querySelector('.camera-options, .music-list, .quiet-option')""", 5)

            def enqueue(expected_count):
                # Open and confirm in separate UI turns, as a user would. Confirm
                # that a new request arrived before inspecting its language.
                queue = ".reel .toolbar .sample-reel + button"
                assert page.wait_for(f"document.querySelector('{queue}:enabled')?.checkVisibility()", 5)
                page.evaluate(f"document.querySelector('{queue}').click()")
                assert page.wait_for("""app.commentaryEditor?.watch === false &&
                    document.querySelector('.cc-editor').open &&
                    document.querySelector('.cc-confirm:enabled')?.checkVisibility()""", 5)
                page.evaluate("document.querySelector('.cc-confirm').click()")
                assert page.wait_for("""!app.recordChecking && !app.commentarySubmitting &&
                    !app.commentaryEditor && !document.querySelector('.cc-editor').open""", 5)
                assert len(state.get("submitted", [])) == expected_count, page.evaluate(
                    "({toasts:app.toasts.map(t=>t.text), language:app.commentarySubtitles})")

            enqueue(1)
            assert state["submitted"][-1]["commentary"] == "https://bilibili.com/video/BV1234567890/"
            assert state["submitted"][-1]["commentary_subtitles"] == "zh"
            assert page.evaluate("document.querySelector('#commentary-subtitles').value") == "zh"
            page.evaluate("""const cc=document.querySelector('#commentary-subtitles');
                cc.value='en';cc.dispatchEvent(new Event('change',{bubbles:true}))""")
            assert page.wait_for("""app.commentarySource.subtitles === 'en' &&
                app.commentarySubtitles === 'en' && document.querySelector('#commentary-subtitles').value === 'en'""", 5)
            enqueue(2)
            assert state["submitted"][-1]["commentary_subtitles"] == "en"
            page.evaluate("document.querySelector('.reel-commentary button').click()")
            assert page.wait_for("""field.value === '' && !document.querySelector('.sample-reel').checkVisibility()
                && !document.querySelector('#commentary-subtitles') && document.querySelector('.reel .toolbar .btn.primary').disabled""", 4)
            page.evaluate("app.openMode('kills')")
            assert page.wait_for("""!document.querySelector('.reel-commentary') && document.querySelector('.sample-reel').checkVisibility()
                && !document.querySelector('#commentary-subtitles')
                && document.querySelector('.camera-options')?.checkVisibility()
                && document.querySelector('.music-list')?.checkVisibility()
                && document.querySelector('.quiet-option')?.checkVisibility()""", 5)
            page.evaluate("app.openMode('commentary')")
            assert page.wait_for("document.querySelector('.reel-commentary input')?.checkVisibility()", 4)
            page.evaluate("""window.realPost=app.post.bind(app);window.field=document.querySelector('.reel-commentary input');
                app.post=(url,body)=>url==='/api/pick' ? Promise.resolve({path:'C:/test/final.mkv'}) : realPost(url,body);
                document.querySelector('.reel-commentary button:last-child').click()""")
            assert page.wait_for("""!field.checkVisibility()
                && document.querySelector('.reel-commentary .row-main b').textContent === 'final.mkv'""", 5)
            page.evaluate("document.querySelector('.reel-commentary button').click()")
            assert page.wait_for("!app.commentary && field.checkVisibility() && !field.disabled", 5)
        finally:
            page.close()


@pytest.mark.skipif(cdp.find_browser() is None, reason="Edge/Chrome required")
def test_commentary_key_confirmation_and_late_responses_stay_in_highlights(workspace_site):
    url, state = workspace_site
    state["effects"] = {"defaults": effects.normalize({}), "presets": {}}
    state["prefs"].update(reel_keyboard=True, player_look=False)
    with cdp.Browser(size=(1220, 780)) as browser:
        page = browser.page()
        try:
            page.call("Page.enable")
            page.call("Page.addScriptToEvaluateOnNewDocument",
                      source="window.errors=[];window.addEventListener('error',e=>errors.push(e.message))")
            page.call("Page.navigate", url=url)
            assert page.wait_for("window.Alpine && document.querySelectorAll('.demo-card').length===5", 30)
            page.evaluate("""window.app=Alpine.$data(document.body);window.q=s=>document.querySelector(s);
              window.go=mode=>q('button[data-mode='+mode+']').click();
              window.record='.reel .toolbar .btn.primary';
              window.link='https://www.bilibili.com/video/BV1234567890/?p=3';
              window.queued=[];window.hold=true;
              const post=app.post.bind(app);
              app.post=async (url,body)=>{
                if(url==='/api/pick') return new Promise(resolve=>window.pick=resolve);
                if(url==='/api/preflight' && hold) return new Promise(resolve=>window.release=resolve);
                if(url.endsWith('/analyze')) return {
                  map:'de_ancient',revision:'match',tickrate:10,throws:[
                    {id:'s',kind:'smoke',steamid:'1',player:'A',round:1,tick:10,time:1},
                    {id:'f',kind:'flash',steamid:'2',player:'B',round:1,tick:20,time:2}],
                  executes:[{id:'team',round:1,site:'A',team:'T',entry:'1',players:[{steamid:'1',player:'A'}],
                    throw_ids:['s','f'],flash_tick:25,split_tick:25,entry_tick:25,start_tick:1,end_tick:40}]};
                if(url.startsWith('/api/queue/add-')){
                  queued.push({url,body});return {...app.job,queue:app.queue};
                }
                return post(url,body);
              };
              app.openMatchMode();app.pickDemo(app.demos[0].path)""", await_promise=True)
            page.evaluate("app.pickPlayer(app.playersOf(app.demo)[0]);app.openReel(true)")
            assert page.wait_for("!q('.reel-commentary') && !q(record).disabled", 4)
            page.evaluate("go('commentary');app.selectLibraryDemo(app.demos[0].path)", await_promise=True)
            assert page.evaluate("!app.reel.items.length")
            page.evaluate("app.toggleReelRound(app.reelGrids[0].rounds[0].c)")
            assert page.wait_for("q('.reel-commentary input')?.checkVisibility() && q(record).disabled", 4)
            page.evaluate("""window.field=q('.reel-commentary input');
                field.value=link;field.dispatchEvent(new Event('input',{bubbles:true}))""")
            assert page.wait_for("app.commentary===link && !q('.sample-reel').checkVisibility()", 3)
            page.evaluate("q(record).click()")
            assert page.wait_for("q('.cc-editor').open && !q('.key-sheet').open", 3)
            page.evaluate("q('.cc-confirm').click()")
            assert page.wait_for("q('.key-sheet').open && app.keyEditor.setting==='reel_keyboard'", 3)
            page.evaluate("q('.key-confirm').click()")
            assert page.wait_for("typeof release==='function'", 3)
            page.evaluate("go('utility');hold=false;release({ok:true})")
            assert page.wait_for("!app.recordChecking && app.utilityOpen && !app.commentary", 4)
            assert page.evaluate("!queued.length && !app.showRun && app.keysConfirmed")
            page.evaluate("go('commentary')")
            assert page.wait_for("q('.reel-commentary input')?.value===link && q('.reel-commentary input').checkVisibility()", 3)
            page.evaluate("q('.reel-commentary button:last-child').click()")
            assert page.wait_for("typeof pick==='function' && q(record).disabled", 3)
            page.evaluate("go('execute');pick({path:'C:/test/late.mkv'})")
            assert page.wait_for("app.executeOpen && !app.commentary && !app.reel.sources[0].pickingCommentary", 3)
            for mode in ('execute', 'utility'):
                page.evaluate(f"go('{mode}');app.pickUtility(app.demos[0].path,'{mode}')", await_promise=True)
                if mode == 'execute':
                    assert page.wait_for("q('.execute-choice')", 3)
                    page.evaluate("q('.execute-choice').click()")
                else:
                    assert page.wait_for("q('.utility-row input')", 3)
                    page.evaluate("q('.utility-row input').click()")
                assert page.wait_for("q('.utility-review')?.matches(':enabled')", 3)
                page.evaluate("q('.utility-review').click()")
                assert page.wait_for("q('.utility-record')?.checkVisibility()", 3)
                page.evaluate("q('.utility-record').click()")
                assert page.wait_for(f"queued.at(-1)?.url==='/api/queue/add-{mode}'", 3)
            assert page.evaluate("queued.length===2 && queued.every(x=>!('commentary' in x.body))")
            page.evaluate("go('commentary')")
            assert page.wait_for("q('.reel-commentary input')?.value===link && q('.reel-commentary input').checkVisibility() && !q(record).disabled", 4)
            page.evaluate("app.startReel(false);app.confirmCommentaryEditor()", await_promise=True)
            assert page.evaluate("queued.length===3 && queued[2].body.commentary===link && !Object.keys(queued[2].body.effects).length")
            page.evaluate("q('.reel-commentary button').click()")
            assert page.wait_for("q('.reel-commentary input')?.value==='' && q(record).disabled", 3)
            page.evaluate("go('kills')")
            assert page.wait_for("!q('.reel-commentary') && q('.sample-reel').checkVisibility() && q('#opt-reel-keyboard').checked", 3)
            assert page.evaluate("errors") == []
        finally:
            page.close()
