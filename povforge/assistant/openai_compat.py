"""The conversation with an OpenAI-compatible provider (DeepSeek, Qwen, Kimi, GLM, Doubao, MiniMax,
SiliconFlow, OpenAI, Gemini, OpenRouter, Ollama or any such address), through the openai SDK.

Replies stream with function calling. Whatever a provider adds to a reply and wants back on
the next request is sent back as it came: reasoning_content (DeepSeek, Kimi, GLM and MiniMax
answer 400 without it) and the extra fields of a tool call (Gemini's thought signature)."""
from __future__ import annotations

import json
import uuid

from . import providers, use_bundled_sdk
from .engine import READ_ONLY, TIMEOUT, Call, ProviderError, Reply, broken, explain

MODELS_MAX = 500


def _merge(into: dict, more: dict) -> None:
    """Extra fields of a streamed tool call: objects merge, anything else is taken as sent (a
    signature arrives whole, and a provider that repeats it must not get it back twice)."""
    for key, value in more.items():
        if isinstance(value, dict) and isinstance(into.get(key), dict):
            _merge(into[key], value)
        elif value is not None and value != "":
            into[key] = value


def _name(old: str, new: str) -> str:
    """A tool name as providers stream it: whole once, repeated, or growing."""
    if not old or new.startswith(old):
        return new
    return old if old.endswith(new) else old + new


