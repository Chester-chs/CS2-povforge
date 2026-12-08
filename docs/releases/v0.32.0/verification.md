# v0.32.0 verification

Published 2026-12-08T18:08:14Z from 7d4a14d via workflow 48124676088 (725 passed,
69 skipped, then 44 passed in the packaged checks). The push was checked by CI run
48122719304, attempt 2: Ruff, and 725 passed / 69 skipped on Python 3.11 and on 3.12.
In attempt 1 the Python 3.12 job failed in tests/test_music_browser.py at its first
step, waiting 15 s for the fake library to appear in headless Edge; that step and the
page code behind it are unchanged here, the same commit passed on 3.11 and on the
owner's PC, and the rerun of the failed job passed. The skipped tests need Edge or
Chrome, or FFmpeg, which the runners do not have.

On the owner's PC, where both exist, the whole suite on Python 3.12 gave 794 passed.
Ruff and node tests/director_sim.js passed.

Assets, with the digests GitHub reports:

- PovForge-Setup.exe, 140554833 bytes, sha256 bba5147238d24b6a73293ed7f63c31a1683a7c82c527ce0288bb18cf75206243
- PovForge-windows.zip, 219870195 bytes, sha256 fc3ab7fbfacf561c1637646b8cb5f4ab6dd9b59e8f43884d227641765e904c9d
- SHA256SUMS.txt, 172 bytes. Its two lines equal the digests above:
  updater._published_sha256("v0.32.0", ...) run from the source reads both, and
  updater.latest_release() reads version 0.32.0 and the setup digest from the release.

Contents: see packaging/RELEASE_NOTES.md at this commit (the zoomed-centre layout for
vertical videos and finding the radar in recordings).

Checks: find_radar on two reels the owner made today with the native radar (karrigan,
kyousuke): (5, 4, 389, 292) at 1080p, in about 6 s for a whole 4-minute video; on a
synthetic recording with a still panel over changing noise it finds the panel, and on
one without a panel it finds none. A 12 s excerpt of the karrigan reel was converted
with the zoomed layout in the scratch folder and looked at: title and maps/kills line,
the radar on the left and the framed kill feed on the right of the row above the
square, the team bar, health and ammo in the square. The page's format section was
checked in headless Edge. Not checked: a player whose radar scale differs a lot from
these two, and the page inside the WebView2 window. No CS2 or HLAE launch.

In-app update: on 2026-12-08 at 18:23 local time the owner's installed copy, started as
0.31.1, found 0.32.0 on its own at start-up and showed "更新到 0.32.0" in the sidebar. The
update was started from that button, in a browser tab on the app's local page, and went
from 0.31.1 to 0.32.0 (update.log: 14 files replaced, 0 removed). The app restarted as
0.32.0 with its native window, as the only PovForge process.
