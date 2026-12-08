# v0.33.0 verification

Published 2026-12-08T20:32:07Z from b030f7e via workflow 48152754529 (736 passed,
69 skipped, then 44 passed in the packaged checks). The push was checked by CI run
48151775446 on its first attempt: Ruff, and 736 passed / 69 skipped on Python 3.11 and
on 3.12. The skipped tests need Edge or Chrome, or FFmpeg, which the runners do not have.

On the owner's PC, where both exist, the whole suite on Python 3.12 gave 803 passed and
2 failed: the two version checks in tests/test_project_config.py, because the version and
the release notes were raised while that run was going (it had imported 0.32.0 and then
read the notes for 0.33.0). Run again afterwards, that file gave 6 passed, so 805 in all.
Ruff and node tests/director_sim.js passed.

Assets, with the digests GitHub reports:

- PovForge-Setup.exe, 140560695 bytes, sha256 bb9165955723edd415765e9dd6ef86ae1f0c1e8d394193666c7ed7bf7bd34773
- PovForge-windows.zip, 219872877 bytes, sha256 e1b1fdd052b64535a0fca68c69f8c0db4d757473e2efb74ca81b303b5b8d0b22
- SHA256SUMS.txt, 172 bytes. Its two lines equal the digests above:
  updater._published_sha256("v0.33.0", ...) run from the source reads both, and
  updater.latest_release() reads version 0.33.0 and the setup digest from the release.

Contents: see packaging/RELEASE_NOTES.md at this commit (kill-type tags and filters for
reels).

Checks: on a local full match (falcons-vs-100-thieves, Cache, 17 rounds) the recording
details have 121 events, and their kill types equal those of the parsed kills (through
smoke 16, long range 11, wallbang 5, no-scope 1). On five local pro demos with 755 kills
the distance had a median of 17.2 m, p90 33.1 m and p95 38.4 m; 61 kills (about 8%) were
35 m or more, which set LONG_RANGE. tests/test_kill_traits.py runs the page's filter code
in node against the Python selection (reel_events.select_views) on the same events, and
the reel page's kill-type row was checked in headless Edge: each chip shows its count and
choosing Through smoke changes the estimate. A part demo
(falcons-vs-gamerlegion-m2-mirage-p1) has no rounds, with v0.32.0's code as well: it ends
in a match restart (begin_new_match at tick 33123, after its last round) and the match is
counted from the last restart, so it has no events to filter. Not checked: a recording made with a kill-type filter, and the
page inside the WebView2 window. No CS2 or HLAE launch.

In-app update: on 2026-12-08 at 20:55 local time the owner's installed copy, which was
not running, was started as 0.32.0, found 0.33.0 on its own at start-up and showed
"更新到 0.33.0" in the sidebar. The update was started from that button, in a browser tab
on the app's local page, and went from 0.32.0 to 0.33.0 (update.log: 16 files replaced,
0 removed). The app restarted as 0.33.0 with its native window, as the only PovForge
process, and its page has the six kill-type chips. The update dialog showed the notes'
"###" heading marks as written: `notesText` turns "- " into bullets but leaves headings.
