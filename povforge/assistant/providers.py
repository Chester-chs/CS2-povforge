"""The companies the chat can ask, listed one by one, with the address of each one's API.

Every provider but Anthropic speaks the OpenAI Chat Completions format with function calling;
Claude goes through Anthropic's own SDK (claude.py). The model names are suggestions checked
against each provider's documentation on 2026-12-09: names change often, so the page can
also fetch the provider's current list, and any name can be typed. A provider's address can
be changed (a workspace domain, a relay). Only this PC may receive keys over plain HTTP."""
from __future__ import annotations

import ipaddress
import os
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
    {"id": "ollama", "zh": "Ollama", "en": "Ollama", "kind": "openai",
     "url": "http://127.0.0.1:11434/v1", "models": [], "keys": "https://ollama.com/download", "key": False,
     "note": ("默认连接本机，无需 Key。更改地址或使用云端模型可能会把内容发到外部。请选择支持工具调用的模型。",
              "Connects to this PC by default, without a key. Other addresses or cloud models may send data "
              "elsewhere. Choose a model that supports tools.")},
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
    if not isinstance(provider_id, str) or provider_id not in BY_ID:
        raise BadSetting("没有这个服务商 / Unknown provider")
    return BY_ID[provider_id]


def needs_key(provider: dict) -> bool:
    return provider.get("key", True) is True


def check_model(model) -> str:
    text = model.strip() if isinstance(model, str) else ""
    if not _MODEL.fullmatch(text):
        raise BadSetting("模型名不能为空，也不能有空格 / The model name must be one word, without spaces")
    return text


def _lan(host: str) -> bool:
    """Private LAN addresses for keyless servers. Reserved ranges are not all LANs."""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_link_local or any(ip in ipaddress.ip_network(block)
                                   for block in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7"))


def check_url(url, *, with_key: bool = False) -> str:
    text = url.strip() if isinstance(url, str) else ""
    try:
        parts = urlsplit(text) if 0 < len(text) <= 300 else None
        valid = (parts is not None and parts.scheme in ("http", "https") and parts.hostname
                 and parts.username is None and parts.password is None
                 and not parts.netloc.endswith(":") and (parts.port is None or parts.port > 0)
                 and "%" not in parts.netloc and not re.search(r"[\\?#\s\x00-\x1f\x7f]", text))
    except ValueError:
        valid = False
    if not valid:
        raise BadSetting("请填写不带账号、密码、查询参数或片段的接口地址，如 https://api.example.com/v1 / "
                         "Enter a base URL without credentials, query or fragment, such as https://api.example.com/v1")
    if parts.scheme == "http" and not loopback(text) and (with_key or not _lan(parts.hostname)):
        raise BadSetting("发送 API Key 到本机以外的地址必须用 HTTPS。仅无密钥的局域网服务可用 HTTP。 / "
                         "Use HTTPS outside this PC. Only keyless LAN services may use HTTP.")
    return text


def loopback(url: str) -> bool:
    """An address on this PC: reached directly, never through the system proxy."""
    host = urlsplit(url).hostname or ""
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def isolated_headers(sdk, variable: str, key: str) -> dict:
    """Both SDKs also load arbitrary headers from the environment. They may contain
    credentials for a different service. Override these by name without changing the process."""
    headers = {}
    for line in os.environ.get(variable, "").split("\n"):
        name, sep, _ = line.partition(":")
        if sep:
            name = name.strip()
            headers[name] = f"Bearer {key}" if key and name.lower() == "authorization" else sdk.Omit()
    return headers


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
