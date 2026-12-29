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
  &nbsp; · &nbsp; <a href="docs/privacy.md">Privacy</a>
  &nbsp; · &nbsp; <a href="https://github.com/Chester-chs/CS2-povforge/releases">Releases</a>
  &nbsp; · &nbsp; <a href="README.md">简体中文</a>
</p>

**POVForge** turns CS2 demos into first-person videos. Pick a match, a player and the rounds you want. POVForge plays the demo in CS2, records the player's perspective, cuts the footage and exports an MP4.

> **v1.4.2** fixes duplicate footage when adding rounds to an existing recording. Recording and update installation now take turns. [Full release notes](packaging/RELEASE_NOTES.md)

<details>
<summary>What else changed in this release?</summary>

- **Recording queue.** Add tasks while paused, then choose **Resume queue** to start. When the app reopens, one damaged task no longer blocks recovery of the others.
- **Commentary and captions.** Adjusting clip boundaries now preserves more manual edits in overlapping sections. Audio playback and preview follow the selected clip when switching quickly.
- **Utility lessons.** Repeated throws by one player produce fewer duplicate shots. If the aim point cannot be confirmed, the video keeps playing without a zoom hold.
- **Video exports.** When two tasks export to the same name, the later export cannot overwrite the first.
- **AI assistant.** If a queued task changes after confirmation, the assistant stops the action to avoid recording or cancelling the wrong task.

</details>

## Recording modes

