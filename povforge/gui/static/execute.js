// Preserve the analyzed group as the reset point. Only the server computes edited cuts.
function executeState() {
  return {
    executeOrders:['teach', 'watch', 'quick'],
    executeGroups(groups, rows) {
      if (!Array.isArray(groups)) throw Error(this.t('utilityReadError'));
      const byId = new Map(rows.map(r => [r.id, r]));
      const plans = [];
      for (const g of groups) {
        // Keep every release in server order, even when a player throws again.
        // A panel belongs to one player, ordered by their first release.
        const throws = g.throw_ids.map(id => byId.get(id));
        if (!throws.length || !throws.every(Boolean)) continue;
        const throwers = this.utilityPlayers(throws).map(p => ({
          ...p, kinds:throws.filter(r => r.steamid === p.steamid).map(r => r.kind)
        }));
        const candidates = (g.candidate_ids || g.throw_ids).map(id => byId.get(id)).filter(Boolean);
        plans.push({...g, throws, throwers, candidates});
      }
      return Object.freeze(plans.sort((a,b) => a.round - b.round || a.start_tick - b.start_tick));
    },
    visibleExecutes() {
      const {groups, site, round} = this.execute;
      return groups.filter(g => (!site || g.site === site) && (!round || String(g.round) === round));
    },
    filterExecutes(key, value) {
      this.execute[key] = value;
      if (!this.visibleExecutes().some(g => g.id === this.execute.selected?.id)) this.selectExecute(null);
    },
    selectExecute(group) {
      const match = this.execute;
      if (match.review || match.source?.id === group?.id) return;
      match.source = group;
      match.selected = group;
      match.order = 'teach';
      match.landing = false;
      match.ids = group?.throw_ids.slice() || [];
      match.removed = {};
      match.names = {};
      match.pending = false;
      match.previewError = '';
      match.entryChanged = false;
      match.request++;
      match.entry = group?.players.some(p => p.steamid === group.entry) ? group.entry : '';
      match.title = '';
      match.submitError = '';
    },
    executeStageLabel(stage) {
      return this.t({tutorial:'executeTutorial', split:'executeTimeline', push:'executePush'}[stage]);
    },
    executeStages() {
      if (this.execute.order === 'teach') return ['tutorial', 'split', 'push'];
      return this.execute.order === 'quick' ? ['split', 'push'] : ['split', 'push', 'tutorial'];
    },
    executeChoices() {
      const {source,ids} = this.execute;
      return source.candidates.filter(r => ids.includes(r.id));
    },
    executePeople() {
      const {source,ids} = this.execute;
      return this.utilityPlayers(source.candidates).map(p => {
        const all = source.candidates.filter(r => r.steamid === p.steamid).map(r => r.id);
        return {...p, all, count:all.filter(id => ids.includes(id)).length};
      });
    },
    toggleExecutePlayer(person) {
      const match = this.execute;
      if (match.review) return;
      // A player's original subset can omit extra same-round throws. Restore exactly what was removed.
      const {steamid, all} = person;
      const active = all.filter(id => match.ids.includes(id));
      const restore = match.removed[steamid] || all;
      return this.toggleExecute(active.length ? active : restore, !active.length);
    },
    toggleExecute(ids, include) {
      const match = this.execute;
      if (match.review) return;
      const previous = new Set(match.ids);
      const chosen = new Set(match.ids);
      for (const id of ids) include ? chosen.add(id) : chosen.delete(id);
      for (const {steamid, all} of this.executePeople()) {
        if (all.some(id => chosen.has(id))) delete match.removed[steamid];
        else if (all.some(id => previous.has(id))) match.removed[steamid] = all.filter(id => previous.has(id));
      }
      match.ids = match.source.candidates.map(r => r.id).filter(id => chosen.has(id));
      return this.previewExecute();
    },
    executeEdit() {
      const {source, ids, names, order, landing} = this.execute;
      const labels = {};
      for (const id of ids) if (names[id]?.trim()) labels[id] = names[id].trim();
      if (order === 'teach' && !landing && !Object.keys(labels).length &&
          ids.length === source.throw_ids.length && ids.every(id => source.throw_ids.includes(id))) return;
      return {order, landing, ids:ids.slice(), names:labels};
    },
    executeSelection() {
      const {source,entry} = this.execute;
      const edit = this.executeEdit();
      return {id:source.id, entry, ...(edit ? {edit} : {})};
    },
    async previewExecute(typing=false) {
      const match = this.execute;
      if (match.review || !match.source) return;
      const request = ++match.request;
      const current = () => this.execute === match && match.request === request;
      match.previewError = '';
      match.entryChanged = false;
      match.pending = false;
      if (match.order === 'quick') match.landing = false;
      if (this.utilityPlayers(this.executeChoices()).length < 2) return;
      const selection = this.executeSelection();
      if (!selection.edit) {
        match.selected = match.source;
        if (!this.executeEntry()) {
          match.entry = match.source.entry;
          match.entryChanged = true;
        }
        return;
      }
      match.pending = true;
      try {
        // Invalidate the last result immediately, but let the user finish typing the label.
        if (typing) await new Promise(resolve => setTimeout(resolve, 300));
        if (!current()) return;
        const result = await this.post('/api/execute/preview', {path:match.path, revision:match.revision, ...selection});
        if (!current()) return;
        const [plan] = this.executeGroups([result.plan], result.throws);
        const {ids, order, landing} = selection.edit;
        if (!plan || plan.id !== selection.id || plan.throwers.length < 2 ||
            plan.order !== order || plan.landing !== landing ||
            plan.throw_ids.length !== ids.length || !ids.every(id => plan.throw_ids.includes(id)) ||
            !plan.players.some(p => p.steamid === plan.entry)) throw Error(this.t('utilityReadError'));
        match.selected = plan;
        match.entryChanged = selection.entry !== plan.entry;
        match.entry = plan.entry;
      } catch (e) {
        if (current()) match.previewError = e.message || this.t('utilityReadError');
      } finally {
        if (current()) match.pending = false;
      }
    },
    executeReady() {
      const m = this.execute;
      return !!m.source && !m.pending && !m.previewError && this.utilityPlayers(this.executeChoices()).length >= 2;
    },
    executeReviewed() {
      const m = this.execute;
      return this.executeReady() && !!this.executeEntry() && m.reviewKey === JSON.stringify(this.executeSelection());
    },
    executeLabel(g) {
      return [this.t('roundN', {r:g.round}), this.t('executeSite', {site:g.site})].join(' · ');
    },
    executeCounts(g) {
      return this.t('executeThrows', {players:g.throwers.length, n:g.throws.length});
    },
    executePanels() {
      const panels = this.execute.selected.throwers;
      const entry = this.executeEntry();
      if (panels.length !== 3 || !entry) return panels;
      // The entry takes the large left panel. Keep both right panels in release order.
      const lead = panels.find(p => p.steamid === entry.steamid);
      if (lead) return [lead, ...panels.filter(p => p.steamid !== entry.steamid)];
      return [...panels, {steamid:entry.steamid, name:entry.player || entry.steamid, kinds:[]}];
    },
    executeLayoutHelp() {
      const n = this.execute.selected.throwers.length;
      if (n === 2) return this.t('executePair');
      if (n !== 3 || !this.executeEntry()) return '';
      return this.t(this.executePanels().length === 3 ? 'executeTriple' : 'executeFourth');
    },
    executeOffset(tick, start=this.execute.selected?.start_tick) {
      const {tickrate} = this.execute;
      if (!Number.isFinite(tick) || !Number.isFinite(start) || !(tickrate > 0)) return '—';
      const seconds = Math.round((tick - start) * 100 / tickrate) / 100;
      return (seconds >= 0 ? '+' : '') + seconds.toFixed(2) + ' s';
    },
    executeName(row) {
      return this.execute.names[row.id]?.trim() || this.utilityName(row);
    },
    executeCues() {
      const {selected:g, tickrate} = this.execute;
      // One row per cue keeps even same-tick events readable on narrow screens.
      const cues = g.throws.map((r, i) => {
        const gap = i ? (r.tick - g.throws[i-1].tick) / tickrate : Infinity;
        const near = gap === 0 ? this.t('executeSame') :
          gap <= .25 ? this.t('executeNear', {time:gap.toFixed(2)}) : '';
        return {id:'throw-' + r.id, tick:r.tick, kind:r.kind, near,
          name:(r.player || r.steamid) + ' · ' + this.executeName(r)};
      });
      const anchor = g.flash_tick ?? g.anchor_tick;
      if (anchor != null) cues.push({id:'effect', tick:anchor, kind:g.flash_tick != null ? 'flash' : '',
        name:this.t(g.flash_tick != null ? 'executeFlash' : 'executeEffect')});
      const entry = this.executeEntry();
      cues.push({id:'entry', tick:g.entry_tick, name:this.t(g.entry_tick < g.split_tick ? 'executeReplayStart' : 'executePush') + ' · ' +
        (entry?.player || entry?.steamid || this.t('executePick'))});
      for (const cue of cues) {
        const fraction = (cue.tick - g.start_tick) / (g.split_tick - g.start_tick);
        cue.position = Math.max(0, Math.min(1, fraction)) * 100 + '%';
      }
      return cues.sort((a,b) => a.tick - b.tick);
    },
    executeAnchor() {
      const g = this.execute.selected;
      if (g.flash_tick != null) return this.executeOffset(g.flash_tick) + ' · ' + this.t('executeFlash');
      if (g.anchor_tick != null) return this.executeOffset(g.anchor_tick) + ' · ' + this.t('executeEffect');
      return this.t('executeNoFlash');
    },
    executeRewind() {
      const {selected:g, tickrate} = this.execute;
      if (!Number.isFinite(g?.entry_tick) || !Number.isFinite(g.split_tick) || g.entry_tick >= g.split_tick || !(tickrate > 0)) return '';
      const at = this.executeOffset(g.entry_tick);
      if (g.flash_tick > g.entry_tick)
        return this.t('executeRewindFlash', {at, time:((g.flash_tick-g.entry_tick) / tickrate).toFixed(1)});
      return this.t('executeRewind', {at});
    },
    executeEntry() {
      return this.execute.selected?.players.find(p => p.steamid === this.execute.entry);
    },
    executeTimes() {
      const {selected:g, tickrate} = this.execute;
      if (!g) return {};
      const entry = this.executeEntry();
      const end = entry?.end_tick ?? (g.entry === entry?.steamid ? g.end_tick : null);
      const span = (first,last) => Number.isFinite(first) && Number.isFinite(last) && last > first && tickrate > 0
        ? (last-first) / tickrate : null;
      const tutorial = this.execute.order === 'quick' ? 0 : g.tutorial_seconds + (g.landing_seconds || 0);
      const split = span(g.start_tick, g.split_tick), push = span(g.entry_tick, end);
      const total = [tutorial, split, push].every(Number.isFinite) ? tutorial + split + push : null;
      return {tutorial, split, push, total};
    },
    executeDuration(part) {
      const seconds = this.executeTimes()[part];
      return Number.isFinite(seconds) ? this.t('executeDuration',{time:seconds.toFixed(1)}) : '—';
    },
    executeSummary() {
      if (!this.execute.selected) return '';
      if (!this.executeReady()) return this.t(this.execute.pending ? 'executeChecking' :
        this.execute.previewError ? 'executeInvalid' : 'executeMinimum');
      return [this.executeLabel(this.execute.selected), this.executeDuration('total')].join(' · ');
    },
    executeTask() {
      const players = this.execute.source ? this.executeChoices() : [];
      const entry = this.executeReady() && this.executeEntry();
      if (entry) players.push(entry);
      return {kind:'reel', mode:'execute', items:this.utilityPlayers(players)};
    },
    executeTitle() {
      const group = this.execute.selected;
      if (!group) return '';
      const title = [this.utilityMap(), this.executeLabel(group), this.t('modeExecute')];
      if (this.execute.order !== 'teach') title.push(this.t('execute_' + this.execute.order));
      if (this.execute.landing) title.push(this.t('executeLanding'));
      return title.join(' · ');
    },
    reviewExecute(review) {
      if (this.execute.submitting || (review && (!this.executeReady() || !this.executeEntry()))) return;
      this.execute.reviewKey = review ? JSON.stringify(this.executeSelection()) : '';
      this.execute.review = review;
      this.execute.submitError = '';
      this.scrollContentTop();
    },
    startExecute() {
      const match = this.execute;
      if (!this.executeReviewed()) return;
      return this.queueAnalysis('execute', {...this.executeSelection(),
        title:match.title.trim() || this.executeTitle()});
    }
  };
}
