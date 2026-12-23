# POVForge handoff

Last updated 2026-12-23, for v1.0.7; v1.0.0 to v1.0.5 have no entry here (see `git log`). "Start here" is current. "v0.27.0" below it
describes that version; v0.28.0 and v0.29.0 are the short lists just above "Not verified". Everything under "History" is older, newest first, and
some of it has been superseded by later entries.

## New in v1.0.7 (2026-12-23)

An optional switch leaves out more than 10 s without a kill ("10s没杀人，不管是啥情况，跳过，可以自己选择加或者不加").
Off by default; for `kills`, `kill_events` and `kills_deaths`, never for `duel` and `coop`.

- The rule is `cut_rules.without_quiet` (`QUIET_GAP`, `QUIET_AFTER`, `QUIET_BEFORE`); `withoutQuiet` in app.js repeats it
  for the estimate, and tests/test_skip_quiet.py holds both to the same plan. The setting is `skip_quiet` in the reel
  effects (`reel_fx`), so queue, CLI specs and matchmaking autopilot carry it. It is no look: presets leave it alone.
- Only the join changes. The plan, the recording and its cache cover a round's whole shot, so switching it off again needs no
  new recording. `select_views` (event reels) and `reel.run` (highlights) split a round's span as the last step.
- Parts of one round: only the first starts the round in the finished video's markers (`video_index.index_order`,
  `in_parts`; the later ones carry `again`), the kill counter runs on, and an after-kill replay goes behind its part.
- The page now ends a highlight round no later than the player's death plus `post_death`, as `pipeline.make_plan` records
  it: kills by a fire they left counted before, in the length and in the music plan. A kill on the very tick a recording
  ends at counts nowhere (`kill_windows`).
- AI tools: `add_reel` takes `skip_quiet` = app, yes or no. No boolean, because models fill in false for those.
- 4:3 is explained in the app, both guides and both READMEs: stretched and black bars, and why it has to be asked.
- The in-app update gave up when an AI client had stayed open over two updates (the owner twice on 2026-12-23): its
  `povforge-cli.exe` still ran from `update\backup`, and nothing can take a running file's place. Each update now has a
  backup folder of its own (`selfupdate.unused_backup`), and the step starts beside the work folder: PowerShell never
  removes the folder it is in, so every update's files had stayed there. The updater that runs is the installed version's:
  the way from 1.0.6 to 1.0.7 can still fail like that; closing the AI client helps.
- Not checked with a real CS2 recording; the joins were made from test clips with FFmpeg.

## New in v1.0.6 (2026-12-23)

