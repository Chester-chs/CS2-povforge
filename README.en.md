[简体中文](README.md) | English

# CS2 POVForge

Turn CS2 demos into a player's first-person videos: full-match POVs, kill reels, clutches and duels. PovForge opens CS2 to play the demo, records, edits and exports an MP4 on its own.

![The match list](docs/images/library.png)

## Download

**[Download the installer, PovForge-Setup.exe](https://github.com/Chester-chs/CS2-povforge/releases/latest/download/PovForge-Setup.exe)** (Windows 10/11)

Prefer not to install? Use the [portable zip](https://github.com/Chester-chs/CS2-povforge/releases/latest/download/PovForge-windows.zip): extract all of it and run `PovForge.exe`. The app checks for updates by itself.

You need Steam and Counter-Strike 2. FFmpeg, which encodes the video, is built in; HLAE, which drives CS2, is one click away the first time you open the app.

POVForge briefly shows its icon and name at startup. Click or press Esc to skip. The animation is skipped when reduced motion is enabled or when restoring the window from the system tray.

For **Perfect World and 5E**, choose **Add demo files** and select the ZIP or the extracted `.dem`. Keep the original 5E filename because some demos can only be identified by their match ID. POVForge disables TrueView prediction when recording recognized matches to reduce camera jumps. Close the platform and its anti-cheat client before recording and keep Steam running.

## Windows system tray

Click **×** to hide the window in the system tray by default. Active recordings and automatic matchmaking capture, if enabled, keep running. Minimize keeps the window on the taskbar.

- Double-click the orange icon near the clock or launch POVForge again to restore the same window. Check the hidden icons under **∧** if needed.
- Right-click to check the recording status, open the video folder or exit after the current task finishes.
- To exit with **×**, turn off **Close to the system tray** in general settings. The browser fallback and windows without a working tray keep their previous close behavior.

When upgrading from an older version, 1.0.2 updates the icon path for standard installer shortcuts and preserves custom icons and launch arguments.

## What it does

- **Whole match** records continuously from the first competitive round to the end, including buy time, pauses, kills and deaths. After death the native replay continues until the player returns. Queue several matches for one video each.
- **Skip waiting** keeps the previous round-by-round cut. You can also select individual rounds. Saved tasks retain their original behavior.
- **Kills / kills and deaths** play each round uncut by default. The first runs from the round's first kill to its last, and the second includes the player's death as well.
- **Sidebar order** can be changed by dragging a mode handle or pressing Alt + Up / Down with the mode button focused. The order also applies to library filters, survives a restart and can be reset at the bottom of the sidebar.
- **Highlight reels** automatically select rounds with three or more kills or a won clutch across up to 20 matches. Add, remove and reorder rounds. By default every selected round, including a manually added double kill, plays continuously from first to last kill, with at least 10 seconds of lead-in when available.
- **Skip 10 s without a kill** (optional, off by default): in Kills, Kills and deaths and Highlight reels, when two kills in a round are more than 10 seconds apart, the waiting and angle-holding between them is left out, except 3 seconds after the first and 5 seconds before the second.
- **Weapon and kill-type filters**: only AK kills, say, or only kills through smoke, no-scopes, wallbangs, while flashed, in the air or from long range.
- **Clutches and duels**: two teammates closing out a round together, or every fight between two opponents.
- **The player's own look**: everyone is recorded with their own crosshair and viewmodel, you at your CS2 resolution and pros with their published settings; your CS2 settings come back afterwards. If you play 4:3 on a 16:9 screen, your video is pulled wide to fill the picture, as you see it when you play stretched; if your own screen shows black bars, choose “Black bars”.
- **Music**: music synced to the kills, the best fit from your own tracks, free music for commercial use found online, and lyrics on screen; when no lyrics can be found online, an AI on your PC listens to the song and writes them down.
- **Matchmaking autopilot**: download a matchmaking replay in CS2, quit the game, and your video gets recorded.
- **Video library**: every video in one place, playable by round and kill, to edit again or give an intro and music.
- **Old demos converted**: demos today's CS2 can no longer play (recorded with CS2 1.39.4.8 to 1.41.4.1, such as 2024 tournament demos) are converted into a compatible copy with one click and then recorded; the original stays as it was.
- **AI assistant (ask inside the app)**: pick a model provider in Settings (DeepSeek, Qwen, Kimi, Zhipu GLM, Doubao, MiniMax, SiliconFlow, OpenAI, Gemini, Claude, OpenRouter or a local Ollama), save its API key, and chat inside PovForge to find demos and highlights and queue work. The key is stored encrypted on your PC; recording never starts without your click.
- **AI assistants (MCP)**: in Claude Code, Codex, Cursor, Cherry Studio and other clients, ask DeepSeek, Qwen, Gemini, GPT, Claude or another model to find demos and highlights, queue work and start recording. Off until you turn it on in Settings.

![Setting up a reel](docs/images/reel.png)

## Your first video in three steps

1. Open the app and choose your demo folder and where videos go. RAR and ZIP match archives in the folder are extracted for you.
2. Pick a mode on the left, then a match and a player in the match list. **Try a 10s sample** shows a sample first.
3. Press **Make the reel** (or **Add to queue**). CS2 opens, records and closes by itself; don't play games on the PC meanwhile.

Videos go to `Videos/职业选手POV` by default, in a folder per player; change it under **Settings › Saving & folders**.

In **Settings → Appearance**, choose a theme, accent color, font, glass transparency and dialog corner radius. Primary buttons, switches and segmented controls show a liquid glass effect as you use them. They revert to their standard appearance if your PC uses software rendering or the interface keeps stuttering. The recording toolbar leaves room for the scrollbar. The effect stays in the app and never appears in exported MP4s.

![Appearance settings](docs/images/settings.png)

## Good to know

- Before recording, quit CS2 and anti-cheat clients such as FACEIT, 5E or Perfect World, and keep Steam running. CS2 starts with `-insecure` to play the demo only; don't join online servers with it.
- PovForge changes CS2 settings while it records and puts them back afterwards; if a recording is cut short, one click in the app restores them.
- It goes online only when needed: update checks, the recording tools, players' settings, the music and lyrics searches you start, and the one-time download of the lyric recogniser (recognition itself runs on your PC).
- Video length is not waiting time: CS2 really plays and records the demo, so try a round or two first to see how fast your PC is.
- If something goes wrong, export a diagnostics report in Settings. Paths and player identities are hidden, and nothing is uploaded.

The details are in the **[user guide](docs/guide.en.md)**.

## Source and command line

```powershell
python -m pip install git+https://github.com/Chester-chs/CS2-povforge
povforge gui
```

The command line and how to contribute are the last two sections of the user guide.

## Credits and license

Special thanks to **1amXuanZi** for suggesting improvements to POVForge and testing new builds to catch issues before release.

Built on [demoparser2](https://github.com/LaihoE/demoparser), [HLAE](https://github.com/advancedfx/advancedfx), FFmpeg and [cs2-map-icons](https://github.com/MurkyYT/cs2-map-icons); see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). An independent project, not affiliated with Valve, FACEIT or HLTV. [MIT license](LICENSE).
