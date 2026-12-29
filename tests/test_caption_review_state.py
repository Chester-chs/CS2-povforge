"""Control the order of replies to the real caption editor without a browser or real media."""
from pathlib import Path
import shutil
import subprocess

import pytest


pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="Node required")
SCRIPT = Path(__file__).resolve().parents[1] / "povforge/gui/static/caption-review.js"
SETUP = r"""
const assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm');
const audio = {src:'', getAttribute() { return this.src; }, load() {}, pause() {}, removeAttribute() { this.src=''; }};
let request, sheet=null, serial = 0;
const state = vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8') + '\ncaptionReviewState', {
  document:{querySelector:selector => selector.endsWith(' audio') ? audio : selector==='dialog.cr-sheet' ? sheet : null},
  crypto:{randomUUID:() => 'save-' + (++serial)}, fetch:(...args) => request(...args),
  TextEncoder:require('node:util').TextEncoder, setTimeout:() => 1, clearTimeout() {}
});
const draft = (text, revision=1, request='selection') => ({
  id:'draft', request, revision, segments:[{
    key:'piece', stamp:1, item:0, round:1, last_round:1, status:'ok', audio:true, length:3, limit:3, next:2,
    original:[{text:'old',start:0,end:1}], captions:[{id:1,ai:0,text,start:0,end:1}]
  }]
});
const app = state();
function open(text='old', request='selection') {
  app.captionReview = {phase:'editing', seg:0, rate:1, mediaTick:0, find:{scope:'here',query:'a',replace:'z'}};
  app.captionLoadDraft(draft(text,1,request));
  return app.captionReview;
}
function edit(text) {
  app.captionInput(app.captionOf(1),{value:text});
  app.captionCommit();
}
function deferred() {
  let resolve;
  const promise = new Promise(done => resolve = done);
  return {promise,resolve};
}
app.t = key => key;
app.commentaryStyleError = () => false;
app.commentaryStyle = () => ({size:52});
"""


def exercise(body):
    script = SETUP + "\n(async () => {\n" + body + "\n})().catch(e => { console.error(e); process.exitCode=1; });"
    subprocess.run(["node", "-e", script, str(SCRIPT)], check=True, timeout=15)


def test_rerecognition_never_discards_words_typed_while_waiting_for_an_autosave():
    exercise("""
const review=open(), wait=deferred();
let redo=0;
app.captionSettled=()=>wait.promise;
app.captionPrepare=()=>redo++;
const preparing=app.captionAgain(['piece']);
edit('a later correction');
wait.resolve(true);
await preparing;
assert.equal(redo,0);
assert.equal(review.note,'crRedoChanged');
assert.equal(app.captionOf(1).text,'a later correction');
await app.captionAgain(['piece']);
assert.equal(redo,1);
""")


def test_the_saved_draft_hint_refreshes_only_after_an_acknowledgement():
    exercise("""
const review=open();
app.captionDraftNote={key:'scope',edited:0};
review.draft.archived=1;
request=async()=>({ok:true,json:async()=>({revision:review.draft.revision+1})});
edit('corrected');
assert.equal(app.captionDraftNote.edited,0);
await app.captionSave();
assert.equal(app.captionDraftNote.edited,2);
edit('old');
await app.captionSave();
assert.equal(app.captionDraftNote.edited,1);
""")


def test_blur_cannot_undo_a_replacement_before_the_dom_catches_up():
    exercise("""
const review=open('original');
const field={value:'original'};
review.find.query='original';
review.find.replace='corrected';
app.captionReplaceOne();
assert.equal(app.captionOf(1).text,'corrected');
app.captionBlur(app.captionOf(1),field);
assert.equal(app.captionOf(1).text,'corrected');
assert.equal(field.value,'corrected');
""")


def test_a_queued_jump_cannot_steal_focus_back_after_replacing_a_hit_on_the_same_line():
    exercise("""
const review=open('simp simp'), callbacks=[];
let focused='search';
const field={focus(){focused='text'},closest:()=>null,setSelectionRange(){}};
sheet={querySelector:()=>field};
app.$nextTick=fn=>callbacks.push(fn);
Object.assign(review.find,{query:'simp',replace:'simple',index:0});
app.captionFindStep(1);
app.captionReplaceOne();
assert.equal(app.captionOf(1).text,'simp simple');
assert.equal(review.find.index,0);
callbacks.splice(0).forEach(fn=>fn());
assert.equal(focused,'search');
// An explicit Next still selects the text when nothing supersedes the jump.
app.captionFindStep(1);
callbacks.splice(0).forEach(fn=>fn());
assert.equal(focused,'text');
""")


