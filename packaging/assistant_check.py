"""The chat inside the packaged app (v0.37.0): two stand-in providers on this PC, one in the
OpenAI format (the custom provider, no key) and one in Anthropic's (Claude, with a key that the
app seals with DPAPI), each asked one question that makes the model call povforge_status and
then answer. This proves the build carries the openai and anthropic SDKs and that the page's
/api/assistant endpoints work. Standard library only; nothing leaves this PC.

Run while the packaged app serves its page:  python packaging/assistant_check.py http://127.0.0.1:8766/"""
from __future__ import annotations

import http.client
import json
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

KEY = "sk-ant-check-0123456789abcd"


def provider(style: str, replies: list[list[dict]]) -> tuple[str, list[dict]]:
    """A stand-in provider answering each POST with the next list of stream events."""
    seen: list[dict] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            seen.append({"path": self.path, "body": body})
            events = replies.pop(0) if replies else []
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.close_connection = True
            for event in events:
                data = json.dumps(event)
                frame = f"event: {event['type']}\ndata: {data}\n\n" if style == "anthropic" else f"data: {data}\n\n"
                self.wfile.write(frame.encode())
            if style == "openai":
                self.wfile.write(b"data: [DONE]\n\n")

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_port}"
    return (base + "/v1" if style == "openai" else base), seen


def openai_replies() -> list[list[dict]]:
    def chunk(delta, finish=None):
        return {"id": "c", "object": "chat.completion.chunk", "created": 1, "model": "stand-in",
                "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
    call = {"index": 0, "id": "call_1", "type": "function", "function": {"name": "povforge_status", "arguments": "{}"}}
    return [[chunk({"role": "assistant", "tool_calls": [call]}), chunk({}, "tool_calls")],
            [chunk({"role": "assistant", "content": "ok-openai"}), chunk({}, "stop")]]


def anthropic_replies() -> list[list[dict]]:
    def start():
        return {"type": "message_start", "message": {"id": "m", "type": "message", "role": "assistant",
                                                     "model": "claude-opus-5-5", "content": [], "stop_reason": None,
                                                     "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}}

    def end(stop):
        return [{"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}, "usage": {"output_tokens": 1}},
                {"type": "message_stop"}]
    tool = [{"type": "content_block_start", "index": 0,
             "content_block": {"type": "tool_use", "id": "toolu_1", "name": "povforge_status", "input": {}}},
            {"type": "content_block_delta", "index": 0, "delta": {"type": "input_json_delta", "partial_json": "{}"}},
            {"type": "content_block_stop", "index": 0}]
    text = [{"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
            {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "ok-claude"}},
            {"type": "content_block_stop", "index": 0}]
    return [[start(), *tool, *end("tool_use")], [start(), *text, *end("end_turn")]]


def main(app_url: str) -> int:
    parts = urlsplit(app_url)

    def request(method: str, path: str, body=None, token: str = "") -> tuple[int, str]:
        conn = http.client.HTTPConnection(parts.hostname, parts.port, timeout=60)
        try:
            data = json.dumps(body or {}).encode() if method == "POST" else None
            headers = {"Content-Type": "application/json", "X-Povforge-Token": token} if method == "POST" else {}
            conn.request(method, path, body=data, headers=headers)
            response = conn.getresponse()
            return response.status, response.read().decode("utf-8")
        finally:
            conn.close()

    status, page = request("GET", "/")
    token = re.search(r'name="povforge-token" content="([^"]+)"', page)
    if status != 200 or not token:
        raise SystemExit("the app page did not answer")
    token = token.group(1)

    def post(path: str, body=None) -> dict:
        status, text = request("POST", path, body, token)
        if status != 200:
            raise SystemExit(f"{path} answered {status}: {ascii(text[:300])}")
        return json.loads(text)

    def ask(question: str, answer: str) -> None:
        post("/api/assistant/send", {"text": question})
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            chat = post("/api/assistant/chat")
            if not chat["busy"]:
                break
            time.sleep(0.2)
        else:
            raise SystemExit("the chat did not finish within a minute")
        kinds = [(i["kind"], i.get("name") or i.get("text") or i.get("en")) for i in chat["items"]]
        tools = [i for i in chat["items"] if i["kind"] == "tool"]
        if not tools or tools[-1]["name"] != "povforge_status" or tools[-1]["state"] != "done":
            raise SystemExit(f"the tool did not run: {ascii(kinds)}")
        if chat["items"][-1].get("text") != answer:
            raise SystemExit(f"no answer {answer!r}: {ascii(kinds)}")

    url, seen = provider("openai", openai_replies())
    post("/api/assistant/settings", {"provider": "custom", "url": url, "model": "stand-in"})
    ask("status?", "ok-openai")
    if len(seen) != 2 or seen[1]["body"]["messages"][-1].get("role") != "tool":
        raise SystemExit("the OpenAI-format stand-in did not get the tool result back")

    url, seen = provider("anthropic", anthropic_replies())
    post("/api/assistant/settings", {"provider": "claude", "url": url, "model": "claude-opus-5-5"})
    info = post("/api/assistant/key", {"provider": "claude", "url": url, "key": KEY})
    claude = next(p for p in info["providers"] if p["id"] == "claude")
    if claude["saved"] != "••••abcd" or KEY in json.dumps(info):
        raise SystemExit(f"the key was not sealed as expected: {ascii(claude)}")
    ask("status?", "ok-claude")
    if len(seen) != 2 or seen[1]["body"]["messages"][-1]["content"][0]["type"] != "tool_result":
        raise SystemExit("the Anthropic stand-in did not get the tool result back")
    post("/api/assistant/key/delete", {"provider": "claude", "url": url})
    post("/api/assistant/reset")
    print("Assistant OK: OpenAI format and Claude, key sealed and removed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8766/"))
