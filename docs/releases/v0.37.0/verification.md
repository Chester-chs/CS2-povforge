# v0.37.0 verification

Published 2026-12-09T20:50:59Z from 9723219 via workflow 48400087087 (781 passed, 62 skipped,
then 44 passed in the packaged checks). Its smoke test now also drives the chat inside the
packaged app: packaging/assistant_check.py, against stand-in providers on the runner, printed
"Assistant OK: OpenAI format and Claude, key sealed and removed" (a custom OpenAI-format
provider without a key, then Claude with a key sealed by DPAPI, each answering after a
povforge_status call). MCP over stdio and over http://127.0.0.1:18799/mcp answered with 12 tools
as 0.37.0. The push was checked by CI run 48397369604 on its first attempt: Ruff, and 781
passed / 62 skipped on Python 3.11 and on 3.12 (15 more than 0.36.0: tests/test_assistant.py
and tests/test_assistant_browser.py).

On the owner's PC (Python 3.12, with Edge) the whole suite gave 837 passed and 4 failed. One was
a real expectation: test_workspace_browser pins the sidebar's mode buttons, which now end with
"AI 助手". The other three passed when run again: the two test_project_config tests read the
version and the release notes, which changed while that 21-minute run was going, and
test_recording_trial is the one known to be flaky. After the fix those files gave 19 passed;
tests/test_assistant.py 14 passed and the two browser tests (the chat, and the settings tab
with the MCP part under it) passed, with screenshots in the light and the dark theme sent to
the owner. Ruff passed.

A local PyInstaller build checked the packaging before the release: openai, anthropic, jiter,
docstring_parser and sniffio are found (httpx2, httpcore2 and truststore came with MCP); the
folder grew from 424 MB to 456 MB (openai 14 MB, anthropic 19 MB, mostly type modules), the
installer only 2.7 MB. The packaged app, started with a temporary state folder, passed
assistant_check.py and reached DeepSeek over HTTPS with a made-up key, which came back as
"DeepSeek（深度求索） 不认这个 API Key，请在设置里检查或重新填写。"; afterwards
assistant-keys.json held no key and app.json no "sk-". From the source, the adapters reached
DeepSeek and Anthropic over HTTPS the same way and reported the made-up keys as refused.

Assets, with the digests GitHub reports:

- PovForge-Setup.exe, 153215903 bytes (2.7 MB more than 0.36.0), sha256 cc1b1a5fef877707bfb26725da6ba5a6755a278e85df442f8c45266e6147dc9b
- PovForge-windows.zip, 242681973 bytes (8.5 MB more), sha256 4203d41980c045f1ba904d62d1da8ef158cda5350d00f40027ac67216095b917
- SHA256SUMS.txt, 172 bytes. Its two lines equal the digests above:
  updater._published_sha256("v0.37.0", ...) run from the source reads both, and
  updater.latest_release() reads version 0.37.0, the setup size and digest and the notes (1205
  characters, four bullets, no "#").

Contents: see packaging/RELEASE_NOTES.md at this commit (asking inside PovForge with the
owner's own API key, providers listed by company).

Checks: tests/test_assistant.py (the real request handler against stand-in providers in the
OpenAI and the Anthropic formats: a key sealed and never given back, nor in /api/state or the
saved settings; tools run with their results sent back; DeepSeek's reasoning_content and
Gemini's thought signature returned as they came; parallel calls under one index kept apart;
start_queue waiting for the user's click and declined; Stop ending a reply still arriving; a
refused key said plainly, then a new key used in the same conversation; the model list, the
connection test and https-only addresses; a new model starting a new conversation; Claude's
request without sampling parameters, and on Anthropic's own address with prompt caching,
eager tool input and server-side fallbacks; the fallback boundary kept when a reply is sent
back; only the providers' own key pages opened) and tests/test_assistant_browser.py (the page
in Edge with a stand-in API).

A review before the release fixed: the OpenAI SDK would have added OPENAI_ORG_ID and
OPENAI_PROJECT_ID from the environment to requests for every provider (now left out); pieces of
parallel tool calls that share one index went to the first call; a key saved again was not used
by the open conversation; a repeated extra field of a tool call would have been doubled; the
key pages could not open (/api/open-url allowed only this project's pages; now also exactly the
providers' key pages); and the wrapper of a chat row shared the class of the tool box inside it.

Not checked: a conversation with a real model, as no real key was used (the stand-ins follow
each provider's documentation); the live model names of Doubao, Kimi, Zhipu, MiniMax,
SiliconFlow and OpenRouter beyond their documentation of 2026-12-09. No CS2 or HLAE launch.

In-app update: on 2026-12-09, at the owner's request ("更新到 0.37.0"), the owner's running
0.36.0 (process 32660) was idle: nothing recording, CS2 closed, no anti-cheat client, the queue
holding one finished task. Its look at start predated the release, so its "检查更新" was used:
the sheet read "PovForge 0.37.0 可以更新了 / 你现在用的是 0.36.0" with both Chinese bullets whole
and no "#". It downloaded only the changed files (the dialog went from 146 MB to 7 MB once it
had the list) and update.log reads "updated to 0.37.0: 5621 file(s) replaced, 0 removed"
(20:57:33 to 21:00:24 for the swap). The app reopened as process 45352 and answers as 0.37.0;
the switch for AI assistants stayed on (`agent_http` off, port 18765), the language, 6 demo
folders, 3 tracks and the finished queue item are kept, the chat settings start at DeepSeek
with no key saved, and app.json holds no "sk-". Its page shows the "AI 助手" entry asking for
a key first. The installed povforge-cli.exe lists 12 tools and `agent call povforge_status`
reads 0.37.0. Five povforge-cli.exe MCP servers that Claude Code had started before the update
were still running (the swap renames files in use rather than stopping them); they run the old
code until Claude Code starts them again.
