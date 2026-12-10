# v0.39.0 verification

Published 2026-12-10T18:28:35Z from 80473ff via workflow 48613729566 (839 passed, 62 skipped,
then 44 passed in the packaged checks; MCP over stdio and over http://127.0.0.1:18799/mcp
answered with 12 tools as 0.39.0, and the in-app chat check printed "Assistant OK: OpenAI
format and Claude, key sealed and removed"; the installer test installed it with its
shortcuts). The push was checked by CI run 48613730300: Ruff, and 839 passed / 62 skipped on
Python 3.11 and on 3.12 (37 more than 0.38.0: tests/test_lead_in.py and the new reel cases).

Assets, with the digests GitHub reports:

- PovForge-Setup.exe, 153223580 bytes, sha256 fec68c4c6f108faa4ba6573f254b383444388d66fa0f17b2acc313ca57f86a76
- PovForge-windows.zip, 242754209 bytes, sha256 f5e93ea59644c916bfe620b5695fe34b78ee8109a11837bc23e1add993d096e7
- SHA256SUMS.txt, 172 bytes, sha256 838dd92a8fa0b8e05a3eab5c90d5ebaf351cf427ba39ec27d35d5c740cbd37ba

Contents: see packaging/RELEASE_NOTES.md at this commit (every reel round opens at least 10 s
before its first kill, at a start PovForge picks; the AI assistant leaves the start to it).

Checks on the owner's PC: the whole suite gave 901 passed (with Edge and Node, so the browser
and page-estimate tests ran too) after the review fixes; Ruff passed. tests/test_lead_in.py
covers the rule itself (exactly 10 s when calm, the round start within 13 s, never before the
round or after the event, always 10-13 s over 20 random cases, not right before a death, a beat
just after one, avoiding a flick and a spray, a gap in the movement data not taken for calm,
a damaged cache skipped). tests/test_kill_pov_cuts.py still makes the page and the recording
side plan the same shots, now with every round opening early; a duel opens only its first
view early, and the page's estimate and music timeline count the duel's second view paced.

On a real demo (Cologne 2026 final, Inferno, NiKo) the opening was chosen from the demo's
view and buttons in about 3 s: round 8 at tick 71914, 10.9 s before the first kill (the owner
had asked for "around 71800" for that round), round 21 at 198276, 12.3 s before.

A review before the release (code-reviewer agent) found nothing critical. Fixed from it: a
gap in the movement data counted as calm (now unknown, never better than a known calm moment);
a damaged positions.pkl, and demoparser2 panicking on a damaged demo (a BaseException), would
have aborted the reel instead of falling back to a plainer opening; the demo read before
recording now says what it is doing. Left as they are: the page's estimate counts 10 s and
leaves out the finer pick (up to 3 s more per round); the openings are clamped silently to a
recording that starts later, which the recorded ranges are made to avoid.

Not checked: a whole reel recorded through CS2 with the new openings. HLAE 2.193.2 still
crashes on CS2 build 27215354, so no recording was made for this release.
