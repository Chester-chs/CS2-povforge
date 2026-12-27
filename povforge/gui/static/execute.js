// Execute groups and timing come from the analysis. Only the entry player is editable.
function executeState() {
  return {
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
        plans.push({...g, throws, throwers});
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
      if (match.review || match.selected === group) return;
      match.selected = group;
      match.entry = group?.players.some(p => p.steamid === group.entry) ? group.entry : '';
      match.title = '';
      match.submitError = '';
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
    executeOffset(tick) {
      const {selected, tickrate} = this.execute;
      if (!Number.isFinite(tick) || !Number.isFinite(selected?.start_tick) || !(tickrate > 0)) return '—';
      const seconds = Math.round((tick - selected.start_tick) * 100 / tickrate) / 100;
      return (seconds >= 0 ? '+' : '') + seconds.toFixed(2) + ' s';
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
      const tutorial = g.tutorial_seconds, split = span(g.start_tick, g.split_tick), push = span(g.entry_tick, end);
      const total = [tutorial, split, push].every(Number.isFinite) ? tutorial + split + push : null;
      return {tutorial, split, push, total};
    },
    executeDuration(part) {
      const seconds = this.executeTimes()[part];
      return Number.isFinite(seconds) ? this.t('executeDuration',{time:seconds.toFixed(1)}) : '—';
    },
    executeSummary() {
      if (!this.execute.selected) return '';
      return [this.executeLabel(this.execute.selected), this.executeDuration('total')].join(' · ');
    },
    executeTask() {
      const players = [...(this.execute.selected?.throws || [])];
      const entry = this.executeEntry();
      if (entry) players.push(entry);
      return {kind:'reel', mode:'execute', items:this.utilityPlayers(players)};
    },
    executeTitle() {
      const group = this.execute.selected;
      return group ? [this.utilityMap(), this.executeLabel(group), this.t('modeExecute')].join(' · ') : '';
    },
    reviewExecute(review) {
      if (this.execute.submitting || (review && !this.executeEntry())) return;
      this.execute.review = review;
      this.execute.submitError = '';
      this.scrollContentTop();
    },
    startExecute() {
      const match = this.execute;
      if (!this.executeEntry()) return;
      return this.queueAnalysis('execute', {id:match.selected.id, entry:match.entry,
        title:match.title.trim() || this.executeTitle()});
    }
  };
}
