# v0.36.0 verification

Published 2026-12-09T19:08:57Z from f66c63b via workflow 48379591894 (766 passed,
62 skipped, then 44 passed in the packaged checks). Its smoke test now also drives the
packaged build as an MCP client would: with a fresh state folder that allows assistants and
the local address on port 18799, the packaged app answered `povforge-cli.exe agent tools`
(12 tools), `agent call povforge_status` (0.36.0), MCP over stdio through
packaging/mcp_check.py (12 tools, the app answers as 0.36.0) and MCP over
http://127.0.0.1:18799/mcp with its token (the same). The push was checked by CI run
48378310613 on its first attempt: Ruff, and 766 passed / 62 skipped on Python 3.11 and on
3.12. The skipped tests need programs the runners do not have, such as FFmpeg.

Built in a separate worktree (branch worktree-povforge-mcp) because the NiKo session had
uncommitted edits in the same files of the main checkout; main had not moved since 935e735,
so the push was a fast-forward. On the owner's PC (Python 3.12, with Edge, FFmpeg and
fontTools) the whole suite gave 824 passed and 4 failed. All four were older tests whose
stand-ins did not know the new parts: test_event_reels stubbed `Queue._add` without the new
`hold` argument, and test_auto_mm and the two real native-window tests ran `server.main` with
an app that has no `agent`. `main()` now treats the bridge as optional, like the matchmaking
watcher, and the stub takes keyword arguments; those files and the assistant, GUI, security
and project tests then gave 119 passed. Ruff and node tests/director_sim.js passed.

A local PyInstaller build checked the packaging before the release: the MCP SDK and its
libraries are found (uvicorn, pydantic, jsonschema and anyio have hooks in
pyinstaller-hooks-contrib), add about 26 MB on disk, and the packaged app, started with a
temporary state folder, answered the packaged `agent call`, MCP over stdio and the local
address. Killing that app made the address server stop by itself ("PovForge closed or no
longer allows AI assistants; stopping."). Its log holds session ids, never the token.

Assets, with the digests GitHub reports:

- PovForge-Setup.exe, 150514947 bytes (7.4 MB more than 0.35.1), sha256 c4628669716deabc6969053d9095c68c27dc9fd06d5ff096d346a57949f963d2
- PovForge-windows.zip, 234223873 bytes (11.6 MB more), sha256 e5316336fd5c71f69aefa3fab1bd1b15f082023271b220cdbeedf2fae0c858d1
- SHA256SUMS.txt, 172 bytes. Its two lines equal the digests above:
  updater._published_sha256("v0.36.0", ...) run from the source reads both, and
  updater.latest_release() reads version 0.36.0, the setup digest and the notes (1165
  characters, four bullets, no "#").

Contents: see packaging/RELEASE_NOTES.md at this commit (AI assistants through MCP).

Checks: tests/test_agent_mcp.py (simple schemas for function calling, annotations, the stdio
handshake, `agent tools` and `agent call` with a PowerShell BOM), tests/test_agent_service.py
(the real request handler: switch, token, Host and Origin checks, the page's and the agent's
tokens kept apart, short answers, rounds picked like the reel page, added work waiting for
start, the checks before recording, the queue limit, the HTTP child with its token) and
tests/test_agent_settings_browser.py (the settings tab in Edge; screenshots in the light and
the dark theme were sent to the owner). A review for security added the note that player names
from demos are data, the 200-item limit, a 500 answer instead of a dropped connection, reading
the body before refusing (Windows resets a socket left with one) and a fallback when an MCP
client starts the server without LOCALAPPDATA.

Not checked: a real MCP client (Claude Code, Codex, Cherry Studio) driving the owner's
installed app, and a recording started by an assistant. No CS2 or HLAE launch.

In-app update: on 2026-12-09 the owner's copy was closed (instance.json named a process
that had ended), so the installed 0.35.1 was opened; no CS2, HLAE or FFmpeg was running and
its queue held only a finished task. Its own look at start had found 0.36.0: the sheet read
"PovForge 0.36.0 可以更新了" with the Chinese bullets whole and no "#". The update downloaded
the whole installer this time (the dialog counted 144 MB, as the release adds the MCP
libraries) and went from 0.35.1 to 0.36.0 on the first try (update.log: 1022 files replaced,
0 removed). The app restarted with its native window as the only PovForge process
(19:13:14); its page reports 0.36.0 with the AI assistants tab, the switch off
(`agent_access` false, `agent_http` false, port 18765) and no agent.json, and the queue kept
its finished task. The installed povforge-cli.exe lists 12 tools, and `agent call
povforge_status` is refused with the message that says where the switch is.

Connected to Claude Code at the owner's request ("帮我接上"): the switch was turned on in the
owner's app (agent.json appeared with its address and a token), and `claude mcp add povforge
-s user -- <install>\povforge-cli.exe mcp` added the server to Claude Code 2.1.292's user
config; `claude mcp get povforge` reported it connected. A stdio client started the installed
povforge-cli.exe as Claude Code does and, with read-only tools only, read the app's status
(0.36.0, nothing recording, CS2, HLAE, FFmpeg and Steam ready), its 33 demos and a demo read
before (Nuke, Team Falcons 7 : 5 GamerLegion). A model in a Claude Code session driving it,
and a recording started by an assistant, are still not checked.
