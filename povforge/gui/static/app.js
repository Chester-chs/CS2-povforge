// PovForge app page (Alpine.js component).

const TEXT = {
  zh: {
    workspace: "比赛列表", addDemoFiles: "添加 Demo 文件", modeKills: "Demo击杀视角", modeKillsDeaths: "Demo击杀和死亡视角", modeDuel: "双人对位数据",
    modeCoop: "残局配合", modeCoopHelp: "可从多场比赛勾选残局，按比赛和回合顺序拼接。每局结束后播放所选对手视角。",
    coopDirector: "镜头安排", coopAuto: "自动", coopManual: "手动切换", coopAutoHelp: "选回合即可。软件会选主视角，队友击杀后插入回放，再回到主画面。", coopEmpty: "所选比赛中没有找到符合条件的残局。",
    coopTiming: "主视角 {name} · 提前 {lead} 秒开始 · 回合结果停留 {hold} 秒",
    coopPrimary: "主选手", coopMate: "队友", coopPickMate: "选择队友", coopNoMate: "这场比赛里没有这名选手与队友一同成为最后两人的回合。",
    coopRounds: "选择残局回合", coopNoRound: "请先选择主选手和队友，再勾选要录的回合。",
    coopShots: "第一人称切换", coopShotsHelp: "从主选手视角开始。一人阵亡后自动跟随存活的队友；两人均阵亡时，回合状态卡保留到回合结束。",
    coopAt: "距残局开始（秒）", coopTo: "切换至", coopAdd: "添加切换", coopCut: "{time} 切到 {name}",
    coopCutLimit: "双方同时存活约 {time}，可在这段时间内添加切换。", coopInvalidCut: "选择双方均存活的时间，并切换到另一名选手。",
    coopTail: "本回合的对手视角", coopTailHelp: "勾选要回放的击杀。胜利横幅后按击杀顺序播放，从对手阵亡前 5 秒开始，倒地后最多保留 3 秒。观战镜头离开对手时直接接下一段。", coopNoKills: "这个残局没有可重放的对手击杀。",
    coopClutchLength: "{allies} 对 {n} · {time}", coopMainEstimate: "主体时长包含已安排的队友回放与回合结算画面。对手回放另计。",
    settingsAppearance: "外观", settingsGeneral: "通用与存储", settingsSaving: "保存与文件夹", settingsAuto: "官匹自动录制", settingsAbout: "关于与更新", backRecording: "返回录制",
    recordingSettings: "录制与保存", themeHelp: "应用于主界面和弹出窗口。", fontLabel: "字体", fontHelp: "应用于整个界面；缺少所选字体时使用系统字体。",
    font_system: "系统默认", font_segoe: "Segoe UI", font_yahei: "微软雅黑", font_simsun: "宋体", font_arial: "Arial",
    popupRadius: "弹出窗口圆角", popupRadiusHelp: "调整软件内的对话框，不改变 Windows 系统窗口。", appearancePreview: "弹窗预览", appearanceExample: "比赛已准备好，可以开始选择选手。",
    aboutDescription: "开源的 CS2 Demo 视频制作工具。将比赛回放制作成第一人称 POV、事件片段或高光集锦。",
    aboutResources: "项目资源", sourceCode: "源代码", userGuide: "使用指南", thirdParty: "开源组件", releaseNotes: "版本记录", updatesLabel: "软件更新", aboutUpdateHelp: "从 GitHub 官方项目发布页检查和安装更新。", aboutVersion: "当前版本 {v}",
    modeKillsHelp: "相邻击杀连续播放，末杀后约 2 秒切走。如果选手在 5 秒内阵亡，保持本人视角直到倒地。",
    showKillCounter: "显示击杀数", killCounterHelp: "每次击杀时在雷达下方加 1，跨回合和地图累计。",
    modeKillsDeathsHelp: "收录所选选手的击杀与死亡，始终使用本人第一人称，按回合和时间排列，相邻片段自动合并。",
    modeDuelHelp: "选择两名对手，收录双方互相击杀的交手；每次先播放 A 的第一人称，再播放 B 的第一人称。",
    oneDemoFolder: "可以添加多个 Demo 文件夹。比赛列表会显示这些文件夹及其子文件夹中的比赛。",
    libraryHelp: "选择一场比赛录制选手 POV，或批量选择多场，每场单独生成一个视频。",
    batchSelect: "批量选择", batchCancel: "退出批量选择", batchCommon: "统一选择选手", batchPick: "为每场比赛选择录制选手，也可以把同一位选手应用到他参加的比赛。",
    batchQueue: "加入队列 · {n} 场整场录像", batchQueued: "已将 {n} 场整场录像加入队列",
    sourcesReading: "正在解析所选比赛…", sourceFailed: "有比赛读取失败，请重试或移除该场。",
    configureBatch: "选择选手 · 已选 {n} 场", includedMatches: "当前剪辑已包含所选 {total} 场中的 {used} 场",
    libraryReelHelp: "选择一场或多场比赛，继续挑选选手和集锦内容。",
    searchDemos: "搜索地图或文件名", demoCount: "{n} 场比赛", demosFound: "已找到 {n} 场比赛", cachedDemo: "已保存解析", newDemo: "待解析",
    matchLimit: "单次最多选 {n} 场", fillSelection: "按列表顺序选满 {n} 场", selectListed: "选中当前列表全部比赛",
    moveMatch: "拖动调整比赛顺序，也可按 ↑ 或 ↓", matchUp: "上移比赛", matchDown: "下移比赛",
    resetDemoOrder: "恢复默认顺序", seriesMap: "图 {n}", orderSaveError: "比赛顺序未能保存",
    selectionFull: "本次已选满 {n} 场。取消一场后可以换选。",
    cacheHelp: "解析结果自动保存，重启后也可复用。文件或解析规则变化时会重新读取。",
    continueReel: "继续 · 已选 {n} 场", backLibrary: "返回比赛列表", chooseDemos: "选择比赛",
    enterWorkspace: "开始选择比赛", checkEnvironment: "有准备项目需要处理，查看详情", environment: "环境检查",
    loadingLibrary: "正在载入比赛列表…", noMatches: "没有匹配的比赛", trySearch: "试试其他地图或文件名。",
    byPlayer: "按选手 ID 建文件夹", byPlayerHelp: "首次录制时自动创建，以选手的游戏 ID 命名；以后复用。也可以为选手单独选择保存文件夹。", chooseFolder: "选择文件夹…", useDefaultFolder: "恢复默认", selectionTotals: "{name} · 所选回合共击杀 {k} 次 · 共死亡 {d} 次", duelTotals: "{name} · 双方交手中击杀 {k} 次 · 死亡 {d} 次",
    folderOf: "{name} 的文件夹", folderTaken: "已经有这个名字的文件夹了。", folderBusy: "正在录制，录完再改名。",
    linkPaste: "粘贴链接", linkRead: "读取", linkHint: "B 站、YouTube 等视频页的链接，或直接的 .mp4 地址", linkBad: "请粘贴以 http 开头的链接。",
    analyzingLink: "正在下载并分析 {name}…", analyzingLinkHelp: "只下载低清晰度的一份，读完就删，通常不到一分钟。",
    recRes: "输出分辨率", recResHelp: "固定输出 1920×1080。",
    res_1080: "1080P",
    recFps: "录制帧率", recFpsHelp: "选择帧率；数值越高，录制越耗时、文件越大。", fpsN: "{n} 帧",
    musicAdd: "上传音乐…", musicOff: "不加音乐", musicHelp: "添加整首音乐，可打开自动卡点，按 Demo 击杀时间选择强拍片段。不够长时回退为循环播放，末尾淡出。上传过的音乐会保留。",
    modesLabel: "做什么", modeMatch: "Demo整场录制", demosForReel: "点选要用的 demo", reelPickLeft: "点「选择比赛」返回比赛列表，可以选择多场比赛。",
    styleTitle: "成片风格", styleHelp: "导入成片后先预览、选择时间段并描述想要的特效，查看可实现方案后再应用。当前支持常见剪辑效果，物体跟踪与复杂粒子效果暂不支持。",
    stylePlain: "不加效果", styleUnsaved: "{name}（未命名）", styleMix: "混搭", mixHelp: "也可以按项挑：每一项都来自你导入过的成片。",
    fromList: "来自 {list}",
    fxCamera: "视角重放",
    nativeRadar: "游戏原版雷达", nativeRadarHelp: "录下 CS2 自带的小地图。切换后，缺少对应素材的回合会重新录制。",
    cameraHelp: "主画面始终使用所选玩家的第一人称视角。",
    cameraVictimAppend: "受害者视角", cameraVictimHelp: "为每次击杀额外录制对手阵亡前 5 秒和倒地后最多 3 秒的画面。观战镜头离开对手时直接接下一段。可在对应击杀后回放，也可统一放在片尾。",
    presetNameLabel: "给这组效果起个名字，存成你的预设", presetSaveRef: "存成预设", presetSaved: "已存为预设「{name}」，以后在上面的预设里直接选。",
    presetReplace: "已有同名预设，保存会替换它。", fromFile: "来自 {name}", vNone: "无", vYes: "有", vNo: "没有", vAbout: "约 {s} 秒", vTimes: "{n} 处",
    vAlso: "也有 {list}", vMatch: "{kind}，会照着它调", vPace: "每段约 {s} 秒，{kind}", vMusic: "有，约 {bpm} BPM", nowLabel: "当前效果：{text}", nowPlain: "当前：原样拼接，不加效果",
    fxTitle: "效果", fxHelp: "录制前选好，合成集锦时加上。不选就是原样拼接。", fxCopy: "导入成片…",
    preset_plain: "原样", preset_hype: "燃", preset_cinematic: "电影感", preset_clean: "简洁", presetRef: "照参考视频", presetCustom: "自定义",
    fxSave: "存为我的预设", fxSaveName: "给这组效果起个名字", save: "保存",
    fxIntro: "开头", intro_none: "无", intro_fade: "黑场渐入", intro_title: "标题卡", introText: "标题", introSub: "副标题",
    fxTransition: "转场", fxTransitionHelp: "段与段之间怎么切", fxLength: "时长", sec: "{s} 秒", gradeLike: "照着成片调色",
    tr_cut: "硬切", tr_flash: "闪白", tr_black: "黑场", tr_dissolve: "叠化", tr_slide: "推移", tr_wipe: "擦除", tr_zoom: "缩放", tr_blur: "模糊", tr_pixel: "像素化",
    fxKills: "击杀特效", fxKillsHelp: "击杀那一刻加上", k_slowmo: "慢动作", k_zoom: "放大", k_flash: "闪白", k_shake: "震动",
    fxScope: "加在哪些击杀上", scope_all: "每个击杀", scope_last: "每段最后一杀", scope_final: "只在全片最后一杀", slowAt: "{x} 倍速",
    fxGrade: "调色", g_none: "原色", g_vivid: "鲜艳", g_cinematic: "电影感", g_cool: "冷色", g_warm: "暖色", g_bw: "黑白", g_match: "照参考视频",
    fxBars: "电影黑边", fxBarsHelp: "上下加黑边（2.35:1）",
    fxOutro: "结尾", o_none: "无", o_fade: "渐黑", o_freeze: "定格", o_card: "结尾卡", outroText: "结尾文字", outroTextDefault: "感谢观看",
    fxPace: "节奏", fxPaceHelp: "每段在击杀前后留多久", pace_tight: "紧凑", pace_normal: "标准", pace_long: "舒缓",
    fxMusic: "背景音乐", musicNone: "不加", musicPick: "选择音乐…", musicVol: "音乐音量 {v}%", gameAudio: "游戏声音",
    game_keep: "保留", game_low: "调低", game_mute: "静音",
    analyzing: "正在分析 {name}…", analyzingHelp: "视频越长越久，通常一分钟内。", analyzeFailed: "没能分析这个视频",
    repTitle: "从 {name} 读到的效果，已填进下面的设置", repNothing: "没找到明显的特效：硬切、原色。",
    repNote: "做出来是同样的风格和节奏，不是逐帧复制。下面还可以再改。",
    rep_intro: "开头：{kind}（约 {s} 秒）", rep_transition: "转场：{kind}，约 {s} 秒（{n} 处）", rep_cuts: "转场：硬切（{n} 处）", rep_mixed: "；也有 {list}",
    rep_pace: "每段约 {s} 秒（{kind}）", rep_kill: "击杀特效：{kind}（{n} 处）", rep_colour: "调色：{kind}，会照着它调", rep_letterbox: "有电影黑边",
    rep_outro: "结尾：{kind}（约 {s} 秒）", rep_music: "有背景音乐（约 {bpm} BPM）",
    look_natural: "自然", look_vivid: "鲜艳", look_muted: "偏淡", look_warm: "偏暖", look_cool: "偏冷", look_bw: "黑白",
    reelNav: "高光集锦", makeReel: "做集锦", reelTitle: "高光集锦", reelBody: "选择多杀、残局或自选回合，制作第一人称高光集锦。可指定参考成片里的特效，并让背景音乐按 Demo 击杀时间自动卡点。",
    reelName: "名称", reelSources: "素材", reelSourcesHelp: "拖动手柄或用上下箭头调整比赛顺序", reelPlayer: "选手",
    reelSame: "同一个人", reelEach: "每场分别选", reelEachHelp: "在上面每场 demo 的右边选这场用哪位选手。", reelPlayerIn: "{name}（{n} 场）", reelNotIn: "这场没有这名选手", reelPick: "选择选手",
    reelItems: "集锦内容", reelItemsHelp: "自动挑出 3 杀以上和残局获胜的回合，按素材顺序排列，每场最精彩的回合放在该场最后。拖动或用箭头可调整片段顺序。",
    reelEmpty: "还没有回合。先勾选 demo 和选手，或从下面“其他回合”里加。", reelMore: "其他回合（{n}）",
    reelCount: "{n} 段", roundN: "第 {r} 回合", tagClutch: "1v{n} 残局", tagHs: "{n} 爆头", kills1: "{n} 杀",
    reelMake: "开始制作", reelQueue: "加入队列", reelNeedItems: "至少加一个回合。", up: "上移", down: "下移", add: "加入",
    stage_cut: "剪辑集锦", making: "正在制作 {name}", reelDone: "集锦做好了", anotherReel: "再做一个集锦", reelDefault: "{name} 高光集锦", reelDefaultMany: "高光集锦",
    reelSummary: "{matches} 场比赛 · {n} 段", reelEmptySources: "demo 文件夹里还没有 demo。", reelStageRead: "读取 demo（第 {a} / {b} 场）",
    foldersTitle: "文件夹", demoFolderLabel: "从这里读取 demo", outputFolderLabel: "成片保存到", useFolders: "就用这两个",
    foldersHelp: "PovForge 会列出 demo 文件夹里的 demo，做好的视频放进保存文件夹。之后可以随时在这里或设置里更改。",
    hintFolders: "先选择 demo 和成片的文件夹",
    workFiles: "工作文件", workUsed: "可清理 {size}", workNone: "没有可清理的文件", open: "打开", clean: "清理", cleanSure: "确定删除？", cleaning: "正在清理…",
    workHelp: "清理录制计划、位置与按键数据及原始片段。已发布视频的回合和击杀跳转标记会保留。再次录制需要重新准备素材。请把自己的 Demo 存在工作目录以外。",
    cleaned: "已清理 {size}", workBusy: "请等解析和录制完成，并关闭成片剪辑后再清理。",
    settings: "设置", appearance: "外观", appAuto: "自动", appLight: "浅色", appDark: "深色", accent: "强调色", language: "语言",
    acc_blue: "蓝色", acc_purple: "紫色", acc_pink: "粉色", acc_red: "红色", acc_orange: "橙色", acc_yellow: "黄色", acc_green: "绿色", acc_graphite: "石墨色",
    checkUpdate: "检查更新", upChecking: "正在检查更新…", upCurrent: "已是最新版本", upCurrentBody: "PovForge {v} 是目前最新的版本。",
    upAvailable: "PovForge {v} 可以更新了", upYouHave: "你现在用的是 {v}。", upInstall: "更新并重新打开", upOpenPage: "去下载页面",
    upDownloading: "正在下载 PovForge {v}（只下载有变化的文件）", upMb: "{a} / {b} MB", upInstalling: "正在安装…",
    upInstallingBody: "PovForge 会关闭，装好后自动重新打开，设置都会保留。", upError: "更新没有完成", upBusy: "正在录制，录完再更新。",
    later: "以后再说", ok: "好", close: "关闭", cancel: "取消", upStarting: "正在准备更新…",
    upTimeout: "连接 GitHub 超时。检查一下网络后重试。", upNotStarted: "更新没能开始，请重试。",
    povOf: "{name} 的第一人称视角",
    finishSetup: "完成准备工作", hintCs2: "没找到 CS2", hintTools: "需要下载录制组件", hintAc: "请先退出反作弊客户端",
    someRounds: "选择回合", won: "胜", change: "更改…", failedTitle: "录制没有完成", notDemo: "这不是 CS2 的 demo 文件（.dem、.dem.zst、.dem.gz）。",
    playerCol: "选手", readyAll: "就绪", notReady: "未就绪", pickTitle: "选择选手", roundsHelp: "点一下选中或取消。小点是击杀数，红线表示这回合阵亡。",
    legendPicked: "要录", optsTitle: "成片内容", recordShort: "开始录制",
    optIntroHelp: "FACEIT 计分板截图和比赛时间", optMinimapHelp: "左上角雷达和队友位置",
    optKeyboardHelp: "画面下方显示按键和鼠标", optEnemiesHelp: "雷达上也画出敌人",
    optHighlightsHelp: "另存一个只有击杀片段的短视频", optUploadHelp: "生成封面图、投稿标题和章节",
    queueTitle: "录制队列", clearDone: "清除已完成", resume: "继续队列", remove: "移除",
    queueIt: "把 {name} 加入队列", addQueue: "加入队列，接着选", queuedNote: "{name} 已加入队列。", nRounds: "{n} 个回合", wholeMatch: "整场",
    st_queued: "排队中", st_running: "录制中", st_done: "完成", st_error: "失败", st_cancelled: "已停止",
    optHighlights: "精华版", optUpload: "封面和简介", stage_extras: "生成精华版、封面和简介",
    playHighlights: "播放精华版", titleLabel: "投稿标题", copy: "复制", copied: "已复制", openDesc: "打开简介和章节",
    updateAvail: "更新到 {v}", download: "下载",
    setupTitle: "开始之前", setupBody: "录制前需要准备好下面几项，只需要做一次。",
    ckCs2: "安装 Steam 和 CS2", ckCs2Help: "在 Steam 里安装 Counter-Strike 2，装好后这里会自动变绿。",
    ckTools: "下载录制组件", ckToolsHelp: "点下面的按钮，自动从官方 GitHub 下载 {list}（{size}），不用自己找。", ckToolsDone: "已就绪。",
    ckAc: "退出反作弊客户端", ckAcDone: "FACEIT、5E、完美世界都没有在运行。",
    ckDemo: "准备一个 demo", ckDemoHelp: "从 FACEIT 比赛房间或 HLTV 下载 demo，放进 demo 文件夹即可。", ckDemoDone: "文件夹里有 {n} 个 demo，可在比赛列表中选择。",
    offlineTitle: "PovForge 已经关闭", offlineBody: "后台程序已退出。重新打开 PovForge 即可继续。",
    demos: "Demo", refresh: "刷新", lookingIn: "正在看：", noDemos: "比赛库里还没有 Demo",
    openFile: "选择 demo 文件…", demoFolder: "添加文件夹", demoFolderHelp: "把 RAR、ZIP 比赛包放进已添加的文件夹或子文件夹，点击刷新即可自动解压。每张地图单独列出。",
    readingArchives: "正在扫描比赛文件并解压新比赛包…", archiveFailed: "无法读取 {name}。{error}",
    noPackedDemos: "所选比赛包中没有可用的 Demo。",
    setup: "准备工作", found: "已就绪", cs2Missing: "没找到，请先在 Steam 安装", notInstalled: "未安装",
    antiCheat: "反作弊", running: "正在运行", closed: "已关闭", installTools: "一键下载录制组件",
    preparing: "准备中…", settingsPending: "上次录制被打断，你的 CS2 设置还没还原。", restoreNow: "立即还原",
    safeNote: "录制不会改动你的 CS2 设置。",
    blankTitle: "选一个 demo", blankBody: "在比赛列表中选择比赛和选手，制作第一人称视频。",
    reading: "正在读取 demo", readingBody: "优先读取已保存的解析。首次打开或文件更新后需要分析，完成后会自动保存。", cantRead: "读不了这个 demo",
    rounds: "回合", minDemo: "分钟", others: "其他",
    pickPlayer: "点一位选手，录他的第一人称视角。", playerPicked: "默认录整场，也可以只选其中几个回合。",
    roundsTitle: "要录的回合", all: "全选", none: "清空",
    legendKill: "这回合的击杀", legendDied: "这回合阵亡",
    optIntro: "片头", optMinimap: "小地图", optKeyboard: "键鼠显示", optEnemies: "小地图显示敌人",
    saveTo: "保存到", record: "录制 {name} 的 POV",
    needRounds: "至少选一个回合。", needTools: "先下载录制组件（左下角一键下载）。", needCs2: "没找到 CS2。",
    needAntiCheat: "请先彻底退出 {list}（托盘图标 → 退出），它会阻止录制。", needWindows: "录制需要在 Windows 上运行。",
    recording: "正在录制 {name}", recorded: "录好了", failed: "没能完成", stopped: "已停止",
    stage_read: "读取 demo", stage_record: "在 CS2 里录制回合", stage_overlays: "生成小地图和键鼠画面",
    stage_intro: "制作片头", stage_compose: "合成视频",
    openMissing: "找不到这个文件，可能已被移动或删除。", openFailed: "没能打开：{e}",
    play: "播放视频", showFolder: "打开所在文件夹", another: "再录一个", retry: "重试", back: "返回",
    stop: "停止录制", details: "详细信息", cancelled: "录制已停止。你的 CS2 设置已还原。",
    retryHint: "重试时已录好的回合会直接复用。",
    roundTip: "第 {r} 回合：{k} 杀{d}", roundTipDied: "，阵亡",
    keep: "CS2 会在录完后自己关闭，期间别用电脑玩游戏。",
  },
  en: {
    workspace: "Matches", addDemoFiles: "Add demo files", modeKills: "Demo kill POV", modeKillsDeaths: "Demo kills and deaths POV", modeDuel: "Head-to-head data",
    modeCoop: "Clutch teamwork", modeCoopHelp: "Pick clutches across matches. Play them in match and round order, with selected opponent replays after each round.",
    coopDirector: "Camera direction", coopAuto: "Automatic", coopManual: "Manual cuts", coopAutoHelp: "Choose a round. PovForge picks the main POV, replays teammate kills, then returns to the action.", coopEmpty: "No eligible clutches were found in the selected matches.",
    coopTiming: "Main POV {name} · {lead}s lead-in · {hold}s round result",
    coopPrimary: "Main player", coopMate: "Teammate", coopPickMate: "Choose teammate", coopNoMate: "No rounds in this match had this player and a teammate as the last two alive.",
    coopRounds: "Choose clutch rounds", coopNoRound: "Choose a main player and teammate, then select the rounds to record.",
    coopShots: "First-person switches", coopShotsHelp: "Start with the main player. When one player dies, follow the survivor. If both die, a round status card covers the remaining time.",
    coopAt: "Seconds into clutch", coopTo: "Switch to", coopAdd: "Add switch", coopCut: "{time} switch to {name}",
    coopCutLimit: "Both players are alive for about {time}. Add switches within this interval.", coopInvalidCut: "Choose a time when both players are alive and switch to the other player.",
    coopTail: "Opponent replays for this round", coopTailHelp: "Choose which kills to replay after the round result, in kill order. Each replay starts 5 seconds before the opponent dies and follows them for up to 3 seconds afterward. When the spectator camera leaves the opponent, the next clip starts.", coopNoKills: "No opponent kills to replay in this clutch.",
    coopClutchLength: "{allies} vs {n} · {time}", coopMainEstimate: "Body time includes scheduled teammate replays and the round result. Opponent replays add extra time.",
    settingsAppearance: "Appearance", settingsGeneral: "General & storage", settingsSaving: "Saving & folders", settingsAuto: "Auto matchmaking", settingsAbout: "About & updates", backRecording: "Back to recording",
    recordingSettings: "Recording & saving", themeHelp: "Applies to the app and its dialogs.", fontLabel: "Font", fontHelp: "Used throughout the app, with system fallback when unavailable.",
    font_system: "System default", font_segoe: "Segoe UI", font_yahei: "Microsoft YaHei", font_simsun: "SimSun", font_arial: "Arial",
    popupRadius: "Dialog corner radius", popupRadiusHelp: "Changes in-app dialogs, not Windows system windows.", appearancePreview: "Dialog preview", appearanceExample: "Your match is ready. Choose a player to continue.",
    aboutDescription: "An open-source CS2 Demo video tool. Turn match replays into first-person POVs, event clips and highlight reels.",
    aboutResources: "Project resources", sourceCode: "Source code", userGuide: "User guide", thirdParty: "Open-source components", releaseNotes: "Release history", updatesLabel: "Software updates", aboutUpdateHelp: "Check and install releases from the official GitHub project.", aboutVersion: "Current version {v}",
    modeKillsHelp: "Nearby kills play continuously. Cut about 2 seconds after the last kill, or follow the player through their death if it comes within 5 seconds.",
    showKillCounter: "Show kill count", killCounterHelp: "Count each kill below the radar, continuing across rounds and maps.",
    modeKillsDeathsHelp: "The selected player's kills and deaths, in their own first person. Ordered by round and time, with adjacent moments merged.",
    modeDuelHelp: "Choose two opponents and their mutual-kill encounters. Each encounter shows A's first-person view, then B's.",
    oneDemoFolder: "You can add several demo folders. The match list includes demos from each folder and its subfolders.",
    libraryHelp: "Choose one match for a player POV, or select multiple matches to record a separate video for each.",
    batchSelect: "Select multiple", batchCancel: "Exit multi-select", batchCommon: "Apply a player across matches", batchPick: "Choose a player for each match, or apply one player to every match they appear in.",
    batchQueue: "Queue full matches ({n})", batchQueued: "Queued {n} full matches",
    sourcesReading: "Reading selected matches…", sourceFailed: "A match could not be read. Retry or remove it.",
    configureBatch: "Choose players ({n} selected)", includedMatches: "{used} of {total} selected matches have clips in this reel",
    libraryReelHelp: "Choose one or more matches, then pick players and moments for your reel.",
    searchDemos: "Search maps or filenames", demoCount: "{n} matches", demosFound: "Matches found: {n}", cachedDemo: "Analysis saved", newDemo: "Needs analysis",
    matchLimit: "Up to {n} per selection", fillSelection: "Select up to {n} in list order", selectListed: "Select all listed matches",
    moveMatch: "Drag to reorder, or press ↑ or ↓", matchUp: "Move match up", matchDown: "Move match down",
    resetDemoOrder: "Restore default order", seriesMap: "Map {n}", orderSaveError: "Could not save match order",
    selectionFull: "You have selected {n} matches. Deselect one to choose another.",
    cacheHelp: "Analysis is saved across restarts. Changed files or parsing rules require a fresh read.",
    continueReel: "Continue with {n} matches", backLibrary: "Back to matches", chooseDemos: "Choose matches",
    enterWorkspace: "Choose a match", checkEnvironment: "Some preparation needs attention. View details", environment: "Environment check",
    loadingLibrary: "Loading matches…", noMatches: "No matching matches", trySearch: "Try another map or filename.",
    byPlayer: "Create a folder per player ID", byPlayerHelp: "The first recording creates a folder named after the player’s in-game ID. Later recordings reuse it. You can choose a different folder for each player.", chooseFolder: "Choose folder…", useDefaultFolder: "Use default", selectionTotals: "{name} · Selected rounds: {k} kills · {d} deaths", duelTotals: "{name} · Mutual encounters: {k} kills · {d} deaths",
    folderOf: "{name}'s folder", folderTaken: "There is already a folder with this name.", folderBusy: "A recording is running; rename it when it's done.",
    linkPaste: "Paste a link", linkRead: "Read", linkHint: "A Bilibili, YouTube or other video page, or a direct .mp4 address", linkBad: "Paste a link starting with http.",
    analyzingLink: "Downloading and reading {name}…", analyzingLinkHelp: "Only a small copy is downloaded and deleted afterwards; usually under a minute.",
    recRes: "Output resolution", recResHelp: "Fixed output at 1920×1080.",
    res_1080: "1080P",
    recFps: "Frame rate", recFpsHelp: "Choose a frame rate. Higher rates take longer to record and use more storage.", fpsN: "{n} fps",
    musicAdd: "Add music…", musicOff: "No music", musicHelp: "Add a full song and optionally sync its strong beats to Demo kill times. Short tracks fall back to looping, with a fade at the end. Songs are remembered for next time.",
    modesLabel: "What to make", modeMatch: "Whole match", demosForReel: "Pick demos for the reel", reelPickLeft: "Use Choose matches to return to the match list and select several matches.",
    styleTitle: "Style", styleHelp: "Preview a reference, select a time range and describe the wanted effect. Review the proposal before applying. Common editing effects are supported; object tracking and complex particles are not.",
    stylePlain: "No effects", styleUnsaved: "{name} (unnamed)", styleMix: "Mixed", mixHelp: "Or pick item by item; every choice comes from a video you imported.",
    fromList: "from {list}",
    fxCamera: "Perspective replays",
    nativeRadar: "CS2 radar", nativeRadarHelp: "Capture the in-game radar. Rounds without matching footage are recorded again.",
    cameraHelp: "The main footage always uses the selected player's first-person view.",
    cameraVictimAppend: "Victim perspective", cameraVictimHelp: "Record each opponent from 5 seconds before death through up to 3 seconds afterward. When the spectator camera leaves the opponent, the next clip starts. Play each replay after its kill or collect them at the end.",
    presetNameLabel: "Name these effects to keep them as your preset", presetSaveRef: "Save preset", presetSaved: "Saved as \u201c{name}\u201d; pick it from the presets above any time.",
    presetReplace: "A preset with this name exists; saving replaces it.", fromFile: "from {name}", vNone: "None", vYes: "Yes", vNo: "No", vAbout: "about {s} s", vTimes: "{n}×",
    vAlso: "also {list}", vMatch: "{kind}; yours will be matched to it", vPace: "about {s} s per moment, {kind}", vMusic: "yes, about {bpm} BPM", nowLabel: "Now: {text}", nowPlain: "Now: plain join, no effects",
    fxTitle: "Effects", fxHelp: "Chosen before recording, added when the reel is put together. None: the rounds are simply joined.", fxCopy: "Import a finished video…",
    preset_plain: "Plain", preset_hype: "Hype", preset_cinematic: "Cinematic", preset_clean: "Clean", presetRef: "Like the reference", presetCustom: "Custom",
    fxSave: "Save as my preset", fxSaveName: "Name these effects", save: "Save",
    fxIntro: "Opening", intro_none: "None", intro_fade: "Fade in", intro_title: "Title card", introText: "Title", introSub: "Subtitle",
    fxTransition: "Transition", fxTransitionHelp: "Between the moments", fxLength: "Length", sec: "{s} s", gradeLike: "matched to the video",
    tr_cut: "Cut", tr_flash: "Flash", tr_black: "Dip to black", tr_dissolve: "Dissolve", tr_slide: "Push", tr_wipe: "Wipe", tr_zoom: "Zoom", tr_blur: "Blur", tr_pixel: "Pixelate",
    fxKills: "Kill effects", fxKillsHelp: "On the moment of the kill", k_slowmo: "Slow motion", k_zoom: "Zoom", k_flash: "Flash", k_shake: "Shake",
    fxScope: "On which kills", scope_all: "Every kill", scope_last: "Last kill of each moment", scope_final: "Only the final kill", slowAt: "{x}× speed",
    fxGrade: "Colour", g_none: "Original", g_vivid: "Vivid", g_cinematic: "Cinematic", g_cool: "Cool", g_warm: "Warm", g_bw: "Black and white", g_match: "Like the reference",
    fxBars: "Cinema bars", fxBarsHelp: "Black bars top and bottom (2.35:1)",
    fxOutro: "Ending", o_none: "None", o_fade: "Fade out", o_freeze: "Freeze frame", o_card: "End card", outroText: "End card text", outroTextDefault: "Thanks for watching",
    fxPace: "Pace", fxPaceHelp: "Time kept around the kills", pace_tight: "Tight", pace_normal: "Normal", pace_long: "Relaxed",
    fxMusic: "Music", musicNone: "None", musicPick: "Choose music…", musicVol: "Music volume {v}%", gameAudio: "Game sound",
    game_keep: "Keep", game_low: "Lower", game_mute: "Mute",
    analyzing: "Reading {name}…", analyzingHelp: "Longer videos take longer; usually under a minute.", analyzeFailed: "Couldn't read this video",
    repTitle: "Found in {name}, filled in below", repNothing: "No clear effects found: straight cuts, original colour.",
    repNote: "You get the same style and pace, not a frame-by-frame copy. You can still change everything below.",
    rep_intro: "Opening: {kind} (about {s} s)", rep_transition: "Transition: {kind}, about {s} s ({n}×)", rep_cuts: "Transition: cut ({n}×)", rep_mixed: "; also {list}",
    rep_pace: "About {s} s per moment ({kind})", rep_kill: "Kill effect: {kind} ({n}×)", rep_colour: "Colour: {kind}; yours will be matched to it", rep_letterbox: "Cinema bars",
    rep_outro: "Ending: {kind} (about {s} s)", rep_music: "Background music (about {bpm} BPM)",
    look_natural: "natural", look_vivid: "vivid", look_muted: "muted", look_warm: "warm", look_cool: "cool", look_bw: "black and white",
    reelNav: "Highlight reel", makeReel: "Make a reel", reelTitle: "Highlight reel", reelBody: "Build a first-person highlight reel from multi-kills, clutches or hand-picked rounds. Add reference effects and optionally sync music to Demo kill times.",
    reelName: "Name", reelSources: "Demos", reelSourcesHelp: "Drag a handle or use the arrows to reorder matches", reelPlayer: "Player",
    reelSame: "Same player", reelEach: "Per demo", reelEachHelp: "Choose the player for each demo on its row above.", reelPlayerIn: "{name} ({n} demos)", reelNotIn: "This player isn't in this demo", reelPick: "Choose a player",
    reelItems: "In the reel", reelItemsHelp: "Rounds with 3+ kills and won clutches follow the match order, with each match’s best rounds last. Drag or use the arrows to reorder clips.",
    reelEmpty: "No rounds yet. Tick demos and a player, or add some from Other rounds below.", reelMore: "Other rounds ({n})",
    reelCount: "{n} rounds", roundN: "Round {r}", tagClutch: "1v{n} clutch", tagHs: "{n} HS", kills1: "{n} kill",
    reelMake: "Make the reel", reelQueue: "Add to queue", reelNeedItems: "Add at least one round.", up: "Move up", down: "Move down", add: "Add",
    stage_cut: "Cut the reel", making: "Making {name}", reelDone: "Your reel is ready", anotherReel: "Make another reel", reelDefault: "{name} highlights", reelDefaultMany: "Highlights",
    reelSummary: "{matches} matches · {n} rounds", reelEmptySources: "No demos in your demo folder yet.", reelStageRead: "Read the demo ({a} of {b})",
    foldersTitle: "Folders", demoFolderLabel: "Read demos from", outputFolderLabel: "Save videos to", useFolders: "Use these",
    foldersHelp: "PovForge lists the demos in the demo folder and puts finished videos in the save folder. You can change them here or in Settings any time.",
    hintFolders: "Choose your demo and video folders",
    workFiles: "Work files", workUsed: "{size} available to clean", workNone: "Nothing to clean", open: "Open", clean: "Clean up", cleanSure: "Delete them?", cleaning: "Cleaning…",
    workHelp: "Cleanup removes recording plans, positions, inputs and raw clips. Published videos keep their round and kill markers. Recording again rebuilds the footage. Keep your own demos outside the work folder.",
    cleaned: "{size} freed", workBusy: "Finish demo analysis and recording, and close the movie editor before cleaning up.",
    settings: "Settings", appearance: "Appearance", appAuto: "Auto", appLight: "Light", appDark: "Dark", accent: "Accent colour", language: "Language",
    acc_blue: "Blue", acc_purple: "Purple", acc_pink: "Pink", acc_red: "Red", acc_orange: "Orange", acc_yellow: "Yellow", acc_green: "Green", acc_graphite: "Graphite",
    checkUpdate: "Check for updates", upChecking: "Checking for updates…", upCurrent: "You're up to date", upCurrentBody: "PovForge {v} is the latest version.",
    upAvailable: "PovForge {v} is available", upYouHave: "You have {v}.", upInstall: "Update and reopen", upOpenPage: "Open download page",
    upDownloading: "Downloading PovForge {v} (only the files that changed)", upMb: "{a} of {b} MB", upInstalling: "Installing…",
    upInstallingBody: "PovForge will close and open again when the update is installed. Your settings are kept.", upError: "The update didn't finish", upBusy: "A recording is running; update when it's done.",
    later: "Later", ok: "OK", close: "Close", cancel: "Cancel", upStarting: "Getting the update ready…",
    upTimeout: "GitHub didn't answer in time. Check the connection and try again.", upNotStarted: "The update didn't start. Try again.",
    povOf: "{name}'s first-person view",
    finishSetup: "Finish setting up", hintCs2: "CS2 not found", hintTools: "Recording add-on needed", hintAc: "Quit the anti-cheat client",
    someRounds: "Pick rounds", won: "Won", change: "Change…", failedTitle: "The recording didn't finish", notDemo: "Not a CS2 demo file (.dem, .dem.zst, .dem.gz).",
    playerCol: "Player", readyAll: "Ready", notReady: "Not ready", pickTitle: "Choose a player", roundsHelp: "Click to select or clear. Dots are kills; a red line means they died.",
    legendPicked: "to record", optsTitle: "What goes in the video", recordShort: "Start recording",
    optIntroHelp: "FACEIT scoreboard and match time", optMinimapHelp: "Radar with teammates, top left",
    optKeyboardHelp: "Keys and mouse along the bottom", optEnemiesHelp: "Draw enemies on the radar too",
    optHighlightsHelp: "A short extra video of just the kills", optUploadHelp: "Cover image, upload title and chapters",
    queueTitle: "Queue", clearDone: "Clear finished", resume: "Resume queue", remove: "Remove",
    queueIt: "Add {name} to the queue", addQueue: "Queue and pick another", queuedNote: "{name} added to the queue.", nRounds: "{n} rounds", wholeMatch: "Whole match",
    st_queued: "Waiting", st_running: "Recording", st_done: "Done", st_error: "Failed", st_cancelled: "Stopped",
    optHighlights: "Highlights cut", optUpload: "Cover and description", stage_extras: "Make highlights, cover and description",
    playHighlights: "Play highlights", titleLabel: "Upload title", copy: "Copy", copied: "Copied", openDesc: "Open description and chapters",
    updateAvail: "Update to {v}", download: "Download",
    setupTitle: "Before you start", setupBody: "Recording needs the things below. You only do this once.",
    ckCs2: "Install Steam and CS2", ckCs2Help: "Install Counter-Strike 2 in Steam; this turns green once it's found.",
    ckTools: "Download the recording add-on", ckToolsHelp: "Click the button and {list} is downloaded from its official GitHub page ({size}).", ckToolsDone: "Ready.",
    ckAc: "Quit anti-cheat clients", ckAcDone: "FACEIT, 5E and Perfect World aren't running.",
    ckDemo: "Get a demo", ckDemoHelp: "Download a demo from a FACEIT match room or HLTV into your demo folder.", ckDemoDone: "{n} demos in your folder, ready to choose in the match list.",
    offlineTitle: "PovForge has closed", offlineBody: "The background program stopped. Open PovForge again to carry on.",
    demos: "Demos", refresh: "Refresh", lookingIn: "Looking in", noDemos: "No demos in your library yet",
    openFile: "Choose a demo file…", demoFolder: "Add folder", demoFolderHelp: "Drop RAR or ZIP match archives into a library folder or its subfolders and refresh to extract them. Each map appears separately.",
    readingArchives: "Scanning demos and extracting new match archives…", archiveFailed: "Could not read {name}. {error}",
    noPackedDemos: "The selected archives contain no available demos.",
    setup: "Setup", found: "Ready", cs2Missing: "Not found, install it in Steam", notInstalled: "Not installed",
    antiCheat: "Anti-cheat", running: "running", closed: "Closed", installTools: "Download the recording add-on",
    preparing: "Preparing…", settingsPending: "A recording was interrupted and your CS2 settings aren't restored yet.", restoreNow: "Restore now",
    safeNote: "Recording never changes your CS2 settings.",
    blankTitle: "Pick a demo to start", blankBody: "Choose a match and a player in the match list to make their first-person video.",
    reading: "Reading the demo", readingBody: "Reusing saved analysis when available. New or changed demos need analysis, which is saved automatically.", cantRead: "Can't read this demo",
    rounds: "rounds", minDemo: "min", others: "Others",
    pickPlayer: "Click a player to record their first-person view.", playerPicked: "The whole match is recorded unless you pick rounds.",
    roundsTitle: "Rounds to record", all: "All", none: "None",
    legendKill: "kill this round", legendDied: "died this round",
    optIntro: "Intro", optMinimap: "Minimap", optKeyboard: "Keys and mouse", optEnemies: "Enemies on minimap",
    saveTo: "Save to", record: "Record {name}'s POV",
    needRounds: "Choose at least one round.", needTools: "Download the recording add-on in Environment check first.", needCs2: "CS2 wasn't found.",
    needAntiCheat: "Quit {list} completely first (tray icon → Exit); it blocks recording.", needWindows: "Recording needs Windows.",
    recording: "Recording {name}", recorded: "Done", failed: "Didn't finish", stopped: "Stopped",
    stage_read: "Read the demo", stage_record: "Record rounds in CS2", stage_overlays: "Draw minimap and keys",
    stage_intro: "Make the intro", stage_compose: "Put the video together",
    openMissing: "This file wasn't found; it may have been moved or deleted.", openFailed: "Couldn't open it: {e}",
    play: "Play video", showFolder: "Show in folder", another: "Record another", retry: "Try again", back: "Back",
    stop: "Stop recording", details: "Details", cancelled: "Recording stopped. Your CS2 settings are restored.",
    retryHint: "Rounds already recorded are reused when you try again.",
    roundTip: "Round {r}: {k} kills{d}", roundTipDied: ", died",
    keep: "CS2 closes by itself when it's done; don't play games on the PC meanwhile.",
  },
};

