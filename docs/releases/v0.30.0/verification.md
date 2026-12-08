# v0.30.0 verification

Published 2026-12-08T11:54:34Z from c2dbcec via workflow 48051877285, attempt 2
(706 passed, 61 skipped, then 44 passed in the packaged checks). Attempt 1 stopped
before packaging and published nothing: tests/test_multi_match.py::
test_twenty_matches_from_sidebar_to_recording_requests waited 8 s for the queue
button after twenty stand-in inspections and ran out of time on the runner. That
test and the page code it drives were not changed in this version; the same commit
passed it in CI and on the owner's PC, and the rerun of the failed job passed.

The push was checked by CI run 48051128941: Ruff, and 706 passed / 61 skipped on
Python 3.11 and on 3.12. The skipped tests need Edge or Chrome, or FFmpeg, which the
runners do not have. On the owner's PC, where both exist, the whole suite on Python
3.12 gave 766 passed and 1 failed before the commit: tests/test_music_browser.py
cleared its list of sent requests while a delayed reel settings save from its own new
lyrics steps was still pending. The test now cancels that save first and passed three
times in a row on its own.

Assets, with the digests GitHub reports:

- PovForge-Setup.exe, 140579570 bytes, sha256 cea68e71b75b8fc96f7b8375ebad678517dfd5b4131e4f6a9649d500a0982517
- PovForge-windows.zip, 219842989 bytes, sha256 c9f8a62c5b6c96cc8f5c1ce682f905a681991603caea2e8adc541b357be370eb
- SHA256SUMS.txt, 172 bytes. Its two lines equal the digests above:
  updater._published_sha256("v0.30.0", ...) run from the source reads both, and
  updater.latest_release() reads version 0.30.0 and the setup digest from the release.

Contents: see packaging/RELEASE_NOTES.md at this commit (timed lyrics with optional
LRCLIB lookup and MyMemory translation, clearer liquid glass, the title on the window
background, matching sidebar and workspace outlines, and the Kill POV help line).

Checks: lyrics parsing, timing, ASS output and FFmpeg renders (including a folder
name with an apostrophe, brackets and a comma) with stand-in replies for LRCLIB and
MyMemory; neither service was called live. Glass, window frame and panel outlines in
headless Edge with screenshots in both themes at 0, 40 and 80 percent; the sidebar
renders within 2/255 per pixel of v0.29.0 at 1260x820. Not checked in the native
WebView2 window. No CS2 or HLAE launch: behaviour in the real game is unverified.

In-app update: the owner's installed copy went from 0.29.0 to 0.30.0 on 2026-12-08 at
12:09 local time (update.log: 22 files replaced, 0 removed; app.log: 0.8 MB) and
restarted as 0.30.0. A screen capture of its native window showed "PovForge 0.30.0"
under the sidebar and the new title bar and panels; the app was not otherwise used.