class OpenAIChat:
    def __init__(self, *, model: str, url: str, key: str, system: str, tools: list[dict],
                 extra: dict | None = None, headers: dict | None = None,
                 label: tuple[str, str] = ("服务商", "the provider"), timeout: float = TIMEOUT):
        use_bundled_sdk("openai")
        import openai
        self.sdk = openai
        self.model, self.system, self.key, self.label = model, system, key, label
        self.extra = dict(extra) if extra else None
        # Never forward credentials or a conversation to redirect targets.
        url = providers.check_url(url, with_key=bool(key))
        http = openai.DefaultHttpxClient(trust_env=not providers.loopback(url), follow_redirects=False)
        # The SDK would add OPENAI_ORG_ID and OPENAI_PROJECT_ID from the environment to every request,
        # whichever company it goes to: only what the chosen provider needs is sent.
        sent = {**providers.isolated_headers(openai, "OPENAI_CUSTOM_HEADERS", key),
                "OpenAI-Organization": openai.Omit(), "OpenAI-Project": openai.Omit(), **(headers or {})}
        # The SDK validates an omitted Authorization header on each request, not in defaults.
        self._request_headers = {} if key else {"Authorization": openai.Omit()}
        self.client = openai.OpenAI(api_key=key or "none", base_url=url, max_retries=2,
                                    timeout=openai.Timeout(timeout, connect=min(20, timeout)),
                                    default_headers=sent, http_client=http)
        self.tools = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                         "parameters": t["schema"]}} for t in tools]
        self.history: list[dict] = []
        self._stream = None

    def _create(self, **kw):
        """A request, sent again without the provider's extra fields if it refuses them."""
        kw["extra_headers"] = self._request_headers
        try:
            return self.client.chat.completions.create(**kw, **({"extra_body": self.extra} if self.extra else {}))
        except self.sdk.BadRequestError:
            if not self.extra:
                raise
            self.extra = None       # an older model that doesn't know them: keep the request plain
            return self.client.chat.completions.create(**kw)

    def add_user(self, text: str) -> None:
        self.history.append({"role": "user", "content": text})

    def add_results(self, results: list[tuple[Call, bool, str]]) -> None:
        for call, ok, text in results:
            self.history.append({"role": "tool", "tool_call_id": call.id, "content": text if ok else f"ERROR: {text}"})

    def abort(self) -> None:
        stream = self._stream
        if stream is not None:
            stream.close()

    def respond(self, sink) -> Reply:
        sdk = self.sdk
        try:
            stream = self._create(model=self.model, messages=[{"role": "system", "content": self.system}, *self.history],
                                  tools=self.tools, stream=True)
        except sdk.APIError as e:
            raise explain(sdk, e, self.label, self.key) from None
        self._stream = stream
        text: list[str] = []
        reasoning: list[str] = []
        calls: dict = {}
        current: dict = {}      # a stream's index (or None) -> the call its pieces now belong to
        finish = None
        try:
            for chunk in stream:
                if sink.cancelled:
                    break
                for choice in chunk.choices or []:
                    if getattr(choice, "index", 0) not in (0, None):
                        continue
                    if choice.finish_reason:
                        finish = choice.finish_reason
                    delta = choice.delta
                    if delta is None:
                        continue
                    extra = delta.model_extra or {}
                    thought = extra.get("reasoning_content")
                    if isinstance(thought, str) and thought:
                        reasoning.append(thought)
                        sink.thinking()
                    elif isinstance(extra.get("reasoning"), str) and extra["reasoning"]:
                        sink.thinking()             # OpenRouter's name for it; nothing to send back
                    if delta.content:
                        text.append(delta.content)
                        sink.text(delta.content)
                    for tc in delta.tool_calls or []:
                        slot = getattr(tc, "index", None)
                        acc = calls.get(current.get(slot))
                        # A new id under an index already in use (or without any index) is a new call;
                        # pieces without an id belong to the call that index has now.
                        if acc is None or (tc.id and acc["id"] and tc.id != acc["id"]):
                            current[slot] = len(calls)
                            acc = calls[len(calls)] = {"id": "", "name": "", "args": [], "extra": {}}
                        if tc.id:
                            acc["id"] = tc.id
                        if tc.function is not None:
                            if tc.function.name:
                                acc["name"] = _name(acc["name"], tc.function.name)
                            if tc.function.arguments:
                                acc["args"].append(tc.function.arguments)
                        if tc.model_extra:
                            _merge(acc["extra"], tc.model_extra)
        except sdk.APIError as e:
            if sink.cancelled:
                return Reply(stop="cancelled")
            raise explain(sdk, e, self.label, self.key) from None
        except Exception as e:
            if sink.cancelled:          # closed from the Stop button while reading
                return Reply(stop="cancelled")
            if broken(e):
                raise ProviderError(f"和 {self.label[0]} 的连接断了，请重试。",
                                    f"The connection to {self.label[1]} broke; try again.") from None
            raise
        finally:
            self._stream = None
            try:
                stream.close()
            except Exception:
                pass
        if sink.cancelled:
            return Reply(stop="cancelled")
        content = "".join(text)
        built: list[Call] = []
        echoed: list[dict] = []
        for acc in calls.values():
            raw = "".join(acc["args"]).strip() or "{}"
            try:
                args = json.loads(raw)
            except ValueError:
                args = None
            if not isinstance(args, dict):
                args = None
            call = Call(acc["id"] or f"call_{uuid.uuid4().hex[:12]}", acc["name"], args, raw)
            built.append(call)
            echoed.append({"id": call.id, "type": "function", "function": {"name": call.name, "arguments": raw},
                           **{k: v for k, v in acc["extra"].items() if k not in ("id", "type", "function", "index")}})
        stop = {"length": "length", "content_filter": "filtered"}.get(finish or "", "end")
        if stop == "filtered" or (built and stop != "end"):
            return Reply(content, built, stop)          # not kept: the next request goes without it
        # A clean EOF may still cut off a tool round. Reject unsafe batches before
        # saving them, so the next request never has unanswered calls in its history.
        if not finish and any(call.name not in READ_ONLY for call in built):
            raise ProviderError("模型回复提前结束，未执行本次工具调用。",
                                "The reply ended early. No tools from this reply ran.")
        if len({call.id for call in built}) != len(built):
            raise ProviderError("模型回复中的工具调用编号重复，未执行本次工具调用。",
                                "The reply repeated a tool call ID. No tools from this reply ran.")
        message: dict = {"role": "assistant", "content": content if (content or not built) else None}
        if built:
            message["tool_calls"] = echoed
        if reasoning:
            message["reasoning_content"] = "".join(reasoning)
        self.history.append(message)
        return Reply(content, built, stop)

    def test(self) -> None:
        """One short request: the key, the model and the address all answer."""
        sdk = self.sdk
        try:
            stream = self._create(model=self.model, messages=[{"role": "user", "content": "ping"}], stream=True)
            try:
                for _ in stream:
                    break           # the first piece of the answer is enough
            finally:
                stream.close()
        except sdk.APIError as e:
            raise explain(sdk, e, self.label, self.key) from None

    def models(self) -> list[str]:
        sdk = self.sdk
        try:
            names = []
            for m in self.client.models.list(extra_headers=self._request_headers):
                if isinstance(getattr(m, "id", None), str):
                    names.append(m.id)
                if len(names) >= MODELS_MAX:
                    break
        except sdk.APIError as e:
            if isinstance(e, sdk.NotFoundError):
                raise ProviderError("这家服务商不提供模型列表，请照它的文档手动填写模型名。",
                                    "This provider doesn't list its models; type the name from its documentation.") from None
            raise explain(sdk, e, self.label, self.key) from None
        return sorted(set(names), key=str.lower)
