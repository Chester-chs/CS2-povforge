// The editor works on a copy. Confirmed times belong to one player and one exact run of rounds.
function commentaryState() {
  const defaults = {font:'Microsoft YaHei', size:52, color:'#FFFFFF'};
  const fonts = {
    'Microsoft YaHei':'微软雅黑', SimHei:'黑体', SimSun:'宋体', DengXian:'等线',
    KaiTi:'楷体', FangSong:'仿宋', Arial:'Arial（英文）', 'Segoe UI':'Segoe UI（英文）'
  };
  const cutKey = item => JSON.stringify([item.steamid, item.round, item.end_round ?? item.round]);
  const blankDraft = () => ({commentaryOnly:true, title:'', titleEdited:false, mode:'same', content:'kills',
    steamid:'', sources:[], items:[], reordered:false, weapons:[], traits:[]});
  const floorTime = seconds => Math.floor(seconds * 100 + 1e-8) / 100;
  const outroEnd = (round, seconds) => round.end + (seconds ?? round.buy_seconds);
  // User times are relative to freeze end in the first and last round respectively.
  // Only the estimate spans the intervening rounds. Never send the offset as a cut.
  function segmentClock(details, item) {
    const rounds = details?.rounds || [], first = rounds.find(r => r.number === item.round);
    const last = item.end_round ? rounds.find(r => r.number === item.end_round) : first;
    let offset = 0;
    if (item.end_round) {
      if (Number.isFinite(first?.offset) && Number.isFinite(last?.offset)) offset = last.offset - first.offset;
      else for (let n = item.round; n < item.end_round; n++) {
        const prior = rounds.find(r => r.number === n);
        offset += prior?.end + (prior?.buy_seconds ?? 0);
      }
    }
    // The demo may keep recording for several minutes after the last result.
    const boundary = r => {
      if (!r || r.number !== rounds.at(-1)?.number || r.highlight_end == null) return r?.end;
      if (!Number.isFinite(r.result)) return r.highlight_end;
      // The final picture runs through the post-round tail of a late exit frag.
      const event = Math.max(r.result, ...(details.events || []).filter(e => e.round === r.number).map(e => e.time));
      return Math.min(r.end, event + r.highlight_end - r.result);
    };
    const end = boundary(last);
    return {timing:last, offset, autoStart:-(first?.buy_before ?? 0), autoEnd:end,
      startStop:first?.end, startMax:floorTime(boundary(first) ?? 0), max:floorTime(end ?? 0),
      startClockEnd:Math.min(clockStart, first?.result ?? clockStart),
      clockEnd:Math.min(clockStart, last?.result ?? clockStart)};
  }

  // Convert only entered fields. A rounded display of the automatic cut must never become an override.
  const clockStart = 115;
  function parseTime(value, countdown) {
    const s = value.trim().replace('：', ':');
    if (!s) return null;
    const match = /^(?:(\d+):([0-5]\d)|(\d+))(?:\.(\d{1,2}))?$/.exec(s);
    if (!match) return NaN;
    const seconds = match[3] ? Number(match[3]) : Number(match[1]) * 60 + Number(match[2]);
    const ticks = seconds * 100 + Number((match[4] || '').padEnd(2, '0'));
    return (countdown ? clockStart * 100 - ticks : ticks) / 100;
  }
  function displayTime(seconds, countdown) {
    if (seconds == null) return '';
    const ticks = Math.round(seconds * 100);
    if (!countdown || ticks > clockStart * 100) return String(ticks / 100);
    const left = clockStart * 100 - ticks;
    const mm = Math.floor(left / 6000), ss = String(Math.floor(left / 100) % 60).padStart(2, '0');
    return mm + ':' + ss + (left % 100 ? '.' + String(left % 100).padStart(2, '0') : '');
  }

  function parseBroadcastTime(value) {
    const fields = value.trim().replaceAll('：', ':').split(':');
    if (fields.length > 3) return NaN;
    const hours = fields.length === 3 ? fields.shift() : null;
    if (hours != null && (!/^\d+$/.test(hours) || !/^[0-5]\d$/.test(fields[0]))) return NaN;
    const rest = parseTime(fields.join(':'), false);
    if (rest == null) return NaN;
    const ticks = Number(hours) * 360000 + Math.round(rest * 100);
    return Number.isSafeInteger(ticks) ? ticks / 100 : NaN;
  }
  function broadcastTime(seconds) {
    if (!Number.isFinite(seconds)) return '';
    const ticks = Math.round(seconds * 100), pad = n => String(n).padStart(2,'0');
    const hours = Math.floor(ticks / 360000);
    return (hours ? hours + ':' : '') + pad(Math.floor(ticks / 6000) % 60) + ':' +
      pad(Math.floor(ticks / 100) % 60) + '.' + pad(ticks % 100);
  }

  return {
    commentaryDraft:null, standardDraft:null,
    commentaryEditor:null, commentarySubmitting:false, commentaryFonts:fonts,
    switchCommentaryDraft(enabled) {
      if (!!this.reel.commentaryOnly === enabled) return;
      if (this.commentaryEditor) this.closeCommentaryEditor();
      this.dragFrom = null;
      if (enabled) {
        if (this.musicPreviewing) this.stopMusicPreview();
        this.standardDraft = this.reel;
        this.reel = this.commentaryDraft || blankDraft();
        this.commentaryDraft = null;
      } else {
        this.commentaryDraft = this.reel;
        this.reel = this.standardDraft;
        this.standardDraft = null;
      }
      // An inspection can complete while its owning workspace is in the background.
      if (this.reel.pendingSources?.length) {
        this.recompute(this.reel.pendingSources);
        this.reel.pendingSources = [];
      }
    },
    chooseCommentaryDemo(path) {
      if (this.activeMode !== 'commentary' || !path) return;
      if (this.reelSrc(path)) return this.editReel();
      this.leaveInspection();
      this.reel = blankDraft();
      const ready = this.addSources([path], this.reel);
      this.editReel();
      return ready;
    },
    // Keep individual rows for picking and drag-and-drop. Editing and recording share this grouping.
    commentarySegments(items = null) {
      if (!items && this.weaponFiltered && this.reel.commentaryRanges) return this.reel.commentaryRanges;
      const segments = [];
      for (const item of items || this.reel.items) {
        const prev = segments.at(-1);
        if (prev && prev.path === item.path && prev.steamid === item.steamid &&
            (prev.end_round ?? prev.round) + 1 === item.round) prev.end_round = item.round;
        else segments.push({...item});
      }
      return segments;
    },
    commentarySegmentTitle(item) {
      return item.end_round ? this.t('commentaryRounds', {first:item.round,last:item.end_round})
        : this.t('roundN', {r:item.round});
    },
    commentaryHitLabel(anchor, events) {
      const hits = [...new Set(events.map(e => e.round))].map(r => this.t('roundN', {r})).join(this.lang === 'zh' ? '、' : ', ');
      return this.t('commentaryAnchorHits', {anchor:this.commentarySegmentTitle(anchor), hits});
    },
    commentaryRoundSummary() {
      if (!this.reel.broadcastHits) return this.commentarySegments(this.reel.items).map(s => this.commentarySegmentTitle(s)).join(' · ');
      return this.reel.items.map(c => c.broadcastEvents ? this.commentaryHitLabel(c.anchor, c.broadcastEvents)
        : this.commentarySegmentTitle(c)).join(' · ');
    },
    commentaryCount() {
      const n = this.weaponFiltered ? this.commentaryShots(true)?.length : this.commentarySegments().length;
      return this.t('commentarySegments', {n:n ?? '—'});
    },
    recomputeCommentary() {
      const source = this.reel.sources[0];
      const picked = source && this.pickedRounds(source);
      const keys = new Set(this.reel.items.map(item => item.key));
      const chosen = this.restoreReelOrder(this.reelCandidates.filter(item =>
        picked ? picked.includes(item.round) : keys.has(item.key)));
      this.reel.commentaryRanges = null;
      this.reel.commentaryPreview = null;
      this.reel.broadcastHits = null;
      this.reel.items = this.weaponSelectionEmpty ? [] : chosen;
      if (this.weaponFiltered) {
        // Preserve the original range and its custom endpoints even if the first or
        // last round is filtered out. Only the actual hits appear in the list.
        const ranges = this.commentarySegments(chosen).filter(range => this.commentaryCut(range)?.commentary_start != null ||
          chosen.some(c => c.round >= range.round && c.round <= (range.end_round ?? range.round) && c.k > 0));
        this.reel.commentaryRanges = ranges;
        const shots = this.commentaryShots(true);
        const preview = new Map();
        const hits = new Map();
        for (const item of chosen) {
          const index = ranges.findIndex(r => r.round <= item.round && (r.end_round ?? r.round) >= item.round);
          if (index < 0) continue;
          const range = ranges[index];
          const pending = !shots && (item.k > 0 || (range.round === item.round && this.commentaryCut(range)?.commentary_start != null));
          const events = (shots || []).filter(s => s.index === index).flatMap(s => s.events);
          // Round buttons and edits refer to the sync selection. A VOD interval
          // can contain kills outside it, so count those on their actual rounds.
          const keptEvents = events.filter(e => e.round === item.round);
          const broadcast = this.commentaryCut(range)?.commentary_start != null;
          const broadcastEvents = broadcast ? events.filter(e => e.round === item.round ||
            (range.round === item.round && (e.round < range.round || e.round > (range.end_round ?? range.round)))) : null;
          for (const e of broadcastEvents || []) hits.set(e.round, (hits.get(e.round) || 0) + 1);
          const k = keptEvents.length, hs = (broadcastEvents || keptEvents).filter(e => e.headshot).length;
          preview.set(item.key, {...item, keptEvents, pending, k, hs, ownKills:k,
            ...(broadcastEvents?.length ? {anchor:range, broadcastEvents} : {})});
        }
        if (hits.size) this.reel.broadcastHits = hits;
        this.reel.commentaryPreview = preview;
        this.reel.items = [...preview.values()].filter(c => c.pending || c.k || c.broadcastEvents);
      }
      this.nameReel();
    },
    resetCommentaryDraft(src) {
      if (this.commentaryEditor) this.closeCommentaryEditor();
      const hadCuts = !!src.commentaryCuts;
      // Switching away and back while preflight is pending still cancels the earlier request.
      src.commentaryRevision = (src.commentaryRevision || 0) + 1;
      delete src.commentaryCuts;
      delete src.commentaryElapsed;
      delete src.commentaryStyle;
      delete src.commentaryDuration;
      delete src.commentaryWindows;
      if (hadCuts && this.weaponFiltered && this.reel.commentaryOnly) this.recomputeCommentary();
    },
    commentaryStyle() { return this.commentarySource?.commentaryStyle || defaults; },
    setCommentaryStyle(field, value) {
      const src = this.commentarySource;
      if (!src) return;
      const style = field ? {...this.commentaryStyle(), [field]:value} : defaults;
      if (Object.keys(defaults).every(k => defaults[k] === style[k])) delete src.commentaryStyle;
      else src.commentaryStyle = style;
    },
    commentaryStyleError() {
      const {size} = this.commentaryStyle();
      return this.commentarySubtitles !== 'off' && (!Number.isInteger(size) || size < 28 || size > 80)
        ? this.t('commentarySizeError') : '';
    },
    commentaryPreview() {
      const {font, size, color} = this.commentaryStyle();
      // Match the contrast threshold in commentary/style.py.
      const [r,g,b] = color.slice(1).match(/../g).map(c => (parseInt(c,16) / 255) ** 2.2);
      const dark = .2126*r + .7152*g + .0722*b < .2;
      return {fontFamily:font + ', "Microsoft YaHei", sans-serif', color,
        '--cc-outline':dark ? '#fff' : '#181210db', fontSize:(this.commentaryStyleError() ? defaults.size : size) * .4 + 'px'};
    },
    commentaryCut(item) { return this.commentarySource?.commentaryCuts?.[cutKey(item)]; },
    commentaryRequest(cuts = this.commentarySource?.commentaryCuts) {
      return {commentary:this.commentary, items:this.commentarySegments().map(item =>
        ({...this.reelRequestItem(item), ...cuts?.[cutKey(item)]}))};
    },
    // The rounds exactly as the queue receives them. The caption review names a selection by them too.
    commentaryReelItems() {
      const items = this.commentaryRequest().items;
      if (!this.weaponFiltered) return items;
      const shots = this.commentaryShots(true);
      if (!shots?.length) return null;
      const selected = new Set(shots.map(s => s.index));
      // Keep explicit single-round boundaries if a filtered-out clip used to
      // separate two neighbouring rounds in the user's presentation order.
      return items.filter((_, i) => selected.has(i)).map(item => ({...item, end_round:item.end_round ?? item.round}));
    },
    // The recording clock can only be mapped by the backend, on an explicit user request.
    async matchCommentaryWindows() {
      const editor = this.commentaryEditor;
      if (!editor || !editor.current() || editor.matching || !this.weaponFiltered) return;
      const review = this.commentaryReview();
      if (review.error || !review.broadcast) return;
      const request = this.commentaryRequest(review.cuts), signature = JSON.stringify(request);
      const current = () => this.commentaryEditor === editor && editor.current() &&
        JSON.stringify(this.commentaryRequest(this.commentaryReview().cuts)) === signature;
      editor.matching = true;
      editor.matchError = '';
      try {
        const result = await this.post('/api/commentary/windows', request);
        if (!current()) return;
        if (!Array.isArray(result?.windows) || result.windows.some(w =>
          !Number.isInteger(w.index) || !request.items[w.index] || !Number.isFinite(w.seconds) || w.seconds <= 0 ||
          !Array.isArray(w.ticks) || !w.ticks.length || !w.ticks.every(Number.isSafeInteger)))
          throw Error(this.t('commentaryMatchFailed'));
        editor.matched = {signature, windows:result.windows};
      } catch (e) {
        if (current()) editor.matchError = e.message || this.t('commentaryMatchFailed');
      } finally { editor.matching = false; }
    },
    commentaryAutomaticStop(info, clock) {
      // Match game_window: stop just before the next spawn without losing exit frags.
      const closing = clock.timing, details = info?.recording_details;
      if (!Number.isFinite(closing?.result) || closing.number === details.rounds.at(-1).number) return clock.autoEnd;
      const rate = info.tickrate || 64;
      const event = Math.max(closing.result, ...(details.events || []).filter(e => e.round === closing.number).map(e => e.time));
      const margin = Math.max(2, Math.ceil(rate / (this.prefs.record_fps || 60))) / rate;
      return Math.min(closing.end, Math.max(event + 1 / rate, closing.end - margin));
    },
    commentaryWeaponShots(cuts, matched) {
      const segments = this.commentarySegments(), shots = [];
      if (segments.some(item => cuts?.[cutKey(item)]?.commentary_start != null)) {
        if (matched?.signature !== JSON.stringify(this.commentaryRequest(cuts))) return null;
        return matched.windows.map(({index, seconds, ticks}) => {
          const item = segments[index], info = this.itemInfo(item), selected = new Set(ticks);
          const events = info.recording_details.events.filter(e => selected.has(e.tick) && e.pov && !e.teamkill &&
            e.attacker === item.steamid && e.victim !== item.steamid && this.killPasses(e));
          return {index, item, info, events, start:0, end:seconds};
        });
      }
      // Mirror commentary.ranges.weapon_windows on the first selected round's clock.
      for (const [index, item] of segments.entries()) {
        const info = this.itemInfo(item), details = info?.recording_details;
        const clock = segmentClock(details, item), cut = cuts?.[cutKey(item)];
        const first = cut?.cut_start ?? clock.autoStart;
        const last = clock.offset + (cut?.keep_outro ? outroEnd(clock.timing, cut.outro_seconds)
          : cut?.cut_end ?? this.commentaryAutomaticStop(info, clock));
        if (!Number.isFinite(last - first)) return null;
        for (let n = item.round; n <= (item.end_round ?? item.round); n++) {
          const r = details.rounds.find(r => r.number === n);
          if (!r) return null;
          const offset = n === item.round ? 0 : segmentClock(details, {...item, end_round:n}).offset;
          const from = Math.max(first - offset, -(r.buy_before ?? 0));
          const to = n === (item.end_round ?? item.round) ? last - offset : r.end;
          const {groups} = this.weaponGroups({...item, round:n}, info, 'kills', from, to);
          for (const {left, right, events} of groups) {
            const start = offset + (left == null ? from : Math.max(from, left, events[0].time - this.cutRules.round_lead));
            const end = offset + (right == null ? to : Math.min(to, right, events.at(-1).time + 3));
            const prior = shots.at(-1);
            if (prior?.index === index && Math.abs(prior.end - start) < 1e-6) {
              prior.end = end;
              prior.events.push(...events);
            } else shots.push({index, item, info, events, start, end});
          }
        }
      }
      return shots;
    },
    commentaryShots(edited) {
      if (this.weaponFiltered) return this.commentaryWeaponShots(edited ? this.commentarySource?.commentaryCuts : null,
        this.commentarySource?.commentaryWindows);
      const shots = this.commentarySegments().map(item => {
        const info = this.itemInfo(item), clock = segmentClock(info?.recording_details, item);
        const cut = edited ? this.commentaryCut(item) : null;
        const start = cut?.commentary_start ?? cut?.cut_start ?? clock.autoStart;
        const end = cut?.commentary_end ?? (clock.offset + (cut?.keep_outro
          ? outroEnd(clock.timing, cut.outro_seconds) : cut?.cut_end ?? clock.autoEnd));
        return {item, info, events:[], start, end};
      });
      return shots.every(s => Number.isFinite(s.end - s.start)) ? shots : null;
    },
    commentaryGuard() {
      const src = this.commentarySource, items = this.reel.items, info = src.info;
      const signature = () => JSON.stringify([
        this.inspectRequest, this.lang, this.commentary, this.commentarySubtitles, src.path, src.request, src.commentaryRevision,
        src.commentaryStyle, src.commentaryCuts, this.reel.mode, this.reel.steamid, src.steamid,
        this.reel.weapons, this.reel.traits, items.map(i => [i.path, i.steamid, i.round])
      ]);
      const initial = signature();
      return () => this.commentarySource === src && !src.pickingCommentary && src.info === info &&
        this.reel.items === items && signature() === initial;
    },
    openCommentaryEditor(watch=null) {
      const src = this.commentarySource;
      if (!this.commentary || this.commentaryError || this.commentaryStyleError() || this.commentaryEditor ||
          this.commentarySubmitting || this.recordChecking || this.keyEditor || src.pickingCommentary ||
          src.loading || src.error || !this.commentarySegments().length || this.reel.items.some(i => i.path !== src.path)) return;
      const details = src.info?.recording_details;
      const rows = this.commentarySegments().map(item => {
        const key = cutKey(item), cut = this.commentaryCut(item), clock = segmentClock(details, item);
        const countdown = !src.commentaryElapsed?.[key] && !(cut?.cut_start > clock.startClockEnd || cut?.cut_end > clock.clockEnd);
        return {key, name:item.name || item.steamid, round:item.round, end_round:item.end_round, ...clock,
          automaticStop:this.commentaryAutomaticStop(src.info, clock),
          countdown, warning:'', start:displayTime(cut?.cut_start, countdown), end:displayTime(cut?.cut_end, countdown),
          outroBlock:clock.timing?.buy_seconds > 0 ? '' : 'commentaryNoBuy',
          keepOutro:!!cut?.keep_outro, outroSeconds:String(cut?.outro_seconds ?? ''),
          broadcast:cut?.commentary_start != null, broadcastStart:broadcastTime(cut?.commentary_start),
          broadcastEnd:broadcastTime(cut?.commentary_end)};
      });
      this.commentaryEditor = {watch, rows, current:this.commentaryGuard(), loading:false,
        matching:false, matchError:'', matched:src.commentaryWindows,
        media:'', duration:src.commentaryDuration, position:0, audioError:'', playing:null, stopAt:null, frame:0, playback:0};
      this.$nextTick?.(() => {
        if (this.commentaryEditor && !this.$refs.commentaryDialog.open) this.$refs.commentaryDialog.showModal();
      });
    },
    closeCommentaryEditor() {
      this.stopCommentaryPreview(true);
      this.$refs?.commentaryDialog?.close();
      this.commentaryEditor = null;
    },
    broadcastTime,
    formatBroadcastInput(row, field) {
      const seconds = parseBroadcastTime(row[field]);
      if (Number.isFinite(seconds)) row[field] = broadcastTime(seconds);
    },
    async loadCommentaryPreview() {
      const editor = this.commentaryEditor;
      if (!editor || !editor.current() || editor.loading || editor.media) return;
      const source = this.commentarySource;
      editor.loading = true;
      editor.audioError = '';
      const current = () => this.commentaryEditor === editor && editor.current();
      try {
        const result = await this.post('/api/commentary/preview', {demo:source.path, commentary:this.commentary});
        if (!current()) return;
        if (!/^\/api\/commentary\/media\/[a-zA-Z0-9_-]+$/.test(result?.src) ||
            !Number.isFinite(result.duration) || result.duration <= 0) throw Error(this.t('commentaryAudioFailed'));
        source.commentaryDuration = editor.duration = result.duration;
        editor.media = result.src;
        const audio = this.$refs.commentaryAudio;
        audio.preload = 'auto';
        audio.src = result.src;
        audio.load();
      } catch (error) {
        if (current()) editor.audioError = error.message || this.t('commentaryAudioFailed');
      } finally { editor.loading = false; }
    },
    stopCommentaryPreview(detach=false) {
      const editor = this.commentaryEditor, audio = this.$refs?.commentaryAudio;
      if (!editor) return;
      if (editor.frame) cancelAnimationFrame(editor.frame);
      editor.frame = 0;
      editor.playing = null;
      editor.stopAt = null;
      editor.playback++;
      if (!audio) return;
      audio.pause();
      if (detach && editor.media) {
        editor.media = '';
        audio.removeAttribute('src');
        audio.load();
      }
    },
    commentaryAudioFailed() {
      const editor = this.commentaryEditor;
      if (!editor?.media) return;
      this.stopCommentaryPreview(true);
      editor.audioError = this.t('commentaryAudioFailed');
    },
    useCommentaryPosition(row, field) {
      const audio = this.$refs.commentaryAudio;
      if (!row.broadcast || !audio || !this.commentaryEditor?.media) return;
      this.stopCommentaryPreview();
      row[field] = broadcastTime(Math.min(audio.currentTime, floorTime(this.commentaryEditor.duration)));
    },
    commentaryAudioProgress(audio) {
      const editor = this.commentaryEditor;
      if (!editor?.media || audio !== this.$refs.commentaryAudio) return;
      // Background windows may suspend animation frames. Native timeupdate / ended events
      // use the same stop boundary and restore the exact selected end after pausing.
      const end = editor.stopAt;
      if (end != null && (audio.ended || audio.currentTime >= end)) {
        this.stopCommentaryPreview();
        audio.currentTime = end;
      } else if (editor.playing && audio.paused) {
        this.stopCommentaryPreview();
      }
      editor.position = audio.currentTime;
    },
    async playCommentaryCut(row) {
      const editor = this.commentaryEditor, audio = this.$refs.commentaryAudio;
      if (!editor?.media || !editor.current() || !row.broadcast || !audio) return;
      const stopping = editor.playing === row.key;
      this.stopCommentaryPreview();
      const {from, to, error} = this.commentaryTiming(row);
      if (stopping || error) return;
      editor.audioError = '';
      editor.playing = row.key;
      editor.stopAt = to;
      const playback = editor.playback;
      const current = () => this.commentaryEditor === editor && editor.playback === playback;
      const monitor = () => {
        if (!current()) return;
        this.commentaryAudioProgress(audio);
        if (current()) editor.frame = requestAnimationFrame(monitor);
      };
      try {
        audio.currentTime = from;
        await audio.play();
        monitor();
      } catch {
        if (current()) this.commentaryAudioFailed();
      }
    },
    setCommentaryClock(row, broadcast) {
      if (row.broadcast === broadcast) return;
      this.stopCommentaryPreview();
      row.broadcast = broadcast;
      row.warning = '';
    },
    resetCommentaryRow(row) {
      this.setCommentaryClock(row, false);
      row.broadcastStart = row.broadcastEnd = '';
      row.start = row.end = row.outroSeconds = row.warning = '';
      row.countdown = true;
      row.keepOutro = false;
    },
    switchCommentaryUnit(row, countdown) {
      const start = parseTime(row.start, row.countdown), end = parseTime(row.end, row.countdown);
      if ([start,end].some(s => s != null && (!Number.isFinite(s) || s < 0)) ||
          (countdown && (start > row.startClockEnd || end > row.clockEnd))) {
        row.warning = this.t('commentaryConvertError');
        return;
      }
      row.warning = '';
      row.start = displayTime(start, countdown);
      row.end = displayTime(end, countdown);
      row.countdown = countdown;
    },
    commentaryAutoWindow(row) {
      if (row.max < .25 || row.autoStart == null || row.autoEnd == null) return this.t('commentaryNoIndex');
      return this.t(this.weaponFiltered ? 'commentaryWeaponTime' : 'commentaryAutoWindow');
    },
    commentaryFieldLabel(row, start) {
      const label = start ? (row.countdown ? 'commentaryStart' : 'commentaryElapsedStart') :
        (row.countdown ? 'commentaryEnd' : 'commentaryElapsedEnd');
      return (row.end_round ? this.t('roundN', {r:start ? row.round : row.end_round}) + ' · ' : '') + this.t(label);
    },
    commentaryOutroBlock(row) {
      const reason = row.outroBlock || (row.end.trim() ? 'commentaryClearEnd' : '');
      return reason ? this.t(reason) : '';
    },
    commentaryLength(row) {
      const {from, to, changed, error} = this.commentaryTiming(row);
      if (error || !Number.isFinite(to - from)) return '';
      if (this.weaponFiltered) return this.t('commentaryRange', {s:(to - from).toFixed(2)});
      if (row.broadcast) return this.t('commentaryDuration', {s:(to - from).toFixed(2)});
      const mode = row.keepOutro && !row.outroSeconds.trim() ? 'commentaryMaxLength' : 'commentaryLength';
      return this.t(changed ? 'commentaryCustom' : 'commentaryAutoTime') + ' · ' +
        this.t(mode, {s:Math.max(1,Math.round(to - from))});
    },
    commentaryTiming(row) {
      if (row.broadcast) {
        const from = parseBroadcastTime(row.broadcastStart), to = parseBroadcastTime(row.broadcastEnd);
        const duration = this.commentaryEditor?.duration;
        let error = '';
        if (!Number.isFinite(from) || !Number.isFinite(to)) error = this.t('commentaryBroadcastRange');
        else if (to - from < .25 - 1e-8) error = this.t('commentaryShort');
        else if (to > 86400) error = this.t('commentaryBroadcastDay');
        else if (duration != null && to > duration)
          error = this.t('commentaryBroadcastLimit', {time:broadcastTime(floorTime(duration))});
        return {from, to, changed:true, error, cut:{commentary_start:from, commentary_end:to}};
      }
      const start = parseTime(row.start, row.countdown), end = parseTime(row.end, row.countdown);
      const changed = start != null || end != null || row.keepOutro;
      const from = start ?? row.autoStart;
      let to = row.offset + (end ?? row.autoEnd);
      const cut = {...(start != null ? {cut_start:start} : {}), ...(end != null ? {cut_end:end} : {})};
      let error = '';
      if (changed) {
        if ([start,end].some(s => s != null && (!Number.isFinite(s) || s < 0)))
          error = this.t(row.countdown ? 'commentaryBadClock' : 'commentaryBadTime');
        else if (row.countdown && (start > row.startClockEnd || end > row.clockEnd))
          error = this.t('commentaryPastResult');
        else if (start != null && start >= row.startStop)
          error = this.t('commentaryStartBeforeEnd');
        else if (start > row.startMax || end > row.max)
          error = this.t('commentaryLimitError', {max:start > row.startMax ? row.startMax : row.max});
        else if (row.keepOutro) {
          error = this.commentaryOutroBlock(row);
          const raw = row.outroSeconds.trim();
          if (!error && raw && (!/^\d+(?:\.\d{1,2})?$/.test(raw) || Number(raw) <= 0 || Number(raw) > row.timing.buy_seconds))
            error = this.t('commentaryBadOutro', {max:floorTime(row.timing.buy_seconds)});
          if (!error) {
            cut.keep_outro = true;
            if (raw) cut.outro_seconds = Number(raw);
            to = row.offset + outroEnd(row.timing, cut.outro_seconds);
          }
        }
        // Preserve the full-round estimate. Validate a manual start against
        // the earlier automatic recording stop unless the user chose an end.
        const stop = start != null && end == null && !row.keepOutro && row.automaticStop != null
          ? row.offset + row.automaticStop : to;
        if (!error && (!Number.isFinite(stop - from) || stop - from < .25 - 1e-8))
          error = this.t(start == null || end == null ? 'commentaryNeedBoth' : 'commentaryShort');
      }
      return {changed, error, from, to, cut};
    },
    commentaryReview() {
      const rows = this.commentaryEditor.rows, cuts = {};
      let seconds = 0, invalid = false;
      for (const row of rows) {
        const {changed, error, from, to, cut} = this.commentaryTiming(row);
        if (changed) cuts[row.key] = cut;
        if (error) invalid = true;
        seconds += to - from;
      }
      const count = Object.keys(cuts).length;
      if (this.weaponFiltered) {
        const broadcast = rows.some(r => r.broadcast);
        if (invalid) return {cuts, count, broadcast, error:true, invalid:true, text:this.t('commentaryFix')};
        const shots = this.commentaryWeaponShots(cuts, this.commentaryEditor.matched);
        const estimate = shots && {seconds:shots.reduce((s,w) => s + w.end - w.start, 0), segments:shots.length};
        let text = !shots ? this.t('commentaryPending') : !shots.length ? this.t('weaponNone') :
          this.t('commentaryHits', {n:shots.reduce((s,w) => s + w.events.length, 0)}) + ' · ' + this.estimateText(estimate);
        if (broadcast && shots) for (const [i, row] of rows.entries()) {
          const events = shots.filter(s => s.index === i).flatMap(s => s.events);
          if (row.broadcast && events.some(e => e.round !== row.round))
            text += ' · ' + this.commentaryHitLabel(row, events);
        }
        return {cuts, count, broadcast, invalid:this.commentaryEditor.matching ||
          (!shots?.length && this.commentaryEditor.watch != null), text};
      }
      const estimate = {seconds:Number.isFinite(seconds) ? seconds : null, segments:rows.length};
      return {cuts, invalid, count, text:invalid ? this.t('commentaryFix') : this.estimateText(estimate)};
    },
    commentaryAction() {
      if (this.commentaryEditor.watch == null) return this.t('save');
      const queue = !this.commentaryEditor.watch || this.job.state === 'running';
      if (this.commentaryReview().count) return this.t(queue ? 'reelQueue' : 'reelMake');
      return this.t(queue ? 'commentaryQueueDefault' : 'commentaryRecordDefault');
    },
    async confirmCommentaryEditor() {
      const editor = this.commentaryEditor;
      if (!editor || !editor.current()) return this.closeCommentaryEditor();
      const {invalid, cuts} = this.commentaryReview();
      if (invalid) return;
      this.closeCommentaryEditor();
      const src = this.commentarySource;
      const saved = {...src.commentaryCuts, ...cuts}, elapsed = {...src.commentaryElapsed};
      for (const row of editor.rows) {
        if (!cuts[row.key]) delete saved[row.key];
        if (cuts[row.key] && !row.countdown && !row.broadcast) elapsed[row.key] = true;
        else delete elapsed[row.key];
      }
      src.commentaryElapsed = elapsed;
      if (Object.keys(saved).length) src.commentaryCuts = saved;
      else delete src.commentaryCuts;
      if (this.weaponFiltered) {
        src.commentaryWindows = editor.matched;
        this.recomputeCommentary();
      }
      if (editor.watch == null) return;
      if (this.captionReviewWanted?.()) {
        // Captions are recognised and proofread now, before anything is recorded. What would stop the
        // recording is found first, not after the proofreading.
        const items = this.commentaryReelItems();
        if (!items?.length) return;
        // Taken now: the times and the weapon matches of this sheet were stored just above, and the
        // guard of the sheet itself (from before they were) would call that a change.
        const unchanged = this.commentaryGuard();
        this.commentarySubmitting = true;
        let ready = false;
        try { ready = await this.checkRecording({kind:'reel', items, trial:false}); }
        finally { this.commentarySubmitting = false; }
        if (ready && unchanged()) this.openCaptionReview(editor.watch);
        return;
      }
      this.commentarySubmitting = true;
      try { await this.submitReel(editor.watch); }
      finally { this.commentarySubmitting = false; }
    }
  };
}
