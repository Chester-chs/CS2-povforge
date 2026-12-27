"""PovForge's MCP server and its command-line twin, without the app: a stand-in answers
the app's calls. What matters for "as many models as possible": simple schemas, plain text
answers, refusals as errors, and the same tools over stdio, as JSON and as OpenAI functions."""
import asyncio
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

mcp = pytest.importorskip("mcp")
from mcp import Client  # noqa: E402
from mcp.client.stdio import StdioServerParameters  # noqa: E402

from povforge.agent import mcp_server  # noqa: E402
from povforge.agent.client import AppError  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
NAMES = ["povforge_status", "povforge_guide", "list_demos", "inspect_demo", "find_highlights", "list_videos",
         "add_match_recording", "add_reel", "add_lyrics", "start_queue", "pause_queue", "cancel_recording",
         "remove_queued"]


class StandIn:
    def __init__(self, answer=None, refuse=""):
        self.calls, self.answer, self.refuse = [], answer or {"ok": True}, refuse

    def call(self, name, args):
        self.calls.append((name, args))
        if self.refuse:
            raise AppError(self.refuse)
        return self.answer


def run(coro):
    return asyncio.run(coro)


def test_every_tool_has_a_simple_schema_that_function_calling_models_accept():
    tools = mcp_server.tools("openai")
    assert [t["function"]["name"] for t in tools] == NAMES
    text = json.dumps(tools)
    for construct in ("anyOf", "oneOf", "allOf", "$ref", "$defs"):
        assert construct not in text, construct
    for t in tools:
        f = t["function"]
        assert t["type"] == "function" and re.fullmatch(r"[a-z_]{1,64}", f["name"]) and len(f["description"]) > 30
        params = f["parameters"]
        assert params["type"] == "object"
        for name, prop in params.get("properties", {}).items():
            assert prop.get("type") in ("string", "integer", "boolean", "array"), (f["name"], name)
            assert prop.get("description"), (f["name"], name)
            if prop["type"] == "array":
                assert prop["items"]["type"] in ("string", "integer")
    reel = next(t["function"]["parameters"] for t in tools if t["function"]["name"] == "add_reel")
    assert reel["required"] == ["demos", "player"]
    assert reel["properties"]["mode"]["enum"] == ["kill_events", "kills_deaths", "duel", "kills"]
    # Not a boolean: a model that fills in false for it would undo the user's own switch.
    assert (reel["properties"]["skip_quiet"]["enum"], reel["properties"]["skip_quiet"]["default"]) == (["app", "yes", "no"], "app")


def test_tools_say_which_only_read_and_which_stop_work():
    hints = {t["name"]: t["annotations"] for t in mcp_server.tools("mcp")}
    assert hints["add_lyrics"]["openWorldHint"] is True
    for name in ("povforge_status", "povforge_guide", "list_demos", "inspect_demo", "find_highlights", "list_videos"):
        assert hints[name]["readOnlyHint"] is True and hints[name]["destructiveHint"] is False, name
    for name in ("add_match_recording", "add_reel", "start_queue", "pause_queue"):
        assert hints[name]["readOnlyHint"] is False and hints[name]["destructiveHint"] is False, name
    for name in ("cancel_recording", "remove_queued"):
        assert hints[name]["destructiveHint"] is True, name


def test_lyrics_require_separate_search_and_translation_choices():
    tool = next(t["function"] for t in mcp_server.tools("openai") if t["function"]["name"] == "add_lyrics")
    params = tool["parameters"]["properties"]
    assert params["method"]["default"] == "recognize" and params["translate"]["default"] is False
    assert "LRCLIB" in params["method"]["description"] and "MyMemory" in params["translate"]["description"]
    assert "LRCLIB" in mcp_server.GUIDE and "MyMemory" in mcp_server.GUIDE
    app = StandIn()
    args = {"video": "clip.mp4", "song": "song.wav", "query": "test"}

    async def go():
        async with Client(mcp_server.build(app)) as c:
            for choices in ({}, {"method": "online"}, {"translate": True}):
                result = await c.call_tool("add_lyrics", {**args, **choices})
                assert not result.is_error

    run(go())
    assert app.calls == [("add_lyrics", {**args, "method": method, "translate": translate})
                         for method, translate in (("recognize", False), ("online", False), ("recognize", True))]


