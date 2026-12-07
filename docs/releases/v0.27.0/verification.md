# v0.27.0 verification

Published 2026-12-07T15:36:52Z from f9e5fff via workflow 47854485975 (643 passed,
60 skipped, then 44 passed in the packaged checks). The push itself was checked by
CI run 47853511095: Ruff, and 643 passed / 60 skipped on Python 3.11 and on 3.12.
The skipped tests need Edge or Chrome, or FFmpeg, which the runners do not have.
On the owner's PC, where both exist: 703 passed on Python 3.11; on 3.12, 702 passed
and the native-window size probe (tests/test_native_window.py) failed once in the
full run and passed when run again by itself, as it had once before on 2026-12-07.

An earlier v0.27.0 run (47738977826) was cancelled at the owner's request before it
published anything.

Assets, with the digests GitHub reports:

- PovForge-Setup.exe, 140546182 bytes, sha256 815f79d464eccd5cad8f1863cdbdcbb54ce1fa9ced80c485e81364b3a43db846
- PovForge-windows.zip, 219793175 bytes, sha256 3504a67ec34a368ca7caa8888f0db09d20242d22b649777f09cc5fc6ec8eb6a2
- SHA256SUMS.txt, 172 bytes: the first release with this file. Its two lines equal the
  digests above, and updater._published_sha256("v0.27.0", "PovForge-Setup.exe") run from
  the source reads the same value from the release.

In-app update on the owner's PC, from the installed v0.26.4: update.log records
"2026-12-07T15:39:28 update to 0.27.0: waiting for PovForge to close" and, four
seconds later, "updated to 0.27.0: 26 file(s) replaced, 0 removed" (the incremental
path, not the full installer). The app reopened; its /api/state then reported
version 0.27.0 with cut_rules, its page loaded text.js before app.js, and
/api/update/check answered "current". The full-installer path and the SHA256SUMS.txt
fallback were not exercised by this update.

Contents: see packaging/RELEASE_NOTES.md at this commit and the "v0.27.0" section of
HANDOFF.md (unreadable state files are kept, limits on inputs and checked installers,
push and pull-request CI, the split of gui/server.py, cut_rules.py, text.js, the intro
date on Python 3.11 and the Edge hand-over in cdp.Browser).

Checks: unit and HTTP tests with a stand-in game; browser tests with the real Edge on
the owner's PC; render tests with real FFmpeg there. No CS2 or HLAE launch: behaviour in
the real game is unverified.
