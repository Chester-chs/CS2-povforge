# v0.31.0 verification

Published 2026-12-08T14:12:18Z from 4c1becb via workflow 48077032683 (715 passed,
67 skipped, then 44 passed in the packaged checks). The push was checked by CI run
48075979529: Ruff, and 715 passed / 67 skipped on Python 3.11 and on 3.12. The
skipped tests need Edge or Chrome, or FFmpeg, which the runners do not have.

On the owner's PC, where both exist, the whole suite on Python 3.12 gave 780 passed
and 2 failed. Both failures were tests/test_project_config.py reading the version and
the release notes while they were being changed to 0.31.0 during the run; the file
passed on its own afterwards (with tests/test_vertical_page.py, 9 passed). Ruff and
node tests/director_sim.js passed.

Assets, with the digests GitHub reports:

- PovForge-Setup.exe, 140564856 bytes, sha256 e40de1f2c09cc3eb67c354926a962233d41d89b8c8a4bcf9fcb92712c35aedab
- PovForge-windows.zip, 219856321 bytes, sha256 ddf2ee26ef8c0b7d3f661e497d65b8455abd8ee5b217b4fe0df6e38740c14743
- SHA256SUMS.txt, 172 bytes. Its two lines equal the digests above:
  updater._published_sha256("v0.31.0", ...) run from the source reads both, and
  updater.latest_release() reads version 0.31.0 and the setup digest from the release.

Contents: see packaging/RELEASE_NOTES.md at this commit (vertical 9:16 reels and
vertical exports from the cut editor).

Checks: tests/test_vertical.py renders with the real FFmpeg (the picture's position
by pixels, the title and lyrics above and below it, markers without links to the
landscape recordings, effects, plain and co-op paths, the catalog and the queue);
tests/test_vertical_page.py drives the reel page in headless Edge and the editor
script in Node. A 10 s excerpt of the owner's m0NESY reel was converted in the
scratch folder and looked at: title and maps/kills line above, the whole picture in
the middle, a blurred copy above and below. That excerpt took about 17 s to encode
vertically with libx264 veryfast. Not checked: a reel recorded in CS2 with the
vertical format chosen, the page inside the WebView2 window, and the in-app update to
this version. No CS2 or HLAE launch.
