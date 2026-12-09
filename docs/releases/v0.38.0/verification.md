# v0.38.0 verification

Published 2026-12-09T22:38:13Z from e4c2b63 via workflow 48419753852 (802 passed, 62 skipped,
then 44 passed in the packaged checks; the smoke test's MCP over stdio and over
http://127.0.0.1:18799/mcp answered with 12 tools as 0.38.0, and the in-app chat check printed
"OpenAI format and Claude, key sealed and removed"). The push was checked by CI run 48419754558:
Ruff, and 802 passed / 62 skipped on Python 3.11 and on 3.12.

The first release run (48416949196, from 7588e7b) stopped in its tests on
tests/test_assistant_browser.py, the same failure CI had shown on c77eebc and 4da1dd1 since
v0.37.0: after the chat's Confirm, the check that the send button is back ran before the page
redrew on the runners (it passed on the owner's PC three times in a row). e4c2b63 makes it wait up
to 5 s, like the check before it; the run from e4c2b63 passed.

Assets, with the digests GitHub reports:

- PovForge-Setup.exe, 153206083 bytes, sha256 8f35c47294dcb1467c0ee36fd09f9feb8e219b8dcf36eb36a65155ba8aaa0a35
- PovForge-windows.zip, 242695696 bytes, sha256 0cacc43beee445d2d3627523c4845abbe8472ecaf23850c06c74f7798afed5e4
- SHA256SUMS.txt, 172 bytes, sha256 d2c9537ce4f66e858b908fdd39b08a516f6f221069f0f09d119865e0b5680cae

Contents: see packaging/RELEASE_NOTES.md at this commit (converting demos from older CS2 versions
with cs2-demo-upgrade, then recording them).

Checks on the owner's PC: tests/test_demo_upgrade.py (21 passed, the converter replaced by a
stand-in), the whole suite before the review fixes (861 passed), and after them the demo, config,
GUI and unpacking tests (66 + 69 passed) and Ruff. With the real tool, `povforge upgrade-demo` on
BLAST Fall Final 2024 vitality-vs-g2-m3-mirage.dem (patch 14030) downloaded cs2-demo-upgrade v1.0.2,
whose zip matched sha256 abd24499..., and wrote a 155 MB copy (from 349 MB) to
%LOCALAPPDATA%\povforge\upgraded-demos in a few seconds; a second run reported it already
converted. demoparser2 read round 16 of the copy with the same kill ticks as the original
(141290, 141337, 141534, 143521; NiKo killed at 145452), and CS2 build 27215354 played it.

A review before the release (code-reviewer agent) found no critical issue; fixed from it: the
converter is pinned to v1.0.2 and its digest (a digest from the same API as the download would not
make a new release safe), download and file errors come back as one message, a lock keeps two
conversions from deleting each other's install, and versions between the converter's range and
what CS2 plays, as well as a removed converted copy, get their own explanation. Left as they are
(in HANDOFF): converting blocks the request with a spinner only, and copies of edited demos are
not cleaned up.

Not checked: the "Convert demo" button in the app window (the endpoint and the CLI were run, the
page only through its strings); recording through HLAE, which crashes on CS2 build 27215354 at the
time of this release (HLAE 2.193.2 is the newest), so the converted demo was played in CS2 directly.
