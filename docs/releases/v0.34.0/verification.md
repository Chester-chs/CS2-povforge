# v0.34.0 verification

Published 2026-12-09T10:06:49Z from d9c9281 via workflow 48276057579 (749 passed,
70 skipped, then 44 passed in the packaged checks). The push was checked by CI run
48275133861 on its first attempt: Ruff, and 749 passed / 70 skipped on Python 3.11 and on
3.12. The skipped tests need Edge or Chrome, FFmpeg or fontTools, which the runners do not
have.

On the owner's PC, where they exist, the whole suite on Python 3.12 gave 818 passed and
1 failed: tests/test_theme_text.py measured the primary button of the about page at a
contrast of 4.13 right after switching to the dark theme with the blue accent, because
look.css had added the background colour to the buttons' transition, so the colour was still
on its way from the light blue. look.css no longer transitions the background colour (a theme
change showed the same faint moment to the eye), the test's accent list names white instead of
graphite, and that file with the appearance and font tests then gave 8 passed. An earlier run
had stopped tests/test_auto_mm.py on the phrase "你不需要自己打开 CS2", shortened to "不用你打开
CS2"; the test was changed with it. Ruff and node tests/director_sim.js passed.

Assets, with the digests GitHub reports:

- PovForge-Setup.exe, 142736243 bytes, sha256 743a57457d57828e487cc29f425368cc9d4cc65927c9de3bccd2d686b8176c8a
- PovForge-windows.zip, 222029666 bytes, sha256 1acce54a01b22189332d269233e2f676a69d9e58e30a33d540c84487bcbb042b
- SHA256SUMS.txt, 172 bytes. Its two lines equal the digests above:
  updater._published_sha256("v0.34.0", ...) run from the source reads both, and
  updater.latest_release() reads version 0.34.0, the setup digest and the notes from the
  first Chinese bullet on (the 0.33.1 sheet drops the title line).

The installer is 2.17 MB larger than v0.33.1's: the two font files.

Contents: see packaging/RELEASE_NOTES.md at this commit (rounds of part demos, the music
list, the white accent, liquid-glass presses, the bundled Chinese font, shorter texts and the
Chinese README).

Checks on the owner's demos (load_demo and inspect_demo from the source, state in a temporary
folder): falcons-vs-gamerlegion-m1-nuke-p1 now has 12 rounds and 10 players (its player table
is empty), the scoreboard 7:5 and NiKo 12 kills, where the page showed "0:00 · 0 段";
m2-mirage-p1 has 4 rounds at 4:0 (was 0 rounds and 0:0; it ends in begin_new_match after its
last round), and m2-mirage-p2 goes on from 4:0 to 13:6, 4 + 15 = 19 rounds. m1-nuke-p2,
m2-mirage-p2 and falcons-vs-100-thieves-m1-cache are unchanged (Cache: 17 rounds, 121 events).
Two FACEIT demos among the owner's 26 saved inspections had the same empty player table; their
files are no longer on the PC, so they were not read again.

The font: packaging/subset_font.py made NotoSansSC-Medium.subset.woff2 (1068888 bytes) and
NotoSansSC-Bold.subset.woff2 (1080188 bytes), 7098 characters each, from NotoSansSC[wght].ttf
of google/fonts (17772300 bytes, sha256 a3041811a78c361b1de50f953c805e0244951c21c5bd412f7232ef0d899af0da);
every CJK character of the page is in both. In headless Edge both faces load, and at twice the
pixel density the Chinese text is a weight heavier than Microsoft YaHei with clean edges; the
text stroke tried first blurred it and was dropped. A press scales a button to 0.96 and, with
reduced motion, not at all. The white accent was looked at in light and dark. README
screenshots come from the fake API of the workspace tests at twice the pixel density. The
GitHub description is in both languages.

Not checked: the page inside the WebView2 window and a recording. No CS2 or HLAE launch.

In-app update: on 2026-12-09 at 10:26 local time the owner's installed copy, started as
0.33.1, found 0.34.0 on its own at start-up and showed "更新到 0.34.0". Its update sheet, drawn
by 0.33.1, had all 1142 characters of the notes, no "#" and no title line, and four bullets
in each language with the last English one whole: the check the v0.33.1 record could not
make yet (these notes have no "###" headings to drop). The update went from 0.33.1 to 0.34.0
(update.log: 17 files replaced, 0 removed). The app restarted with its native window as the
only PovForge process; its page reports 0.34.0, both "PovForge SC" faces load, and the
owner's saved graphite accent came back as white. Read through the installed app's
/api/inspect (33 s), falcons-vs-gamerlegion-m1-nuke-p1 has 12 rounds at 7:5, NiKo 12 kills
([3,0,0,0,1,2,1,2,2,1,0,0]) and every player 12 per-round entries.
