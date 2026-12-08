# v0.31.1 verification

Published 2026-12-08T16:31:16Z from 57a34d2 via workflow 48104684064 (723 passed,
67 skipped, then 44 passed in the packaged checks). The push was checked by CI run
48103595180: Ruff, and 723 passed / 67 skipped on Python 3.11 and on 3.12. The
skipped tests need Edge or Chrome, or FFmpeg, which the runners do not have.

A release of 575e7a8 alone (the single-instance fix) was stopped before it was built:
its CI run 48095904034 failed once on Python 3.11 in
test_workspace_browser::test_workspace_setup_match_reel_search_and_layout, which waits
for the glass slider's save. The cause was a real race in savePrefs (two full saves at
once, the older one stored and answered last), fixed in 57a34d2 and released together.

On the owner's PC, where browsers and FFmpeg exist, the whole suite on Python 3.12 gave
789 passed and 1 failed for 57a34d2: tests/test_recording_trial.py::
test_finished_trial_plays_through_the_private_sample_handle hit WinError 32 (the sample
file was in use by another process) and passed three times on its own afterwards. Ruff
and node tests/director_sim.js passed. The settings test that had failed on CI passed
five times in a row after the fix.

Assets, with the digests GitHub reports:

- PovForge-Setup.exe, 140586760 bytes, sha256 87ae5b947e8829dd2dfdde4edcab24d3467048930ebb704f8d0c5386cd939039
- PovForge-windows.zip, 219863050 bytes, sha256 929aa537ad2cfe2fafee00e39cc212e22b3dcae338e43fe67d05279a3d014bae
- SHA256SUMS.txt, 172 bytes. Its two lines equal the digests above:
  updater._published_sha256("v0.31.1", ...) run from the source reads both, and
  updater.latest_release() reads version 0.31.1 and the setup digest from the release.

Contents: see packaging/RELEASE_NOTES.md at this commit (one PovForge at a time, and
settings saved one request at a time).

Checks: tests/test_single_instance.py with a real mutex and a minimized tkinter window
that comes back; the app started from source twice with a separate state folder, where
the second start exited in under a second and the first window became the foreground
window; tests/test_prefs_saves.py answering two waiting saves newest-first. No CS2 or HLAE launch.

In-app update: on 2026-12-08 at 17:12 local time the owner's installed copy went from
0.31.0 to 0.31.1 (update.log: 7 files replaced, 0 removed) and restarted as 0.31.1. The
update was started from the app's own dialog, opened in a browser tab on the app's
local page because another session held the screen. Then, with its window minimized,
PovForge.exe was started again: that second start exited after 0.4 s, app.log says
"PovForge is already open: showing its window.", the first window was restored and
became the foreground window, and only one PovForge process was running.