Everyone is recorded with their own settings ("每个人都用自己的设置去录制集锦啥的，职业选手就用职业选手的，
我的就用我的，其他人就用其他人自己的"). For the user's own videos this replaces the fixed 1080P of v0.15.7.

- `server.player_look` says who somebody is and `server.task_sizes` how big the video and each CS2 window
  are. `videoPlan` in app.js repeats `task_sizes` for the page: change both together.
  - The user ("own": a Steam account that signed in on this PC): `own_video.py` reads the resolution from that
    account's cs2_video.txt and never writes it. No lookup.
  - Pros ("found"): prosettings.net and 1920x1080 as before. Footage made by v1.0.5 is still reused.
  - Anyone else: CS2 itself draws the watched player's crosshair and viewmodel from the demo. Demos have no
    resolution or aspect field (984 fields of a patch 14202 demo checked), so it is 16:9 unless the user
    picks another shape (`player_pictures`).
- `own_video.layout`: 16:9, or the shape of the screen itself, is the finished video 1:1. Anything else is
  stretched to the screen's shape or gets bars (`own_fit`). The panel's millimetres count too, because the
  desktop may be set to 4:3. A video with other people in it is always 16:9.
- The kill counter and the scoreboard intro follow the game picture in videos that are not 16:9.
- Crosshair codes in the format CS2 uses since 30 September 2026 (`CS` and 38 characters) are not read.
  The recording doesn't need them.
- No empty names in `/api/state`: PowerShell then hands over the whole answer as text, which stopped the
  first v1.0.6 release run in its smoke test. `own_displays` says "pc" for the PC itself.
- Not checked with a real CS2 recording: any window other than the 1080p and 4:3 ones used before.

## New in v0.41.0 (2026-12-11)

- `gui/static/liquid.js` and `liquid.css` add on-demand lenses to primary buttons, switches
  and segmented controls. The controls keep their DOM labels, focus and input. The lenses
  sample a shared background painted on palette changes. Large surfaces retain the SVG/CSS
  path. No video frames or exported files are involved. Appearance sliders update their
  sample during a drag and apply the global change on release.
- The bundled MIT engine comes from bilalgursen/liquid-glass at
  `b46fc979769eee55bac92deb2c3c738d40aa14c9`, `src/components/liquid-glass/engine.ts`
  (SHA-256 `325eff8eb04e90e372ae71ef9451d825f51aca5d9d178d3ab103c68f7d8aee2a`).
  To reproduce `vendor/liquid-glass.js`, use Node 24's `stripTypeScriptTypes` in strip
  mode and trim trailing spaces and tabs. The shader strings are unchanged. Keep the
  adjacent licence and THIRD_PARTY_NOTICES.md with the engine. No React runtime is needed.
- `window-frame.js` measures the scrolling pane's actual gutter on resize. Both recording
  bars reserve it plus their existing inset in `glass.css`. The old fixed inset alone let
  the bar cover 9 px of a 17 px scrollbar. The conversion notice has more inner padding.
- Run `tests/test_liquid_controls_browser.py`, `tests/test_window_frame_browser.py` and
  `tests/test_text_contrast.py` for keyboard, fallback, appearance, scrollbar and contrast
  checks. The scrollbar test opts into visible scrollbars in the CDP harness. The Windows
  check used a temporary WebView2 profile and simulated match data.

## New in v0.40.0 (2026-12-10)

Lyrics recognised by an AI on the user's PC, and an assistant tool that puts lyrics on a finished video
("加一个ai助手添加歌词，让ai识别"). Claude itself never fetches, writes or reads lyrics for the owner:
the app does it on the owner's own files, and tool answers never contain the text.

- `povforge/lyric_asr.py`: whisper.cpp (MIT) Windows CPU build b5907, ggml Whisper large-v3-turbo q5_0
  (MIT) and Silero VAD v6.2.0 (MIT), downloaded only after the user agrees (557 MB), each pinned by
  SHA-256 with a `.ok` marker beside it (tools/whisper, %LOCALAPPDATA%\povforge\models). whisper-cli runs
  `-l auto --vad -mc 0 -sns -ojf` below normal priority with a 1-hour watchdog. `to_lrc` joins the
  words of the whole song (time shared out by characters within each segment) and cuts lines at a pause
  of 0.8 s, before 48 characters, or at punctuation once a line has 20; an empty stamp clears pauses.
  On the owner's PC a 28 s clip took 14-22 s on the CPU.
- `povforge/lyric_video.py`: `add_to_video` makes "<name> 歌词版.mp4" beside the video (the name is
  reserved at once, one job per video). With a song file it looks the lyrics up on LRCLIB
  (`guess_query` reads names like 百万级装备听《Title》- Artist【Hi-Res】) and finds where the song plays
  by cross-correlating loudness rises at 50 Hz (≥8 standard deviations or it isn't trusted); otherwise it
  recognises the video's own sound. English lines get Chinese through lyric_tools' translation; lines
  it can't translate stay English (`lyrics.timeline(..., complete=False)`). FFmpeg burns the ass file
  found by its plain name from the temp folder (no drive letters or non-ASCII in the filter), copies
  AAC/MP3 and encodes other sound, logs errors to a file and has a watchdog. `Jobs` runs lyric work in
  threads; `snapshot()` drops the LRC unless asked, and App.busy() counts running jobs.
- Assistant: tool `add_lyrics(video, song, query, method, translate)` (13 tools). In-app it waits for
  the user's Confirm (the question names the file, its folder, the song, and the download size the first
  time); MCP's guide says to ask first. Refused while a recording runs. povforge_status lists the latest
  lyric jobs (progress, the new file, counts) without the lyrics.
- Page: the lyrics sheet's "AI 识别" (lyrics.js `recognizeLyrics`): POST /api/lyrics/recognize answers
  `needs_download` until the user presses "下载并识别", then GET /api/lyrics/job is polled and the LRC
  lands in the editor. Editor songs are found through `MovieEditor.audio_path` (the page only has ids).
- Tests: test_lyric_asr.py, test_lyric_video.py (real FFmpeg renders and alignment on synthetic sound;
  stand-ins for whisper), test_lyric_asr_browser.py (the sheet in Edge). Not tested on any copyrighted
  song; the real engine was checked on Windows' own synthetic speech of a public-domain rhyme.

## New in v0.39.0 (2026-12-10)

Every reel round opens at least 10 s before its first event, at a start PovForge picks ("以后集锦都改成
前10秒都录上，AI助手必须选一个合适的点开始录"): pieces that started 2-5 s before a kill gave no context.

- `povforge/lead_in.py`, `choose_start(first_event, round_start, rate, deaths, motion)`: looks
  between `ROUND_LEAD` (10 s) and `ROUND_LEAD + LEAD_SEARCH` (13 s) before the first event. A round
  start in that range or later opens the piece with the round. Otherwise the lowest cost wins:
  +4 if someone dies 0-1.5 s after the opening (it would open on a stranger's frag), -1 if 0.3-2 s
  after a death (a beat), the player's view turn speed (deg/s / 90, max 3) and 3 x the share of
  shooting/reloading ticks around it, and 0.5 x how far past 10 s it is. Movement (`Motion`)
  comes from the job's positions.pkl and keys.pkl (`round_openings`, for footage already planned)
  or from the demo (`motion_from_demo` via `demo.load_motion`: one player's yaw plus their keys,
  about 3 s for a match); without it only the round and the deaths count.
- Where: `reel_events.select_views` opens the first shot of every round (kill_events,
  kills_deaths, duel: the first view of the round only; later shots keep the pace; the old
  `FIRST_LEAD` for the video's first shot is gone). `reel._cut_points` (highlight reels) and
  `extras.make_highlight_video` (a match's highlight cut) open each round's piece with
  `round_openings`. Recordings reach far enough: highlight reels record 13 s (+1 s pad) before
  the first kill; event reels pass every shot's range as `cover`; a whole-match recording that
  starts after an opening is not reused for that round. Clutch teamwork (coop) keeps its own lead.
- The page's estimate (`eventWindows` in app.js) opens each round `round_lead` before its first
  event, or at the round start when that is within `lead_search` more; it leaves out the finer
  pick around deaths and movement (up to 3 s longer). tests/test_kill_pov_cuts.py still requires
  both sides to plan the same shots for its cases.
- The AI assistant: the MCP guide and add_reel's description say so (the in-app chat uses the same
  guide and tool descriptions); there is no start time for a model to pass.
- Tests: tests/test_lead_in.py (the rule's numbers, 10 s exactly when calm, the round start within
  reach, never before the round or after the event, always 10-13 s across random cases, not right
  before a death, a beat after one, avoiding a flick and a spray, motion from the job's frames,
  openings without round data); reel timing tests updated to the new openings, a duel test added.
  On the owner's PC the Cologne 2026 final's Inferno round 8 opened at tick 71914 (10.9 s before
  NiKo's first kill), round 21 at 198276 (12.3 s).

## New in v0.38.0 (2026-12-10)

Old demos converted for today's CS2 ("在povforge加一个功能，旧demo版本不兼容，能转换成兼容的，然后录制").
CS2 1.41.5.5 (AG2) made earlier demos unplayable: CS2 stops at "Error processing network message
CSVCMsg_ServerInfo". Found while recording BLAST Fall Final 2024 (patch 14030 = 1.40.3.0).

- `povforge/demo_upgrade.py` runs [cs2-demo-upgrade](https://github.com/ChetdeJong/cs2-demo-upgrade)
  (GPL-3.0-or-later, Rust) as a separate program: downloaded into tools/cs2-demo-upgrade only when
  the user converts, from the pinned release v1.0.2 with its SHA-256 pinned in the code (a digest
  from the same API as the download would not make a new release safe: bump KNOWN_TAG and
  KNOWN_SHA256 after checking one). Not bundled, no code copied, so POVForge's own licence is
  unaffected (THIRD_PARTY_NOTICES). It reads 1.39.4.8 to 1.41.4.1 and writes 1.41.5.5; `--json`
  gives NDJSON progress, a 30-minute watchdog stops a hung run, and a lock keeps conversions in
  one process from deleting each other's install. Download and file errors come back as one
  message the page shows.
- Not done (from the review): the app waits on the HTTP request while converting (a spinner, no
  progress; a first download plus a full match takes about a minute); copies of edited or
  re-downloaded demos are never cleaned from upgraded-demos; a job planned from a copy that was
  later deleted stops with a message to convert again.
- The header's `patch_version` decides (demo.demo_patch_version; a damaged file makes demoparser2
  panic with a BaseException, which counts as unknown = playable). FIRST_PLAYABLE 14155,
  UPGRADABLE 13948..14141.
- The converted copy goes to %LOCALAPPDATA%\povforge\upgraded-demos\<hash of path, size, mtime>\,
  never next to the user's demos (the library would list it), with a `.source.json` like the
  unpacked-archive cache. `prepare_demo` is now `unpack_demo` + `demo_upgrade.playable`, so every
  reader (inspect, plan, reels, trial) gets the copy once it exists; ticks are unchanged (checked:
  BLAST m3 round 16 kills at the same ticks). `hlae.record` swaps a job's old `demo_path` for the
  copy, or stops with NeedsUpgrade explaining what to do, before backing up settings.
- CLI `povforge upgrade-demo FILE...`. App: /api/inspect adds upgrade/demo_version/upgraded
  (computed fresh, not cached with the demo's details); the match page shows a notice with
  "转换 demo", the reel's source rows a short note and the button; POST /api/upgrade-demo converts
  (counted as reading a demo, so the app neither quits nor updates meanwhile); /api/open-url also
  opens exactly the converter's source page.
- Tests: tests/test_demo_upgrade.py (the converter replaced by a stand-in: states by patch, the copy
  in the cache and the original untouched, prepare_demo and check_playable, a changed original or a
  tampered copy not reused, a wrong checksum refused with nothing installed, the known-release
  fallback, the CLI). The real tool converted the BLAST demo (349 MB to 155 MB in 9 s).

## New in v0.37.0 (2026-12-10)

A chat inside PovForge with the model of the owner's choice ("保存 API Key吧，这样可以在povforge提问题"),
listed by company as asked ("不同公司的模型不能单独列出来吗？"). It uses the same 12 tools as MCP, run
in-process, and does not edit videos: it is not the cancelled AI editor.

- `povforge/assistant/providers.py`: DeepSeek, Qwen (Model Studio), Kimi, Zhipu GLM, Doubao (Ark),
  MiniMax, SiliconFlow, OpenAI, Gemini, Claude, OpenRouter, local Ollama, custom. Addresses and
  suggested models were checked against each provider's docs on 2026-12-09 (they change often:
  the page can fetch a provider's list, and any name can be typed). Extras some need: Zhipu
  `tool_stream`, MiniMax `reasoning_split` (dropped automatically if a request is refused for
  them), OpenRouter's attribution headers. An address may be changed (relays, workspace domains,
  international sites) and must be https unless it is this PC or a private network; this PC is
  reached without the system proxy, everything else through it.
- `keys.py`: keys are sealed with DPAPI (CurrentUser, own entropy) in assistant-keys.json beside
  app.json. The page sends a key once (POST /api/assistant/key) and only ever sees "••••" and its
  last four characters; keys are never in app.json, /api/state, logs or diagnostics. Provider
  errors are shown with the key replaced.
- `engine.py`: one conversation in memory, a thread per turn, the page polls
  /api/assistant/chat. Tool arguments are checked against the MCP schema (jsonschema) before
  `agent.service.call` runs them; start_queue, cancel_recording and remove_queued wait for the
  user's Confirm in the chat (10 min, then "no"); Stop closes the reply stream from the other
  thread. Every tool call gets its result even when stopped, so the history stays valid. A new
  provider or model starts a new conversation (earlier messages stay on screen).
- `openai_compat.py` (openai 3.66, Apache-2.0): streamed Chat Completions with tools. What a
  provider adds and wants back is sent back as it came: `reasoning_content` (DeepSeek answers 400
  without it when tools are used; Kimi, GLM, MiniMax keep it too) and extra fields of tool calls
  (Gemini's `extra_content.google.thought_signature`). `<think>` text in replies is hidden on the
  page but kept in the history.
- `claude.py` (anthropic 2.19, Apache-2.0; the claude-api skill rules: the official SDK, never an
  OpenAI-compatibility shim): a manual loop (the confirmations), streamed `client.beta.messages`,
  effort "medium" on the 5.x models, no sampling parameters (API version 2026-10-21). On
  Anthropic's own address only: top-level prompt caching, `eager_input_streaming` on the tools,
  and server-side `fallbacks: "default"` (beta server-side-fallback-2026-07-01) for
  claude-opus-5-5, claude-sonnet-5-5, claude-opus-5 and Fable 5.1/5.2. After a fallback inside a
  reply the declined model's thinking and tool calls before the last fallback block are not sent
  back or run. Refusals and cut-off tool calls are not kept in the history.
- Page: sidebar "AI 助手" (page 'assistant'), Settings → AI 助手 now has "在 PovForge 里提问"
  above the MCP part. Replies are plain text (x-text). `/api/open-url` also opens the providers'
  key pages listed in providers.py, nothing else.
- Tests: tests/test_assistant.py (stand-in OpenAI-format and Anthropic servers through the real
  handler: keys, tools, reasoning echo, confirmation, Stop, errors, model list, Claude request
  shape and fallback echo), tests/test_assistant_browser.py (the page in Edge with a stand-in API).
  The packaged app is checked by packaging/assistant_check.py in the release workflow.

## New in v0.36.0 (2026-12-10)

AI assistants drive PovForge through MCP. The owner asked for it ("给povforge写个mcp ... 让llm去
指挥干活") and for "as many models as possible", so there are three ways in, all with the same 12
tools: `povforge-cli mcp` over stdio (Claude Code, Codex, Gemini CLI, Qwen Code, Cursor, VS Code,
Cline, Cherry Studio with DeepSeek/Qwen/GLM/Kimi/Doubao/Ollama, LM Studio), `povforge-cli mcp
--http` at http://127.0.0.1:18765/mcp with a bearer token (Open WebUI and other address-only
clients), and `povforge-cli agent tools --format openai|mcp` / `agent call <tool> <json|->` for
models with function calling only. Built on the official SDK `mcp` 2.3.0 (MIT; v2 renamed FastMCP to
`mcp.server.mcpserver.MCPServer`, and mcp_types fields are snake_case); fastmcp was an alternative,
Unity MCP a structure reference, mcp-for-blender (GPL) ideas only.

- `povforge/agent/service.py` runs in the app: `call(app, name, args, library=)` behind POST
  `/agent/v1/<name>` (status, demos, inspect, highlights, videos, add_match, add_reel, start, pause,
  cancel, remove). Short answers, bilingual refusals (`AgentError` -> 400), every argument checked.
  Rounds are picked by the reel page's rules (app.js reelCandidates / recompute / addHighlights;
  HIGHLIGHT_KILLS; score k*10+hs+25*clutch; highlight reels best clip last); `rounds` like "2:16"
  override them in the given order. Coop reels are not offered (teammate switches).
- Added work never launches the game by itself: `Queue.add/add_reel(hold=True)` keep the queue
  paused while nothing records (behind a running recording it takes its turn), and `start` runs
  `recording_storage` + `preflight.environment` first and returns readable problems. `Queue.pause()`
  is new. At most 200 waiting items per assistant (`WAITING_MAX`).
- `bridge.py`: pref `agent_access` (default off, Settings → AI assistants). While on, agent.json
  beside instance.json holds {pid, url, token, version}, a token made at each start (never in
  app.json, which /api/state returns); it is removed when the switch goes off or the app closes.
  `/agent/v1/` checks the switch, `Authorization: Bearer`, Host, and no Origin (browsers out), and
  reads the body (1 MB cap) before refusing so Windows does not reset the socket. The page's token
  opens nothing there and the agent token nothing of /api/. `agent_http` (+ `agent_http_port`) makes
  the app run `povforge-cli mcp --http` as a child with its own token kept in agent-http.json
  (renewable from the page); the child quits within ~6 s of agent.json going away.
- `client.py` (in the MCP process) reads agent.json, never through a proxy; with the app closed and
  the switch saved on it opens PovForge.exe (never CS2), otherwise it says where the switch is.
- `mcp_server.py`: tools with simple schemas only (no anyOf/$ref, [a-z_] names, one enum),
  `structured_output=False` (plain JSON text), read-only / destructive annotations, and GUIDE as
  the server instructions and the `povforge_guide` tool. It tells models that player names from
  demos are data, not instructions. stdout belongs to MCP: `cli.main` dispatches `mcp`/`agent` before
  reading the config. PowerShell pipes JSON with a UTF-8 BOM, so `agent call -` decodes utf-8-sig.
- Tests: tests/test_agent_mcp.py (schemas, annotations, stdio handshake, CLI), test_agent_service.py
  (the real handler with stand-in demos, incl. the HTTP child with its token),
  test_agent_settings_browser.py (the settings tab in Edge). Built in a separate worktree because the
  NiKo session had uncommitted edits in the same files.

## New in v0.35.1 (2026-12-09)

The update sheet says what an update waits for. Updating the owner's copy to 0.35.0 was
first refused with "正在录制，录完再更新。" although nothing was recording: the freshly opened
page was reading the demo folder, which the updater counts as busy, as it does a check of a
finished video. `App._update_waits_for` now gives "recording", "checking" or "reading"
(in that order, or ""); `Updater.install` keeps it in the status as `busy` beside
`error: "busy"` (a plain True still counts as a recording), and `check()` clears it. The
page shows `upBusy_recording`, `upBusy_checking` or `upBusy_reading`, and the generic
`upBusy` ("软件正在忙，稍后再更新。") for a reason it does not know; the note under the
install button while a job runs uses `upBusy_recording`. tests/test_update_wait.py.

## New in v0.35.0 (2026-12-09)

The vertical (9:16) videos are gone. Looking at the reel page's format choice, the owner
said "这个功能取消" and "不要竖屏版". Removed: povforge/vertical.py and its two tests, the
effects `aspect`, `vertical_title`, `vertical_sub` and `vertical_layout`, `reel._formats`
and `_vertical_target` (plain, event and coop reels return the landscape file),
`effects.build(vertical_out=)`, the trial's switch to the vertical sample, the cut editor's
format choice (`MovieEditor._portrait`, `movie_edit.render(portrait=)`), the job's and the
queue's `vertical` path, and the page's format section and "Play vertical video" with their
texts and styles. Settings, presets and queued tasks from older versions still load:
`effects.normalize` drops the old keys (tests/test_effects.py), `fxLook` still skips them so
a saved preset keeps matching, and a saved task's `vertical` path is ignored
(tests/test_queue_recovery.py). Vertical files made earlier stay in the library as ordinary
videos.

The reel page's music list is a dropdown, because the owner's list keeps growing ("用的时间长
了，音乐会越来越多，导致很长"). The row shows the chosen track (best-fit badge, fit or file
line) and the library count. The list opens over the page (`.music-options`, z-index 4:
above the page, under the bottom toolbar 5, notices 20 and sheets 30; `scroll-margin-bottom`
keeps it above the toolbar when it opens). The row's `open` class shows it, not `x-show`:
x-show shows a frame later, and the focus and scrolling raced it. Opening scrolls and
focuses in a microtask right after Alpine's own update, not in `$nextTick` (a timer): on
CI a test click measured before that timer landed on another track once the list moved. More than 6 tracks bring a
search box (Enter picks the first match); ↓/↑ move between the search box and the rows,
Enter or Space picks, and Escape, a click outside or the focus leaving closes it, giving
the focus back to the row's button. A finished recommendation opens it without moving the
focus, so the ranking shows as before. Built with Alpine; Tom Select and Choices.js were
only references. tests/test_music_browser.py drives it with real mouse and key events.

The owner wants a video introducing PovForge once the features are further along. They
decide when; do not start it until they say so.

## New in v0.34.1 (2026-12-09)

The light theme and the white accent, after the owner looked at 0.34.0 in the app: the
colours were "still not right", the page "looks very dark", and after two rounds of
screenshots "black is too heavy" and "not just one colour; the colours that should be there
stay". look.css now gives the light theme a white page (`--window` #ffffff, `--sidebar`
#fbfbfc, a whiter `--toolbar`, a 1px hairline in `--shadow` so white cards still show), a
near-white field behind the glass (`--workspace-base` #fcfdfe, the blue light at .18) and
whiter glass (sheet tint .78, glass tint .74), so the owner's 40% glass transparency no
longer shows grey; unselected appearance cards get a faint edge. The sheet tint cannot go
higher: at .84 tests/test_glass.py found the match list no longer shows the light behind
it (a channel moved by 15 or less), and see-through sheets are the point of the glass. Dark values are untouched:
the dark rules are more specific and the glass values keep their dark half in light-dark().
The white accent (pref value still "white", so nothing to migrate from 0.34.0): white fills
with dark text and a hairline (a translucent white on a dark page), thin marks `--acc-l`
#3a3a3c / `--acc-d` #f2f2f7, a white slider knob, switches `var(--green)`, and neutral glows
behind the glass and in the sidebar, so it differs from the blue accent in every control
while green, red and orange keep their meaning. Tried on the way and dropped after
side-by-side screenshots: black and white fills (too heavy) and white fills with blue marks
(the owner: "what is the difference from blue?").

## New in v0.34.0 (2026-12-09)

Rounds of part demos. The owner picked NiKo on falcons-vs-gamerlegion-m1-nuke-p1 and got
"主体画面约 0:00 · 0 段": demoparser2's `parse_player_info` is empty for that demo (and for two
FACEIT demos among the owner's saved inspections), so `d.players` was empty, `inspect_demo`
gave every player `rounds_event_k: []`, and the page read the empty list as "no kills" (an
empty array is truthy in JS). `demo._alive_players` now adds everyone alive at some tick of
the `is_alive` pass `load_demo` already makes (coaches and casters are never alive), so
`find_player` and recording work as well; `per_round` gives n-long lists for any player; the
page falls back to `rounds_k` when `rounds_event_k` is empty. The m2-mirage-p1 part ends in
`begin_new_match` after its last round, which v0.33.0 wrongly called by design:
`planner.match_start_tick` takes the last start or restart that a played round follows (0 if
none), so warmup and knife rounds stay out but a final restart no longer empties the demo;
`build_rounds(..., restart_ticks=)` skips a last round that a restart interrupted; and
`load_scoreboard` reads from before such a restart (it read 0:0). `INSPECT_VERSION` is 6, so
saved inspections are read again. Checked on the owner's demos: Nuke p1 12 rounds, 10 players,
NiKo 12 kills; Mirage p1 4 rounds at 4:0 (was 0 rounds, 0:0), and Mirage p2 goes on from 4:0
to 13:6 (4 + 15 = 19 rounds); Nuke p2, Mirage p2 and the Cache match unchanged (Cache: 17
rounds, 121 events). `tests/test_part_demos.py`.

Music list. The owner thought their music folder was the music list. `/api/pick` with
`{"kind": "audio", "multiple": true}` returns `{"paths": [...]}` (music only) and opens at the
folder of the list's last track; `addMusic` adds several at once (skips known ones, stops at
`MUSIC_LIBRARY_MAX` with `musicErr_full`, selects a track only when one was picked, else toasts
`musicAddedMany`). With an empty list the recommend row shows `#music-recommend-add` instead
of a disabled Recommend, and the texts say the list holds only tracks added with Add music…

Look (`look.css`, loaded last). White replaces the graphite accent (`prefs.ACCENTS`;
`load_prefs` turns graphite into white and anything unknown into blue): fills are white with
black text (with an edge on a light page), thin marks are the text colour (black on light,
white on dark), the accent glows of the page and the sidebar stay light. Controls take what
iOS 26 does with liquid glass, learned from Rone89/cilicili (GPL-3.0, a SwiftUI app; nothing
copied): its `glassEffect(.regular.tint(background 18%).interactive())`, `.glass` and
`.glassProminent` buttons, white foreground with a soft shadow on media and soft scroll
edges. Here: a top-lit rim on buttons, a sheen on the primary one, and a press that shrinks to
0.96 and springs back (off with reduced motion). Body text is weight 500: Segoe UI Variable
has a real medium for English; Microsoft YaHei has none, so with the system font Chinese text
comes from Noto Sans SC (OFL 1.1, from google/fonts), weights 500 and 700 as two WOFF2
subsets of about 1.07 MB each in `static/vendor/` (GB2312 plus every CJK character of the
page; `packaging/subset_font.py`, fontTools for building only; `@font-face` "PovForge SC"
with a CJK-only unicode-range, after Segoe UI in `--font`). A `-webkit-text-stroke` was tried
first and dropped: the owner saw it blur the text. `tests/test_interface_font.py` checks the
files, the licence and that every CJK character of the page is in both weights (skipped
without fontTools). The back link draws one underline under chevron and label (`::after`),
and the chevron sits 3 px higher.

Texts and READMEs. About 40 of the longest texts were shortened in both languages, 7369 → 6303
characters, with every placeholder kept. README.md is now Chinese and the default, README.en.md
English; both are short, with screenshots in docs/images taken from the fake API of the
workspace tests at twice the pixel density. The long READMEs moved to docs/guide.zh-CN.md and
docs/guide.en.md. The GitHub repository description is in both languages.

## New in v0.33.1 (2026-12-08)

The update sheet's notes. `updater._plain_notes` now drops the release title
(`## PovForge vX.Y.Z`; the sheet has its own) and the marks of `### ...` headings, and reads
CRLF bodies. Its limit went from 900 to 3000 characters: the notes carry both languages and
the page (`notesText`) keeps the reader's, so 900 cut the English half of the v0.33.0 notes
(the sheet got 831 of 1034 characters and lost the last two English bullets). Seen while
updating the owner's copy to v0.33.0, when the 0.32.0 sheet showed "### 击杀类型筛选". The
sheet is drawn by the installed version, so the fix shows from the update after 0.33.1; the
v0.33.1 notes have no headings, so the 0.33.0 sheet shows them cleanly as well.
`tests/test_gui.py::test_release_notes_reach_the_update_sheet_as_plain_text` also checks
that the shipped RELEASE_NOTES.md reaches the sheet whole.

## New in v0.33.0 (2026-12-08)

Kill types: `model.KILL_TRAITS` ("smoke", "noscope", "wallbang", "blind", "air", "long") on
`Death.traits`, read by `demo.kill_traits` from the demoparser2 `player_death` fields
thrusmoke, noscope, penetrated > 0, attackerblind, attackerinair and distance >= `LONG_RANGE`.
35 m comes from 755 kills of five local pro demos: median 17.2 m, p90 33.1 m, p95 38.4 m, so it
keeps the longest ~8%. `recording_details.VERSION` is 4 and every event has `traits`, so
inspections saved by older versions are read again. `ReelItem.traits` (whitelisted, kept in
KILL_TRAITS order), `ReelItem.filtered` and `ReelItem.matches(death)`: a kill passes when it
uses a chosen weapon (if any are chosen) and has any chosen type (if any are chosen).
`reel.run`, `reel_events.select_views` and `trial.reel_views` all use `matches`; the page has
the same rule in `killPasses` (eventWindows, itemEvents, weaponMatch, the estimate and
`musicPlanKey`), and `tests/test_kill_traits.py` runs the page code in node against the Python
selection on the same events. Queue items, saved tasks, the reel spec and recording presets
carry `traits`; coop sends none. Expanded rounds list the types after the weapon and headshot
(`eventLabel`), and each type chip counts the players' own kills (`traitCounts`). Checked on a
local full match (falcons-vs-100-thieves, Cache): 17 rounds, 121 events, the event types equal
to those of the parsed kills. A part demo that ends in a match restart
(falcons-vs-gamerlegion-m2-mirage-p1: `begin_new_match` at tick 33123, after its last round)
has no rounds and so no events, as before: `load_demo` counts the match from the last
restart (fixed in v0.34.0: a restart with no round after it no longer counts). Not done: no
badge in the video for the kill type.

## New in v0.32.0 (2026-12-08)

(The vertical videos were removed in v0.35.0; kept here as history.)
Phase 2 of the vertical videos: `effects` `vertical_layout` ("full" | "zoom"), kept by
`for_event_reel`, reset by `is_plain`, left out of `fxLook` and kept by `keepOwn`; the cut
editor has the same choice (`MovieEditor._portrait` -> `layout`). "zoom" (`vertical.zoom_parts`)
puts the square around the crosshair at (0, 420) 1080x1080, the radar at (30, 180) scaled to
224 px high, and the kill feed crop (x 74.5%..99.6%, y 6.2%..25% of the source) in the room left
on the right with a thin frame; title above, lyrics below the square. `find_radar` samples ten
frames of the top-left third and votes for the long straight edges that stay put: top and left
near the corner, bottom at least 15% of the height down, and the right edge chosen by the
radar's shape (width 1.2-1.5 x height) so the team bar's card edges at x 515/593 are skipped.
Measured on two reels the owner made today (karrigan, kyousuke): radar (5, 4, 389, 292) at
1080p, found in about 6 s on the whole video. The cut editor caches the answer per file version
(`radar_of`). Older recordings (before v0.26.4) have no radar: `find_radar` returns None and
only the kill feed moves. Not checked: a player with a much larger or smaller radar scale.

## New in v0.31.1 (2026-12-08)

One PovForge per state folder (povforge/gui/single_instance.py). Starting the app while it
runs used to start a second copy; on 2026-12-08 that happened three times on the owner's PC
(once the second copy fell back to an Edge window because WebView2 was busy). Two copies would
both watch the matchmaking folder and run the queue. `server.main` now takes the mutex
`Local\PovForge-<sha256 of the state folder>` before `App()` when it opens a window; the server
without a window (`open_browser=False`, tests) is never held back. A second start finds the
running window by its exact title and by the program file of its process (`_this_program`, not
`sys.executable`, because a venv's python.exe runs the interpreter as a child), restores and
raises it, and exits. A copy without such a window (Edge fallback, or still finishing a job
after its window closed) gets `open_window` onto the page saved in `<state>/instance.json`;
otherwise a message box says it is open. The self-updater waits for the old process before
relaunching, so the mutex is free by then. Checked with tests (real mutex, a minimized tkinter
window restored) and by starting the app from source twice with a separate state folder: the
second start exited in under a second and the first window became the foreground window.

Also in v0.31.1: full settings saves (`savePrefs` in app.js) run one at a time through
`prefsWrite`, in the order asked, and only the newest answer replaces `this.prefs` (with
`appearanceDraft` on top). Before, two sliders moved quickly sent two saves at once; the
threaded server could store and answer the older one last, so the page showed, and the server
kept, the value from before the second slider moved. That made test_workspace_browser fail
once on the CI runner (Python 3.11). Full saves also leave out `demo_order`, `music_library`,
`reel_fx` and `fx_presets`, which have their own requests, and a state poll does not replace
`prefs` while a save is under way (`prefsSaving`). tests/test_prefs_saves.py answers two
waiting saves newest-first, the way the threaded server can.

## New in v0.31.0 (2026-12-08)

(The vertical videos were removed in v0.35.0; kept here as history.)
Vertical 9:16 videos (povforge/vertical.py), phase 1 of the plan the owner approved.

- `effects` has `aspect` ("landscape" | "portrait" | "both"), `vertical_title` and
  `vertical_sub` (one plain line each, cleaned in `normalize`). They never make a reel
  non-plain (`is_plain` resets them) and are kept by `for_event_reel`. Portrait drops the
  letterbox. The page sends the title (default: the reel's name) and the maps/kills line;
  `fxLook` ignores the format, so styles and presets never change it.
- The frame is 1080x1920: the source scaled down into the middle (`band`), a blurred and
  darkened copy behind it, the title above and the lyrics below (`subtitles`, one ASS file;
  typed text is escaped by `lyrics._draw`). Nothing is cropped or enlarged, so the native
  radar and HUD stay. `graph` is reused by the cut editor with its own labels.
- Effects reels: `effects.build(..., vertical_out=)` encodes the vertical video from the
  same joined picture and sound (lyrics placed for it). Portrait only: `out` itself is
  vertical and gets the vertical name. Plain and coop reels: `reel._formats` converts the
  published file (`vertical.convert`) and, for portrait only, deletes the landscape one and
  its index (`video_index.forget`). Vertical files get cut points without `tail` links,
  because the raw recordings are landscape. The CLI prints `Vertical: <path>` for the
  second file; the job and queue keep it as `vertical`, and the library remembers it.
- Trials with both formats make only the vertical sample. Automatic matchmaking reels use
  the saved `reel_fx`, so they follow the chosen format.
- Cut editor: `aspect`/`vertical_title` options (`MovieEditor._portrait`); exports
  `name（竖屏版）.mp4` / `name (vertical).mp4`, and previews show the vertical frame.
- Speed: on the owner's PC a 10 s 1080p60 excerpt took about 17 s to encode vertically
  (libx264 veryfast), about twice a plain re-encode; h264_nvenc did it in about 9 s. GPU
  encoding is not used yet.
- Phase 2 (a 1:1 zoomed centre with the radar and kill feed moved to the top) needs a new
  recording with the native radar to measure where it sits. The two reels in the owner's
  output folder are older recordings without a radar.
- Checked: unit tests, FFmpeg renders (layout by pixels, title and lyrics positions,
  markers), the page in headless Edge in both themes, and a 10 s excerpt of the owner's
  m0NESY reel converted in the scratch folder (not in the output folder). Not checked: a
  real CS2 recording made with the format chosen, and the page in the WebView2 window.

## New in v0.30.0 (2026-12-08)

The owner reviewed the before/after screenshots and asked for this release.
The Kill POV help line in text.js now states the v0.29.0 cut rules (it still
said "within 5 seconds"). The lyrics User-Agent names the real repository.

- The P, wordmark and window buttons sit directly on one background painted by
  the window body. The owner wants the wordmark directly on the background.
  Keep the 38 px caption free of any full-width rule, shadow or separate lens.
  After the transparent 7 px gap, both lower panels must retain complete rounded
  outlines, including their individual top borders. Keep the native drag region,
  window buttons and corner clip. Pixel tests distinguish the seamless caption
  from the two panel outlines in both themes.
- The workspace frame shares the sidebar's border, radius, shadow and glint.
  A percentage gradient stretched the glint along the five-times-wider frame,
  so sidebar-glass.css measures both glints in --pane-run, the sidebar's own
  128deg gradient length (from --side-w and the window height). The sidebar
  renders as before (at most 2/255 per pixel at 1260x820). Checked in both
  themes at 0, 40 and 80 percent in headless Edge only, not in the app window.
- In glass.js a quarter superellipse and Snell's law give a lookup table for
  inward refraction. A half-resolution PNG is generated only at first layout
  and on a debounced size change. Two 16 px lips share one map on long lists.
  Three RGB samples use the same image. A playing video uses a single sample,
  switching back to three when paused. The controls and text are outside the
  filter. The CSS light is fixed at upper left with a weaker opposite glint.
  Tune --glass-rim, --glass-depth, --glass-ior, --glass-dispersion and
  --glass-specular in glass.css. The existing slider still sets --glass-density.
  No third-party code or runtime dependencies were added.
- For the optics see [Kube's derivation](https://kube.io/blog/liquid-glass-css-svg/),
  the [archisvaze SVG demo](https://github.com/archisvaze/liquid-glass),
  [iyinchao's visual reference](https://github.com/iyinchao/liquid-glass-studio)
  and the [rdev channel split](https://github.com/rdev/liquid-glass-react).
- Lyrics are optional on reel music and each editor song. lyrics.py handles
  timed LRC, English over Chinese, single Chinese lines, offsets, loops, song
  changes and preview windows. The final picture uses FFmpeg's ass filter
  when captions overlap the output. A reel without captions retains its fast
  mux. Export and preview use the saved text offline. Baked text cannot be
  removed by replacing an audio track. Keep a caption-free original.
- gui/lyric_tools.py implements explicit LRCLIB lookup and MyMemory translation.
  The search receives the text of the search box. Translation receives only
  missing English lines, with repeated lines reused. Users can correct the
  LRC in the dialog or continue a partial translation. Screen and audio data
  stay local. The separate Openverse switch is unchanged.

Open .test-tmp/glass-review/index.html for the local comparison viewer.
The before and after folders have same-position headless Edge screenshots for
light and dark, each at 0%, 40% and 80%, for the library, scrolled list and
paused player. The two title-orange pairs reproduce the owner's accent.
The bounds.json files compare 21 element rectangles against the original
checkout in the library, scrolled list, player and settings. All matched.
The screenshots use the workspace_site fake API and a synthetic video. The
version in that test fixture is a placeholder. Look and feel of the highlights,
dispersion and title alignment were judged from screenshots. Automated tests
also inspect the PNG channels, rendered rim, shared color field, both playback
filters, reduced transparency, forced colors, contrast and the editor's MP4s.
Headless Edge tests do not verify rendering in the native WebView2 window or
guarantee frame rate on another PC. The first playback stress samples had
dropped frames. The controlled 720p60 comparison in playback/video-comparison.json
reported 0 dropped frames in both single-pass playback intervals (247 and 246
frames) and no map rebuilds. No game or Steam launch, settings change or
release was used for these checks.

## Start here

Rules the owner set (still in force):

- Never launch CS2 or HLAE and never touch the owner's real CS2 or Steam settings.
  Tests use a stand-in game and temporary folders only.
- Keep `settings_guard` backup and restoration working (see "Settings safety").
- Every change comes with matching changes in both languages: README.md (Chinese, the
  default) and README.en.md for the short overview, docs/guide.zh-CN.md and
  docs/guide.en.md for the details.
- Cancelled and not to come back: third-person and camera imitation, the AI
  editor, the per-kill victim picker (`camera.selected`), a deaths-only mode,
  vertical (9:16) videos. (The v0.37.0 chat is not the AI editor: it only uses the
  MCP tools and never edits a video.)

Where things are:

- `povforge/agent/` AI assistants: `service.py` (in the app, /agent/v1/), `bridge.py` (switch,
  agent.json, the HTTP child), `client.py` and `mcp_server.py` (`povforge-cli mcp` / `agent`).
- `povforge/assistant/` the chat inside the app (/api/assistant/...): `providers.py`, `keys.py`
  (DPAPI), `engine.py`, `openai_compat.py`, `claude.py`.
- `povforge/pipeline.py` whole-match POVs; `reel.py`, `reel_events.py` reels;
  `hlae.py` and `director.js` recording; `effects.py`, `style.py` editing styles;
  `settings_guard.py` the owner's game settings.
- `povforge/gui/server.py` the local web server, the recording queue (`Job`,
  `Queue`) and the HTTP handler. Split out of it in v0.27.0: `gui/prefs.py`
  (app folder, app.json), `gui/demos.py` (library scan, match archives, the key of
  a saved inspection), `gui/updater.py` (GitHub release lookup, installer).
  server.py re-exports what other modules and tests read; tests that replace
  `latest_release`, `can_self_update` or `run_installer` do it on `updater`.
- `povforge/cut_rules.py` the seconds around a kill, the paces and what counts as
  a highlight. `/api/state` sends them to the page as `cut_rules`.
- `povforge/gui/static/app.js` the page; `text.js` its texts (zh and en, same keys).
- `povforge/fsutil.py` atomic writes and keeping unreadable state files.

Checking a change: `ruff check .`, `python -m pytest -q`, `node tests/director_sim.js`.
`.github/workflows/ci.yml` runs the same on every push to main and pull request,
on Windows with Python 3.11 and 3.12. The browser tests need Edge or Chrome and
the render tests FFmpeg; without them those tests are skipped.

Releasing: set `__version__` in `povforge/__init__.py`, write
`packaging/RELEASE_NOTES.md` (its first line must be `## PovForge vX.Y.Z`), push
with `git push origin HEAD:main` (the local branch name differs from main), then
`gh workflow run windows-app.yml --ref main -f release=vX.Y.Z` (releases are made
by this manual run, not by pushing a tag). The release must show
PovForge-Setup.exe, PovForge-windows.zip and SHA256SUMS.txt. Record it in
`docs/releases/vX.Y.Z/`. Releases v0.21.0 to v0.26.4 are summarised in
`docs/releases/v0.21-v0.26.md`; the 2026-10-21 audit is in `docs/audits/`.

New in v0.28.0 (2026-12-07):

- Settings → Appearance has a glass transparency slider. `glass_transparency`
  (0 to 80, ranges in `prefs.SLIDERS`) becomes the CSS variable `--glass-density`,
  the share of each glass tint that is kept (glass.css, sidebar-glass.css).
- A dragged match row is picked up: `liftDemoRow`, `locateDemoDrop`,
  `landDemoRows` and `settleDemoRows` in app.js, styles in order.css. The drop
  target comes from the rows' measured slots, not from the element under the
  pointer, and the order is still saved at once when the row is released.

New in v0.29.0 (2026-12-07):

- Finding music, two ways, each behind its own switch in the music part of the reel
  page (`prefs.MUSIC_SWITCHES`; the server refuses the requests while a switch is off).
  `music_recommend` (on): `/api/music/score` ranks a track of the user's list against
  the kill times the page estimates for the planned video (`musicTimeline` in app.js);
  analysis is `music_sync`'s, kept in `<state>/music-analysis`. `music_online` (off):
  `/api/music/search` and `/api/music/add` use the Openverse API without a key
  (`povforge/music_finder.py`), licences CC BY, CC0 and public domain only. A download
  goes to `<output>/音乐` with a `.credit.txt`, and its credit, licence and page are kept
  in `music_library`. The file's address is always asked from Openverse by id, never
  taken from the page; only https to public addresses is opened, redirects included,
  with a size cap and a content-type check. Endpoints are in `povforge/gui/music.py`.
- Kill POV (`kill_events`) cuts, in `cut_rules.py` and `reel_events.py`. The shots are
  put in their final order first (after the weapon filter). A shot is cut `KILL_TAIL`
  after its last kill unless the player dies before that cut or within
  `DEATH_AFTER_CUT` (2 s) after it; then it stays until `DEATH_TAIL` after the death.
  This replaces "dies within 5 s of the last kill" (`DEATH_WITHIN`), so a death between
  4 s and 5 s after the last kill of a middle shot is no longer shown. Since v0.39.0
  every round's first shot opens where `lead_in.choose_start` says (`ROUND_LEAD`, 10 s,
  or more; see "New in v0.39.0"); the last shot of the whole video stays `LAST_TAIL`
  (8 s), limited to the round's footage (`_open_and_close`). `pipeline.make_plan(cover=...)`
  records every shot's round far enough, and a whole-match or earlier event recording
  that is too short for them is not reused.
  The page plans the same shots in `reelShots`; tests/test_kill_pov_cuts.py feeds both
  sides the same matches and compares them.

Not verified, or left open:

- The Openverse search was tried against the real service on 2026-12-07 from the
  development PC (`music_finder.search`), and a result's file was opened as far as
  its headers (audio/mpeg, 4.5 MB). No file was downloaded in full, and inside the
  app both were only checked with stand-ins. Listening to a search result uses the
  page's `<audio>` with the host's address and was not tried in the WebView2 window.
- The new Kill POV cuts were checked with planned ticks and fake recordings only.
  How the longer first and last shots look in a real recording is the owner's call,
  as is the change from 5 s to "2 s after the cut" for following a death.
- Behaviour in the real CS2: nothing here has been run against the game.
- `hlae._put_settings_back` force-closes every `cs2.exe` by image name. Whether
  that is intended when another CS2 is open was never confirmed with the owner.
- Why Edge sometimes exits its first process at once and continues in another one
  (seen on the owner's PC on 2026-12-07, Edge 158) is not known; `cdp.Browser`
  now handles both cases.
- tests/test_camera.py turns every warning into an error, so anything a test
  leaves for the garbage collector can fail it later. tests/conftest.py closes
  the preview folders of Apps made by tests for that reason. Some tests still
  leave sockets unclosed (seen with `-W error::ResourceWarning`); they have not
  failed a run so far.
- The lifted row and the glass slider of v0.28.0 were checked in headless Edge
  only (docs/releases/v0.28.0/); how the drag feels by hand is the owner's call.

## v0.27.0

v0.27.0 (2026-12-07, owner-approved "Phase 1" of the improvement plan): saved
state that cannot be read is kept, never silently overwritten. povforge/fsutil.py
holds atomic_write_text and quarantine (rename to <name>.corrupt-<time>).
queue.json stays in place until the first save and is then moved aside; app.json
that fails to parse is moved aside at load, one that only could not be opened
stays until a save; if a file cannot be moved aside, saving is refused.
/api/state carries prefs_notice for the sidebar. settings_guard writes its
manifest atomically and validates it before touching any game file; a damaged
manifest raises a clear RuntimeError and nothing is deleted. Tests:
tests/test_state_files.py.

Also in v0.27.0 ("Phase 2", same day): compressed demos stop unpacking at 8 GiB
(demo.MAX_UNPACKED_BYTES; zstd is read across frames). The HTTP handler refuses
Content-Length outside 0..32 MiB (413) and chunked bodies (411); _refuse reads
up to 1 MiB of a rejected body within 2 s in total before answering, because
unread data made Windows reset the connection (the likely cause of the occasional
test_recording_tools_http failure). server.inspecting(app) counts demo reads
under a lock. Updater._full never runs an installer without a sha256: the
fallback for a blocked GitHub API reads SHA256SUMS.txt from the release (the
workflow now publishes it; releases before v0.27.0 have none, so that case opens
the release page). tasklist/taskkill have 15 s timeouts; an unknown game state
counts as "CS2 still open". Tests: tests/test_input_limits.py.

"Phase 3" (same day, no change to how the app runs): .github/workflows/ci.yml
runs Ruff (rules in pyproject.toml: E9 and F; tests ignore F401/F811 because of
imported fixtures) and the whole suite on windows-latest with Python 3.11 and
3.12 for pushes to main and pull requests. The version is declared only in
povforge/__init__.py (pyproject reads it through tool.setuptools.dynamic).
tests/test_project_config.py guards that, the release-notes heading and the
private zipfile trailer reader that match_archives relies on.

The first push with that workflow showed a real fault on Python 3.11 with an
English Windows: strftime cannot pass "年" through the system code page, so the
intro date fell back to the demo file's date. pipeline.format_date now gives
strftime the directives only (tests/test_faceit.py).

"Phase 4" (same day, no change to what the app does): server.py lost its
settings, library-scan and update code to gui/prefs.py, gui/demos.py and
gui/updater.py (moved verbatim by line; see "Start here" for what is re-exported).
povforge/cut_rules.py is the one place for PACES, the default 5 s / 3 s around a
kill, the 2 s / 5 s / 0.5 s kill-POV ending and the 3-kill highlight rule;
effects, config, reel_events, auto_mm and highlights read them there, and the
page gets them as cut_rules in /api/state (app.js keeps one starting copy, and
tests/test_project_config.py keeps that copy equal). The page's texts moved from
app.js to gui/static/text.js, loaded first by index.html; the frontend tests that
run app.js in Node load both files.

Found while testing Phase 4: on the owner's PC the Edge process that
cdp.Browser starts exited with 0 after 0.1 s and another process wrote
DevToolsActivePort 0.4 s later. Browser treated the early exit as "did not
start" and left the real browser running (about 200 hidden msedge processes after
one test run). Browser now keeps waiting when the exit code is 0, and close()
asks such a browser to quit through DevTools (Browser.close). Tests:
tests/test_browser_startup.py.

"Phase 5": this file's opening, docs/releases/v0.21-v0.26.md, and the audit
report moved to docs/audits/.

A v0.27.0 workflow run was started after Phase 1 and cancelled before it
published anything; the release was made after Phase 5 (docs/releases/v0.27.0/).

## History

Detailed entries stop at v0.20.3 and resume at v0.27.0 above; for v0.21-v0.26
see docs/releases/v0.21-v0.26.md.

v0.20.0 (owner request): record each player with their own look, as the
owner's reference uploader does from prosettings.net. Crosshair from the demo
(crosshair_code); resolution/aspect/viewmodel/bob/HUD from prosettings.net
(pro_settings.py, allow-listed cvars). RecordSettings.looks per steamid →
for_player() in hlae.record; game window may be 4:3 (1440×1080), takes are
stretched/letterboxed in mux_take. Graphics quality, brightness and monitor
colour are deliberately not reproduced. Real-CS2 behaviour unverified.

Owner standing instruction (2026-10-27): after each major change is finished
and tested, push it to main and publish the matching release (version bump,
release notes, Windows workflow manual dispatch with release=vX.Y.Z) without
asking again. Launching CS2/HLAE or touching real game settings stays forbidden.

The owner asks that every POVForge update include matching changes in README.md
and README.zh-CN.md (2026-12-05). Since v0.34.0 these are README.md (Chinese, default),
README.en.md and the two guides in docs/ (2026-12-09).

v0.20.3 (owner request; v0.20.2 was never published, its draft came from a
cancelled run): victim replays are 3 s before the death + 1 s after it
(camera.VICTIM_BEFORE/AFTER). After the death director.js sends no spec
commands; when CS2 moves the camera off the dead victim it ends the take with
why=after_death. hlae writes that END tick to shot-cuts.json and _prepare_shots
drops everything from VICTIM_SWITCH_MARGIN (0.3 s) before it: owner requires
that no other player ever appears after the death. Not yet checked in real CS2.

v0.20.1 (owner request): victim perspective is ONE switch — every kill is
replayed, no per-kill picker (do not reintroduce `camera.selected`). Disconnected
players (NaN team_num) no longer wipe a match's sides; inspection cache v5.
A missing background-music file stops the reel before recording (auto MM drops
the track). See docs/releases/v0.20.1/verification.md.

v0.19.1 (owner request): Auto matchmaking is a sidebar peer of the five modes
(6th .modes tab, own page via app.page='auto'), not a Settings tab. First-use
notes are the very first sidebar entry (app.page='notes'), auto-open until
prefs.notes_seen is acknowledged. Keep both placements.

v0.19.0 (owner request): automatic official-matchmaking recording. The user
downloads in CS2 (Watch → Your Matches), quits CS2, and the app queues a reel of
their own POV; they never open CS2 themselves. auto_mm.Watcher polls the
replays folder (from find_cs2) every 4 s, only for files newer than the moment
the switch was turned on, waits while the user's own cs2.exe or an anti-cheat
client runs (never closes the game), reads via inspect_isolated, picks rounds
like the editor, and calls Queue.add_reel / Queue.add. Account defaults to the
most recent Steam login (loginusers.vdf). State: prefs auto_mm*, app_dir
auto-demos.json. Not yet verified on a real PC with real MM demos.

v0.18.1 (owner-requested UX update, merged as PR #1): by-player folder switch,
known player folders and preflight moved to Settings → Saving & folders
(reverses the v0.15.x choice of keeping them in the recording panel). The
recording panel shows the task's real destination, matching videos_folder:
duel = player A only, several A players = multi-player folder. New installs
default to Videos/职业选手POV; saved prefs unchanged. Sidebar/panel scale via
--side-w/--panel-w at 1440/1800/2300px; toolbar and HUD use --side-w. Library
mode select replaced with counted chips. Published 2026-10-27T14:47:31Z from
e44b30c via workflow 40523052070 (399 passed, 24 skipped); tag pushes from the
session proxy fail, so manual dispatch with release=vX.Y.Z is the working path.
See docs/releases/v0.18.1/verification.md.

Published v0.18.0: main/tag source 1641268b1bbd7987a3b96976208e1c23a5b9b2ba.
Release https://github.com/Chester-chs/CS2-povforge/releases/tag/v0.18.0
is public (2026-10-27T14:03:00Z), with both installer/portable assets uploaded.
Workflow 40516477921: 398 passed, 24 skipped in 108.81s; build, bundled FFmpeg,
smoke, installer, incremental-update, native WebView2 and uninstall checks passed.
Final docs-only release verification may follow that source commit on main.

v0.18.0 adds recording preflight, named recording presets, local diagnostics
and optional completed-video sample checks. Preflight probes configured
output/work/current-player destinations without creating player folders and
checks existing Setup status without launching or restoring anything. It runs
before submission; Job repeats storage checks with saved task options. Less
than 512 MiB blocks startup; under 8 GiB is advisory, not a capacity estimate.
Owned running-game/settings-backup state does not block adding queued work.

Recording profiles store mode/FPS/weapons and recording flags, excluding paths,
player identities, round choices and visual effects. Up to 20 names, same-name
replacement, explicit removal, validation and atomic app preferences. Applying
a profile selects its mode/options without starting a job. Existing FX presets
remain separate. Defaults remain fixed 1080P and the existing FPS menu.

Diagnostic export appears in failed tasks and Settings General. The native
folder picker determines the destination; cancelled selection writes nothing.
Bounded recent errors/logs are conservatively redacted for paths, player
identities, emails, URLs and credentials. Unique exclusive local JSON files;
no automatic upload or new external API.

video_quality.Manager serializes optional checks before the next queued job,
participates in app/update busy state, and reaps only its own decoder processes.
Per-task check_video is persisted. Metadata/audio checks plus up to 45s sampled
black/freeze detection use bounded output/timeouts and a downscaled 5 FPS view.
Possible issues/time links are shown in the library player; manual checks are
library-allowlisted and blocked during active recording. No deletion or Demo
reparse. Atomic bounded quality.json is stat-bound and outside work cleanup.
Thread startup failure does not keep the queue reserved. Checks are sampled and
may flag intentional still shots; never claim whole-video correctness.

Local full regression: 414 passed, 2 fixture failures in 591.88s. After updating
the native fixture's checker-close interface and waiting for completed fake
check submission before clicking findings, the final related target passed 35
in 29.84s, including all new boundary cases. Existing text audit now covers 20
views in four theme paths (80 audits), plus 16 accent cases. Syntax/compilation
and diff checks passed; coverage/Ruff/Pyright are unavailable. No CS2/HLAE launch
or game/Steam setting edit. See docs/releases/v0.18.0/verification.md.

v0.17.0 adds persisted queued tasks, weapon filtering and library playback with
finished-video event jumps. queue.json is bounded and atomically replaced after
flushing; recovered running tasks become queued and the queue starts paused.
Per-task options are captured when queued. Job preparation preserves current
app preferences while using the saved options, including player destinations.
No draft editor autosave or automatic startup recording is added.

ReelItem carries normalized weapon identifiers through GUI, queue, CLI and disk.
Solo windows are merged before filtering, preserving mixed-weapon streaks.
Highlights retain an entire matching round's first-to-last-kill sequence; duel
filtering retains each selected A/B encounter. Frontend windows, estimates,
labels and victim choices agree. Whole-match recording is unchanged.

New jobs save event-index.json with source kill/death metadata. Finished MP4s
get a stat-bound .mp4.povforge.json index outside work files. Plain composition
uses actual piece durations; effects use the render speed map, cards and actual
overlaps. Inline replays are included in output offsets. Old source jobs can
fall back to kill markers; old videos without indexes remain playable.
Library playback uses a same-origin/CSRF-protected POST to create an opaque,
bounded, expiring video handle. GET/Range streams only that registered video;
arbitrary client paths, wrong Host and changed files are rejected. No Demo
parse, mass probe, new dependency or game process is needed to view videos.

Local full regression: 397 passed in 184.92s. Later targeted assertions for
live-preference preservation and filtered replay choices passed 13/13; the
real-player/queue/filter target passed 9/9. Player checks decode synthetic H.264
and wait for seeking to finish; 900px geometry and 1920px light/dark previews
were checked. Existing text audits include the player in light/dark/Auto.
Startup failures now pause remaining queued work so the Resume action stays
available; 51 queue/lifecycle/GUI checks passed in 2.92s after this final fix.
See docs/releases/v0.17.0/verification.md for checkpoints and limits.

v0.16.4 simplifies the by-player switch to one line. Player destination rows are
derived only from the active whole-match player or the reel's selected players
(both sides for duel), never unrelated history or stale selections in the match
library. Existing custom paths and pick/reset actions remain available there.
The sidebar Video library has a collapsible folder list with counts. Folders
come from saved destinations and actual video parent paths, so custom paths and
legacy videos without player metadata work. Path comparisons normalize Windows
case and slash style and require exact parent equality, avoiding prefix matches.
The folder tree stays available with by-player disabled and can show empty saved
destinations. Main Video library opens all videos; refresh retains folder filters.

Default highlight/event padding is 5s before and 3s after (previously 4s/1.5s).
Frontend estimates match. Existing overlap merging, continuous highlight rounds,
round boundaries, duel A/B ordering and explicit highlight pace options remain.
No recording, file movement/deletion, new API, parser or cache changes were added.
Current-task TDD: 6 RED, then 6 GREEN; affected regression: 88 passed in 32.35s.
Full run: 374 passed, two old-timing expectations failed; after updating only
those expectations, both test files plus the new target passed 17 in 23.03s.
Private 1920px light/dark folder-library and compact public-panel previews checked.
See docs/releases/v0.16.4/verification.md for final evidence and limits.

v0.16.3 publishes the v0.16.2 palette below with an isolated browser audit.
v0.16.2 CI 40043670824 stopped before packaging: 347 passed, 22 skipped and one
offline-dialog test failed because the normal successful health poll cleared the
simulated offline flag. After boot, the audit now suspends only /api/state and
/api/job reads in its private browser; view-specific reads still run. All 64 view
audits and 16 accent/theme checks remain enforced. The final affected target
passed 8 tests in 17.13s. No v0.16.2 installer was published. No production CSS,
capture logic or game settings changed during this test isolation fix.

v0.16.2 supersedes the gray text palette below: all interface text is pure black
in light mode and pure white in dark mode, including Auto following the system.
Labels 2/3 alias the primary label; title/body hierarchy uses size, weight and
spacing. Colored icons and decorative surfaces remain. Text-specific accent/error
colors are monochrome too. Disabled/dragged text is not faded; outlines signal
state. Dark accent-filled controls use half-intensity accent backgrounds to keep
white text readable across all eight accents. Decorative outlines retain their
own token so they do not become black/white text borders everywhere.

Real browser audit checks visible text nodes and placeholders across 16 main
views/states in four theme combinations (64 audits), plus primary-button contrast
for all eight accents in light/dark. Relevant browser/appearance target: 8 passed
in 18.62s. One existing video-library test now waits for layout after Alpine shows
the section, rather than assuming cached rows imply the page is already visible.
See docs/releases/v0.16.2/verification.md. No game/capture/backend/cache changes.

v0.16.1 fixes low-contrast gray text reported in the v0.16.0 preflight card.
Secondary/tertiary text uses opaque theme-specific colors instead of 30-62%
opacity, including the system-dark media-query path. Hints are 13px with 1.6
line-height; input/textarea placeholders have explicit readable colors.
Real browser contrast checks cover preflight hints/headings, counts, totals,
weapon summaries and library metadata in light/dark/auto. Minimum measured
ratios: 6.07 light, 7.16 dark; library 7.44/9.18. Four browser regressions passed
in 10.44s, including responsive geometry and existing user flows. Backend and
recording code use v0.16.0 evidence. See docs/releases/v0.16.1/verification.md.

v0.16.0 adds pre-recording main-footage estimates, a persistent finished-video
library, and expandable per-round weapon/event details in all five modes. The
user cancelled the AI editor; it is absent from this branch/release. Earlier AI
work was preserved only in a local archive branch/stash, never pushed.

Inspection keeps the v4 disk key. Normal cache reads remain compatible; the GUI
requests details and upgrades an older entry once to include version-1
recording_details (events, round boundaries, default whole-match durations).
Event counts, merged windows, duel A/B playback and player identities remain
unchanged. Estimates exclude optional effects/replays/intros/outros and are
labelled accordingly. Processing/size estimates require three local samples
with matching mode/FPS and whole-match overlay flags. Profiles are captured
when jobs start; actual time still depends on the PC and reusable recordings.

Completed jobs save best-effort metadata atomically in app_dir/recordings.json,
outside work files and the queue. Library listing scans only configured output
roots and immediate player folders, with bounded entries and no link traversal;
no Demo parsing or mass FFprobe occurs while listing. Changed/missing videos keep
history with invalidated timing samples. Old files appear with unknown metadata.
No video deletion/move command was added. GET /api/library retains the existing
Host boundary; playback uses the existing authenticated open API.

See docs/releases/v0.16.0/verification.md for current-task RED/GREEN evidence.
No CS2 launch or game/Steam settings edits were performed.

v0.15.10 supersedes the earlier victim replay scope for duel mode: hide the entire
Perspective replays section in head-to-head mode. The submitted duel task and
backend ignore saved victim opt-ins; other modes retain their saved choices.
Existing A/B encounter views remain intact. The requested AI style editor is
planning only: no style layout changes or API integration are included here.
Local affected checks: 16 passed in 28.19s and 18 event regressions passed in
9.12s. JS syntax, Python compilation and diff checks passed. No game/settings
side effects. See docs/releases/v0.15.10/verification.md.


v0.15.9 publishes the v0.15.8 UI/replay features below plus a browser startup
race fix. v0.15.8 CI run 40030178920 stopped before packaging: 330 passed,
22 skipped, one PermissionError while Chromium held DevToolsActivePort.
The port reader now retries locks, missing/partial/invalid endpoint data within
the existing startup deadline, reads readiness from one snapshot, and cleans
up on timeout. Regression tests reproduced RED (2 failed), then GREEN (5 passed
including real browser/FACEIT fixture/UI checks in 14.70s). The earlier 350-test
local suite remains valid for unchanged feature code. No game launch/settings
changes. See docs/releases/v0.15.9/verification.md.


v0.15.8 supersedes all earlier ending-only victim replay rules below. The reel
editor now shares the library's wide desktop grid and right-side recording panel.
Style/reference/visual effect controls appear only in Highlights (`kills`). Event
reels discard hidden visual style and pace settings, preserving music/audio and
camera choices. Every reel mode (kill_events, kills_deaths, duel, kills) offers
Victim perspective; whole-match recording does not. It is off by default. Users
may select individual real kills, default to inserting immediately after each
selected kill, or explicitly collect them at the end. Main footage resumes after
inline replays. Selection identities use original Demo path + attacker + tick +
victim; only actual victims from parsed recording metadata can be captured.
Duel A/B encounter ordering is preserved through replay planning. Replay footage
stops before death to avoid switching spectator target; missing captures are
skipped, with main footage retained. No parsing cache version bump is needed.
This update was developed without launching CS2 or modifying game settings.
Final local regression: 350 passed in 160.86s; three additional selection cases
also passed in the 12-test inline target. Python compile, JS syntax, 25 director
assertions, browser mode/payload checks and native maximized preview passed.
See docs/releases/v0.15.8/verification.md for RED/GREEN evidence and boundaries.


v0.15.7 supersedes the app quality choices below: resolution is fixed at 1080P,
with no editable size control. Saved 2K/4K app choices migrate to 1080. FPS is a
24/30/60/120/144/240 menu; other old values fall back to 60. CLI/media helpers
remain compatible with existing advanced configurations.
The sidebar now orders whole match, kill POV, kills/deaths POV, duel, highlights.
Selected rounds show kills/deaths totals. Duel totals are per player and count
only mutual encounters; totals update when rounds/players change and dedupe
repeated selections. First-person/victim replay behavior is unchanged.
Recording options show a root folder picker and per-player destination pickers.
Defaults use the first recorded in-game ID name, reuse that player's folder and
create it when the job config is written. Chosen destinations persist by Steam
identity; cancelling a picker leaves preferences intact. Existing videos are
not moved when choosing a new destination. Legacy folder rename API is retained.
Desktop >=1560px uses a side-by-side match library and recording options; smaller
windows stack them with consistent widths. Native maximized preview checked.
Help text after grouped controls has at least 12px top spacing. Unfilled slider
tracks are white, with the selected accent on the filled track and thumb.
Local regression: 340 passed in 277.80s before final small markup/directory
creation refinements; 31 affected tests passed afterward. Browser geometry and
state tests, JS syntax and 25 director assertions passed. Native fake-API preview
verified single title, mode order, full-screen layout and white slider track.
No CS2 launch or game-settings changes. Release CI verifies final state.

v0.15.6 adds selectable 1080P/1440P/2160P and integer 1-240 FPS through prefs,
job TOML, HLAE commands, plain/effected composition and exports. Only Auto fits
the screen; explicit sizes are preserved. If CS2 supplies smaller frames, the
existing compositor scales them to the selected output size. UI/README explain
that this does not add native detail. No real CS2 recording was performed.
The sidebar brand header is removed; the native caption retains the app name.
Entering a match, continuing to reel editing, switching modes and returning to
the library reset the main scroll container after Alpine updates the view.
Quality changes archive incompatible takes under the job's previous-quality/
folder while retaining analysis. Whole-match reuse checks requested quality.
Default legacy 1080p/60 takes remain compatible. No game settings changed.
ECC TDD checkpoints: 42defe6 (quality/branding RED), f6739f5 (scroll RED),
36d8486 (quality-cache RED). Relevant regression: 116 passed. Full local run:
334 passed, 2 failures in outdated test fixtures; both fixtures corrected and
11 affected tests passed. FFmpeg tests actually probe 1440p/120 and 2160p/120.
Native isolated fake-API window visually checked for a single title, rounded
quality controls and scroll reset. Coverage tooling is not installed. Release
CI runs the complete final suite plus installer and native-host checks.

v0.15.5 replaces the match-header radar thumbnail with the actual map scenery
from the existing MurkyYT/Valve asset source. It is downloaded on demand with an
8-second timeout and 8 MiB cap, atomically cached separately from radar assets.
Missing images stay hidden, and a subsequent supported map restores the image.
Recording minimap behavior is unchanged. No game launch or settings changes.

The v0.15.4 release was blocked by an existing browser-test readiness race after
reload (302 passed, 21 skipped). The test now waits for Alpine binding and fetched
preferences before clicking. v0.15.4 had no published installer.

v0.15.3 was published successfully, including native-host installed-app checks.

v0.15.3 fixes the gray titlebar confirmed in the owner's v0.15.2 screenshot.
Windows now hosts the existing page inside a native WinForms/WebView2 window,
whose caption is painted by Windows and responds to the existing DWM colors.
pywebview 6.2.1 is bundled; an installed stable WebView2 runtime and .NET 4.6.2+
are detected without changing system settings. Missing dependencies retain the
old browser fallback. Native lifetime follows the existing busy-job rules;
an updater shutdown closes the native window as well as the HTTP server.
Real isolated native UI was visually checked in light/dark themes and maximized;
the titlebar matches the page background. Alt+F4 closed the fixture normally.
No real App/game discovery was used for local visual checks. The Windows release
workflow now also requires the installed app to load its native WebView2 window.
An independent review found async WebView2 initialization could leave a blank
window. A 30-second load timeout now closes it and requests browser fallback;
intentional closure does not trigger fallback. Regression was red then green.
Local full regression: 312 passed before the three final integration/failure
cases were added; final affected-area run: 62 passed including those cases.
Local PyInstaller build, JS syntax, whitespace checks and 25 director assertions
passed. The release workflow runs the complete final suite again.

Local changes after v0.15.1: the main area now contains the searchable
Demo library. Its title follows the chosen recording mode. The sidebar has
five equal entries in the owner's exact order: Demo整场录制, Demo击杀视角,
Demo击杀和死亡视角, 高光集锦, 双人对位数据; event modes are no longer nested in the highlights selector. Upload
Demo opens the local file picker. First-use setup recommends one dedicated
Demo folder without moving or deleting files. Setup appears
on first use or when preparation needs attention and remains reachable in
Settings. Match details and reels can return to the workspace without losing
reel sources. Existing v4 inspection caches remain compatible; concurrent
inspection requests share a parse, cache writes are atomic, and the library
shows saved-analysis status. These UI/cache changes are included in v0.15.2.
Browser verification uses a fake API and a private headless browser, never
the real app/game configuration.

Settings now occupies the main area with appearance, general/storage and
about/update tabs. Recording size/fps and player-folder controls moved to the
main recording panel. Font presets and popup radius are validated and persisted.
The window-theme API uses the existing write authentication and only targets
one live explicitly owned window. Native Chromium caption appearance remains
visually unverified; DWM acceptance alone is not proof of browser rendering.
Work cleanup preserves GUI demo-info summaries but removes detailed recording
plans and raw takes. An isolated 142.8 MB Dust2 benchmark took 9.357 seconds to
prepare a plan and 0.0248 seconds to reuse it, excluding game recording. Evidence:
`.test-tmp/cache-benchmark-20261023/result.json`. Never treat this as a guarantee.

v0.15.2 pre-release verification: 306 local tests passed in 253.15 seconds,
25 director simulation assertions passed, JavaScript syntax and staged diff
whitespace checks passed. Native titlebar screenshots remain pending the
owner's post-install feedback; publication is explicitly authorized meanwhile.

The owner cancelled camera imitation and third-person recording. Highlight
reels always use the selected player's first-person view. Keep the separate
optional victim replay switch, off by default: record all main highlights,
then append victims' first-person views in the main reel's kill order. Never
interleave these replays. Style imports and preset changes preserve this choice.

Reference-video editing styles (pace, transitions, grading, effects and titles)
remain supported. Legacy follow/orbit/wide preferences are ignored. Custom
camera math, camera-style detection and map collision extraction were removed.

## Project and recording flow

Repository: https://github.com/Chester-chs/CS2-povforge

Python application with an Alpine.js UI. `pipeline.py` parses the demo, records
and publishes whole-match POVs. `reel.py` selects kill moments, records any
requested victim clips in one additional session per demo, then composes the
main moments followed by replays. `camera.py` now only normalizes legacy
preferences, plans real victim events and renders ending replays.

`hlae.py` validates all extra clips as first-person and caches them using source,
settings and director signatures. `director.js` seeks and locks the requested
player in native first person; it rejects third-person requests and stops if
the target changes during recording. Missing target information must never
silently substitute another player's view.

`effects.py` keeps kill effects on the main highlights. `style.py` handles
reference editing styles. `gui/static/app.js` owns the independent victim
checkbox and migrates saved camera preferences.

## Settings safety

Do not change the owner's persistent CS2 settings. Preserve `settings_guard`
backup/restoration, including startup failure, cancellation, temporary CFGs and
owner-process locking. Restoration must finish after CS2 exits before reporting
successful recording. Do not launch CS2 just to run the automated tests.

## Verification and historical sample

Run `python -m pytest -q` and `node tests/director_sim.js`. FFmpeg integration
tests check actual frame colours, ordering and audio timing. Recording tests
use a fake external game and real isolated settings files.

Earlier on 2026-10-20, real Dust2 round 21 recordings covered first-person-only
and first-person-plus-victims output. All 52 audited CS2 settings files matched
their pre-test bytes. Local evidence remains under
`packaging/dist/camera-real-test-final/` (ignored by Git). These tests preceded
the final removal of third-person code; the simplification was tested without
relaunching CS2. Old camera-test ZIPs are historical and are not this source
revision's build.

Version is 0.15.7. A source push does not publish an installer. The Windows
workflow builds releases on version tags or manual dispatch. After reviewing
the 2026-10-23 fixes, the owner explicitly authorized committing, pushing to
GitHub and publishing updated installers. The prohibition on launching CS2/HLAE
or accessing the owner's real game settings remains in force. The owner explicitly
requested publishing v0.15.2 before native titlebar screenshot verification;
they will install the release and supply screenshots afterward. Computer Use
could not determine the app-window browser URL and stopped that visual check.

## 2026-10-22 feature update

- All new output is capped at 1920x1080 and 60 fps. Legacy high-resolution
  preferences migrate; cached oversized clips/parts are normalized. No extra
  4K upload copy is produced.
- New content modes: deaths only, kills plus deaths, and opposing-player
  duels. Solo events always use the selected player's first person in round
  order. Duels include mutual kills only, each encounter A then B, with a swap
  control. Duel mode does not append a third victim replay. `reel_events.py`
  validates selections before recording and keeps actual kill anchors separate
  from deaths. Exit events belong to the round just played.
- Reference import now previews the source, accepts a selected time range and
  effect description, displays a supported partial proposal, then requires an
  explicit Apply. Common editing effects are template approximations. The
  supplied Bilibili example could not be downloaded in this environment;
  object-tracked knife rings are unsupported, not silently approximated by a
  full-screen filter.
- Optional music synchronization selects a continuous excerpt from the full
  song using onset strength, energy and the final Demo kill timeline. It does
  not identify a semantic chorus or guarantee every kill lands on a beat.
- Automated verification: 255 tests passed; browser UI and real Demo event
  parsing were checked; FFmpeg tests verify actual output/order. New event
  modes have not been recorded in live CS2. No persistent CS2 settings were
  changed during this update.

## 2026-10-23 review fixes and v0.15.1 release

The implementation fixed the five read-only review findings, added regression
tests and rewrote both READMEs for first-time users. The owner subsequently
authorized commit, push and installer publication. Do not launch CS2/HLAE or
touch the owner's real game settings during release work.
Recording and settings tests use a fake external game and isolated temporary
files only. The owner paused for shutdown, then explicitly resumed this task.

- GUI manual settings restoration shares the recording-start lock and rejects
  recording, cancellation, a live child or an open CS2 process.
- Ordinary raw takes require completed console markers and readable media of
  sufficient duration before reuse. Invalid material no longer poisons retries;
  output permission failures preserve the raw recording.
- Final event modes are `kill_events` (kills only), `kills_deaths` and `duel`.
  Deaths-only has been removed. Legacy `kills` still means selected-round
  highlights, and whole-match POV remains. Solo event windows are merged and
  chronological. Posthumous kills are excluded before recording because the
  attacker no longer has a living POV. Preview counts use the same filter.
  Victim appendices remain available for traditional highlights; event reels
  keep their own POV and duels already contain both views.
- Thumbnail paths resolve within the output directory, including junctions.
  GET/POST validate the bound listener's Host; POST additionally checks Origin
  and a per-server token. The frontend authenticates writes and pagehide.
- English and Chinese READMEs explain downloads, first use, mode choices and
  troubleshooting. Output playback duration is distinct from recording and
  encoding time; the fixed 28-to-16 minute claim was removed.

Final full regression: 284 passed in 115.08 seconds, plus 25 director
simulation assertions, JS syntax and diff whitespace checks. Independent review
identified two follow-ups, now fixed and rechecked: mux errors must preserve
validated raw footage, and inspection cache version 4 must replace stale event
counts. No outstanding actionable findings. Details are recorded in the
implementation plan. These results are automated checks, not a live CS2 test.