def test_a_selection_changed_during_confirmation_cannot_enter_the_queue_without_its_captions():
    exercise("""
const review=open();
let selection={round:8,language:'zh'}, confirmations=0, queued=0;
review.signature=JSON.stringify(selection);
app.captionRequest=()=>selection;
app.captionPause=()=>{};
app.submitReel=async()=>{queued++;return true};
request=async(url,options)=>{
    assert.ok(url.endsWith('/confirm'));
    confirmations++;
    selection={round:8,language:'off'};
    return {ok:true,json:async()=>({sha256:'a'.repeat(64)})};
};
await app.captionConfirm();
assert.equal(confirmations,1);
assert.equal(queued,0);
assert.equal(app.captionReview,review);
assert.equal(review.ask.type,'changed');
assert.equal(review.confirming,false);
""")


@pytest.mark.parametrize("first", ["committed", "never arrived", "other window first", "other window last"])
def test_retry_after_a_lost_reply_can_only_follow_the_same_windows_save(first):
    exercise(f"const first = '{first}';" + r"""
const review = open(), calls = [];
let remote = draft('old'), lastId;
request = async (url, options) => {
  assert.ok(url.endsWith('/save'));
  const body = JSON.parse(options.body);
  calls.push(body);
  if (calls.length === 1 && ['never arrived','other window first'].includes(first)) throw Error('no connection');
  // Same one-revision exception as Reviews._current. An intervening writer changes the token.
  if (body.revision !== remote.revision &&
      !(body.after && body.after === lastId && body.revision + 1 === remote.revision)) {
    return {ok:false,json:async () => ({stale:true,draft:remote})};
  }
  remote = draft(body.changes[0].captions[0].text, remote.revision + 1);
  lastId = body.save_id;
  if (calls.length === 1) throw Error('lost response');
  return {ok:true,json:async () => ({revision:remote.revision})};
};
edit('A');
assert.equal(await app.captionSave(),false);
const other = first.startsWith('other window');
if (other) { remote = draft('different window',remote.revision+1); lastId = 'different-id'; }
edit('AB');
assert.equal(app.captionPending().body.after,calls[0].save_id);
assert.equal(await app.captionSave(),!other);
assert.equal(calls[1].revision,1);
assert.equal(calls[1].after,calls[0].save_id);
assert.notEqual(calls[1].save_id,calls[0].save_id);
assert.equal(app.captionOf(1).text,other ? 'different window' : 'AB');
assert.equal(remote.segments[0].captions[0].text,app.captionOf(1).text);
assert.equal(review.draft.revision,remote.revision);
if (!other) {
  assert.equal(app.captionSaveState(),'saved');
  edit('ABC');
  assert.equal(await app.captionSave(),true);
  assert.equal(calls[2].after,undefined);
} else assert.equal(review.note,'crStaleLost');
""")


def test_an_ordinary_save_never_trusts_a_reply_that_skips_a_revision():
    exercise(r"""
const review = open();
request = async () => ({ok:true,json:async () => ({revision:3})});
edit('new');
assert.equal(await app.captionSave(),false);
assert.equal(review.draft.revision,1);
assert.equal(review.dirty.piece,true);
assert.equal(app.captionSaveState(),'error');
""")


def test_a_new_recognition_invalidates_the_previous_replace_count():
    exercise(r"""
const review = open('a');
app.captionReplaceAsk();
assert.equal(review.find.pending.hits,1);
app.captionLoadDraft(draft('aaa',2));
assert.equal(review.find.pending,null);
assert.equal(review.find.index,0);
assert.equal(review.find.note,'');
app.captionReplaceAll(); // a click queued on the obsolete confirmation
assert.equal(app.captionOf(1).text,'aaa');
app.captionReplaceAsk();
assert.equal(review.find.pending.hits,3);
app.captionReplaceAll();
assert.equal(app.captionOf(1).text,'zzz');
""")


def test_find_and_continuous_playback_preview_the_active_line():
    exercise(r"""
const review=open(), seg=app.captionSeg(), previews=[];
seg.captions.push({id:2,start:1,end:2,text:'second'});
app.captionQueuePreview=()=>previews.push(app.captionOf(review.active).text);
app.captionShowMatch({id:2,key:seg.key,at:0},false);
assert.deepEqual(previews,['second']);
app.post=async()=>({src:'/api/commentary/media/first',duration:3,peaks:[]});
await app.captionAttachAudio();
Object.assign(review,{playing:true,follow:true});
audio.currentTime=.2;
app.captionProgressed(audio);
assert.deepEqual(previews,['second','old']);
app.captionProgressed(audio);
assert.equal(previews.length,2);
""")


@pytest.mark.parametrize("first_reply", ["old", "new"])
@pytest.mark.parametrize("same", [True, False])
def test_a_closed_review_cannot_cancel_the_same_job_on_reopening(first_reply, same):
    exercise(f"const firstReply='{first_reply}', same={'true' if same else 'false'};" + r"""
const first=deferred(), second=deferred(), status=deferred(), cancelled=[];
let call=0;
request=async()=>{
  const started=call++ ? second : first;
  return {ok:true,json:()=>started.promise};
};
app.post=async(url,body)=>url.endsWith('/cancel')?cancelled.push(body.job):status.promise;
Object.assign(open(),{body:{items:[1]},draft:null});
const before=app.captionPrepare();
app.captionCancelPrepare();
const reopened=open();
Object.assign(reopened,{body:{items:same?[1]:[2]},draft:null});
const after=app.captionPrepare();
if(firstReply==='new') {
  second.resolve({job:same?'one':'two'});
  await new Promise(done=>setImmediate(done));
}
first.resolve({job:'one'});
await before;
assert.deepEqual(cancelled,same?[]:['one']);
second.resolve({job:same?'one':'two'});
status.resolve({state:'done',draft:draft('ready')});
await after;
assert.equal(reopened.phase,'editing');
assert.equal(app.captionOf(1).text,'ready');
""")


