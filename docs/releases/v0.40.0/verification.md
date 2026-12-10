# v0.40.0 verification

Published 2026-12-10T18:58:39Z from e33abb2 via workflow 48619560296 (854 passed, 66 skipped, then
44 passed in the packaged checks). The packaged smoke test listed 13 assistant tools as 0.40.0 over
the CLI, MCP stdio and http://127.0.0.1:18799/mcp, and the in-app chat check printed "Assistant OK:
OpenAI format and Claude, key sealed and removed". The push was checked by CI run 48619559598: Ruff,
and 854 passed / 66 skipped on Python 3.11 and on 3.12.

The first release run (48617310888, from de20d5b) stopped at the smoke test: windows-app.yml and
packaging/mcp_check.py still expected 12 tools, and add_lyrics makes 13. e33abb2 counts 13 there and
in both guides' chat sections; the run from it passed.

Assets, with the digests GitHub reports:

- PovForge-Setup.exe, 153252766 bytes, sha256 1ac3bd3d4b98602a04ebc734625290477cda0b0c9787fc3c586df7e52549c16a
- PovForge-windows.zip, 242787823 bytes, sha256 d0133ddd50b8191e9808edccce4330ff0c9dff1edbbf2e8a1cc8a3eb914ac34c
- SHA256SUMS.txt, 172 bytes, sha256 08fd6998aab0a78e6049edd83636aa66e289f2ad440f17f63df862441eb5654d

Contents: see packaging/RELEASE_NOTES.md at this commit (AI lyric recognition on this PC with
whisper.cpp, and the assistant's add_lyrics tool).

Checks on the owner's PC: the whole suite on the branch before it was moved onto v0.39.0 (883 passed),
then the lyrics, assistant, MCP, lead-in, event-reel and config tests on top of v0.39.0 (116 passed)
and Ruff. The real engine: lyric_asr.install() downloaded whisper.cpp b5907 and both models, each
matching its pinned SHA-256 (27 s), and recognised Windows' synthetic speech of a public-domain rhyme
in 14-22 s for 28 s of sound, every line right and timed to the speech. lyric_video.add_to_video on
synthetic material: the song was found 3.2 s into the video, and the recognised lines were burned in
at their times above the HUD area. The lyrics sheet's "AI 识别" was driven in Edge with stand-in
answers (download asked first, the job followed, the lines in the editor).

A review before the release (code-reviewer agent) found nothing critical; fixed from it: FFmpeg's
errors go to a file and every FFmpeg and whisper run has a time limit; recognition and the encode run
below normal priority and are refused while a recording runs; one job per video and the output name
reserved at once; non-AAC/MP3 sound is encoded for MP4; the subtitle is found by its plain name from
FFmpeg's working folder; the chat's confirmation names the folder and the song; status lists the
latest video jobs. Left: a running recognition can't be cancelled from the sheet.

Not checked: recognition of a real song (none was used, by design: no copyrighted lyrics were fetched
or produced while building this); add_lyrics through a real model; GPU builds of whisper.cpp (only the
CPU build is offered).