| What do you want to watch? | Start here |
| --- | --- |
| One player across a full match or just a few rounds | [Whole matches and selected rounds](#whole-matches-and-selected-rounds) |
| Only the AWP kills, or the player's deaths as well | [Kills and deaths](#kills-and-deaths) |
| The best multi-kills and clutches from several matches | [Highlight reels](#highlight-reels) |
| Two opponents facing off, or two teammates winning a clutch | [Duels and clutch teamwork](#duels-and-clutch-teamwork) |
| A player's POV with the original broadcast commentary and editable captions | [Commentary and subtitles](#commentary-and-subtitles) |
| A single lineup or a whole team's coordinated push | [Match utility and team executes](#match-utility-and-team-executes) |

<p align="center">
  <a href="docs/images/library.png"><img src="docs/images/library.png" width="49%" alt="Match library"></a>
  <a href="docs/images/reel-en.webp"><img src="docs/images/reel-en.webp" width="49%" alt="Filtering individual AWP kills in the highlights editor"></a>
</p>

## Quick start

You need **Windows 10 or 11**, Steam and Counter-Strike 2. FFmpeg is included. The app offers to download HLAE on first launch.

1. **Install and import.** Run the [installer](https://github.com/Chester-chs/CS2-povforge/releases/latest/download/PovForge-Setup.exe) or extract the [portable ZIP](https://github.com/Chester-chs/CS2-povforge/releases/latest/download/PovForge-windows.zip) and open `PovForge.exe`. Choose folders for demos and videos. POVForge unpacks RAR and ZIP match archives.
2. **Pick a view.** Choose a mode in the sidebar, then a match and a player. Use a 10-second sample in a standard recording mode to check the crosshair, framing and display options.
3. **Record.** Keep Steam running and close CS2 and any FACEIT, 5E or Perfect World anti-cheat client. Start recording or add the task to the queue. The default destination is `Videos/职业选手POV`, organized by player.

> POVForge plays the demo in CS2 with `-insecure`. Stay off online servers and avoid playing other games during capture. The app restores your CS2 settings after recording. If a session is interrupted, use the restore button in Settings.

## Whole matches and selected rounds

**Whole match** follows one player through every round, including buy time, pauses and the in-game view after death. The camera returns to the player when they respawn. Queue several matches to get one video per match.

**Skip waiting** cuts most of the downtime. Select a few rounds to review a specific play, or turn on [automatic matchmaking recording](docs/guide.en.md#automatic-matchmaking-recording) for your own matches.

## Kills and deaths

The kill POV follows the action from the first to the last kill in a round. Choose kills and deaths to keep the player's own deaths too.

**Filter individual kills.** If a round has three AWP kills and two AK-47 kills, selecting AWP keeps just the three sniper kills. Consecutive kills stay together where possible. Interleaved kills with other weapons are cut out. Select multiple weapons or grenades and combine them with filters such as smoke kills or no-scopes.

<p align="center">
  <a href="docs/images/weapons-en.webp"><img src="docs/images/weapons-en.webp" width="100%" alt="Selecting AWP to keep only matching kills"></a>
</p>

## Highlight reels

Pick up to **20 matches**. POVForge selects rounds with three or more kills and clutches the player won. Add a favorite double kill manually and drag it to the end of the reel.

When the gap between two kills exceeds ten seconds, the optional skip keeps three seconds after the first kill and five seconds before the next. Both kill modes have this option too.

## Duels and clutch teamwork

- **Duels** gather the encounters between two opponents. Pick both AWPers to see how they challenged each other throughout a match.
- **Clutch teamwork** combines selected clutches across matches. In a two-player clutch, a teammate's kill is replayed from their POV before returning to the main player. You can choose both players manually.

## Commentary and subtitles

Add a local recording or a public Bilibili link for the same match. POVForge matches the broadcast to the game clock and kills, isolates the commentator's voice locally and mixes it with the game audio from the player's POV.

**Keep the post-round reaction.** Rounds 8, 9 and 10 form one continuous clip. Rounds 1, 5 and 7 form three clips. If the commentator finishes a thought in the next round, listen first and extend the end time. The picture follows the audio. [See timing examples](docs/guide.en.md#match-commentary)

**Review captions before recording.** Listen line by line, fix names and terminology, adjust timing and choose a font, size and color. Drafts save automatically. The queue uses your confirmed captions. Turn review off to use automatic captions directly. [See the walkthrough](docs/guide.en.md#check-captions-before-recording)

## Keyboard and mouse overlay

Show inputs in full matches, kill videos and highlight reels. The default labels are W, A, S, D, Space, Ctrl and Shift. Remap them to match your setup. The left and right mouse buttons light up independently or together based on primary and secondary attack actions in the demo. The overlay sits above the money display in the lower left.

<p align="center"><a href="docs/images/controls-en.webp"><img src="docs/images/controls-en.webp" width="100%" alt="Confirm seven key labels, check the mouse overlay and enable caption review"></a></p>

## Match utility and team executes

**Match utility.** Select NiKo in round 21 and choose just the Arch smoke. You can also combine a player's smokes, flashes, fire grenades and HE grenades from a round or a full match. Once the aim settles, a 2.5× close-up holds for three seconds alongside the grenade name, technique and inputs. [Choose individual throws](docs/guide.en.md#match-utility)

**Team executes.** In round 6 on Mirage, four FURIA players throw eight grenades into A. Select by player or grenade, compare release times and pick the entry fragger.

| Video order | What you see |
| --- | --- |
| Guide first | Study each lineup full-screen, watch the synchronized split screen, then follow the entry. |
| Action first | See the push and entry first, then revisit each lineup. |
| Quick cut | Watch just the split screen and entry. This play takes about 21 seconds. |

Guide first and Action first support **Landing shots**. When footage is missing, POVForge runs an extra offline CS2 replay to capture the smoke, fire or detonation. [See the guide](docs/guide.en.md#team-executes)

<p align="center">
  <a href="docs/images/utility-en.webp"><img src="docs/images/utility-en.webp" width="49%" alt="Match utility · Select individual throws from NiKo’s round 21"></a>
  <a href="docs/images/execute-en.webp"><img src="docs/images/execute-en.webp" width="49%" alt="Team executes · Choose a video order and compare eight throws on the Mirage timeline"></a>
</p>

## More options

<details>
<summary><strong>Player settings and editing</strong></summary>

- **Match the setup.** Record at your own CS2 resolution or use a pro's published crosshair and viewmodel. Choose stretched 4:3 or black bars. Unlisted players keep their demo settings. Choose **Search by nickname** to request a lookup.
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

Enable matchmaking autopilot, download a replay in CS2 and quit the game to start recording. A real capture takes time, so try one or two rounds first. The app reads local Steam sign-in history only while this option is on. Turning it off clears the cached list and account selection.

</details>

<details>
<summary><strong>System tray, startup and updates</strong></summary>

Closing the window normally hides it in the system tray. Recordings keep running. Double-click the orange icon or reopen the app to restore the window. Right-click the icon to check progress, open the output folder or quit when idle. You can turn off **Close to the system tray** in Settings. Browser mode and systems without a tray retain their usual close behavior.

Click or press Esc to skip the startup animation. Reduced motion and tray restores skip it automatically. The app checks for updates. Since version 1.0.2, upgrading refreshes the icons of standard installer shortcuts and keeps custom icons and launch arguments.

When upgrading from 1.4.0 or earlier, run the full installer once to replace the old uninstall log. Extract portable builds to a new folder.

</details>

<details>
<summary><strong>AI assistants, network access and diagnostics</strong></summary>

Find demos and highlights, then queue recordings in the built-in chat. Choose DeepSeek, Qwen, Kimi, Zhipu GLM, Doubao, MiniMax, SiliconFlow, OpenAI, Gemini, Claude, OpenRouter or local Ollama. The app encrypts API keys locally and asks before starting a recording in chat. MCP support for Claude Code, Codex, Cursor and Cherry Studio is off by default.

When upgrading from 1.4.0 or earlier, verify the provider and full address before saving your API key again. Questions and tool results sent to that address can include paths, player names, Steam IDs and log excerpts. A local gateway may forward requests to the cloud.

Voice isolation and caption recognition run locally. The built-in assistant recognizes lyrics locally by default. Online searches and translation are optional. Update checks, tool and model downloads, broadcast links and public player profiles use the network. Diagnostics stay local until you share them. See the [privacy notice](docs/privacy.md).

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
