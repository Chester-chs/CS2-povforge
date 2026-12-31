// PovForge app page (Alpine.js component).

// The texts (TEXT) are in text.js, which index.html loads first.

// Keep the movement labels first, in sync with povforge/key_bindings.py.
const DEFAULT_KEYS = {FORWARD:'W', LEFT:'A', BACK:'S', RIGHT:'D', JUMP:'SPACE', DUCK:'CTRL', WALK:'SHIFT'};
// A separate workspace for a single match. The recorder still receives "kills" items.
const COMMENTARY_MODE = {value:'commentary', label:'modeCommentary', help:'modeCommentaryHelp', icon:'languages'};
const OVERLAY_KEYS = ['SPACE','CTRL','SHIFT','ALT','TAB','CAPS','ENTER','UP','DOWN','LEFT','RIGHT',
  ...'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789', ...Array.from({length:12}, (_,i) => 'F' + (i+1)), ..."-=[]\\;',./`"];

// Compare the current values (including local edits) without walking Alpine's
// proxies. Replacing equal objects retriggers every binding that reads them.
function sameSnapshot(current, next) {
  if (current === next) return true;
  if (!current || !next || typeof current !== 'object' || typeof next !== 'object') return false;
  const raw = Alpine.raw?.(current) ?? current;
  if (Array.isArray(next) && raw.length !== next.length) return false;
  return JSON.stringify(raw) === JSON.stringify(next);
}