document.addEventListener("alpine:init", () => {
  Alpine.data("povforge", () => ({
    ...(typeof movieEditorState === 'function' ? movieEditorState() : {}),
    videosOpen: false, libraryVideos: [], videosBusy: false, videosError: '', videoQuery: '', videoMode: 'all',
    videoFreeBytes: null, videoFolder: '', videoFoldersOpen: false,
    playingVideo: null, playerSrc: '', playerEvents: [], playerCurrent: 0, playerDuration: 0,
    playerError: '', playerBusy: false, playerRequest: 0, playerSeek: 0, playerEventKind: 'all',
    profileName: '', profileSelected: '', profileBusy: false,
    recordChecks: null, recordChecking: false, diagnosticsBusy: false, diagnosticsPath: '',
    csrfToken: document.querySelector?.('meta[name="povforge-token"]')?.content || "",
    version: "", lang: "zh", prefs: {}, setup: {}, job: { state: "idle", lines: [], recorded: [], planned: [], step: [0, 0] },
    demos: [], demosLoaded: false, offline: false, failures: 0, demo: null, inspecting: false, inspectError: "",
    updateOpen: false, updatingAway: false, upd: { state: "idle" },
    player: null, chosenRounds: [], lastRun: null, setupOpen: false, customRounds: false, lastPath: "",
    libraryOpen: true, libraryQuery: "", booted: false, inspectRequest: 0, libraryRequest: 0, libraryError: "",
    libraryRefreshing: false, libraryIssues: [], demoAliases: {}, matchSelectionLimit: 20,
    demoOrder: [], orderSave: Promise.resolve(), orderDrag: null, orderScrollFrame: 0,
    settingsOpen: false, settingsTab: 'appearance', popupRadiusDraft: null, reelOpen: false, reelRequest: 0, dragFrom: null, work: { bytes: null, path: "", confirm: false, cleaning: false },
    fonts: ['system', 'segoe', 'yahei', 'simsun', 'arial'],
    reel: { title: "", titleEdited: false, mode: "same", content: "kills", steamid: "", sources: [], items: [], reordered: false, weapons: [] },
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
    referenceWizard: { open: false, busy: false, id: "", preview: "", title: "", duration: 0,
      start: 0, end: 5, playSelection: false, description: "", kind: "auto", proposal: null, error: "" },
    referenceRequest: 0,
    accents: ["blue", "purple", "pink", "red", "orange", "yellow", "green", "graphite"],
    options: [
      { key: "intro", label: "optIntro" }, { key: "minimap", label: "optMinimap" }, { key: "keyboard", label: "optKeyboard" },
      { key: "show_enemies", label: "optEnemies" }, { key: "upload", label: "optUpload" },
    ],
    queue: { items: [], paused: false }, auto: null, autoBusy: false, page: '', looks: {}, lookBusy: {}, lookUrlDraft: {}, update: null, showRun: false, viewId: null, toasts: [], toastSeq: 0,

    async boot() {
      this.loadVideos();
      // closing the window: tell the app at once (a reload checks in again straight away)
      window.addEventListener("pagehide", () => {
        fetch("/api/bye", { method: "POST", keepalive: true,
          headers: { "Content-Type": "application/json", "X-Povforge-Token": this.csrfToken }, body: "{}" }).catch(() => {});
      });
      fetch("/static/vendor/icons.svg").then(r => r.text()).then(s => { document.getElementById("icons").innerHTML = s; });
      await this.refresh();
      if (Array.isArray(this.prefs.demo_order)) this.demoOrder = this.prefs.demo_order;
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
      const tick = async () => {
        try {
          if (this.job.state === "running") { const j = await this.get("/api/job"); this.queue = j.queue; this.job = j; }
          else await this.refresh();
          if (this.videosOpen && this.libraryVideos.some(v=>v.quality?.state==='checking')) await this.loadVideos();
          if (this.updateOpen && ["downloading", "installing"].includes(this.upd.state)) this.upd = await this.get("/api/update");
          this.failures = 0; this.offline = false;
        } catch (e) {
          if (++this.failures >= 3) this.offline = true;
          if (this.upd.state === "installing") { this.updatingAway = true; try { window.close(); } catch (_) {} }
        }
        setTimeout(tick, this.job.state === "running" || this.updateOpen ? 1000 : 2500);
      };
      setTimeout(tick, 1000);
      this.$watch("job.lines", () => this.$nextTick(() => { const el = this.$refs.log; if (el) el.scrollTop = el.scrollHeight; }));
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
        this.get("/api/update").then(s => { if (this.upd.state === "available") this.upd.can_install = s.can_install; }).catch(() => {});
      }
    },
    async installUpdate() {
      this.upd = { ...this.upd, state: "starting" };
      try {
        const s = await this.post("/api/update/install", {}, 45000);
        // anything but progress or a clear answer is a failure to start, never an endless spinner
        this.upd = ["downloading", "installing", "current", "error"].includes(s.state) ? s
          : { ...s, state: "error", error: s.error === "busy" ? this.t("upBusy") : this.t("upNotStarted") };
      } catch (e) {
        this.upd = { ...this.upd, state: "error", error: e.name === "AbortError" ? this.t("upTimeout") : e.message };
      }
    },
    closeUpdate() { if (!["downloading", "installing"].includes(this.upd.state)) this.updateOpen = false; },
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
      r.dataset.theme = this.prefs.appearance || "auto";
      r.dataset.accent = this.prefs.accent || "blue";
      r.dataset.font = this.fonts.includes(this.prefs.font) ? this.prefs.font : 'system';
      const radius = Number.isInteger(this.prefs.popup_radius) ? Math.max(0, Math.min(28, this.prefs.popup_radius)) : 14;
      r.style?.setProperty('--popup-radius', `${radius}px`);
      const dark = r.dataset.theme === 'dark' || (r.dataset.theme === 'auto' && window.matchMedia?.('(prefers-color-scheme: dark)').matches);
      const color = dark ? '#1c1c1e' : '#f5f5f7';
      const meta = document.querySelector?.('meta[name="theme-color"]');
      if (meta) meta.content = color;
      this.post('/api/window-theme', {dark: !!dark}).catch(() => {});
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
      this.setAuto({refresh: true});      // CS2 or Steam may have changed since last time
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
          ['第一次先下载录制组件', '首次打开时点「一键下载录制组件」（HLAE）。CS2 更新后如录制异常，可在「设置 › 通用与存储 › 环境检查」重新检查。'],
          ['留够磁盘空间', '成片和临时录像都要占空间。可在「设置 › 保存与文件夹」运行录制前检查。'],
        ]},
        {title: '录制时', notes: [
          ['不要操作录制用的 CS2', '软件以 -insecure 方式启动 CS2，只用于播放 demo。不要加入在线服务器，也不要点击、切换游戏窗口。'],
          ['不要同时玩其他游戏', '录制会占用显卡和 CPU，期间请让电脑专心录制。'],
          ['不用担心游戏设置', '录制前会备份你的 CS2 设置，录完自动恢复。录完后可以正常从 Steam 打开游戏。'],
        ]},
        {title: '画面按选手配置', notes: [
          ['准星来自 demo', '录制时使用选手本场比赛里自己的准星。'],
          ['选手的公开设置', '例如 4:3 拉伸和 HUD 大小。可以在「录制与保存」里填写选手的 ProSettings 页面链接。'],
          ['持枪视角可能有误差', '由于 CS2 demo 本身的问题，持枪视角可能和选手实际看到的略有不同。'],
          ['残局录制', '优先读取本场持枪视角，并应用已知的选手分辨率和画质。分辨率未知时使用成片尺寸。显示器校色和刷新率无法从 Demo 读取。'],
        ]},
        {title: '官匹自动录制', notes: [
          ['下载完一定要退出 CS2', '在 CS2 里下载官匹后退出游戏，软件才会开始。游戏开着时只会等待，不会替你关闭游戏。'],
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
    async saveRecordingProfile() {
      if(this.profileBusy || (this.reelOpen && this.weaponSelectionEmpty))return;
      this.profileBusy=true;
      try {
        await this.savePrefs();
        this.prefs=await this.post('/api/profiles/save',{name:this.profileName.trim(),
          mode:this.reelOpen?this.reel.content:'match',weapons:this.reelOpen?(this.reel.weapons || []):[]});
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
          this.reel.weapons=this.reel.content === 'coop' ? [] : result.profile.weapons || [];this.recompute();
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
      if(this.recordChecking)return false;
      this.recordChecking=true;
      try {
        await this.savePrefs();
        const task=body || (this.reelOpen?{kind:'reel',items:this.reel.items.map(c=>({steamid:c.steamid,name:c.name}))}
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
      try {await this.post('/api/library/check',{path:video.path});video.quality={state:'checking',issues:[]};}
      catch(e) {this.toast(e.message);}
    },
    gb(n) { return n >= 1 << 30 ? (n / (1 << 30)).toFixed(1) + " GB" : Math.max(1, Math.round(n / (1 << 20))) + " MB"; },
    setAppearance(v) { this.prefs.appearance = v; this.applyTheme(); this.savePrefs(); },
    setAccent(v) { this.prefs.accent = v; this.applyTheme(); this.savePrefs(); },
    saveAppearance() { this.applyTheme(); return this.savePrefs(); },
    previewPopupRadius(value) {
      this.popupRadiusDraft = Number(value);
      this.prefs.popup_radius = this.popupRadiusDraft;
      this.applyTheme();
    },
    async savePopupRadius(value) {
      this.previewPopupRadius(value);
      const draft = this.popupRadiusDraft;
      await this.saveAppearance();
      if (this.popupRadiusDraft === draft) this.popupRadiusDraft = null;
    },

    // --- background music: the user's own files ---
    get musicLibrary() { return this.prefs.music_library || []; },
    async addMusic() {
      const r = await this.post("/api/pick", { kind: "audio" });
      if (!r.path) return;
      const name = r.path.split(/[\\/]/).pop().replace(/\.[^.]+$/, "");
      const list = this.musicLibrary.filter(m => m.path !== r.path).concat([{ path: r.path, name }]);
      this.prefs = await this.post("/api/prefs", { music_library: list });
      this.selectMusic(r.path);
    },
    async removeMusic(path) {
      this.prefs = await this.post("/api/prefs", { music_library: this.musicLibrary.filter(m => m.path !== path) });
      if (this.fx.music === path) this.selectMusic("");
    },
    selectMusic(path) {
      this.fx.music = path;
      if (path && this.fx.game_audio === "keep") this.fx.game_audio = "low";
      this.saveFx();
    },
    // --- a folder per player ---
    // Players whose folder receives the current task's video. The backend files a
    // reel under its A players only (a duel's opponent B is not the owner).
    get destinationPlayers() {
      if (this.reelOpen) {
        const out = [];
        if (this.reel.content === 'coop' && this.reel.autoDirector) {
          for (const item of this.reel.items)
            if (!out.some(p => p.steamid === item.steamid)) out.push({steamid:item.steamid,name:item.name});
          return out;
        }
        for (const source of this.reel.sources) {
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
      if (this.destinationHidden || !this.reelOpen || this.destinationPlayers.length < 2) return '';
      const base = this.prefs.output || '';
      return base + (base.includes('\\') ? '\\' : '/') + ((this.prefs.lang || 'zh') === 'en' ? 'Multi-player reels' : '多人集锦');
    },
    get playerFolderList() {
      if (this.destinationHidden) return [];
      const players = this.destinationPlayers;
      if (this.reelOpen && players.length > 1) return [];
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
        for (const source of this.reel.sources) {
          const p = this.playerIn(source.info, source.opponent);
          if (p && !out.some(x => x.steamid === p.steamid)) out.push(p);
        }
      return out;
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
      if (this.reelOpen && this.reel.content === 'coop') {
        if (l.state === 'off') return zh ? '已关闭这位选手的画面匹配。' : 'Player look matching is off.';
        if (l.state === 'missing' || l.state === 'error') return zh
          ? '录制时会尝试已有选手资料。缺少资料时使用成片分辨率，并采用 Demo 中可读取的持枪视角。'
          : 'Capture uses available player profiles. Without a profile, it uses the output resolution and available demo viewmodel.';
      }
      if (l.state === 'off') return zh ? '已改为使用你自己的设置（准星、持枪视角、分辨率）。' : 'Using your own settings (crosshair, viewmodel, resolution).';
      if (l.state === 'missing') return (zh ? 'prosettings.net 上没找到这位选手；分辨率和持枪视角用你的设置。' : 'Not found on prosettings.net; resolution and viewmodel use your settings. ') + crosshair;
      if (l.state === 'error') return (zh ? '暂时连不上 prosettings.net；分辨率和持枪视角用你的设置。' : 'prosettings.net is unreachable; resolution and viewmodel use your settings. ') + crosshair;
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
    // --- recording modes and their shared match library ---
    get currentReelMode() { return this.reelModes.find(m => m.value === this.reel.content) || this.reelModes.find(m => m.value === 'kills'); },
    get currentModeTitle() { return this.t(this.reelOpen ? this.currentReelMode.label : 'modeMatch'); },
    get currentModeHelp() { return this.t(this.reelOpen ? this.currentReelMode.help : 'libraryHelp'); },
    leaveInspection() { this.inspectRequest++; this.inspecting = false; this.inspectError = ""; },
    scrollContentTop() {
      this.$nextTick(() => {
        document.querySelector('.content')?.scrollTo({ top: 0, left: 0, behavior: 'instant' });
      });
    },
    openLibrary() { this.page = ''; this.closeVideo(); this.videosOpen = false; this.settingsOpen = false; this.leaveInspection(); this.libraryOpen = true; this.setupOpen = false; this.showRun = false; this.viewId = null; this.scrollContentTop(); this.loadVideos(); },
    openMatchMode() { this.reelOpen = false; this.openLibrary(); },
    get libraryDraft() { return this.reelOpen ? this.reel : this.matchBatch; },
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
      return this.orderedLibrary.filter(d => !query || [d.name, d.map, ...(d.archives || []), d.faceit ? 'FACEIT' : ''].join(' ').toLocaleLowerCase().includes(query));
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
      const rank = this.orderRanks(this.orderedLibrary.map(d => d.path));
      for (const draft of new Set([this.reel, this.matchBatch, this.otherReel, this.coopDraft]))
        this.alignSources(draft, rank);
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
      this.moveDemo(path, rows[index + step].path, list);
      if (focused) this.$nextTick(() => {
        const next = control.disabled ? control.parentElement.querySelector('.order-grip') : control;
        next.focus();
      });
    },
    startDemoDrag(event, path, list) {
      if (this.batchSubmitting || !event.isPrimary || event.button !== 0) return;
      const handle = event.currentTarget, row = handle.closest('[data-order-path]');
      const pane = handle.closest('main.content');
      const scroller = pane && pane.scrollHeight > pane.clientHeight ? pane : document.scrollingElement;
      handle.setPointerCapture(event.pointerId);
      this.orderDrag = {path, list, handle, row, scroller, id:event.pointerId, active:false,
        startX:event.clientX, startY:event.clientY, x:event.clientX, y:event.clientY, target:null, edge:null};
    },
    locateDemoDrop() {
      const drag = this.orderDrag;
      const row = document.elementFromPoint(drag.x, drag.y)?.closest('[data-order-path]');
      if (!row || row.parentElement !== drag.row.parentElement) {
        drag.target = null;
        return;
      }
      drag.target = row.dataset.orderPath;
      drag.edge = drag.row.compareDocumentPosition(row) & Node.DOCUMENT_POSITION_PRECEDING ? 'before' : 'after';
    },
    trackDemoDrag(event) {
      const drag = this.orderDrag;
      if (drag?.id !== event.pointerId) return;
      drag.x = event.clientX; drag.y = event.clientY;
      if (!drag.active && Math.hypot(drag.x - drag.startX, drag.y - drag.startY) < 5) return;
      drag.active = true;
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
      const target = drag.target;
      this.cancelDemoDrag();
      if (drag.active && target) this.moveDemo(drag.path, target, drag.list);
    },
    cancelDemoDrag(event) {
      const drag = this.orderDrag;
      if (!drag || (event?.pointerId != null && event.pointerId !== drag.id)) return;
      this.orderDrag = null;
      cancelAnimationFrame(this.orderScrollFrame);
      this.orderScrollFrame = 0;
      if (drag.handle.hasPointerCapture(drag.id)) drag.handle.releasePointerCapture(drag.id);
    },
    sourceLabel(x) { return x.info?.map_pretty || this.niceDemoName(this.demos.find(d => d.path === x.path) || { path: x.path }) || x.path.split(/[\\/]/).pop(); },
    sourceFilename(path, sources=this.reel.sources, displayName="") {
      const name = path.split(/[\\/]/).pop();
      const duplicate = sources.some(s => s.path !== path && s.path.split(/[\\/]/).pop().toLowerCase() === name.toLowerCase());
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
      this.closeVideo();
      this.videosOpen = false;
      this.settingsOpen = false;
      this.leaveInspection();
      this.reelOpen = true; this.showRun = false; this.setupOpen = false;
      if (fromMatch && this.demo && this.player) {
        if (this.reel.content === 'coop') { this.coopDraft = this.reel; this.otherReel = null; }
        this.reel = { title: "", titleEdited: false, mode: "same", content: "kills", steamid: this.player.steamid, items: [], reordered: false,
                      sources: [{ path: this.demo.path, info: this.demo, loading: false, error: "", steamid: this.player.steamid }], weapons: [] };
      }
      if (fromMatch || this.reel.content !== content) this.setReelContent(content);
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
    },
    async addSources(paths, draft) {
      const added = [];
      const rank = this.orderRanks(this.orderedLibrary.map(d => d.path));
      const position = path => rank.get(this.demoKey(path)) ?? rank.size;
      for (const path of paths.slice().sort((a,b) => position(a) - position(b))) {
        if (this.reelSrc(path, draft)) continue;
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
      // Keep clutch cuts, teammates and pending inspections in their own draft.
      if (content === 'coop' && this.reel.content !== content) {
        this.otherReel = this.reel;
        this.reel = this.coopDraft || {...this.otherReel, title:'', titleEdited:false,
          autoDirector:true, items:[], weapons:[], pendingSources:[], sources:this.otherReel.sources.map(x => ({...x, loading:false, error:""}))};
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
      if (this.reel.content === "kills") return this.t("reelItemsHelp");
      if (this.reel.content === "duel") return this.lang === "zh"
        ? "只收录双方互相击杀的交手；每次先 A 后 B，按回合顺序。仅列出有对位交手的敌方选手；未能确认队伍时不能录制。"
        : "Only mutual-kill encounters, each A then B in round order. Opponents need confirmed enemy encounters.";
      return this.lang === "zh" ? "始终使用所选选手的第一人称，按回合和事件时间拼接，相邻片段自动合并；死亡后的延迟击杀不计入。"
        : "Always the selected player's first person, in round/event order. Adjacent moments are merged; posthumous kills are excluded.";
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
    addHighlights(kept, additions, keepEdits) {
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
    // every round of the chosen player(s) in the chosen demos
    get reelCandidates() {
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
        ((this.chronologicalReel ? p.rounds_event_k : null) || p.rounds_k || []).forEach((k, i) => {
          const hs = p.rounds_hs?.[i] || 0, c = p.rounds_clutch?.[i] || 0;
          out.push({ key: x.path + "|" + p.steamid + "|" + (i + 1), path: x.path, map: x.info.map_pretty, steamid: p.steamid,
                     name: p.name, round: i + 1, k, hs, died: !!p.rounds_died?.[i], mode: this.reel.content,
                     clutch: c, score: k * 10 + hs + (c ? 25 * c : 0) });
        });
      }
      if (this.reel.content === 'coop' || !this.reel.weapons?.length) return out;
      return out.map(item => {
        const events=this.itemEvents(item), kills=events.filter(e=>e.attacker===item.steamid && e.victim!==item.steamid);
        return {...item,k:item.mode==='duel'?events.length:kills.length,hs:kills.filter(e=>e.headshot).length,
          died:events.some(e=>e.victim===item.steamid)};
      });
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
        const candidates = this.reelCandidates.filter(c => (!changed || changed.has(c.path)) && this.weaponMatch(c));
        if (this.chronologicalReel) {
          const events = candidates.filter(c => c.mode === "duel" || c.k > 0 || (c.mode === "kills_deaths" && c.died));
          this.reel.items = this.sortReelItems(kept.concat(events));
        } else {
          const suggested = candidates.filter(c => this.reel.weapons?.length || c.k >= 3 || c.clutch >= 1);
          this.reel.items = this.addHighlights(kept, suggested, changed && this.reel.reordered);
        }
      }
      if (!changedPaths) this.reel.reordered = false;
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
      if (this.reel.content === 'coop') return [];
      const inReel = new Set(this.reel.items.map(i => i.key));
      return this.reelCandidates.filter(c => !inReel.has(c.key) && this.weaponMatch(c) && (this.chronologicalReel
        ? c.mode === "duel" || c.k > 0 || (c.mode === "kills_deaths" && c.died)
        : c.k > 0 || c.clutch > 0));
    },
    addReelItem(c) {
      const items = this.reel.items;
      if (this.chronologicalReel) { items.push(c); this.sortReelItems(items); return; }
      this.reel.items = this.addHighlights(items, [c], this.reel.reordered);
    },
    removeReelItem(i) { this.reel.items.splice(i, 1); },
    moveReelItem(i, d) {
      if (this.chronologicalReel) return;
      const j = i + d, items = this.reel.items;
      if (j < 0 || j >= items.length) return;
      [items[i], items[j]] = [items[j], items[i]]; this.reel.reordered = true;
    },
    dropAt(i) {
      if (this.chronologicalReel) return;
      const from = this.dragFrom; this.dragFrom = null;
      if (from === null || from === i) return;
      const [it] = this.reel.items.splice(from, 1); this.reel.items.splice(i, 0, it); this.reel.reordered = true;
    },
    tagOf(c) {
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
      try { const data = await this.get('/api/library'); this.libraryVideos = data.items || []; this.videoFreeBytes = data.free_bytes; }
      catch (e) { this.videosError = e.message; }
    },
    async openVideos(folder = null) {
      this.page = '';
      this.leaveInspection(); this.settingsOpen = false; this.showRun = false; this.videosOpen = true;
      if (folder !== null) this.videoFolder = folder;
      this.videoFoldersOpen = true;
      this.videosBusy = true; this.videosError = ''; this.scrollContentTop();
      try { await this.loadVideos(); } finally { this.videosBusy = false; }
    },
    modeName(mode) {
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
    videoModeKey(v) { return ['match', ...this.reelModes.map(m => m.value)].includes(v.mode) ? v.mode : 'unknown'; },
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
      const order = ['match', ...this.reelModes.map(m => m.value), 'unknown'];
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
    get weaponSelectionEmpty() { return this.reel.content !== 'coop' && this.reel.weapons === null; },
    toggleAllWeapons() {
      this.reel.weapons = this.allWeaponsSelected ? null : [];
      this.recompute();
    },
    toggleWeapon(weapon) {
      const current = this.reel.weapons || [];
      const next = current.includes(weapon) ? current.filter(w => w !== weapon) : [...current, weapon];
      this.reel.weapons = next.length ? next : null;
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
        e.pov && e.attacker !== e.victim && (e.attacker === this.srcPlayerId(s) || (this.reel.content === 'duel' && e.attacker === s.opponent)))
        .map(e => e.weapon_filter === undefined ? this.weaponKey(e.weapon) : e.weapon_filter).filter(Boolean)));
      for (const weapon of this.reel.weapons || []) options.add(weapon); // Includes saved exact-weapon presets.
      options.delete('utility_impact');
      options.delete('utility_damage');
      return [...options].sort().concat('utility_impact','utility_damage');
    },
    weaponMatch(item) { return !this.weaponSelectionEmpty && (this.allWeaponsSelected || this.eventWindows(item).length > 0); },
    eventWindows(item, info = this.itemInfo(item), mode = this.reel.content) {
      if (mode !== 'match' && this.weaponSelectionEmpty) return [];
      const events = this.rawItemEvents(item,info,mode).slice().sort((a,b)=>a.time-b.time);
      const end = info?.recording_details?.rounds.find(r => r.number === item.round)?.end || 0;
      const [before,after] = (mode === 'kills' ? ({tight:[2,.8],long:[6,2.5]})[this.fx?.pace] : null) || [5,3];
      const windows = [];
      if (mode === 'kills' && events.length) windows.push({start:Math.max(0,events[0].time-before),end:Math.min(end,events.at(-1).time+after),events});
      else for (const e of events) {
        const a=Math.max(0,e.time-before),b=Math.min(end,e.time+after),prev=windows.at(-1);
        if (mode !== 'duel' && prev && a <= prev.end) { prev.end=Math.max(b,prev.end);prev.events.push(e); }
        else windows.push({start:a,end:b,events:[e]});
      }
      if (mode === 'kill_events' && windows.length) {
        const death = info.recording_details.events.find(e => e.round === item.round && e.victim === item.steamid);
        for (const w of windows) {
          const kill = w.events.at(-1).time;
          const close = w === windows.at(-1) && death && death.time >= kill && death.time-kill <= 5;
          w.end = Math.min(end, close ? death.time + 0.5 : kill + 2);
        }
      }
      const selected=this.reel.weapons || [];
      return !selected.length ? windows : windows.filter(w => w.events.some(e =>
        (mode === 'duel' || e.attacker === item.steamid) && e.attacker !== e.victim && e.pov &&
        (selected.includes(e.weapon_filter) || selected.includes(this.weaponKey(e.weapon)))));
    },
    itemEvents(item, info = this.itemInfo(item), mode = this.reel.content) {
      if (mode === 'match' || this.allWeaponsSelected) return this.rawItemEvents(item,info,mode);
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
      return `${this.clock(e.time)} · ${name(e.attacker)} → ${name(e.victim)} · ${this.eventWeaponName(e)}${e.headshot ? (this.lang === 'zh' ? ' · 爆头' : ' · HS') : ''}${e.posthumous ? (this.lang === 'zh' ? ' · 死亡后击杀' : ' · Posthumous') : ''}`;
    },
    get matchEstimate() {
      const rs = this.customRounds ? this.chosenRounds : this.roundList, seconds = this.demo?.recording_details?.seconds?.[this.player?.steamid];
      return {seconds: seconds ? [...new Set(rs)].reduce((n,r) => n + (seconds[r-1] || 0),0) : null, segments: rs.length};
    },
    get reelEstimate() {
      let seconds = 0, segments = 0; const seen = new Set();
      const mode = this.reel.content;
      for (const item of this.reel.items) {
        if (seen.has(item.key || JSON.stringify(item))) continue; seen.add(item.key || JSON.stringify(item));
        if (mode === 'coop') {
          seconds += item.auto_director ? item.clutchRound.body_seconds : (item.clutchRound.end_tick - item.clutchRound.start_tick) / item.tickrate;
          segments++;
          continue;
        }
        const info = this.itemInfo(item), details = info?.recording_details;
        if (!details) return {seconds:null,segments:0};
        let windows = this.eventWindows(item,info,mode);
        if (mode === 'kills' && !windows.length && !this.reel.weapons?.length) {
          const duration=details.seconds[item.steamid]?.[item.round-1] || 0;
          windows=[{start:Math.max(0,duration-8),end:duration}];
        }
        for (const w of windows) { seconds += Math.max(0,w.end-w.start)*(mode === 'duel' ? 2 : 1); segments += mode === 'duel' ? 2 : 1; }
      }
      return {seconds,segments};
    },
    estimateText(estimate) {
      return estimate.seconds == null ? (this.lang === 'zh' ? '暂时无法估算，缺少时间索引' : 'Timing index unavailable') :
        (this.lang === 'zh' ? `主体画面约 ${this.clock(estimate.seconds)} · ${estimate.segments} 段` : `Main footage ≈ ${this.clock(estimate.seconds)} · ${estimate.segments} segments`);
    },
    estimateResources(estimate, mode) {
      if (!estimate.seconds) return '';
      const usesMinimap = ['match', 'kill_events', 'kills_deaths'].includes(mode);
      const samples = this.libraryVideos.filter(v => !v.missing && v.duration > 0 && v.elapsed > 0 && v.profile?.mode === mode &&
        v.profile.fps === (this.prefs.record_fps || 60) && (!usesMinimap || v.profile.minimap === !!this.prefs.minimap) &&
        (mode !== 'match' || v.profile.keyboard === !!this.prefs.keyboard)).slice(0,10);
      if (samples.length < 3) return this.lang === 'zh' ? '本机完成 3 次同类录制后，可估算制作耗时和成片大小。' : 'Time and output-size estimates become available after 3 similar recordings on this PC.';
      const rates = samples.map(v => v.elapsed/v.duration).sort((a,b)=>a-b), sizes = samples.map(v=>v.size/v.duration).sort((a,b)=>a-b);
      const low = estimate.seconds*rates[0]*.8, high = estimate.seconds*rates[rates.length-1]*1.2;
      return this.lang === 'zh' ? `按本机 ${samples.length} 次记录估算：制作约 ${this.clock(low)}–${this.clock(high)}；成片约 ${this.gb(estimate.seconds*sizes[0]*.8)}–${this.gb(estimate.seconds*sizes[sizes.length-1]*1.2)}。`
        : `Based on ${samples.length} local jobs: processing ≈ ${this.clock(low)}–${this.clock(high)}; output ≈ ${this.gb(estimate.seconds*sizes[0]*.8)}–${this.gb(estimate.seconds*sizes[sizes.length-1]*1.2)}.`;
    },
    get reelWhyNot() {
      const w = this.whyNotSetup;
      if (!w && this.reel.sources.some(s => s.loading)) return this.t('sourcesReading');
      if (!w && this.reel.sources.some(s => s.error)) return this.t('sourceFailed');
      if (!w && this.weaponSelectionEmpty) return this.lang==='zh'?'请选择武器或道具。':'Select a weapon or utility.';
      if (!w && this.reel.content === 'coop' && !this.reel.items.length) return this.t(this.reel.autoDirector ? 'coopRounds' : 'coopNoRound');
      if (!w && this.reel.content === "duel" && this.reel.sources.some(x => !x.opponent))
        return this.lang === "zh" ? "请为每场 demo 选择有交手记录的敌方选手。" : "Choose an opponent with an encounter for each demo.";
      return w || (this.reel.items.length ? "" : this.t("reelNeedItems"));
    },
    async startReel(watch, trial=false) {
      if (this.weaponSelectionEmpty || this.reel.sources.some(s => s.loading || s.error)) return;
      const wasRunning = this.job.state === "running";
      const effects = this.chronologicalReel ? { ...this.fxDefaults(),
        ...Object.fromEntries(["camera", "music", "music_volume", "music_start", "music_sync", "game_audio", "kill_counter"]
          .filter(k => this.fx?.[k] !== undefined).map(k => [k, this.fx[k]])) } : { ...this.fx };
      effects.camera = this.cameraSettings(effects.camera);
      effects.kill_counter = ['kills','kill_events','kills_deaths'].includes(this.reel.content) && effects.kill_counter === true;
      if (this.reel.content === "duel") effects.camera.victim = false;
      if (this.reel.content === 'coop') {
        effects.camera.placement = 'end';
        effects.camera.selected = this.reel.items.flatMap(c => c.replayKeys);
        effects.camera.victim = effects.camera.selected.length > 0;
      }
      if (effects.intro === "title" && !effects.intro_sub) effects.intro_sub = this.reelPlayersLine;
      if (effects.outro === "card" && !effects.outro_text) effects.outro_text = this.t("outroTextDefault");
      const body = { title: this.reel.title.trim() || this.t(this.currentReelMode.label), summary: this.t("reelSummary", {matches:this.reelMatchCount, n:this.reel.items.length}),
                     items: this.reel.items.map(c => ({ demo: c.path, steamid: c.steamid, round: c.round, name: c.name,
                       mode: c.mode || "kills", opponent: c.opponent || "", weapons: this.reel.weapons || [],
                       ...(c.mode === 'coop' ? {teammate:c.teammate, teammate_name:c.teammate_name, switches:c.switches,
                         auto_director:!!c.auto_director} : {}) })), effects };
      if (trial) body.trial = true;
      if(!await this.checkRecording({kind:'reel',items:body.items,trial}))return;
      const j = await this.post("/api/queue/add-reel", body);
      this.queue = j.queue; this.job = j;
      if (watch && !wasRunning && !j.queue?.paused) { this.viewId = null; this.reelOpen = false; this.showRun = true; }
      else this.toast(this.t("queuedNote", { name: body.title }));
    },
    // --- reel effects ---
    fxDefaults() { return JSON.parse(JSON.stringify(this.fxMeta.defaults || {})); },
    cameraSettings(raw) {
      return { mode: "pov", victim: raw?.victim === true,
        placement: raw?.placement === "end" ? "end" : "after_kill",
        durations: { before: 5, after: 3 } };
    },
    // the parts of the effects that make a look (not the music file or the texts)
    fxLook(fx) {
      const skip = new Set(["music", "music_volume", "music_start", "music_sync", "game_audio", "intro_text", "intro_sub", "outro_text", "grade_match", "camera", "kill_counter"]);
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
               intro_text: f.intro_text || "", intro_sub: f.intro_sub || "", outro_text: f.outro_text || "" };
    },
    applyPreset(key) {
      const camera = this.cameraSettings(this.fx?.camera);
      const mine = (this.prefs.fx_presets || []).find(p => "my:" + p.name === key);
      const own = this.keepOwn();
      const texts = { intro_text: own.intro_text, intro_sub: own.intro_sub, outro_text: own.outro_text,
                      music: own.music, music_volume: own.music_volume, music_start: own.music_start, music_sync: own.music_sync, game_audio: own.game_audio, kill_counter: own.kill_counter };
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
      for (const k of ["music", "music_volume", "music_start", "music_sync", "game_audio"]) delete look[k];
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
      const list = (this.prefs.fx_presets || []).filter(p => p.name !== name).concat([{ name, fx: { ...this.fx } }]);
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
      if (r.path) { this.fx.music = r.path; this.fxChanged(); }
    },
    clearMusic() { this.fx.music = ""; this.fxChanged(); },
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
        ? "按你的描述，这个效果需要跟踪刀身或物体，并处理遮挡。当前版本不能自动复刻，不能用全屏滤镜替代；不会改动你的效果设置。"
        : "Your description requires object tracking and occlusion handling. Automatic recreation is not supported; no global filter will be substituted.";
      if (p.reason === "unknown_effect") return zh
        ? "暂时无法把这段描述对应到可实现的效果。请明确选择效果类型；复杂粒子、物体跟踪等暂不支持。"
        : "This description could not be matched to a supported effect. Choose a type explicitly; particles and object tracking are not supported.";
      if (p.status === "not_detected") return zh
        ? "这段画面没有检测到所选效果的足够证据。请缩小或调整时间范围，不会自动套用其他效果。"
        : "There is not enough evidence for this effect in the selected range. Adjust the range; unrelated effects will not be applied.";
      return zh ? "检测到可用的效果线索。下面是模板近似方案，点击应用后才修改对应选项；不代表逐帧复刻。"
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
      for (const k of ["music", "music_volume", "music_start", "music_sync", "game_audio"]) delete fx[k];   // music is chosen on its own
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
    setCustom(on) { this.customRounds = on; if (!on) this.allRounds(); },

    async get(url) { const r = await fetch(url); return r.json(); },
    async post(url, body = {}, timeoutMs = 0) {
      const ctl = timeoutMs ? new AbortController() : null;
      const timer = ctl ? setTimeout(() => ctl.abort(), timeoutMs) : null;
      let r;
      try {
        r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json", "X-Povforge-Token": this.csrfToken }, body: JSON.stringify(body), signal: ctl?.signal });
      } finally { if (timer) clearTimeout(timer); }
      const data = await r.json();
      if (!r.ok) throw new Error(data.error || r.statusText);
      return data;
    },
    async refresh() {
      const s = await this.get("/api/state");
      if (s.error) throw new Error(s.error);
      this.version = s.version; this.prefs = s.prefs; this.setup = s.setup; this.job = s.job;
      if (s.match_selection_limit) this.matchSelectionLimit = s.match_selection_limit;
      if (this.popupRadiusDraft !== null) this.prefs.popup_radius = this.popupRadiusDraft;
      this.queue = s.queue; this.update = s.update; this.screen = s.screen; this.sizes = s.sizes;
      const autoSeen = JSON.stringify((s.auto?.recent || []).map(r => [r.name, r.state, r.at]));
      if (this.auto && this.booted && autoSeen !== this.autoSeen) this.loadDemos();   // a download just arrived
      this.auto = s.auto || null; this.autoSeen = autoSeen;
      if (s.effects) this.fxMeta = s.effects;
      if (!this.fx && s.effects) {             // once: the effects used last time
        this.fx = { ...this.fxDefaults(), ...(this.prefs.reel_fx || {}) };
        this.fx.camera = this.cameraSettings(this.fx.camera);
        // Targeted reference proposals are valid saved effects even without a named preset.
        this.fxPreset = this.presetOf(this.fx);
      }
    },
    setDemoRows(rows) {
      const aliases = {};
      for (const row of rows)
        for (const path of row.aliases || []) aliases[this.folderKey(path)] = this.folderKey(row.path);
      this.demoAliases = aliases;
      this.demos = rows;
      this.alignDraftsWithLibrary();
    },
    async loadDemos(extract = false) {
      if (!extract && this.libraryRefreshing) return;
      const request = ++this.libraryRequest;
      if (extract) this.libraryRefreshing = true;
      try {
        const scan = extract ? await this.post("/api/demos/refresh") : {demos: await this.get("/api/demos")};
        if (request !== this.libraryRequest) return;
        const rows = scan.demos;
        if (!Array.isArray(rows)) throw new Error(rows?.error || this.t('noDemos'));
        if (extract) this.libraryIssues = scan.issues || [];
        this.setDemoRows(rows); this.libraryError = "";
      } catch (e) {
        if (request !== this.libraryRequest) return;
        this.libraryError = e.message;
      }
      this.demosLoaded = true;
      this.libraryRefreshing = false;
    },

    async pickDemo(path) {
      const request = ++this.inspectRequest;
      this.libraryOpen = false;
      this.showRun = false; this.setupOpen = false; this.reelOpen = false; this.customRounds = false; this.lastPath = path;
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
      this.libraryRefreshing = true;
      try {
        const r = await this.post("/api/browse", {multiple:true});
        if (request !== this.libraryRequest) return;
        this.libraryRefreshing = false;
        if (r.demos) {
          this.setDemoRows(r.demos); this.demosLoaded = true; this.libraryError = "";
          this.libraryIssues = r.issues || [];
        }
        const paths = r.paths || (r.path ? [r.path] : []);
        if (r.demos && !paths.length && !this.libraryIssues.length) this.toast(this.t('noPackedDemos'));
        if (!paths.length || this.batchSubmitting) return;
        if (!this.libraryDraft && paths.length === 1) return this.pickDemo(paths[0]);
        if (!this.libraryDraft) this.toggleMatchBatch();
        if (!r.demos) await this.loadDemos();
        await this.addSources(paths, this.libraryDraft);
      } catch (e) {
        if (request === this.libraryRequest) this.libraryRefreshing = false;
        this.toast(e.message);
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
      const draft = this.matchBatch;
      const matches = draft.sources.map(s => ({path:s.path, steamid:s.steamid,
        name:this.playerIn(s.info, s.steamid).name, map:s.info.map_pretty || ""}));
      try {
        const signature = JSON.stringify(matches);
        if (draft.signature !== signature) {
          draft.batchId = crypto.randomUUID();
          draft.signature = signature;
        }
        const players = new Map(matches.map(m => [m.steamid, {kind:'match', steamid:m.steamid, name:m.name}]));
        if (!await this.checkRecording([...players.values()])) return;
        const j = await this.post("/api/queue/add-matches", {matches, batch_id:draft.batchId});
        this.queue = j.queue; this.job = j; this.matchBatch = null;
        this.toast(this.t('batchQueued', {n:matches.length}));
      } catch (e) { this.toast(e.message); }
      finally { this.batchSubmitting = false; }
    },
    async confirmFolders() { this.prefs = await this.post("/api/folders/confirm"); this.loadDemos(true); },
    async chooseFolder(which) {
      this.prefs = await this.post("/api/folder", { which });
      if (which === "demos") this.loadDemos(true);
    },
    async savePrefs() {
      // Match order has its own serialized writer. A theme or language save may
      // still hold an older copy of it from the last background state poll.
      const {demo_order, ...settings} = this.prefs;
      this.prefs = await this.post("/api/prefs", settings);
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
      const all = this.chosenRounds.length === this.demo.rounds;
      const wasRunning = this.job.state === "running";
      const body = { path: this.demo.path, steamid: this.player.steamid, name: this.player.name,
                     rounds: all ? [] : this.chosenRounds.slice().sort((a, b) => a - b), map: this.demo.map_pretty };
      if (trial) body.trial = true;
      if(!await this.checkRecording({kind:'match',...body}))return;
      const j = await this.post("/api/queue/add", body);
      this.queue = j.queue; this.job = j;
      if (watch && !wasRunning && !j.queue?.paused) { this.viewId = null; this.showRun = true; }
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
      this.page = '';
      this.closeVideo();
      this.videosOpen = false;
      this.settingsOpen = false; this.setupOpen = false; this.reelOpen = false;
      this.viewId = it.state === "running" ? null : it.id;
      this.showRun = true;
    },
    async cancel() { const j = await this.post("/api/cancel"); this.queue = j.queue || this.queue; this.job = j; },
    async again(toReel = false) {
      this.viewId = null; this.showRun = false;
      if (toReel) this.reelOpen = true;
      if (this.job.state !== "running") this.job = await this.post("/api/reset");
    },
    async openPath(path, select = false) {
      if (!path) { this.toast(this.t("openMissing")); return; }
      try { await this.post("/api/open", { path, select }); }
      catch (e) { this.toast(e.message === "missing" ? this.t("openMissing") : this.t("openFailed", { e: e.message })); }
    },
    openUrl(url) { this.post("/api/open-url", { url }); },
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
    get progressPct() {
      const j = this.job;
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
    get runRounds() { return this.job.planned.length ? this.job.planned : this.roundList; },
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
      if (r.state === "running") return [map, item ? (item.rounds.length ? this.t("nRounds", { n: item.rounds.length }) : this.t("wholeMatch")) : ""].filter(Boolean).join(" · ");
      return [r.player, map].filter(Boolean).join(" · ");
    },
    stageLabel(s) {
      const src = this.job.source || [0, 0];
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
