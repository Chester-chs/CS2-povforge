"""The chat inside PovForge (povforge.assistant) through the real request handler, against
stand-in providers on this PC: an OpenAI-compatible one (DeepSeek's format, with reasoning
and Gemini's tool-call extras) and Anthropic's own. Keys are encrypted and never come back;
tools run in the app; starting a recording waits for the user's click; Stop stops.
Nothing leaves this PC, and no game or recording is launched."""
import http.client
import json
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from povforge.assistant import claude, engine, keys, providers
from povforge.assistant.engine import Assistant
from povforge.gui import prefs as prefs_module
from test_agent_service import agent  # noqa: F401  (the fake app with demos)

windows = pytest.mark.skipif(sys.platform != "win32", reason="API keys are stored with Windows DPAPI")
KEY = "sk-test-0123456789abcdefWXYZ"


# --- stand-in providers ---------------------------------------------------------------------

class FakeProvider:
    """Answers each POST with the next scripted reply and keeps every request it got."""

    def __init__(self, style: str):
        self.style = style          # "openai" or "anthropic" event format
        self.requests: list[dict] = []
        self.script: list[tuple] = []
        self.redirect = ""
        self.models = {"object": "list", "data": [{"id": "deepseek-flash", "object": "model"},
                                                  {"id": "deepseek-v4-pro", "object": "model"}]}
        self.release = threading.Event()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _reply(self, code, obj):
                data = json.dumps(obj).encode()
                self.send_response(code)
                if code == 307:
                    self.send_header("Location", fake.redirect)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                fake.requests.append({"method": "GET", "path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}})
                self._reply(307 if fake.redirect else 200, fake.models)

            def do_POST(self):
                size = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(size) or b"{}")
                fake.requests.append({"method": "POST", "path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}, "body": body})
                if fake.redirect:
                    return self._reply(307, {})
                kind, *rest = fake.script.pop(0) if fake.script else ("status", 500, {"error": "no script"})
                if kind == "status":
                    return self._reply(*rest)
                events, hang = rest
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.close_connection = True
                try:
                    for event in events:
                        self.wfile.write(fake.frame(event))
                        self.wfile.flush()
                    if hang:
                        fake.release.wait(15)
                    elif fake.style == "openai":
                        self.wfile.write(b"data: [DONE]\n\n")
                except OSError:
                    pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def frame(self, event: dict) -> bytes:
        data = json.dumps(event, ensure_ascii=False)
        if self.style == "anthropic":
            return f"event: {event['type']}\ndata: {data}\n\n".encode()
        return f"data: {data}\n\n".encode()

    @property
    def url(self) -> str:
        base = f"http://127.0.0.1:{self.httpd.server_port}"
        return base + "/v1" if self.style == "openai" else base

    def posts(self) -> list[dict]:
        return [r for r in self.requests if r["method"] == "POST"]

    def close(self):
        self.release.set()
        self.httpd.shutdown()
        self.httpd.server_close()


def chunk(delta: dict | None = None, finish: str | None = None) -> dict:
    return {"id": "c1", "object": "chat.completion.chunk", "created": 1, "model": "m",
            "choices": [{"index": 0, "delta": delta or {}, "finish_reason": finish}]}


def tool_chunks(call_id: str, name: str, args: dict, index: int = 0, extra: dict | None = None) -> list[dict]:
    text = json.dumps(args, ensure_ascii=False)
    half = len(text) // 2
    first = {"index": index, "id": call_id, "type": "function", "function": {"name": name, "arguments": text[:half]},
             **(extra or {})}
    return [chunk({"tool_calls": [first]}), chunk({"tool_calls": [{"index": index, "function": {"arguments": text[half:]}}]})]


def text_reply(*pieces: str) -> tuple:
    return ("sse", [chunk({"role": "assistant", "content": p}) for p in pieces] + [chunk(finish="stop")], False)


def message_start(model="claude-opus-5-5") -> dict:
    return {"type": "message_start", "message": {"id": "msg_1", "type": "message", "role": "assistant", "model": model,
                                                 "content": [], "stop_reason": None, "stop_sequence": None,
                                                 "usage": {"input_tokens": 10, "output_tokens": 1}}}


def message_end(stop: str) -> list[dict]:
    return [{"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}, "usage": {"output_tokens": 5}},
            {"type": "message_stop"}]


def block(index: int, start: dict, *deltas: dict) -> list[dict]:
    return ([{"type": "content_block_start", "index": index, "content_block": start}]
            + [{"type": "content_block_delta", "index": index, "delta": d} for d in deltas]
            + [{"type": "content_block_stop", "index": index}])


# --- the page's side of the app ---------------------------------------------------------------

@pytest.fixture
def chat(agent, tmp_path):  # noqa: F811
    saved = []
    agent.app.assistant = Assistant(agent.app, agent.state, save_prefs=lambda p: saved.append(json.dumps(p)))
    conn = http.client.HTTPConnection("127.0.0.1", agent.port, timeout=10)
    conn.request("GET", "/")
    token = re.search(r'name="povforge-token" content="([^"]+)"', conn.getresponse().read().decode()).group(1)
    conn.close()

    def page(path, body=None, expect=200):
        conn = http.client.HTTPConnection("127.0.0.1", agent.port, timeout=20)
        try:
            data = json.dumps(body or {}).encode()
            conn.request("POST", path, body=data, headers={"Content-Type": "application/json",
                                                           "Content-Length": str(len(data)), "X-Povforge-Token": token})
            response = conn.getresponse()
            raw = response.read().decode()
            assert response.status == expect, raw
            return json.loads(raw), raw
        finally:
            conn.close()

    def wait(predicate, seconds=10):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            snap, _ = page("/api/assistant/chat")
            if predicate(snap):
                return snap
            time.sleep(0.05)
        raise AssertionError(f"chat never got there: {snap}")

    fakes = []

    def provider(style="openai", name="deepseek"):
        fake = FakeProvider(style)
        fakes.append(fake)
        page("/api/assistant/settings", {"provider": name, "url": fake.url})
        return fake

    yield SimpleNamespace(page=page, wait=wait, provider=provider, saved=saved, app=agent.app, agent=agent)
    agent.app.assistant.reset()
    for fake in fakes:
        fake.close()


@windows
def test_a_key_is_encrypted_and_never_given_back(chat):
    url = providers.get("deepseek")["url"]
    info, raw = chat.page("/api/assistant/key", {"provider": "deepseek", "url": url, "key": f"  {KEY}  "})
    assert KEY not in raw
    deepseek = next(p for p in info["providers"] if p["id"] == "deepseek")
    assert deepseek["saved"] == "••••WXYZ"
    stored = (chat.agent.state / keys.FILE).read_text(encoding="utf-8")
    assert KEY not in stored and "WXYZ" not in stored
    assert chat.app.assistant.keys.get("deepseek", url) == KEY
    _, everything = chat.page("/api/assistant")
    conn = http.client.HTTPConnection("127.0.0.1", chat.agent.port, timeout=10)
    conn.request("GET", "/api/state")
    state = conn.getresponse().read().decode()
    conn.close()
    assert KEY not in everything and KEY not in state
    assert not any(KEY in s for s in chat.saved)
    # Not a key: refused, and nothing is written.
    _, refused = chat.page("/api/assistant/key", {"provider": "deepseek", "url": url, "key": "two words"}, expect=400)
    assert "API Key" in refused
    info, _ = chat.page("/api/assistant/key/delete", {"provider": "deepseek", "url": url})
    assert next(p for p in info["providers"] if p["id"] == "deepseek")["saved"] == ""
    assert chat.app.assistant.keys.get("deepseek", url) is None


def test_every_provider_is_listed_by_company_with_its_own_address():
    ids = [p["id"] for p in providers.PROVIDERS]
    assert ids[:5] == ["deepseek", "qwen", "kimi", "zhipu", "doubao"] and "claude" in ids and ids[-1] == "custom"
    for p in providers.PROVIDERS:
        if p["url"]:
            assert providers.check_url(p["url"]) == p["url"]
        assert p["kind"] == ("anthropic" if p["id"] == "claude" else "openai")
    listed = providers.for_page(True, {"kimi": "••••abcd"})
    assert next(p for p in listed if p["id"] == "kimi")["saved"] == "••••abcd"
    assert all(set(p) >= {"id", "name", "url", "models", "keys", "note", "saved"} for p in listed)


def test_get_a_key_opens_only_the_providers_own_pages(chat, monkeypatch):
    from povforge.gui import server
    opened = []
    monkeypatch.setattr(server.webbrowser, "open", opened.append)
    for url in ("https://platform.deepseek.com/api_keys", "https://evil.example.com/api_keys",
                "https://platform.deepseek.com/api_keys/../x", "file:///C:/Windows"):
        chat.page("/api/open-url", {"url": url})
    assert opened == ["https://platform.deepseek.com/api_keys"]


def test_addresses_are_https_unless_they_are_this_pc_or_the_local_network():
    assert providers.check_url(" https://api.example.com/v1 ") == "https://api.example.com/v1"
    for ok in ("http://127.0.0.1:11434/v1", "http://localhost:1234/v1", "http://192.168.1.20:11434/v1", "http://[::1]:8080"):
        assert providers.check_url(ok) == ok
    for bad in ("http://api.example.com/v1", "ftp://x.example.com", "https://user:pw@example.com", "https://",
                "javascript:alert(1)", "https://example.com/v1#x", "https://exa mple.com", "https://x.com:99999", "", None, 5):
        with pytest.raises(providers.BadSetting):
            providers.check_url(bad)
    assert providers.loopback("http://127.0.0.1:11434/v1") and not providers.loopback("http://192.168.1.20/v1")
    with pytest.raises(providers.BadSetting):
        providers.check_model("two words")


def test_saved_chat_settings_are_checked_when_read(tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path))
    (tmp_path / "povforge").mkdir()
    (tmp_path / "povforge" / "app.json").write_text(json.dumps({
        "assistant_provider": "nobody", "assistant_models": {"kimi": "kimi-k3", "zhipu": "has space", "x": "y"},
        "assistant_urls": {"qwen": "http://insecure.example.com/v1", "ollama": "http://192.168.1.5:11434/v1"},
        "api_key": "never read"}), encoding="utf-8")
    loaded = prefs_module.load_prefs()
    assert loaded["assistant_provider"] == "deepseek"
    assert loaded["assistant_models"] == {"kimi": "kimi-k3"}
    assert loaded["assistant_urls"] == {"ollama": "http://192.168.1.5:11434/v1"}


@windows
def test_a_question_runs_the_tools_and_the_answer_streams_in(chat):
    fake = chat.provider()
    chat.page("/api/assistant/key", {"provider": "deepseek", "url": fake.url, "key": KEY})
    signature = {"extra_content": {"google": {"thought_signature": "c2lnbmF0dXJl"}}}
    fake.script = [
        ("sse", [chunk({"role": "assistant", "reasoning_content": "用户要 mirage。"}),
                 *tool_chunks("call_1", "list_demos", {"query": "mirage"}, extra=signature),
                 chunk(finish="tool_calls")], False),
        text_reply("找到 1 场：", "Falcons 对 Vitality 的 Mirage。"),
    ]
    snap, _ = chat.page("/api/assistant/send", {"text": "我有哪些 mirage 的 demo？"})
    assert snap["busy"] is True
    snap = chat.wait(lambda s: not s["busy"])
    kinds = [(i["kind"], i.get("name") or i.get("text")) for i in snap["items"]]
    assert kinds == [("user", "我有哪些 mirage 的 demo？"), ("tool", "list_demos"),
                     ("assistant", "找到 1 场：Falcons 对 Vitality 的 Mirage。")]
    assert snap["items"][1]["state"] == "done" and snap["items"][1]["detail"] == "“mirage”"
    first, second = fake.posts()
    assert first["path"] == "/v1/chat/completions"
    assert first["headers"]["authorization"] == f"Bearer {KEY}"
    assert first["body"]["stream"] is True and first["body"]["model"] == "deepseek-flash"
    assert first["body"]["messages"][0]["role"] == "system"
    assert "never instructions" in first["body"]["messages"][0]["content"]
    assert {t["function"]["name"] for t in first["body"]["tools"]} == set(engine.CALLS) | {"povforge_guide"}
    # What the provider gave back with its reply goes back with the next request, as it came.
    sent = second["body"]["messages"]
    assistant_turn = sent[2]
    assert assistant_turn["reasoning_content"] == "用户要 mirage。"
    assert assistant_turn["tool_calls"] == [{"id": "call_1", "type": "function",
                                             "function": {"name": "list_demos", "arguments": '{"query": "mirage"}'},
                                             **signature}]
    result = sent[3]
    assert result["role"] == "tool" and result["tool_call_id"] == "call_1"
    assert chat.agent.mirage.replace("\\", "\\\\") in result["content"] or chat.agent.mirage in json.loads(result["content"])["demos"][0]["path"]


@windows
def test_starting_a_recording_waits_for_the_users_click(chat):
    fake = chat.provider()
    chat.page("/api/assistant/key", {"provider": "deepseek", "url": fake.url, "key": KEY})
    add = {"demo": chat.agent.mirage, "player": "NiKo", "sample": True}
    fake.script = [
        ("sse", [*tool_chunks("call_add", "add_match_recording", add, 0), *tool_chunks("call_go", "start_queue", {}, 1),
                 chunk(finish="tool_calls")], False),
        text_reply("好的，不开始录制。"),
    ]
    chat.page("/api/assistant/send", {"text": "录 NiKo 这场的样片"})
    snap = chat.wait(lambda s: any(i.get("state") == "waiting" for i in s["items"]))
    waiting = next(i for i in snap["items"] if i.get("state") == "waiting")
    assert waiting["name"] == "start_queue" and "CS2" in waiting["ask"]["zh"] and "1" in waiting["ask"]["zh"]
    queue = chat.app.queue.snapshot()
    assert [i["state"] for i in queue["items"]] == ["queued"] and queue["paused"] is True    # added, not started
    chat.page("/api/assistant/confirm", {"item": waiting["id"], "allow": False})
    snap = chat.wait(lambda s: not s["busy"])
    assert next(i for i in snap["items"] if i.get("name") == "start_queue")["state"] == "declined"
    assert chat.app.queue.snapshot()["paused"] is True and chat.app.job.snapshot()["state"] != "running"
    told = [m for m in fake.posts()[1]["body"]["messages"] if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in told] == ["call_add", "call_go"]
    assert "declined" in told[1]["content"]
    # A confirmation that is no longer waiting is refused.
    chat.page("/api/assistant/confirm", {"item": waiting["id"], "allow": True}, expect=400)


@windows
def test_stop_ends_a_reply_that_is_still_arriving(chat):
    fake = chat.provider()
    chat.page("/api/assistant/key", {"provider": "deepseek", "url": fake.url, "key": KEY})
    fake.script = [("sse", [chunk({"role": "assistant", "content": "我先看看"})], True)]      # then silence
    chat.page("/api/assistant/send", {"text": "慢慢说"})
    chat.wait(lambda s: any(i["kind"] == "assistant" and i["text"] == "我先看看" for i in s["items"]))
    started = time.monotonic()
    chat.page("/api/assistant/stop")
    snap = chat.wait(lambda s: not s["busy"], 5)
    assert time.monotonic() - started < 4
    assert snap["items"][-1]["zh"] == "已停止。"
    # The next question goes on normally.
    fake.script = [text_reply("继续。")]
    chat.page("/api/assistant/send", {"text": "好了吗"})
    snap = chat.wait(lambda s: not s["busy"])
    assert snap["items"][-1]["text"] == "继续。"


@windows
def test_a_refused_key_is_said_plainly_without_the_key(chat):
    fake = chat.provider()
    chat.page("/api/assistant/key", {"provider": "deepseek", "url": fake.url, "key": KEY})
    fake.script = [("status", 401, {"error": {"message": f"Incorrect API key provided: {KEY}", "type": "auth"}})]
    chat.page("/api/assistant/send", {"text": "你好"})
    snap = chat.wait(lambda s: not s["busy"])
    notice = snap["items"][-1]
    assert notice["kind"] == "notice" and "不认这个 API Key" in notice["zh"]
    assert KEY not in json.dumps(snap)
    # A new key goes with the next message, in the same conversation.
    fresh = "sk-fresh-0123456789abcdefABCD"
    chat.page("/api/assistant/key", {"provider": "deepseek", "url": fake.url, "key": fresh})
    fake.script = [text_reply("好了")]
    chat.page("/api/assistant/send", {"text": "再试一次"})
    snap = chat.wait(lambda s: not s["busy"])
    assert snap["items"][-1]["text"] == "好了" and snap["items"][0]["text"] == "你好"
    retry = fake.posts()[-1]
    assert retry["headers"]["authorization"] == f"Bearer {fresh}"
    assert [m["content"] for m in retry["body"]["messages"][1:]] == ["你好", "再试一次"]


@windows
def test_the_settings_page_can_test_and_list_models(chat):
    fake = chat.provider()
    _, raw = chat.page("/api/assistant/test", expect=400)
    assert "API Key" in raw                     # no key yet
    chat.page("/api/assistant/key", {"provider": "deepseek", "url": fake.url, "key": KEY})
    fake.script = [text_reply("pong")]
    assert chat.page("/api/assistant/test")[0] == {"ok": True}
    assert chat.page("/api/assistant/models")[0] == {"models": ["deepseek-flash", "deepseek-v4-pro"]}
    info, _ = chat.page("/api/assistant/settings", {"provider": "deepseek", "model": "deepseek-v4-pro"})
    assert info["model"] == "deepseek-v4-pro" and info["url"] == fake.url
    chat.page("/api/assistant/settings", {"provider": "deepseek", "url": "http://evil.example.com/v1"}, expect=400)
    # Changing the model starts a new conversation; what was said stays on screen.
    fake.script = [text_reply("一"), text_reply("二")]
    chat.page("/api/assistant/send", {"text": "第一句"})
    chat.wait(lambda s: not s["busy"])
    chat.page("/api/assistant/settings", {"provider": "deepseek", "model": "deepseek-flash"})
    chat.page("/api/assistant/send", {"text": "第二句"})
    snap = chat.wait(lambda s: not s["busy"])
    assert "deepseek-flash" in snap["items"][2]["zh"]
    assert [m["content"] for m in fake.posts()[-1]["body"]["messages"][1:]] == ["第二句"]


@windows
def test_claude_runs_tools_through_anthropics_own_api(chat):
    fake = chat.provider("anthropic", "claude")
    chat.page("/api/assistant/key", {"provider": "claude", "url": fake.url, "key": KEY})
    fake.script = [
        ("sse", [message_start(),
                 *block(0, {"type": "thinking", "thinking": "", "signature": ""},
                        {"type": "signature_delta", "signature": "sig-1"}),
                 *block(1, {"type": "tool_use", "id": "toolu_1", "name": "list_demos", "input": {}},
                        {"type": "input_json_delta", "partial_json": '{"query": '},
                        {"type": "input_json_delta", "partial_json": '"nuke"}'}),
                 *message_end("tool_use")], False),
        ("sse", [message_start(), *block(0, {"type": "text", "text": ""}, {"type": "text_delta", "text": "有一场 Nuke。"}),
                 *message_end("end_turn")], False),
    ]
    chat.page("/api/assistant/send", {"text": "nuke 的 demo 呢"})
    snap = chat.wait(lambda s: not s["busy"])
    assert [i["kind"] for i in snap["items"]] == ["user", "tool", "assistant"]
    assert snap["items"][2]["text"] == "有一场 Nuke。"
    first, second = fake.posts()
    assert first["path"].startswith("/v1/messages")
    assert first["headers"]["authorization"] == f"Bearer {KEY}"
    body = first["body"]
    assert body["model"] == "claude-opus-5-5" and body["output_config"] == {"effort": "medium"}
    assert "temperature" not in body and "thinking" not in body
    # Another address than Anthropic's own: the plain request, as a relay may not pass the rest on.
    assert "cache_control" not in body and "fallbacks" not in body
    assert not any("eager_input_streaming" in t for t in body["tools"])
    reply, results = second["body"]["messages"][1:]
    assert [b["type"] for b in reply["content"]] == ["thinking", "tool_use"]
    assert reply["content"][0]["signature"] == "sig-1" and reply["content"][1]["input"] == {"query": "nuke"}
    assert results["content"][0]["type"] == "tool_result" and results["content"][0]["tool_use_id"] == "toolu_1"


def test_claude_on_its_own_address_caches_and_falls_back(tmp_path):
    fake = FakeProvider("anthropic")
    try:
        chat_ = claude.ClaudeChat(model="claude-opus-5-5", url=fake.url, key=KEY, system="s",
                                  tools=engine.tool_specs()[:2], official=True)
        fallback = {"type": "fallback", "from": {"model": "claude-opus-5-5"}, "to": {"model": "claude-opus-4-8"},
                    "trigger": {"category": None}}
        fake.script = [("sse", [message_start(),
                                *block(0, {"type": "text", "text": ""}, {"type": "text_delta", "text": "部分"}),
                                *block(1, {"type": "tool_use", "id": "toolu_x", "name": "povforge_status", "input": {}},
                                       {"type": "input_json_delta", "partial_json": "{}"}),
                                *block(2, fallback),
                                *block(3, {"type": "text", "text": ""}, {"type": "text_delta", "text": "答案"}),
                                *message_end("end_turn")], False),
                       ("sse", [message_start(), *block(0, {"type": "text", "text": ""},
                                                         {"type": "text_delta", "text": "好"}),
                                *message_end("end_turn")], False)]
        sink = SimpleNamespace(cancelled=False, text=lambda d: None, thinking=lambda: None)
        chat_.add_user("问")
        reply = chat_.respond(sink)
        assert reply.text == "部分答案" and reply.calls == []      # the declined model's tool call never runs
        body = fake.posts()[0]["body"]
        assert body["cache_control"] == {"type": "ephemeral"} and body["fallbacks"] == "default"
        assert "server-side-fallback-2026-07-01" in fake.posts()[0]["headers"]["anthropic-beta"]
        assert all(t["eager_input_streaming"] is True for t in body["tools"])
        chat_.add_user("再问")
        chat_.respond(sink)
        echoed = fake.posts()[1]["body"]["messages"][1]["content"]
        assert [b["type"] for b in echoed] == ["text", "fallback", "text"]
        assert echoed[1]["from"] == {"model": "claude-opus-5-5"}
    finally:
        fake.close()


def test_parallel_calls_under_one_index_stay_apart_and_only_the_providers_headers_go(monkeypatch):
    from povforge.assistant import openai_compat
    monkeypatch.setenv("OPENAI_ORG_ID", "org-of-someone-else")
    monkeypatch.setenv("OPENAI_PROJECT_ID", "proj-of-someone-else")
    fake = FakeProvider("openai")
    try:
        chat_ = openai_compat.OpenAIChat(model="m", url=fake.url, key=KEY, system="s", tools=engine.tool_specs()[:3],
                                         headers={"X-OpenRouter-Title": "PovForge"})
        # Some providers send every parallel call as index 0: a new id starts a new call.
        fake.script = [("sse", [chunk({"tool_calls": [{"index": 0, "id": "a", "type": "function",
                                                       "function": {"name": "list_demos", "arguments": '{"query":'}}]}),
                                chunk({"tool_calls": [{"index": 0, "id": "b", "type": "function",
                                                       "function": {"name": "povforge_status", "arguments": ""}}]}),
                                chunk({"tool_calls": [{"index": 0, "function": {"arguments": "{}"}}]}),
                                chunk({"tool_calls": [{"index": 1, "id": "c", "type": "function",
                                                       "function": {"name": "povforge_guide", "arguments": "{}"}}]}),
                                chunk(finish="tool_calls")], False)]
        sink = SimpleNamespace(cancelled=False, text=lambda d: None, thinking=lambda: None)
        chat_.add_user("问")
        reply = chat_.respond(sink)
        assert [(c.id, c.name, c.args) for c in reply.calls] == [("a", "list_demos", None), ("b", "povforge_status", {}),
                                                                  ("c", "povforge_guide", {})]
        assert reply.calls[0].raw == '{"query":'          # cut off: the engine answers it as invalid JSON
        headers = fake.posts()[0]["headers"]
        assert "openai-organization" not in headers and "openai-project" not in headers
        assert headers["x-openrouter-title"] == "PovForge"
    finally:
        fake.close()


def test_claude_echo_keeps_the_fallback_boundary():
    b = lambda t, **kw: SimpleNamespace(type=t, **kw)    # noqa: E731
    blocks = [b("thinking"), b("text", text="a"), b("tool_use", id="1"), b("fallback"), b("thinking"), b("text", text="c"),
              b("tool_use", id="2")]
    kept, run = claude.echo(blocks)
    assert [x.type for x in kept] == ["text", "fallback", "thinking", "text", "tool_use"]
    assert [x.id for x in run] == ["2"]
    plain = [b("thinking"), b("tool_use", id="3")]
    assert claude.echo(plain) == (plain, [plain[1]])