document.addEventListener("alpine:init", () => {
  Alpine.data("povforge", () => ({
    ...(typeof movieEditorState === 'function' ? movieEditorState() : {}),
    ...(typeof lyricsState === 'function' ? lyricsState() : {}),
    ...(typeof commentaryState === 'function' ? commentaryState() : {}),
    ...(typeof captionReviewState === 'function' ? captionReviewState() : {}),
    ...(typeof utilityState === 'function' ? utilityState() : {}),
    ...(typeof executeState === 'function' ? executeState() : {}),
    utilityOpen: false, executeOpen: false,
    videosOpen: false, libraryVideos: [], videosRequest: 0, videosLoading: false, videosBusy: false, videosError: '', videoQuery: '', videoMode: 'all',
    videoFreeBytes: null, videoFolder: '', videoFoldersOpen: false,
    playingVideo: null, playerSrc: '', playerEvents: [], playerCurrent: 0, playerDuration: 0,
    playerError: '', playerBusy: false, playerRequest: 0, playerSeek: 0, playerEventKind: 'all',
    profileName: '', profileSelected: '', profileBusy: false,
    recordChecks: null, recordChecking: false, diagnosticsBusy: false, diagnosticsPath: '',
    keyEditor: null, keySaving: false, keyActions: Object.keys(DEFAULT_KEYS), keyChoices: OVERLAY_KEYS,
    csrfToken: document.querySelector?.('meta[name="povforge-token"]')?.content || "",
    version: "", lang: "zh", prefs: {}, setup: {}, job: { state: "idle", lines: [], recorded: [], planned: [], step: [0, 0] },
    demos: [], demosLoaded: false, offline: false, failures: 0, stateRequest: 0, demo: null, inspecting: false, inspectError: "", upgradingDemo: "",
    updateOpen: false, updatingAway: false, upd: { state: "idle" },
    player: null, chosenRounds: [], lastRun: null, setupOpen: false, customRounds: false, skipWaiting: false, lastPath: "",
    libraryOpen: true, libraryQuery: "", booted: false, inspectRequest: 0, libraryRequest: 0, libraryError: "",
    libraryRefreshing: false, libraryDownloadPending: false, libraryIssues: [], demoAliases: {}, demoNamePaths: null, matchSelectionLimit: 20,
    // What a cut contains. /api/state sends the values the recording side uses (povforge/cut_rules.py);
    // this copy only serves until that answer arrives, and a test keeps it equal to them.
    cutRules: {"paces": {"tight": [2, 0.8], "normal": [5, 3], "long": [6, 2.5]}, "kill_tail": 2, "death_after_cut": 2, "death_tail": 0.5, "round_lead": 10, "lead_search": 3, "last_tail": 8, "post_death": 2, "quiet_gap": 10, "quiet_after": 3, "quiet_before": 5, "highlight_kills": 3, "weapon_feed_hold": 8.4, "weapon_approach": 2},
    demoOrder: [], orderSave: Promise.resolve(), prefsWrite: Promise.resolve(), prefsSaves: 0, prefsSaving: 0, orderDrag: null, orderScrollFrame: 0, orderLanding: null,
    modeOrder: [], savedModeOrder: [], modeSave: Promise.resolve(), modeAnnouncement: '',
    settingsOpen: false, settingsTab: 'appearance', trayAvailable: false, appearanceDraft: {}, reelOpen: false, reelRequest: 0, dragFrom: null, work: { bytes: null, path: "", confirm: false, cleaning: false },
    fonts: ['system', 'segoe', 'yahei', 'simsun', 'arial'],
    reel: { title: "", titleEdited: false, mode: "same", content: "kills", steamid: "", sources: [], items: [], reordered: false, weapons: [], traits: [] },
    otherReel: null, coopDraft: null, matchBatch: null, batchSubmitting: false, inspectionQueue: Promise.resolve(),
    reelModes: [
      {value: 'kill_events', label: 'modeKills', help: 'modeKillsHelp', icon: 'crosshair'},
      {value: 'kills_deaths', label: 'modeKillsDeaths', help: 'modeKillsDeathsHelp', icon: 'skull'},
      {value: 'duel', label: 'modeDuel', help: 'modeDuelHelp', icon: 'layers'},
      {value: 'coop', label: 'modeCoop', help: 'modeCoopHelp', icon: 'user'},
      {value: 'kills', label: 'reelNav', help: 'reelBody', icon: 'sparkles'},
    ],
    linkOpen: false, linkText: "", screen: null, sizes: [],
    fx: null, fxMeta: { defaults: {}, presets: {}, transitions: [], grades: [] }, fxPreset: "plain", fxSaveOpen: false, fxSaveName: "",
    styleRef: { state: "idle", name: "", path: "", report: [], music: null, effects: null, error: "", presetName: "", savedAs: "" },
    // Finding music. musicScores: path -> { state: "working" | "done" | "error", ...the answer of /api/music/score }.
    musicScores: {}, musicScoring: false, musicAdding: "", musicPreviewing: "",
    // The music library is a dropdown; musicFilter narrows a long one.
    musicMenu: false, musicFilter: "",
    // AI assistants (MCP): what /api/agent says (command, address option) and the client shown.
    agentInfo: null, agentClient: "claude",
    // The chat inside PovForge: what /api/assistant says (providers, which keys are saved, the
    // conversation). A key typed here is sent once and never comes back.
    assistantInfo: null, assistantChat: { id: "", busy: false, items: [], version: 0 },
    assistantText: "", assistantKeyDraft: "", assistantBusy: false, assistantFetched: {}, assistantChanging: false,
    displayRequest: 0, scopedDisplays: false, assistantRevision: 0,
    assistantTest: { state: "", text: "" }, assistantPolling: false,
    musicRequest: 0,
    musicSearch: { query: "", asked: "", length: "", page: 1, pages: 1, wide: false, results: [], state: "idle", error: "" },
    // Openverse is mostly described in English and matches every word, so the
    // ready-made searches are short English ones.
    musicMoods: [
      { query: "electronic", zh: "电子", en: "Electronic" },
      { query: "epic", zh: "史诗", en: "Epic" },
      { query: "hip hop", zh: "嘻哈", en: "Hip-hop" },
      { query: "rock", zh: "摇滚", en: "Rock" },
      { query: "synthwave", zh: "合成器浪潮", en: "Synthwave" },
      { query: "drum and bass", zh: "鼓打贝斯", en: "Drum & bass" },
      { query: "lofi", zh: "轻松", en: "Lo-fi" },
    ],
    referenceWizard: { open: false, busy: false, id: "", preview: "", title: "", duration: 0,
      start: 0, end: 5, playSelection: false, description: "", kind: "auto", proposal: null, error: "" },
    referenceRequest: 0,
    accents: ["blue", "purple", "pink", "red", "orange", "yellow", "green", "white"],
    options: [
      { key: "intro", label: "optIntro" }, { key: "upload", label: "optUpload" },
    ],
    queue: { items: [], paused: false }, prefsNotice: null, auto: null, autoBusy: false, page: '', looks: {}, ownDisplays: {}, lookBusy: {}, lookUrlDraft: {}, update: null, showRun: false, viewId: null, toasts: [], toastSeq: 0,

    async boot() {
      this.loadVideos();
      // closing the window: tell the app at once (a reload checks in again straight away)
      window.addEventListener("pagehide", () => {
        fetch("/api/bye", { method: "POST", keepalive: true,
          headers: { "Content-Type": "application/json", "X-Povforge-Token": this.csrfToken }, body: "{}" }).catch(() => {});
      });
      fetch("/static/vendor/icons.svg").then(r => r.text()).then(s => { document.getElementById("icons").innerHTML = s; }).catch(() => {});
      // The first read can fail too. Retry only the poll, never the startup
      // side effects (watchers, theme listener and archive extraction).
      const tick = async () => {
        const starting = !this.booted;
        try {
          const jobOnly = !starting && this.job.state === "running" && !(this.settingsOpen && this.settingsTab === "general");
          if (await this.refresh(jobOnly) === false) return;
          if (starting) this.finishBoot();
          if (this.videosOpen && !this.videosLoading && this.libraryVideos.some(v=>v.quality?.state==='checking')) this.loadVideos();
          if (this.updateOpen && ["downloading", "installing"].includes(this.upd.state)) this.upd = await this.get("/api/update", 5000);
          this.failures = 0; this.offline = false;
        } catch (e) {
          if (++this.failures >= 3) this.offline = true;
          if (this.upd.state === "installing") { this.updatingAway = true; try { window.close(); } catch (_) {} }
        } finally {
          setTimeout(tick, starting || this.job.state === "running" || this.updateOpen ? 1000 : 2500);
        }
      };
      await tick();
    },
    finishBoot() {
      if (Array.isArray(this.prefs.demo_order)) this.demoOrder = this.prefs.demo_order;
      if (Array.isArray(this.prefs.mode_order)) this.modeOrder = this.savedModeOrder = this.prefs.mode_order;
      this.applyTheme();
      window.matchMedia?.('(prefers-color-scheme: dark)').addEventListener?.('change', () => {
        if ((this.prefs.appearance || 'auto') === 'auto') this.applyTheme();
      });
      this.showRun = this.job.state === "running";
      this.lang = this.prefs.lang || (navigator.language.startsWith("zh") ? "zh" : "en");
      document.documentElement.lang = this.lang === "zh" ? "zh-CN" : "en";
      this.setupOpen = this.setupNeedsAttention;
      if (!this.prefs.notes_seen) this.page = 'notes';     // first use: read this first
      this.booted = true;
      this.loadDemos(true);
      this.$watch("job.lines", () => this.$nextTick(() => { const el = this.$refs.log; if (el) el.scrollTop = el.scrollHeight; }));
      this.$watch("musicPlanKey", () => { this.musicScores = {}; });      // scores belong to one planned video
      this.$watch("displayPlayers", () => this.loadDisplays());
      this.$watch("reelOpen", open => { if (!open) this.stopMusicPreview(); });
    },

    t(key, vars = {}) {
      let s = (TEXT[this.lang] || TEXT.zh)[key] ?? key;
      for (const [k, v] of Object.entries(vars)) s = s.replace("{" + k + "}", v);
      return s;
    },
    setLang(l) {
      if (l === this.lang) return;
      this.lang = l; this.prefs.lang = l; this.savePrefs();
      document.documentElement.lang = l === "zh" ? "zh-CN" : "en";
      if (this.reel.content === 'coop' && !this.reel.titleEdited) this.recompute();
    },
    async openUpdate(check) {
      this.updateOpen = true;
      if (check || !this.update) {
        this.upd = { state: "checking" };
        try { this.upd = await this.post("/api/update/check", {}, 25000); }
        catch (e) { this.upd = { state: "error", error: e.name === "AbortError" ? this.t("upTimeout") : e.message }; }
        if (this.upd.state === "available") this.update = this.upd.info;
      } else {
        this.upd = { state: "available", info: this.update, can_install: true };
        this.get("/api/update", 5000).then(s => { if (this.upd.state === "available") this.upd.can_install = s.can_install; }).catch(() => {});
      }
    },
    async installUpdate() {
      this.upd = { ...this.upd, state: "starting" };
      try {
        const s = await this.post("/api/update/install", {}, 45000);
        // anything but progress or a clear answer is a failure to start, never an endless spinner
        this.upd = ["downloading", "installing", "current", "error"].includes(s.state) ? s
          : { ...s, state: "error", error: s.error === "busy" ? this.upBusyText(s.busy) : this.t("upNotStarted") };
      } catch (e) {
        this.upd = { ...this.upd, state: "error", error: e.name === "AbortError" ? this.t("upTimeout") : e.message };
      }
    },
    closeUpdate() { if (!["downloading", "installing"].includes(this.upd.state)) this.updateOpen = false; },
    // What the update waits for: a recording, a check of a finished video or a demo being read.
    upBusyText(reason) {
      const key = "upBusy_" + (reason || ""), text = this.t(key);
      return text === key ? this.t("upBusy") : text;
    },
    // the release notes are written in both languages, a line each; show the reader's
    get notesText() {
      const cjk = /[\u3400-\u9fff]/, zh = this.lang === "zh";
      const lines = (this.upd.info?.notes || "").split("\n").filter(l => !l.trim() || cjk.test(l) === zh)
        .map(l => (/^\s{2,}\S/.test(l) ? "• " : "") + l.trim().replace(/^- /, "• "));
      return lines.join("\n").replace(/\n{3,}/g, "\n\n").trim();
    },
    openSetup() { this.page = ''; this.closeVideo(); this.videosOpen = false; this.settingsOpen = false; this.setupOpen = true; this.showRun = false; this.reelOpen = false; this.leaveInspection(); },

    // --- appearance ---
    applyTheme() {
      const r = document.documentElement;
      const attributes = {theme: this.prefs.appearance || "auto", accent: this.prefs.accent || "blue",
        font: this.fonts.includes(this.prefs.font) ? this.prefs.font : 'system'};
      for (const [key, value] of Object.entries(attributes)) {
        if (r.dataset[key] !== value) r.dataset[key] = value;
      }
      const radius = Number.isInteger(this.prefs.popup_radius) ? Math.max(0, Math.min(28, this.prefs.popup_radius)) : 14;
      r.style?.setProperty('--popup-radius', `${radius}px`);
      // How much of each glass tint is kept: 100% is the standard glass.
      const clear = Number.isInteger(this.prefs.glass_transparency) ? Math.max(0, Math.min(80, this.prefs.glass_transparency)) : 0;
      r.style?.setProperty('--glass-density', `${100 - clear}%`);
      const dark = r.dataset.theme === 'dark' || (r.dataset.theme === 'auto' && window.matchMedia?.('(prefers-color-scheme: dark)').matches);
      const color = dark ? '#1c1c1e' : '#f5f5f7';
      const meta = document.querySelector?.('meta[name="theme-color"]');
      if (meta) meta.content = color;
      if (this.windowDark !== !!dark) {
        this.windowDark = !!dark;
        this.post('/api/window-theme', {dark: !!dark}).catch(() => { this.windowDark = undefined; });
      }
    },
    // --- official matchmaking downloads, recorded automatically ---
    async setAuto(values) {
      if (this.autoBusy) return;
      this.autoBusy = true;
      try { const r = await this.post('/api/auto-mm', values); if (r?.auto) this.auto = r.auto; if (r?.prefs) this.prefs = r.prefs; }
      catch (e) { this.toast(e.message); }
      finally { this.autoBusy = false; }
    },
    openAuto() {
      this.closeVideo(); this.leaveInspection();
      this.page = 'auto';
      this.scrollContentTop();
      if (this.auto?.enabled) this.setAuto({refresh: true});
    },
    openNotes() { this.closeVideo(); this.leaveInspection(); this.page = 'notes'; this.scrollContentTop(); },
    async ackNotes() {
      const first = !this.prefs.notes_seen;
      if (first) {
        try { this.prefs = await this.post('/api/prefs', { notes_seen: true }); }
        catch (e) { this.prefs.notes_seen = true; }
      }
      this.page = '';
      this.scrollContentTop();
    },
    get noteSections() {
      const zh = this.lang === 'zh';
      return zh ? [
        {title: '录制前', notes: [
          ['保持 Steam 运行', '录制需要 Steam 在后台运行；CS2 由软件自己启动，不需要你打开。'],
          ['先关掉 CS2 和反作弊客户端', '录制前完全退出 CS2，并关闭 FACEIT、5E、完美等平台的反作弊客户端。'],
          ['第一次先下载录制组件', '首次打开时点「一键下载录制组件」（HLAE）；CS2 更新后录制异常时，到「设置 › 通用与存储 › 环境检查」重查。'],
          ['留够磁盘空间', '成片和临时录像都要占空间。可在「设置 › 保存与文件夹」运行录制前检查。'],
        ]},
        {title: '录制时', notes: [
          ['不要操作录制用的 CS2', '软件以 -insecure 启动 CS2，只用来播放 demo；不要进在线服务器，也别点击或切换游戏窗口。'],
          ['不要同时玩其他游戏', '录制会占用显卡和 CPU，期间请让电脑专心录制。'],
          ['不用担心游戏设置', '录制前备份你的 CS2 设置，录完自动恢复，之后照常从 Steam 打开游戏。'],
        ]},
        {title: '画面按选手配置', notes: [
          ['准星来自 demo', '录制时使用选手本场比赛里自己的准星。'],
          ['选手的公开设置', '例如 4:3 拉伸和 HUD 大小。可以在「录制与保存」里填写选手的 ProSettings 页面链接。'],
          ['持枪视角可能有误差', '由于 CS2 demo 本身的问题，持枪视角可能和选手实际看到的略有不同。'],
          ['分辨率', '录你自己用你的 CS2 分辨率，职业选手用公开设置。其他人的分辨率 demo 里没有，默认 16:9，可以在「录制与保存」里改。'],
          ['4:3 有两种样子', '拉伸铺满：画面左右拉宽、占满屏幕，人物看着胖一点。两侧黑边：画面不变形，左右两边是黑的。你在 16:9 屏幕上玩 4:3，默认按拉伸铺满录；如果你的屏幕上是黑边，在「录制与保存 › 你平时的画面」改成“两侧黑边”。'],
          ['残局录制', '优先用本场持枪视角和已知的选手分辨率、画质，分辨率未知时用成片尺寸；Demo 里没有显示器校色和刷新率。'],
        ]},
        {title: '官匹自动录制', notes: [
          ['下载完一定要退出 CS2', '下载官匹后退出 CS2，软件才会开始；游戏开着时只等待，不会替你关闭。'],
          ['不需要、也不要自己打开 CS2', '软件会自己启动 CS2 录制，录完自动关闭。'],
          ['保持 PovForge 开着', '可以最小化；关掉窗口后不会自动录制，下次打开时会补上期间下载的比赛。'],
          ['只处理开启后新下载的比赛', '以前下载的比赛可以在比赛列表里手动选择。'],
          ['尽早下载', '官匹回放只保留一段时间，过期后无法下载。'],
          ['任务可以随时取消', '自动任务和手动任务一样出现在左侧队列里，可以取消或删除。'],
        ]},
      ] : [
        {title: 'Before recording', notes: [
          ['Keep Steam running', 'Recording needs Steam in the background. PovForge launches CS2 itself; you do not open it.'],
          ['Close CS2 and anti-cheat clients', 'Quit CS2 completely and close anti-cheat clients such as FACEIT before recording.'],
          ['Download the recording add-on first', 'On first launch click “Download the recording add-on” (HLAE). If recording breaks after a CS2 update, re-run Settings › General & storage › Environment check.'],
          ['Leave enough disk space', 'Finished videos and temporary recordings both need space. Run the preflight check in Settings › Saving & folders.'],
        ]},
        {title: 'While recording', notes: [
          ['Leave the recording CS2 alone', 'CS2 runs with -insecure only to play the demo. Do not join online servers or click or switch its window.'],
          ['Do not play other games', 'Recording uses the GPU and CPU heavily.'],
          ['Your game settings are safe', 'Your CS2 settings are backed up before recording and restored afterwards. Start CS2 from Steam normally afterwards.'],
        ]},
        {title: 'Each player’s look', notes: [
          ['Crosshair from the demo', 'Recording uses the crosshair the player had in that match.'],
          ['Published player settings', 'These can include 4:3 stretched and HUD size. You can supply the player’s ProSettings link under Recording & saving.'],
          ['Viewmodel may differ slightly', 'Because of how CS2 demos work, the viewmodel can differ a little from what the player saw.'],
          ['Resolution', 'You are recorded at your CS2 resolution, pros with their published settings. A demo does not hold anyone else’s resolution: they get 16:9 unless you change it in Recording & saving.'],
          ['4:3 comes in two looks', 'Stretched: the picture is pulled wide to fill the screen, so players look a little wider. Black bars: nothing is distorted and the left and right are black. If you play 4:3 on a 16:9 screen, your videos are stretched unless you choose “Black bars” under Recording & saving › How your game looks.'],
          ['Clutch recording', 'Uses the demo viewmodel and available player resolution and graphics settings. Unknown resolutions use the output size. Physical display calibration and refresh rate are unavailable in demos.'],
        ]},
        {title: 'Auto matchmaking', notes: [
          ['Always quit CS2 after downloading', 'Download the match in CS2, then quit the game. While the game is open PovForge only waits; it never closes your game.'],
          ['Do not open CS2 yourself', 'PovForge launches CS2 for recording and closes it afterwards.'],
          ['Keep PovForge open', 'Minimized is fine. Nothing is recorded while it is closed; matches downloaded meanwhile are picked up next time.'],
          ['Only new downloads', 'Matches downloaded before turning it on can be picked manually in the match list.'],
          ['Download soon', 'Official replays are kept only for a limited time.'],
          ['Tasks can be cancelled', 'Automatic tasks appear in the queue like any other and can be cancelled or removed.'],
        ]},
      ];
    },
    autoModeLabel(mode) {
      const zh = this.lang === 'zh';
      return ({kills: zh ? '高光集锦' : 'Highlights', kill_events: zh ? '击杀视角' : 'Kill POV',
               kills_deaths: zh ? '击杀和死亡视角' : 'Kills & deaths POV', match: zh ? '整场录制' : 'Whole match'})[mode] || mode;
    },
    get autoStatusText() {
      const a = this.auto, zh = this.lang === 'zh';
      if (!a?.enabled) return zh ? '未开启' : 'Off';
      if (!a.folder_found) return zh ? '没有找到回放文件夹' : 'Replays folder not found';
      if (a.working) return zh ? '正在读取新下载的比赛…' : 'Reading the new match…';
      if (a.waiting === 'cs2') return zh ? '已发现新比赛，退出 CS2 后自动开始' : 'New match found. Quit CS2 to start';
      if (a.waiting === 'anticheat') return zh ? '已发现新比赛，请关闭反作弊客户端' : 'New match found. Close anti-cheat clients';
      return zh ? '已开启 · 等待下载' : 'On · waiting for downloads';
    },
    autoStateText(row) {
      const zh = this.lang === 'zh';
      return ({queued: zh ? '已加入队列' : 'Queued', skipped: zh ? '已跳过' : 'Skipped', error: zh ? '失败' : 'Failed'})[row.state] || row.state;
    },
    async openSettings(tab) {
      if (typeof tab === 'string') this.settingsTab = tab;
      this.page = '';
      this.closeVideo();
      this.videosOpen = false;
      this.settingsOpen = true;
      this.work = { bytes: null, path: "", confirm: false, cleaning: false };
      try { const w = await this.get("/api/workfiles"); this.work = { ...this.work, ...w }; } catch (e) { this.work.bytes = 0; }
    },
    async setCloseToTray(checked) {
      this.prefs.close_to_tray = checked;
      try { await this.savePrefs(); }
      catch (_) {
        if (this.prefs.close_to_tray === checked) this.prefs.close_to_tray = !checked;
        this.toast(this.t('closeToTrayError'));
      }
    },
    async cleanWork() {
      if (!this.work.confirm) { this.work.confirm = true; return; }
      this.work.cleaning = true;
      try {
        const r = await this.post("/api/workfiles/clean");
        this.toast(this.t("cleaned", { size: this.gb(r.freed) }));
        this.work = { ...this.work, bytes: 0, confirm: false };
      } catch (e) {
        this.toast(e.message === "busy" ? this.t("workBusy") : e.message);
        this.work.confirm = false;
      }
      this.work.cleaning = false;
    },
    async exportDiagnostics() {
      this.diagnosticsBusy=true;this.diagnosticsPath='';
      try {
        const result=await this.post('/api/diagnostics/export',{id:this.viewId || this.job.item},0);
        if (!result.cancelled) {this.diagnosticsPath=result.path;this.toast(this.lang==='zh'?'诊断报告已保存到所选文件夹':'Diagnostic report saved to the chosen folder');}
      } catch(e) {this.toast(e.message);}
      finally {this.diagnosticsBusy=false;}
    },
    keyName(code) {
      return code.length > 1 ? code[0] + code.slice(1).toLowerCase() : code;
    },
    keyProblem(keys) {
      if (!keys || Object.keys(keys).length !== this.keyActions.length) return this.t('keysMissing');
      const used = new Map();
      for (const action of this.keyActions) {
        const key = keys[action];
        if (!this.keyChoices.includes(key)) return this.t('keysMissing');
        if (used.has(key)) return this.t('keysDuplicate', {key:this.keyName(key),
          first:this.t('key_' + used.get(key)), second:this.t('key_' + action)});
        used.set(key, action);
      }
      return '';
    },
    get currentKeyBindings() {
      const keys = this.prefs.key_bindings;
      if (!keys || Object.keys(keys).length !== this.keyActions.length - 1) return keys;
      // Only migrate a valid six-key preference. If Shift was reassigned,
      // follow each displaced default until we find the newly free label.
      const displaced = new Map();
      for (const action of this.keyActions.slice(0, -1)) {
        const key = keys[action];
        if (!this.keyChoices.includes(key) || displaced.has(key)) return keys;
        displaced.set(key, DEFAULT_KEYS[action]);
      }
      let walk = DEFAULT_KEYS.WALK;
      while (displaced.has(walk)) walk = displaced.get(walk);
      return {...keys, WALK:walk};
    },
    get keysConfirmed() { return !this.keyProblem(this.currentKeyBindings); },
    keyboardSetting(mode) {
      if (mode === 'match') return 'keyboard';
      return mode === 'execute' || mode === 'utility' ? mode + '_keyboard' : 'reel_keyboard';
    },
    keyboardEnabled(setting) {
      return setting === 'utility_keyboard' || setting === 'execute_keyboard'
        ? this.prefs[setting] !== false : this.prefs[setting] === true;
    },
    get keyLabels() {
      if (!this.keysConfirmed) return this.t('keysPending');
      const keys = this.currentKeyBindings;
      return this.t('keysSummary', {moves:this.keyActions.slice(0,4).map(k => this.keyName(keys[k])).join(' '),
        jump:this.keyName(keys.JUMP), duck:this.keyName(keys.DUCK), walk:this.keyName(keys.WALK)});
    },
    get keySummary() { return this.keyLabels + ' · ' + this.t('keysMouseSummary'); },
    openKeyEditor(setting, resume=false) {
      if (this.keyEditor || this.keySaving) return false;
      return new Promise(resolve => {
        this.keyEditor = {setting, resume, resolve, error:'', keys:{...(this.keysConfirmed ? this.currentKeyBindings : DEFAULT_KEYS)}};
        this.$nextTick?.(() => this.$refs.keysDialog.showModal());
      });
    },
    resetKeyEditor() {
      this.keyEditor.keys = {...DEFAULT_KEYS};
      this.keyEditor.error = '';
    },
    closeKeyEditor(confirmed=false) {
      if (!this.keyEditor || (this.keySaving && !confirmed)) return;
      this.$refs?.keysDialog?.close();
      this.keyEditor.resolve(confirmed);
      this.keyEditor = null;
    },
    toggleKeys(setting, input) {
      // The switch follows saved preferences, never the unconfirmed selection.
      input.checked = this.keyboardEnabled(setting);
      if (input.checked) return this.saveKeys(setting, false);
      return this.openKeyEditor(setting);
    },
    async saveKeys(setting, enabled) {
      if (this.keySaving || (enabled && this.keyProblem(this.keyEditor?.keys))) return;
      const before = { [setting]:this.keyboardEnabled(setting), key_bindings:this.prefs.key_bindings || {} };
      this.keySaving = true;
      this.prefs[setting] = enabled;
      if (enabled) this.prefs.key_bindings = {...this.keyEditor.keys};
      try {
        await this.savePrefs();
        if (this.prefs[setting] !== enabled || (enabled &&
            this.keyActions.some(k => this.prefs.key_bindings?.[k] !== this.keyEditor.keys[k]))) {
          throw new Error(this.t('keysSaveError'));
        }
        this.closeKeyEditor(true);
      } catch (e) {
        Object.assign(this.prefs, before);
        if (this.keyEditor) this.keyEditor.error = this.t('keysSaveError');
        else this.toast(this.t('keysSaveError'));
      } finally { this.keySaving = false; }
    },
    async prepareRecordingPrefs(selection) {
      // A promoted sample retains its own immutable settings. Check new jobs,
      // including batches and samples, before the server snapshots preferences.
      const setting = this.keyboardSetting(selection?.kind === 'reel' ? selection.mode : 'match');
      if (selection && !selection.trial_source && this.keyboardEnabled(setting) && !this.keysConfirmed)
        return this.openKeyEditor(setting, true);
      await this.savePrefs();
      return !selection || !!selection.trial_source || !this.keyboardEnabled(setting) || this.keysConfirmed;
    },
    async saveRecordingProfile() {
      if (this.reelOpen && this.reel.commentaryOnly) return;
      if(this.profileBusy || this.keySaving || this.keyEditor || (this.reelOpen && this.weaponSelectionEmpty))return;
      this.profileBusy=true;
      try {
        if (!await this.prepareRecordingPrefs({kind:this.reelOpen ? 'reel' : 'match'})) return;
        this.prefs=await this.post('/api/profiles/save',{name:this.profileName.trim(),
          mode:this.reelOpen?this.reel.content:'match',weapons:this.reelOpen?(this.reel.weapons || []):[],
          traits:this.reelOpen && this.reel.content !== 'coop'?(this.reel.traits || []):[]});
        this.profileSelected=this.profileName.trim();this.profileName='';
        this.toast(this.lang==='zh'?'录制预设已保存':'Recording preset saved');
      } catch(e) {this.toast(e.message);}
      finally {this.profileBusy=false;}
    },
    async applyRecordingProfile() {
      if(!this.profileSelected || this.profileBusy)return;
      this.profileBusy=true;
      try {
        const result=await this.post('/api/profiles/apply',{name:this.profileSelected});
        this.prefs=result.prefs;
        if(result.profile.mode==='match') this.openMatchMode();
        else {
          this.openReel(false,result.profile.mode);
          this.reel.weapons=this.reel.content === 'coop' ? [] : result.profile.weapons || [];
          this.reel.traits=this.reel.content === 'coop' ? [] : result.profile.traits || [];this.recompute();
        }
        this.recordChecks=null;
        this.toast(this.lang==='zh'?'预设已应用，请核对选手和内容':'Preset applied. Review the player and clips.');
      } catch(e) {this.toast(e.message);}
      finally {this.profileBusy=false;}
    },
    async removeRecordingProfile() {
      if(!this.profileSelected || this.profileBusy)return;
      this.profileBusy=true;
      try {this.prefs=await this.post('/api/profiles/remove',{name:this.profileSelected});this.profileSelected='';}
      catch(e) {this.toast(e.message);}
      finally {this.profileBusy=false;}
    },
    async checkRecording(body=null) {
      if(this.recordChecking || this.profileBusy || this.keySaving || this.keyEditor)return false;
      this.recordChecking=true;
      try {
        if (!body && this.analysisMode) body = this.analysisTask;
        if (!await this.prepareRecordingPrefs(Array.isArray(body) ? body[0] : body)) return false;
        const task=body || (this.reelOpen?{kind:'reel',items:(this.reel.commentaryOnly ? this.commentarySegments() : this.reel.items).map(c=>({steamid:c.steamid,name:c.name}))}
          :{kind:'match',steamid:this.player?.steamid || '',name:this.player?.name || ''});
        for (const selection of Array.isArray(task) ? task : [task]) {
          const result=await this.post('/api/preflight',selection);
          this.recordChecks={...result,at:new Date().toLocaleTimeString()};
          if (result.ok === false) {
            this.toast(this.lang==='zh'?'录制前检查发现问题，请先处理':'Resolve the preflight issues before recording');
            this.$nextTick(()=>document.querySelector('.record-checks')?.scrollIntoView({block:'center',behavior:'smooth'}));
            return false;
          }
        }
        return true;
      } catch(e) {this.toast(e.message);return false;}
      finally {this.recordChecking=false;}
    },
    checkLabel(row) {
      const zh=this.lang==='zh';
      const keys=zh?{output:'成片目录',work:'工作目录',destination:'选手目录',windows:'Windows',cs2:'CS2',hlae:'录制组件',ffmpeg:'编码组件',steam_running:'Steam',anticheat:'反作弊客户端',cs2_running:'游戏进程',settings_pending:'设置备份',installing:'组件下载',environment:'环境检测'}
        :{output:'Output folder',work:'Work folder',destination:'Player folder',windows:'Windows',cs2:'CS2',hlae:'HLAE',ffmpeg:'FFmpeg',steam_running:'Steam',anticheat:'Anti-cheat',cs2_running:'Game process',settings_pending:'Settings backup',installing:'Component download',environment:'Environment scan'};
      const reasons=zh?{ready:'就绪',missing:'未就绪',not_directory:'路径被文件占用',not_writable:'无法写入，请检查文件夹权限',low_space:'不足 512 MB，无法开始',space_reserve:'可用空间较少，建议先腾出空间',anticheat:'请先退出反作弊客户端',cs2_running:'请先关闭手动运行的 CS2',settings_pending:'请先在准备工作中恢复上次录制的设置',installing:'请等待下载完成',detection_incomplete:'部分项目未能检测，请查看准备工作'}
        :{ready:'Ready',missing:'Not ready',not_directory:'Path is occupied by a file',not_writable:'Not writable; check folder permissions',low_space:'Less than 512 MB free; cannot start',space_reserve:'Low free space; consider freeing space',anticheat:'Close anti-cheat clients',cs2_running:'Close manually opened CS2',settings_pending:'Restore the previous settings backup in Setup',installing:'Wait for downloads to finish',detection_incomplete:'Some checks were unavailable; see Setup'};
      return `${keys[row.key] || row.key} · ${reasons[row.reason] || row.reason}${Number.isFinite(row.free_bytes)?(zh?' · 可用 ':' · Free ')+this.gb(row.free_bytes):''}`;
    },
    qualityLabel(report) {
      const labels=this.lang==='zh'?{checking:'正在检查成片…',ok:'抽样未发现异常',warning:'发现疑似问题',error:'无法读取或解码',unavailable:'检查未完成'}
        :{checking:'Checking video…',ok:'No issues in checked samples',warning:'Possible issues found',error:'Cannot read or decode',unavailable:'Check incomplete'};
      return labels[report?.state] || (this.lang==='zh'?'尚未检查':'Not checked');
    },
    qualityIssue(issue) {
      return (this.lang==='zh'?{black:'疑似黑屏',freeze:'疑似静止画面',no_audio:'没有音轨'}:{black:'Possible black screen',freeze:'Possible frozen frame',no_audio:'No audio track'})[issue.kind] || issue.kind;
    },
    get playingQuality() { return this.libraryVideos.find(v=>v.path===this.playingVideo?.path)?.quality; },
    async checkVideo(video) {
      const path = video.path;
      try {
        await this.post('/api/library/check', {path});
        // A poll for another video may have replaced this row or still be
        // carrying its pre-submit status. Supersede that read before it lands.
        const current = this.libraryVideos.find(row => row.path === path);
        if (current) current.quality = {state:'checking', issues:[]};
        if (this.videosLoading || !current) this.loadVideos();
      } catch (e) { this.toast(e.message); }
    },
    gb(n) { return n >= 1 << 30 ? (n / (1 << 30)).toFixed(1) + " GB" : Math.max(1, Math.round(n / (1 << 20))) + " MB"; },
    setAppearance(v) { this.prefs.appearance = v; this.applyTheme(); this.savePrefs(); },
    setAccent(v) { this.prefs.accent = v; this.applyTheme(); this.savePrefs(); },
    saveAppearance() { this.applyTheme(); return this.savePrefs(); },
    // A slider shows its value while it is dragged and saves on release; the
    // draft keeps a background state poll from putting the old value back.
    previewAppearance(key, value) {
      this.appearanceDraft[key] = Number(value);
      this.prefs[key] = this.appearanceDraft[key];
      // While dragging, only the previews change. Commit to <html> on release
      // so the shared renderer doesn't invalidate every control per input.
      const panel = document.querySelector?.('.settings-page');
      if (panel?.style) {
        if (key === 'popup_radius') panel.style.setProperty('--popup-radius', this.prefs[key] + 'px');
        else panel.style.setProperty('--glass-density', (100 - this.prefs[key]) + '%');
      }
    },
    async saveAppearanceValue(key, value) {
      this.previewAppearance(key, value);
      const draft = this.appearanceDraft[key];
      document.querySelector?.('.settings-page')?.style?.removeProperty(
        key === 'popup_radius' ? '--popup-radius' : '--glass-density');
      await this.saveAppearance();
      if (this.appearanceDraft[key] === draft) delete this.appearanceDraft[key];
    },

    // --- background music: the user's own files ---
    get musicLibrary() { return this.prefs.music_library || []; },
    // The file name; for a track from Openverse also its licence and whether a credit is asked.
    musicSourceLine(m) {
      const file = m.path.split(/[\\/]/).pop();
      return m.license ? `${file} · ${m.license} · ${this.t(/^CC BY/.test(m.license) ? "musicNeedsCredit" : "musicNoCredit")}` : file;
    },
    // --- AI assistants (MCP): the switch, and what each kind of client needs ---
    async loadAgent() {
      try { this.agentInfo = await this.post("/api/agent", {}); }
      catch (e) { this.agentInfo = null; }
    },
    async setAgentSwitch(key, on) {
      try { await this.savePrefs({ [key]: on === true }); }
      catch (e) { this.toast(e.message); }
      await this.loadAgent();
      if (key === "agent_http" && on) setTimeout(() => this.loadAgent(), 2000);   // the address server takes a moment
    },
    async setAgentPort(value) {
      const port = Number(value);
      if (!Number.isInteger(port) || port < 1024 || port > 65535) { this.toast(this.t("agentPortBad")); return; }
      try { await this.savePrefs({ agent_http_port: port }); }
      catch (e) { this.toast(e.message); }
      await this.loadAgent();
      setTimeout(() => this.loadAgent(), 2000);
    },
    async renewAgentToken() {
      try { this.agentInfo = await this.post("/api/agent/renew", {}); }
      catch (e) { this.toast(e.message); }
      setTimeout(() => this.loadAgent(), 2000);
    },
    // The command an MCP client starts: povforge-cli.exe mcp (packaged) or python -m povforge.cli mcp.
    get agentCommand() {
      const info = this.agentInfo || {};
      return { command: info.command || "povforge-cli.exe", args: info.args?.length ? info.args : ["mcp"] };
    },
    get agentSnippet() {
      const { command, args } = this.agentCommand, quote = s => /[\s"]/.test(s) ? `"${s}"` : s;
      const cli = [command, ...args.slice(0, -1)].map(quote).join(" ");
      switch (this.agentClient) {
        case "claude": return `claude mcp add povforge -- ${[command, ...args].map(quote).join(" ")}`;
        case "codex": return `[mcp_servers.povforge]\ncommand = '${command}'\nargs = [${args.map(a => JSON.stringify(a)).join(", ")}]`;
        case "vscode": return JSON.stringify({ servers: { povforge: { type: "stdio", command, args } } }, null, 2);
        case "functions": return `& ${cli} agent tools --format openai\n'{"query": "mirage"}' | & ${cli} agent call list_demos -`;
        default: return JSON.stringify({ mcpServers: { povforge: { command, args } } }, null, 2);
      }
    },
    get agentHttpSnippet() {
      const http = this.agentInfo?.http || {};
      return JSON.stringify({ mcpServers: { povforge: { url: http.url || "",
        headers: { Authorization: `Bearer ${http.token || ""}` } } } }, null, 2);
    },
    // --- the chat inside PovForge (povforge.assistant) ---
    get assistantTarget() {
      const { provider, url, model, settings_revision } = this.assistantInfo || {};
      return { provider, url, model, settings_revision };
    },
    clearAssistantDraft() {
      this.assistantKeyDraft = "";
      this.assistantFetched = {};
      this.assistantTest = { state: "", text: "" };
    },
    applyAssistantInfo(info) {
      if (info?.provider !== this.assistantInfo?.provider || info?.url !== this.assistantInfo?.url)
        this.clearAssistantDraft();
      this.assistantInfo = info;
      if (info) this.takeChat(info.chat);
    },
    async loadAssistant() {
      if (this.assistantChanging) return;
      const revision = ++this.assistantRevision;
      try {
        const info = await this.post("/api/assistant", {});
        if (revision === this.assistantRevision) this.applyAssistantInfo(info);
      } catch (e) { if (revision === this.assistantRevision) this.applyAssistantInfo(null); }
    },
    get assistantProvider() {
      const info = this.assistantInfo;
      return info?.providers?.find(p => p.id === info.provider) || null;
    },
    get assistantReady() {
      const p = this.assistantProvider, info = this.assistantInfo;
      return !this.assistantChanging && !!p && !!info.model && !!info.url && (p.key !== true || !!p.saved);
    },
    get assistantWho() { const p = this.assistantProvider; return p ? `${p.name} · ${this.assistantInfo.model || "—"}` : ""; },
    get assistantModelChoices() {
      const p = this.assistantProvider;
      return [...new Set([...(p?.models || []), ...(this.assistantFetched[p?.id] || [])])];
    },
    get assistantPrivacy() {
      const p = this.assistantProvider;
      if (!p) return "";
      if (!this.assistantInfo.url) return this.t("assistantUrlHelp");
      return this.t(this.assistantInfo.loopback === true ? "assistantPrivacyLocal" : "assistantPrivacy",
        { name: p.name, url: this.assistantInfo.url });
    },
    get assistantExamples() {
      return this.lang === "zh"
        ? ["我有哪些 Mirage 的 demo？", "NiKo 在最近三场里有哪些高光回合？", "把最新一场里 NiKo 的击杀做成集锦，先别开始录"]
        : ["Which Mirage demos do I have?", "What were NiKo's best rounds in my last three demos?",
           "Make a kill reel of NiKo from my latest demo, but don't start recording yet"];
    },
    assistantStateText(state) {
      const names = this.t("assistantStates").split("|");
      return names[["running", "done", "error", "waiting", "declined", "cancelled"].indexOf(state)] || "";
    },
    async setAssistant(values) {
      if (this.assistantChanging || this.assistantBusy) return;
      this.assistantChanging = true;
      ++this.assistantRevision;
      if ("provider" in values || "url" in values) this.clearAssistantDraft();
      this.assistantTest = { state: "", text: "" };
      try { this.applyAssistantInfo(await this.post("/api/assistant/settings", { ...values, expected: this.assistantTarget })); }
      catch (e) {
        this.toast(e.message);
        try { this.applyAssistantInfo(await this.post("/api/assistant", {})); }
        catch { this.applyAssistantInfo(null); }
      }
      finally { this.assistantChanging = false; }
    },
    async saveAssistantKey() {
      const key = this.assistantKeyDraft.trim();
      if (!key || !this.assistantInfo?.url || this.assistantChanging) return;
      const target = this.assistantTarget;
      ++this.assistantRevision;
      this.assistantChanging = true;
      this.clearAssistantDraft();
      try {
        this.applyAssistantInfo(await this.post("/api/assistant/key", { ...target, key }));
        this.toast(this.t("assistantKeyStored"));
      } catch (e) { this.toast(e.message); }
      finally { this.assistantChanging = false; }
    },
    async deleteAssistantKey() {
      if (this.assistantChanging || !this.assistantInfo) return;
      ++this.assistantRevision;
      this.assistantChanging = true;
      this.clearAssistantDraft();
      try { this.applyAssistantInfo(await this.post("/api/assistant/key/delete", this.assistantTarget)); }
      catch (e) { this.toast(e.message); }
      finally { this.assistantChanging = false; }
    },
    async fetchAssistantModels() {
      const target = this.assistantTarget;
      this.assistantBusy = true;
      try {
        const r = await this.post("/api/assistant/models", target, 40000);
        if (target.settings_revision !== this.assistantInfo?.settings_revision || target.provider !== this.assistantInfo?.provider || target.url !== this.assistantInfo?.url) return;
        this.assistantFetched = { ...this.assistantFetched, [this.assistantInfo.provider]: r.models };
        this.toast(this.t("assistantModelsFound", { n: r.models.length }));
      } catch (e) { this.toast(e.name === "AbortError" ? this.t("assistantTimeout") : e.message); }
      finally { this.assistantBusy = false; }
    },
    async testAssistant() {
      const target = this.assistantTarget;
      this.assistantBusy = true;
      this.assistantTest = { state: "working", text: this.t("assistantTesting") };
      const active = () => target.settings_revision === this.assistantInfo?.settings_revision &&
        target.provider === this.assistantInfo?.provider && target.url === this.assistantInfo?.url;
      try { await this.post("/api/assistant/test", target, 40000); if (active()) this.assistantTest = { state: "ok", text: this.t("assistantTestOk") }; }
      catch (e) { if (active()) this.assistantTest = { state: "error", text: e.name === "AbortError" ? this.t("assistantTimeout") : e.message }; }
      finally { this.assistantBusy = false; }
    },
    openAssistant() {
      this.closeVideo(); this.leaveInspection();
      this.page = "assistant";
      this.loadAssistant().then(() => this.scrollChat(true));
    },
    // The conversation as the app has it; while an answer arrives, ask again until it is done.
    takeChat(chat) {
      if (!chat || chat.version < this.assistantChat.version) return;
      const log = this.$refs.chatLog;
      const follow = !log || log.scrollHeight - log.scrollTop - log.clientHeight < 80;
      const changed = chat.id !== this.assistantChat.id || chat.version !== this.assistantChat.version;
      this.assistantChat = chat;
      if (changed && follow) this.scrollChat(false);
      if (chat.busy) this.pollAssistant();
    },
    scrollChat(now) {
      this.$nextTick(() => { const log = this.$refs.chatLog; if (log) log.scrollTo({ top: log.scrollHeight, behavior: now ? "instant" : "smooth" }); });
    },
    async pollAssistant() {
      if (this.assistantPolling) return;
      this.assistantPolling = true;
      try {
        while (this.assistantChat.busy) {       // takeChat's own call returns at once: this loop runs
          await new Promise(r => setTimeout(r, 300));
          this.takeChat(await this.post("/api/assistant/chat", {}));
        }
      } catch (e) { /* the app is gone; the page's own check shows that */ }
      finally { this.assistantPolling = false; }
    },
    async sendAssistant() {
      const text = this.assistantText.trim();
      if (!text || this.assistantChat.busy || !this.assistantReady) return;
      this.assistantText = "";
      try { this.takeChat(await this.post("/api/assistant/send", { text, ...this.assistantTarget })); this.scrollChat(false); }
      catch (e) { this.assistantText = text; this.toast(e.message); }
    },
    async stopAssistant() {
      try { this.takeChat(await this.post("/api/assistant/stop", {})); } catch (e) { this.toast(e.message); }
    },
    async confirmAssistant(item, allow) {
      try { this.takeChat(await this.post("/api/assistant/confirm", { item, allow: allow === true })); } catch (e) { this.toast(e.message); }
    },
    async resetAssistant() {
      try { this.takeChat(await this.post("/api/assistant/reset", {})); } catch (e) { this.toast(e.message); }
    },
    resetOnlineMusic() {
      ++this.musicRequest;
      if (this.musicPreviewing) this.stopMusicPreview();
      Object.assign(this.musicSearch, { results: [], state: "idle", error: "", asked: "", page: 1, pages: 1, wide: false });
    },
    async setMusicSwitch(key, on) {
      // Retire the old search even if saving fails or a second click supersedes this save.
      if (key === "music_online" && !on) this.resetOnlineMusic();
      try { await this.savePrefs({ [key]: on === true }); }
      catch (e) { this.toast(this.musicError(e)); }
      if (!this.prefs.music_recommend) this.musicScores = {};
      if (!this.prefs.music_online && this.musicSearch.state !== "idle") this.resetOnlineMusic();
    },
    musicError(e) {
      const key = "musicErr_" + (e?.message || ""), text = this.t(key);
      return text === key ? this.t("musicErr_unavailable") : text;
    },

    // --- recommend from the user's own tracks: where the kills of this video fall ---
    // Changes whenever the planned video does, so scores made for another plan are dropped.
    get musicPlanKey() {
      const r = this.reel;
      return JSON.stringify([r.content, r.weapons || [], r.traits || [], this.fx?.pace || "", this.skipsQuiet, r.items.map(i => i.key || [i.demo, i.steamid, i.round])]);
    },
    // Estimated from the plan before anything is recorded: the kills of the chosen
    // player, counted from the start of the main footage. Effects such as slow motion
    // are not known yet; the finished video is synced again on its real timeline.
    get musicTimeline() {
      const mode = this.reel.content, kills = [];
      const shots = mode === 'coop' ? null : this.reelShots;
      if (!shots) return null;
      let cursor = 0;
      for (const w of shots) {
        // A duel shows each window twice: the first view from its (opening) start, the other paced.
        const starts = mode === 'duel' ? [w.start, w.paced ?? w.start] : [w.start];
        for (const [i, start] of starts.entries()) {
          const sid = i && this.weaponFiltered ? w.item.opponent : w.item.steamid;
          for (const e of w.events) {
            if (e.attacker === sid && e.attacker !== e.victim && e.time >= start && e.time < w.end) kills.push(Math.round((cursor + e.time - start) * 100) / 100);
          }
          cursor += Math.max(0, w.end - start);
        }
      }
      return { kills: kills.slice(0, 2000), total: Math.round(cursor * 100) / 100 };
    },
    get musicRanked() { return !this.musicScoring && Object.values(this.musicScores).some(s => s.state === "done"); },
    // Best first once every track has an answer; rows do not jump while tracks are still analysed.
    get musicShown() {
      if (!this.musicRanked) return this.musicLibrary;
      const rank = m => { const s = this.musicScores[m.path]; return s?.state === "done" ? [s.score, s.energy] : [-1, -1]; };
      return this.musicLibrary.map((m, i) => ({ m, i, r: rank(m) }))
        .sort((a, b) => b.r[0] - a.r[0] || b.r[1] - a.r[1] || a.i - b.i).map(x => x.m);
    },
    get musicBest() {
      const best = this.musicRanked ? this.musicShown[0] : null, s = best && this.musicScores[best.path];
      return s?.state === "done" && s.matched > 0 ? best.path : "";
    },
    // The chosen track, also one that is not in the library (from an older preset, say).
    get musicCurrent() {
      const path = this.fx?.music;
      if (!path) return null;
      return this.musicLibrary.find(m => m.path === path) || { path, name: path.split(/[\\/]/).pop().replace(/\.[^.]+$/, "") };
    },
    get musicCurrentLine() {
      const m = this.musicCurrent;
      if (!m) return this.t(this.musicLibrary.length ? "musicChoose" : "musicLibraryEmpty");
      return this.musicScores[m.path] ? this.musicFitText(m.path) : this.musicSourceLine(m);
    },
    // The dropdown's tracks: the order of musicShown, narrowed by the search box of a long library.
    get musicOptions() {
      const words = this.musicFilter.trim().toLowerCase().split(/\s+/).filter(Boolean);
      if (!words.length) return this.musicShown;
      return this.musicShown.filter(m => { const text = `${m.name} ${m.path}`.toLowerCase(); return words.every(w => text.includes(w)); });
    },
    // Opened by a click or a key, the focus goes to the search box or the chosen track.
    // Opened by a finished recommendation, the focus stays where it was, and the page is
    // only scrolled to the list when its row is on the screen.
    openMusicMenu(focus = true) {
      if (this.musicMenu) return;
      const row = this.$refs.musicCurrent?.getBoundingClientRect();
      const scroll = focus || (row && row.bottom > 0 && row.top < innerHeight);
      this.musicMenu = true; this.musicFilter = "";
      // Done in the same task as the click, right after Alpine's update (a microtask), so
      // nothing moves under the pointer a moment later; $nextTick waits for a timer.
      const settle = (tries = 0) => {
        const menu = this.$refs.musicOptions;
        if (!this.musicMenu || !menu) return;
        if (!menu.offsetHeight) {                  // not shown yet, or the page is hidden
          if (tries < 10) setTimeout(() => settle(tries + 1), 16);
          return;
        }
        if (scroll) menu.scrollIntoView({ block: "nearest" });
        const list = menu.querySelector("ul"), chosen = menu.querySelector("[role=radio][aria-checked=true]");
        if (list) list.scrollTop = 0;              // the list keeps its place while closed
        chosen?.scrollIntoView({ block: "nearest" });
        if (focus) (this.musicLibrary.length > 6 ? menu.querySelector(".music-filter") : chosen)?.focus({ preventScroll: true });
      };
      queueMicrotask(() => settle());
    },
    closeMusicMenu(focus = false) {
      if (!this.musicMenu) return;
      this.musicMenu = false;
      if (focus) this.$refs.musicCurrent?.focus();
    },
    musicEscape(e) {
      if (!this.musicMenu) return;
      e.preventDefault(); e.stopPropagation();
      this.closeMusicMenu(true);
    },
    chooseMusic(path) { this.selectMusic(path); this.closeMusicMenu(true); },
    // Up and down move between the search box and the tracks of the open dropdown.
    moveMusicFocus(step) {
      const menu = this.$refs.musicOptions;
      if (!menu) return;
      const stops = [...menu.querySelectorAll(".music-filter, [role=radio]")].filter(e => e.offsetParent !== null);
      const at = stops.indexOf(document.activeElement);
      stops[at < 0 ? 0 : Math.max(0, Math.min(stops.length - 1, at + step))]?.focus();
    },
    get musicRecommendLine() {
      if (!this.musicLibrary.length) return this.t("musicRecommendEmpty");
      const scores = Object.values(this.musicScores);
      if (this.musicScoring) return this.t("musicRecommendWorking", { n: scores.filter(s => s.state !== "working").length + 1, total: this.musicLibrary.length });
      return this.t(this.musicRanked ? "musicRecommendDone" : "musicRecommendIdle");
    },
    musicFitText(path) {
      const s = this.musicScores[path];
      if (!s) return "";
      if (s.state === "working") return this.t("musicFitWorking");
      if (s.state === "error") return this.musicError({ message: s.error });
      const parts = [s.kills ? this.t("musicFit", { kills: s.kills, matched: s.matched }) : this.t("musicFitNoKills")];
      if (s.bpm) parts.push(this.t("musicFitBpm", { bpm: s.bpm }));
      parts.push(s.repeats ? this.t("musicFitRepeats") : s.kills ? this.t("musicFitStart", { at: this.clock(s.start) }) : this.clock(s.seconds));
      return parts.join(" · ");
    },
    async recommendMusic() {
      if (this.musicScoring || !this.prefs.music_recommend) return;
      const plan = this.musicTimeline;
      if (!plan || !(plan.total > 0)) { this.toast(this.t("musicNoPlan")); return; }
      const made = this.musicPlanKey;
      const current = () => this.musicPlanKey === made && this.prefs.music_recommend === true;
      this.musicScoring = true;
      this.musicScores = {};
      try {
        for (const m of this.musicLibrary.slice()) {
          if (!current()) break;
          this.musicScores[m.path] = { state: "working" };
          let answer;
          try { answer = { state: "done", ...(await this.post("/api/music/score", { path: m.path, kills: plan.kills, total: plan.total })) }; }
          catch (e) { answer = { state: "error", error: e.message }; }
          if (!current()) break;                  // the plan changed while this track was analysed
          this.musicScores[m.path] = answer;
        }
      } finally {
        this.musicScoring = false;
        if (!current()) this.musicScores = {};
      }
      if (this.musicRanked && this.reelOpen) this.openMusicMenu(false);       // shows the order, best first
    },

    // --- search Openverse for freely licensed music (only while the switch is on) ---
    async searchMusic(page = 1) {
      const s = this.musicSearch, query = s.query.trim();
      if (!query || s.state === "working" || !this.prefs.music_online) return;
      const request = ++this.musicRequest;
      this.stopMusicPreview();
      Object.assign(s, { state: "working", error: "" });
      try {
        // Nothing filed as music for these words: the first page then searched all audio, and the next pages do too.
        const r = await this.post("/api/music/search", { query, length: s.length, page, wide: page > 1 && s.wide && s.asked === query });
        if (request !== this.musicRequest || !this.prefs.music_online) return;
        Object.assign(s, { results: r.results, page: r.page, pages: r.pages, wide: r.wide === true, state: "done", asked: query });
      } catch (e) {
        if (request === this.musicRequest && this.prefs.music_online)
          Object.assign(s, { results: [], state: "error", error: e.message, asked: query });
      } finally {
        if (request === this.musicRequest && !this.prefs.music_online) this.resetOnlineMusic();
      }
    },
    get musicSearchNote() {
      const s = this.musicSearch;
      if (s.state === "working") return this.t("musicSearching");
      if (s.state === "error") return this.musicError({ message: s.error });
      return s.state === "done" && !s.results.length ? this.t("musicNoResults") : "";
    },
    musicResultLine(r) {
      return [r.creator, r.seconds ? this.clock(r.seconds) : "", r.license, this.t(r.needs_credit ? "musicNeedsCredit" : "musicNoCredit")].filter(Boolean).join(" · ");
    },
    musicInLibrary(r) { return !!r.page && this.musicLibrary.some(m => m.link === r.page); },
    async addOnlineMusic(r) {
      if (this.musicAdding) return;
      this.musicAdding = r.id;
      try {
        const added = await this.post("/api/music/add", { id: r.id });
        this.prefs = added.prefs;
        Object.assign(this.prefs, this.appearanceDraft);
        this.selectMusic(added.path);
        this.toast(this.t("musicAdded", { name: r.title }));
      } catch (e) { this.toast(this.musicError(e)); }
      finally { this.musicAdding = ""; }
    },
    // Listening connects straight to the site that hosts the track, and only on a click.
    toggleMusicPreview(r) {
      const player = this.$refs.musicPreview;
      if (!player) return;
      if (this.musicPreviewing === r.id) return this.stopMusicPreview();
      if (!/^https:\/\//.test(r.preview || "")) { this.stopMusicPreview(); this.toast(this.t("musicPreviewFailed")); return; }
      this.musicPreviewing = r.id;
      player.src = r.preview;
      player.play().catch(() => { if (this.musicPreviewing === r.id) this.musicPreviewFailed(); });
    },
    stopMusicPreview() {
      const player = this.$refs.musicPreview;
      this.musicPreviewing = "";
      if (player && player.getAttribute("src")) { player.pause(); player.removeAttribute("src"); player.load(); }
    },
    musicPreviewFailed() {
      if (!this.musicPreviewing) return;       // stopping a preview also ends its download
      this.stopMusicPreview();
      this.toast(this.t("musicPreviewFailed"));
    },
    // Several tracks at once: Ctrl+A in the file window adds a whole folder of music.
    async addMusic() {
      const r = await this.post("/api/pick", { kind: "audio", multiple: true });
      const picked = [...new Set((r.paths || []).filter(p => typeof p === "string" && p))];
      const known = new Set(this.musicLibrary.map(m => m.path));
      const fresh = picked.filter(p => !known.has(p));
      const room = Math.max(0, 50 - this.musicLibrary.length);      // MUSIC_LIBRARY_MAX in prefs.py
      const added = fresh.slice(0, room).map(path => ({ path, name: path.split(/[\\/]/).pop().replace(/\.[^.]+$/, "") }));
      if (fresh.length > added.length) this.toast(this.t("musicErr_full"));
      if (added.length) this.prefs = await this.post("/api/prefs", { music_library: this.musicLibrary.concat(added) });
      if (picked.length === 1) this.selectMusic(picked[0]);
      else if (added.length) this.toast(this.t("musicAddedMany", { n: added.length }));
    },
    async removeMusic(path) {
      this.prefs = await this.post("/api/prefs", { music_library: this.musicLibrary.filter(m => m.path !== path) });
      delete this.musicScores[path];
      if (this.fx.music === path) this.selectMusic("");
    },
    selectMusic(path) {
      if (this.fx.music !== path) this.fx.lyrics = "";
      this.fx.music = path;
      if (path && this.fx.game_audio === "keep") this.fx.game_audio = "low";
      this.saveFx();
    },
    // --- a folder per player ---
    // A match the user took every round out of has no part in the video.
    get reelSourcesInUse() {
      const used = new Set(this.reel.items.map(i => i.path));
      return this.reel.sources.filter(x => !used.size || used.has(x.path) || !this.pickedRounds(x));
    },
    // Players whose folder receives the current task's video. The backend files a
    // reel under its A players only (a duel's opponent B is not the owner).
    get destinationPlayers() {
      if (this.analysisMode) return this.analysisTask.items;
      if (this.reelOpen) {
        const out = [];
        if (this.reel.content === 'coop' && this.reel.autoDirector) {
          for (const item of this.reel.items)
            if (!out.some(p => p.steamid === item.steamid)) out.push({steamid:item.steamid,name:item.name});
          return out;
        }
        for (const source of this.reelSourcesInUse) {
          const p = this.playerIn(source.info, this.srcPlayerId(source));
          if (p && !out.some(x => x.steamid === p.steamid)) out.push(p);
        }
        return out;
      }
      return this.demo && this.player ? [this.player] : [];
    },
    get destinationHidden() {
      return this.prefs.by_player === false || this.libraryOpen || this.setupOpen || this.videosOpen || this.settingsOpen || this.runVisible;
    },
    get multiFolderPath() {
      if (this.destinationHidden || !(this.reelOpen || this.analysisMode) || this.destinationPlayers.length < 2) return '';
      const base = this.prefs.output || '';
      return base + (base.includes('\\') ? '\\' : '/') + ((this.prefs.lang || 'zh') === 'en' ? 'Multi-player reels' : '多人集锦');
    },
    get playerFolderList() {
      if (this.destinationHidden) return [];
      const players = this.destinationPlayers;
      if ((this.reelOpen || this.analysisMode) && players.length > 1) return [];
      return players.map(p => [p.steamid, {folder:p.name.replace(/[<>:"\/\\|?*]/g, '_'),
        ...this.prefs.player_folders?.[p.steamid], name:p.name}]);
    },
    // Everyone whose first person this task records (a duel records both sides).
    get lookPlayers() {
      if (this.libraryOpen || this.setupOpen || this.videosOpen || this.settingsOpen || this.runVisible || this.page) return [];
      const out = [...this.destinationPlayers];
        if (this.reelOpen && this.reel.content === 'coop')
          for (const item of this.reel.items)
            if (item.teammate && !out.some(p => p.steamid === item.teammate))
              out.push({steamid:item.teammate,name:item.teammate_name});
      if (this.reelOpen && this.reel.content === 'duel')
        for (const source of this.reelSourcesInUse) {
          const p = this.playerIn(source.info, source.opponent);
          if (p && !out.some(x => x.steamid === p.steamid)) out.push(p);
        }
      return out;
    },
    get displayPlayers() {
      return this.scopedDisplays ? [...new Set(this.lookPlayers.map(p => String(p.steamid))
        .filter(id => /^\d{17}$/.test(id)))].slice(0, 256).join(",") : "";
    },
    async loadDisplays() {
      if (!this.scopedDisplays) return;
      const key = this.displayPlayers, request = ++this.displayRequest;
      if (!key) { this.ownDisplays = {}; return; }
      try {
        const d = await this.post("/api/own-displays", {players: key.split(",")});
        if (this.scopedDisplays && request === this.displayRequest && this.displayPlayers === key)
          this.ownDisplays = d || {};
      } catch (e) {
        if (request === this.displayRequest) this.ownDisplays = {};
      }
    },
    // The finished video, as the recorder will size it (task_sizes in server.py): the user's own
    // CS2 picture unless a pro is in it, and always 16:9 when other people are.
    get videoPlan() {
      // Somebody without a round in the reel isn't recorded, though their row is on the page.
      const recorded = this.reelOpen && this.reel.items.length &&
        new Set(this.reel.items.flatMap(i => [i.steamid, i.opponent, i.teammate]));
      const players = this.lookPlayers.map(p => p.steamid).filter(sid => !recorded || recorded.has(sid));
      const matching = this.prefs.player_look !== false;
      const mine = Object.keys(this.ownDisplays).filter(sid => players.includes(sid));
      const pros = matching ? players.filter(sid => !mine.includes(sid) && this.looks[sid]?.state === 'found') : [];
      const display = mine.length || !matching ? this.ownDisplays[mine[0] || 'pc'] : null;
      const own = display && {...display, fit: display.fit === 'native' ? 'native' : this.prefs.own_fit === 'pad' ? 'pad' : 'stretch'};
      const wide = own && Math.abs(own.frame[0] * 9 / (own.frame[1] * 16) - 1) < 0.01;
      const same = !!own && !pros.length && (!matching || mine.length === players.length || wide);
      return {own, mine: mine.length > 0 || !matching, pro: pros.length > 0, same, frame: same ? own.frame : [1920, 1080]};
    },
    get outputSize() {
      const [w, h] = this.videoPlan.frame;
      return w === 1920 && h === 1080 ? '1080P' : `${w}×${h}`;
    },
    get outputHelp() {
      const {own, mine, pro, same} = this.videoPlan;
      if (!this.lookPlayers.length) return this.t('recResHelp');
      if (!mine) return this.t(pro ? 'recResPro' : 'recResOther');
      if (!own) return this.t('recResUnknown');
      const size = own.size.join('×'), window = own.window.join('×');
      const limit = size === window ? '' : this.t('recResLimit', {size, window}) + ' ';
      return limit + this.t(!same ? 'recResMixed' : {native: 'recResOwn', stretch: 'recResStretch', pad: 'recResPad'}[own.fit],
        {size: window, frame: own.frame.join('×')});
    },
    async loadLook(sid, name, body = {}) {
      if (!sid || this.lookBusy[sid]) return;
      if (!Object.keys(body).length && this.looks[sid]?.name === name) return;
      this.lookBusy = {...this.lookBusy, [sid]: true};
      try {
        const r = await this.post('/api/player-look', {steamid: sid, name, ...body});
        if (r?.look) this.looks = {...this.looks, [sid]: r.look};
        if (r?.prefs) this.prefs = r.prefs;
      } catch (e) { this.toast(e.message === 'invalid url' ? (this.lang === 'zh' ? '请填写 prosettings.net 的选手页面链接' : 'Enter a prosettings.net player page link') : e.message); }
      finally { this.lookBusy = {...this.lookBusy, [sid]: false}; }
    },
    lookSummary(l) {
      const zh = this.lang === 'zh';
      if (!l) return zh ? '正在查找选手设置…' : 'Looking up the player’s settings…';
      const crosshair = zh ? '准星：本场 demo 里选手自己的准星' : 'Crosshair: the player’s own, from this demo';
      if (l.state === 'own') return zh ? '这是你自己：按你 CS2 的分辨率录制，准星和持枪视角是你当场用的。不查网站，也不改你的任何设置。'
        : 'This is you: recorded at your CS2 resolution, with the crosshair and viewmodel you used in this match. Nothing is looked up and none of your settings are changed.';
      if (l.state === 'local') return zh ? '使用 Demo 里的准星和持枪视角。点击「按昵称查询」才会把昵称用于 ProSettings 查询。'
        : 'Using the crosshair and viewmodel from the demo. Search by nickname sends the name to ProSettings.';
      if (l.state !== 'found') return {off: zh ? '用 TA 自己的画面。' : 'Recorded in their own look.',
          missing: zh ? 'prosettings.net 上没有这位选手，用 TA 自己的画面。' : 'Not on prosettings.net, so recorded in their own look.',
          error: zh ? '暂时连不上 prosettings.net，先用 TA 自己的画面。' : 'prosettings.net is unreachable, so recorded in their own look for now.'}[l.state]
        + (zh ? '准星和持枪视角 demo 里有记录；分辨率 demo 里没有，默认 16:9，知道的话可以改。'
              : ' The demo has their crosshair and viewmodel but not their resolution: 16:9 unless you change it.');
      const fit = {stretch: zh ? '拉伸' : 'stretched', pad: zh ? '黑边' : 'black bars', native: ''}[l.fit] || '';
      const vm = l.summary || {};
      const parts = [[l.resolution && l.resolution.replace('x', '×'), l.aspect, fit].filter(Boolean).join(' '),
        vm.viewmodel_fov ? (zh ? `持枪 FOV ${vm.viewmodel_fov}（${vm.viewmodel_offset_x ?? 0}, ${vm.viewmodel_offset_y ?? 0}, ${vm.viewmodel_offset_z ?? 0}）` : `Viewmodel FOV ${vm.viewmodel_fov} (${vm.viewmodel_offset_x ?? 0}, ${vm.viewmodel_offset_y ?? 0}, ${vm.viewmodel_offset_z ?? 0})`) : '',
        vm.hud_scaling ? `HUD ${vm.hud_scaling}` : '', crosshair].filter(Boolean);
      return parts.join(' · ') + (l.stale ? (zh ? '（离线，使用上次保存的设置）' : ' (offline: last saved copy)') : '');
    },
    // Every player folder the app knows about, for Settings.
    get knownPlayerFolders() {
      return Object.entries(this.prefs.player_folders || {}).filter(([, f]) => f && f.folder)
        .sort((a, b) => String(a[1].name || a[1].folder).localeCompare(String(b[1].name || b[1].folder)));
    },
    get exampleFolder() {
      const base = this.prefs.output || '';
      const sep = base.includes('\\') ? '\\' : '/';
      return this.prefs.by_player === false ? base : base + sep + (this.lang === 'zh' ? '选手ID' : 'PlayerID');
    },
    folderPath(entry) {
      const base = this.prefs.output || '';
      return entry.path || base + (base.includes('\\') ? '\\' : '/') + entry.folder;
    },
    async choosePlayerOutput(sid, name, reset = false) {
      try { this.prefs = await this.post('/api/player-output', {steamid:sid,name,reset}); }
      catch (e) { this.toast(e.message === 'busy' ? this.t('folderBusy') : e.message); }
    },
    async renamePlayerFolder(sid, name, input) {
      try { this.prefs = await this.post("/api/player-folder", { steamid: sid, folder: name }); }
      catch (e) {
        this.toast(e.message === "taken" ? this.t("folderTaken") : e.message === "busy" ? this.t("folderBusy") : e.message);
        if (input) input.value = this.prefs.player_folders?.[sid]?.folder || "";
      }
    },
    get saveFolder() {
      const base = this.prefs.output || "";
      if (this.prefs.by_player === false || !this.player) return base;
      const custom = this.prefs.player_folders?.[this.player.steamid]?.path;
      if (custom) return custom;
      const f = this.prefs.player_folders?.[this.player.steamid]?.folder || this.player.name.replace(/[<>:"\/\\|?*]/g, "_");
      return base + (base.includes("\\") ? "\\" : "/") + f;
    },
    // --- sidebar modes: only the order changes, never the active page or any draft ---
    get defaultModes() {
      return [{value:'match', label:'modeMatch', icon:'film'}, ...this.reelModes, COMMENTARY_MODE,
        {value:'utility', label:'modeUtility', icon:'target'},
        {value:'execute', label:'modeExecute', icon:'map'},
        {value:'auto', label:'settingsAuto', icon:'download'},
        {value:'assistant', label:'assistantNav', icon:'message-circle'}];
    },
    get sidebarModes() {
      const ranks = new Map(this.modeOrder.map((value, i) => [value, i]));
      const rank = mode => ranks.get(mode.value) ?? ranks.size;
      return this.defaultModes.sort((a, b) => rank(a) - rank(b));
    },
    get activeMode() {
      if (this.page) return this.page;
      if (this.settingsOpen || this.videosOpen) return '';
      if (this.analysisMode) return this.analysisMode;
      return this.reelOpen ? (this.reel.commentaryOnly ? 'commentary' : this.reel.content) : 'match';
    },
    get modeTabStop() {
      const modes = this.sidebarModes;
      return modes.some(m => m.value === this.activeMode) ? this.activeMode : modes[0].value;
    },
    modeDescription(value) {
      const hint = this.t('moveMode');
      if (value === 'auto') return this.autoStatusText + ' · ' + hint;
      if (value === 'assistant' && this.assistantChat.busy) return this.t('assistantThinking') + ' · ' + hint;
      return hint;
    },
    openMode(value) {
      if (value === 'match') return this.openMatchMode();
      if (value === 'utility' || value === 'execute') return this.openAnalysis(value);
      if (value === 'auto') return this.openAuto();
      if (value === 'assistant') return this.openAssistant();
      this.openReel(false, value);
    },
    setModeOrder(order) {
      const defaults = this.defaultModes;
      const next = order.every((key, i) => key === defaults[i].value) ? [] : order;
      this.modeOrder = next;
      // Serialize rapid key presses. An older failed write must not undo a later move.
      const save = this.modeSave.then(async () => {
        try {
          await this.post('/api/prefs', {mode_order: next});
          this.savedModeOrder = next;
        } catch {
          if (save !== this.modeSave) return;
          this.modeOrder = this.savedModeOrder;
          this.modeAnnouncement = this.t('modeOrderError');
          this.toast(this.modeAnnouncement);
        }
      });
      this.modeSave = save;
    },
    moveMode(value, target) {
      const modes = this.sidebarModes, keys = modes.map(m => m.value);
      const from = keys.indexOf(value), to = keys.indexOf(target);
      if (from < 0 || to < 0 || from === to) return;
      keys.splice(to, 0, keys.splice(from, 1)[0]);
      this.setModeOrder(keys);
      this.modeAnnouncement = this.t('modeMoved', {name:this.t(modes[from].label), n:to+1, total:keys.length});
    },
    modeKey(event, value) {
      const step = {ArrowUp:-1, ArrowDown:1, ArrowLeft:-1, ArrowRight:1}[event.key];
      if (event.ctrlKey || event.metaKey || event.shiftKey || (!step && !['Home', 'End'].includes(event.key))) return;
      if (event.altKey && !['ArrowUp', 'ArrowDown'].includes(event.key)) return;
      event.preventDefault();
      if (this.orderDrag) return;
      const button = event.currentTarget, row = button.closest('.mode-row'), rows = this.orderRowElements(row);
      const vertical = event.key === 'ArrowUp' || event.key === 'ArrowDown';
      const stride = !event.altKey && vertical && rows[0].offsetTop === rows[1].offsetTop ? 2 : 1;
      const dest = step ? rows.indexOf(row) + step * stride : event.key === 'Home' ? 0 : rows.length - 1;
      if (!event.altKey) {
        rows[(dest + rows.length) % rows.length].querySelector('button').focus();
      } else if (rows[dest]) {
        this.landDemoRows(rows, () => this.moveMode(value, rows[dest].dataset.mode), row);
        this.$nextTick(() => button.focus());
      }
    },
    resetModeOrder() {
      if (this.orderDrag) return;
      const nav = this.$refs.modeList;
      this.landDemoRows([...nav.querySelectorAll('.mode-row')], () => this.setModeOrder([]));
      this.modeAnnouncement = this.t('modeOrderReset');
      this.$nextTick(() => (nav.querySelector('[aria-selected="true"]') || nav.querySelector('button')).focus());
    },

    // --- recording modes and their shared match library ---
    get currentReelMode() {
      if (this.reel.commentaryOnly) return COMMENTARY_MODE;
      return this.reelModes.find(m => m.value === this.reel.content) || this.reelModes.find(m => m.value === 'kills');
    },
    get currentModeTitle() { return this.t(this.reelOpen ? this.currentReelMode.label : 'modeMatch'); },
    get currentModeHelp() { return this.t(this.reelOpen ? this.currentReelMode.help : 'libraryHelp'); },
    leaveInspection() {
      if (this.commentaryEditor) this.closeCommentaryEditor();
      this.inspectRequest++; this.inspecting = false; this.inspectError = "";
    },
    scrollContentTop() {
      this.$nextTick(() => {
        document.querySelector('.content')?.scrollTo({ top: 0, left: 0, behavior: 'instant' });
      });
    },
    get analysisMode() { return this.executeOpen ? 'execute' : this.utilityOpen ? 'utility' : ''; },
    get analysisDraft() { return this.executeOpen ? this.execute : this.utility; },
    get analysisTask() { return this.executeOpen ? this.executeTask() : this.utilityTask(); },
    openLibrary() {
      this.page = ''; this.closeVideo(); this.videosOpen = false; this.settingsOpen = false; this.leaveInspection();
      this.utilityOpen = this.executeOpen = false; this.libraryOpen = true; this.setupOpen = false;
      this.showRun = false; this.viewId = null; this.scrollContentTop(); this.loadVideos();
    },
    openMatchMode() {
      if (this.reel.commentaryOnly) this.switchCommentaryDraft(false);
      this.reelOpen = false; this.openLibrary();
    },
    get libraryDraft() { return this.analysisMode ? null : this.reelOpen ? this.reel : this.matchBatch; },
    get selectionFull() { return (this.libraryDraft?.sources.length || 0) >= this.matchSelectionLimit; },
    get selectListedLabel() {
      const draft = this.libraryDraft;
      const room = this.matchSelectionLimit - (draft?.sources.length || 0);
      const extra = draft && this.libraryDemos.filter(d => !this.reelSrc(d.path, draft)).length > room;
      return this.t(extra ? 'fillSelection' : 'selectListed', {n: this.matchSelectionLimit});
    },
    toggleMatchBatch() {
      if (!this.batchSubmitting) this.matchBatch = this.matchBatch ? null : {content:'match', sources:[], steamid:''};
    },
    selectLibraryDemo(path) {
      if (this.libraryDraft?.commentaryOnly) return this.chooseCommentaryDemo(path);
      if (!this.libraryDraft) return this.pickDemo(path);
      if (!this.batchSubmitting) return this.toggleSource(path, this.libraryDraft);
    },
    editReel() { if (this.reel.sources.length) { this.libraryOpen = false; this.scrollContentTop(); } },
    get orderedLibrary() {
      const rows = this.demos.slice();
      for (const src of this.libraryDraft?.sources || []) {
        if (!rows.some(d => this.demoKey(d.path) === this.demoKey(src.path)))
          rows.push({path: src.path, name: src.path.split(/[\\/]/).pop(), map: src.info?.map_pretty, size: 0, mtime: 0});
      }
      if (!this.demoOrder.length) return rows;
      // Keep new maps in their server-provided slots (including new BO3 packs).
      const rank = this.orderRanks(this.demoOrder);
      const known = rows.filter(d => rank.has(this.demoKey(d.path))).sort((a,b) => rank.get(this.demoKey(a.path)) - rank.get(this.demoKey(b.path)));
      let index = 0;
      return rows.map(row => rank.has(this.demoKey(row.path)) ? known[index++] : row);
    },
    get libraryDemos() {
      const query = this.libraryQuery.trim().toLocaleLowerCase();
      if (!query) return this.orderedLibrary;
      return this.orderedLibrary.filter(d => [d.name, d.map, ...(d.archives || []), d.faceit ? 'FACEIT' : ''].join(' ').toLocaleLowerCase().includes(query));
    },
    orderRanks(paths) { return new Map(paths.map((path, i) => [this.demoKey(path), i])); },
    orderRows(list) { return list === 'library' ? this.libraryDemos : this.libraryDraft?.sources || []; },
    seriesMapLabel(path) {
      const number = this.demos.find(d => this.demoKey(d.path) === this.demoKey(path))?.map_number;
      return number ? this.t('seriesMap', {n:number}) : '';
    },
    alignSources(draft, rank, groupClips=true) {
      if (!draft?.sources.length) return;
      const key = row => rank.get(this.demoKey(row.path)) ?? rank.size;
      const ordered = draft.sources.slice().sort((a,b) => key(a) - key(b));
      if (ordered.some((row, i) => row !== draft.sources[i])) {
        draft.sources = ordered;
        // Sorting sources must preserve the user's choices and edits inside each match.
        if (groupClips && draft.items) draft.items = draft.items.slice().sort((a,b) => key(a) - key(b));
        if (groupClips && draft.order) draft.order = draft.order.slice().sort((a,b) => key(a) - key(b));
      }
    },
    setDemoOrder(paths) {
      this.demoOrder = paths;
      this.alignDraftsWithLibrary();
      // Serialize writes and keep the optimistic view independent of background state polling.
      this.orderSave = this.orderSave.then(() => this.post('/api/prefs', {demo_order:paths}))
        .catch(() => this.toast(this.t('orderSaveError')));
    },
    alignDraftsWithLibrary() {
      const drafts = new Set([this.reel, this.matchBatch, this.otherReel, this.coopDraft, this.standardDraft]);
      if (![...drafts].some(draft => draft?.sources?.length)) return;
      const rank = this.orderRanks(this.orderedLibrary.map(d => d.path));
      for (const draft of drafts) this.alignSources(draft, rank);
    },
    moveDemo(path, targetPath, list) {
      if (this.batchSubmitting) return;
      const visible = this.orderRows(list).map(d => this.demoKey(d.path));
      const from = visible.indexOf(this.demoKey(path)), to = visible.indexOf(this.demoKey(targetPath));
      if (from < 0 || to < 0 || from === to) return;
      const slots = new Set(visible);
      visible.splice(to, 0, visible.splice(from, 1)[0]);
      let index = 0;
      this.setDemoOrder(this.orderedLibrary.map(d => {
        const key = this.demoKey(d.path);
        return slots.has(key) ? visible[index++] : key;
      }));
    },
    shiftDemo(path, step, list, control) {
      const rows = this.orderRows(list);
      const index = rows.findIndex(d => this.demoKey(d.path) === this.demoKey(path));
      if (index < 0 || !rows[index + step]) return;
      const focused = document.activeElement === control;
      const row = control?.closest?.('[data-order-path]');
      this.landDemoRows(row ? this.orderRowElements(row) : [], () => this.moveDemo(path, rows[index + step].path, list), row);
      if (focused) this.$nextTick(() => {
        const next = control.disabled ? control.parentElement.querySelector('.order-grip') : control;
        next.focus();
      });
    },
    startDemoDrag(event, path, list) {
      if (this.orderDrag || (list !== 'sidebar' && this.batchSubmitting) || !event.isPrimary || event.button !== 0) return;
      const handle = event.currentTarget, row = handle.closest('[data-order-path]');
      const pane = list === 'sidebar' ? row.parentElement : handle.closest('main.content');
      const scroller = pane && pane.scrollHeight > pane.clientHeight ? pane :
        list === 'sidebar' ? handle.closest('.sidebar') : document.scrollingElement;
      handle.setPointerCapture(event.pointerId);
      this.orderDrag = {path, list, handle, row, scroller, id:event.pointerId, active:false,
        startX:event.clientX, startY:event.clientY, x:event.clientX, y:event.clientY, target:null, edge:null};
    },
    // --- a dragged match is picked up, the others make room, and it lands in its new slot ---
    orderRowElements(row) { return [...row.parentElement.children].filter(el => el.hasAttribute('data-order-path')); },
    liftDemoRow() {
      const drag = this.orderDrag;
      this.settleDemoRows();
      const rows = this.orderRowElements(drag.row), index = rows.indexOf(drag.row), scrollStart = drag.scroller.scrollTop;
      const slots = rows.map(el => { const box = el.getBoundingClientRect();
        return {top: box.top + scrollStart, height: box.height, left: box.left, width: box.width}; });
      const own = slots[index], next = slots[index + 1], previous = slots[index - 1];
      // How far the others move to make room: this row and the gap to its neighbour.
      const pitch = next ? next.top - own.top : previous ? own.top + own.height - previous.top - previous.height : own.height;
      // Frozen so the geometry stays plain data: it is read on every pointer move.
      const grid = drag.list === 'sidebar' && slots[0].top === slots[1]?.top;
      drag.lift = Object.freeze({rows, slots, index, pitch, scrollStart, grid});
      drag.row.dataset.orderLifted = 'held';
      drag.row.parentElement.dataset.orderSorting = '';
    },
    locateDemoDrop() {
      const drag = this.orderDrag, {rows, slots, index, pitch, scrollStart} = drag.lift;
      const own = slots[index], last = slots[slots.length - 1], reach = drag.list === 'sidebar' ? 4 : 10;
      const dy = Math.max(slots[0].top - own.top - reach, Math.min(last.top + last.height - own.top - own.height + reach,
        drag.y - drag.startY + drag.scroller.scrollTop - scrollStart));
      if (drag.lift.grid) {
        // The narrow layout runs across two columns. Drop into the cell under the pointer.
        const distance = s => Math.hypot(drag.x - s.left - s.width / 2, own.top + dy - s.top);
        const place = slots.reduce((best, s, i) => distance(s) < distance(slots[best]) ? i : best, index);
        rows.forEach((el, i) => {
          if (i === index) return;
          const dest = i < index && i >= place ? i + 1 : i > index && i <= place ? i - 1 : i;
          el.style.translate = dest === i ? '' : `${slots[dest].left - slots[i].left}px ${slots[dest].top - slots[i].top}px`;
        });
        const dx = Math.max(slots[0].left - own.left, Math.min(last.left - own.left, drag.x - drag.startX));
        drag.row.style.translate = `${dx}px ${dy}px`;
        drag.target = place === index ? null : rows[place].dataset.orderPath;
        return;
      }
      const across = drag.list === 'sidebar' ? 6 : 16;
      const dx = Math.max(-across, Math.min(across, (drag.x - drag.startX) * .2));
      const centre = own.top + own.height / 2 + dy;
      const place = slots.reduce((above, slot, i) => above + (i !== index && slot.top + slot.height / 2 < centre), 0);
      rows.forEach((el, i) => {
        if (i === index) return;
        const at = i < index ? i : i - 1;     // its position among the rows that stay down
        const shift = i < index && at >= place ? pitch : i > index && at < place ? -pitch : 0;
        el.style.translate = shift ? `0 ${shift}px` : '';
      });
      drag.row.style.translate = `${dx}px ${dy}px`;
      drag.target = place === index ? null : rows[place].dataset.orderPath;
      drag.edge = place < index ? 'before' : 'after';
    },
    // The rows glide from where they are on screen to where the list puts them after `change`.
    landDemoRows(rows, change, lifted) {
      this.settleDemoRows();
      const from = rows.map(el => el.getBoundingClientRect());
      for (const el of rows) { el.style.transition = 'none'; el.style.translate = ''; }
      change?.();
      this.$nextTick(() => {
        rows.forEach((el, i) => {
          const to = el.getBoundingClientRect();
          const dx = from[i].left + from[i].width / 2 - to.left - to.width / 2, dy = from[i].top + from[i].height / 2 - to.top - to.height / 2;
          if (Math.abs(dx) > .5 || Math.abs(dy) > .5) el.style.translate = `${dx}px ${dy}px`;
        });
        // A row moved with the keyboard or the arrows is lifted for its trip as well.
        if (lifted) { lifted.dataset.orderLifted = 'held'; lifted.parentElement.dataset.orderSorting = ''; }
        rows[0]?.getBoundingClientRect();     // the glide starts from there
        for (const el of rows) { el.style.transition = ''; el.style.translate = ''; }
        if (lifted) lifted.dataset.orderLifted = 'landing';
        this.orderLanding = Object.freeze({rows, lifted, sheet: rows[0]?.parentElement, timer: setTimeout(() => this.settleDemoRows(), 340)});
      });
    },
    settleDemoRows() {
      const landing = this.orderLanding;
      if (!landing) return;
      this.orderLanding = null;
      clearTimeout(landing.timer);
      for (const el of landing.rows) { el.style.transition = 'none'; el.style.translate = ''; }
      if (landing.lifted) delete landing.lifted.dataset.orderLifted;
      if (landing.sheet) delete landing.sheet.dataset.orderSorting;
      landing.rows[0]?.getBoundingClientRect();
      for (const el of landing.rows) el.style.transition = '';
    },
    trackDemoDrag(event) {
      const drag = this.orderDrag;
      if (drag?.id !== event.pointerId) return;
      drag.x = event.clientX; drag.y = event.clientY;
      if (!drag.active) {
        if (Math.hypot(drag.x - drag.startX, drag.y - drag.startY) < 5) return;
        drag.active = true;
        this.liftDemoRow();
      }
      this.locateDemoDrop();
      if (!this.orderScrollFrame) this.scrollDemoDrag(performance.now());
    },
    scrollDemoDrag(previous) {
      const drag = this.orderDrag;
      const bounds = drag.scroller.getBoundingClientRect();
      const top = Math.max(0, bounds.top), bottom = Math.min(innerHeight, bounds.bottom);
      const up = drag.y - top, down = bottom - drag.y;
      const speed = Math.max(0, 1 - Math.max(0, Math.min(up, down)) / 52);
      if (!speed) return;
      this.orderScrollFrame = requestAnimationFrame(now => {
        this.orderScrollFrame = 0;
        if (!this.orderDrag?.active) return;
        const before = drag.scroller.scrollTop;
        drag.scroller.scrollTop += (up < down ? -1 : 1) * speed * Math.min(32, now - previous);
        this.locateDemoDrop();
        if (drag.scroller.scrollTop !== before) this.scrollDemoDrag(now);
      });
    },
    orderDropEdge(list, path) {
      const drag = this.orderDrag;
      return drag?.list === list && drag.target === path && path !== drag.path ? drag.edge : null;
    },
    finishDemoDrag(event) {
      const drag = this.orderDrag;
      if (drag?.id !== event.pointerId) return;
      if (drag.active) {
        drag.x = event.clientX; drag.y = event.clientY;
        this.locateDemoDrop();
      }
      const target = drag.active ? drag.target : null;
      this.cancelDemoDrag(null, target && (() => drag.list === 'sidebar'
        ? this.moveMode(drag.path, target) : this.moveDemo(drag.path, target, drag.list)));
    },
    cancelDemoDrag(event, change) {
      const drag = this.orderDrag;
      if (!drag || (event?.pointerId != null && event.pointerId !== drag.id)) return;
      this.orderDrag = null;
      cancelAnimationFrame(this.orderScrollFrame);
      this.orderScrollFrame = 0;
      if (drag.handle.hasPointerCapture(drag.id)) drag.handle.releasePointerCapture(drag.id);
      if (drag.active) this.landDemoRows(drag.lift.rows, change, drag.row);
    },
    sourceLabel(x) { return x.info?.map_pretty || this.niceDemoName(this.demos.find(d => d.path === x.path) || { path: x.path }) || x.path.split(/[\\/]/).pop(); },
    sourceFilename(path, sources=this.reel.sources, displayName="") {
      const name = path.split(/[\\/]/).pop();
      const key = name.toLowerCase();
      if (this.demoNamePaths && sources === this.demos) {
        const unique = this.demoNamePaths.get(key);
        return unique !== undefined && unique !== path ? path : displayName || name;
      }
      const duplicate = sources.some(s => s.path !== path && s.path.split(/[\\/]/).pop().toLowerCase() === key);
      return duplicate ? path : displayName || name;
    },
    sourceSub(x, sources=this.reel.sources) {
      if (x.loading) return this.t("reading");
      const d = this.demos.find(d => d.path === x.path);
      return [this.sourceFilename(x.path, sources), d?.score, d?.mtime && this.ago(d.mtime)].filter(Boolean).join(" · ");
    },
    // --- highlight reel ---
    openReel(fromMatch, content = 'kills') {
      this.page = '';
      this.utilityOpen = this.executeOpen = false;
      this.closeVideo();
      this.videosOpen = false;
      this.settingsOpen = false;
      this.leaveInspection();
      this.reelOpen = true; this.showRun = false; this.setupOpen = false;
      const commentary = content === 'commentary';
      if (commentary || this.reel.commentaryOnly) this.switchCommentaryDraft(commentary);
      if (fromMatch && this.demo && this.player) {
        if (this.reel.content === 'coop') { this.coopDraft = this.reel; this.otherReel = null; }
        this.reel = { title: "", titleEdited: false, mode: "same", content: "kills", steamid: this.player.steamid, items: [], reordered: false,
                      ...(commentary ? {commentaryOnly:true} : {}),
                      sources: [{ path: this.demo.path, info: this.demo, loading: false, error: "", steamid: this.player.steamid }], weapons: [], traits: [] };
      }
      if (commentary && fromMatch) this.recompute();
      else if (!commentary && (fromMatch || this.reel.content !== content)) this.setReelContent(content);
      this.libraryOpen = !fromMatch && !this.reel.sources.length;
      this.scrollContentTop();
    },
    demoKey(path) {
      const key = this.folderKey(path);
      return this.demoAliases[key] || key;
    },
    reelSrc(path, draft=this.reel) { return draft?.sources.find(x => this.demoKey(x.path) === this.demoKey(path)); },
    get reelRows() {
      const rows = this.demos.map(d => ({ path: d.path, label: d.map || this.niceDemoName(d), sub: [d.score, this.ago(d.mtime)].filter(Boolean).join("  ") }));
      for (const x of this.reel.sources)
        if (!rows.some(r => r.path === x.path)) rows.unshift({ path: x.path, label: x.info?.map_pretty || x.path.split(/[\\/]/).pop(), sub: "" });
      return rows;
    },
    async toggleSource(path, draft=this.reel) {
      const have = this.reelSrc(path, draft);
      if (!have) return this.addSources([path], draft);
      draft.sources = draft.sources.filter(x => x !== have);
      if (draft === this.reel) this.recompute([have.path]);
      if (draft === this.reel && draft.commentaryOnly) this.openLibrary();
    },
    async addSources(paths, draft) {
      const added = [];
      const rank = this.orderRanks(this.orderedLibrary.map(d => d.path));
      const position = path => rank.get(this.demoKey(path)) ?? rank.size;
      for (const path of paths.slice().sort((a,b) => position(a) - position(b))) {
        if (this.reelSrc(path, draft)) continue;
        if (draft.commentaryOnly && draft.sources.length) break;
        if (draft.sources.length >= this.matchSelectionLimit) {
          this.toast(this.t('selectionFull', {n: this.matchSelectionLimit}));
          break;
        }
        draft.sources.push({path, info:null, loading:true, error:"", steamid:draft.steamid});
        added.push(draft.sources.at(-1));
      }
      this.alignSources(draft, rank, false);
      await Promise.all(added.map(src => this.inspectReelSource(src, draft)));
    },
    inspectReelSource(src, draft=this.reel) {
      const request = ++this.reelRequest;
      src.request = request; src.loading = true; src.error = "";
      const current = () => src.request === request && draft.sources.includes(src)
        && (draft.content !== 'match' || draft === this.matchBatch);
      // Each uncached read starts a full demo-parser process. Keep only one in flight.
      const read = async () => {
        if (!current()) return;
        try {
          const body = {path:src.path};
          if (draft.content === 'coop') body.coop = true;
          const info = await this.post("/api/inspect", body);
          if (!current()) return;
          src.info = info;
          if (draft.content !== 'match') {
            const players = this.playersFor(draft.sources);
            if (!players.some(p => p.steamid === draft.steamid)) draft.steamid = players[0]?.steamid || "";
          }
          if (!this.playerIn(info, src.steamid))
            src.steamid = this.playerIn(info, draft.steamid) ? draft.steamid : "";
        } catch (e) {
          if (!current()) return;
          src.error = e.message === "not_a_demo" ? this.t("notDemo") : e.message;
        }
        src.loading = false;
        if (draft === this.reel) this.recompute([src.path]);
        else if (draft.content !== 'match') (draft.pendingSources ||= []).push(src.path);
        if (!draft.sources.some(s => s.loading)) this.loadDemos();
      };
      const task = this.inspectionQueue.then(read);
      this.inspectionQueue = task.catch(() => {});
      return task;
    },
    playersOf(info) { return (info?.teams || []).flatMap(t => t.players); },
    playerIn(info, sid) { return this.playersOf(info).find(p => p.steamid === sid); },
    get reelPlayers() { return this.playersFor(this.reel.sources); },
    get reelMatchCount() { return new Set(this.reel.items.map(i => i.path)).size; },
    playersFor(sources) {
      const m = new Map();
      for (const x of sources) for (const p of this.playersOf(x.info)) {
        const e = m.get(p.steamid) || { steamid: p.steamid, name: p.name, n: 0, k: 0 };
        e.n += 1; e.k += p.k || 0; m.set(p.steamid, e);
      }
      return [...m.values()].sort((a, b) => b.n - a.n || b.k - a.k);
    },
    srcPlayerId(x) { return this.reel.mode === "same" ? this.reel.steamid : x.steamid; },
    setMode(m) { this.reel.mode = m; for (const x of this.reel.sources) if (!x.steamid) x.steamid = this.playerIn(x.info, this.reel.steamid) ? this.reel.steamid : ""; this.recompute(); },
    setReelContent(content) {
      if (content === 'commentary') return this.openReel(false, content);
      if (this.reel.commentaryOnly) {
        this.switchCommentaryDraft(false);
        if (this.reel.content === content) return;
      }
      // Keep clutch cuts, teammates and pending inspections in their own draft.
      if (content === 'coop' && this.reel.content !== content) {
        this.otherReel = this.reel;
        this.reel = this.coopDraft || {...this.otherReel, title:'', titleEdited:false,
          autoDirector:true, items:[], weapons:[], traits:[], pendingSources:[], sources:this.otherReel.sources.map(x => ({...x, loading:false, error:""}))};
      } else if (content !== 'coop' && this.reel.content === 'coop' && this.otherReel) {
        this.coopDraft = this.reel;
        this.reel = this.otherReel; this.otherReel = null;
        if (this.reel.content === content) {
          if (this.reel.pendingSources?.length) this.recompute(this.reel.pendingSources);
          this.reel.pendingSources = [];
          return;
        }
      }
      this.reel.content = content;
      if (content === 'coop' && !this.reelPlayers.some(p=>p.steamid === this.reel.steamid))
        this.reel.steamid = this.reelPlayers[0]?.steamid || '';
      this.reel.pendingSources = [];
      this.recompute();
      if (content === 'coop')
        return Promise.all(this.reel.sources.filter(src => !src.loading && !src.error && src.info?.coop_version !== 2)
          .map(src => this.inspectReelSource(src)));
    },
    setCoopDirector(auto) {
      this.reel.autoDirector = auto;
      this.recompute();
    },
    victimKey(path, attacker, tick, victim) {
      return JSON.stringify([String(path).replaceAll("\\", "/").toLowerCase(), String(attacker), Number(tick), String(victim)]);
    },
    coopTeammates(src) {
      const primary = this.srcPlayerId(src);
      const ids = new Set((src.info?.coop_rounds || []).filter(r => r.players.includes(primary)).flatMap(r => r.players));
      return this.playersOf(src.info).filter(p => p.steamid !== primary && ids.has(p.steamid));
    },
    toggleCoopRound(candidate) {
      const index = this.reel.items.findIndex(c => c.key === candidate.key);
      if (index >= 0) this.removeReelItem(index);
      else {
        this.reel.items = this.reel.items.filter(c => c.round !== candidate.round || c.path !== candidate.path);
        this.addReelItem({...candidate, switches:[], cutSeconds:'', cutPlayer:candidate.teammate,
          replayKeys:candidate.clutchRound.kills.map(e => this.victimKey(candidate.path,e.attacker,e.tick,e.victim))});
      }
      this.recompute();
    },
    coopBothAliveEnd(item) {
      const round = item.clutchRound;
      return Math.min(round.end_tick, ...Object.values(round.deaths));
    },
    coopOffset(item,tick) {
      const tenths = Math.round((tick - item.clutchRound.start_tick) * 10 / item.tickrate);
      return this.clock(Math.floor(tenths / 10)) + (tenths % 10 ? '.' + tenths % 10 : '');
    },
    coopCutTick(item) {
      if (item.cutSeconds === '' || item.cutSeconds == null) return null;
      const {clutchRound:r,tickrate} = item;
      const tick = r.start_tick + Math.round(Number(item.cutSeconds) * tickrate);
      if (!Number.isSafeInteger(tick) || tick <= r.start_tick || tick >= this.coopBothAliveEnd(item)) return null;
      if (item.switches.some(([at])=>at === tick)) return null;
      const before = item.switches.filter(([at])=>at < tick).at(-1);
      return (before?.[1] || item.steamid) !== item.cutPlayer ? tick : null;
    },
    addCoopCut(item) {
      const tick = this.coopCutTick(item);
      if (tick === null) return;
      item.switches.push([tick,item.cutPlayer]);
      item.switches.sort((a,b)=>a[0]-b[0]);
      item.cutPlayer = item.cutPlayer === item.teammate ? item.steamid : item.teammate;
      item.cutSeconds = '';
    },
    get chronologicalReel() { return this.reel.content !== "kills"; },
    get reelContentHelp() {
      if (this.weaponFiltered) {
        if (this.reel.commentaryOnly) return this.t('commentaryWeaponHelp');
        if (this.reel.content === 'kills_deaths') return this.t('weaponDeathsHelp');
        if (this.reel.content === 'kills') return this.t('weaponHighlightsHelp');
        if (this.reel.content === 'kill_events') return this.t('weaponEventsHelp');
      }
      if (this.reel.commentaryOnly) return this.t('commentaryOrderHelp');
      if (this.reel.content === "kills") return this.t("reelItemsHelp");
      if (this.reel.content === "duel") return this.lang === "zh"
        ? "只收录双方互相击杀的交手，每次先 A 后 B，按回合排列；只列出有交手的敌方选手，队伍无法确认时不能录。"
        : "Only mutual-kill encounters, each A then B in round order. Opponents need confirmed enemy encounters.";
      return this.t(this.reel.content === "kills_deaths" ? "modeKillsDeathsHelp" : "modeKillsHelp");
    },
    duelOpponents(x) {
      const sid = this.srcPlayerId(x), ids = new Set();
      for (const e of x.info?.duels || []) {
        if (e.attacker === sid) ids.add(e.victim);
        if (e.victim === sid) ids.add(e.attacker);
      }
      return this.playersOf(x.info).filter(p => p.steamid !== sid && ids.has(p.steamid));
    },
    swapDuel(x) {
      if (!x.opponent) return;
      const first = this.srcPlayerId(x), second = x.opponent;
      // Per-demo identities allow other selected demos to keep their own pair.
      for (const s of this.reel.sources) s.steamid = this.srcPlayerId(s);
      this.reel.mode = "each"; x.steamid = second; x.opponent = first; this.recompute();
    },
    sortReelItems(items) {
      const rank = new Map(this.reel.sources.map((x, i) => [x.path, i]));
      return items.sort((a, b) => (rank.get(a.path) - rank.get(b.path)) || a.round - b.round);
    },
    // A filter can hide a clip without removing its place in the user's order.
    // Each key includes the demo and player. Commentary has its own draft.
    rememberReelOrder() {
      const rows = this.reel.items.map(({key,path}) => ({key,path})), visible = new Set(rows.map(r => r.key));
      let i = 0;
      const prior = (this.reel.order || []).map(row => visible.has(row.key) ? rows[i++] : row);
      this.reel.order = prior.concat(rows.slice(i));
      this.reel.reordered = true;
    },
    restoreReelOrder(items) {
      const ranks = new Map((this.reel.order || []).map((row,i) => [row.key,i]));
      const ordered = items.filter(c => ranks.has(c.key)).sort((a,b) => ranks.get(a.key) - ranks.get(b.key));
      this.reel.reordered = ordered.length > 0;
      return this.addHighlights(ordered, items.filter(c => !ranks.has(c.key)), this.reel.reordered);
    },
    addHighlights(kept, additions, keepEdits) {
      if (this.reel.commentaryOnly) {
        const items = kept.concat(additions);
        return keepEdits ? items : this.sortReelItems(items);
      }
      const rank = new Map(this.reel.sources.map((s, i) => [s.path, i]));
      if (!keepEdits) return kept.concat(additions).sort((a,b) => rank.get(a.path) - rank.get(b.path) || a.score - b.score);
      // A late inspection can add rounds after the user rearranged existing clips.
      // Insert each new group without sorting the clips the user already placed.
      const items = kept.slice();
      for (const source of this.reel.sources) {
        const group = additions.filter(i => i.path === source.path).sort((a,b) => a.score - b.score);
        if (!group.length) continue;
        const last = items.findLastIndex(i => rank.get(i.path) <= rank.get(source.path));
        items.splice(last + 1, 0, ...group);
      }
      return items;
    },
    // every round of the chosen player(s) in the chosen demos, whatever the filters
    get allCandidates() {
      const out = [];
      for (const x of this.reel.sources) {
        if (this.reel.content === 'coop' && this.reel.autoDirector) {
          for (const r of x.info?.coop_rounds || []) {
            const main = this.playerIn(x.info,r.primary);
            if (!main) continue;
            const mate = this.playerIn(x.info,r.teammate);
            out.push({key:JSON.stringify([x.path,'auto',main.steamid,r.teammate,r.round]), path:x.path,
              steamid:main.steamid, name:main.name, teammate:mate?.steamid || '', teammate_name:mate?.name || '',
              round:r.round, mode:'coop', auto_director:true, clutchRound:r, tickrate:x.info.tickrate});
          }
          continue;
        }
        const p = this.playerIn(x.info, this.srcPlayerId(x));
        if (!p) continue;
        if (this.reel.content === 'coop') {
          const mate = this.playerIn(x.info,x.teammate);
          if (!mate) continue;
          for (const r of x.info.coop_rounds || []) {
            if (!r.players.includes(p.steamid) || !r.players.includes(mate.steamid)) continue;
            out.push({key:JSON.stringify([x.path,p.steamid,mate.steamid,r.round]), path:x.path,
              steamid:p.steamid, teammate:mate.steamid, teammate_name:mate.name, name:p.name,
              round:r.round, mode:'coop', clutchRound:{...r,kills:r.kills.filter(e => e.tick >= r.start_tick)},
              tickrate:x.info.tickrate});
          }
          continue;
        }
        if (this.reel.content === "duel") {
          const opponent = this.playerIn(x.info, x.opponent);
          if (!opponent) continue;
          const encounters = (x.info?.duels || []).filter(e =>
            (e.attacker === p.steamid && e.victim === opponent.steamid) ||
            (e.attacker === opponent.steamid && e.victim === p.steamid));
          for (const round of [...new Set(encounters.map(e => e.round))].sort((a,b)=>a-b)) {
            out.push({ key: `${x.path}|${p.steamid}|${opponent.steamid}|${round}`, path: x.path,
              map: x.info.map_pretty, steamid: p.steamid, opponent: opponent.steamid,
              name: `${p.name} → ${opponent.name}`, round, k: encounters.filter(e=>e.round===round).length,
              hs:0, clutch:0, score:0, mode:"duel" });
          }
          continue;
        }
        // An empty list (older versions saved one when the demo had no player table) is not "no kills".
        ((this.chronologicalReel && p.rounds_event_k?.length ? p.rounds_event_k : null) || p.rounds_k || []).forEach((k, i) => {
          const hs = p.rounds_hs?.[i] || 0, c = p.rounds_clutch?.[i] || 0;
          out.push({ key: x.path + "|" + p.steamid + "|" + (i + 1), path: x.path, map: x.info.map_pretty, steamid: p.steamid,
                     name: p.name, round: i + 1, k, hs, died: !!p.rounds_died?.[i], mode: this.reel.content,
                     seen: p.rounds_event_k?.length ? p.rounds_event_k[i] > 0 : k > 0,   // a kill in the player's own view
                     clutch: c, score: k * 10 + hs + (c ? 25 * c : 0) });
        });
      }
      return out;
    },
    get reelCandidates() { return this.allCandidates.map(c => this.filteredCandidate(c)); },
    // The same round with only the kills the filters keep.
    filteredCandidate(item) {
      if (item.mode === 'coop' || !this.killFiltered) return item;
      if (this.weaponFiltered) {
        const {groups, skipped} = this.weaponGroups(item);
        const events = groups.flatMap(g => g.events);
        const kills = events.filter(e => e.attacker === item.steamid && e.victim !== item.steamid);
        const k = item.mode === 'duel' ? events.length : kills.length, hs = kills.filter(e => e.headshot).length;
        return {...item, k, hs, skipped, ownKills:kills.length, died:events.some(e => e.victim === item.steamid),
          seen:k > 0, score:k * 10 + hs + (item.clutch || 0) * 25};
      }
      const events=this.itemEvents(item), kills=events.filter(e=>e.attacker===item.steamid && e.victim!==item.steamid);
      return {...item,k:item.mode==='duel'?events.length:kills.length,hs:kills.filter(e=>e.headshot).length,
        died:events.some(e=>e.victim===item.steamid)};
    },
    roundTotals(player, rounds) {
      return [...new Set(rounds)].reduce((sum, round) => ({
        kills: sum.kills + (player?.rounds_k?.[round - 1] || 0),
        deaths: sum.deaths + (player?.rounds_died?.[round - 1] ? 1 : 0)
      }), {kills:0, deaths:0});
    },
    get matchTotals() { return this.roundTotals(this.player, this.customRounds ? this.chosenRounds : this.roundList); },
    get reelTotals() {
      const totals = new Map(), seen = new Set();
      const add = (player, count) => {
        if (!player) return;
        const row = totals.get(player.steamid) || {steamid:player.steamid,name:player.name,kills:0,deaths:0};
        row.kills += count.kills; row.deaths += count.deaths; totals.set(player.steamid, row);
      };
      for (const item of this.reel.items) {
        const key = `${item.path}|${item.steamid}|${item.opponent || ''}|${item.round}`;
        if (seen.has(key)) continue;
        seen.add(key);
        const source = this.reel.sources.find(x => x.path === item.path);
        const player = this.playerIn(source?.info, item.steamid);
        if (this.weaponFiltered) {
          const events = this.itemEvents(item);
          const kills = events.filter(e => e.attacker === item.steamid && e.victim !== item.steamid).length;
          const deaths = events.filter(e => e.victim === item.steamid).length;
          add(player, {kills, deaths});
          if (this.reel.content === 'duel') add(this.playerIn(source?.info, item.opponent), {kills:deaths,deaths:kills});
          continue;
        }
        if (this.reel.content !== 'duel') { add(player, this.roundTotals(player, [item.round])); continue; }
        const opponent = this.playerIn(source?.info, item.opponent);
        const events = (source?.info?.duels || []).filter(e => e.round === item.round &&
          ((e.attacker === item.steamid && e.victim === item.opponent) ||
           (e.attacker === item.opponent && e.victim === item.steamid)));
        const kills = events.filter(e => e.attacker === item.steamid).length;
        add(player, {kills, deaths:events.length-kills});
        add(opponent, {kills:events.length-kills,deaths:kills});
      }
      return [...totals.values()];
    },
    recompute(changedPaths=null) {
      if (this.reel.commentaryOnly) return this.recomputeCommentary();
      for (const x of this.reel.sources) {
        if (this.reel.content === "duel" && !this.duelOpponents(x).some(p => p.steamid === x.opponent)) x.opponent = "";
        if (this.reel.content === 'coop' && !this.coopTeammates(x).some(p => p.steamid === x.teammate)) x.teammate = '';
      }
      if (this.reel.content === 'coop') {
        const keys = new Set(this.reelCandidates.map(c => c.key));
        this.reel.items = this.reel.items.filter(c => keys.has(c.key));
      } else {
        // A new or removed source must not reset hand-picked rounds in other matches.
        const changed = changedPaths && new Set(changedPaths);
        const kept = changed ? this.reel.items.filter(c => !changed.has(c.path)) : [];
        const picks = new Map(this.reel.sources.map(x => [x.path, this.pickedRounds(x)]));
        const chosen = this.reelCandidates.filter(c => (!changed || changed.has(c.path)) && this.canRecord(c) &&
          (picks.get(c.path)?.includes(c.round) ?? (this.killFiltered || this.suggested(c))));
        const items = kept.concat(chosen);
        this.reel.items = this.chronologicalReel ? this.sortReelItems(items) : this.restoreReelOrder(items);
      }
      if (this.chronologicalReel) this.reel.reordered = false;
      this.nameReel();
    },
    // The title follows the player and the mode until the user writes one.
    nameReel() {
      if (!this.reel.titleEdited) {
        const names = [...new Set(this.reel.items.map(i => i.name))];
        const one = names.length === 1 ? names[0] : (this.reel.mode === "same" ? this.reelPlayers.find(p => p.steamid === this.reel.steamid)?.name : "");
        const label = this.t(this.currentReelMode.label);
        const matchCount = this.reelMatchCount;
        if (this.reel.content === 'coop' && matchCount > 1) {
          this.reel.title = this.t('demoCount', {n:matchCount}) + ' · ' + label;
          return;
        }
        if (this.reel.content === 'coop' && this.reel.autoDirector) {
          const players = [...new Set(this.reel.items.flatMap(i => [i.name,i.teammate_name]).filter(Boolean))];
          this.reel.title = [...players, label].join(' · ');
          return;
        }
        const mate = this.reel.content === 'coop' ? this.reelSrc(this.reel.items[0]?.path) || this.reel.sources[0] : null;
        const pair = mate && this.playerIn(mate.info,mate.teammate);
        this.reel.title = [one,pair?.name].filter(Boolean).join(' & ') + (one ? ' ' : '') + label;
      }
    },
    get reelOthers() {
      if (this.reel.content === 'coop' || this.reel.commentaryOnly) return [];
      const inReel = new Set(this.reel.items.map(i => i.key));
      return this.reelCandidates.filter(c => !inReel.has(c.key) && this.canRecord(c));
    },
    // A round without the events this mode shows has nothing to record.
    hasEvents(c) {
      return this.chronologicalReel ? c.mode === "duel" || c.k > 0 || (c.mode === "kills_deaths" && !!c.died)
        : c.seen || c.clutch > 0;
    },
    canRecord(c) {
      if (this.weaponSelectionEmpty) return false;
      if (this.weaponFiltered) return c.ownKills == null ? this.weaponMatch(c) : c.k > 0;
      if (this.reel.commentaryOnly) return true;
      return this.weaponMatch(c) && this.hasEvents(c);
    },
    // The rounds PovForge puts in by itself: every one with events, or the best for highlights.
    suggested(c) {
      if (this.reel.commentaryOnly) return false;
      return this.hasEvents(c) && (this.chronologicalReel || c.k >= this.cutRules.highlight_kills || c.clutch >= 1);
    },
    // --- rounds picked by hand ---
    // Kept with the match for one mode and player (a duel: both players, in either order).
    // The filters only hide picked rounds; another mode or player starts from its own choice.
    pickKey(x) {
      const players = this.reel.content === 'duel' ? [this.srcPlayerId(x), x.opponent].sort() : [this.srcPlayerId(x)];
      return [this.reel.content, ...players].join('|');
    },
    pickedRounds(x) { return x.picks?.[this.pickKey(x)] || null; },   // null: PovForge chooses
    setPickedRounds(x, rounds) { x.picks = {...x.picks, [this.pickKey(x)]: rounds && [...new Set(rounds)]}; },
    // What is chosen in a match, with the rounds the filters hide at the moment.
    chosenIn(x) {
      return this.pickedRounds(x) || this.allCandidates.filter(c => c.path === x.path && this.suggested(c))
        .concat(this.reel.items.filter(i => i.path === x.path)).map(c => c.round);
    },
    notePick(c, on) {
      const x = this.reel.content !== 'coop' && this.reel.sources.find(s => s.path === c.path);
      if (x) this.setPickedRounds(x, on ? [...this.chosenIn(x), c.round] : this.chosenIn(x).filter(r => r !== c.round));
    },
    toggleReelRound(c) {
      const i = this.reel.items.findIndex(item => item.key === c.key);
      if (i >= 0) this.removeReelItem(i); else this.addReelItem(c);
    },
    pickReelRounds(grid, which) {
      const x = grid.source;
      if (which === 'all' && !this.chronologicalReel) {
        // The clips already there keep the order the user gave them.
        const added = grid.rounds.filter(r => r.usable && !r.on).map(r => r.c);
        this.setPickedRounds(x, [...this.chosenIn(x), ...added.map(c => c.round)]);
        this.reel.items = this.addHighlights(this.reel.items, added, this.reel.reordered);
        if (this.reel.commentaryOnly && this.weaponFiltered) return this.recompute();
        this.nameReel();
        return;
      }
      if (!this.chronologicalReel && this.reel.order) {
        const reset = new Set(grid.rounds.map(r => r.c?.key));
        this.reel.order = this.reel.order.filter(row => !reset.has(row.key));
      }
      // In the other modes PovForge's own choice is every round with events.
      this.setPickedRounds(x, which === 'none' ? [] : null);
      this.recompute([x.path]);
    },
    // One grid of rounds per match, like the whole-match page.
    get reelGrids() {
      if (this.reel.content === 'coop') return [];
      const inReel = new Set(this.reel.items.map(i => i.key)), byPath = new Map();
      for (const c of this.allCandidates) {
        if (!byPath.has(c.path)) byPath.set(c.path, new Map());
        byPath.get(c.path).set(c.round, c);
      }
      return this.reel.sources.filter(x => byPath.has(x.path)).map(x => {
        const found = byPath.get(x.path), player = this.playerIn(x.info, this.srcPlayerId(x));
        const rounds = Array.from({length: Math.max(x.info?.rounds || 0, ...found.keys())}, (_, i) => {
          const all = found.get(i + 1);
          const projected = this.reel.commentaryOnly && this.weaponFiltered && this.reel.commentaryPreview?.get(all?.key);
          const c = projected || (all && this.filteredCandidate(all));
          // A duel's marks always describe player A, even when B won the encounter.
          if (this.weaponFiltered || this.weaponSelectionEmpty) {
            const usable = !!c && (c.pending || !!c.broadcastEvents || this.canRecord(c));
            const matched = this.reel.broadcastHits?.get(i + 1);
            return {round:i + 1, c, matched, k:matched ?? (usable ? c.ownKills : 0), died:usable && c.died,
              usable, on:usable && inReel.has(c.key)};
          }
          const k = !all ? 0 : all.mode !== 'duel' ? all.k : x.info.duels.filter(e =>
            e.round === i + 1 && e.attacker === all.steamid && e.victim === all.opponent).length;
          return {round: i + 1, c, k, died: !!player.rounds_died?.[i], usable: !!c && this.canRecord(c), on: !!c && inReel.has(c.key)};
        });
        // Two matches can share the map and the player: the file name and score tell them apart.
        const detail = [player.name, this.reel.sources.length > 1 && this.sourceSub(x)].filter(Boolean).join(' · ');
        return {path: x.path, source: x, detail, rounds, byHand: !!this.pickedRounds(x),
          usable: rounds.filter(r => r.usable).map(r => r.round), count: rounds.filter(r => r.on).length};
      });
    },
    reelRoundTitle(r) {
      if (r.c?.pending) return this.t('commentaryPending');
      if (r.c?.broadcastEvents) return this.commentaryHitLabel(r.c.anchor, r.c.broadcastEvents);
      if (r.matched) return this.t('commentaryMatchedRound', {r:r.round,n:r.matched});
      if (!r.usable && r.c?.skipped) return this.t('weaponConflictRound', {r:r.round});
      if (!r.usable) return this.t(this.weaponSelectionEmpty || (r.c && this.killFiltered) ? 'roundFiltered' : 'roundNoEvents', {r: r.round});
      if (r.c.mode === 'duel') return this.t('roundN', {r: r.round}) + ' · ' + this.tagOf(r.c);
      return this.t('roundTip', {r: r.round, k: r.k, d: r.died ? this.t('roundTipDied') : ''});
    },
    addReelItem(c) {
      this.notePick(c, true);
      const items = this.reel.items;
      if (this.chronologicalReel) { items.push(c); this.sortReelItems(items); }
      else this.reel.items = this.addHighlights(items, [c], this.reel.reordered);
      if (this.reel.commentaryOnly && this.weaponFiltered) return this.recompute();
      this.nameReel();
    },
    removeReelItem(i) {
      if (this.reel.items[i]) this.notePick(this.reel.items[i], false);
      this.reel.items.splice(i, 1);
      if (this.reel.commentaryOnly && this.weaponFiltered) return this.recompute();
      if (this.reel.commentaryOnly && !this.reel.items.length) this.reel.reordered = false;
      this.nameReel();
    },
    moveReelItem(i, d) {
      if (this.chronologicalReel) return;
      const j = i + d, items = this.reel.items;
      if (j < 0 || j >= items.length) return;
      [items[i], items[j]] = [items[j], items[i]]; this.rememberReelOrder();
      if (this.reel.commentaryOnly && this.weaponFiltered) this.recompute();
    },
    dropAt(i) {
      if (this.chronologicalReel) return;
      const from = this.dragFrom; this.dragFrom = null;
      if (from === null || from === i) return;
      const [it] = this.reel.items.splice(from, 1); this.reel.items.splice(i, 0, it); this.rememberReelOrder();
      if (this.reel.commentaryOnly && this.weaponFiltered) this.recompute();
    },
    tagOf(c) {
      if (c.broadcastEvents) return this.t('commentaryHits', {n:c.broadcastEvents.length});
      if (c.mode === "duel") return this.lang === "zh" ? `${c.k} 次交手 · A → B` : `${c.k} encounters · A → B`;
      const zh = this.lang === "zh", names = zh ? { 2: "双杀", 3: "三杀", 4: "四杀", 5: "ACE" } : { 2: "2K", 3: "3K", 4: "4K", 5: "ACE" };
      const parts = [];
      if (c.k >= 2) parts.push(names[Math.min(c.k, 5)]); else if (c.k === 1) parts.push(this.t("kills1", { n: 1 }));
      if (c.clutch) parts.push(this.t("tagClutch", { n: c.clutch }));
      if (c.mode === "kills_deaths" && c.died) parts.push(zh ? "阵亡" : "Death");
      return parts.join("  ");
    },
    reelSeconds(items) { return this.reelEstimate.seconds == null ? '—' : Math.round(this.reelEstimate.seconds); },
    // Finished videos are separate from Demo selection and the transient queue.
    async loadVideos() {
      const request = ++this.videosRequest;
      this.videosLoading = true;
      try {
        const data = await this.get('/api/library', 30000);
        if (request !== this.videosRequest) return;
        if (data.error) throw new Error(data.error);
        const next = data.items || [];
        if (!sameSnapshot(this.libraryVideos, next)) this.libraryVideos = next;
        this.videoFreeBytes = data.free_bytes;
        this.videosError = '';
      } catch (e) {
        if (request === this.videosRequest) this.videosError = e.name === 'AbortError' ? this.t('libraryTimeout') : e.message;
      } finally {
        if (request === this.videosRequest) this.videosLoading = this.videosBusy = false;
      }
    },
    async openVideos(folder = null) {
      this.page = '';
      this.leaveInspection(); this.settingsOpen = false; this.showRun = false; this.videosOpen = true;
      if (folder !== null) this.videoFolder = folder;
      this.videoFoldersOpen = true;
      this.videosBusy = true; this.videosError = ''; this.scrollContentTop();
      await this.loadVideos();
    },
    modeName(mode) {
      if (mode === 'utility') return this.t('modeUtility');
      if (mode === 'execute') return this.t('modeExecute');
      return mode === 'match' ? this.t('modeMatch') : this.reelModes.some(m => m.value === mode)
        ? this.t(this.reelModes.find(m => m.value === mode).label) : (this.lang === 'zh' ? '已有视频' : 'Existing video');
    },
    folderKey(path) { return String(path || '').replace(/\\/g, '/').replace(/\/+$/, '').toLowerCase(); },
    videoParent(path) { return String(path || '').replace(/\\/g, '/').replace(/\/[^/]*$/, ''); },
    get videoFolders() {
      const folders = new Map();
      const add = path => {
        if (!path) return null;
        const key = this.folderKey(path);
        if (!folders.has(key)) folders.set(key, {path, name:String(path).replace(/\\/g,'/').replace(/\/+$/,'').split('/').pop(), count:0});
        return folders.get(key);
      };
      for (const f of Object.values(this.prefs.player_folders || {})) add(this.folderPath(f));
      for (const v of this.libraryVideos) {
        const folder = add(this.videoParent(v.path));
        if (folder) folder.count++;
      }
      return [...folders.values()].sort((a,b) => a.name.localeCompare(b.name) || a.path.localeCompare(b.path));
    },
    get selectedVideoFolder() { return this.videoFolders.find(f => this.folderKey(f.path) === this.folderKey(this.videoFolder)); },
    videoInView(v) {
      const query = this.videoQuery.trim().toLocaleLowerCase();
      return (!this.videoFolder || this.folderKey(this.videoParent(v.path)) === this.folderKey(this.videoFolder)) &&
        (!query || [v.name, ...(v.players || []), ...(v.maps || [])].join(' ').toLocaleLowerCase().includes(query));
    },
    get filteredVideos() {
      return this.libraryVideos.filter(v => (this.videoMode === 'all' || this.videoModeKey(v) === this.videoMode) && this.videoInView(v));
    },
    videoModeKey(v) { return ['match', 'utility', 'execute', ...this.reelModes.map(m => m.value)].includes(v.mode) ? v.mode : 'unknown'; },
    // Mode chips for the library: every mode present in the current folder/search,
    // in sidebar order, with counts. The selected mode stays visible even at zero.
    get videoModeChips() {
      const counts = {};
      let total = 0;
      for (const v of this.libraryVideos) {
        if (!this.videoInView(v)) continue;
        const mode = this.videoModeKey(v);
        counts[mode] = (counts[mode] || 0) + 1; total++;
      }
      const order = [...this.sidebarModes.map(m => m.value).filter(key => key !== 'auto' && key !== 'assistant'), 'unknown'];
      return [{mode:'all', label:this.lang === 'zh' ? '全部' : 'All', count:total},
        ...order.filter(m => counts[m] || m === this.videoMode).map(m => ({mode:m, label:this.modeName(m), count:counts[m] || 0}))];
    },
    async playVideo(video) {
      this.closeVideo();
      const request=++this.playerRequest;
      this.playingVideo=video;this.playerBusy=true;this.playerError='';this.playerEventKind='all';
      try {
        const result=await this.post('/api/library/play',{path:video.path});
        if (request!==this.playerRequest) return;
        this.playerEvents=(result.events || []).filter(e => Number.isFinite(e.at) && e.at>=0).sort((a,b)=>a.at-b.at);
        this.playerSrc=result.src;
        this.scrollContentTop();
      } catch(e) { if(request===this.playerRequest)this.playerError=e.message; }
      finally { if(request===this.playerRequest)this.playerBusy=false; }
    },
    closeVideo() {
      this.closeEditor?.();
      this.playerRequest++;
      const video=this.$refs?.libraryVideo;
      if (video) { video.pause();video.removeAttribute('src');video.load(); }
      this.playingVideo=null;this.playerSrc='';this.playerEvents=[];this.playerDuration=0;this.playerCurrent=0;this.playerSeek=0;this.playerError='';this.playerBusy=false;
    },
    playerLoaded(video) {
      this.playerDuration=Number.isFinite(video.duration)?video.duration:0;
      this.seekVideo(this.playerSeek);
      video.play().catch(()=>{});
    },
    seekVideo(at) {
      if (!Number.isFinite(at)) return;
      this.playerSeek=Math.max(0,at);
      const video=this.$refs?.libraryVideo;
      if (video && Number.isFinite(video.duration) && video.duration>0) {
        video.currentTime=Math.min(this.playerSeek,Math.max(0,video.duration-.05));
        this.playerCurrent=video.currentTime;
      }
    },
    get visiblePlayerEvents() {
      return this.playerEvents.filter(e => (this.playerEventKind==='all' || e.kind===this.playerEventKind) &&
        (!this.playerDuration || e.at<this.playerDuration));
    },
    adjacentPlayerEvent(direction) {
      const events=this.visiblePlayerEvents;
      return direction>0 ? events.find(e=>e.at>this.playerCurrent+.15) : events.slice().reverse().find(e=>e.at<this.playerCurrent-.15);
    },
    jumpPlayerEvent(direction) { const event=this.adjacentPlayerEvent(direction);if(event)this.seekVideo(event.at); },
    playerEventTitle(event) {
      const labels=this.lang==='zh'?{round:'回合开始',kill:'击杀',death:'死亡',replay:'受害者重放'}:
        {round:'Round start',kill:'Kill',death:'Death',replay:'Victim replay'};
      return [event.round?this.t('roundN',{r:event.round}):'',labels[event.kind],event.player,
        event.weapon?this.weaponName(event.weapon):'',event.headshot?(this.lang==='zh'?'爆头':'HS'):''].filter(Boolean).join(' · ');
    },
    weaponKey(raw) { return String(raw || '').toLowerCase().replace(/^weapon_/,''); },
    get allWeaponsSelected() { return this.reel.weapons !== null && !this.reel.weapons?.length; },
    get weaponFiltered() { return this.reel.content !== 'coop' && !!this.reel.weapons?.length; },
    get weaponConflicts() {
      return this.weaponFiltered && this.reelCandidates.some(c => c.skipped);
    },
    get weaponSelectionEmpty() { return this.reel.content !== 'coop' && this.reel.weapons === null; },
    toggleAllWeapons() {
      this.reel.weapons = this.allWeaponsSelected ? null : [];
      if (this.reel.commentaryOnly) this.reel.traits = [];
      this.recompute();
    },
    // The kill types the demos record (model.KILL_TRAITS). A kill passes the filters when it
    // uses a chosen weapon and has one of the chosen types (ReelItem.matches); none chosen keeps all.
    killTraits: ['smoke', 'noscope', 'wallbang', 'blind', 'air', 'long'],
    get killFiltered() { return !!(this.reel.weapons?.length || this.reel.traits?.length); },
    killPasses(e) {
      const weapons = this.reel.weapons || [], traits = this.reel.traits || [];
      return (!weapons.length || weapons.includes(e.weapon_filter) || weapons.includes(this.weaponKey(e.weapon)))
        && (!traits.length || traits.some(t => (e.traits || []).includes(t)));
    },
    toggleTrait(trait) {
      const current = this.reel.traits || [];
      this.reel.traits = current.includes(trait) ? current.filter(t => t !== trait) : [...current, trait];
      this.recompute();
    },
    // How many of the players' own kills in the chosen matches have each type.
    get traitCounts() {
      const counts = {};
      for (const s of this.reel.sources) for (const e of s.info?.recording_details?.events || []) {
        if (!e.pov || e.teamkill || e.attacker === e.victim || !(e.attacker === this.srcPlayerId(s) || (this.reel.content === 'duel' && e.attacker === s.opponent))) continue;
        for (const t of e.traits || []) counts[t] = (counts[t] || 0) + 1;
      }
      return counts;
    },
    traitNames(e) { return (e.traits || []).map(t => this.t('trait_' + t)); },
    toggleWeapon(weapon) {
      const current = this.reel.weapons || [];
      const next = current.includes(weapon) ? current.filter(w => w !== weapon) : [...current, weapon];
      this.reel.weapons = next.length ? next : null;
      if (this.reel.commentaryOnly && !next.length) this.reel.traits = [];
      this.recompute();
    },
    weaponName(raw) {
      const key = this.weaponKey(raw);
      return ({ak47:'AK-47',m4a1:'M4A4',m4a1_silencer:'M4A1-S',awp:'AWP',ssg08:'SSG 08',
        deagle:'Desert Eagle',usp_silencer:'USP-S',hkp2000:'P2000',glock:'Glock-18',
        mp9:'MP9',mac10:'MAC-10',world:'World',
        utility_impact:this.lang==='zh'?'道具砸死':'Grenade impact',
        utility_damage:this.lang==='zh'?'道具击杀':'Utility damage',
        hegrenade:this.lang==='zh'?'高爆手雷':'HE grenade',inferno:this.lang==='zh'?'燃烧伤害':'Fire',
        flashbang:this.lang==='zh'?'闪光弹':'Flashbang',smokegrenade:this.lang==='zh'?'烟雾弹':'Smoke grenade',
        decoy:this.lang==='zh'?'诱饵弹':'Decoy',molotov:this.lang==='zh'?'燃烧瓶':'Molotov',
        incgrenade:this.lang==='zh'?'燃烧弹':'Incendiary grenade'})[key] ||
        (/knife|bayonet/.test(key) ? (this.lang === 'zh' ? '刀' : 'Knife') : key ? key.toUpperCase() : (this.lang === 'zh' ? '未知武器' : 'Unknown weapon'));
    },
    itemInfo(item) { return this.reel.sources.find(s => s.path === item.path)?.info; },
    eventWeaponName(event) {
      const name = this.weaponName(event.weapon);
      if (!['utility_impact', 'utility_damage'].includes(event.weapon_filter)) return name;
      const group = this.weaponName(event.weapon_filter);
      return this.lang === 'zh' ? `${group}（${name}）` : `${group} (${name})`;
    },
    rawItemEvents(item, info = this.itemInfo(item), mode = this.reel.content) {
      return (info?.recording_details?.events || []).filter(e => e.round === item.round &&
        (mode === 'duel' ? (info.duels || []).some(d => d.tick === e.tick && d.attacker === e.attacker && d.victim === e.victim &&
          ((d.attacker === item.steamid && d.victim === item.opponent) || (d.victim === item.steamid && d.attacker === item.opponent)))
          : (e.attacker === item.steamid && e.victim !== item.steamid && !e.teamkill && (mode === 'match' || mode === 'kills' || e.pov)) ||
            ((mode === 'match' || mode === 'kills_deaths') && e.victim === item.steamid)));
    },
    get reelWeaponOptions() {
      const options = new Set(this.reel.sources.flatMap(s => (s.info?.recording_details?.events || []).filter(e =>
        e.pov && !e.teamkill && e.attacker !== e.victim && (e.attacker === this.srcPlayerId(s) || (this.reel.content === 'duel' && e.attacker === s.opponent)))
        .map(e => e.weapon_filter === undefined ? this.weaponKey(e.weapon) : e.weapon_filter).filter(Boolean)));
      for (const weapon of this.reel.weapons || []) options.add(weapon); // Includes saved exact-weapon presets.
      options.delete('utility_impact');
      options.delete('utility_damage');
      return [...options].sort().concat('utility_impact','utility_damage');
    },
    weaponMatch(item) { return !this.weaponSelectionEmpty && ((this.allWeaponsSelected && !this.reel.traits?.length) || this.eventWindows(item).length > 0); },
    // Work on the round clock. A non-matching frag cuts the picture even when the
    // player is already dead (e.g. a grenade). A death or a team kill never qualifies.
    weaponGroups(item, info = this.itemInfo(item), mode = this.reel.content, from = -Infinity, to = Infinity) {
      const rate = info?.tickrate || 64, duel = mode === 'duel';
      const round = (info?.recording_details?.events || []).filter(e => e.round === item.round).sort((a,b) => a.time - b.time);
      const targets = new Set(), excluded = new Set();
      const tick = e => Math.round(e.time * rate);
      for (const e of round) {
        if (!e.attacker || e.teamkill || e.attacker === e.victim ||
            !(e.attacker === item.steamid || (duel && e.attacker === item.opponent))) continue;
        const encounter = !duel || ((e.victim === item.steamid || e.victim === item.opponent) &&
          info.duels?.some(d => d.tick === e.tick && d.attacker === e.attacker && d.victim === e.victim));
        if (!encounter || !e.pov || e.posthumous || !this.killPasses(e)) excluded.add(tick(e));
        else if (e.time >= from && e.time < to) targets.add(e);
      }
      // Never cut through a mixed tick. Keep all matching victims at a clean tick.
      const skipped = [...targets].some(e => excluded.has(tick(e)));
      const groups = [];
      if (![...targets].some(e => !excluded.has(tick(e)))) return {groups, skipped};
      const stops = [...excluded], gap = Math.max(1, Math.round(rate));
      let i = 0;
      for (const e of round) {
        if (!targets.has(e) && !(mode === 'kills_deaths' && e.victim === item.steamid)) continue;
        const t = tick(e);
        if (excluded.has(t)) continue;
        while (i < stops.length && stops[i] < t) i++;
        const prev = stops[i - 1], next = stops[i];
        // cut_rules.weapon_bounds uses integer tick midpoints, with an exclusive right edge.
        if (duel || !groups.length || groups.at(-1).next !== next) {
          let left = null;
          if (prev != null) {
            const clear = prev + Math.ceil(this.cutRules.weapon_feed_hold * rate);
            left = (clear + Math.ceil(this.cutRules.weapon_approach * rate) <= t
              ? clear : prev + Math.min(gap, Math.ceil((t - prev) / 2))) / rate;
          }
          groups.push({events:[], left, next});
        }
        const g = groups.at(-1);
        g.events.push(e);
        // Leave a complete 24 FPS frame for the target when possible. The
        // next excluded tick is always outside the half-open interval.
        g.right = next == null ? null : Math.min(next, Math.max(t + Math.ceil(rate / 24),
          next - Math.min(gap, Math.floor((next - t) / 2)))) / rate;
      }
      return {groups, skipped};
    },
    weaponWindows(item, info, mode) {
      const {groups} = this.weaponGroups(item, info, mode);
      if (!groups.length) return [];
      const rate = info.tickrate || 64, rules = this.cutRules;
      const [before, after] = (mode === 'kills' && rules.paces[this.reelPace]) || rules.paces.normal;
      const roundEnd = info.recording_details.rounds.find(r => r.number === item.round)?.end || 0;
      const death = this.itemDeath(item, info);
      return groups.map(({events, left, right}, i) => {
        const first = events[0].time, last = events.at(-1).time;
        const paced = Math.max(left ?? 0, first - (mode === 'kills' ? before : Math.ceil(before * rate) / rate));
        const lead = first - rules.round_lead;
        const start = i ? paced : Math.max(left ?? 0, lead <= rules.lead_search ? 0 : Math.min(lead, paced));
        const limit = Math.min(right ?? Infinity, roundEnd);
        let end = Math.min(limit, last + (mode === 'kills' ? Math.max(1 / rate, after) : Math.max(1, Math.floor(after * rate)) / rate));
        if (mode === 'kill_events') end = this.killShotEnd(last, Math.min(end, last + rules.kill_tail), death, limit);
        if (mode === 'kills' && death != null) end = Math.min(end, death + rules.post_death);
        return {start, end, events, paced, limit};
      });
    },
    eventWindows(item, info = this.itemInfo(item), mode = this.reel.content) {
      if (mode !== 'match' && this.weaponSelectionEmpty) return [];
      if (mode !== 'match' && this.weaponFiltered) return this.weaponWindows(item, info, mode);
      const events = this.rawItemEvents(item,info,mode).slice().sort((a,b)=>a.time-b.time);
      const end = info?.recording_details?.rounds.find(r => r.number === item.round)?.end || 0;
      const rules = this.cutRules;
      const [before,after] = (mode === 'kills' && rules.paces[this.reelPace]) || rules.paces.normal;
      // A round is one uncut shot from its first event to its last. The pace only sets the edges.
      const solo = mode === 'kill_events' || mode === 'kills_deaths';
      // End on select_views' tick; older indexes without a tickrate use demo.DEFAULT_TICKRATE.
      const rate = info?.tickrate || 64;
      const tail = solo ? Math.max(1, Math.floor(after * rate)) / rate : after;
      const windows = [];
      if ((solo || mode === 'kills') && events.length) windows.push({start:Math.max(0,events[0].time-before),end:Math.min(end,events.at(-1).time+tail),events});
      else for (const e of events) {
        const a=Math.max(0,e.time-before),b=Math.min(end,e.time+after),prev=windows.at(-1);
        if (mode === 'match' && prev && a <= prev.end) {
          prev.end = Math.max(b, prev.end);
          prev.events.push(e);
        }
        else windows.push({start:a,end:b,events:[e]});
      }
      const shown = !this.killFiltered ? windows : windows.filter(w => w.events.some(e =>
        (mode === 'duel' || e.attacker === item.steamid) && e.attacker !== e.victim && e.pov && this.killPasses(e)));
      if (mode === 'kill_events' && shown.length) {
        const [w] = shown, kill = w.events.at(-1).time;
        w.end = this.killShotEnd(kill, Math.min(w.end, kill + rules.kill_tail), this.itemDeath(item, info), end);
      }
      // Each round opens at least round_lead seconds before its first event, with the round's
      // start when that is within lead_search more (lead_in.py; it may also pick a moment up to
      // lead_search earlier around deaths and movement, which this estimate leaves out).
      // In a duel only the first player's view opens early; the other view of the same moment
      // keeps the paced start (`paced`).
      if (mode !== 'match' && shown.length && shown[0].events.length) {
        const lead = shown[0].events[0].time - rules.round_lead;
        shown[0].paced = shown[0].start;
        shown[0].start = lead - rules.lead_search <= 0 ? 0 : Math.min(shown[0].start, lead);
      }
      return shown;
    },
    // When the player dies in this round, in seconds; null when they survive it.
    itemDeath(item, info) {
      const death = info?.recording_details?.events.find(e => e.round === item.round && e.victim === item.steamid);
      return death ? death.time : null;
    },
    // Where a kill shot ends (reel_events._close_kill_view): at `cut`, or once the player has
    // fallen when they die after its last kill and before that cut or shortly after it.
    killShotEnd(kill, cut, death, roundEnd) {
      const rules = this.cutRules;
      return Math.min(roundEnd, death != null && death >= kill && death < roundEnd && death <= cut + rules.death_after_cut ? death + rules.death_tail : cut);
    },
    // Every round of the reel in the order it is cut together, as reel_events.select_views
    // plans it: matches in the order they were added, their rounds in order. Every round
    // opens round_lead before its first event (eventWindows); a kill-POV video plays out
    // after its last kill, counted once. null while a match has no timing index.
    get wholeShots() {
      if (this.reel.commentaryOnly) return this.commentaryShots(false);
      const mode = this.reel.content, rules = this.cutRules, seen = new Set(), added = new Map(), items = [];
      for (const item of this.reel.items) {
        const key = item.key || JSON.stringify(item);
        if (seen.has(key)) continue;
        seen.add(key);
        if (!added.has(item.path)) added.set(item.path, added.size);
        items.push(item);
      }
      if (mode !== 'kills') items.sort((a, b) => added.get(a.path) - added.get(b.path) || a.round - b.round);
      const shots = [];
      for (const item of items) {
        const info = this.itemInfo(item), details = info?.recording_details;
        if (!details) return null;
        let windows = this.eventWindows(item, info, mode);
        if (mode === 'kills' && !this.weaponFiltered) {
          // A highlight round's footage stops post_death seconds after the player dies (pipeline.make_plan):
          // a kill their fire makes later than that is not in the video.
          const death = this.itemDeath(item, info), stop = death == null ? Infinity : death + rules.post_death;
          const after = (rules.paces[this.reelPace] || rules.paces.normal)[1];
          windows = windows.map(w => ({...w, events: w.events.filter(e => e.time < stop)})).filter(w => w.events.length)
            .map(w => ({...w, end: Math.min(w.end, stop, w.events.at(-1).time + after)}));
        }
        if (mode === 'kills' && !windows.length && !this.killFiltered) {
          const duration = details.seconds[item.steamid]?.[item.round - 1] || 0;
          windows = [{ start: Math.max(0, duration - 8), end: duration, events: [] }];
        }
        for (const w of windows) shots.push({ ...w, item, info });
      }
      if (mode === 'kill_events' && shots.length) {
        const last = shots.at(-1);
        const kill = last.events.at(-1).time;
        const roundEnd = last.info.recording_details.rounds.find(r => r.number === last.item.round)?.end || 0;
        last.end = this.killShotEnd(kill, kill + rules.last_tail, this.itemDeath(last.item, last.info), last.limit ?? roundEnd);
      }
      return shots;
    },
    // "Skip 10 s without a kill", the user's choice and off by default. Duels and clutches have no such option.
    get canSkipQuiet() { return !this.reel.commentaryOnly && ['kills','kill_events','kills_deaths'].includes(this.reel.content); },
    get skipsQuiet() { return this.canSkipQuiet && this.fx?.skip_quiet === true; },
    // The parts of a round's shot that stay then, each with its own events (cut_rules.without_quiet).
    withoutQuiet(shot) {
      const {quiet_gap: gap, quiet_after: after, quiet_before: before} = this.cutRules, parts = [];
      const times = shot.events.map(e => e.time).sort((a, b) => a - b);
      let start = shot.start;
      times.forEach((time, i) => {
        if (!i || time - times[i - 1] <= gap + 1e-6) return;
        parts.push({start, end: times[i - 1] + after});
        start = time - before;
      });
      return [...parts, {start, end: shot.end}].map(p => ({...shot, ...p, events: shot.events.filter(e => e.time >= p.start && e.time < p.end)}));
    },
    // The shots of the finished video.
    get reelShots() {
      if (this.reel.commentaryOnly) return this.commentaryShots(true);
      const shots = this.wholeShots;
      return shots && this.skipsQuiet ? shots.flatMap(s => this.withoutQuiet(s)) : shots;
    },
    // What the switch leaves out of this video, shown before anything is recorded.
    get quietNote() {
      const whole = this.skipsQuiet && this.reel.items.length ? this.wholeShots : null;
      if (!whole) return '';
      const kept = this.reelShots, n = kept.length - whole.length;
      const length = shots => shots.reduce((sum, s) => sum + Math.max(0, s.end - s.start), 0);
      return n ? this.t('skipQuietSaves', {n, s: this.clock(length(whole) - length(kept))}) : this.t('skipQuietNone');
    },
    itemEvents(item, info = this.itemInfo(item), mode = this.reel.content) {
      if (mode === 'match' || (this.allWeaponsSelected && !this.reel.traits?.length)) return this.rawItemEvents(item,info,mode);
      if (this.reel.commentaryOnly && this.weaponFiltered && item.keptEvents) return item.broadcastEvents || item.keptEvents;
      return [...new Set(this.eventWindows(item,info,mode).flatMap(w => w.events))];
    },
    weaponSummary(item, info = this.itemInfo(item), mode = this.reel.content) {
      if (!info?.recording_details) return this.lang === 'zh' ? '武器详情暂不可用' : 'Weapon details unavailable';
      const kills = new Map(), deaths = new Map();
      for (const e of this.itemEvents(item, info, mode)) {
        const map = e.victim === item.steamid ? deaths : kills, name = this.eventWeaponName(e);
        map.set(name, (map.get(name) || 0) + 1);
      }
      const text = map => [...map].map(([w,n]) => `${w} ×${n}`).join(' · ');
      return [kills.size ? `${this.lang === 'zh' ? '击杀' : 'Kills'}：${text(kills)}` : '',
        deaths.size ? `${this.lang === 'zh' ? '阵亡于' : 'Killed by'}：${text(deaths)}` : ''].filter(Boolean).join('；') ||
        (this.lang === 'zh' ? '本回合没有所选事件' : 'No selected events this round');
    },
    eventLabel(e, info) {
      const name = sid => this.playerIn(info, sid)?.name || sid || (this.lang === 'zh' ? '环境' : 'World');
      return `${this.clock(e.time)} · ${name(e.attacker)} → ${name(e.victim)} · ${this.eventWeaponName(e)}${e.headshot ? (this.lang === 'zh' ? ' · 爆头' : ' · HS') : ''}${this.traitNames(e).map(t => ' · ' + t).join('')}${e.posthumous ? (this.lang === 'zh' ? ' · 死亡后击杀' : ' · Posthumous') : ''}`;
    },
    get continuousSelection() { return !this.customRounds && !this.skipWaiting; },
    get matchEstimate() {
      const full = this.demo?.recording_details?.continuous_seconds;
      if (this.continuousSelection && Number.isFinite(full)) return {seconds: full, segments: 1};
      const rs = this.customRounds ? this.chosenRounds : this.roundList, seconds = this.demo?.recording_details?.seconds?.[this.player?.steamid];
      return {seconds: seconds ? [...new Set(rs)].reduce((n,r) => n + (seconds[r-1] || 0),0) : null, segments: rs.length};
    },
    get reelEstimate() {
      let seconds = 0, segments = 0;
      const mode = this.reel.content;
      if (mode === 'coop') {
        const seen = new Set();
        for (const item of this.reel.items) {
          if (seen.has(item.key || JSON.stringify(item))) continue; seen.add(item.key || JSON.stringify(item));
          seconds += item.auto_director ? item.clutchRound.body_seconds : (item.clutchRound.end_tick - item.clutchRound.start_tick) / item.tickrate;
          segments++;
        }
        return {seconds,segments};
      }
      const shots = this.reelShots, shown = mode === 'duel' ? 2 : 1;     // a duel shows both players
      if (!shots) return {seconds:null,segments:0};
      for (const w of shots) {      // a duel's second view keeps the paced start (eventWindows)
        seconds += Math.max(0,w.end-w.start) + (shown - 1)*Math.max(0,w.end-(w.paced ?? w.start)); segments += shown;
      }
      return {seconds,segments};
    },
    estimateText(estimate) {
      if (this.reel.commentaryOnly && this.weaponFiltered && estimate.seconds == null) return this.t('commentaryPending');
      return estimate.seconds == null ? (this.lang === 'zh' ? '暂时无法估算，缺少时间索引' : 'Timing index unavailable') :
        (this.lang === 'zh' ? `主体画面约 ${this.clock(estimate.seconds)} · ${estimate.segments} 段` : `Main footage ≈ ${this.clock(estimate.seconds)} · ${estimate.segments} segments`);
    },
    estimateResources(estimate, mode) {
      if (!estimate.seconds) return '';
      const size = String(this.videoPlan.frame);      // videos made before v1.0.6 were all 1080P
      const keyboard = this.keyboardEnabled(this.keyboardSetting(mode));
      const keys = this.keysConfirmed ? this.currentKeyBindings : DEFAULT_KEYS;
      const samples = this.libraryVideos.filter(v => !v.missing && v.duration > 0 && v.elapsed > 0 && v.profile?.mode === mode &&
        String(v.profile.frame || [1920, 1080]) === size &&
        v.profile.fps === (this.prefs.record_fps || 60) && v.profile.native_radar === true &&
        (v.profile.keyboard ?? false) === keyboard &&
        // A completed video keeps its original labels. Six-key videos have no walk overlay.
        (!keyboard || this.keyActions.every(k => v.profile.key_bindings?.[k] === keys[k])) &&
        (mode !== 'match' || (v.profile.continuous_match ?? false) === this.continuousSelection)).slice(0,10);
      if (samples.length < 3) return this.lang === 'zh' ? '本机完成 3 次同类录制后，可估算制作耗时和成片大小。' : 'Time and output-size estimates become available after 3 similar recordings on this PC.';
      const rates = samples.map(v => v.elapsed/v.duration).sort((a,b)=>a-b), sizes = samples.map(v=>v.size/v.duration).sort((a,b)=>a-b);
      const low = estimate.seconds*rates[0]*.8, high = estimate.seconds*rates[rates.length-1]*1.2;
      return this.lang === 'zh' ? `按本机 ${samples.length} 次记录估算：制作约 ${this.clock(low)}–${this.clock(high)}；成片约 ${this.gb(estimate.seconds*sizes[0]*.8)}–${this.gb(estimate.seconds*sizes[sizes.length-1]*1.2)}。`
        : `Based on ${samples.length} local jobs: processing ≈ ${this.clock(low)}–${this.clock(high)}; output ≈ ${this.gb(estimate.seconds*sizes[0]*.8)}–${this.gb(estimate.seconds*sizes[sizes.length-1]*1.2)}.`;
    },
    // Keep the broadcast on its own demo draft. Never carry it over to another match or preset.
    get commentarySource() {
      return this.activeMode === 'commentary' && this.reel.content === 'kills' && !this.libraryOpen && !this.runVisible && this.reel.sources.length === 1
        ? this.reel.sources[0] : null;
    },
    get commentary() {
      const src = this.commentarySource;
      return src?.commentaryPath || src?.commentaryUrl?.trim() || "";
    },
    get commentarySubtitles() {
      const src = this.commentarySource;
      return src?.subtitles || (this.lang === 'zh' && src?.commentaryUrl ? 'zh' : 'auto');
    },
    get commentaryError() {
      if (!this.commentary || this.commentarySource.commentaryPath) return "";
      const link = /^https:\/\/(?:www\.)?bilibili\.com\/video\/BV[a-zA-Z0-9]{10}\/?(?:\?([^\s#]*))?(?:#[^\s]*)?$/.exec(this.commentary);
      if (!link || this.commentary.length > 4096 || link[1]?.split('&').length > 100) return this.t('commentaryInvalid');
      const parts = link[1] ? new URLSearchParams(link[1]).getAll('p') : [];
      return parts.length > 1 || (parts.length && !/^[1-9][0-9]{0,3}$/.test(parts[0])) ? this.t('commentaryPart') : '';
    },
    get reelPace() { return this.reel.commentaryOnly ? "normal" : this.fx?.pace; },
    setCommentaryUrl(url) {
      const src = this.commentarySource;
      if (!src) return;
      if (url && this.musicPreviewing) this.stopMusicPreview();
      if (url.trim() !== this.commentary) this.resetCommentaryDraft(src);
      src.commentaryPath = "";
      src.commentaryUrl = url;
    },
    async pickCommentary() {
      const src = this.commentarySource, request = this.inspectRequest;
      if (!src || src.pickingCommentary) return;
      const revision = src.commentaryRevision;
      const current = () => this.inspectRequest === request && this.commentarySource === src && src.commentaryRevision === revision;
      src.pickingCommentary = true;
      try {
        const r = await this.post("/api/pick", { kind: "video", purpose: "commentary" });
        if (!r.path || !current()) return;
        if (this.musicPreviewing) this.stopMusicPreview();
        if (r.path !== this.commentary) this.resetCommentaryDraft(src);
        src.commentaryUrl = "";
        src.commentaryPath = r.path;
      } catch (e) { if (current()) this.toast(e.message); }
      finally { src.pickingCommentary = false; }
    },
    get reelWhyNot() {
      const w = this.whyNotSetup;
      if (!w && this.reel.sources.some(s => s.loading)) return this.t('sourcesReading');
      if (!w && this.reel.sources.some(s => s.error)) return this.t('sourceFailed');
      if (!w && this.commentarySource?.pickingCommentary) return this.t('commentaryPicking');
      if (!w && this.reel.commentaryOnly && !this.commentary) return this.t('commentaryRequired');
      if (!w && this.commentaryError) return this.commentaryError;
      if (!w && this.commentary && this.commentaryStyleError()) return this.commentaryStyleError();
      if (!w && this.weaponSelectionEmpty) return this.lang==='zh'?'请选择武器或道具。':'Select a weapon or utility.';
      if (!w && this.weaponFiltered && !this.reel.items.length && this.reel.commentaryRanges?.length) return this.t('weaponNone');
      if (!w && this.reel.content === 'coop' && !this.reel.items.length) return this.t(this.reel.autoDirector ? 'coopRounds' : 'coopNoRound');
      if (!w && this.reel.content === "duel" && this.reel.sources.some(x => !x.opponent))
        return this.lang === "zh" ? "请为每场 demo 选择有交手记录的敌方选手。" : "Choose an opponent with an encounter for each demo.";
      return w || (this.reel.items.length ? "" : this.t("reelNeedItems"));
    },
    startReel(watch, trial=false) {
      if (!this.reel.commentaryOnly) return this.submitReel(watch, trial);
      if (this.commentary && !trial) this.openCommentaryEditor(watch);
    },
    reelRequestItem(c) {
      const coop = c.mode === 'coop';
      return {demo:c.path, steamid:c.steamid, round:c.round, name:c.name,
        ...(this.reel.commentaryOnly && c.end_round ? {end_round:c.end_round} : {}),
        mode:c.mode || 'kills', opponent:c.opponent || '', weapons:coop ? [] : this.reel.weapons || [],
        traits:coop || (this.reel.commentaryOnly && !this.weaponFiltered) ? [] : this.reel.traits || [],
        ...(coop ? {teammate:c.teammate, teammate_name:c.teammate_name, switches:c.switches,
          auto_director:!!c.auto_director} : {})};
    },
    // ``captions``: the proofread set the user just confirmed for exactly this selection, {sha256}.
    async submitReel(watch, trial=false, captions=null) {
      if (this.weaponSelectionEmpty || this.reel.sources.some(s => s.loading || s.error)) return;
      const draft = this.reel, selection = draft.items;
      // Removing or moving a round mutates the same array while preflight is waiting.
      const selectionKey = () => JSON.stringify(selection.map(c => [this.reelRequestItem(c), c.replayKeys]));
      const initialSelection = selectionKey();
      const source = this.commentarySource, commentary = this.commentary, request = this.inspectRequest;
      if (this.reel.commentaryOnly && !commentary) return;
      const subtitles = this.commentarySubtitles;
      if (source?.pickingCommentary || (commentary && (trial || this.commentaryError || this.reel.items.some(c => c.path !== source.path)))) return;
      const unchanged = commentary && this.commentaryGuard();
      // A key confirmation or preflight can finish after a mode switch or a source edit.
      const current = () => this.inspectRequest === request && this.reel === draft && draft.items === selection && this.commentarySource === source &&
        !source?.pickingCommentary && this.commentary === commentary && selectionKey() === initialSelection &&
        (!commentary || unchanged());
      const wasRunning = this.job.state === "running";
      const effects = this.chronologicalReel ? { ...this.fxDefaults(),
        ...Object.fromEntries(["camera", "music", "music_volume", "music_start", "music_sync", "lyrics", "game_audio", "kill_counter", "skip_quiet"]
          .filter(k => this.fx?.[k] !== undefined).map(k => [k, this.fx[k]])) } : { ...this.fx };
      effects.camera = this.cameraSettings(effects.camera);
      effects.kill_counter = ['kills','kill_events','kills_deaths'].includes(this.reel.content) && effects.kill_counter === true;
      effects.skip_quiet = this.skipsQuiet;
      if (this.reel.content === "duel") effects.camera.victim = false;
      if (this.reel.content === 'coop') {
        effects.camera.placement = 'end';
        effects.camera.selected = this.reel.items.flatMap(c => c.replayKeys);
        effects.camera.victim = effects.camera.selected.length > 0;
      }
      if (effects.intro === "title" && !effects.intro_sub) effects.intro_sub = this.reelPlayersLine;
      if (effects.outro === "card" && !effects.outro_text) effects.outro_text = this.t("outroTextDefault");
      const items = commentary ? this.commentarySegments() : this.reel.items;
      const body = { title: this.reel.title.trim() || this.t(this.currentReelMode.label),
                     summary: commentary ? this.commentaryCount() : this.t("reelSummary", {matches:this.reelMatchCount, n:items.length}),
                     items: items.map(c => this.reelRequestItem(c)), effects };
      if (commentary) {
        if (this.commentaryStyleError()) return;
        body.commentary = commentary;
        body.commentary_subtitles = subtitles;
        if (subtitles !== 'off' && source.commentaryStyle) body.commentary_style = {...source.commentaryStyle};
        body.items = this.commentaryReelItems();
        if (!body.items) return;
        if (captions && subtitles !== 'off') body.commentary_captions = captions;
        body.effects = {};
      }
      if (trial) body.trial = true;
      if (!await this.checkRecording({kind:'reel',items:body.items,trial}) || !body.items.length || !current()) return;
      let j;
      try { j = await this.post("/api/queue/add-reel", body); }
      catch (e) { this.toast(e.message); return false; }
      this.queue = j.queue; this.job = j;
      if (watch && !wasRunning && !j.queue?.paused && current()) { this.viewId = null; this.reelOpen = false; this.showRun = true; }
      else this.toast(this.t("queuedNote", { name: body.title }));
      return true;
    },
    // --- reel effects ---
    fxDefaults() { return JSON.parse(JSON.stringify(this.fxMeta.defaults || {})); },
    cameraSettings(raw) {
      return { mode: "pov", victim: raw?.victim === true,
        placement: raw?.placement === "end" ? "end" : "after_kill",
        durations: { before: 5, after: 3 } };
    },
    // the parts of the effects that make a look (not the music file or the texts); the vertical
    // format's keys are left by versions before 0.35 in saved settings and presets
    fxLook(fx) {
      const skip = new Set(["music", "music_volume", "music_start", "music_sync", "lyrics", "game_audio", "intro_text", "intro_sub", "outro_text", "grade_match", "camera", "kill_counter", "skip_quiet",
        "aspect", "vertical_title", "vertical_sub", "vertical_layout"]);
      const full = { ...this.fxDefaults(), ...fx };
      return JSON.stringify(Object.keys(full).filter(k => !skip.has(k)).sort().map(k => [k, full[k]]));
    },
    presetOf(fx) {
      const me = this.fxLook(fx);
      if (this.fxLook({}) === me) return "plain";
      for (const p of this.prefs.fx_presets || []) if (this.fxLook(p.fx) === me) return "my:" + p.name;
      if (this.styleRef.effects && this.fxLook(this.styleRef.effects) === me) return "ref";
      return "custom";
    },
    keepOwn() {
      const f = this.fx || {};
      return { music: f.music || "", music_volume: f.music_volume ?? 0.8, music_start: f.music_start || 0, music_sync: f.music_sync === true, game_audio: f.game_audio || "keep", kill_counter: f.kill_counter === true,
               skip_quiet: f.skip_quiet === true, lyrics: f.lyrics || "",
               intro_text: f.intro_text || "", intro_sub: f.intro_sub || "", outro_text: f.outro_text || "" };
    },
    applyPreset(key) {
      const camera = this.cameraSettings(this.fx?.camera);
      const mine = (this.prefs.fx_presets || []).find(p => "my:" + p.name === key);
      const own = this.keepOwn();
      const texts = { intro_text: own.intro_text, intro_sub: own.intro_sub, outro_text: own.outro_text,
                      music: own.music, music_volume: own.music_volume, music_start: own.music_start, music_sync: own.music_sync, lyrics: own.lyrics, game_audio: own.game_audio, kill_counter: own.kill_counter, skip_quiet: own.skip_quiet };
      this.fx = mine ? { ...this.fxDefaults(), ...mine.fx, ...texts } : { ...this.fxDefaults(), ...texts };
      this.fx.camera = camera;
      this.fxPreset = mine ? key : "plain"; this.saveFx();
    },
    fxParts: [
      { key: "intro", label: "fxIntro", fields: ["intro", "intro_seconds"] },
      { key: "transition", label: "fxTransition", fields: ["transition", "transition_seconds", "transitions"] },
      { key: "kills", label: "fxKills", fields: ["kill_slowmo", "slowmo_speed", "kill_zoom", "kill_flash", "kill_shake", "kill_scope"] },
      { key: "grade", label: "fxGrade", fields: ["grade", "grade_match", "letterbox"] },
      { key: "outro", label: "fxOutro", fields: ["outro", "outro_seconds"] },
      { key: "pace", label: "fxPace", fields: ["pace"] },
    ],
    partOf(key, fx) {
      const c = this.fxParts.find(c => c.key === key), full = { ...this.fxDefaults(), ...fx };
      return JSON.stringify(c.fields.map(f => full[f]));
    },
    // the styles the choices come from: your saved ones, and a video just read but not named yet
    partSources() {
      const list = (this.prefs.fx_presets || []).map(p => ({ value: "my:" + p.name, name: p.name, fx: p.fx }));
      if (this.styleRef.effects && !this.styleRef.savedAs) list.push({ value: "ref", name: this.styleRef.name, fx: this.styleRef.effects });
      if (this.fx) list.push({ value: "current", name: this.lang === "zh" ? "当前设置" : "Current settings", fx: this.fx });
      return list;
    },
    partText(key, fx) {
      fx = { ...this.fxDefaults(), ...fx };
      const zh = this.lang === "zh";
      switch (key) {
        case "intro": return this.t("intro_" + fx.intro) + (fx.intro === "title" ? " " + this.t("sec", { s: fx.intro_seconds }) : "");
        case "transition": return this.t("tr_" + fx.transition) + (fx.transition !== "cut" ? " " + this.t("sec", { s: fx.transition_seconds }) : "");
        case "kills": return this.killText(fx) || this.t("vNone");
        case "grade": return (fx.grade === "match" ? this.t("gradeLike") : this.t("g_" + fx.grade)) + (fx.letterbox ? (zh ? " + " : " + ") + this.t("fxBars") : "");
        case "outro": return this.t("o_" + fx.outro) + (["freeze", "card"].includes(fx.outro) ? " " + this.t("sec", { s: fx.outro_seconds }) : "");
        case "pace": return this.t("pace_" + fx.pace);
      }
      return "";
    },
    partOptions(key) {
      const none = this.partOf(key, {});
      const noneLabel = { pace: this.t("pace_normal"), grade: this.t("g_none"), transition: this.t("tr_cut") }[key] || this.t("vNone");
      const opts = [{ value: "", label: noneLabel, sig: none }];
      for (const src of this.partSources()) {
        const sig = this.partOf(key, src.fx);
        const same = opts.find(o => o.sig === sig);
        if (same) { if (same.value) same.names.push(src.name); continue; }
        opts.push({ value: src.value, sig, text: this.partText(key, src.fx), names: [src.name] });
      }
      const sep = this.lang === "zh" ? "、" : ", ";
      return opts.map(o => ({ value: o.value, label: o.label || (o.text + (this.lang === "zh" ? "（" : " (") + this.t("fromList", { list: o.names.join(sep) }) + (this.lang === "zh" ? "）" : ")")) }));
    },
    partNow(key) {
      const sig = this.partOf(key, this.fx || {});
      if (sig === this.partOf(key, {})) return "";
      const src = this.partSources().find(x => this.partOf(key, x.fx) === sig);
      return src ? src.value : "";
    },
    pickPart(key, value) {
      if (value === "custom") return;
      const c = this.fxParts.find(c => c.key === key);
      if (!c) return;
      const from = value ? this.partSources().find(x => x.value === value)?.fx : {};
      const full = { ...this.fxDefaults(), ...(from || {}) };
      for (const f of c.fields) this.fx[f] = JSON.parse(JSON.stringify(full[f]));
      this.fxChanged();
    },
    applyRef() {
      const camera = this.cameraSettings(this.fx?.camera);
      const look = { ...this.styleRef.effects };
      for (const k of ["music", "music_volume", "music_start", "music_sync", "lyrics", "game_audio"]) delete look[k];
      this.fx = { ...this.fxDefaults(), ...look, ...this.keepOwn() };
      this.fx.camera = camera;
      this.fxPreset = "ref"; this.saveFx();
    },
    fxChanged() { this.fxPreset = this.presetOf(this.fx); this.saveFx(); },
    saveFx() {
      if (this.fx) this.fx.camera = this.cameraSettings(this.fx.camera);
      clearTimeout(this.fxTimer);
      this.fxTimer = setTimeout(() => this.post("/api/prefs", { reel_fx: this.fx }).then(p => { this.prefs = p; }).catch(() => {}), 500);
    },
    async savePreset() {
      const name = this.fxSaveName.trim();
      if (!name) return;
      const list = (this.prefs.fx_presets || []).filter(p => p.name !== name).concat([{ name, fx: { ...this.fx, lyrics: "" } }]);
      this.prefs = await this.post("/api/prefs", { fx_presets: list });
      this.fxPreset = "my:" + name; this.fxSaveOpen = false; this.fxSaveName = "";
    },
    async deletePreset(name) {
      this.prefs = await this.post("/api/prefs", { fx_presets: (this.prefs.fx_presets || []).filter(p => p.name !== name) });
      this.fxPreset = this.presetOf(this.fx);
    },
    secondsChoices(cur, list) { return list.includes(cur) ? list : list.concat([cur]).sort((a, b) => a - b); },
    get musicName() { return (this.fx?.music || "").split(/[\\/]/).pop(); },
    get reelPlayersLine() { return [...new Set(this.reel.items.map(c => c.name))].join(" · "); },
    async pickMusic() {
      const r = await this.post("/api/pick", { kind: "audio" });
      if (r.path) this.selectMusic(r.path);
    },
    clearMusic() { this.selectMusic(""); },
    async copyStyle() {
      const r = await this.post("/api/pick", { kind: "video" });
      if (r.path) this.openReference(r.path);
    },
    readLink() {
      const url = (this.linkText || "").trim();
      if (!/^https?:\/\//i.test(url)) { this.toast(this.t("linkBad")); return; }
      this.linkOpen = false;
      this.openReference(url);
    },
    async openReference(source) {
      if (this.referenceWizard.busy) return;
      const request = ++this.referenceRequest;
      this.referenceWizard = { open: true, busy: true, id: "", preview: "", title: "", duration: 0,
        start: 0, end: 5, playSelection: false, description: "", kind: "auto", proposal: null, error: "" };
      try {
        const result = await this.post("/api/style/prepare", { path: source });
        if (this.referenceRequest !== request) return;
        Object.assign(this.referenceWizard, result, { end: Math.min(5, result.duration) });
      } catch (e) { this.referenceWizard.error = e.message; }
      finally { if (this.referenceRequest === request) this.referenceWizard.busy = false; }
    },
    closeReference() {
      if (this.referenceWizard.busy) return;
      this.$refs.referenceVideo?.pause();
      this.referenceWizard.open = false;
    },
    referenceMark(which) {
      this.referenceWizard[which] = Math.round((this.$refs.referenceVideo?.currentTime || 0) * 10) / 10;
      this.referenceWizard.proposal = null;
    },
    async proposeReference() {
      const r = this.referenceWizard;
      if (r.busy || !r.id) return;
      r.busy = true; r.proposal = null; r.error = "";
      try {
        const result = await this.post("/api/style/propose", { id: r.id, start: r.start, end: r.end,
          kind: r.kind, description: r.description });
        r.proposal = result.proposal;
      } catch (e) { r.error = e.message; }
      finally { r.busy = false; }
    },
    referenceMessage() {
      const p = this.referenceWizard.proposal, zh = this.lang === "zh";
      if (!p) return "";
      if (p.reason === "object_tracking") return zh
        ? "这个效果需要跟踪刀身或物体并处理遮挡，目前不能自动复刻，也不会用全屏滤镜代替；你的效果设置不变。"
        : "Your description requires object tracking and occlusion handling. Automatic recreation is not supported; no global filter will be substituted.";
      if (p.reason === "unknown_effect") return zh
        ? "这段描述对应不到能做的效果，请直接选效果类型；复杂粒子和物体跟踪暂不支持。"
        : "This description could not be matched to a supported effect. Choose a type explicitly; particles and object tracking are not supported.";
      if (p.status === "not_detected") return zh
        ? "这段画面里看不出所选效果，请调整时间范围；不会改套其他效果。"
        : "There is not enough evidence for this effect in the selected range. Adjust the range; unrelated effects will not be applied.";
      return zh ? "找到了可用的效果线索。下面是近似方案，点「应用」才会改设置，不是逐帧复刻。"
        : "A supported effect was detected. Review this template approximation; only Apply changes the corresponding options. This is not a frame-exact copy.";
    },
    applyReferenceProposal() {
      const p = this.referenceWizard.proposal;
      if (this.referenceWizard.busy || p?.status !== "detected") return;
      this.styleRef = { ...this.styleRef, state: "idle", effects: p.patch,
        name: this.referenceWizard.title, savedAs: "" };
      this.fx = { ...this.fxDefaults(), ...this.fx, ...p.patch };
      this.fxChanged(); this.closeReference();
    },
    async readStyle(source, name, link = false) {
      this.styleRef = { state: "working", name, path: source, link, report: [], music: null, effects: null, error: "",
                        presetName: name.replace(/\.[^.]+$/, "").slice(0, 40), savedAs: "" };
      try {
        const a = await this.post("/api/style/analyze", { path: source });
        const title = a.video?.title;
        this.styleRef = { ...this.styleRef, state: "done", report: a.report || [], music: a.music, effects: a.effects || {},
                          name: link && title ? title : this.styleRef.name,
                          presetName: (link && title ? title : this.styleRef.presetName).slice(0, 40) };
        this.applyRef();
      } catch (e) {
        this.styleRef = { ...this.styleRef, state: "error", error: e.message };
      }
    },
    // --- what was found in a reference video, and keeping it as a preset ---
    repOf(what) { return (this.styleRef.report || []).find(r => r.what === what); },
    killText(fx, counts) {
      const on = ["slowmo", "zoom", "flash", "shake"].filter(k => fx["kill_" + k]);
      if (!on.length) return "";
      const sep = this.lang === "zh" ? "、" : ", ";
      const names = on.map(k => this.t("k_" + k) + (k === "slowmo" ? " " + this.t("slowAt", { x: fx.slowmo_speed }) : "")
        + (counts && counts[k] ? (this.lang === "zh" ? "（" : " (") + this.t("vTimes", { n: counts[k] }) + (this.lang === "zh" ? "）" : ")") : ""));
      return names.join(sep) + (this.lang === "zh" ? "；" : "; ") + this.t("scope_" + fx.kill_scope);
    },
    get refRows() {
      const fx = { ...this.fxDefaults(), ...(this.styleRef.effects || {}) };
      const zh = this.lang === "zh", sep = zh ? "、" : ", ", paren = v => zh ? "（" + v + "）" : " (" + v + ")";
      const rows = [];
      const intro = this.repOf("intro");
      rows.push({ label: this.t("fxIntro"), none: fx.intro === "none",
                  value: fx.intro === "none" ? this.t("vNone") : this.t("intro_" + fx.intro) + (intro ? paren(this.t("vAbout", { s: intro.seconds })) : "") });
      const tr = this.repOf("transition");
      let trv = this.t("tr_" + fx.transition);
      if (fx.transition !== "cut") trv += " " + this.t("vAbout", { s: fx.transition_seconds });
      if (tr) {
        trv += paren(this.t("vTimes", { n: tr.count }));
        const others = Object.entries(tr.all || {}).filter(([k]) => k !== tr.kind).map(([k, c]) => this.t("tr_" + k) + " " + this.t("vTimes", { n: c }));
        if (others.length) trv += zh ? "，" + this.t("vAlso", { list: others.join(sep) }) : "; " + this.t("vAlso", { list: others.join(sep) });
      }
      rows.push({ label: this.t("fxTransition"), value: trv, none: fx.transition === "cut" });
      const counts = {};
      for (const r of this.styleRef.report || []) if (r.what === "kill") counts[r.kind] = r.count;
      const kills = this.killText(fx, counts);
      rows.push({ label: this.t("fxKills"), value: kills || this.t("vNone"), none: !kills });
      const col = this.repOf("colour");
      rows.push({ label: this.t("fxGrade"), value: col ? this.t("vMatch", { kind: this.t("look_" + col.kind) }) : this.t("g_" + fx.grade), none: !col && fx.grade === "none" });
      rows.push({ label: this.t("fxBars"), value: fx.letterbox ? this.t("vYes") : this.t("vNo"), none: !fx.letterbox });
      const out = this.repOf("outro");
      rows.push({ label: this.t("fxOutro"), none: fx.outro === "none",
                  value: fx.outro === "none" ? this.t("vNone") : this.t("o_" + fx.outro) + (out ? paren(this.t("vAbout", { s: out.seconds })) : "") });
      const pace = this.repOf("pace");
      if (pace) rows.push({ label: this.t("fxPace"), value: this.t("vPace", { s: pace.seconds, kind: this.t("pace_" + pace.kind) }) });
      const mus = this.repOf("music");
      rows.push({ label: this.t("fxMusic"), value: mus ? this.t("vMusic", { bpm: mus.bpm }) : this.t("vNo"), none: !mus });
      return rows;
    },
    presetTaken(name) { const n = (name || "").trim(); return !!n && (this.prefs.fx_presets || []).some(p => p.name === n); },
    async saveRefPreset() {
      const camera = this.cameraSettings(this.fx?.camera);
      const name = (this.styleRef.presetName || "").trim().slice(0, 40);
      if (!name) return;
      const fx = { ...this.fxDefaults(), ...this.styleRef.effects };
      for (const k of ["music", "music_volume", "music_start", "music_sync", "lyrics", "game_audio"]) delete fx[k];   // music is chosen on its own
      const list = (this.prefs.fx_presets || []).filter(p => p.name !== name).concat([{ name, fx, source: this.styleRef.name }]);
      this.prefs = await this.post("/api/prefs", { fx_presets: list });
      this.fx = { ...fx, ...this.keepOwn() };
      this.fx.camera = camera;
      this.fxPreset = "my:" + name; this.styleRef.savedAs = name; this.saveFx();
    },
    // one line saying what a set of effects does
    fxSummary(fx) {
      fx = { ...this.fxDefaults(), ...fx };
      const zh = this.lang === "zh", item = (label, v) => label + (zh ? "：" : ": ") + v, parts = [];
      if (fx.intro !== "none") parts.push(item(this.t("fxIntro"), this.t("intro_" + fx.intro)));
      if (fx.transition !== "cut") parts.push(item(this.t("fxTransition"), this.t("tr_" + fx.transition) + " " + this.t("sec", { s: fx.transition_seconds })));
      const on = ["slowmo", "zoom", "flash", "shake"].filter(k => fx["kill_" + k]).map(k => this.t("k_" + k));
      if (on.length) parts.push(item(this.t("fxKills"), on.join(zh ? "、" : ", ")));
      if (fx.grade !== "none") parts.push(item(this.t("fxGrade"), fx.grade === "match" ? this.t("gradeLike") : this.t("g_" + fx.grade)));
      if (fx.letterbox) parts.push(this.t("fxBars"));
      if (fx.outro !== "none") parts.push(item(this.t("fxOutro"), this.t("o_" + fx.outro)));
      if (fx.music) parts.push(this.t("fxMusic"));
      if (this.cameraSettings(fx.camera).victim) parts.push(this.t("cameraVictimAppend"));
      return parts.join(" · ");
    },
    presetTip(p) { return this.fxSummary(p.fx) + (p.source ? "\n" + this.t("fromFile", { name: p.source }) : ""); },
    get fxNowLine() {
      if (!this.fx) return "";
      const text = this.fxSummary(this.fx);
      if (!text) return this.t("nowPlain");
      const mine = this.fxPreset.startsWith("my:") && (this.prefs.fx_presets || []).find(p => "my:" + p.name === this.fxPreset);
      const src = mine?.source ? (this.lang === "zh" ? "（" : " (") + this.t("fromFile", { name: mine.source }) + (this.lang === "zh" ? "）" : ")") : "";
      return this.t("nowLabel", { text }) + src;
    },
    reportLine(r) {
      switch (r.what) {
        case "intro": return this.t("rep_intro", { kind: this.t("intro_" + r.kind), s: r.seconds });
        case "transition": {
          if (r.kind === "cut") return this.t("rep_cuts", { n: r.count });
          const others = Object.entries(r.all || {}).filter(([k]) => k !== r.kind).map(([k, c]) => this.t("tr_" + k) + " ×" + c);
          return this.t("rep_transition", { kind: this.t("tr_" + r.kind), s: r.seconds, n: r.count }) + (others.length ? this.t("rep_mixed", { list: others.join(this.lang === "zh" ? "、" : ", ") }) : "");
        }
        case "pace": return this.t("rep_pace", { s: r.seconds, kind: this.t("pace_" + r.kind) });
        case "kill": return this.t("rep_kill", { kind: this.t("k_" + r.kind), n: r.count });
        case "colour": return this.t("rep_colour", { kind: this.t("look_" + r.kind) });
        case "letterbox": return this.t("rep_letterbox");
        case "outro": return this.t("rep_outro", { kind: this.t("o_" + r.kind), s: r.seconds });
        case "music": return this.t("rep_music", { bpm: r.bpm });
      }
      return "";
    },
    get setupHint() {
      if (!this.prefs.folders_set) return this.t("hintFolders");
      if (!this.setup.cs2 && !this.setup.placeholder) return this.t("hintCs2");
      if (!this.setup.hlae || !this.setup.ffmpeg) return this.t("hintTools");
      if (this.setup.anticheat?.length) return this.t("hintAc");
      return "";
    },
    setCustom(on, skip = false) {
      this.customRounds = on;
      this.skipWaiting = skip;
      if (!on) this.allRounds();
    },
    matchKindLabel(item) {
      return item.rounds.length ? this.t('nRounds', {n:item.rounds.length})
        : this.t(item.continuous_match ? 'wholeMatch' : 'skipWaiting');
    },

    async requestJSON(url, options, timeoutMs) {
      const ctl = timeoutMs ? new AbortController() : null;
      const timer = ctl ? setTimeout(() => ctl.abort(), timeoutMs) : null;
      try {
        const r = await fetch(url, {...options, signal: ctl?.signal});
        // fetch resolves when the headers arrive. Keep the deadline until EOF.
        const data = await r.json();
        if (!r.ok) throw new Error(data?.error || r.statusText);
        return data;
      } finally { if (timer !== null) clearTimeout(timer); }
    },
    get(url, timeoutMs = 0) { return this.requestJSON(url, {}, timeoutMs); },
    async post(url, body = {}, timeoutMs = 0) {
      return this.requestJSON(url, { method: "POST", headers: { "Content-Type": "application/json", "X-Povforge-Token": this.csrfToken },
        body: JSON.stringify(body) }, timeoutMs);
    },
    async refresh(jobOnly = false) {
      const request = ++this.stateRequest;
      // A queue action (e.g. cancel) may have replaced both snapshots while
      // this read was in flight. Still apply the unrelated settings.
      const {job, queue, prefs, auto, setup, update} = this;
      // A poll started before or during a preference write may arrive after it.
      // Keep the job updates, but never undo a just-saved review or input switch.
      const prefsVersion = this.prefsSaving ? null : this.prefsSaves;
      const timeout = this.booted ? 5000 : Math.min(30000, 5000 * (1 + this.failures));
      let s;
      try { s = await this.get(jobOnly ? "/api/job" : "/api/state", timeout); }
      catch (e) {
        if (request !== this.stateRequest) return false;
        throw e;
      }
      if (request !== this.stateRequest) return false;
      if (jobOnly ? !s.state || !s.queue : s.error || !s.prefs) throw new Error(s.error || 'Invalid state');
      if (job === this.job && queue === this.queue) {
        const nextJob = jobOnly ? s : s.job;
        if (nextJob && !sameSnapshot(job, nextJob)) this.job = nextJob;
        if (s.queue && !sameSnapshot(queue, s.queue)) this.queue = s.queue;
      }
      if (jobOnly) return;
      if (prefs === this.prefs && prefsVersion === this.prefsSaves && !this.prefsSaving) {
        const next = Object.assign(s.prefs, this.appearanceDraft);
        if (!sameSnapshot(prefs, next)) this.prefs = next;
        if (!this.prefs.music_online && (this.musicSearch.state !== "idle" || this.musicPreviewing))
          this.resetOnlineMusic();
      }
      this.version = s.version;
      if (setup === this.setup && !sameSnapshot(setup, s.setup)) this.setup = s.setup;
      this.trayAvailable = s.tray_available === true;
      if (s.match_selection_limit) this.matchSelectionLimit = s.match_selection_limit;
      if (s.cut_rules && !sameSnapshot(this.cutRules, s.cut_rules)) this.cutRules = s.cut_rules;
      if (!sameSnapshot(this.prefsNotice, s.prefs_notice || null)) this.prefsNotice = s.prefs_notice || null;
      if (update === this.update && !sameSnapshot(update, s.update)) this.update = s.update;
      if (!sameSnapshot(this.screen, s.screen)) this.screen = s.screen;
      if (!sameSnapshot(this.sizes, s.sizes)) this.sizes = s.sizes;
      this.scopedDisplays = s.own_displays === null;
      if (!this.scopedDisplays && !sameSnapshot(this.ownDisplays, s.own_displays || {})) {
        const accounts = Object.keys(this.ownDisplays).join();
        this.ownDisplays = s.own_displays || {};
        // Somebody else signed in to Steam here, so who "you" are may have changed.
        if (accounts !== Object.keys(this.ownDisplays).join()) {
          this.looks = {};
          if (this.prefs.player_look !== false) for (const p of this.lookPlayers) this.loadLook(p.steamid, p.name);
        }
      }
      if (auto === this.auto) {
        const autoSeen = JSON.stringify((s.auto?.recent || []).map(r => [r.name, r.state, r.at]));
        if (auto && this.booted && autoSeen !== this.autoSeen) {
          // Coalesce arrivals during extraction or the native file picker.
          if (this.libraryRefreshing) this.libraryDownloadPending = true;
          else this.loadDemos();
        }
        if (!sameSnapshot(auto, s.auto || null)) this.auto = s.auto || null;
        this.autoSeen = autoSeen;
      }
      if (s.effects && !sameSnapshot(this.fxMeta, s.effects)) this.fxMeta = s.effects;
      if (!this.fx && s.effects) {             // once: the effects used last time
        this.fx = { ...this.fxDefaults(), ...(this.prefs.reel_fx || {}) };
        this.fx.skip_quiet = this.fx.skip_quiet === true;      // a switch shows any other value as on
        this.fx.camera = this.cameraSettings(this.fx.camera);
        // Targeted reference proposals are valid saved effects even without a named preset.
        this.fxPreset = this.presetOf(this.fx);
      }
    },
    setDemoRows(rows) {
      if (!sameSnapshot(this.demos, rows)) {
        // A filename can identify one path or several (null). Build this once
        // so each row doesn't subscribe to every other row's path in Alpine.
        const aliases = {}, names = new Map();
        for (const row of rows) {
          for (const path of row.aliases || []) aliases[this.folderKey(path)] = this.folderKey(row.path);
          const key = row.path.split(/[\\/]/).pop().toLowerCase();
          names.set(key, names.has(key) && names.get(key) !== row.path ? null : row.path);
        }
        this.demoNamePaths = Object.freeze(names);
        this.demoAliases = aliases;
        this.demos = rows;
      }
      for (const mode of ['utility', 'execute']) {
        if (this[mode]?.path && !rows.some(d => d.path === this[mode].path)) this.pickUtility('', mode);
      }
      this.alignDraftsWithLibrary();
    },
    async loadDemos(extract = false, keepError = false) {
      if (!extract && this.libraryRefreshing) return;
      const request = ++this.libraryRequest;
      if (extract) this.libraryRefreshing = true;
      else this.libraryDownloadPending = false;
      try {
        // Unpacking several maps may take minutes. A timeout only releases
        // the UI: the server can still be extracting, so never retry the POST.
        const scan = extract ? await this.post("/api/demos/refresh", {}, 300000) : {demos: await this.get("/api/demos", 30000)};
        if (request !== this.libraryRequest) return;
        const rows = scan.demos;
        if (!Array.isArray(rows)) throw new Error(rows?.error || this.t('noDemos'));
        if (extract) this.libraryIssues = scan.issues || [];
        this.setDemoRows(rows);
        if (!keepError) this.libraryError = "";
      } catch (e) {
        if (request !== this.libraryRequest) return;
        if (!keepError) this.libraryError = e.name === 'AbortError' ? this.t('libraryTimeout') : e.message;
      }
      this.demosLoaded = true;
      this.libraryRefreshing = false;
      // A read-only scan cannot resolve an archive error. Keep it visible.
      if (this.libraryDownloadPending) this.loadDemos(false, !!this.libraryError);
    },

    async pickDemo(path) {
      if (this.reel.commentaryOnly) this.switchCommentaryDraft(false);
      const request = ++this.inspectRequest;
      this.utilityOpen = this.executeOpen = false;
      this.libraryOpen = false;
      this.showRun = false; this.setupOpen = false; this.reelOpen = false; this.customRounds = false; this.skipWaiting = false; this.lastPath = path;
      this.inspecting = true; this.inspectError = ""; this.demo = null; this.player = null;
      try {
        const info = await this.post("/api/inspect", { path });
        if (request !== this.inspectRequest) return;
        this.demo = info;
        this.loadDemos();  // the list now knows this demo's map
        this.chosenRounds = this.roundList.slice();
      } catch (e) {
        if (request !== this.inspectRequest) return;
        this.inspectError = e.message === "not_a_demo" ? this.t("notDemo") : e.message;
      }
      this.inspecting = false;
      this.scrollContentTop();
    },
    async browse() {
      if (this.libraryRefreshing || this.batchSubmitting) return;
      const request = ++this.libraryRequest;
      const draft = this.libraryDraft, inspection = this.inspectRequest;
      this.libraryRefreshing = true;
      try {
        const r = await this.post("/api/browse", {multiple:!draft?.commentaryOnly});
        if (request !== this.libraryRequest) return;
        this.libraryRefreshing = false;
        if ((draft?.commentaryOnly || this.libraryDraft?.commentaryOnly) &&
            (inspection !== this.inspectRequest || draft !== this.libraryDraft)) return;
        if (r.demos) {
          this.setDemoRows(r.demos); this.demosLoaded = true; this.libraryError = "";
          this.libraryIssues = r.issues || [];
        }
        const paths = r.paths || (r.path ? [r.path] : []);
        if (r.demos && !paths.length && !this.libraryIssues.length) this.toast(this.t('noPackedDemos'));
        if (!paths.length || this.batchSubmitting) return;
        if (draft?.commentaryOnly) {
          if (paths.length === 1) return this.chooseCommentaryDemo(paths[0]);
          this.openLibrary(); this.toast(this.t('commentarySingle')); return;
        }
        if (!this.libraryDraft && paths.length === 1) return this.pickDemo(paths[0]);
        if (!this.libraryDraft) this.toggleMatchBatch();
        if (!r.demos) await this.loadDemos();
        if (!this.libraryDraft?.commentaryOnly) await this.addSources(paths, this.libraryDraft);
      } catch (e) {
        if (request === this.libraryRequest) this.libraryRefreshing = false;
        this.toast(e.message);
      } finally {
        if (request === this.libraryRequest && this.libraryDownloadPending) this.loadDemos();
      }
    },
    applyBatchPlayer(sid) {
      this.matchBatch.steamid = sid;
      for (const src of this.matchBatch.sources)
        if (this.playerIn(src.info, sid)) src.steamid = sid;
    },
    get batchReady() {
      const rows = this.matchBatch?.sources || [];
      return !this.batchSubmitting && !this.whyNotSetup && rows.length > 0
        && rows.every(s => !s.loading && !s.error && this.playerIn(s.info, s.steamid));
    },
    async queueMatchBatch() {
      if (!this.batchReady) return;
      this.batchSubmitting = true;
      const draft = this.matchBatch, request = this.inspectRequest;
      const selection = () => draft.sources.map(s => ({path:s.path, steamid:s.steamid,
        name:this.playerIn(s.info, s.steamid)?.name, map:s.info.map_pretty || "", continuous_match: !draft.skipWaiting}));
      const matches = selection();
      try {
        const signature = JSON.stringify(matches);
        if (draft.signature !== signature) {
          draft.batchId = crypto.randomUUID();
          draft.signature = signature;
        }
        const players = new Map(matches.map(m => [m.steamid, {kind:'match', steamid:m.steamid, name:m.name}]));
        if (!await this.checkRecording([...players.values()])) return;
        if (request !== this.inspectRequest || draft !== this.matchBatch ||
            draft.sources.some(s => s.loading || s.error) || signature !== JSON.stringify(selection())) return;
        const j = await this.post("/api/queue/add-matches", {matches, batch_id:draft.batchId});
        this.queue = j.queue; this.job = j;
        if (this.matchBatch === draft) this.matchBatch = null;
        this.toast(this.t('batchQueued', {n:matches.length}));
      } catch (e) { this.toast(e.message); }
      finally { this.batchSubmitting = false; }
    },
    async confirmFolders() { this.prefs = await this.post("/api/folders/confirm"); this.loadDemos(true); },
    async chooseFolder(which) {
      this.prefs = await this.post("/api/folder", { which });
      if (which === "demos") this.loadDemos(true);
    },
    // Full settings saves go one at a time, in the order they were asked for: the local
    // server answers on separate threads, and an older save stored last would put its
    // values back. Only the newest answer replaces what the page shows, with sliders
    // being dragged kept on top. The match order, the music, the reel style and the
    // saved styles have their own requests, so a save never sends an older copy of them.
    savePrefs(patch = null) {
      // Permission and network switches are written only by their own controls.
      // A preflight or appearance change must not re-enable them from a stale tab.
      const {demo_order, mode_order, music_library, reel_fx, fx_presets,
             agent_access, agent_http, agent_http_port, music_online, music_recommend, ...general} = this.prefs;
      const settings = patch || general;
      const n = ++this.prefsSaves;
      this.prefsSaving++;
      const saved = this.prefsWrite.catch(() => {}).then(() => this.post("/api/prefs", settings));
      this.prefsWrite = saved;
      return saved.then(prefs => {
        if (n === this.prefsSaves) this.prefs = Object.assign(prefs, this.appearanceDraft);
      }).finally(() => { this.prefsSaving--; });
    },

    pickPlayer(p) { this.player = p; },
    get roundList() { return Array.from({ length: this.demo?.rounds || 0 }, (_, i) => i + 1); },
    toggleRound(r) {
      const i = this.chosenRounds.indexOf(r);
      if (i >= 0) this.chosenRounds.splice(i, 1); else this.chosenRounds.push(r);
    },
    allRounds() { this.chosenRounds = this.roundList.slice(); },
    noRounds() { this.chosenRounds = []; },
    roundTitle(r) {
      const k = this.player?.rounds_k?.[r - 1] || 0;
      return this.t("roundTip", { r, k, d: this.player?.rounds_died?.[r - 1] ? this.t("roundTipDied") : "" });
    },

    get missingTools() { return [!this.setup.hlae && "HLAE", !this.setup.ffmpeg && "FFmpeg"].filter(Boolean); },
    get toolsHelp() {
      const m = this.missingTools;
      return this.t("ckToolsHelp", { list: m.join(this.lang === "zh" ? " 和 " : " and "), size: m.includes("FFmpeg") ? "~100 MB" : "~10 MB" });
    },
    get ready() { return !!(this.prefs.folders_set && (this.setup.cs2 || this.setup.placeholder) && this.setup.hlae && this.setup.ffmpeg && !this.setup.anticheat?.length); },
    get setupNeedsAttention() { return !this.ready || !!this.setup.settings_pending || !!this.setup.problems?.length; },
    get whyNotSetup() {
      if (!this.prefs.folders_set) return this.t("hintFolders");
      if (this.setup.placeholder) return "";
      if (!this.setup.windows) return this.t("needWindows");
      if (!this.setup.hlae || !this.setup.ffmpeg) return this.t("needTools");
      if (!this.setup.cs2) return this.t("needCs2");
      if (this.setup.anticheat?.length) return this.t("needAntiCheat", { list: this.setup.anticheat.join(", ") });
      return "";
    },
    get whyNot() { return this.whyNotSetup || (this.chosenRounds.length ? "" : this.t("needRounds")); },
    get canStart() { return !!this.player && !this.whyNot; },

    async start(watch, trial=false) {
      const all = !this.customRounds;
      const wasRunning = this.job.state === "running";
      const request = this.inspectRequest, demo = this.demo, player = this.player;
      const current = () => request === this.inspectRequest && demo === this.demo && player === this.player &&
        all === !this.customRounds && body.continuous_match === this.continuousSelection &&
        (all || JSON.stringify(body.rounds) === JSON.stringify(this.chosenRounds.slice().sort((a, b) => a - b)));
      const body = { path: this.demo.path, steamid: this.player.steamid, name: this.player.name,
                     rounds: all ? [] : this.chosenRounds.slice().sort((a, b) => a - b), map: this.demo.map_pretty,
                     continuous_match: this.continuousSelection };
      if (trial) body.trial = true;
      if (!await this.checkRecording({kind:'match',...body}) || !current()) return;
      let j;
      try { j = await this.post("/api/queue/add", body); }
      catch (e) { this.toast(e.message); return; }
      this.queue = j.queue; this.job = j;
      if (watch && !wasRunning && !j.queue?.paused && current()) { this.viewId = null; this.showRun = true; }
      else this.toast(this.t("queuedNote", { name: body.name }));
    },
    async retry() {
      const id = this.viewId || this.job.item;
      if (id) { this.queue = await this.post("/api/queue/retry", { id }); this.viewId = null; this.showRun = true; }
    },
    async playTrial(video, id) {
      try {
        const data=await this.post('/api/trial/play',{id});
        if (!video?.isConnected || id !== (this.viewingItem ? this.viewId : this.job.item)) return;
        video.src=data.src;
        await video.play();
      } catch(e) { this.toast(e.message); }
    },
    async recordTrialSelection() {
      const original=this.res;
      const id=this.viewingItem ? this.viewId : this.job.item;
      const task=this.queue.items.find(i=>i.id===id);
      if (!task || !original.trial) return;
      if (!await this.checkRecording({kind:task.kind,items:task.reel,steamid:task.steamid,name:task.name,
                                       trial_source:id})) return;
      try {
        const j=await this.post('/api/trial/record',{id});
        this.queue=j.queue; this.job=j; this.showRun=true;
        if(j.item===j.queued && !j.queue.paused) this.viewId=null;
        else { this.viewId=id; this.toast(this.t('queuedNote',{name:task.name})); }
      } catch(e) { this.toast(e.message); }
    },
    async retryItem(id) { this.queue = await this.post("/api/queue/retry", { id }); },
    async removeItem(id) { this.queue = await this.post("/api/queue/remove", { id }); if (this.viewId === id) { this.viewId = null; this.showRun = false; } },
    async clearQueue() { this.queue = await this.post("/api/queue/clear"); },
    async resumeQueue() { this.queue = await this.post("/api/queue/resume"); },
    openItem(it) {
      if (this.commentaryEditor) this.closeCommentaryEditor();
      if (this.reel.commentaryOnly || it.commentary) this.switchCommentaryDraft(!!it.commentary);
      this.page = '';
      this.closeVideo();
      this.videosOpen = false;
      this.settingsOpen = false; this.setupOpen = false; this.reelOpen = false;
      const mode = it.reel?.[0]?.mode;
      if (this.analysisMode && mode !== this.analysisMode) this.libraryOpen = true;
      this.utilityOpen = mode === 'utility';
      this.executeOpen = mode === 'execute';
      if (this.analysisMode) this.libraryOpen = false;
      this.viewId = it.state === "running" ? null : it.id;
      this.showRun = true;
    },
    async cancel() { const j = await this.post("/api/cancel"); this.queue = j.queue || this.queue; this.job = j; },
    async again(toReel = false) {
      this.viewId = null; this.showRun = false;
      if (toReel && !this.analysisMode) this.reelOpen = true;
      if (this.job.state !== "running") this.job = await this.post("/api/reset");
    },
    async openPath(path, select = false) {
      if (!path) { this.toast(this.t("openMissing")); return; }
      try { await this.post("/api/open", { path, select }); }
      catch (e) { this.toast(e.message === "missing" ? this.t("openMissing") : this.t("openFailed", { e: e.message })); }
    },
    openUrl(url) { this.post("/api/open-url", { url }); },
    // An old demo today's CS2 can't play: convert a copy, then read the demo again.
    async convertDemo(path, src = null) {
      if (!path || this.upgradingDemo) return;
      this.upgradingDemo = path;
      try {
        await this.post("/api/upgrade-demo", { path });
        this.toast(this.t('demoConverted'));
        if (src) this.inspectReelSource(src);
        else if (this.lastPath === path && this.demo) this.demo = { ...this.demo, upgrade: "", upgraded: true };
      } catch (e) {
        this.toast(this.t('demoConvertFailed', { e: e.message }));
      } finally {
        this.upgradingDemo = "";
      }
    },
    async copy(text) {
      try { await navigator.clipboard.writeText(text); }
      catch (e) {
        const ta = document.createElement("textarea"); ta.value = text; document.body.appendChild(ta);
        ta.select(); document.execCommand("copy"); ta.remove();
      }
      this.toast(this.t("copied"));
    },
    toast(text) {
      const id = ++this.toastSeq;
      this.toasts.push({ id, text });
      setTimeout(() => { this.toasts = this.toasts.filter(m => m.id !== id); }, 3500);
    },
    get winnerIndex() {
      const t = this.demo?.teams || [];
      if (t.length < 2 || t[0].score == null || t[0].score === t[1].score) return -1;
      return t[0].score > t[1].score ? 0 : 1;
    },
    // rough overall progress; recording rounds is most of the time
    get stages() {
      if (this.job.trial && this.job.kind === 'match') return ['read','record','overlays','compose'];
      const base = this.job.kind === "reel" ? ["read", "record", "cut"] : ["read", "record", "overlays", "intro", "compose", "extras"];
      return base;
    },
    // HLAE reports a single START/END pair for an uninterrupted match.
    // Until it finishes, elapsed time is known but a percentage isn't.
    get recordingContinuous() {
      return this.job.state === "running" && this.job.stage === "record" && this.job.continuous_match === true;
    },
    get progressPct() {
      const j = this.job;
      if (this.recordingContinuous) return null;
      if (j.state === "done") return 100;
      const [a, b] = j.step || [0, 0], f = b ? Math.min(a / b, 1) : 0;
      if (j.kind === "reel") {     // each demo: read then record; then cutting at the end
        if (j.stage === "cut") return Math.round(85 + 15 * f);
        const [si, sn] = j.source?.[1] ? j.source : [1, 1];
        const within = j.stage === "record" ? 0.15 + 0.85 * f : 0.05;
        return Math.round(85 * ((si - 1 + within) / sn));
      }
      const span = { read: [2, 5], record: [5, 66], overlays: [66, 76], intro: [76, 79], compose: [79, 95],
                     extras: [95, 100] }[j.stage] || [0, 0];
      return Math.round(span[0] + (span[1] - span[0]) * f);
    },
    get viewingItem() { return this.viewId !== null && this.viewId !== this.job.item; },
    get runVisible() { return this.showRun && (this.viewingItem || this.job.state !== "idle"); },
    get res() {
      if (this.viewingItem) {
        const it = this.queue.items.find(i => i.id === this.viewId);
        if (it) return { ...it, player: it.name };
      }
      return this.job;
    },
    thumbOf(r) {
      if (r.cover) return r.cover;
      const p = r.result || ""; const i = Math.max(p.lastIndexOf("\\"), p.lastIndexOf("/"));
      return p.slice(0, i + 1) + "parts" + p[i] + "intro.png";
    },
    async install() { this.setup = await this.post("/api/install", { what: "all" }); },
    async restoreSettings() {
      try { this.setup = await this.post("/api/restore-settings"); }
      catch (e) { this.toast(e.message); }
    },

    roundDone(r) {
      return this.job.recorded.includes(r) || this.stages.indexOf(this.job.stage) > this.stages.indexOf("record");
    },
    get recordTotal() { return this.job.stage === "record" ? this.job.step[1] : 0; },
    get runRounds() {
      if (this.job.continuous_match) return [];
      return this.job.planned.length ? this.job.planned : this.roundList;
    },
    get runTitle() {
      const r = this.res, n = r.player || "";
      if (r.trial) return (this.lang==='zh'
        ? {running:'正在试录',done:'试录完成',error:'试录未完成',cancelled:'已停止试录',queued:'试录已排队'}
        : {running:'Recording sample',done:'Sample ready',error:'Sample failed',cancelled:'Sample stopped',queued:'Sample queued'})[r.state] || '';
      if (r.kind === "reel") return { running: this.t("making", { name: n }), done: this.t("reelDone"), error: this.t("failed"), cancelled: this.t("stopped") }[r.state] || "";
      return { running: this.t("recording", { name: n }), done: this.t("recorded"), error: this.t("failed"), cancelled: this.t("stopped") }[r.state] || "";
    },
    get runSub() {
      const r = this.res;
      if (r.trial) {
        const s=r.sample || {};
        const reasons=this.lang==='zh' ? {kill:'击杀',death:'死亡',round:'回合片段',duel:'双人对位',clutch:'残局'}
          : {kill:'Kill',death:'Death',round:'Gameplay',duel:'Duel',clutch:'Clutch'};
        return [s.map,s.round ? this.t('roundN',{r:s.round}) : '',s.player,reasons[s.reason]].filter(Boolean).join(' · ')
          || (this.lang==='zh'?'从所选回合取约 10 秒实战画面':'About 10 seconds of gameplay from your selection');
      }
      const item = this.queue.items.find(i => i.id === (this.viewingItem ? this.viewId : this.job.item));
      const map = item?.map || "";
      if (r.kind === "reel") return r.state === "done" ? (r.player || "") : map;
      if (r.state === "running") return [map, item ? this.matchKindLabel(item) : ""].filter(Boolean).join(" · ");
      return [r.player, map].filter(Boolean).join(" · ");
    },
    stageLabel(s) {
      const src = this.job.source || [0, 0];
      if (s === "record" && this.job.continuous_match) return this.t("stage_continuous");
      if (s === "read" && this.job.kind === "reel" && src[1] > 1) return this.t("reelStageRead", { a: src[0] || 1, b: src[1] });
      return this.t("stage_" + s);
    },
    stageClass(s) {
      const order = this.stages, cur = order.indexOf(this.job.stage);
      const i = order.indexOf(s);
      if (this.job.state === "done") return "done";
      if (i < cur) return "done";
      if (i === cur) return this.job.state === "running" ? "now" : (this.job.state === "error" ? "fail" : "todo");
      return "todo";
    },

    niceDemoName(d) { return d.name.replace(/\.dem(\.(zst|gz|bz2))?$/i, ""); },
    shortPath(p) { return (p || "").replace(/^.*[\\/](.+[\\/].+)$/, "…\\$1"); },
    clock(s) { s = Math.round(s); return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"); },
    mb(n) { return (n / 1048576).toFixed(0) + " MB"; },
    ago(ts) {
      const s = Date.now() / 1000 - ts, zh = this.lang === "zh";
      if (s < 3600) return zh ? Math.max(1, Math.round(s / 60)) + " 分钟前" : Math.max(1, Math.round(s / 60)) + " min ago";
      if (s < 86400) return zh ? Math.round(s / 3600) + " 小时前" : Math.round(s / 3600) + " h ago";
      return new Date(ts * 1000).toLocaleDateString(zh ? "zh-CN" : "en-GB", { month: "short", day: "numeric" });
    },
  }));
});
