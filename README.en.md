<p align="center">
  <img src="docs/images/hero-en.webp" width="100%" alt="POVForge · Turn CS2 demos into player POV videos">
</p>

<p align="center">
  <a href="https://github.com/Chester-chs/CS2-povforge/releases/latest/download/PovForge-Setup.exe"><img src="docs/images/win-en.png" height="42" alt="Download the Windows installer"></a>
  &nbsp;
  <a href="https://github.com/Chester-chs/CS2-povforge/releases/latest/download/PovForge-windows.zip"><img src="docs/images/zip-en.png" height="42" alt="Portable ZIP"></a>
</p>

<p align="center">
  <a href="#quick-start">Quick start</a>
  &nbsp; · &nbsp; <a href="#recording-modes">Recording modes</a>
  &nbsp; · &nbsp; <a href="docs/guide.en.md">User guide</a>
  &nbsp; · &nbsp; <a href="https://github.com/Chester-chs/CS2-povforge/releases">Releases</a>
  &nbsp; · &nbsp; <a href="README.md">简体中文</a>
</p>

Choose the player and rounds. **POVForge** plays the demo in CS2, records the first-person view and exports an MP4. Follow one player for an entire match, or combine highlights from up to 20 matches.

## Match utility and team executes

**Study a single smoke.** Open **Match utility**, choose NiKo and round 21, then click **Only this throw** next to the Arch smoke. You can also select the round or match to watch the throws in order. Once the aim is confirmed, the crosshair area is magnified 2.5× for three seconds.

