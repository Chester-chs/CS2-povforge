# v0.34.1 verification

Published 2026-12-09T11:29:22Z from 82f1f2b via workflow 48290219909 (749 passed,
70 skipped, then 44 passed in the packaged checks). The push was checked by CI run
48289320130 on its first attempt: Ruff, and 749 passed / 70 skipped on Python 3.11 and on
3.12. The skipped tests need Edge or Chrome, FFmpeg or fontTools, which the runners do not
have.

On the owner's PC, where they exist, the whole suite on Python 3.12 gave 818 passed and
1 failed: tests/test_glass.py found the match list no longer showed the light behind it in
the light theme (a channel moved by 15 or less when the field behind changed from #203040 to
#e0c0a0), because the sheet tint had been raised to a white of .84. At .78 the sheets are
still see-through and still look white; test_glass.py with the appearance and contrast tests
then gave 9 passed, and tests/test_project_config.py with tests/test_gui.py 45 passed after
the version was raised. Ruff and node tests/director_sim.js passed.

Assets, with the digests GitHub reports:

- PovForge-Setup.exe, 142732156 bytes, sha256 ef883f0798ff1ccb0e37c9f61eb68761a2dd552266316bab2a30b998933aab5d
- PovForge-windows.zip, 222030357 bytes, sha256 4ade62dab7612adffad99751c446c994c2d1cd4929a2e70a6c9730a4349705a9
- SHA256SUMS.txt, 172 bytes. Its two lines equal the digests above:
  updater._published_sha256("v0.34.1", ...) run from the source reads both, and
  updater.latest_release() reads version 0.34.1, the setup digest and the notes (589
  characters, four bullets, no "#").

Contents: see packaging/RELEASE_NOTES.md at this commit (a brighter light theme and a white
accent that differs from the blue one).

Checks: the owner chose the look from side-by-side screenshots taken in headless Edge with
the fake API of the workspace tests and the owner's settings (light theme, glass
transparency 40%): 0.34.0 against the new light theme on the match list and the settings
page, the white accent's switches on the saving page, and the dark theme, unchanged. Two
versions of the white accent were shown and dropped on the way: black and white fills ("too
heavy") and white fills with blue marks (too close to the blue accent). README screenshots
were taken again with the new light theme.

Not checked: the page inside the WebView2 window, a recording, and the in-app update to
0.34.1. No CS2 or HLAE launch.
