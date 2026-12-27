English | [简体中文](guide.zh-CN.md) · [Back to the overview](../README.en.md)

# CS2 POVForge

Turn a Counter-Strike 2 demo into a chosen player's first-person video, a highlight reel, or a sequence of kills and deaths. POVForge runs on Windows, plays the demo through CS2, records the selected moments and exports an MP4. You do not need to record your screen manually.

## Download

**[Download the Windows installer — PovForge-Setup.exe](https://github.com/Chester-chs/CS2-povforge/releases/latest/download/PovForge-Setup.exe)**

Run the installer, then click the red-orange **P** on the desktop or Start menu to open **PovForge**. The same icon identifies its window on the taskbar. It installs for the current Windows user. You do not need to install Python separately.

For a portable copy, download **[PovForge-windows.zip](https://github.com/Chester-chs/CS2-povforge/releases/latest/download/PovForge-windows.zip)**, extract the entire archive and open `PovForge.exe` inside the extracted folder. Do not run it from inside the ZIP.

[Releases](https://github.com/Chester-chs/CS2-povforge/releases/latest) contains release notes and all downloads. This guide describes the current source; the published installer may not yet contain unreleased changes.

## Before your first recording

- Use Windows 10/11 with Steam and Counter-Strike 2 installed.
- Have a CS2 demo ready (`.dem`, `.dem.zst`, `.dem.gz` or `.dem.bz2`). The match library also extracts `.dem` files from RAR and ZIP tournament archives.
- Keep enough disk space for both the finished video and temporary recordings.
- Keep Steam running; close CS2 and anti-cheat clients such as FACEIT before recording.

FFmpeg, the video encoder, is included in the Windows app. On first launch, click **Download the recording add-on** to download HLAE from its official GitHub release. HLAE controls CS2's demo playback and is downloaded separately so it can be updated when CS2 changes.

Recording starts CS2 through HLAE with `-insecure`. Use this session only for demos; do not join online servers. The app closes its recording session when finished. Afterwards, you can start CS2 normally from Steam.

## Make your first video

1. **Set up once, then open a demo.** Confirm your demo and output folders on first launch. Once configured and ready, the app opens the **Whole match** page directly. Search its match list or click **Add demo files** to choose local files. You can revisit preparation through **Settings → General & storage → Environment check**.
2. **Choose a player.** Click their name in the scoreboard. Keep all rounds selected for a whole-match POV, or select one or two rounds for a short first try.
3. **Choose the output.** Use **Record** for a POV video, or **Make a reel** for the modes below. Videos of yourself use your CS2 resolution, videos of other people are 1080P; choose the frame rate and optional overlays as needed.
4. **Start and wait.** POVForge launches CS2, seeks to the required rounds, records and composes the video. Avoid playing another game during recording.
5. **Open the result.** Use the play or folder button. New installs save to `Videos/职业选手POV`, with every mode organized by player ID; change this under **Settings › Saving & folders**.

The sidebar starts with **Read before you start** for first-time users, followed by the recording modes and **Auto matchmaking**. You can browse and queue other demos while a recording runs.

Click **Add folder** and choose the parent folder for your events. Drop RAR or ZIP match archives into that folder or its subfolders, then click **Refresh**. The first scan extracts playable demos and lists a row per map. Later scans reuse the extracted files. You can also click **Add demo files** and use Ctrl or Shift to choose multiple files.

Import Perfect World and 5E ZIPs or individual `.dem` files here. Keep the original 5E match ID in the filename because some recordings have a generic server name. For recognized matches, POVForge disables TrueView prediction to avoid the camera jumping to a wall when scoped. Old predicted clips stay in the work folder and the next recording uses the new settings. Try a sample from a round with a kill to check the result.

**Commentary & subtitles** takes one demo at a time. Each of the other six recording and editing modes accepts up to **20 matches per selection**. Use **Select multiple** for whole matches. In a larger library, search or select matches individually, or fill the selection in list order. Deselect one match to choose another.

**Arrange your matches.** Maps with an explicit number in a best-of-three series start in **Map 1 → Map 2 → Map 3** order. For example, `m1-ancient` precedes `m2-dust2` in the same series, even if Dust2 was extracted last. You can arrange unnumbered demos by hand.

Drag the six-dot handle on the left of a row, or focus it and press ↑ or ↓ to move the match. After selecting matches, click **Continue** to adjust their order again under **Demos**. Whole-match batch recording also supports reordering. PovForge saves the custom order on this PC across refreshes and restarts. Click **Restore default order** above the list to go back to map order.

- **Whole match** offers **Select multiple**. Choose a player for each match, or apply one player across their matches. Queue the selection to produce a separate MP4 for each match in the order shown in the batch. Open a single match to customize its rounds.
- **Demo kill POV**, **Demo kills and deaths POV**, **Head-to-head data**, **Clutch teamwork** and **Highlight reel** combine selected moments into one video. Select the matches, click **Continue**, and choose the players or rounds. Use **Choose matches** to change the sources.

Frame rate is under **Recording & saving** in the main area; after you pick a player it also shows exactly where this video will be saved (duels go to player A's folder, reels with several players go to “Multi-player reels”). Settings has appearance, general/storage, saving & folders, and about/update pages. **Saving & folders** holds the output folder, the **Create a folder per player ID** switch, every known player folder, and preflight checks. The sidebar grows with large windows. Choose a theme, accent, font and popup corner radius, adjust language and storage, or check for updates.

Demo analysis is saved locally and reused after restarting the app. **Analysis saved** marks a reusable result. The first read, a changed file, or an update to parsing rules requires analysis again; ordinary app updates keep compatible results. This cache speeds up choosing a match, not the real-time recording itself. Matches split into parts (such as `-p1`, `-p2`), demos that restart the match after their last round, and demos with an empty player table (some FACEIT matches) all show their rounds; demos an older version read as having none are read again once.

## Automatic matchmaking recording

Official matchmaking (Premier / Competitive) replays can be handled end to end: download the match in CS2, quit CS2, and PovForge cuts and records your own POV automatically. **You never open CS2 yourself for this.**

1. In PovForge click **Auto matchmaking** in the sidebar (next to Whole match, Demo kill POV and the other modes) and turn on **Record matchmaking downloads automatically**. Keep PovForge open (minimized is fine).
2. In CS2 go to Watch → Your Matches, click download on the match and let it finish.
3. **Quit CS2.**
4. Once the game has closed, PovForge reads the match, picks your rounds, queues the recording, launches CS2 itself, then closes it and restores your game settings. The video appears in your player folder in the Video library.

Turning on autopilot reads Steam IDs, display names and recent sign-in information from the local Steam account list. The most recent account is selected by default. You can change whose POV to record, choose highlights, kills, kills and deaths or a full match, and set the replay folder. Turning it off clears the cached account list and selection. Tasks and finished videos are kept.

Before the first use, read **Read before you start** at the top of the sidebar; it opens automatically on first launch. Click **Got it, let’s start** when done.

Good to know:

- Do not open CS2 yourself, and leave the game window alone while it records.
- Always quit CS2 after downloading. While the game is open PovForge only waits; it never closes your game.
- Close anti-cheat clients such as FACEIT before recording, or PovForge keeps waiting.
- Only matches downloaded after you turn this on are handled; older ones can be picked manually in the match list.
- Official replays are kept only for a limited time, so download the matches you want soon.
- Nothing is recorded while PovForge is closed; matches downloaded meanwhile are picked up next time it opens.
- Highlights use rounds with 3+ kills or a won clutch, otherwise rounds with kills. Matches without the chosen account are skipped. Automatic recording cannot be told which rounds to use; to choose them, select the demo on a page such as **Highlight reel** and pick its rounds there.
- Automatic tasks appear in the queue like any other and can be cancelled or removed.

## Each player's own look

Everyone is recorded in their own picture:

| Who | Crosshair and viewmodel | Resolution |
| --- | --- | --- |
| You (a Steam account that signed in on this PC) | what you used in that match | your CS2 resolution |
| A pro | what they used in that match | their public settings on [prosettings.net](https://prosettings.net/) |
| Anyone else | what they used in that match | not in the demo: 16:9, or what you choose |

Crosshair and viewmodel come from the demo. Older demos may not hold the viewmodel; the weapon can then sit differently than it did in the match.

**Recording yourself:** nothing is looked up and none of your settings are changed. The video looks like your screen:

- 16:9 (such as 1920×1080 or 2560×1440), or the same shape as your monitor (a 16:10 laptop, an ultrawide): the video has exactly that resolution, without scaling. Higher resolutions take longer to record and use more storage.
- 4:3 and other shapes (such as 1280×960): recorded at your resolution, then made to look as it does on your screen; see “Stretched or black bars” below.
- The resolution is read from your CS2 video settings, which are never changed. If it is larger than the desktop or 4K, it is scaled down; if it can't be read, 1920×1080 is used.

**Stretched or black bars (only if you play 4:3 or a similar shape on a wide screen):** a 4:3 picture is narrower than a 16:9 screen, so there are two ways it can look:

- **Stretched** (the default): the picture is pulled wide to fill the whole screen, so players look a little wider.
- **Black bars**: nothing is distorted, and the left and right of the screen are black.

Which one you see while playing is usually a graphics driver setting, and PovForge can't read it. If your own screen shows black bars, set Recording & saving → **How your game looks** to **Black bars**; the choice is remembered. Either way the video has the shape of your screen: 1280×960 on a 16:9 monitor becomes a 1920×1080 video. If you play in 16:9 you won't see this option, and the video has your own resolution.

**Recording a pro:** resolution, aspect, bob and HUD are read from prosettings.net. FalleN plays 1280×960 4:3 stretched, so the game is recorded in 4:3 (at 1440×1080 for sharpness) and stretched to the 1920×1080 video; black-bar setups keep their bars. Lookups are kept on this PC for a week and the last copy is used offline.

Recording & saving shows each player's settings and their source. For an unlisted player, POVForge uses the demo crosshair and viewmodel. Choose **Search by nickname** to send that name to ProSettings, or enter a public profile link. If the result is for someone else, select **Not this pro**.

**Recording anyone else:** demos do not hold resolutions. If you know the shape they play in, choose 4:3 or 16:10, stretched or with black bars, under **Their picture**. The choice is remembered by SteamID.

**Several people in one video:** everyone keeps their own picture and the video is 16:9. Without a pro it has the size of your own videos if those are 16:9, otherwise it is 1920×1080. An opponent's replay inside a reel shows their own crosshair and viewmodel in the same shape as the main player; in Clutch teamwork opponents keep their own picture too.

Turn off Recording & saving → **Match each player’s look** to look nobody up and record everyone at your CS2 resolution. All of this applies only while recording; your own CS2 settings are restored afterwards.

In **Clutch teamwork**, the recorder opens a private configuration for each player. The resolution rules are the same, and available graphics options are applied in that session. The demo does not contain the player's physical display calibration or refresh rate. To preserve weapon skins and stickers, the recorder plays through purchases and pickups before capturing a new take. Completed takes can be reused.

## Before recording and your video library

- **Preflight checks:** use **Check** under Settings › Saving & folders to verify output/work/player folders, write access, free space and Steam/CS2/component readiness. Submission checks these again. Unwritable folders or less than 512 MB free block starting; less than 8 GB shows a space advisory. This is not a capacity guarantee for the whole job.
- **Recording presets:** expand **Save current options**, name the preset, and keep its mode, FPS, weapons, kill types and recording options. Choose it next time, then review the matches, player and rounds. Same-name saves replace the preset; up to 20 are kept. Destinations and player identities are excluded, and applying a preset never starts recording.
- **Saved tasks:** once queued, player/round selections, mode, weapon and kill-type filters, effects and recording options are saved automatically. After restarting, unfinished tasks wait paused until you click **Resume**. Valid recorded footage is reused; interrupted/missing parts need recording again. Restored jobs retain their original options without replacing current app preferences.
- **Weapon filters** default to **All weapons**. Select one or more weapons, knives or utility types to filter each kill. With AWP selected, three consecutive AWP kills stay together. AWP → AK-47 → AWP becomes two shots with the AK-47 kill cut out. Rounds with no matches are skipped. **Grenade impact** covers direct hits and **Utility damage** covers explosions or fire. Click **All weapons** to restore the original edit, then click it again to clear the selection.
- **Kill types** include through smoke, no-scope, wallbang, while blinded, in the air and long range (35 m or more). With both filters active, each kill must match a selected weapon and at least one selected type. For example, selecting AWP and Through smoke keeps only AWP smoke kills. With types alone, Head-to-head keeps matching encounters and the other three reel modes keep qualifying rounds. Each type shows the player’s count across the selected matches.
- **Estimated result:** after choosing players and rounds, check the main-footage duration and merged segment count. These exclude extra replays, intros/outros, slow motion and transitions. After three local recordings with matching mode and FPS, previous jobs provide ranges for processing time and output size. Temporary footage needs extra disk space.
- **Weapons per round:** round summaries show counts such as `AK-47 ×2 · M4A4 ×1`. Expand a round for event times, players, weapons and headshots. Head-to-head shows only the selected pair's encounters. Previously cached demos need one additional read for the new timing/weapon index, which is then reused.
- **Video library:** open it from the sidebar to search by player, map or title, filter by mode, play videos and show their folders. Expand the arrow beside **Video library** to see player folders and video counts; select a folder to browse its contents, or click **Video library** for all videos. New results persist across restarts and queue clearing. Existing videos are discovered in configured output/player folders; their mode, map or duration may be unknown. Moved/deleted files are marked, without rerecording or changing the originals.

Click **Play video** in the library, then jump to rounds, kills, deaths or replays using the event list and Previous/Next controls. Times follow the finished video, including cards, slow motion, transitions and victim replays. The output folder contains the finished videos. Event indexes live under **工作文件/成片索引**. You can share just the MP4. Opening a video with a valid legacy sidecar moves the index into the work folder. Use the system player if the format is unsupported.

**Check finished videos** is on by default. It checks video metadata/audio and samples 15 seconds each at the start, middle and end; videos up to 45 seconds are checked throughout. Open the library player and click reported timestamps to review possible black or frozen frames. Intentional still shots may be flagged; sampling cannot guarantee the entire movie is fault-free. Disable automatic checks or use **Check video** manually in the library. Checks run before the next recording, never delete movies or reparse Demos, and stay local. Changing the file invalidates its old report.

### Glass controls in the workspace

The red-orange P, italic **POVForge** wordmark and window buttons sit directly on the workspace background. There is no full-width rule under the title. The sidebar and workspace below each keep their own complete rounded outline. Both panels use the same border, corner radius, shadow and edge highlight. The highlight is sized to the sidebar, so the much wider workspace shows the same corner glint instead of a long stretched one. Hovering or using keyboard focus highlights the individual button. Drag the empty space along the top to move the window, or double-click it to maximize or restore. The workspace keeps all four rounded corners when maximized.

Primary buttons, switches and segmented controls have liquid glass edges. Press a button or change a selection to see the background bend at the edges. Text, icons and keyboard focus outlines stay sharp. Use Tab to move focus, Space to activate a button or switch, and the arrow keys to change a selection in a segmented control.

The bundled WebGL2 engine draws the effect on demand and works offline. Controls revert to their standard appearance if WebGL2 is unavailable, the PC uses software rendering, the interface keeps stuttering or the system requests reduced motion, reduced transparency or high contrast. Larger surfaces, including the match list and toolbars, keep their existing SVG glass effect. The recording toolbar automatically leaves room for the scrollbar.

Open **Settings → Appearance** to adjust the following options.

- Choose **Light** or **Dark**, or select **Auto** to follow the system. The match list and selected demos sit on translucent panels tinted with the accent color. Map names, scores and map numbers stay in the foreground. With the **White** accent, switches stay green and status colors such as warnings keep their meaning. A previous Graphite setting becomes White.
- **Glass transparency** ranges from the standard 0% to the clearest 80%. Drag the slider to preview how much shows through the panels, sidebar and bars. **Dialog corner radius** ranges from 0 to 28 pixels and applies only to in-app dialogs and their preview. Slider changes are saved in order.
- With **System default** as the font, Chinese text uses the bundled medium and bold weights of Noto Sans SC. English uses Segoe UI Medium. Rare Chinese characters fall back to Microsoft YaHei.

To change the order of matches, drag a row by its grip: the row lifts off the list and follows the pointer, the rows it passes slide out of its way, and it settles into the open slot when you let go. Press Esc while dragging to put it back. The ↑ and ↓ keys and the arrow buttons move a row the same way.

The sidebar follows your accent color and highlights the current mode with a glass outline. On the match picker, search, add and refresh share a glass bar. As you scroll, its edges bend match names and row dividers passing underneath. In smaller windows, the bar scrolls with the page to leave room for matches. The bottom action bar on the player and highlights screens uses the same effect.

Curved edges magnify the background, with a reflection from the upper left and a faint separation of colors at the rim. Text and icons sit above the lens. Long lists only refract along the top and bottom edges.

The library, cut editor, recording samples and reference previews use the same player controls. During playback the bar uses a single refraction pass and keeps the timecode on a small contrasting surface. Pausing restores the full color effect. Glass stays in the interface and never appears in an MP4. Browsers without the required Chromium support use an unfiltered surface. Reduced transparency and forced colors disable the lens, and reduced motion disables control animations.

Move the pointer over a playing video or use Tab to bring its controls back. Drag the timeline to seek. With the player focused, Space or K plays and pauses, the left and right arrows jump five seconds, M toggles mute and F toggles full screen. When a button has focus, Space activates that button.

### Review cuts and edit a finished movie

Open **Video library → Edit**, or choose a local video with **Open movie to edit**. **Play cut points** plays two seconds on each side of every join. Move a cut in steps of about 0.25 seconds and audition the result. Extending a shot uses available footage from its matching original recording. On older movies, mark cuts on the seek bar or use **Find scene changes** to review possible boundaries.

Under **Intro & music**, drop a scoreboard image and set its duration. Add local songs in order and set each song's start on the movie clock, its offset within the song, and its volume. Use **Preview switch** to hear a change together with game sound. For an older mixed soundtrack, you can supply a separately saved gameplay track. **Export a new MP4** saves a copy alongside the original and adjusts its event navigation.

### Lyrics and translation

Choose a song in the reel's **Music** section or in **Intro & music** on an existing movie. Select **Add lyrics**. Import a timed LRC, paste lines such as `[00:12.50]The road ahead | 前方的路`, or use **Find lyrics online** and select the matching track length. You can also give the two languages the same timestamp on separate lines. Choose **Translate missing lines** for English lyrics, check the wording, then **Apply lyrics**. Chinese lyrics need no translation. In the movie editor, **Preview lyrics** plays a short excerpt with the captions.

When no timed lyrics can be found online, choose **AI recognition**: an AI on your PC listens to the song and writes the words with their times into the editor, where you check and translate them before applying. The first time, the sheet says it needs a one-time download of about 557 MB ([whisper.cpp](https://github.com/ggml-org/whisper.cpp), the Whisper large-v3-turbo model and the Silero voice-detection model, all MIT-licensed), downloaded only after you confirm and checked against their checksums. Recognition runs on your PC and the sound is not uploaded; a song takes about two or three minutes. The AI can mishear words, so read them before applying. Only do this with music you have the right to use.

English appears above Chinese, with a single line for Chinese originals. Text sits below the crosshair and above the standard HUD. Lyrics follow the song offset, beat sync, repeats and track changes. They are embedded in exported frames, so keep a clean source for later edits. Changing the reel music clears its lyrics.

Local import, preview and export work offline. Only the search button sends your search terms to [LRCLIB](https://lrclib.net/docs). Translation sends missing English lines to [MyMemory](https://mymemory.translated.net/doc/spec.php). Service availability and quotas can vary. You can edit the translation by hand and retry unfinished lines. Neither service receives audio or video.

### Try a representative recording

Choose a player, rounds and recording settings, then use **Try a 10s sample**. PovForge picks a representative moment from the selection, favoring a frag, and applies the current settings. The sample starts in gameplay and uses its own kills for the counter and automatic music sync. Play the result to check the radar, kill counter and audio, then choose **Record this selection**. Samples live in the **工作文件/试录** work folder.

## Choose what to record

| Output | What the video contains |
| --- | --- |
| Whole-match POV | The selected player's rounds with waiting time removed. By default each round starts shortly before freeze time ends and stops shortly after the player dies or the round ends. Individual rounds can also be selected. |
| Highlights · selected rounds | Suggested multi-kill and won-clutch rounds, with manual additions, removals and ordering. By default each round stays continuous from at least 10 seconds before its first kill to after its last, preserving the action between kills. |
| Kills only · event order | The selected player's kills in round order. By default each round plays uncut from its first kill to its last. |
| Kills + deaths · round order | Kills and the selected player's deaths in order. By default each round plays uncut from its first event to its last. |
| Duels · each A → B | Encounters where two confirmed opponents kill each other. Each encounter shows A's first-person view, then B's. Swap the pair to reverse the order. |
| Clutch teamwork | Follow a solo or two-player clutch, with a lead-in, teammate kill replays and the round result. Each round is followed by its own opponent POVs. |
| Match utility | Select one smoke, flash, fire grenade or HE, or combine a player’s throws from a round or match into one video. |
| Team executes | Learn each lineup, compare the players in sync and follow the entry fragger into the site. |

**Choosing the rounds:** in **Demo kill POV**, **Demo kills and deaths POV**, **Head-to-head data** and **Highlight reel**, pick the demos and the player, and **Rounds to record** lists every round of each match. For a single round, press **None**, then click that round. With several matches, choose for each one and press **None** on those you do not want. Dots are kills, a red line means the player died, and a dashed round has nothing to record. Weapon filters apply only within those rounds. Choose All weapons to restore your selection. In a highlight reel, **Pick for me** returns to the automatic choice.

**Clutch teamwork** accepts rounds from multiple matches. Choose the demos and click **Continue**. Leave **Camera direction** on **Automatic** and pick clutches by filename and round number. Each row previews the main POV, lead-in and result hold. A solo recording starts when freeze time ends. A pair starts up to ten seconds before the two players are left alone. Teammate kills replay after they happen, then coverage returns to the main action. Choose which victims to include after the round result. To save separate MP4s, queue one round per job. **Manual cuts** lets you choose the POV player and teammate for each match.

**How rounds open with all weapons selected** a round starts at least 10 seconds before its first kill (or death), at a start PovForge picks itself. When the round started within 13 seconds, the shot opens with the round; otherwise it looks between 10 and 13 seconds before for a good moment: not right before someone else is killed, preferably just after a death, and not while the player is shooting, reloading or swinging their view. The length estimate counts 10 seconds, and the recording keeps the extra 3. Clutch teamwork keeps its own lead-in.

In **Kill POV**, **Kills + deaths** and **Highlights**, each round defaults to one shot with all weapons selected. With kills at 20, 28 and 70 seconds, it plays from before the first to after the third with nothing cut. In **Kill POV** each shot is cut about 2 seconds after its last kill. If the player dies before that cut, or within about 2 seconds after it, the shot stays until they have fallen and holds for about half a second while their own view lasts. A kill at 40 s would be cut at 42 s; if the player dies at 43 s, the shot runs to about 43.5 s.

The whole Kill POV video also gets room at its end, counted once however many matches it is joined from: the last shot stays 8 seconds after the last kill, or to the end of the round's footage; if the player dies in that time, it ends once they have fallen. A video with a single shot gets both. The length estimate, the recorded range and the final cut follow the same rules, and a round whose earlier recording is too short for them is recorded again. **Kills + deaths** keeps 3 seconds after an event by default. Highlights preserve the full time between the first and last kills by default and offer an adjustable pace.

**With a weapon filter**, the lead-in, ending, trial and victim replays stop short of excluded kills. Skipping quiet gaps never restores them. Kills + deaths still shows the player’s death in qualifying rounds, in a separate shot when needed. The counter, slow motion and music cues follow the retained kills. Existing recordings can be reused for a new edit.

When there is time, the edit waits for the previous kill notice to fade and leaves at least two seconds for the next approach. In a quick exchange, the game’s kill feed can briefly show the previous entry. If a selected and excluded kill share a game tick, the editor skips that inseparable instant. If distinct kills cannot be separated at the recorded frame rate, it asks for a higher FPS or a different filter.

**Skip 10 s without a kill (optional, off by default):** to leave out waiting and angle-holding, turn on this switch under **In the reel**. Demo kill POV, Demo kills and deaths POV and Highlight reel have it. When two kills in a round are more than 10 seconds apart, the time between them is left out, except 3 seconds after the first and 5 seconds before the second. With the kills at 20, 28 and 70 seconds from above, the first two are only 8 seconds apart and still play through; after the second the video runs to 31 seconds and goes on from 65. In kills and deaths, the player's own death counts as well. Below the switch you see how many gaps this video leaves out and about how much shorter it gets.

The recording still holds the skipped parts; they are only left out when the video is joined. For the full version, turn the switch off and make the video again: nothing is recorded anew unless the work files were cleaned up. If a highlight reel uses a transition, it is used there too. Matchmaking autopilot follows your last choice. Head-to-heads and Clutch teamwork don't have this switch.

**Every recording includes the native CS2 radar.** This applies to Highlights, Kill POV, Kills + deaths, opponent replays, whole matches, head-to-heads, clutches and trial recordings. To add the radar to an older video, record it again from the original demo. POVForge skips cached footage from older captures that could have hidden the radar.

Enable **Show kill count** in the camera settings of these three modes to display **1K** beneath the radar on the first kill. The total increases on each main-view kill across rounds and maps. Opponent replays retain the current count.

Solo event reels always use the selected player's own first-person view. Posthumous grenade or fire kills are excluded because the attacker's living POV is no longer available; their death can still appear in **Kills + deaths**. A round with no supported events is rejected before recording. Across multiple demos, source-list order is preserved, with events ordered within each demo.

In Kill POV, Kills/deaths POV and Highlights, turn on **Victim perspective** to record each kill from the opponent’s point of view. Play replays after the corresponding continuous sequence or collect them at the end. In **Clutch teamwork**, select individual opponents to replay after that round’s result. Visual style controls are available only in Highlights.

Opponent replays start **5 seconds before death** and follow the fall for **up to 3 seconds**. When CS2 switches to another player, the next clip starts immediately. Replays near a round or demo boundary may be shorter.

Opponent replays soften the white flash when a player is blinded. The timing of the flash, the player's brightness setting and the smoke remain visible as recorded.

### Match utility

**Record a single throw.** Pick a player and a round, then click **Only this throw** beside the grenade you want. Use the release time and destination to distinguish two smokes in the same round. This clears other selections, including hidden rows. Check any additional throws you want before reviewing the list.

If the same player throws an unselected grenade soon afterwards, the clip ends early and may miss the full smoke bloom. Effects already visible in the game remain in the picture.

Open one demo and pick a player. Under **Single-player reel**, choose **Select match** or pick a round and use **Select round**. These actions replace the old selection and clear side, grenade and location filters. You can still add or remove individual throws. Review the list to record all selected smokes, flashes, fire grenades and HE grenades in chronological order in one MP4.

Clips usually start about five seconds before the throw, earlier when the player needs time to line up or start a run. Once the player has aimed, the original crosshair area is enlarged 2.5× for three seconds. Play then resumes at normal speed. Clips usually end about two seconds after the effect, limited by the end of the round or the player's death. Overlapping throws share the footage but each gets its own freeze.

The two lines on the left show the grenade and technique. LMB and RMB indicate the left and right mouse buttons. Both are shown for a combined throw. A single step and a running throw have separate labels. Unconfirmed destinations show only the grenade type. The independent **Keyboard and mouse overlay** is on by default. Confirm or remap the seven keys before recording. Mouse input needs no setup.

### Team executes

Open **Team executes**, choose a demo and filter by round or site. Choose a video order and expand **Choose and rename throws**. Each group produces one MP4 with game audio.

| Video order | What plays |
| --- | --- |
| Guide first (default) | Full-screen throws → synchronized split screen → full-screen entry POV |
| Action first | Synchronized split screen → full-screen entry POV → full-screen throws |
| Quick cut | Synchronized split screen → full-screen entry POV. No lessons, holds or landing shots. |

- **Pick players and throws.** Click a player to remove or restore their throws, or choose individual grenades. Extra candidates include other attacking throws in the same round within 12 seconds on either side of the group. Keep at least two throwers. Deselected throws have no individual lesson or marker. Actions and effects already visible in live gameplay can still appear.
- **Rename a throw.** Enter up to 40 characters on one line. Clear the name or click **Reset name** to restore the automatic label. This affects only the current video.
- **Compare timing.** The editor uses the original split-screen start. The timeline updates after each change and flags releases up to 0.25 seconds apart. Check the new entry player if your edit removes the original key flash.
- **Check the aim.** The guide holds a verified aim frame for three seconds. The close-up is usually 2.5×. If only sky is visible, a wider crop can bring in a roofline or wall. Unverified throws play at normal speed.
- **See the effect.** Turn on **Landing shots** in Guide first or Action first to follow each lesson with a separate camera. The shot normally starts about 0.35 seconds before the effect and stays for about two seconds after smoke or fire, or 1.65 seconds after a flash or HE. Check the count and extra duration before recording. New footage requires an extra offline CS2 replay. Throws without a reliable effect position keep their lessons. Where no dedicated angle is available, the camera selection considers active smokes from both teams and the routes players took. Walls, crates and smoke can still block the view.

Each player has a fixed panel on one match clock. The display tracks the previous and upcoming releases. Two players appear side by side. With three throwers, the entry player gets the large left panel if they threw utility, or a fourth panel if they did not. Four players form a 2×2 grid. Five use two above three. Narrow panels may crop the edges of the HUD.

Choose a player under **Full-screen entry POV**. If teammates throw after the key flash, the split screen finishes first and the entry replay starts about 0.4 seconds before the flash. If there is no flash, a verified grenade effect sets the transition. The group, callouts and entry player are inferred from demo events. Adjust them before **Review execute**. For a single player use **Match utility**.

The independent **Keyboard and mouse overlay** is on by default. It shows seven keys and both mouse buttons, including simultaneous presses. Check your bindings and click **Confirm recording**. During a recording or when the queue is paused, the button reads **Confirm and queue**.

### Match commentary

Open **Commentary & subtitles** in the sidebar. Choose one demo and a player, then select a local recording of the same match or paste its public Bilibili link. The app picks the matching episode for a multi-map series. Use recordings you have permission to use and links that work without signing in.

**Select your rounds.** A new task starts with no rounds checked. Rounds without kills are available. Recording starts on entry to the first round, includes buys and pauses, and looks for a break in speech after the last result. The native observer takes over after death. The selected POV and key overlay return on respawn.

| Selected rounds | Result |
| --- | --- |
| 8, 9, 10 | One continuous clip, including the buys and respawns between rounds |
| 1, 5, 7 | Three complete clips. Unselected rounds are skipped. |
| 1, 5, 6, 7 | Two clips, round 1 and rounds 5–7 |

Rounds start in numerical order. If you drag a round or use the arrows, only consecutive ascending neighbours in the new list stay together. Check your timing again if you change a group.

**To keep a complete call**, click **Choose commentary times** and select **Broadcast timing** for the clip. Enter both timestamps from the full broadcast, or click **Load commentary** and use the current playback position for each end. Click **Play selection** to check it. The picture and commentary use the same interval. For example, `18:35.42` to `19:46.77` runs for 71.35 seconds even if the next round starts in between. Choose the corresponding round for synchronisation. The selection must cover at least 0.25 seconds and be present in both recordings.

**To keep commentary for selected weapons**, choose the weapons, rounds and time range. For broadcast times, click **Match and check kills**. The selected round locates the broadcast. Underlined rounds show where the kills actually occurred. Picture, game audio, voice and subtitles are cut together inside your time range. Choose **All weapons** to keep a complete post-round reaction.

**For in-game times**, select **Round timing**. The start refers to the first round and the end to the last. Enter `50` for 50 seconds remaining on a 1:55 clock. Starting 62.3 seconds after freeze time is the same as entering `0:52.70`. For a planted bomb, use **Elapsed seconds** under **Advanced** or select exact broadcast times. Leave either endpoint blank to retain its default.

**Keep post-round commentary** lets the call continue into the next buy. Leave the duration blank for a late pause before play resumes, or choose the seconds to keep after respawn. To go beyond that buy, use **Broadcast timing**. An explicit end takes precedence over pause detection. Continuous speech can still need a manual cut.

**Sound and subtitles.** A one-time download of about 78 MB enables local voice separation. The app mixes speech with reduced game audio. The local recogniser needs about 557 MB unless already installed for lyrics. Choose Chinese, English, auto-detect or Off. Preview the font, size and color. The default is white Microsoft YaHei at size 52. Some background sound may remain and captions may mishear names or game terms.

#### Check captions before recording

1. In **Commentary & subtitles**, select a demo, a player, the rounds and the matching broadcast. Choose Chinese, English or automatic detection. **Check and edit captions before recording (recommended)** is on by default.
2. Choose **Make the reel** or **Add to queue**, check the clip ranges and continue. POVForge matches the broadcast, separates speech and transcribes it on your PC. CS2 stays closed during review.
3. In **Caption review**, choose a clip. Play a single line, slow it down, add a little context or keep playing. Click the text to edit. Press `Enter` for the next line or `Ctrl+Enter` to split at the cursor. You can merge, insert or delete lines and restore the original text.
4. Use **Adjust times** to nudge a boundary or set it to the playback position. Times such as `00:12.35` are relative to this clip. **Find and replace** shows the number of matches before fixing a name across lines. Press `Ctrl+Z` to undo.
5. Edits save automatically. You can also choose **Save draft**. Wait for the saved message before closing. Reopen the same demo, broadcast and language to resume. **Retry this clip** keeps manually entered lines. Replacing them with a new transcription requires confirmation.
6. Choose **Confirm and record** or **Confirm and add to queue**. Each queued task keeps its own confirmed copy through pauses, retries and restarts. Editing a draft later leaves that copy intact. A different selection, broadcast or language requires another confirmation.

Changing the font, size or colour does not trigger recognition. With review off, the video uses automatic captions and your draft stays saved. Both modes reuse the isolated speech and original transcript while the clip, recognition settings and cache are unchanged. If the recording starts late or speech ends earlier, the task log lists confirmed lines that were lost or substantially shortened.

Choose an uninterrupted broadcast with a readable clock, round number or score and kill feed. If the broadcast contains cuts or inserts, record the continuous parts separately. The app warns you before capture when it cannot align the recording or detects a large clock jump. The work folder holds cached broadcasts, preview audio and matching results. Standard reels, samples, effects and music remain in their original modes.

To check the match without launching CS2, choose a new output file and run the following command.

```powershell
povforge match-commentary "match.rar" "broadcast.mp4" --map 3 --player NiKo --out "match-times.json"
```

For the `reel` JSON, set the top-level `commentary` to the broadcast file or Bilibili link. Set `commentary_subtitles` to `auto`, `zh`, `en` or `off`. A top-level style can look like `"commentary_style": {"font": "SimHei", "size": 62, "color": "#FFDC7B"}`. An item’s `round` and optional inclusive `end_round` describe a run. Use both `commentary_start` and `commentary_end` for seconds from the start of the broadcast. Alternatively, `cut_start` and `cut_end` count seconds from freeze end in the first and last rounds. Use `keep_outro` with optional `outro_seconds` in place of `cut_end`.

## Video options

- **Videos of yourself follow your CS2 resolution, videos of other people are 1080P; 24, 30, 60, 120, 144 or 240 FPS selectable from a menu.** Higher frame rates require more processing time and disk space. The game's HUD is kept and demo playback controls are hidden. Choose where finished videos are saved; by default a folder named after the player's in-game ID is created on first use and reused later.
- **Key overlay** can be enabled separately for full matches and reels. The default keys are W, A, S and D for movement, Space for jump, Ctrl for crouch and Shift for walk. The walk key sits above A and lights up when the demo reports the walk action. Existing layouts keep all six previous labels. If Shift was assigned to crouch, the freed Ctrl key is used for walk. Use **Edit keys** to change it. The mouse appears beside the keys. Its left and right buttons show primary and secondary attack and can light up together. The demo records game actions, so actual bindings may differ. A wheel jump also lights up the jump key. Changing labels leaves your CS2 bindings alone. POVForge skips the overlay if the demo lacks input data.
- **Full matches** support an intro and round chapters. FACEIT demos with a recognizable match ID can use a match-room intro. Other demos can use a scoreboard.
- **Highlight editing:** transitions, grading, slow motion, kill effects, titles and background music. Cinema bars fit the game picture and its radar inside the frame.
- **Reference effects:** import a local video or supported Bilibili/YouTube link, preview it, select up to 60 seconds and describe one effect. Review the proposal before applying it. Supported effects are template approximations; object-tracked effects such as a ring around a moving knife are not supported. Use a local file if a site blocks downloading.
- **Music sync:** provide a song and optionally align a continuous excerpt with the final kill timeline. Beat/energy analysis does not guarantee every kill lands on a beat. Reference-video audio is not copied.
- **Music dropdown:** your music list sits in a dropdown that shows the chosen track and how many tracks there are, so a long list does not make the page long. Opened, it lists every track, with buttons to copy a credit or remove a track; with more than 6 tracks a search box comes first, and Enter picks the first match. The keyboard works too: ↓ opens it, ↑/↓ move, Enter picks, Esc closes. After **Recommend music** it opens on its own, best fit first.
- **Recommend from my music** (switch, on by default): press **Recommend music** under the music list and PovForge ranks your own tracks by how many kills of the planned video can land on a beat, with each track's tempo and the best place to start. The tracks are analysed on your PC and nothing is sent anywhere. The music list holds only the tracks you add with **Add music…**; PovForge never reads a folder by itself. The file window takes several tracks at once (Ctrl+A adds a whole folder) and opens where you last added music. With an empty list, this row shows the **Add music…** button. The ranking is an estimate made before recording; turn on **Sync music to kills** to match the finished video on its final timeline.
- **Search free music online** (switch, off by default): when you turn it on, your search words are sent to [Openverse](https://openverse.org), and listening to or downloading a track connects to the site that hosts it. Only music that may be used commercially and edited is listed (CC BY, CC0, public domain). A downloaded track is saved to the `音乐` folder inside your video folder with a `.credit.txt` file beside it, and joins your music list. Tracks under CC BY need a credit when you publish: copy it with the button on the track's row. While the switch is off, PovForge never goes online to find music.
- **Upload materials:** the cover image, description and `chapters.txt` for a whole match are kept in its job folder under **工作文件**.

## Asking inside PovForge (built-in AI assistant)

Without installing another client, you can chat with a model inside PovForge and have it find demos and highlights and queue work.

1. Open **Settings → AI assistants → Ask inside PovForge** and pick a **Provider** (listed by company): DeepSeek, Qwen (Alibaba Cloud Model Studio), Kimi (Moonshot AI), Zhipu GLM, Doubao (Volcengine Ark), MiniMax, SiliconFlow, OpenAI (GPT), Google Gemini, Anthropic Claude, OpenRouter, a local Ollama, or **Custom** (any OpenAI-compatible address, such as LM Studio or a company gateway).
2. Verify the **Address** before using **Get a key** to open the provider's page. Paste the API key into its field and click **Save**. Local Ollama does not require a key.
3. **Model** suggests names; **Fetch models** asks the provider for its list, or type a name from its documentation. Choose a model that supports tool (function) calling.
4. Press **Test**; "Connected" means it works.
5. Click **AI assistant** on the left and ask, for example "What were NiKo's best rounds in my last three demos?". Enter sends, Shift+Enter starts a new line.

- **Available actions.** Chat and MCP share 13 tools for finding matches, scores, players and highlights, managing the queue, browsing videos and adding lyrics. Queries and queuing run immediately. An active queue continues into new tasks. The built-in chat asks before starting, cancelling, removing tasks or adding lyrics. **Stop** interrupts a reply. **New chat** clears the conversation and invalidates previous confirmations.
- **Saved keys.** Keys are encrypted with Windows DPAPI in `%LOCALAPPDATA%\povforge\assistant-keys.json`. Only the last four characters appear on screen. Older keys without a verified destination are kept on disk but remain inactive. After upgrading, check the provider and full endpoint address before entering the key again. A key saved for one address will not be forwarded to another.
- **What is sent.** The selected endpoint receives questions and tool results. These can include filenames, paths, player names, Steam IDs, scores and log excerpts. Providers may charge for use or retain requests. A local gateway can forward requests to the cloud. Closing the app clears the in-memory chat on this PC. Each provider has its own retention policy.
- **Address.** Enter a base URL without credentials, query parameters or fragments. Keys require HTTPS outside the local loopback interface. Keyless LAN services can use HTTP. If another window changed the provider, address, model or key, reopen settings and check the current selection before retrying.
- **Switching models:** after a change of provider or model, the next message starts a new conversation; earlier messages stay on screen.
- **Add lyrics to a video** writes a new copy beside the original. The assistant defaults to local recognition without online searches or translation. Recognition tools download on first use. Online searches send the displayed query to LRCLIB. Translation sends the selected lines to MyMemory. External MCP clients handle their own confirmations.

## Driving PovForge with an AI assistant (MCP)

PovForge can serve as an MCP server, so the model in Claude Code, Codex, Gemini CLI, Qwen Code, Cursor, VS Code, Cline, Cherry Studio, LM Studio and other clients can do the work for you: find demos, read scores and players, find highlight rounds, queue recordings, start them, and follow progress and finished videos. Any model works (DeepSeek, Qwen, GLM, Kimi, Doubao, Gemini, GPT, Claude, local Ollama models) as long as its client speaks MCP.

1. Open **Settings → AI assistants** and turn on **Allow AI assistants** (off by default).
2. Under **Connect a client**, pick your client and copy what it shows: a terminal command for Claude Code, lines for `~/.codex/config.toml` for Codex, common JSON for Cursor, Gemini CLI, Cherry Studio, LM Studio and others, and VS Code's own format.
3. Tell the client what you want, for example "make a highlight reel of NiKo's last three Mirage matches with Turnin' from my music, and record a 10-second sample first".

- **What it can do:** read PovForge's state and queue; list demos; read scores and every player's numbers; find highlight rounds (3+ kills or a clutch, optionally only some weapons or kinds of kill); queue a whole match or a reel (Demo kill POV, kills and deaths, head-to-head, highlight reel) with chosen rounds, a title, a track of your music library and long waits skipped or kept, or a 10-second sample first; start, pause or cancel recording; remove waiting work; list finished videos.
- **What it can't do:** delete files, change CS2 settings or change where videos go. Clutch-teamwork reels, effects and editing stay in the app; lyrics can be put on a copy of a finished video with `add_lyrics` (clients should ask you first; the first recognition downloads about 557 MB).
- **Safety:** this PC only. Work an assistant adds never starts by itself: while nothing records the queue stays paused until the assistant calls start recording, which clients usually ask you about first. Before recording PovForge checks as always that CS2 is closed, Steam runs, no anti-cheat client runs and the folders can be written, and it restores your CS2 settings afterwards. Turning the switch off shuts assistants out at once. Player names from demos are treated as names, never as instructions.
- **Local address:** clients that only take an address (Open WebUI, say) can use **Also serve a local address**: `http://127.0.0.1:18765/mcp` (the port can be changed) with the token the page shows (`Authorization: Bearer …`), which you can renew at any time. The address stops when PovForge closes.
- **Models with function calling only:** in PowerShell, run `& povforge-cli.exe agent tools --format openai` and give the OpenAI-style tools to the model; when it calls one, pipe its JSON arguments in, for example `'{"query": "mirage"}' | & povforge-cli.exe agent call list_demos -`. The settings page shows these with the full path.
- If PovForge is closed when a client calls it, it is opened (only PovForge, never the game).

## How long does it take?

**Demo length, finished-video length and processing time are different.**

A whole-match POV is usually shorter than the demo because it skips pauses, halftime, most buy time and time spent watching teammates after the selected player dies. Event reels contain only selected moments and can be much shorter. There is no fixed conversion from demo minutes to video minutes.

POVForge still has to render and record the selected footage through CS2. A 16-minute output means 16 minutes of video to watch; it does **not** promise the job will finish in 16 minutes. Startup, seeking, recording, overlays and encoding all contribute to the wait. Hardware, output settings and reusable recordings affect that time. Start with one or two rounds to estimate performance on your PC.

## Settings and troubleshooting

After a failure, choose **Export diagnostics** on the failed-task page or in **Settings → General**, then pick a local folder. Reports include the version, component readiness and recent errors with paths, player identities and sensitive log lines hidden. Nothing is uploaded automatically; inspect the JSON before deciding to share it.

POVForge backs up CS2 settings before recording and restores the original files afterwards. New user files stay in place. If an existing file changed, the edited copy is saved under `%LOCALAPPDATA%\povforge\cs2_settings_conflicts`. To recover an edit or a Steam Cloud change, exit CS2 and compare the `.bak` files with your settings.

If recording or restoration was interrupted, keep the backup. Wait for CS2 and the recording process to exit before running `povforge restore-settings`. If conflict storage is full, move the saved copies to another folder before retrying.

- **Interrupted recording:** close CS2 and wait for recording cleanup. If the app reports pending recovery, use **Restore now**. Restoration is blocked while CS2 or a recording job is active. Then retry the same job: completed compatible clips are reused and incomplete raw recordings are recorded again.
- **Settings or saved tasks cannot be read:** if the app settings (`app.json`) or the task queue (`queue.json`) are damaged, POVForge starts with default settings or an empty queue and shows a notice in the sidebar. The old file is never overwritten: it stays in `%LOCALAPPDATA%\povforge`, renamed to `<name>.corrupt-<date>-<time>`; if it cannot be renamed, the app stops saving instead of replacing it. If the list of backed-up CS2 settings is damaged, the app reports it and says where the copies are, without deleting any backup or changing a game file.
- **FACEIT intro shows the plain scoreboard card instead of the match room:** the match-room picture is taken with the Edge or Chrome already on the PC; if that fails, the intro uses the app's own scoreboard card. From v0.27.0 the picture is also taken when Edge passes the session to another process as it starts, and no hidden browser is left running afterwards.
- **CS2/HLAE cannot start:** check that Steam is open, CS2 and anti-cheat clients are closed, and the recording add-on is up to date. A CS2 update can require a newer HLAE.
- **An old demo won't play:** since CS2 1.41.5.5, today's CS2 can't play demos recorded before it. Opening one, the match page says which CS2 version recorded it; demos from CS2 1.39.4.8 to 1.41.4.1 can be converted with **Convert demo** (the reel's match list has the button too). The first conversion downloads the open-source [cs2-demo-upgrade](https://github.com/ChetdeJong/cs2-demo-upgrade) (GPL-3.0, not bundled) from GitHub and uses it only after its SHA-256 matches. The converted copy is kept in `%LOCALAPPDATA%\povforge\upgraded-demos`, with the same rounds and ticks. Keep the original for match analysis. CS2 plays the converted copy automatically. Its author notes the result is not guaranteed to be exact. From the command line: `povforge upgrade-demo FILE...`. Demos older than 1.39.4.8 can't be converted.
- **Reference link fails:** save the video yourself if permitted, then select the local file.
- **Low disk space** can be reclaimed by cleaning recording plans, positions, inputs and raw takes. Saved match-list analysis and published videos' round, kill, death and replay markers remain available. Recording again rebuilds the footage. Store your original demos outside the work-files directory.
- **A compressed demo is refused:** `.dem.gz`, `.dem.bz2` and `.dem.zst` files that would unpack to more than 8 GB are not CS2 demos and are not unpacked, so a damaged or hostile file cannot fill the disk.
- **Starting PovForge again:** when PovForge is already open, starting it again brings the open window to the front, restored if it was minimized, instead of starting a second copy. Two copies would both watch the matchmaking downloads folder and both run the recording queue. If its window is closed but it is still finishing a recording in the background, its page opens again.
- **Updating.** Choose **Check for updates** or run `PovForge-Setup.exe` from the release page. Upgrading an older installation to 1.4.1 requires the full installer once to replace the previous uninstall log. Extract portable builds to a fresh folder. Wait for recording, video checks and demo inspection to finish before updating.
- **Checks and conflicts.** Incremental updates require a locked GitHub release, an independently verifiable file manifest and an eligible installation. Otherwise the app checks the full installer's SHA-256. It will not run an installer without a verified checksum. An incremental update stops if a personal file conflicts with an incoming file. Save the conflicting file elsewhere before retrying. The full installer replaces matching program files, so keep personal files outside the program folder.
- **Uninstalling.** Open **Settings → Apps** in Windows. The new uninstaller follows its installation log and leaves other files in the installation folder. Videos, settings and caches are kept. Some files added by later incremental updates may remain. See the [privacy notice](privacy.md).

## Optional: source installation and command line

The Windows download is the easiest starting point. For source installation, install Python 3.11+ and Git, then run:

```powershell
python -m pip install git+https://github.com/Chester-chs/CS2-povforge
povforge setup
povforge doctor
povforge gui
```

Useful commands:

```powershell
povforge inspect match.dem.zst
povforge run match.dem.zst donk --rounds 1-2
povforge run match.dem.zst donk --rounds 1-2 --placeholder
povforge reel reel.json
povforge restore-settings
```

The player can be a Steam ID or part of a name. `--placeholder` uses test pictures without starting CS2; it does not create gameplay footage. Only use `restore-settings` after CS2 and the recording process have exited. See [config.example.toml](../config.example.toml) for advanced configuration.

Example `reel.json`:

```json
{
  "title": "My kills",
  "items": [
    {"demo": "match.dem", "steamid": "YOUR_STEAM_ID", "round": 1, "mode": "kill_events"}
  ]
}
```

Modes are `kills` (traditional highlights, the default), `kill_events`, `kills_deaths`, `duel` and `coop`. A duel takes an `opponent` Steam ID. For an automatic clutch set `auto_director` to `true`, use the participant Steam IDs for that round, and leave `teammate` empty for a solo clutch. For manual pair editing, supply `teammate` and optional `switches` as pairs of absolute demo tick and target Steam ID. Use one content mode per reel. To skip more than 10 seconds without a kill, add `"effects": {"skip_quiet": true}` beside `title`.

### Working on the code

Every push to `main` and every pull request runs Ruff and the whole test suite on Windows with Python 3.11 and 3.12 (`.github/workflows/ci.yml`). The tests use a stand-in for the game and never start CS2. To run the same checks from a clone:

```powershell
python -m pip install -e . pytest ruff
ruff check .
python -m pytest -q
node tests/director_sim.js
```

The version is declared once, in `povforge/__init__.py`.

Where things are:

- `povforge/gui/server.py` is the local web server, the recording queue and the requests the page makes. Saved settings are in `gui/prefs.py`, the match-library scan in `gui/demos.py` and updates in `gui/updater.py`.
- `povforge/cut_rules.py` holds the numbers that decide what a cut contains (seconds around a kill, what counts as a highlight). The recording side uses them and the page receives the same ones with `/api/state`.
- `povforge/gui/static/text.js` holds every text the page shows, in Chinese and English; both must have the same keys. `app.js` is the page itself.

## Credits and license

Built with [demoparser2](https://github.com/LaihoE/demoparser), [HLAE](https://github.com/advancedfx/advancedfx), FFmpeg and radar data from [cs2-map-icons](https://github.com/MurkyYT/cs2-map-icons). HLAE launch settings reference [CS Demo Manager](https://github.com/akiver/cs-demo-manager). See [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).

An independent project, not affiliated with Valve, FACEIT or HLTV. Counter-Strike 2 and its maps belong to Valve Corporation. Distributed under the [MIT license](../LICENSE).
