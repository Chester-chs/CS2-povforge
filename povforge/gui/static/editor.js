// Editing a finished movie uses the source clock for cut points and the final clock for music.
function movieEditorState() {
  return {
    editor: null, editBusy: '', editError: '', editResult: null, editTab: 'cuts',
    editIndex: 0, editSequence: false, editPreview: '', editRequest: 0,
    editWindow: null, editDrag: false, editTimer: null, editPlaybackRequest: 0,

    editText(zh, en) { return this.lang === 'zh' ? zh : en; },
    editClock(value) {
      const tenths = Math.round(Math.max(0, Number(value) || 0) * 100);
      const sec = Math.floor(tenths / 100);
      const dec = String(tenths % 100).padStart(2, '0').replace(/0+$/, '');
      return Math.floor(sec / 60) + ':' + String(sec % 60).padStart(2, '0') + (dec ? '.' + dec : '');
    },
    editTime(value) {
      const text = String(value).trim();
      if (/^\d+(?:\.\d+)?$/.test(text)) return Number(text);
      const match = /^(\d+):([0-5]?\d(?:\.\d+)?)$/.exec(text);
      if (match) return Number(match[1]) * 60 + Number(match[2]);
      throw Error(this.editText('时间请填分:秒或秒数，例如 3:42。', 'Enter minutes:seconds or seconds, e.g. 3:42.'));
    },
    async openMovieEditor(video = null) {
      this.closeVideo();
      const id = ++this.editRequest;
      this.editBusy = 'open'; this.editError = '';
      try {
        const data = await this.post('/api/editor/' + (video ? 'open' : 'pick'), video ? {path:video.path} : {});
        if (id !== this.editRequest) {
          if (data.id) this.post('/api/editor/close', {session:data.id}).catch(() => {});
          return;
        }
        if (data.cancelled) return;
        this.editor = { ...data, cuts:(data.cuts || []).map(c => ({...c, delta:0})),
          tracks:[], image:null, intro:3, game:null, gameVolume:1 };
        this.editIndex = 0; this.editTab = 'cuts'; this.editResult = null;
        this.$nextTick(() => this.$refs.movieEditor?.scrollIntoView({block:'start'}));
      } catch (e) { if (id === this.editRequest) this.editError = e.message; }
      finally { if (id === this.editRequest) this.editBusy = ''; }
    },
    closeEditor() {
      ++this.editRequest;
      ++this.editPlaybackRequest;
      clearTimeout(this.editTimer);
      this.$refs?.editVideo?.pause();
      if (this.editor) this.post('/api/editor/close', {session:this.editor.id}).catch(() => {});
      this.editor = null; this.editWindow = null; this.editSequence = false; this.editPreview = '';
      this.editBusy = ''; this.editError = ''; this.editResult = null; this.editDrag = false;
    },
    async editAction(busy, action) {
      if (!this.editor || this.editBusy) return;
      const generation = this.editRequest, playback = this.editPlaybackRequest;
      const current = () => generation === this.editRequest &&
        (busy !== 'preview' || playback === this.editPlaybackRequest);
      this.editBusy = busy; this.editError = '';
      try {
        const data = await action();
        if (current()) return data;
      } catch (e) { if (current()) this.editError = e.message; }
      finally { if (generation === this.editRequest) this.editBusy = ''; }
    },
    editChanges() {
      return this.editor.cuts.filter(c => c.delta || c.marked || c.detected).map(c => ({at:c.at, delta:c.delta}));
    },
    editOptions() {
      const e = this.editor;
      const tracks = e.tracks.map(t => ({id:t.id, at:this.editTime(t.start), offset:this.editTime(t.offset),
        volume:Number(t.volume), ...(t.lyrics ? {lyrics:t.lyrics} : {})}));
      for (let i = 1; i < tracks.length; i++) {
        if (tracks[i].at <= tracks[i-1].at) throw Error(this.editText('下一首歌的开始时间要晚于上一首。', 'Each song must start after the previous one.'));
      }
      return {adjustments:this.editChanges(), tracks, image:e.image?.id || '', intro_seconds:Number(e.intro),
        game_source:e.game?.id || '', game_volume:Number(e.gameVolume)};
    },
    editTotal() {
      const e = this.editor;
      if (!e) return 0;
      const fps = Math.min(240, e.fps);
      const intro = e.image && e.intro > 0 ? Math.max(1, Math.round(e.intro * fps)) / fps : 0;
      return e.duration + e.cuts.reduce((s, c) => s + c.delta, 0) + intro;
    },
    editChanged() {
      const e = this.editor;
      return e && (e.tracks.length || e.image || e.game || e.gameVolume !== 1 || this.editChanges().length);
    },
    stopReview() {
      ++this.editPlaybackRequest;
      clearTimeout(this.editTimer);
      this.editSequence = false; this.editWindow = null;
      this.$refs.editVideo?.pause();
    },
    editSource() {
      this.stopReview(); this.editPreview = ''; this.editError = '';
    },
    editPlayWindow(src, start, end, chain) {
      this.editWindow = {start, end, chain, armed:false};
      const changed = src !== this.editPreview;
      this.editPreview = src;
      this.$nextTick(() => {
        const video = this.$refs.editVideo;
        if (video && !changed && video.readyState >= 1) this.editMediaReady(video);
      });
    },
    editMediaReady(video) {
      const w = this.editWindow;
      if (!w || w.armed) return;
      w.armed = true;
      video.currentTime = Math.min(w.start, video.duration || w.start);
      video.play().catch(() => {});
    },
    editPlayback(video, ended = false) {
      const w = this.editWindow;
      if (!w?.armed || video.seeking || (!ended && (w.end == null || video.currentTime < w.end - .02))) return;
      this.editWindow = null; video.pause();
      if (w.chain && this.editSequence && this.editIndex + 1 < this.editor.cuts.length) {
        void this.auditionCut(this.editIndex + 1, true);
      } else this.editSequence = false;
    },
    async auditionCut(index, chain = false) {
      if (this.editBusy || !this.editor?.cuts[index]) return;
      const cut = this.editor.cuts[index];
      this.stopReview(); this.editIndex = index; this.editSequence = chain;
      const changes = this.editChanges();
      if (!changes.some(c => c.delta)) {
        this.editPlayWindow('', Math.max(0, cut.at - 2), Math.min(this.editor.duration, cut.at + 2), chain);
        return;
      }
      const playback = this.editPlaybackRequest;
      const result = await this.editAction('preview', () => this.post('/api/editor/render',
        {session:this.editor.id, action:'cut-preview', options:{adjustments:changes, at:cut.at}}));
      if (playback !== this.editPlaybackRequest) return;
      if (result) this.editPlayWindow(result.src, 0, null, chain);
      else this.editSequence = false;
    },
    toggleReview() {
      if (this.editSequence) this.stopReview();
      else void this.auditionCut(this.editIndex === this.editor.cuts.length - 1 ? 0 : this.editIndex, true);
    },
    nudgeCut(step) {
      if (this.editBusy) return;
      const cut = this.editor.cuts[this.editIndex];
      if (!cut) return;
      this.stopReview(); this.editResult = null;
      const fps = this.editor.fps;
      // Round the magnitude once. Positive and negative quarter-second
      // steps must cancel even when the step is a half frame at 30 FPS.
      const frames = step === 0 ? 0 : Math.round(cut.delta * fps) +
        Math.sign(step) * Math.max(1, Math.round(Math.abs(step) * fps));
      cut.delta = Math.min(Math.round(cut.max_delta * fps), Math.max(Math.round(this.editCutMin() * fps), frames)) / fps;
      this.editTimer = setTimeout(() => this.auditionCut(this.editIndex), 150);
    },
    editCutMin() {
      const c = this.editor.cuts[this.editIndex];
      if (!c) return 0;
      const prev = this.editor.cuts[this.editIndex-1]?.at || 0;
      return Math.max(c.min_delta, prev - c.at + 1/this.editor.fps);
    },
    removeEditMark() {
      this.stopReview(); this.editPreview = '';
      this.editor.cuts.splice(this.editIndex,1);
      this.editIndex = Math.max(0, Math.min(this.editIndex, this.editor.cuts.length-1));
      this.editResult = null;
    },
    markCut() {
      if (!this.editor || this.editPreview) return;
      const at = this.$refs.editVideo.currentTime, frame = 1 / this.editor.fps;
      if (!Number.isFinite(at) || at < frame || at >= this.editor.duration - frame) {
        this.editError = this.editText('先拖到两个镜头的交界处。', 'Seek to a boundary between shots first.'); return;
      }
      this.stopReview(); this.editError = '';
      const existing = this.editor.cuts.findIndex(c => Math.abs(c.at-at) < frame);
      if (existing >= 0) { this.editIndex = existing; return; }
      const before = this.editor.cuts.filter(c => c.at < at).at(-1)?.at || 0;
      const cut = {at, kind:'manual', delta:0, marked:true, min_delta:-Math.max(0, at-before-frame), max_delta:0};
      this.editor.cuts.push(cut); this.editor.cuts.sort((a,b) => a.at-b.at);
      this.editIndex = this.editor.cuts.findIndex(c => c.at === at);
    },
    async scanEditCuts() {
      this.stopReview();
      const data = await this.editAction('scan', () => this.post('/api/editor/detect', {session:this.editor.id}));
      if (!data) return;
      const frame = 1/this.editor.fps;
      for (const c of data.cuts) {
        if (!this.editor.cuts.some(known => Math.abs(known.at-c.at)<frame)) this.editor.cuts.push({...c,delta:0,detected:true});
      }
      this.editor.cuts.sort((a,b) => a.at-b.at); this.editIndex=0;
      this.editor.scanned=true;
    },
    editCutLabel(c) {
      if (c.round) return this.editText('第 '+c.round+' 回合','Round '+c.round);
      if (c.kind === 'intro') return this.editText('片头结束','End of intro');
      if (c.kind === 'replay') return this.editText('视角重放','Replay');
      if (c.detected) return this.editText('画面切换候选','Possible scene change');
      return this.editText(c.marked?'手动切点':'镜头切换',c.marked?'Manual cut':'Shot change');
    },
    async editPickAsset(kind) {
      const asset = await this.editAction('pick', () => this.post('/api/editor/asset', {session:this.editor.id, kind}));
      if (!asset || asset.cancelled) return;
      this.editResult = null;
      if (kind === 'image') this.editor.image = asset;
      else if (kind === 'game') this.editor.game = asset;
      else {
        const prior = this.editor.tracks.at(-1);
        let start = 0;
        if (prior) {
          try {
            const at=this.editTime(prior.start), left=Math.max(0,this.editTotal()-at);
            const remaining = prior.duration-this.editTime(prior.offset);
            start=at+(remaining>0 && remaining<left ? remaining : left/2);
          } catch { start=0; }
        }
        this.editor.tracks.push({...asset, start:this.editClock(start), offset:'0:00', volume:.65});
      }
    },
    moveEditSong(i, direction) {
      const tracks = this.editor.tracks, j = i + direction;
      if (j<0 || j>=tracks.length) return;
      const cue = tracks[i].start;
      tracks[i].start = tracks[j].start; tracks[j].start = cue;
      [tracks[i],tracks[j]] = [tracks[j],tracks[i]];
      this.editResult = null;
    },
    async editDropImage(file) {
      this.editDrag=false;
      if (!file || !this.editor) return;
      const asset = await this.editAction('pick', async () => {
        if (file.size > 24*1024*1024) throw Error(this.editText('图片上限为 24 MB。','Maximum image size is 24 MB.'));
        const result=await fetch('/api/editor/image?session='+encodeURIComponent(this.editor.id),
          {method:'POST', headers:{'X-Povforge-Token':this.csrfToken, 'Content-Type':file.type || 'application/octet-stream'}, body:file});
        const data=await result.json();
        if (!result.ok) throw Error(data.error || result.statusText);
        return data;
      });
      if (asset) { this.editResult=null; this.editor.image = {...asset, name:file.name}; }
    },
    async editListen(time) {
      this.stopReview();
      const result = await this.editAction('preview', () => this.post('/api/editor/render',
        {session:this.editor.id, action:'sound-preview', options:{...this.editOptions(), at:this.editTime(time)}}));
      if (result) this.editPlayWindow(result.src, 0, null, false);
    },
    async exportMovieEdit() {
      this.stopReview();
      const result = await this.editAction('export', () => this.post('/api/editor/render',
        {session:this.editor.id, action:'export', options:this.editOptions()}));
      if (result) { this.editResult=result; await this.loadVideos(); }
    },
    editStatus() {
      return ({open:this.editText('正在打开成片…','Opening movie…'),pick:this.editText('正在读取素材…','Reading media…'),
        scan:this.editText('正在查找画面切换…','Finding scene changes…'),preview:this.editText('正在生成预览…','Rendering preview…'),
        export:this.editText('正在导出剪辑副本…','Exporting edited copy…')})[this.editBusy] || '';
    },
  };
}
