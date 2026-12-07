# v0.29.0 verification

Published 2026-12-07T23:12:59Z from 889bef2 via workflow 47940190518 (699 passed,
60 skipped, then 44 passed in the packaged checks). The push was checked by CI run
47939325153: Ruff, and 699 passed / 60 skipped on Python 3.11 and on 3.12. The
skipped tests need Edge or Chrome, or FFmpeg, which the runners do not have.

On the owner's PC, where both exist, the whole suite on Python 3.12 gave 758 passed
and 1 failed. The failure was tests/test_editor_browser.py, which waits 15 s for the
editor's "Preview switch" render. While another program on the PC was recording the
screen with FFmpeg, that render took 15 to 17 s, on this commit and on 66bf71a
alike, so the wait ran out; the test then passed twice on its own. Nothing in the
editor changed in this version. tests/test_library_player_browser.py, which first
failed in that run, expected the old one-shot length and was updated to the new rules
(0 to 23 s) before the commit.

Assets, with the digests GitHub reports:

- PovForge-Setup.exe, 140537781 bytes, sha256 d17ef13010cc1fe04901cfb7f558a0b2f1b1e0415b1ea3749172493aee2a96be
- PovForge-windows.zip, 219822617 bytes, sha256 084612cf2b91626c2f3d0a9752f1848868ed7160b711cb0bf584995b90533abe
- SHA256SUMS.txt, 172 bytes. Its two lines equal the digests above:
  updater._published_sha256("v0.29.0", ...) run from the source reads both, and
  updater.latest_release() reads version 0.29.0 and the setup digest from the release.

Contents: see packaging/RELEASE_NOTES.md at this commit (music recommended from the
library and free music found online, each with its own switch; Kill POV first shot
opened 10 s before the first kill, last shot kept 8 s after the last kill, and cuts
that follow a death up to 2 s after the planned cut).

Checks: unit and HTTP tests with a stand-in game and stand-in Openverse replies; the
new cut rules with planned ticks and fake recordings, including shots joined across
matches, a video of one shot, a death right after the cut and a first kill near the
round start, where the page's estimate and the recording side give the same shots;
browser tests with the real Edge on the owner's PC, with screenshots of the music
panel in both themes. Openverse search was tried live from the source, and one
result was opened only as far as its headers (audio/mpeg, about 4.5 MB); no track
was downloaded in full, and the preview player was not tried inside the app window.
The in-app update to this version had not been run when this was written. No CS2 or
HLAE launch: behaviour in the real game is unverified.
