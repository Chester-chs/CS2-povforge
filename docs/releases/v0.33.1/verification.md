# v0.33.1 verification

Published 2026-12-08T21:34:29Z from cf46710 via workflow 48164576104 (737 passed,
69 skipped, then 44 passed in the packaged checks). The push was checked by CI run
48163387349 on its first attempt: Ruff, and 737 passed / 69 skipped on Python 3.11 and
on 3.12. The skipped tests need Edge or Chrome, or FFmpeg, which the runners do not have.

On the owner's PC, where both exist, the whole suite on Python 3.12 gave 806 passed.
Ruff and node tests/director_sim.js passed.

Assets, with the digests GitHub reports:

- PovForge-Setup.exe, 140568775 bytes, sha256 870019c30300fea1ecdd5c982032a6d029914f6924f9f4c443a9fd88e0087308
- PovForge-windows.zip, 219872989 bytes, sha256 45f2a509f1a35456bc80841508e1ed5afb0d327fc23b766ba5ef258a1cc45a4f
- SHA256SUMS.txt, 172 bytes. Its two lines equal the digests above:
  updater._published_sha256("v0.33.1", ...) run from the source reads both, and
  updater.latest_release() reads version 0.33.1 and the setup digest from the release.

Contents: see packaging/RELEASE_NOTES.md at this commit (the update sheet's notes as
plain text in both languages).

Checks: updater._plain_notes on the v0.33.0 notes now gives all 1005 characters (before:
831 of 1034, without the last two English bullets), with no heading marks and no title
line. The page's notesText, run in node on that text, gives 7 lines in each language: the
heading as a plain line, then all five bullets. updater.latest_release() run from the
source gets the v0.33.1 notes whole, from the first Chinese bullet to the end of the
English one. Not checked: an installed 0.33.1 showing a later release with headings,
which needs that later release. No CS2 or HLAE launch.

In-app update: on 2026-12-08 at 23:26 local time the owner's installed copy had been
running as 0.33.0 since 20:55, before 0.33.1 was published, and showed no update, so
"检查更新" was used in a browser tab on the app's local page. The sheet read
"PovForge 0.33.1 可以更新了" and, in Chinese, showed the one Chinese bullet with no
heading marks. The 0.33.0 server still passed the title line "## PovForge v0.33.1"
through, so in English that sheet would have shown the line above the English bullet.
The update went from 0.33.0 to 0.33.1 (update.log: 5 files replaced, 0 removed). The app
restarted as 0.33.1 with its native window, as the only PovForge process; its page
reports 0.33.1 and still has the six kill-type chips, and "检查更新" now says 0.33.1 is
the latest version.
