// One draft for a reel song or one entry in the finished movie's playlist.
// The editor and queue receive a self-contained LRC, so exports never use the network.
function lyricsState() {
  return {
    lyricDraft: null,
    lyricStatus() {
      const d = this.lyricDraft;
      if (!d) return '';
      if (d.busy === 'translate') return this.t('lyricsTranslating') + (d.info ? ' · ' + this.t('lyricsMissing', d.info) : '');
      return d.info ? this.t(d.info.missing ? 'lyricsMissing' : 'lyricsReady', d.info) : '';
    },
    openLyrics(track = null) {
      const raw = track ? track.name : this.fx.music.split(/[\\/]/).pop();
      const name = raw.replace(/\.[^.]+$/, '');
      const existing = (track || this.fx).lyrics || '';
      this.lyricDraft = { song:track ? track.id : this.fx.music, editor:!!track, name, query:name, existing,
        text:existing, results:[], info:null, error:'', busy:'', stop:false };
      if (existing) this.prepareLyrics();
      this.$nextTick(() => this.$refs.lyricSearch?.focus());
    },
    closeLyrics() {
      if (this.lyricDraft) this.lyricDraft.stop = true;
      this.lyricDraft = null;
    },
    async findLyrics() {
      const d = this.lyricDraft;
      if (!d || d.busy || !d.query.trim()) return;
      d.busy = 'search'; d.error = ''; d.results = [];
      try {
        const data = await this.post('/api/lyrics/search', {query:d.query.trim()});
        d.results = data.results;
        if (!d.results.length) d.error = this.t('lyricsNoMatch');
      } catch (e) { d.error = e.message; }
      finally { d.busy = ''; }
    },
    async importLyrics(input) {
      const d = this.lyricDraft, file = input.files[0];
      input.value = '';
      if (!d || !file || d.busy) return;
      d.busy = 'file'; d.error = '';
      try {
        if (file.size > 512 * 1024) throw Error(this.t('lyricsLarge'));
        const bytes = new Uint8Array(await file.arrayBuffer());
        const bom = bytes[0] === 255 && bytes[1] === 254 ? 'utf-16le' :
          bytes[0] === 254 && bytes[1] === 255 ? 'utf-16be' : 'utf-8';
        let text;
        try { text = new TextDecoder(bom, {fatal:true}).decode(bytes); }
        catch (_) { text = new TextDecoder('gb18030', {fatal:true}).decode(bytes); }
        if (d.stop) return;
        d.busy = '';
        await this.chooseLyrics(text);
      } catch (e) { d.error = e.message; }
      finally { d.busy = ''; }
    },
    async chooseLyrics(text) {
      const d = this.lyricDraft;
      d.results = []; d.text = text; d.info = null;
      await this.prepareLyrics();
    },
    async prepareLyrics(action = 'prepare') {
      const d = this.lyricDraft;
      if (!d || d.busy || !d.text.trim()) return;
      d.busy = action; d.stop = false; d.error = '';
      try {
        do {
          const result = await this.post('/api/lyrics/' + (action === 'translate' ? 'translate' : 'prepare'),
            {text:d.text});
          d.info = result; d.text = result.text; d.error = result.error;
        } while (action === 'translate' && !d.stop && !d.error && d.info.missing);
        if (action === 'save' && !d.stop) {
          if (d.info.missing) d.error = this.t('lyricsNeedTranslation');
          else this.applyLyrics(d.text);
        }
      } catch (e) { d.error = e.message; }
      finally { d.busy = ''; }
    },
    applyLyrics(text) {
      const d = this.lyricDraft;
      if (d.editor) {
        const track = this.editor?.tracks.find(t => t.id === d.song);
        if (!track) return this.closeLyrics();
        track.lyrics = text; this.editResult = null;
      } else if (this.fx?.music === d.song) {
        this.fx.lyrics = text; this.fxChanged();
      }
      this.closeLyrics();
    },
    previewLyrics(track) {
      try {
        const start = this.editTime(track.start), offset = this.editTime(track.offset);
        for (const row of track.lyrics.split('\n')) {
          const match = row.match(/^\[(\d+:\d+\.\d+)\](.+)/);
          if (!match) continue;
          const t = this.editTime(match[1]);
          if (t >= offset && t < track.duration && start + t - offset < this.editTotal())
            return this.editListen(start + t - offset);
        }
        return this.editListen(start);
      } catch (e) { this.editError = e.message; }
    },
  };
}
