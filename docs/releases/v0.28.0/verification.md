# v0.28.0 verification

Published 2026-12-07T17:31:08Z from 9892c6d via workflow 47877956291 (644 passed,
60 skipped, then 44 passed in the packaged checks). This was the first run of
windows-app.yml with actions/checkout@v7, actions/setup-python@v7 and
actions/upload-artifact@v7. The push was checked by CI run 47876905498: Ruff, and
644 passed / 60 skipped on Python 3.11 and on 3.12. The skipped tests need Edge or
Chrome, or FFmpeg, which the runners do not have. On the owner's PC, where both
exist, 704 passed on Python 3.12 before the version number was changed.

CI run 47874887280, for 29fbc5a, failed twice on Python 3.11 only: a preview folder
left behind by a test was collected during tests/test_camera.py, which turns the
resulting ResourceWarning into an error. 9892c6d adds tests/conftest.py, which closes
those folders with the test that made them; nothing in the app changed between the
two commits.

Assets, with the digests GitHub reports:

- PovForge-Setup.exe, 140520079 bytes, sha256 60cd6aa135fecd6e03823019a522d8e776b808849b7c30937924262fe7b416bb
- PovForge-windows.zip, 219795907 bytes, sha256 636fa1ee8c668a8c1ca23ee0ebe54dea0cf1120507b1a2d444a3a763962e3261
- SHA256SUMS.txt, 172 bytes. Its two lines equal the digests above, and
  updater._published_sha256("v0.28.0", "PovForge-Setup.exe") and updater.latest_release()
  run from the source read the same digest and version 0.28.0 from the release.

Contents: see packaging/RELEASE_NOTES.md at this commit (the glass transparency slider
and the lifted row when matches are reordered).

Checks: unit and HTTP tests with a stand-in game; browser tests with the real Edge on
the owner's PC, including screenshots of the slider at 0 and 80 percent and of a row
while it is dragged, in both themes. The drag was driven by synthetic pointer events;
nobody had dragged a row by hand in the app window when this was written, and the
in-app update to this version had not been run yet. No CS2 or HLAE launch: behaviour
in the real game is unverified.
