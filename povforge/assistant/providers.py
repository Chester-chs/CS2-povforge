"""The companies the chat can ask, listed one by one, with the address of each one's API.

Every provider but Anthropic speaks the OpenAI Chat Completions format with function calling;
Claude goes through Anthropic's own SDK (claude.py). The model names are suggestions checked
against each provider's documentation on 2026-12-09: names change often, so the page can
also fetch the provider's current list, and any name can be typed. A provider's address can
be changed (a workspace domain, a relay), and must then be https unless it is this PC or the
local network."""
from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlsplit

# kind: "openai" (OpenAI-compatible) or "anthropic". key: True = needed, False = not used,
# "optional". extra: fields added to every request body. headers: sent with every request.
PROVIDERS: list[dict] = [
    {"id": "deepseek", "zh": "DeepSeek（深度求索）", "en": "DeepSeek", "kind": "openai",
     "url": "https://api.deepseek.com", "models": ["deepseek-flash", "deepseek-v4-pro"],
     "keys": "https://platform.deepseek.com/api_keys"},
    {"id": "qwen", "zh": "通义千问（阿里云百炼）", "en": "Qwen (Alibaba Cloud Model Studio)", "kind": "openai",
     "url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
     "models": ["qwen3.7-plus", "qwen4-max", "qwen3.8-flash"], "keys": "https://bailian.console.aliyun.com/",
     "note": ("百炼推荐业务空间专属地址，可以在下面改；国际站用 dashscope-intl.aliyuncs.com。",
              "Model Studio recommends your workspace's own address, which you can enter below; "
              "the international site is dashscope-intl.aliyuncs.com.")},
    {"id": "kimi", "zh": "Kimi（月之暗面）", "en": "Kimi (Moonshot AI)", "kind": "openai",
     "url": "https://api.moonshot.cn/v1", "models": ["kimi-k3.1-pro", "kimi-k3"],
     "keys": "https://platform.kimi.com/",
     "note": ("国际站的 Key 请把地址改成 https://api.moonshot.ai/v1。",
              "For a key of the international site, change the address to https://api.moonshot.ai/v1.")},
    {"id": "zhipu", "zh": "智谱 GLM", "en": "Zhipu GLM", "kind": "openai",
     "url": "https://open.bigmodel.cn/api/paas/v4", "models": ["glm-5.3", "glm-4.7-flash"],
     "keys": "https://open.bigmodel.cn/", "extra": {"tool_stream": True},
     "note": ("glm-4.7-flash 免费；Z.ai 国际站的 Key 请把地址改成 https://api.z.ai/api/paas/v4。",
              "glm-4.7-flash is free. For a Z.ai key, change the address to https://api.z.ai/api/paas/v4.")},
    {"id": "doubao", "zh": "豆包（火山方舟）", "en": "Doubao (Volcengine Ark)", "kind": "openai",
     "url": "https://ark.cn-beijing.volces.com/api/v3",
     "models": ["doubao-seed-2-1-pro-260915", "doubao-seed-2-1-lite-260915"],
     "keys": "https://console.volcengine.com/ark/",
     "note": ("先在火山方舟控制台开通所选模型；模型名也可以填接入点 ID（ep-…）。",
              "Activate the model in the Ark console first; an endpoint ID (ep-…) also works as the model.")},
    {"id": "minimax", "zh": "MiniMax（稀宇科技）", "en": "MiniMax", "kind": "openai",
     "url": "https://api.minimax.cn/v1", "models": ["MiniMax-M4", "MiniMax-M3.1-Flash"],
     "keys": "https://platform.minimax.cn/", "extra": {"reasoning_split": True},
     "note": ("国际站的 Key 请把地址改成 https://api.minimax.io/v1。",
              "For a key of the international site, change the address to https://api.minimax.io/v1.")},
    {"id": "siliconflow", "zh": "硅基流动（多家开源模型）", "en": "SiliconFlow (open models)", "kind": "openai",
     "url": "https://api.siliconflow.cn/v1", "models": [], "keys": "https://cloud.siliconflow.cn/",
     "note": ("点「获取模型列表」挑一个支持工具调用的模型。国际站用 https://api.siliconflow.com/v1。",
              "Use “Fetch models” and pick one that supports tools. The international site is "
              "https://api.siliconflow.com/v1.")},
    {"id": "openai", "zh": "OpenAI（GPT）", "en": "OpenAI (GPT)", "kind": "openai",
     "url": "https://api.openai.com/v1", "models": ["gpt-6.2-sol", "gpt-6.2-astra", "gpt-6-luna"],
     "keys": "https://platform.openai.com/api-keys"},
    {"id": "gemini", "zh": "Google Gemini", "en": "Google Gemini", "kind": "openai",
     "url": "https://generativelanguage.googleapis.com/v1beta/openai/",
     "models": ["gemini-3.8-flash", "gemini-4-hydrogen", "gemini-3.5-flash-lite"],
     "keys": "https://aistudio.google.com/apikey"},
    {"id": "claude", "zh": "Anthropic Claude", "en": "Anthropic Claude", "kind": "anthropic",
     "url": "https://api.anthropic.com", "models": ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"],
     "keys": "https://platform.claude.com/"},
    {"id": "openrouter", "zh": "OpenRouter（多家模型）", "en": "OpenRouter (many providers)", "kind": "openai",
     "url": "https://openrouter.ai/api/v1", "models": [], "keys": "https://openrouter.ai/",
     "headers": {"HTTP-Referer": "https://github.com/Chester-chs/CS2-povforge", "X-OpenRouter-Title": "PovForge"},
     "note": ("点「获取模型列表」挑一个模型，名字像 deepseek/… 或 ~openai/gpt-sol-latest。",
              "Use “Fetch models” and pick one; names look like deepseek/… or ~openai/gpt-sol-latest.")},
    {"id": "ollama", "zh": "本地 Ollama（不联网）", "en": "Local Ollama (offline)", "kind": "openai",
     "url": "http://127.0.0.1:11434/v1", "models": [], "keys": "https://ollama.com/download", "key": False,
     "note": ("在本机运行，不需要 Key，也不会把内容发到网上。要选支持工具调用的模型（如 qwen3）。",
              "Runs on this PC: no key, and nothing leaves it. Pick a model that supports tools, such as qwen3.")},
    {"id": "custom", "zh": "自定义（OpenAI 兼容接口）", "en": "Custom (OpenAI-compatible)", "kind": "openai",
     "url": "", "models": [], "keys": "", "key": "optional",
     "note": ("填任何兼容 OpenAI Chat Completions 和工具调用的地址，例如 LM Studio 或公司内部网关。",
              "Any address that speaks OpenAI Chat Completions with tools, such as LM Studio or a company gateway.")},
]
BY_ID = {p["id"]: p for p in PROVIDERS}
DEFAULT = "deepseek"