@pytest.mark.parametrize("waiting_for", ["grant", "play"])
def test_pausing_cancels_playback_even_when_the_player_has_not_started(waiting_for):
    exercise(f"const waitingFor = '{waiting_for}';" + r"""
const review=open(), grant=deferred(), play=deferred(), begun=deferred();
let calls=0;
app.post=()=>grant.promise;
app.captionWatch=()=>{};
audio.play=()=>{calls++; begun.resolve(); return play.promise};
const started=app.captionPlay(app.captionOf(1));
if (waitingFor==='grant') app.captionPause();
grant.resolve({src:'/api/commentary/media/first',duration:3,peaks:[]});
if (waitingFor==='play') { await begun.promise; app.captionPause(); }
play.resolve();
await started;
assert.equal(calls,waitingFor==='play'?1:0);
assert.equal(review.playing,false);
assert.equal(review.single,null);
""")


@pytest.mark.parametrize("question", ["redo", "restore", "confirm"])
def test_a_pending_confirmation_cannot_overwrite_or_submit_later_edits(question):
    exercise(f"const question = '{question}';" + r"""
const review=open();
let calls=0;
app.captionAgain=()=>calls++;
app.captionRequest=()=>null;
edit('corrected');
if (question==='redo') app.captionRedoAsk();
if (question==='restore') app.captionRestoreAsk();
if (question==='confirm') { app.captionAdd(); await app.captionConfirm(); }
assert.equal(review.ask.type,question);
edit('later edit');
assert.equal(review.ask,null);
// A queued click on the old confirmation must be harmless.
if (question==='redo') app.captionRedoNow();
if (question==='restore') app.captionRestore(true);
if (question==='confirm') await app.captionConfirm(true);
assert.equal(review.ask,null);
assert.equal(calls,0);
assert.equal(app.captionOf(1).text,'later edit');
""")


@pytest.mark.parametrize("change", ["reopen", "reload", "refresh"])
def test_a_late_audio_reply_cannot_replace_a_new_grant_with_the_same_piece_key(change):
    exercise(f"const change = '{change}';" + r"""
open();
const before = deferred(), reply = name => ({src:'/api/commentary/media/' + name,duration:3,peaks:[1,2]});
app.post = () => before.promise;
const waiting = app.captionAttachAudio();
if (change === 'reopen') { app.closeCaptionReview(false); open('new','another'); }
if (change === 'reload') app.captionLoadDraft(draft('new',2));
app.post = async () => reply('new');
await app.captionAttachAudio(true);
assert.equal(audio.src,reply('new').src);
before.resolve(reply('old'));
await waiting;
await app.captionAttachAudio();
assert.equal(audio.src,reply('new').src);
assert.equal(app.captionReview.audioLoading,false);
""")


@pytest.mark.parametrize("change", ["text", "style"])
def test_reverting_while_a_preview_is_pending_does_not_display_the_intermediate_result(change):
    exercise(f"const change = '{change}';" + r"""
const review = open(), pending = deferred();
const original = 'data:image/png;base64,AAAA', stale = 'data:image/png;base64,BBBB';
app.post = async () => ({image:original,scale:98});
await app.captionPreviewNow();
const key = review.previewKey;
app.post = () => pending.promise;
if (change === 'text') edit('new');
else app.commentaryStyle = () => ({size:64});
const waiting = app.captionPreviewNow();
edit('old');
app.commentaryStyle = () => ({size:52});
await app.captionPreviewNow();
pending.resolve({image:stale,scale:50});
await waiting;
assert.equal(review.preview,original);
assert.equal(review.previewScale,98);
assert.equal(review.previewKey,key);
assert.equal(review.previewBusy,false);
""")


def test_a_failed_obsolete_preview_does_not_hide_the_next_request_or_show_an_error():
    exercise(r"""
const review = open(), pending = deferred();
app.post = () => pending.promise;
const waiting = app.captionPreviewNow();
edit('new');
await app.captionPreviewNow();
let scheduled = false;
app.captionQueuePreview = () => { scheduled = true; };
pending.resolve({image:'not a PNG'});
await waiting;
assert.equal(scheduled,true);
assert.ok(!review.previewError);
app.post = async () => ({image:'data:image/png;base64,AAAA',scale:100});
await app.captionPreviewNow();
assert.equal(JSON.parse(review.previewKey)[0],'new');
""")