def test_tools_pass_the_arguments_to_the_app_and_its_answer_back():
    app = StandIn({"queued": {"id": 7}, "next": "Call start_queue"})
    server = mcp_server.build(app)

    async def go():
        async with Client(server) as c:
            listed = await c.list_tools()
            assert [t.name for t in listed.tools] == NAMES
            reel = await c.call_tool("add_reel", {"demos": ["D:/a.dem", "D:/b.dem"], "player": "NiKo", "rounds": ["2:16"]})
            status = await c.call_tool("povforge_status", {})
            guide = await c.call_tool("povforge_guide", {})
            bad = await c.call_tool("list_demos", {"limit": 0})
            return reel, status, guide, bad

    reel, status, guide, bad = run(go())
    assert not reel.is_error and json.loads(reel.content[0].text) == {"queued": {"id": 7}, "next": "Call start_queue"}
    assert reel.structured_content is None, 'plain text answers suit every client'
    assert app.calls[0] == ("add_reel", {"demos": ["D:/a.dem", "D:/b.dem"], "player": "NiKo", "mode": "kills",
                                         "rounds": ["2:16"], "opponent": "", "weapons": [], "kill_types": [],
                                         "title": "", "music": "", "sample": False, "skip_quiet": "app"})
    assert app.calls[1] == ("status", {}) and not status.is_error
    assert "start_queue" in guide.content[0].text and len(app.calls) == 2, 'the guide needs no app'
    assert bad.is_error and len(app.calls) == 2, 'arguments outside the schema never reach the app'


def test_a_refusal_of_the_app_reaches_the_model_as_an_error():
    server = mcp_server.build(StandIn(refuse="PovForge 没有允许 AI 助手控制 / not allowed"))

    async def go():
        async with Client(server) as c:
            return await c.call_tool("start_queue", {})

    result = run(go())
    assert result.is_error and "not allowed" in result.content[0].text


def test_a_short_environment_still_finds_the_apps_folder(monkeypatch, tmp_path):
    from povforge.agent.client import state_dir
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path))
    assert state_dir() == tmp_path / "povforge"
    monkeypatch.delenv("POVFORGE_STATE")
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    if sys.platform == "win32":
        assert state_dir() == Path.home() / "AppData" / "Local" / "povforge"


def _env(tmp_path):
    return {**os.environ, "POVFORGE_STATE": str(tmp_path), "PYTHONIOENCODING": "utf-8"}


def test_the_stdio_server_answers_like_any_mcp_client_expects(tmp_path):
    # As Claude Code, Codex or Cherry Studio start it. No app runs here, so a tool says how to allow it.
    params = StdioServerParameters(command=sys.executable, args=["-m", "povforge.cli", "mcp"], env=_env(tmp_path),
                                   cwd=str(ROOT))

    async def go():
        async with Client(params) as c:
            listed = await c.list_tools()
            status = await c.call_tool("povforge_status", {})
            return listed, status

    listed, status = run(go())
    assert [t.name for t in listed.tools] == NAMES
    assert status.is_error and "允许 AI 助手控制" in status.content[0].text and "Allow AI assistants" in status.content[0].text


def _cli(tmp_path, *args, stdin=None):
    return subprocess.run([sys.executable, "-m", "povforge.cli", *args], capture_output=True, text=True,
                          encoding="utf-8", env=_env(tmp_path), cwd=ROOT, input=stdin, timeout=120)


def test_models_without_mcp_get_the_tools_and_call_them_from_the_command_line(tmp_path):
    listed = _cli(tmp_path, "agent", "tools", "--format", "openai")
    assert listed.returncode == 0 and [t["function"]["name"] for t in json.loads(listed.stdout)] == NAMES
    mcp_format = json.loads(_cli(tmp_path, "agent", "tools").stdout)
    assert mcp_format[0]["name"] == "povforge_status" and mcp_format[0]["inputSchema"]["type"] == "object"
    guide = _cli(tmp_path, "agent", "call", "povforge_guide")
    assert guide.returncode == 0 and "PovForge" in guide.stdout
    off = _cli(tmp_path, "agent", "call", "povforge_status")
    assert off.returncode == 1 and "Allow AI assistants" in json.loads(off.stdout)["error"]
    # PowerShell pipes text with a BOM: still JSON, so the schema answers (limit is at least 1).
    piped = _cli(tmp_path, "agent", "call", "list_demos", "-", stdin='﻿{"limit": 0}')
    assert piped.returncode == 1 and "not JSON" not in piped.stdout and "limit" in json.loads(piped.stdout)["error"]
    unknown = _cli(tmp_path, "agent", "call", "delete_everything")
    assert unknown.returncode == 1 and "delete_everything" in json.loads(unknown.stdout)["error"]
    broken = _cli(tmp_path, "agent", "call", "list_demos", "{not json")
    assert broken.returncode == 2 and "not JSON" in json.loads(broken.stdout)["error"]