_MODEL = re.compile(r"[^\s\x00-\x1f\x7f]{1,200}")


class BadSetting(ValueError):
    """A provider, model or address that can't be used; the message is in Chinese and English."""


def get(provider_id) -> dict:
    if provider_id not in BY_ID:
        raise BadSetting(f"没有这个服务商 / Unknown provider: {provider_id}")
    return BY_ID[provider_id]


def needs_key(provider: dict) -> bool:
    return provider.get("key", True) is True


def check_model(model) -> str:
    text = model.strip() if isinstance(model, str) else ""
    if not _MODEL.fullmatch(text):
        raise BadSetting("模型名不能为空，也不能有空格 / The model name must be one word, without spaces")
    return text


def _nearby(host: str) -> bool:
    """This PC or the local network, where plain http is acceptable."""
    if host.lower() in ("localhost",) or host.lower().endswith(".localhost"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private or ip.is_link_local


def check_url(url) -> str:
    text = url.strip() if isinstance(url, str) else ""
    parts = urlsplit(text) if 0 < len(text) <= 300 else None
    try:
        port_ok = parts is not None and (parts.port is None or parts.port > 0)
    except ValueError:
        port_ok = False
    if (not port_ok or parts.scheme not in ("http", "https") or not parts.hostname
            or parts.username or parts.password or parts.fragment or any(c.isspace() for c in text)):
        raise BadSetting("接口地址应该像 https://api.example.com/v1 / The address should look like https://api.example.com/v1")
    if parts.scheme == "http" and not _nearby(parts.hostname):
        raise BadSetting("除了本机和局域网，接口地址必须用 https，否则 API Key 会明文传输 / "
                         "Use https for addresses outside this PC and your network, or the key travels unencrypted")
    return text


def loopback(url: str) -> bool:
    """An address on this PC: reached directly, never through the system proxy."""
    host = urlsplit(url).hostname or ""
    if host.lower() == "localhost" or host.lower().endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def for_page(zh: bool, hints: dict[str, str]) -> list[dict]:
    """What the settings page shows of each provider: never a key, only whether one is saved."""
    out = []
    for p in PROVIDERS:
        note = p.get("note")
        out.append({"id": p["id"], "name": p["zh" if zh else "en"], "url": p["url"], "models": list(p["models"]),
                    "keys": p["keys"], "key": p.get("key", True), "kind": p["kind"],
                    "note": (note[0] if zh else note[1]) if note else "",
                    "saved": hints.get(p["id"], "")})
    return out
