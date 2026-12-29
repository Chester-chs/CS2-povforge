// Proofreading the recognised captions before anything is recorded. The server keeps the draft;
// this page edits a copy, saves every change, and confirms by content hash.
function captionReviewState() {
  const SPEEDS = [0.5, 0.75, 1, 1.25, 1.5];
  const MIN = 0.1, MAX_TEXT = 300, NUDGE = 0.1, API = '/api/commentary/review/';
  const media = new Map();      // piece key -> {src, duration, peaks}. Kept out of the reactive state.
  let undo = [], redo = [];     // [{before:[[key, captions as JSON, next id]], after:[…]}]
  let saveTimer = 0, previewTimer = 0, stopTimer = 0, session = 0, frame = 0, editBase = null, hooked = false;
  let generation = 0;           // counts the times the captions on screen were replaced by the server's
  let revealRequest = 0;        // two different search hits can be in the same row
  let intent = null;            // the line that was to be played when the voice had to be asked for again
  let audioRequest = 0;         // only the latest request may attach or cache a playback address
  const synced = new Map();     // piece key -> its captions as the server last had them, as JSON
  const sent = new Map();       // piece key -> its captions as last sent, as JSON
  let flying = null;            // keys and unique ID of the autosave still awaiting a reply
  let unanswered = null;        // a save whose reply was lost may already have advanced the draft
  const KEEPALIVE_BYTES = 64 * 1024;  // shared by all outstanding keepalive bodies in the page
  const regranted = new Set();  // pieces whose voice address was asked for a second time
  // The sheet and what is in it, found in the document: an action under a caption is removed from the
  // page as soon as it is used, and Alpine's $refs of a removed element are empty.
  const part = (selector = '') => typeof document === 'undefined' ? null
    : document.querySelector?.('dialog.cr-sheet' + (selector && ' ' + selector)) || null;
  // What goes on after the sheet has closed runs on the page itself, for the same reason.
  const page = self => (typeof Alpine !== 'undefined' && self.$root && Alpine.$data?.(self.$root)) || self;
  const grows = typeof CSS !== 'undefined' && !!CSS.supports?.('field-sizing', 'content');

  const round2 = seconds => Math.round(seconds * 100) / 100;
  // The last hundredth of a second inside a piece: a caption cannot end later than the piece does.
  const cap = seg => Math.floor(seg.limit * 100 + 1e-6) / 100;
  const clock = seconds => {
    if (!Number.isFinite(seconds)) return '';
    const t = Math.max(0, Math.round(seconds * 100)), pad = n => String(n).padStart(2, '0');
    return pad(Math.floor(t / 6000)) + ':' + pad(Math.floor(t / 100) % 60) + '.' + pad(t % 100);
  };
  const parseClock = value => {
    const m = /^\s*(?:(\d{1,3})[:：])?(\d{1,4})(?:[.。](\d{1,2}))?\s*$/.exec(value);
    if (!m || (m[1] != null && Number(m[2]) > 59)) return NaN;
    return (Number(m[1] || 0) * 6000 + Number(m[2]) * 100 + Number((m[3] || '').padEnd(2, '0'))) / 100;
  };
  // The same cleaning as commentary/reviewed.py, so the page, the draft and the video agree.
  const tidy = text => String(text ?? '').normalize('NFC').replace(/[\t\n\v\f\r\u0085\u2028\u2029]/g, ' ')
    .replace(/[\p{Cc}\p{Cf}\p{Cs}]/gu, '').replace(/\s+/g, ' ').trim();
  const size = text => [...text].length;
  const wide = c => /[\u1100-\u115f\u2e80-\ua4cf\uac00-\ud7a3\uf900-\ufaff\ufe30-\ufe4f\uff00-\uff60\uffe0-\uffe6]/.test(c);
  const units = text => [...text].reduce((n, c) => n + (wide(c) ? 2 : 1), 0);
  // Two captions become one line: a space between them, as subtitles are written, unless punctuation is there.
  const join = (a, b) => !a || !b || /[\p{P}]$/u.test(a) || /^[\p{P}]/u.test(b) ? a + b : a + ' ' + b;
  const row = c => ({id:c.id, start:c.start, end:c.end, text:tidy(c.text), ai:c.ai ?? null});
  const still = captions => JSON.stringify(captions.map(row));
  // A request whose refusal can carry data (a newer draft): the whole answer comes back.
  const send = async (token, action, body, keepalive = false) => {
    try {
      const answer = await fetch(API + action, {method:'POST', keepalive,
        headers:{'Content-Type':'application/json', 'X-Povforge-Token':token}, body:JSON.stringify(body)});
      const data = await answer.json();
      return {ok:answer.ok, data:data && typeof data === 'object' ? data : {}};
    } catch { return {ok:false, data:{}, unanswered:true}; }
  };
  // Captions are written where the voice can be heard: not in a piece without commentary, and not in
  // one whose voice could not be isolated yet (where the commentary ends is not known before it is).
  const writable = seg => !!seg && seg.status !== 'silent' && !(seg.status === 'failed' && !seg.audio);
  const usable = draft => !!draft && typeof draft.id === 'string' && typeof draft.request === 'string' &&
    Number.isSafeInteger(draft.revision) && Array.isArray(draft.segments) && draft.segments.length > 0 &&
    draft.segments.every(s => s && typeof s.key === 'string' && Array.isArray(s.captions) && Array.isArray(s.original));
  const sameDraft = (review, draft) => usable(draft) && draft.id === review.draft?.id && draft.request === review.draft.request;

  return {
    captionReview: null, captionSpeeds: SPEEDS, captionClock: clock, captionDraftNote: null,

    // --- when the review runs -------------------------------------------------------------------
    captionReviewWanted() {
      return this.prefs.commentary_review === true && this.commentarySubtitles !== 'off';
    },
    setCaptionReviewPref(on) {
      this.prefs.commentary_review = !!on;
      this.savePrefs();
    },
    captionRequest() {
      const items = this.commentaryReelItems?.();
      return items?.length && this.commentary
        ? {items, commentary:this.commentary, commentary_subtitles:this.commentarySubtitles} : null;
    },
    // Saved work for this match, broadcast and language: asked once per combination, shown as a hint.
    captionDraftLookup() {
      const src = this.commentarySource;
      if (!src || !this.commentary || this.commentaryError || !this.captionReviewWanted()) return;
      const key = JSON.stringify([src.path, this.commentary, this.commentarySubtitles]);
      if (this.captionDraftNote?.key === key) return;
      this.captionDraftNote = {key, edited:0};
      const note = this.captionDraftNote;
      this.post(API + 'find', {demo:src.path, commentary:this.commentary, commentary_subtitles:this.commentarySubtitles})
        .then(r => { if (this.captionDraftNote === note && Number.isInteger(r?.draft?.edited)) note.edited = r.draft.edited; })
        .catch(() => {});
    },
    captionRefreshNote(draft) {
      if (!this.captionDraftNote) return;
      const edited = (draft.archived || 0) + draft.segments.filter(s => this.captionChanges(s)).length;
      this.captionDraftNote = {key:this.captionDraftNote.key, edited};
    },

    // --- opening, preparing, closing ----------------------------------------------------------------
    openCaptionReview(watch) {
      const body = this.captionRequest();
      if (!body || this.captionReview) return false;
      session++;
      undo = []; redo = []; editBase = null;
      media.clear();
      this.captionReview = {
        watch, body, signature:JSON.stringify(body), phase:'preparing', job:'', error:'',
        progress:{stage:'wait', done:0, total:0}, draft:null, seg:0, active:null, timesFor:null, timeError:null,
        undo:0, redo:0, dirty:{}, saving:false, saveError:'', saved:false, composing:false, note:'', ask:null,
        confirming:false, leaving:false, again:null, find:{open:false, query:'', replace:'', scope:'here', matchCase:false, index:0, pending:null, note:''},
        playing:false, single:null, spoken:null, position:0, stopAt:null, rate:1, context:0, continuous:false, follow:true,
        audioLoading:false, audioError:'', audioGone:false, mediaTick:0,
        preview:'', previewScale:100, previewKey:'', previewBusy:false, previewAgain:false, previewError:'', styleOpen:false,
      };
      if (!hooked) {
        hooked = true;
        window.addEventListener('beforeunload', event => this.captionBeforeUnload(event));
        window.addEventListener('pagehide', () => this.captionFlush());
        window.addEventListener('pageshow', event => {
          if (event.persisted && this.captionReview?.phase === 'editing') this.captionSave();
        });
      }
      this.$nextTick?.(() => {
        const dialog = part();
        if (this.captionReview && dialog && !dialog.open) dialog.showModal();
      });
      this.captionPrepare();
      return true;
    },
    // ``again`` names the pieces to recognise anew. Without it, a retry repeats what was asked last.
    async captionPrepare(keys = null, retry = false) {
      const review = this.captionReview, id = session;
      if (!review) return;
      if (keys) review.again = {keys, retry};
      const again = review.again?.keys || [];
      const live = () => this.captionReview === review && session === id;
      const changed = answer => {
        if (!answer.stale || !sameDraft(review, answer.draft)) return false;
        review.again = null;
        this.captionAdopt(answer.draft);
        return true;
      };
      this.captionPause();
      Object.assign(review, {phase:'preparing', error:'', ask:null, note:'', progress:{stage:'wait', done:0, total:0}});
      try {
        const redo = again.length ? {redo:again, retry:review.again.retry, id:review.draft.id, revision:review.draft.revision,
          request:review.draft.request} : {};
        const body = {...review.body, ...redo}, signature = JSON.stringify(body);
        review.preparing = signature;
        const {ok, data:started} = await send(this.csrfToken, 'prepare', body);
        if (!ok) {
          if (!live() || changed(started)) return;
          throw Error(started.error || this.t('crFailed'));
        }
        if (typeof started?.job !== 'string' || !started.job) throw Error(this.t('crFailed'));
        if (!live()) {
          // Reopening the same selection can attach to this very job while its first reply is in flight.
          const next = this.captionReview;
          if (next?.phase !== 'preparing' || (next.job ? next.job !== started.job : next.preparing !== signature))
            this.post(API + 'cancel', {job:started.job}).catch(() => {});
          return;
        }
        review.job = started.job;
        for (;;) {
          const s = await this.post(API + 'status', {job:started.job});
          if (!live()) return;
          if (changed(s)) return;
          review.progress = {stage:String(s.stage || ''), done:Number(s.done) || 0, total:Number(s.total) || 0};
          if (s.state === 'done') {
            if (!usable(s.draft) || (again.length && !sameDraft(review, s.draft))) throw Error(this.t('crFailed'));
            review.again = null;
            this.captionLoadDraft(s.draft);
            // A piece that was asked for and came back with an error is not "ready": its banner says why.
            const missed = s.draft.segments.some(seg => again.includes(seg.key) && seg.error);
            review.note = [s.draft.recovered === true ? this.t('crRecovered') : '',
              missed ? this.t('crRedoFailed') : this.t('crReady', {n:s.draft.segments.reduce((n, seg) => n + seg.captions.length, 0)}),
            ].filter(Boolean).join(' ');
            break;
          }
          if (s.state === 'cancelled') throw Error(this.t('crCancelled'));
          if (s.state !== 'running') throw Error(s.error || this.t('crFailed'));
          await new Promise(done => setTimeout(done, 400));
          if (!live()) return;
        }
      } catch (e) {
        if (live()) Object.assign(review, {phase:'error', error:e.message || this.t('crFailed')});
      } finally {
        if (live()) review.job = '';
      }
    },
    captionLoadDraft(draft) {
      const review = this.captionReview;
      undo = []; redo = []; editBase = null;
      media.clear();
      generation++;
      unanswered = null;
      synced.clear(); sent.clear(); regranted.clear();
      for (const seg of draft.segments) synced.set(seg.key, still(seg.captions));
      Object.assign(review, {draft, phase:'editing', undo:0, redo:0, dirty:{}, saveError:'', timeError:null, timesFor:null,
        seg:Math.min(review.seg, draft.segments.length - 1), position:0, spoken:null, single:null, stopAt:null,
        audioLoading:false, audioError:'', audioGone:false, previewKey:''});
      this.captionFindChanged();         // a replacement count belongs to the captions that were counted
      const seg = this.captionSeg();
      review.active = seg.captions[0]?.id ?? null;
      this.captionRefreshNote(draft);
      this.$nextTick?.(() => {
        this.captionAttachAudio();
        this.captionQueuePreview(0);
        part()?.querySelector('#cr-title')?.focus();
      });
    },
    captionCancelPrepare() {
      const review = this.captionReview;
      if (!review) return;
      // The work stops at its next step on the server. The page does not wait for that.
      if (!review.draft) return this.closeCaptionReview(false);
      if (review.job) this.post(API + 'cancel', {job:review.job}).catch(() => {});
      session++;
      Object.assign(review, {job:'', phase:'editing', again:null, note:this.t('crCancelled')});
      this.$nextTick?.(() => this.captionAttachAudio());
    },
    captionEscape() {
      const review = this.captionReview;
      if (!review || review.composing || review.confirming) return;
      const field = document.activeElement;
      if (review.ask) review.ask = null;
      else if (review.find.open) this.captionFindToggle(false);
      else if (review.phase === 'preparing') this.captionCancelPrepare();
      // Escape in a text field leaves the field. A second one closes the review; the draft is kept.
      else if (/^(TEXTAREA|INPUT|SELECT)$/.test(field?.tagName) && part()?.contains(field)) field.blur();
      else this.captionLeave();
    },
    // The close button closes, wherever the cursor is. While captions are being recognised it stops that.
    captionClose() {
      const review = this.captionReview;
      if (!review || review.confirming) return;
      if (review.phase === 'preparing') this.captionCancelPrepare();
      else this.captionLeave();
    },
    // Leaving through the page: what was typed is on the server first. When it cannot be saved the
    // sheet stays open and asks, instead of closing over edits that exist only here.
    async captionLeave(back = false) {
      const review = this.captionReview;
      if (!review || review.leaving || review.confirming) return;
      if (review.phase === 'editing' && review.draft) {
        this.captionCommit();
        review.leaving = true;
        const safe = await this.captionSettled();
        if (this.captionReview !== review) return;
        review.leaving = false;
        if (!safe) {
          // Newer captions were loaded meanwhile: the note says so, and the sheet stays for a look.
          if (review.saveError) review.ask = {type:'unsaved', back, text:review.saveError};
          return;
        }
      }
      if (back) this.captionBack(false);
      else this.closeCaptionReview(false);
    },
    captionAbandon() {
      if (this.captionReview?.ask?.type !== 'unsaved') return;
      const back = this.captionReview?.ask?.back;
      if (back) this.captionBack(false);
      else this.closeCaptionReview(false);
    },
    closeCaptionReview(save = true) {
      const review = this.captionReview;
      if (!review) return;
      if (save && review.phase === 'editing') {
        // The native dialog may already have closed. Keep the draft accessible if saving fails.
        const dialog = part();
        if (dialog && !dialog.open) dialog.showModal();
        return this.captionLeave();
      }
      clearTimeout(saveTimer); clearTimeout(previewTimer); clearTimeout(stopTimer);
      if (frame) cancelAnimationFrame(frame);
      frame = 0;
      if (review.job) this.post(API + 'cancel', {job:review.job}).catch(() => {});
      const audio = part('audio');
      if (audio) { audio.pause(); audio.removeAttribute('src'); audio.load(); }
      session++;
      media.clear();
      undo = []; redo = []; editBase = null; intent = null;
      synced.clear(); sent.clear(); flying = unanswered = null; regranted.clear();
      part()?.close();
      this.captionReview = null;
    },
    captionBack(save = true) {
      if (save && this.captionReview?.phase === 'editing') return this.captionLeave(true);
      const app = page(this), watch = this.captionReview?.watch;
      this.closeCaptionReview(false);
      app.$nextTick?.(() => app.openCommentaryEditor(watch));
    },

    // --- what is on screen ----------------------------------------------------------------------------
    captionWritable() { return writable(this.captionSeg()); },
    captionSeg() { return this.captionReview?.draft?.segments[this.captionReview.seg] || null; },
    // Length of what can be listened to: the isolated voice once it is loaded, the piece before that.
    captionTotal() {
      const review = this.captionReview, seg = this.captionSeg();
      void review?.mediaTick;
      return media.get(seg?.key)?.duration || seg?.length || 0;
    },
    // Browsers that cannot size a text field by its content get the height set here.
    captionFit(field) {
      if (grows || !field.scrollHeight) return;
      field.style.height = 'auto';
      field.style.height = field.scrollHeight + 'px';
    },
    captionSegOf(key) { return this.captionReview.draft.segments.find(s => s.key === key); },
    captionOf(id) { return this.captionSeg()?.captions.find(c => c.id === id) || null; },
    captionState(seg, c) {
      if (c.ai == null) return 'added';
      const o = seg.original[c.ai];
      return !o || o.text !== tidy(c.text) || o.start !== c.start || o.end !== c.end ? 'edited' : '';
    },
    captionChanges(seg) {
      const linked = new Set(seg.captions.filter(c => c.ai != null).map(c => c.ai));
      return seg.captions.filter(c => this.captionState(seg, c)).length + seg.original.filter((_, i) => !linked.has(i)).length;
    },
    captionTotalChanges() {
      return this.captionReview.draft.segments.reduce((n, s) => n + this.captionChanges(s), 0);
    },
    captionRowClass(c) {
      const review = this.captionReview;
      return [c.id === review.active ? 'active' : '', c.id === review.spoken && review.playing ? 'speaking' : '',
        this.captionState(this.captionSeg(), c)].filter(Boolean).join(' ');
    },
    captionAskText() {
      const ask = this.captionReview?.ask;
      if (!ask) return '';
      if (ask.type === 'redo') return this.t('crRedoAsk', {n:ask.n});
      if (ask.type === 'restore') return this.t('crRestoreAsk', {n:ask.n || ask.all});
      if (ask.type === 'confirm') return [ask.failed ? this.t('crAskFailed', {n:ask.failed}) : '',
        ask.blank ? this.t('crAskBlank', {n:ask.blank}) : ''].filter(Boolean).join(' ');
      if (ask.type === 'empty') return this.t('crEmpty');
      if (ask.type === 'changed') return this.t('crChanged');
      if (ask.type === 'unsaved') return this.t('crUnsaved', {e:ask.text || ''});
      return ask.text || this.t('crFailed');
    },
    captionPieceTitle(seg) {
      const rounds = seg.last_round > seg.round ? this.t('commentaryRounds', {first:seg.round, last:seg.last_round})
        : this.t('roundN', {r:seg.round});
      const twins = this.captionReview.draft.segments.filter(s => s.item === seg.item);
      return twins.length > 1 ? rounds + this.t('crPart', {i:twins.indexOf(seg) + 1, n:twins.length}) : rounds;
    },
    captionRoundMark(seg, i) {
      // A piece that runs through several rounds says where each one begins.
      if (!seg.rounds || seg.rounds.length < 2) return 0;
      const c = seg.captions[i], prev = seg.captions[i - 1];
      const hit = seg.rounds.filter(([, at]) => at > 0 && c.start >= at && (!prev || prev.start < at)).at(-1);
      return hit ? hit[0] : 0;
    },
    captionSummary() {
      const draft = this.captionReview?.draft;
      if (!draft) return [];
      const segs = draft.segments, names = [...new Set(segs.map(s => s.player).filter(Boolean))];
      const total = segs.reduce((n, s) => n + s.captions.length, 0), changed = this.captionTotalChanges();
      const open = segs.filter(s => s.status === 'failed').length;
      const language = {zh:'中文', en:'English'}[draft.language] || this.t('commentaryAuto');
      const rounds = segs.length === 1 ? this.captionPieceTitle(segs[0]) : this.t('crPieces', {n:segs.length});
      return [draft.demo, draft.map, names.join(' / '), rounds, this.t('crLanguage', {l:language}), this.t('crTotal', {n:total}),
        this.t('crModified', {n:changed}), open ? this.t('crStatusPartial', {n:open}) : this.t('crStatusDone')].filter(Boolean);
    },
    captionStage() {
      const {stage, done, total} = this.captionReview.progress;
      const key = {wait:'crStageWait', read:'crStageRead', matched:'crStageMatched', voice:'crStageVoice', engine:'crStageEngine',
        speech:'crStageSpeech', save:'crStageSave', cancel:'crStageCancel'}[stage] || 'crStageWait';
      return this.t(key, {i:done, n:total});
    },
    captionProgress() {
      const {stage, done, total} = this.captionReview.progress;
      if (stage === 'save') return 100;
      if (!total || !['voice', 'engine', 'speech'].includes(stage)) return stage === 'matched' ? 12 : 4;
      return Math.round(12 + 86 * (done - (stage === 'speech' ? .4 : .9)) / total);
    },
    captionSaveState() {
      const review = this.captionReview;
      if (review.saveError) return 'error';
      if (review.saving) return 'saving';
      if (Object.keys(review.dirty).length) return 'pending';
      return review.saved ? 'saved' : '';
    },
    captionSelectPiece(index) {
      const review = this.captionReview;
      if (index === review.seg || !review.draft.segments[index]) return;
      this.captionCommit();
      this.captionPause();
      Object.assign(review, {seg:index, position:0, spoken:null, single:null, stopAt:null, timeError:null, timesFor:null,
        audioLoading:false, audioError:'', audioGone:false, ask:null});
      review.find.pending = null;       // the count that was shown belonged to the piece that was open
      review.active = this.captionSeg().captions[0]?.id ?? null;
      this.$nextTick?.(() => {
        this.captionAttachAudio();
        this.captionQueuePreview(0);
        const list = part('.cr-list');
        if (list) list.scrollTop = 0;
      });
    },
    captionActivate(c) {
      const review = this.captionReview;
      if (review.active === c.id) return;
      review.active = c.id;
      if (review.timeError?.id !== c.id) review.timeError = null;
      this.captionQueuePreview();
    },
    captionReveal(id, focus = false, range = null) {
      const review = this.captionReview, seen = generation, piece = review.seg, request = ++revealRequest;
      this.$nextTick?.(() => {
        if (request !== revealRequest || this.captionReview !== review || seen !== generation || review.seg !== piece
            || (focus && review.active !== id)) return;
        const field = part()?.querySelector('#cr-text-' + id);
        if (!field) return;
        field.closest('.cr-row')?.scrollIntoView({block:'nearest'});
        if (focus) {
          field.focus({preventScroll:true});
          if (range) field.setSelectionRange(range[0], range[1]);
        }
      });
    },

    // --- every change goes through here ---------------------------------------------------------------
    captionMutate(keys, change) {
      const segs = keys.map(k => this.captionSegOf(k));
      const state = () => segs.map(s => [s.key, JSON.stringify(s.captions.map(row)), s.next]);
      const before = state();
      if (change() === false) return false;
      const after = state();
      if (before.every((b, i) => b[1] === after[i][1])) return true;
      this.captionRecord(before, after);
      return true;
    },
    captionRecord(before, after) {
      const review = this.captionReview;
      undo.push({before, after});
      if (undo.length > 200) undo.shift();
      redo = [];
      Object.assign(review, {undo:undo.length, redo:0, note:''});
      for (const [key] of after) this.captionTouch(key);
      this.captionQueuePreview();
    },
    captionApply(states) {
      const review = this.captionReview;
      for (const [key, json, next] of states) {
        const seg = this.captionSegOf(key);
        if (!seg) continue;
        seg.captions = JSON.parse(json);
        seg.next = next;
        this.captionTouch(key);
      }
      Object.assign(review, {undo:undo.length, redo:redo.length, timeError:null});
      const key = states[0]?.[0], index = review.draft.segments.findIndex(s => s.key === key);
      if (index >= 0 && index !== review.seg && states.length === 1) this.captionSelectPiece(index);
      if (!this.captionOf(review.active)) review.active = this.captionSeg().captions[0]?.id ?? null;
      this.captionQueuePreview();
    },
    captionUndo() {
      this.captionCommit();
      const step = undo.pop();
      if (!step) return;
      redo.push(step);
      this.captionApply(step.before);
    },
    captionRedo() {
      this.captionCommit();
      const step = redo.pop();
      if (!step) return;
      undo.push(step);
      this.captionApply(step.after);
    },

    // --- text -----------------------------------------------------------------------------------------
    captionFocus(c) {
      const seg = this.captionSeg();
      this.captionActivate(c);
      editBase = [seg.key, still(seg.captions), seg.next, c.text];
    },
    captionInput(c, field) {
      const seg = this.captionSeg();
      if (!editBase) editBase = [seg.key, still(seg.captions), seg.next, c.text];
      // The model follows the field on every event, also while an input method composes: a model that
      // lags behind would be written back over the composition.
      c.text = field.value;
      if (!this.captionReview.composing) this.captionTouch(seg.key);
      this.captionQueuePreview();
    },
    captionBlur(c, field) {
      // Input and composition events already update the model. On a quick focus
      // change the DOM can still contain the text from before Replace or Undo.
      const clean = tidy(c.text);
      if (c.text !== clean) c.text = clean;
      if (field.value !== clean) field.value = clean;
      this.captionCommit();
    },
    // One undo step for one visit to a text field, however much was typed in it.
    captionCommit() {
      const base = editBase, review = this.captionReview;
      editBase = null;
      if (!base || !review?.draft) return;
      const seg = this.captionSegOf(base[0]);
      if (!seg) return;
      const now = JSON.stringify(seg.captions.map(row));
      if (now !== base[1]) this.captionRecord([base], [[seg.key, now, seg.next]]);
    },
    captionTextKey(c, event) {
      if (event.isComposing || event.keyCode === 229) return;
      const seg = this.captionSeg(), i = seg.captions.indexOf(c);
      if (event.key === 'Enter') {
        event.preventDefault();
        if (event.ctrlKey || event.metaKey) return this.captionSplit(c, event.target.selectionStart);
        event.target.blur();
        const next = seg.captions[i + (event.shiftKey ? -1 : 1)];
        if (next) { this.captionActivate(next); this.captionReveal(next.id, true); }
      } else if (event.altKey && (event.key === 'ArrowDown' || event.key === 'ArrowUp')) {
        const next = seg.captions[i + (event.key === 'ArrowDown' ? 1 : -1)];
        if (next) { event.preventDefault(); this.captionActivate(next); this.captionReveal(next.id, true); }
      }
    },

    // --- add, delete, split, merge, restore -----------------------------------------------------------
    captionAdd(after = null) {
      const review = this.captionReview, seg = this.captionSeg();
      if (!writable(seg)) return;
      this.captionCommit();
      const rows = seg.captions, gaps = [];
      for (let i = 0; i <= rows.length; i++) gaps.push({at:i, lo:i ? rows[i - 1].end : 0, hi:i < rows.length ? rows[i].start : cap(seg)});
      const room = g => g && g.hi - g.lo >= MIN - 1e-9;
      const here = review.position, active = rows.findIndex(c => c.id === review.active);
      let gap = null, start = null;
      if (after) gap = [gaps[rows.indexOf(after) + 1]].find(room);
      else {
        // Paused where a sentence is missing: the new caption starts there. Otherwise it follows the selected one.
        gap = here > 0 ? gaps.find(g => here >= g.lo && here < g.hi && g.hi - Math.max(g.lo, here) >= MIN) : null;
        if (gap) start = Math.max(gap.lo, round2(here));
        else gap = [gaps[active + 1], ...gaps.slice(active + 2), ...gaps.slice(0, active + 1).reverse()].find(room);
      }
      if (!gap) {
        if (after) review.timeError = {id:after.id, text:this.t('crNoRoom')};
        else review.note = this.t('crNoRoom');
        return;
      }
      start = round2(start ?? gap.lo);
      const created = {id:seg.next, start, end:round2(Math.min(gap.hi, start + 2)), text:'', ai:null};
      this.captionMutate([seg.key], () => { seg.next++; seg.captions.splice(gap.at, 0, created); });
      Object.assign(review, {note:'', timeError:null, active:created.id});
      this.captionReveal(created.id, true);
    },
    captionDelete(c) {
      const review = this.captionReview, seg = this.captionSeg(), i = seg.captions.indexOf(c);
      if (i < 0) return;
      this.captionCommit();
      this.captionMutate([seg.key], () => { seg.captions.splice(i, 1); });
      review.active = (seg.captions[i] || seg.captions[i - 1])?.id ?? null;
      review.timeError = null;
    },
    captionSplit(c, caret = null) {
      const review = this.captionReview, seg = this.captionSeg(), i = seg.captions.indexOf(c);
      if (i < 0) return;
      this.captionCommit();
      if (c.end - c.start < 2 * MIN - 1e-9) { review.timeError = {id:c.id, text:this.t('crSplitShort')}; return; }
      const at = Number.isInteger(caret) ? caret : part()?.querySelector('#cr-text-' + c.id)?.selectionStart;
      let left = Number.isInteger(at) ? tidy(c.text.slice(0, at)) : '', right = Number.isInteger(at) ? tidy(c.text.slice(at)) : '';
      if (!left || !right) {
        // No cursor inside the text: break at the punctuation or space nearest the middle.
        const text = tidy(c.text), chars = [...text], middle = text.length / 2;
        const marks = [...text.matchAll(/[，。！？、；,.!?;\s]/g)].map(m => m.index + 1).filter(n => n < text.length);
        const best = marks.sort((a, b) => Math.abs(a - middle) - Math.abs(b - middle))[0];
        left = best ? tidy(text.slice(0, best)) : chars.slice(0, Math.round(chars.length / 2)).join('');
        right = best ? tidy(text.slice(best)) : chars.slice(Math.round(chars.length / 2)).join('');
      }
      if (!left || !right) { review.timeError = {id:c.id, text:this.t('crSplitText')}; return; }
      const share = units(left) / Math.max(1, units(left) + units(right));
      const middle = Math.min(round2(c.end - MIN), Math.max(round2(c.start + MIN), round2(c.start + (c.end - c.start) * share)));
      const second = {id:seg.next, start:middle, end:c.end, text:right, ai:null};
      this.captionMutate([seg.key], () => {
        seg.next++;
        c.text = left;
        c.end = middle;
        seg.captions.splice(i + 1, 0, second);
      });
      Object.assign(review, {timeError:null, active:second.id});
      this.captionReveal(second.id, true, [0, 0]);
    },
    captionMerge(c) {
      const review = this.captionReview, seg = this.captionSeg(), i = seg.captions.indexOf(c), next = seg.captions[i + 1];
      if (i < 0 || !next) return;
      this.captionCommit();
      const text = join(tidy(c.text), tidy(next.text));
      if (size(text) > MAX_TEXT) { review.timeError = {id:c.id, text:this.t('crTooLong')}; return; }
      const blank = !tidy(c.text);
      this.captionMutate([seg.key], () => {
        c.text = text;
        c.end = next.end;
        // An empty line joined with a recognised one is that recognised line: it keeps its original.
        if (c.ai == null && next.ai != null && blank) c.ai = next.ai;
        seg.captions.splice(i + 1, 1);
      });
      review.timeError = null;
      review.active = c.id;
    },
    captionRestoreOne(c) {
      const seg = this.captionSeg(), i = seg.captions.indexOf(c), o = seg.original[c.ai];
      if (i < 0 || !o) return;
      this.captionCommit();
      const {lo, hi} = this.captionBounds(seg, i);
      this.captionMutate([seg.key], () => {
        c.text = o.text;
        // Its own times, as far as the neighbours leave room for them.
        const start = Math.max(lo, o.start), end = Math.min(hi, o.end);
        if (end - start >= MIN - 1e-9) { c.start = start; c.end = end; }
      });
      this.captionReview.timeError = null;
    },
    captionRestore(all) {
      const review = this.captionReview;
      if (review.ask?.type !== 'restore') return;
      this.captionCommit();
      const segs = all ? review.draft.segments : [this.captionSeg()];
      this.captionMutate(segs.map(s => s.key), () => {
        for (const seg of segs) {
          seg.captions = seg.original.map((o, n) => ({id:n + 1, start:o.start, end:o.end, text:o.text, ai:n}));
          seg.next = seg.original.length + 1;
        }
      });
      review.ask = null;
      review.timeError = null;
      review.active = this.captionSeg().captions[0]?.id ?? null;
    },

    // --- times ------------------------------------------------------------------------------------------
    captionBounds(seg, i) {
      return {lo:i ? seg.captions[i - 1].end : 0, hi:i < seg.captions.length - 1 ? seg.captions[i + 1].start : cap(seg)};
    },
    captionTimeProblem(seg, i, field, value) {
      const c = seg.captions[i], {lo, hi} = this.captionBounds(seg, i);
      if (!Number.isFinite(value) || value < 0) return this.t('crBadTime');
      if (field === 'start') {
        if (value < lo - 1e-9) return this.t('crOverlapPrev', {t:clock(lo)});
        if (c.end - value < MIN - 1e-9) return this.t('crTooShort');
      } else {
        if (value > hi + 1e-9) return this.t(i < seg.captions.length - 1 ? 'crOverlapNext' : 'crPastEnd', {t:clock(hi)});
        if (value - c.start < MIN - 1e-9) return this.t('crTooShort');
      }
      return '';
    },
    captionSetTime(c, field, value) {
      const review = this.captionReview, seg = this.captionSeg(), i = seg.captions.indexOf(c);
      if (i < 0) return false;
      this.captionCommit();
      value = round2(value);
      const problem = this.captionTimeProblem(seg, i, field, value);
      if (problem) { review.timeError = {id:c.id, text:problem}; return false; }
      review.timeError = null;
      this.captionMutate([seg.key], () => { c[field] = value; });
      return true;
    },
    captionTimeTyped(c, field, input) {
      this.captionSetTime(c, field, parseClock(input.value));
      input.value = clock(c[field]);
    },
    captionNudge(c, field, direction) {
      const seg = this.captionSeg(), i = seg.captions.indexOf(c);
      if (i < 0) return;
      const {lo, hi} = this.captionBounds(seg, i);
      // A step that would cross a neighbour stops at it.
      const limit = field === 'start' ? [lo, round2(c.end - MIN)] : [round2(c.start + MIN), hi];
      const value = Math.min(limit[1], Math.max(limit[0], round2(c[field] + direction * NUDGE)));
      if (value !== c[field]) this.captionSetTime(c, field, value);
    },
    captionMark(c, field) {
      this.captionSetTime(c, field, this.captionReview.position);
    },
    captionToggleTimes(c) {
      const review = this.captionReview;
      this.captionActivate(c);
      review.timesFor = review.timesFor === c.id ? null : c.id;
      review.timeError = null;
    },

    // --- find and replace -------------------------------------------------------------------------------
    captionFindToggle(open) {
      revealRequest++;
      const find = this.captionReview.find;
      find.open = open ?? !find.open;
      find.pending = null;
      find.note = '';
      if (find.open) this.$nextTick?.(() => part()?.querySelector('#cr-find')?.select());
    },
    captionMatches() {
      const review = this.captionReview, find = review.find, query = find.query;
      if (!query || !review.draft) return [];
      const segs = find.scope === 'all' ? review.draft.segments : [this.captionSeg()], hits = [];
      for (const seg of segs) for (const c of seg.captions) {
        let hay = c.text, needle = query;
        if (!find.matchCase && c.text.toLowerCase().length === c.text.length && query.toLowerCase().length === query.length) {
          hay = hay.toLowerCase();
          needle = needle.toLowerCase();
        }
        for (let at = hay.indexOf(needle); at >= 0; at = hay.indexOf(needle, at + needle.length))
          hits.push({key:seg.key, id:c.id, at});
      }
      return hits;
    },
    captionMatchLabel() {
      const find = this.captionReview.find, n = this.captionMatches().length;
      if (!find.query) return '';
      return n ? this.t('crMatches', {i:Math.min(find.index, n - 1) + 1, n}) : this.t('crNoMatch');
    },
    captionFindChanged() {
      revealRequest++;
      Object.assign(this.captionReview.find, {index:0, pending:null, note:''});
    },
    // ``focus`` false: asked from the find field with Enter. The caption is shown and marked, and the
    // cursor stays where the query is typed, so the next Enter goes on to the next match.
    captionFindStep(direction, focus = true) {
      const review = this.captionReview, find = review.find, hits = this.captionMatches();
      if (!hits.length) return;
      this.captionCommit();
      find.pending = null;
      find.index = ((Math.min(find.index, hits.length - 1) + direction) % hits.length + hits.length) % hits.length;
      this.captionShowMatch(hits[find.index], focus);
    },
    captionShowMatch(hit, focus = true) {
      const review = this.captionReview, index = review.draft.segments.findIndex(s => s.key === hit.key);
      if (index !== review.seg) this.captionSelectPiece(index);
      this.captionActivate(hit);
      this.captionReveal(hit.id, focus, [hit.at, hit.at + review.find.query.length]);
    },
    captionReplaceOne() {
      revealRequest++;
      const review = this.captionReview, find = review.find, hits = this.captionMatches();
      if (!hits.length) return;
      this.captionCommit();
      const hit = hits[Math.min(find.index, hits.length - 1)], seg = this.captionSegOf(hit.key);
      const c = seg.captions.find(x => x.id === hit.id);
      const text = tidy(c.text.slice(0, hit.at) + find.replace + c.text.slice(hit.at + find.query.length));
      if (size(text) > MAX_TEXT) { find.note = this.t('crTooLong'); return; }
      this.captionMutate([seg.key], () => { c.text = text; });
      find.note = '';
      const left = this.captionMatches();
      find.index = 0;
      if (!left.length) return;
      // On to the first match after what was just written: a replacement that contains the query
      // ("simp" to "simple") is not replaced a second time.
      const order = find.scope === 'all' ? review.draft.segments : [this.captionSeg()];
      const place = h => [order.findIndex(x => x.key === h.key), this.captionSegOf(h.key).captions.findIndex(x => x.id === h.id), h.at];
      const done = [...place(hit).slice(0, 2), hit.at + find.replace.length];
      const next = left.findIndex(h => {
        const at = place(h);
        return at[0] !== done[0] ? at[0] > done[0] : at[1] !== done[1] ? at[1] > done[1] : at[2] >= done[2];
      });
      find.index = Math.max(0, next);
      // Advance and scroll without taking focus away from the search controls.
      this.captionShowMatch(left[find.index], false);
    },
    captionReplaceAsk() {
      const find = this.captionReview.find, hits = this.captionMatches();
      this.captionCommit();
      find.note = '';
      find.pending = hits.length ? {hits:hits.length, captions:new Set(hits.map(h => h.key + '/' + h.id)).size} : null;
    },
    captionReplaceAll() {
      const review = this.captionReview, find = review.find, hits = this.captionMatches();
      if (!find.pending) return;
      find.pending = null;
      if (!hits.length) return;
      const byCaption = new Map();
      for (const hit of hits) byCaption.set(hit.key + '/' + hit.id, [...(byCaption.get(hit.key + '/' + hit.id) || []), hit]);
      let changed = 0, replaced = 0, skipped = 0;
      // One step for the whole batch, so one undo brings every caption back.
      this.captionMutate([...new Set(hits.map(h => h.key))], () => {
        for (const group of byCaption.values()) {
          const c = this.captionSegOf(group[0].key).captions.find(x => x.id === group[0].id);
          let text = c.text;
          for (const hit of [...group].reverse())
            text = text.slice(0, hit.at) + find.replace + text.slice(hit.at + find.query.length);
          text = tidy(text);
          if (size(text) > MAX_TEXT) { skipped++; continue; }
          c.text = text;
          changed++;
          replaced += group.length;
        }
      });
      find.index = 0;
      find.note = this.t('crReplaced', {n:changed, m:replaced}) + (skipped ? this.t('crReplaceSkipped', {n:skipped}) : '');
    },

    // --- saving -----------------------------------------------------------------------------------------
    captionTouch(key) {
      const review = this.captionReview;
      review.dirty[key] = true;
      // A confirmation only covers the edits the user saw when it was offered.
      if (['redo','restore','confirm','unsaved','empty'].includes(review.ask?.type)) review.ask = null;
      review.find.pending = null;       // the count that was shown is no longer what a replacement would change
      clearTimeout(saveTimer);
      saveTimer = setTimeout(() => this.captionSave(), 700);
    },
    captionChangesFor(keys) {
      return keys.map(key => this.captionSegOf(key)).filter(Boolean)
        .map(seg => ({key:seg.key, stamp:seg.stamp, captions:seg.captions.map(row)}));
    },
    async captionSave() {
      const review = this.captionReview;
      if (!review?.draft) return true;
      clearTimeout(saveTimer);
      const keys = Object.keys(review.dirty);
      if (!keys.length) return !review.saveError;
      if (review.saving || review.composing) {
        saveTimer = setTimeout(() => this.captionSave(), 400);
        return false;
      }
      review.saving = true;
      review.dirty = {};
      const changes = this.captionChangesFor(keys);
      for (const change of changes) sent.set(change.key, JSON.stringify(change.captions));
      const {id, revision, request} = review.draft;
      // Retry from the revision actually seen. Only the server can tell whether this tab's last
      // write arrived. Its token permits that one extra revision, never a write by a different tab.
      const after = unanswered?.revision === revision ? unanswered.id : undefined;
      flying = {keys, id:crypto.randomUUID(), revision};
      const {ok, data, unanswered:lost} = await send(this.csrfToken, 'save',
        {id, revision, request, changes, save_id:flying.id, after});
      if (this.captionReview !== review) return false;
      if (lost) unanswered = flying;
      flying = null;
      review.saving = false;
      if (ok && (data.revision === revision + 1 || (after && data.revision === revision + 2))) {
        unanswered = null;
        for (const change of changes) synced.set(change.key, sent.get(change.key));
        review.draft.revision = data.revision;
        Object.assign(review, {saveError:'', saved:true});
        if (Object.keys(review.dirty).length) this.captionTouch(Object.keys(review.dirty)[0]);
        else this.captionRefreshNote(review.draft);
        return true;
      }
      if (data.stale && sameDraft(review, data.draft)) {
        this.captionAdopt(data.draft, keys);
        return false;
      }
      for (const key of keys) review.dirty[key] = true;
      review.saveError = data.error || this.t('crSaveFailed');
      return false;
    },
    // The server holds newer captions (recognised again, or changed in another window). A piece edited
    // here and untouched there keeps what is on screen and is saved again. A piece that changed there
    // is shown as the server has it, and the note names it: nothing is replaced without a word.
    captionAdopt(draft, keys = []) {
      const review = this.captionReview, old = review.draft, shown = old.segments[review.seg]?.key;
      this.captionCommit();
      const edited = new Set([...keys, ...Object.keys(review.dirty)]), kept = [], lost = [];
      for (const seg of draft.segments) {
        const mine = old.segments.find(s => s.key === seg.key);
        if (!mine || !edited.has(seg.key)) continue;
        const theirs = still(seg.captions);
        if (seg.stamp === mine.stamp && seg.status !== 'silent' && (theirs === synced.get(seg.key) || theirs === sent.get(seg.key)))
          kept.push([seg.key, mine.captions.map(row), mine.next]);
        else if (theirs !== still(mine.captions)) lost.push(seg);
      }
      this.captionPause();
      this.captionLoadDraft(draft);
      for (const [key, captions, next] of kept) {
        const seg = this.captionSegOf(key);
        seg.captions = captions;
        seg.next = Math.max(seg.next, next);
        review.dirty[key] = true;
      }
      const index = draft.segments.findIndex(s => s.key === shown);
      if (index >= 0) review.seg = index;
      review.active = this.captionSeg().captions[0]?.id ?? null;
      review.ask = null;
      review.note = lost.length
        ? this.t('crStaleLost', {p:lost.map(seg => this.captionPieceTitle(seg)).join(this.lang === 'zh' ? '、' : ', ')})
        : this.t('crStale');
      if (kept.length) this.captionTouch(kept[0][0]);
      return lost.length;
    },
    // True once everything typed is on the server. False when the server refused it, or when newer
    // captions were loaded while waiting: what is on screen then is not what was there before.
    async captionSettled() {
      const review = this.captionReview, seen = generation;
      for (let n = 0; n < 200 && this.captionReview === review; n++) {
        if (generation !== seen) return false;
        if (review.saving || review.composing) await new Promise(done => setTimeout(done, 60));
        else if (!Object.keys(review.dirty).length) return !review.saveError;
        else if (!await this.captionSave() && review.saveError) return false;
      }
      return false;
    },
    async captionSaveDraft() {
      const review = this.captionReview, seen = generation;
      this.captionCommit();
      if (await this.captionSettled() && this.captionReview === review && generation === seen) review.note = this.t('crDraftSaved');
    },
    // Only unloading the whole page needs keepalive. One guarded write covers every changed
    // piece, including the latest text in an autosave that may or may not have arrived yet.
    captionPending() {
      const review = this.captionReview;
      if (!review?.draft || review.phase !== 'editing') return null;
      this.captionCommit();
      const keys = [...new Set([...Object.keys(review.dirty), ...(flying?.keys || [])])];
      if (!keys.length) return null;
      const {id, revision, request} = review.draft;
      const after = flying?.id ?? (unanswered?.revision === revision ? unanswered.id : undefined);
      const body = {id, revision, request, changes:this.captionChangesFor(keys), after};
      return {body, fits:new TextEncoder().encode(JSON.stringify(body)).length <= KEEPALIVE_BYTES};
    },
    captionBeforeUnload(event) {
      const pending = this.captionPending();
      if (!pending || (pending.fits && !this.captionReview.saveError)) return;
      // A failed save or too many bytes for keepalive: try a normal save and let the user stay.
      event.preventDefault();
      event.returnValue = true;
      this.captionSave();
    },
    async captionFlush() {
      const review = this.captionReview, pending = this.captionPending(), seen = generation;
      if (!pending) return;
      if (!pending.fits) return this.captionSave();
      clearTimeout(saveTimer);
      const {ok, data} = await send(this.csrfToken, 'save', pending.body, true);
      // The page can be restored from the browser cache. Keep dirty flags unless acknowledged.
      if (this.captionReview !== review || review.saving || seen !== generation) return;
      if (!ok || !Number.isSafeInteger(data.revision)) {
        review.saveError = data.error || this.t('crSaveFailed');
        return;
      }
      if (data.revision <= review.draft.revision) return;
      review.draft.revision = data.revision;
      unanswered = null;
      for (const change of pending.body.changes) {
        const value = JSON.stringify(change.captions);
        synced.set(change.key, value);
        if (still(this.captionSegOf(change.key).captions) === value) delete review.dirty[change.key];
      }
      Object.assign(review, {saveError:'', saved:true});
    },

    // --- listening ----------------------------------------------------------------------------------------
    async captionAttachAudio(force = false) {
      const review = this.captionReview, seg = this.captionSeg(), audio = part('audio');
      if (!review || !seg || !audio) return null;
      const seen = generation, current = ++audioRequest;
      const live = () => this.captionReview === review && review.phase === 'editing' && generation === seen
        && current === audioRequest && this.captionSeg() === seg;
      if (!seg.audio) { review.audioLoading = false; audio.removeAttribute('src'); return null; }
      let found = force ? null : media.get(seg.key);
      if (!found) {
        Object.assign(review, {audioLoading:true, audioError:'', audioGone:false});
        try {
          const r = await this.post(API + 'audio', {id:review.draft.id, key:seg.key});
          if (!live()) return null;
          if (!/^\/api\/commentary\/media\/[a-zA-Z0-9_-]+$/.test(r?.src) || !Number.isFinite(r.duration) || r.duration <= 0)
            throw Error(this.t('crAudioFailed'));
          found = {src:r.src, duration:r.duration, peaks:Array.isArray(r.peaks) ? r.peaks.filter(Number.isFinite) : []};
          media.set(seg.key, found);
        } catch (e) {
          if (live())
            Object.assign(review, {audioError:e.message || this.t('crAudioFailed'), audioGone:true});
        } finally {
          if (live()) review.audioLoading = false;
        }
      }
      if (!found || !live()) return null;
      review.audioLoading = false;
      if (force || audio.error || audio.getAttribute('src') !== found.src) {
        audio.preload = 'auto';
        audio.src = found.src;
        audio.load();
      }
      audio.playbackRate = review.rate;
      review.mediaTick++;
      return found;
    },
    async captionPlay(c = null) {
      const review = this.captionReview, audio = part('audio');
      if (!review || !audio) return;
      const wanted = intent = {c};
      const found = await this.captionAttachAudio();
      if (intent !== wanted || this.captionReview !== review) return;
      if (!found) { intent = null; return; }
      const total = found.duration;
      if (c) {
        this.captionActivate(c);
        review.single = c.id;
        review.stopAt = review.continuous ? null : Math.min(total, c.end + review.context);
        review.position = Math.max(0, c.start - review.context);
      } else {
        review.single = null;
        review.stopAt = null;
        if (review.position >= total - .05) review.position = 0;
      }
      review.audioError = '';
      try {
        audio.currentTime = review.position;
        audio.playbackRate = review.rate;
        await audio.play();
        if (intent !== wanted || this.captionReview !== review) return;
        intent = null;
        review.playing = true;
        this.captionWatch();
        this.captionArmStop();
      } catch (e) {
        // Stopped before it began (a pause, another piece): nothing is wrong with the voice. A file
        // that cannot be read is reported by the element itself, which asks for a new address once.
        if (intent !== wanted || this.captionReview !== review || audio.error) return;
        intent = null;
        if (e?.name === 'AbortError') return;
        Object.assign(review, {playing:false, audioError:this.t('crAudioFailed')});
      }
    },
    captionRowPlay(c) {
      const review = this.captionReview;
      if (review.playing && review.single === c.id) this.captionPause();
      else this.captionPlay(c);
    },
    captionReplay() {
      const c = this.captionOf(this.captionReview.active);
      if (c) this.captionPlay(c);
    },
    captionToggle() {
      if (this.captionReview.playing) this.captionPause();
      else this.captionPlay();
    },
    captionPause() {
      const review = this.captionReview, audio = part('audio');
      intent = null;
      if (frame) cancelAnimationFrame(frame);
      frame = 0;
      clearTimeout(stopTimer);
      if (!review) return;
      review.playing = false;
      review.single = null;
      review.stopAt = null;
      audio?.pause();
    },
    captionWatch() {
      if (frame) cancelAnimationFrame(frame);
      const tick = () => {
        frame = 0;
        const review = this.captionReview, audio = part('audio');
        if (!review?.playing || !audio) return;
        this.captionProgressed(audio);
        if (this.captionReview?.playing) frame = requestAnimationFrame(tick);
      };
      frame = requestAnimationFrame(tick);
    },
    // One line ends on time also in a window that gets no animation frames: a timer set for its end.
    captionArmStop() {
      clearTimeout(stopTimer);
      const review = this.captionReview, audio = part('audio');
      if (!review?.playing || review.stopAt == null || !audio) return;
      const left = (review.stopAt - audio.currentTime) / (audio.playbackRate || 1) * 1000;
      stopTimer = setTimeout(() => {
        if (this.captionReview !== review || audio !== part('audio')) return;
        this.captionProgressed(audio);
        this.captionArmStop();
      }, Math.max(30, left));
    },
    // Also called by the element's own events: a window in the background gets no animation frames.
    captionProgressed(audio) {
      const review = this.captionReview, seg = this.captionSeg();
      if (!review || !seg || audio !== part('audio') || media.get(seg.key)?.src !== audio.getAttribute('src')) return;
      const stop = review.stopAt;
      if (review.playing && stop != null && (audio.ended || audio.currentTime >= stop)) {
        this.captionPause();
        review.position = stop;
        // The element is put where the line ends too, so that what it reports next is that very place.
        if (!audio.ended && audio.currentTime !== stop) { try { audio.currentTime = stop; } catch { /* stays where it stopped */ } }
      } else {
        review.position = audio.currentTime;
        if (review.playing && (audio.ended || audio.paused)) this.captionPause();
      }
      const at = review.position;
      const spoken = seg.captions.find(c => at >= c.start && at < c.end)?.id ?? null;
      if (spoken !== review.spoken) {
        review.spoken = spoken;
        if (spoken != null && review.playing && review.follow) {
          if (review.single == null || review.continuous) this.captionActivate({id:spoken});
          this.captionReveal(spoken);
        }
      }
    },
    captionAudioFailed() {
      const review = this.captionReview, seg = this.captionSeg(), audio = part('audio');
      const dead = audio?.getAttribute('src');
      if (!review || !seg || !dead || media.get(seg.key)?.src !== dead) return;
      const wanted = intent;
      this.captionPause();
      media.delete(seg.key);
      if (!regranted.has(seg.key)) {
        // The address may have lapsed (the voice file was written anew): ask for a new one, once.
        regranted.add(seg.key);
        intent = wanted;
        this.captionAttachAudio(true).then(found => {
          if (intent !== wanted || !wanted) return;
          intent = null;
          if (found && this.captionReview === review && this.captionSeg() === seg) this.captionPlay(wanted.c);
        });
        return;
      }
      Object.assign(review, {audioError:this.t('crAudioFailed'), audioGone:true});
    },
    captionSeek(event) {
      const review = this.captionReview, seg = this.captionSeg(), audio = part('audio');
      const box = event.currentTarget.getBoundingClientRect();
      const total = this.captionTotal();
      if (!total || !box.width) return;
      const at = Math.min(total, Math.max(0, (event.clientX - box.left) / box.width * total));
      review.position = at;
      review.stopAt = null;
      review.single = null;
      if (audio?.getAttribute('src')) audio.currentTime = at;
      const under = seg.captions.find(c => at >= c.start && at < c.end);
      review.spoken = under?.id ?? null;
      if (under) { this.captionActivate(under); this.captionReveal(under.id); }
    },
    captionStep(direction) {
      const review = this.captionReview, seg = this.captionSeg(), audio = part('audio');
      const total = this.captionTotal();
      review.position = Math.min(total, Math.max(0, review.position + direction));
      if (audio?.getAttribute('src')) audio.currentTime = review.position;
    },
    // Runs the preparation again: for a piece that failed, for a voice file that is gone, or, with
    // ``keys``, to recognise those pieces anew. Edits are on the server before it starts.
    async captionAgain(keys = [], retry = false) {
      const review = this.captionReview;
      if (!review || review.confirming || review.leaving || review.phase !== 'editing') return;
      this.captionCommit();
      // Saving another piece can take a moment. The user has not agreed to
      // overwrite any new text typed into this piece during that wait.
      const before = keys.map(key => still(this.captionSegOf(key).captions));
      if (!await this.captionSettled() || this.captionReview !== review || review.phase !== 'editing'
          || review.confirming || review.leaving) return;
      if (keys.some((key, i) => before[i] !== still(this.captionSegOf(key).captions))) {
        review.note = this.t('crRedoChanged');
        return;
      }
      this.captionPrepare(keys, retry);
    },
    captionSetRate(rate) {
      const review = this.captionReview, audio = part('audio');
      review.rate = SPEEDS.includes(rate) ? rate : 1;
      if (audio) audio.playbackRate = review.rate;
      this.captionArmStop();
    },
    captionDraw() {
      const review = this.captionReview, seg = this.captionSeg(), canvas = part('.cr-wave');
      if (!review || !seg || !canvas) return;
      const found = media.get(seg.key), total = this.captionTotal() || 1;
      const ratio = window.devicePixelRatio || 1, w = canvas.clientWidth, h = canvas.clientHeight;
      if (!w || !h) return;
      if (canvas.width !== Math.round(w * ratio) || canvas.height !== Math.round(h * ratio)) {
        canvas.width = Math.round(w * ratio);
        canvas.height = Math.round(h * ratio);
      }
      const g = canvas.getContext('2d'), look = getComputedStyle(canvas);
      const ink = look.getPropertyValue('--label-2').trim() || '#888', accent = look.getPropertyValue('--accent').trim() || '#0a84ff';
      g.setTransform(ratio, 0, 0, ratio, 0, 0);
      g.clearRect(0, 0, w, h);
      for (const c of seg.captions) {
        const lit = c.id === review.active;
        g.globalAlpha = lit ? .3 : .12;
        g.fillStyle = lit ? accent : ink;
        g.fillRect(c.start / total * w, 0, Math.max(1, (c.end - c.start) / total * w - 1), h);
      }
      const peaks = found?.peaks || [], bars = Math.min(peaks.length, Math.floor(w / 3)), levels = [];
      // A bar is the average loudness of its stretch, against the loudest one: the pauses between
      // sentences show, where the loudest instant of every stretch would draw one solid block.
      for (let i = 0; i < bars; i++) {
        let sum = 0, n = 0;
        for (let j = Math.floor(i * peaks.length / bars); j < Math.floor((i + 1) * peaks.length / bars); j++) { sum += (peaks[j] / 100) ** 2; n++; }
        levels.push(n ? sum / n : 0);
      }
      const loudest = Math.max(.02, ...levels);
      g.globalAlpha = .75;
      g.fillStyle = ink;
      for (let i = 0; i < bars; i++) {
        const tall = Math.max(1, Math.pow(levels[i] / loudest, .7) * (h - 8));
        g.fillRect(i * w / bars, (h - tall) / 2, Math.max(1, w / bars - 1), tall);
      }
      g.globalAlpha = 1;
      g.fillStyle = accent;
      g.fillRect(Math.min(w - 2, Math.max(0, review.position / total * w - 1)), 0, 2, h);
    },

    // --- how it will look ---------------------------------------------------------------------------------
    captionQueuePreview(delay = 350) {
      clearTimeout(previewTimer);
      previewTimer = setTimeout(() => this.captionPreviewNow(), delay);
    },
    async captionPreviewNow() {
      const review = this.captionReview;
      if (!review || review.phase !== 'editing' || this.commentaryStyleError()) return;
      const input = () => [tidy(this.captionOf(review.active)?.text ?? ''), {...this.commentaryStyle()}];
      const [text, style] = input(), seen = generation;
      const key = JSON.stringify([text, style]);
      if (key === review.previewKey) { review.previewError = ''; return; }
      if (review.previewBusy) { review.previewAgain = true; return; }
      const current = () => this.captionReview === review && review.phase === 'editing' && generation === seen
        && !this.commentaryStyleError() && JSON.stringify(input()) === key;
      review.previewBusy = true;
      try {
        const r = await this.post(API + 'preview', {text, style});
        if (!current()) return;
        if (!/^data:image\/png;base64,[A-Za-z0-9+/=]+$/.test(r?.image || '')) throw Error(this.t('crPreviewFailed'));
        Object.assign(review, {preview:r.image, previewScale:Number(r.scale) || 100, previewKey:key, previewError:''});
      } catch (e) {
        if (current()) review.previewError = e.message || this.t('crPreviewFailed');
      } finally {
        if (this.captionReview === review) {
          review.previewBusy = false;
          if (review.previewAgain || !current()) { review.previewAgain = false; this.captionQueuePreview(); }
        }
      }
    },
    captionStyle(field, value) {
      this.setCommentaryStyle(field, value);
      this.captionQueuePreview();
    },

    // --- recognise again, confirm -----------------------------------------------------------------------
    captionRetryPiece() {
      const seg = this.captionSeg();
      if (seg?.status === 'failed') this.captionAgain([seg.key], true);
    },
    captionRedoAsk() {
      const review = this.captionReview, seg = this.captionSeg();
      this.captionCommit();
      const changed = this.captionChanges(seg);
      if (changed) review.ask = {type:'redo', n:changed};
      else this.captionAgain([seg.key]);
    },
    captionRedoNow() {
      const review = this.captionReview, seg = this.captionSeg();
      if (review.ask?.type !== 'redo') return;
      review.ask = null;
      // Named, so that a piece that had failed and was captioned by hand is recognised too.
      this.captionAgain([seg.key]);
    },
    captionRestoreAsk() {
      const review = this.captionReview;
      this.captionCommit();
      const here = this.captionChanges(this.captionSeg());
      const all = review.draft.segments.reduce((n, s) => n + this.captionChanges(s), 0);
      if (all) review.ask = {type:'restore', n:here, all, many:review.draft.segments.length > 1 && all > here};
    },
    captionConfirmLabel() {
      const review = this.captionReview;
      return this.t(review.watch && this.job.state !== 'running' ? 'crConfirmRecord' : 'crConfirmQueue');
    },
    async captionConfirm(sure = false) {
      const review = this.captionReview;
      if (!review || review.phase !== 'editing' || review.confirming || review.leaving) return;
      this.captionCommit();
      if (sure && review.ask?.type !== 'confirm') return;
      const segs = review.draft.segments;
      const blank = segs.reduce((n, s) => n + s.captions.filter(c => !tidy(c.text)).length, 0);
      const written = segs.reduce((n, s) => n + s.captions.length, 0) - blank;
      review.note = '';
      // A size that cannot be drawn would stop the task from being added after the review had closed.
      const style = this.commentaryStyleError?.();
      if (style) { review.styleOpen = true; review.ask = {type:'error', text:style}; return; }
      if (!written) { review.ask = {type:'empty'}; return; }
      // A piece that failed and was captioned by hand has its captions: only the empty ones are named.
      const failed = segs.filter(s => s.status === 'failed' && !s.captions.some(c => tidy(c.text))).length;
      if (!sure && (failed || blank)) { review.ask = {type:'confirm', failed, blank}; return; }
      review.ask = null;
      const now = this.captionRequest();
      if (!now || JSON.stringify(now) !== review.signature) { review.ask = {type:'changed'}; return; }
      review.confirming = true;
      this.captionPause();
      try {
        // What is frozen is what is on screen: every edit is on the server before it is confirmed.
        const seen = generation, settled = await this.captionSettled();
        if (this.captionReview !== review || review.phase !== 'editing') return;
        // Newer captions were loaded while saving. They are shown with a note, and nothing unseen is confirmed.
        if (generation !== seen) return;
        if (!settled) throw Error(review.saveError || this.t('crSaveFailed'));
        const {ok, data:done} = await send(this.csrfToken, 'confirm',
          {id:review.draft.id, request:review.draft.request, revision:review.draft.revision});
        if (this.captionReview !== review) return;
        if (!ok && done.stale && sameDraft(review, done.draft)) { this.captionAdopt(done.draft); return; }
        if (!ok) throw Error(done.error || this.t('crFailed'));
        if (!/^[0-9a-f]{64}$/.test(done.sha256 || '')) throw Error(this.t('crFailed'));
        // A refreshed page can have a different source or even subtitles off while
        // the server freezes this draft. Never submit the replacement selection.
        if (JSON.stringify(this.captionRequest()) !== review.signature) {
          review.ask = {type:'changed'};
          return;
        }
        const app = page(this), watch = review.watch;
        this.closeCaptionReview(false);
        app.commentarySubmitting = true;
        let added;
        try { added = await app.submitReel(watch, false, {sha256:done.sha256}); }
        finally { app.commentarySubmitting = false; }
        // The page stopped before asking the server (something changed meanwhile, or the check before
        // recording said no). The confirmed captions are kept: say that nothing was added.
        if (added === undefined) app.toast(app.t('crNotQueued'));
      } catch (e) {
        if (this.captionReview === review) review.ask = {type:'error', text:e.message || this.t('crFailed')};
      } finally {
        review.confirming = false;
      }
    },

    // --- keys ---------------------------------------------------------------------------------------------
    captionKeys(event) {
      const review = this.captionReview;
      if (!review || review.phase !== 'editing' || review.confirming || event.isComposing || event.keyCode === 229) return;
      const target = event.target, command = event.ctrlKey || event.metaKey;
      const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName);
      // A caption field that was not typed in since the cursor entered it has nothing of its own to
      // undo: there Ctrl+Z takes back the last step (a split, a merge, a replacement), as it says on screen.
      const steps = !typing || (target.classList.contains('cr-text')
        && (!editBase || editBase[3] === target.value) && !review.composing);
      const key = (event.key || '').toLowerCase();
      if (command && key === 'f') { event.preventDefault(); this.captionFindToggle(true); }
      else if (command && key === 's') { event.preventDefault(); this.captionSaveDraft(); }
      else if (command && steps && key === 'z') { event.preventDefault(); event.shiftKey ? this.captionRedo() : this.captionUndo(); }
      else if (command && steps && key === 'y') { event.preventDefault(); this.captionRedo(); }
      else if (event.key === ' ' && !typing && !target.closest('button, summary, a, [role="button"], [role="tab"], [role="radio"]')) {
        event.preventDefault();
        this.captionToggle();
      }
    },
  };
}
