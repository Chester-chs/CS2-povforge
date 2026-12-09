# v0.35.0 verification

Published 2026-12-09T12:59:28Z from 7426724 via workflow 48305444109 (741 passed,
62 skipped, then 44 passed in the packaged checks). The release commit 354fb65 went first:
its CI run 48302222890 passed Ruff and Python 3.11 (741 passed / 62 skipped) but failed one
test on 3.12. In the new dropdown test the list scrolled back to its top in a `$nextTick`
timer after the test had measured where to click, so the click on a remove button landed on
another track. 7426724 settles the dropdown in a microtask right after Alpine's update, and
its CI run 48304537779 passed on the first attempt: Ruff, and 741 passed / 62 skipped on
Python 3.11 and on 3.12. The skipped tests need programs the runners do not have, such as
FFmpeg.

On the owner's PC (Python 3.12, with Edge, FFmpeg and fontTools) the whole suite gave 803
passed before the version was raised. After that, the tests of the files edited during that
run and the release checks (17 files, among them tests/test_project_config.py and
tests/test_gui.py) gave 166 passed and 1 failed:
tests/test_recording_trial.py::test_finished_trial_plays_through_the_private_sample_handle
raised PermissionError when it deleted the sample right after the local server had sent it,
while Windows still held the file. It passed alone three times and with its whole file
twice; the test is older than this release. Ruff and node tests/director_sim.js passed.
After the fix, tests/test_music_browser.py passed 18 runs in a row. Under artificial load
(three runs at once, twelve runs) one run failed because the page's editor.js did not load
(every editor binding reported "not defined"), an effect of the overloaded test server, not
of this release; the remove-button failure did not come back.

Assets, with the digests GitHub reports:

- PovForge-Setup.exe, 142704808 bytes, sha256 4eab7194f197558aa4a515a323a4af45da97210220b764680c520908cd70ea85
- PovForge-windows.zip, 222012588 bytes, sha256 c1d95532cf0a3b6defd105e449c3bb50b0ad408e35de98694c86f81877e095bc
- SHA256SUMS.txt, 172 bytes. Its two lines equal the digests above:
  updater._published_sha256("v0.35.0", ...) run from the source reads both, and
  updater.latest_release() reads version 0.35.0, the setup digest and the notes (817
  characters, four bullets, no "#").

Contents: see packaging/RELEASE_NOTES.md at this commit (the music library as a dropdown;
vertical videos removed).

Checks: the dropdown was driven in headless Edge with the fake API of the workspace tests
and real mouse and key events (tests/test_music_browser.py). Closed, twelve tracks take one
row. Opened, the list lies over the page, scrolls inside at most 340 px, ends above the
bottom toolbar and takes the clicks over the page below it. The search box narrows the list
and Enter picks the first match; the arrow keys, Enter, Escape, a click outside and the
focus leaving work as described in docs/guide.zh-CN.md; removing a track keeps the list
open. A finished recommendation opens it on the ranking without moving the focus, and does
not pull back a page scrolled elsewhere. Screenshots in the light and the dark theme were
sent to the owner. Settings, presets and queued tasks with the old vertical keys still load
(tests/test_effects.py, tests/test_queue_recovery.py).

Not checked: the page inside the WebView2 window and a recording. No CS2 or HLAE launch.

In-app update: on 2026-12-09 at 13:17 local time the owner's installed copy had been
running as 0.34.1 since 11:32, and "检查更新" was used in a browser tab on the app's local
page. The sheet, drawn by 0.34.1, read "PovForge 0.35.0 可以更新了" with the two Chinese
bullets whole and no "#". The first "更新并重新打开" was refused with "正在录制，录完再更新。"
although nothing was recording: the job was idle, the only task in the queue was done, and
no CS2, HLAE or FFmpeg process was running, but the freshly opened page was scanning the
demo folder ("正在扫描…"), and the updater counts that as busy, as it does a check of a
finished video. The busy text names only recording. Once the scan had finished, the second
try went from 0.34.1 to 0.35.0 (update.log: 19 files replaced, 1 removed). The app
restarted with its native window as the only PovForge process (13:18:20); its page reports
0.35.0, has the music dropdown (the owner's library holds 3 tracks) and no video format
section.
