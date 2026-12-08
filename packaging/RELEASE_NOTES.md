## PovForge v0.30.0

### 歌词与翻译

- 集锦的“背景音乐”和成片编辑里的每首歌都可以加歌词：导入带时间轴的 LRC，粘贴 `[00:12.50]The road ahead | 前方的路` 这样的文本，或点“在线找歌词”按时长选对应版本。
- 英文歌显示英文在上、中文在下；点“翻译缺少中文的行”可以补出中文，校对后再应用。中文歌只显示一行。
- 字幕在准星下方、底部状态栏上方，跟着歌曲起点、自动卡点、循环和换歌走。在成片编辑里可以先预览歌词再导出。
- 歌词会写进画面，建议保留一份无字幕的原片。集锦换歌时会清除上一首的歌词。
- 导入、预览和导出都可以离线完成。只有点“在线找歌词”时才会把搜索词发给 LRCLIB，点“翻译”时才会把缺少中文的英文行发给 MyMemory；音频和视频不会发出去。

### 液态玻璃更通透

- 0% 时就能透出更多背景，80% 时最通透。
- 弧形边缘会放大经过的画面，左上方有一道随轮廓变化的高光，边缘带轻微色散；文字和图标始终在玻璃上方。
- 播放视频时控制条只做一次折射，暂停后恢复色散，播放更流畅。

### 窗口顶部和两块面板

- 左上角的 P 标志、POVForge 字样和右上角的窗口按钮直接浮在窗口背景上，标题下面没有横线，背景渐变连续。
- 左侧导航和右侧工作区的边框、圆角、阴影和边缘高光完全一致。右侧面板不再有沿顶边拉长的亮线。

### 修正

- “Demo击杀视角”页面的说明改为新的切点规则（切点前或切点后 2 秒内阵亡会跟到倒地，首杀前 10 秒开始，末杀后留 8 秒）。

### Lyrics and translation

- Reel music and every song in the movie editor can carry lyrics: import a timed LRC, paste text such as `[00:12.50]The road ahead | 前方的路`, or press “Find lyrics online” and pick the version whose length matches.
- English songs show English above Chinese. “Translate missing lines” fills in the missing Chinese for you to check before applying. Chinese songs show one line.
- The captions sit below the crosshair and above the bottom status bar, and follow the song's start, beat sync, loops and song changes. “Preview lyrics” in the movie editor checks them before export.
- Lyrics are drawn into the picture, so keep a copy without captions. Changing the song of a reel clears the previous song's lyrics.
- Importing, previewing and exporting work offline. Only “Find lyrics online” sends your search words to LRCLIB, and only “Translate” sends the English lines that still lack Chinese to MyMemory. Audio and video are never sent.

### Clearer liquid glass

- More of the background shows through at 0%, and the most at 80%.
- The curved rim magnifies what passes underneath, a highlight at the upper left follows the outline, and the edge has a slight colour split. Text and icons always sit above the glass.
- While a video plays the control bar uses a single refraction pass, and the colour split returns when paused, for smoother playback.

### Window top and the two panels

- The P mark, the POVForge wordmark and the window buttons sit directly on the window background, with no line under the title and an unbroken gradient.
- The sidebar and the workspace share the same border, corner radius, shadow and edge highlight. The workspace no longer has a long highlight stretched along its top edge.

### Fixed

- The help line on the Demo kill POV page now describes the current cut rules (a death before the cut or up to 2 seconds after it is followed until the fall; the video opens 10 seconds before the first kill and stays 8 seconds after the last).