**See how the team takes A.** In FURIA’s round 6 on Mirage, four players throw eight grenades. **Quick cut** shows the team timing and molodoy’s entry in about 21 seconds. To study the lineups, choose **Action first** or **Guide first**. Select or rename throws, then turn on **Landing shots** for a separate recording of each effect. [See the guide](docs/guide.en.md#team-executes)

<p align="center">
  <a href="docs/images/utility-en.webp"><img src="docs/images/utility-en.webp" width="49%" alt="Match utility · Select individual throws from NiKo’s round 21"></a>
  <a href="docs/images/execute-en.webp"><img src="docs/images/execute-en.webp" width="49%" alt="Team executes · Choose a video order and compare eight throws on the Mirage timeline"></a>
</p>

## Keys, commentary and captions

**Follow the inputs.** Turn on the key overlay for full matches, kill POVs or highlights. The default labels are W, A, S, D, Space, Ctrl and Shift (walk). You can change them under **Edit keys**. The mouse appears next to the keys above the money counter. Its buttons light up separately or together for the primary and secondary attacks recorded in the demo.

**Hear the original call.** Open **Commentary & subtitles** in the sidebar, select one demo and add the same match's recording or a public Bilibili link. POVForge uses the clock and kill feed to match the commentary to the player's view. It isolates the voice locally and mixes it with the game's audio.

**Choose the clip.** Consecutive rounds play in full, with no cuts between them. You can also listen to the broadcast and mark a start and end across rounds. [See timing examples](docs/guide.en.md#match-commentary)

**Review captions.** Caption review is on by default. Listen to each line, correct names and terms and adjust the timing, font, size and colour. Edits save automatically. Each queued video uses the copy you confirmed. Turn off review to use automatic captions. [See the walkthrough](docs/guide.en.md#check-captions-before-recording)

<p align="center"><a href="docs/images/controls-en.webp"><img src="docs/images/controls-en.webp" width="100%" alt="Confirm seven key labels, check the mouse overlay and enable caption review"></a></p>

## Quick start

You need **Windows 10 or 11**, Steam and Counter-Strike 2. FFmpeg is included. The app offers to download HLAE on first launch.

1. **Install and import.** Run the [installer](https://github.com/Chester-chs/CS2-povforge/releases/latest/download/PovForge-Setup.exe) or extract the [portable ZIP](https://github.com/Chester-chs/CS2-povforge/releases/latest/download/PovForge-windows.zip) and open `PovForge.exe`. Choose folders for demos and videos. POVForge unpacks RAR and ZIP match archives.
2. **Pick a view.** Choose a mode in the sidebar, then a match and a player. Use a 10-second sample in a standard recording mode to check the crosshair, framing and display options.
3. **Record.** Keep Steam running and close CS2 and any FACEIT, 5E or Perfect World anti-cheat client. Start recording or add the task to the queue. The default destination is `Videos/职业选手POV`, organized by player.

> POVForge plays the demo in CS2 with `-insecure`. Stay off online servers and avoid playing other games during capture. The app restores your CS2 settings after recording. If a session is interrupted, use the restore button in Settings.

## Recording modes

| What to watch | What the video keeps |
| --- | --- |
| Full match | Every round, buy time, timeout and death. The native view continues until the player respawns. Queue multiple matches for one file per match. |
| Skip waiting | Shorter rounds with less downtime. Pick individual rounds when you only want part of the match. |
| Kills · Kills and deaths | By default, watch the first kill through the last in each round. Select weapons to keep individual kills and optionally include the player's own death. |
| Highlight reel | Rounds with three or more kills or a won clutch. Add a double kill by hand, drop a round or drag it into a new position. |
| Commentary & subtitles | Rounds 8, 9 and 10 form one continuous clip. Rounds 1, 5 and 7 form three. Use broadcast times to include post-round commentary. |
| Duels · Clutches | Follow two opponents through their encounters or watch teammates finish a round together. |
| Match utility | Select one smoke, flash, fire grenade or HE, or combine a player’s throws from a round or match into one video. |
| Team executes | Pick players and throws, compare releases on the timeline, optionally record landing shots and choose the entry player. |

<p align="center">
  <a href="docs/images/library.png"><img src="docs/images/library.png" width="49%" alt="Match library"></a>
  <a href="docs/images/reel-en.webp"><img src="docs/images/reel-en.webp" width="49%" alt="Filtering individual AWP kills in the highlights editor"></a>
</p>

## More options

<details>
<summary><strong>Filters, player settings and editing</strong></summary>

- **Filter individual kills.** Select AWP to keep just the three AWP kills from a round with three AWP and two AK kills. Consecutive hits stay together. Intervening kills with other weapons are cut out. Choose several weapons or utility types, or narrow the selection to smoke kills, no-scopes and other kill types.

  <a href="docs/images/weapons-en.webp"><img src="docs/images/weapons-en.webp" width="100%" alt="Selecting AWP to keep only matching kills"></a>

- **Cut the wait.** The kill modes and highlight reels can skip gaps over ten seconds. Keep three seconds after the earlier kill and five before the next.
- **Match the setup.** Record at your own CS2 resolution or use a pro's published crosshair and viewmodel. Choose stretched 4:3 or black bars.
- **Finish the edit.** Jump to a round or kill in the library, trim a cut or change the intro. For reels without commentary, sync kills to music, search for tracks cleared for commercial use or add lyrics.

</details>

<details>
<summary><strong>Make it yours</strong></summary>

Drag sidebar modes or use Alt + ↑ / ↓ to reorder them. The library follows the same order. Adjust the theme, accent, font, glass transparency and corner radius under **Settings → Appearance**. The visual effects stay in the app.

<p align="center"><a href="docs/images/settings.png"><img src="docs/images/settings.png" width="100%" alt="Appearance and recording settings in POVForge"></a></p>

</details>

<details>
<summary><strong>Demo compatibility and automatic recording</strong></summary>

For Perfect World and 5E, import a ZIP or a `.dem` file. Keep the original 5E filename so the match ID is available. For recognized recordings, POVForge disables TrueView prediction to reduce camera jumps. Older demos from CS2 1.39.4.8 to 1.41.4.1 can be converted to a compatible copy while keeping the original.

Enable matchmaking autopilot, download a replay in CS2 and quit the game to start recording. A real capture takes time, so try one or two rounds first.

</details>

<details>
<summary><strong>System tray, startup and updates</strong></summary>

Closing the window normally hides it in the system tray. Recordings keep running. Double-click the orange icon or reopen the app to restore the window. Right-click the icon to check progress, open the output folder or quit when idle. You can turn off **Close to the system tray** in Settings. Browser mode and systems without a tray retain their usual close behavior.

Click or press Esc to skip the startup animation. Reduced motion and tray restores skip it automatically. The app checks for updates. Since version 1.0.2, upgrading refreshes the icons of standard installer shortcuts and keeps custom icons and launch arguments.

</details>

<details>
<summary><strong>AI assistants, network access and diagnostics</strong></summary>

Find demos and highlights, then queue recordings in the built-in chat. Choose DeepSeek, Qwen, Kimi, Zhipu GLM, Doubao, MiniMax, SiliconFlow, OpenAI, Gemini, Claude, OpenRouter or local Ollama. The app encrypts API keys locally and asks before starting a recording in chat. MCP support for Claude Code, Codex, Cursor and Cherry Studio is off by default.

Online features include update checks, recording tools, player settings, optional music and lyric searches, reading broadcast links and the first model downloads. Voice isolation and caption recognition run locally. Cloud chat sends requests to the selected provider. Export a diagnostics report from Settings to hide local paths and player identities. Nothing is uploaded automatically by the report tool.

</details>

## Source and command line

```powershell
python -m pip install git+https://github.com/Chester-chs/CS2-povforge
povforge gui
```

See the last two sections of the [user guide](docs/guide.en.md) for CLI examples and contribution instructions.

## Credits and license

Special thanks to **1amXuanZi** for suggesting improvements to POVForge and testing new builds to catch issues before release.

Built on [demoparser2](https://github.com/LaihoE/demoparser), [HLAE](https://github.com/advancedfx/advancedfx), FFmpeg and [cs2-map-icons](https://github.com/MurkyYT/cs2-map-icons). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). An independent project, not affiliated with Valve, FACEIT or HLTV. [MIT license](LICENSE).
