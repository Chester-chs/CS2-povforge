# v0.35.1 verification

Published 2026-12-09T14:14:30Z from e94207b via workflow 48319464615 (747 passed,
62 skipped, then 44 passed in the packaged checks). The push was checked by CI run
48318326572 on its first attempt: Ruff, and 747 passed / 62 skipped on Python 3.11 and on
3.12. The skipped tests need programs the runners do not have, such as FFmpeg.

On the owner's PC (Python 3.12, with Edge, FFmpeg and fontTools) the whole suite gave 809
passed, with the version already raised. Before that, tests/test_update_wait.py with the
updater, input-limit and theme tests gave 78 passed; Ruff passed.

Assets, with the digests GitHub reports:

- PovForge-Setup.exe, 142741162 bytes, sha256 677b23343f1bef91bd3e21cd941698f98cbb1c2889aee78e39719ce3dbb7fba8
- PovForge-windows.zip, 222013109 bytes, sha256 5fddadf3e12692db1b1bcc5c12e1b3639b9a43100794ea148614e8db09c76333
- SHA256SUMS.txt, 172 bytes. Its two lines equal the digests above:
  updater._published_sha256("v0.35.1", ...) run from the source reads both, and
  updater.latest_release() reads version 0.35.1, the setup digest and the notes (288
  characters, two bullets, no "#").

Contents: see packaging/RELEASE_NOTES.md at this commit (the update sheet says whether it
waits for a recording, a check of a finished video or a demo being read).

Checks: tests/test_update_wait.py covers the updater keeping the reason in its status (a
plain True counting as a recording, a new check clearing it), the order in which the app
names what an update would interrupt, and the sheet's Chinese and English lines for each
reason, the general line for an unknown one and the old line when nothing is busy. The
note under the install button while a job runs still reads "正在录制，录完再更新。"
(tests/test_theme_text.py checks its contrast).

Not checked: the sheet with a real reason in the owner's app; a recording. No CS2 or HLAE
launch.

In-app update: on 2026-12-09 at 16:20 local time the owner's installed copy had been
running as 0.35.0 since 13:18, so its own look for updates, made at start, had found
nothing newer. The page was left a few seconds first, so that it was no longer reading
demos (the job idle, the only task in the queue done), and then "检查更新" in a browser tab
on the app's local page showed "PovForge 0.35.1 可以更新了" with the Chinese bullet whole and
no "#". The update downloaded only the changed files (about 1 MB) and went from 0.35.0 to
0.35.1 on the first try (update.log: 9 files replaced, 0 removed). The app restarted with
its native window as the only PovForge process (16:20:22); its page reports 0.35.1 and has
the four new waiting lines, and the queue kept its finished task.
