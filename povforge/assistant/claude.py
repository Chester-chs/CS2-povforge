"""The conversation with Claude, through Anthropic's own Python SDK (the Messages API, streamed),
not an OpenAI-compatibility layer.

The loop is written out rather than left to the SDK's tool runner, because three tools wait
for the user's click (engine.CONFIRM). The history only ever grows: each reply goes back
exactly as it came (thinking blocks included) and every tool_use gets its tool_result in one
user message. On Anthropic's own address the request also asks for:
- prompt caching of the system prompt, tools and history (each tool round re-sends them);
- eager_input_streaming on the tools, so the engine validates their input itself;
- server-side fallbacks ("default") on the models that offer them, so a safety decline is
  answered by the model Anthropic recommends instead of ending the reply.
A relay at another address may not pass those on, so it gets the plain request."""
from __future__ import annotations

from . import providers, use_bundled_sdk
from .engine import TIMEOUT, Call, ProviderError, Reply, RetryTurn, broken, explain

MAX_TOKENS = 64_000                 # a ceiling for a streamed reply, thinking included; not a target
EFFORT = "medium"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
FALLBACK_MODELS = ("claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5")
EFFORT_PREFIXES = ("claude-opus-5", "claude-sonnet-5", "claude-haiku-5", "claude-fable-5", "claude-mythos-5")
MODELS_MAX = 200


def echo(blocks: list) -> tuple[list, list]:
    """(blocks to send back, tool_use blocks to run). After a fallback inside the reply, what the
    declined model wrote before the last fallback block goes back as text only: its thinking
    and tool calls are left out, and the fallback block stays where it was."""
    boundary = max((i for i, b in enumerate(blocks) if b.type == "fallback"), default=-1)
    kept = [b for i, b in enumerate(blocks) if i >= boundary or b.type == "text"]
    run = [b for i, b in enumerate(blocks) if i > boundary and b.type == "tool_use"]
    return kept, run


class ClaudeChat:
    def __init__(self, *, model: str, url: str, key: str, system: str, tools: list[dict], official: bool,
                 label: tuple[str, str] = ("Claude", "Claude"), timeout: float = TIMEOUT):
        use_bundled_sdk("anthropic")
        import anthropic
        self.sdk = anthropic
        self.model, self.system, self.key, self.official, self.label = model, system, key, official, label
        url = providers.check_url(url, with_key=True)
        http = anthropic.DefaultHttpxClient(trust_env=not providers.loopback(url), follow_redirects=False)
        self.client = anthropic.Anthropic(api_key=key, base_url=url, max_retries=2,
                                          default_headers=providers.isolated_headers(anthropic, "ANTHROPIC_CUSTOM_HEADERS", key),
                                          timeout=anthropic.Timeout(timeout, connect=min(20, timeout)), http_client=http)
        eager = {"eager_input_streaming": True} if official else {}
        self.tools = [{"name": t["name"], "description": t["description"], "input_schema": t["schema"], **eager}
                      for t in tools]
        self.history: list[dict] = []
        self._stream = None

    def _request(self) -> dict:
        kw = dict(model=self.model, max_tokens=MAX_TOKENS, system=self.system, tools=self.tools,
                  messages=self.history)
        if self.model.startswith(EFFORT_PREFIXES):
            kw["output_config"] = {"effort": EFFORT}
        if self.official:
            kw["cache_control"] = {"type": "ephemeral"}
            if self.model in FALLBACK_MODELS:
                kw["betas"] = [FALLBACK_BETA]
                kw["fallbacks"] = "default"
        return kw

    def add_user(self, text: str) -> None:
        self.history.append({"role": "user", "content": text})

    def add_results(self, results: list[tuple[Call, bool, str]]) -> None:
        self.history.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": call.id, "content": text, **({} if ok else {"is_error": True})}
            for call, ok, text in results]})

    def abort(self) -> None:
        stream = self._stream
        if stream is not None:
            stream.close()

    def respond(self, sink) -> Reply:
        sdk = self.sdk
        try:
            with self.client.beta.messages.stream(**self._request()) as stream:
                self._stream = stream
                for event in stream:
                    if sink.cancelled:
                        break
                    if event.type == "text":
                        sink.text(event.text)
                    elif event.type == "thinking" or (event.type == "content_block_start" and
                                                      event.content_block.type in ("thinking", "redacted_thinking")):
                        sink.thinking()
                if sink.cancelled:
                    return Reply(stop="cancelled")
                final = stream.get_final_message()
        except ValueError:
            if sink.cancelled:
                return Reply(stop="cancelled")
            raise RetryTurn() from None     # tool input the SDK could not parse at all: ask again
        except sdk.APIError as e:
            if sink.cancelled:
                return Reply(stop="cancelled")
            raise explain(sdk, e, self.label, self.key) from None
        except Exception as e:
            if sink.cancelled:              # closed from the Stop button while reading
                return Reply(stop="cancelled")
            if broken(e):
                raise ProviderError(f"和 {self.label[0]} 的连接断了，请重试。",
                                    f"The connection to {self.label[1]} broke; try again.") from None
            raise
        finally:
            self._stream = None
        blocks = list(final.content)
        kept, run = echo(blocks)
        text = "".join(b.text for b in blocks if b.type == "text")
        calls = [Call(b.id, b.name, b.input if isinstance(b.input, dict) else None, str(b.input)) for b in run]
        stop = final.stop_reason
        if stop == "refusal":
            return Reply(text, [], "refusal")       # not kept; tools cut off by a decline never run
        if stop == "max_tokens" and calls:
            return Reply(text, calls, "length")     # a cut-off tool input parses as a partial object
        self.history.append({"role": "assistant", "content": kept})
        return Reply(text, calls, "length" if stop == "max_tokens" else "end")

    def test(self) -> None:
        sdk = self.sdk
        try:
            with self.client.messages.stream(model=self.model, max_tokens=1024,
                                             messages=[{"role": "user", "content": "ping"}]) as stream:
                for _ in stream:
                    break               # message_start: the key, model and address all answer
        except sdk.APIError as e:
            raise explain(sdk, e, self.label, self.key) from None

    def models(self) -> list[str]:
        sdk = self.sdk
        try:
            names = []
            for m in self.client.models.list():
                names.append(m.id)
                if len(names) >= MODELS_MAX:
                    break
        except sdk.APIError as e:
            raise explain(sdk, e, self.label, self.key) from None
        return names
