// Both utility views choose one match from the library, with independent selections.
function utilityState() {
  const kinds = ['smoke', 'flash', 'fire', 'he'];
  const mapNames = new Map(Object.entries({
    ancient:'遗迹', anubis:'阿努比斯', mirage:'荒漠迷城', inferno:'炼狱小镇',
    nuke:'核子危机', dust2:'沙二', train:'列车停放站', overpass:'死亡游乐园',
    vertigo:'殒命大厦', cache:'死城之谜', cbble:'古堡激战'
  }));
  // Some destinations are matched from map coordinates and have no game place token.
  const callouts = new Map(Object.entries({
    'A包点':'A site', 'B包点':'B site', '匪口':'Elbow', '甜甜圈':'Donut', '甜甜圈口':'Donut entrance',
    'A厅':'A hall', 'B斜坡':'B ramp', '中路':'Mid', '中路上段':'Top mid', '中路下段':'Lower mid',
    '警家':'CT spawn', '匪家':'T spawn', '棺材':'Coffins', '摩托':'Moto', 'B警家':'B CT',
    'B入口':'B entrance', '香蕉道':'Banana', '大坑':'Pit', '拱门':'Arch', '书房':'Library',
    '中路窗口':'Window', 'A大':'Long A', '外场':'Outside', '斜坡':'Ramp'
  }));
  const filters = () => ({player:'', round:'', team:'', kind:'', place:''});
  const supported = rows => Object.freeze(rows.filter(r => kinds.includes(r.kind))
    .sort((a,b) => a.tick - b.tick || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0)));
  const draft = (path, mode) => ({
    path, map:'', revision:'', rows:[], loading:!!path, error:'', filters:filters(),
    review:false, title:'', submitting:false, submitError:'',
    ...(mode === 'execute' ? {groups:[], source:null, selected:null, entry:'', site:'', round:'', tickrate:0,
      request:0, reviewKey:''} : {chosen:new Set()})
  });
  return {
    utility: draft(''),
    execute: draft('', 'execute'),
    utilityKinds: kinds,
    openAnalysis(mode) {
      this.openMatchMode();
      this.libraryOpen = false;
      this.utilityOpen = mode === 'utility';
      this.executeOpen = mode === 'execute';
    },
    utilityDemoLabel(d) {
      return [d.map, d.score, this.sourceFilename(d.path, this.demos, d.name)].filter(Boolean).join(' · ');
    },
    async pickUtility(path, mode='utility') {
      if (path && !this.demos.some(d => d.path === path)) return;
      this[mode] = draft(path, mode);
      if (!path) return;
      const match = this[mode];
      try {
        const result = await this.post(mode === 'execute' ? '/api/execute/analyze' : '/api/utility/analyze', {path});
        // A → B → A also makes the first A obsolete, even if the path matches.
        if (this[mode] !== match) return;
        if (!result?.revision || !Array.isArray(result.throws)) throw Error(this.t('utilityReadError'));
        match.map = result.map;
        match.rows = supported(result.throws);
        if (mode === 'execute') {
          match.tickrate = result.tickrate;
          match.groups = this.executeGroups(result.executes, match.rows);
        }
        match.revision = result.revision;
      } catch (e) {
        if (this[mode] === match) match.error = e.message;
      } finally {
        if (this[mode] === match) match.loading = false;
      }
    },
    utilityMap() {
      const key = (this.analysisDraft.map || '').split('/').pop().replace(/^(de|cs|ar|dz)_/, '');
      if (this.lang === 'zh' && mapNames.has(key)) return mapNames.get(key);
      return key.replaceAll('_',' ').replace(/\b[a-z]/g, c => c.toUpperCase());
    },
    utilityName(r) {
      const name = this.lang === 'zh' ? r.utility_name : r.utility_name_en;
      if (name) return [this.utilityMap(), name].filter(Boolean).join(this.lang === 'zh' ? '' : ' ');
      return [this.utilityMap(), this.utilityTarget(r), this.t('utility_' + r.kind)].filter(Boolean)
        .join(this.lang === 'zh' ? '' : ' ');
    },
    utilityInstruction(r) {
      const instruction = this.lang === 'zh' ? r.instruction : r.instruction_en;
      if (!instruction) return this.t('utilityUnconfirmed');
      if (r.motion?.known === false || !this.keysConfirmed || !Array.isArray(r.motion?.actions)) return instruction;
      // Only substitute standalone movement labels from the analyzed action list.
      // A single pass keeps swapped bindings (e.g. W <-> A) independent.
      const labels = new Map(this.keyActions.slice(0, 4).filter(k => r.motion.actions.includes(k))
        .map(k => [DEFAULT_KEYS[k], this.keyName(this.prefs.key_bindings[k])]));
      return instruction.replace(/(^|\s)([WASD])(?=\s|$)/g, (_, space, key) => space + (labels.get(key) || key));
    },
    utilityXYZ(point) {
      return point?.length === 3 && point.every(Number.isFinite)
        ? '(' + point.map(v => Math.round(v * 10) / 10).join(', ') + ')' : '';
    },
    utilityTarget(r) {
      if (this.lang === 'zh') return r.location || r.target_place;
      if (r.location_en) return r.location_en;
      if (r.location === '拱门' && this.analysisDraft.map === 'de_mirage') return 'Connector';
      return r.target_place || callouts.get(r.location) || r.location;
    },
    utilityPlayers(rows) {
      const players = new Map();
      for (const r of rows) players.set(r.steamid, {steamid:r.steamid, name:r.player || r.steamid});
      return [...players.values()];
    },
    filteredUtility() {
      const {rows, filters:f} = this.utility;
      const q = f.place.trim().toLowerCase();
      return rows.filter(r => (!f.kind || r.kind === f.kind) && (!f.team || r.team === f.team)
        && (!f.round || String(r.round) === f.round) && (!f.player || r.steamid === f.player)
        && (!q || [r.place, r.location, r.target_place, this.utilityName(r), this.utilityXYZ(r.origin),
          this.utilityXYZ(r.target)].join(' ').toLowerCase().includes(q)));
    },
    resetUtilityFilters() { this.utility.filters = filters(); },
    selectedUtility() {
      const {rows, chosen} = this.utility;
      return rows.filter(r => chosen.has(r.id));
    },
    selectUtilityResults() {
      const {chosen} = this.utility;
      this.utility.chosen = new Set([...chosen, ...this.filteredUtility().map(r => r.id)]);
    },
    selectOnlyUtility(id) {
      const match = this.utility;
      if (match.review || match.submitting || !match.rows.some(r => r.id === id)) return;
      match.chosen = new Set([id]);
    },
    playerUtilityRows(roundOnly) {
      const {rows, filters:{player, round}} = this.utility;
      if (!player || (roundOnly && !round)) return [];
      return rows.filter(r => r.steamid === player && (!roundOnly || String(r.round) === round));
    },
    selectPlayerUtility(roundOnly) {
      const rows = this.playerUtilityRows(roundOnly);
      if (this.utility.review || this.utility.submitting || !rows.length) return;
      // A single-player reel replaces the selection. Reveal all of its throws for editing.
      const {player, round} = this.utility.filters;
      this.utility.filters = {...filters(), player, round:roundOnly ? round : ''};
      this.utility.chosen = new Set(rows.map(r => r.id));
    },
    reviewUtility(review) {
      if (this.utility.submitting || (review && !this.utility.chosen.size)) return;
      this.utility.review = review;
      this.utility.submitError = '';
      this.scrollContentTop();
    },
    utilityTitle() {
      const rows = this.selectedUtility();
      const first = rows[0];
      if (rows.length === 1) return [this.utilityName(first), first.player, 'R' + first.round].join(' · ');
      const single = first && rows.every(r => r.steamid === first.steamid);
      return [this.utilityMap(), single && first.player, single && rows.every(r => r.round === first.round) && 'R' + first.round,
        this.t('modeUtility')].filter(Boolean).join(' · ');
    },
    utilityTask() { return {kind:'reel', mode:'utility', items:this.utilityPlayers(this.selectedUtility())}; },
    startUtility() {
      const match = this.utility;
      if (!match.chosen.size) return;
      return this.queueAnalysis('utility', {ids:this.selectedUtility().map(r => r.id),
        title:match.title.trim() || this.utilityTitle()});
    },
    async queueAnalysis(mode, selection) {
      const match = this[mode];
      const active = () => this[mode] === match && this.activeMode === mode && !this.setupOpen && !this.runVisible;
      if (!active() || !match.review || match.submitting || this.whyNotSetup) return;
      const body = {path:match.path, revision:match.revision, ...selection};
      const wasRunning = this.job.state === 'running';
      match.submitting = true;
      match.submitError = '';
      try {
        if (!await this.checkRecording(this.analysisTask) || !active() || !match.review) return;
        // Preflight checks players, but a different throw by the same player needs a new review.
        if (mode === 'utility' && (match.chosen.size !== body.ids.length || body.ids.some(id => !match.chosen.has(id)))) return;
        if (mode === 'execute' && (!this.executeReviewed() || match.selected?.id !== body.id ||
            match.entry !== body.entry || JSON.stringify(this.executeEdit()) !== JSON.stringify(body.edit))) return;
        const endpoint = mode === 'execute' ? '/api/queue/add-execute' : '/api/queue/add-utility';
        const job = await this.post(endpoint, body);
        this.queue = job.queue;
        this.job = job;
        match.review = false;
        if (active() && !wasRunning && !job.queue?.paused) {
          this.viewId = null;
          this.showRun = true;
        } else this.toast(this.t('queuedNote', {name:body.title}));
      } catch (e) {
        match.submitError = e.message;
        this.toast(e.message);
      } finally { match.submitting = false; }
    }
  };
}
