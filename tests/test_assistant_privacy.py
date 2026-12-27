"""Consent and credential boundaries. Network tests use two loopback stand-ins."""
import base64
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from povforge.agent import service
from povforge.assistant import engine, keys, providers
from test_agent_service import agent
from test_assistant import KEY, chat, chunk, text_reply, tool_chunks


@pytest.fixture(autouse=True)
def isolated_keys(monkeypatch):
    # Exercise the record format on non-Windows runners too. The Windows DPAPI round-trip
    # and plaintext checks are covered separately in test_assistant.py.
    monkeypatch.setattr(keys, "protect", lambda data: data[::-1])
    monkeypatch.setattr(keys, "unprotect", lambda data: data[::-1])
    for variable in ("OPENAI_CUSTOM_HEADERS", "ANTHROPIC_CUSTOM_HEADERS"):
        monkeypatch.setenv(variable, "aUtHoRiZation: Bearer dummy-unrelated-env-key\nX-Api-Key: dummy-unrelated-env-key")


def assistant(tmp_path):
    return engine.Assistant(SimpleNamespace(prefs={}), tmp_path, lambda prefs: None)


def test_key_is_bound_to_the_provider_and_entire_address_even_after_restart(tmp_path):
    app = assistant(tmp_path)
    address = "https://relay.example/A/v1"
    app.configure({"url": address})
    app.set_key("deepseek", KEY, url=address)
    stored = app.keys.path.read_bytes()
    assert KEY.encode() not in stored and address.encode() not in stored
    for url in ("https://relay.example/a/v1", "https://relay.example:8443/A/v1",
                "https://elsewhere.example/A/v1", ""):
        changed = app.configure({"url": url})
        assert changed["key_reentry"] is True and "WXYZ" not in json.dumps(changed)
        with pytest.raises(engine.ProviderError):
            app._ready()
    assert app.keys.path.read_bytes() == stored
    restarted = assistant(tmp_path)
    assert not restarted.configure({"url": address})["key_reentry"]
    assert restarted._ready()[-1] == KEY
    # Moving an encrypted blob in the JSON must not transfer authorization.
    records = json.loads(stored)
    records["keys"]["claude"] = records["keys"]["deepseek"]
    app.keys.path.write_text(json.dumps(records), encoding="utf-8")
    assert app.keys.get("claude", address) is None
    assert app.keys.get("deepseek", address) == KEY


def test_legacy_keys_stay_on_disk_but_have_no_implicit_destination(tmp_path):
    app = assistant(tmp_path)
    old = base64.b64encode(keys.protect(KEY.encode())).decode()
    contents = json.dumps({"format": 1, "keys": {"deepseek": old, "claude": old}})
    app.keys.path.write_text(contents, encoding="utf-8")
    for url in ("", "https://relay.example/v1"):
        info = app.configure({"url": url})
        assert info["key_reentry"] and "WXYZ" not in json.dumps(info)
        with pytest.raises(engine.ProviderError):
            app._ready()
    assert app.keys.path.read_text(encoding="utf-8") == contents
    app.set_key("deepseek", KEY, url=info["url"])
    assert app._ready()[-1] == KEY
    assert json.loads(app.keys.path.read_text(encoding="utf-8"))["keys"]["claude"] == old


@pytest.mark.parametrize("contents", ["{", '{"format": 3, "keys": {}}', '{"keys":{"claude":{}}}'])
def test_saving_cannot_overwrite_an_unreadable_or_unknown_key_file(tmp_path, contents):
    app = assistant(tmp_path)
    app.keys.path.write_text(contents, encoding="utf-8")
    with pytest.raises(keys.BadKey):
        app.set_key("deepseek", KEY, url=app.info()["url"])
    assert app.keys.path.read_text(encoding="utf-8") == contents


def test_required_key_never_follows_an_address_change_or_stale_save(chat):
    first = chat.provider()
    save = {"provider": "deepseek", "key": KEY, "url": first.url}
    chat.page("/api/assistant/key", save)
    first.script = [text_reply("first")]
    chat.page("/api/assistant/send", {"text": "first question"})
    chat.wait(lambda state: not state["busy"])
    second = chat.provider()
    for bad in (save, {"provider": "deepseek", "key": KEY}, {**save, "provider": "claude", "url": second.url}):
        _, raw = chat.page("/api/assistant/key", bad, expect=400)
        assert KEY not in raw
    for action in ("models", "test", "send"):
        chat.page("/api/assistant/" + action, {"text": "second question"}, expect=400)
    assert not second.requests
    chat.page("/api/assistant/settings", {"provider": "deepseek", "url": first.url})
    chat.page("/api/assistant/models")
    assert first.requests[-1]["headers"]["authorization"] == f"Bearer {KEY}"
    chat.page("/api/assistant/settings", {"provider": "deepseek", "url": second.url})
    chat.page("/api/assistant/key", {**save, "url": second.url, "key": "dummy-replacement"})
    second.script = [text_reply("second")]
    chat.page("/api/assistant/send", {"text": "second question"})
    chat.wait(lambda state: not state["busy"])
    assert second.requests[0]["headers"]["authorization"] == "Bearer dummy-replacement"
    assert "first question" not in json.dumps(second.requests)


def test_optional_key_does_not_travel_to_a_new_address(chat, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "dummy-unrelated-env-key")
    first = chat.provider(name="custom")
    chat.page("/api/assistant/settings", {"provider": "custom", "model": "stand-in"})
    chat.page("/api/assistant/key", {"provider": "custom", "key": KEY, "url": first.url})
    second = chat.provider(name="custom")
    second.script = [text_reply("pong"), text_reply("second")]
    chat.page("/api/assistant/test")
    chat.page("/api/assistant/models")
    chat.page("/api/assistant/send", {"text": "hello"})
    chat.wait(lambda state: not state["busy"])
    assert len(second.requests) == 3
    for request in second.requests:
        assert "authorization" not in request["headers"]
        assert KEY not in json.dumps(request) and "dummy-unrelated-env-key" not in json.dumps(request)


def test_a_stale_window_cannot_send_to_a_different_keyless_endpoint(chat):
    first = chat.provider(name="ollama")
    chat.page("/api/assistant/settings", {"provider": "ollama", "model": "stand-in"})
    second = chat.provider(name="ollama")
    for action in ("models", "test", "send"):
        for target in ({"provider": "ollama", "url": first.url}, {"provider": "custom", "url": second.url},
                       {"provider": "ollama"}, {"url": second.url}):
            chat.page("/api/assistant/" + action, {**target, "text": "private test"}, expect=400)
    assert not first.requests and not second.requests
    target = {"provider": "ollama", "url": second.url}
    second.script = [text_reply("pong"), text_reply("hi")]
    for action in ("models", "test", "send"):
        chat.page("/api/assistant/" + action, {**target, "text": "private test"})
    chat.wait(lambda state: not state["busy"])
    assert not first.requests and len(second.requests) == 3


def test_failed_save_cannot_change_the_active_endpoint(tmp_path):
    def fail(_prefs):
        raise OSError("write failed")

    app = engine.Assistant(SimpleNamespace(prefs={"lang": "en"}), tmp_path, fail)
    before = app.choice()
    with pytest.raises(OSError):
        app.configure({"provider": "ollama", "url": "https://remote.example/v1", "model": "stand-in"})
    assert app.choice() == before and app.app.prefs == {"lang": "en"}


def test_error_detail_is_redacted_before_truncation():
    import openai
    error = RuntimeError("x" * 286 + KEY)
    notice = engine.explain(openai, error, ("服务", "Service"), KEY)
    assert KEY[:10] not in notice.zh and KEY[:10] not in notice.en


def test_lyrics_wait_for_consent_and_submit_only_the_previewed_query(chat, monkeypatch):
    fake = chat.provider()
    chat.page("/api/assistant/key", {"provider": "deepseek", "url": fake.url, "key": KEY})
    calls = []
    monkeypatch.setattr(service, "call", lambda app, name, args, **kw: calls.append((name, args)) or {})
    args = {"video": "demo.mp4", "song": "turnin", "method": "online", "translate": True}
    for allow in (False, True):
        fake.script = [
            ("sse", [*tool_chunks("add", "add_lyrics", args), chunk(finish="tool_calls")], False),
            text_reply("done"),
        ]
        chat.page("/api/assistant/send", {"text": "lyrics"})
        snap = chat.wait(lambda state: any(item.get("state") == "waiting" for item in state["items"]))
        item = next(item for item in snap["items"] if item.get("state") == "waiting")
        for question in item["ask"].values():
            assert "LRCLIB" in question and "Turnin" in question and "MyMemory" in question
        assert not calls
        chat.page("/api/assistant/settings", {"provider": "ollama"}, expect=400)
        chat.page("/api/assistant/settings", {"provider": "deepseek", "url": "https://other.example/v1"}, expect=400)
        assert chat.page("/api/assistant")[0]["url"] == fake.url
        if allow:
            chat.app.prefs["music_library"][0]["path"] = "different.wav"
        chat.page("/api/assistant/confirm", {"item": item["id"], "allow": allow})
        chat.wait(lambda state: not state["busy"])
        assert calls == ([("add_lyrics", {**args, "query": "Turnin"})] if allow else [])
    assert all("Turnin" not in json.dumps(post["body"]) for post in fake.posts())


@pytest.mark.parametrize("style,name", [("openai", "deepseek"), ("anthropic", "claude")])
def test_redirects_do_not_receive_keys_or_messages(chat, style, name):
    destination = chat.provider(style, name)
    source = chat.provider(style, name)
    source.redirect = destination.url
    chat.page("/api/assistant/key", {"provider": name, "key": KEY, "url": source.url})
    for action in ("models", "test"):
        chat.page("/api/assistant/" + action, expect=400)
    chat.page("/api/assistant/send", {"text": "private test"})
    chat.wait(lambda state: not state["busy"])
    assert len(source.requests) >= 3
    for request in source.requests:
        assert request["headers"]["authorization"] == f"Bearer {KEY}"
        assert "dummy-unrelated-env-key" not in json.dumps(request)
    assert not destination.requests


def test_in_flight_request_uses_one_pair_while_settings_change(tmp_path, monkeypatch):
    app = assistant(tmp_path)
    old, new = "https://first.example/v1", "https://second.example/v1"
    app.configure({"url": old})
    app.set_key("deepseek", KEY, url=old)
    entered, resume = threading.Event(), threading.Event()
    requests = []

    def make_chat(provider, model, url, key, *args):
        entered.set()
        assert resume.wait(5)
        return SimpleNamespace(test=lambda: requests.append((url, key)))

    monkeypatch.setattr(engine, "make_chat", make_chat)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(app.test)
        assert entered.wait(5)
        try:
            app.configure({"url": new})
            with pytest.raises(engine.ProviderError):
                app.set_key("deepseek", KEY, url=old)
            app.set_key("deepseek", "dummy-replacement", url=new)
        finally:
            resume.set()
        assert pending.result() == {"ok": True}
    app.test()
    assert requests == [(old, KEY), (new, "dummy-replacement")]


def test_ollama_locality_and_http_key_policy_follow_the_actual_address(tmp_path):
    app = assistant(tmp_path)
    assert app.configure({"provider": "ollama"})["loopback"] is True
    assert app.configure({"url": "http://[::1]:11434/v1"})["loopback"] is True
    for address in ("http://192.168.1.20:11434/v1", "https://remote.example/v1"):
        info = app.configure({"url": address, "model": "stand-in"})
        assert info["url"] == address and info["loopback"] is False
        assert app._ready()[-1] == ""
        with pytest.raises(engine.ProviderError):
            app.set_key("ollama", KEY, url=address)
    lan = "http://192.168.1.20/v1"
    with pytest.raises(providers.BadSetting):
        app.configure({"provider": "deepseek", "url": lan})
    app.configure({"provider": "custom", "url": lan})
    with pytest.raises(providers.BadSetting):
        app.set_key("custom", KEY, url=lan)
    assert not app.keys.path.exists()


@pytest.mark.parametrize("url", [
    "https://example.com/v1?private=hidden", "https://example.com/v1#hidden", "https://example.com/v1?",
    "https://@example.com", "https://hidden@example.com", "https://example.com:0", "https://[::1",
    "https://example.com\\@elsewhere.example", "https://exam\nple.com", "http://remote.localhost/v1",
    "http://0.0.0.0/v1", "http://192.0.2.1/v1", "http://127.0.0.1%2eexample.com/v1",
])
def test_ambiguous_or_secret_bearing_urls_are_refused_without_echo(url):
    with pytest.raises(providers.BadSetting) as error:
        providers.check_url(url)
    assert "hidden" not in str(error.value)


def _displayed(info):
    return {k: info[k] for k in ("provider", "url", "model", "settings_revision") if k in info}


def test_old_window_cannot_change_the_new_provider_or_delete_its_key(chat):
    first = chat.provider()
    stale, _ = chat.page("/api/assistant/key", {"provider": "deepseek", "key": KEY, "url": first.url})
    second = chat.provider()
    current, _ = chat.page("/api/assistant/key", {"provider": "deepseek", "key": "dummy-new", "url": second.url})
    chat.page("/api/assistant/key/delete", _displayed(stale), expect=400)
    chat.page("/api/assistant/key/delete", {"provider": "deepseek"}, expect=400)
    assert chat.app.assistant.keys.get("deepseek", second.url) == "dummy-new"

    chat.provider(name="ollama")
    before = chat.app.assistant.choice()
    for edit in ({"model": "another"}, {"url": first.url}):
        chat.page("/api/assistant/settings", {**edit, "expected": _displayed(current)}, expect=400)
        chat.page("/api/assistant/settings", edit, expect=400)
        assert chat.app.assistant.choice() == before
    assert not first.requests and not second.requests


def test_stale_model_and_replaced_key_block_old_window_actions(chat):
    fake = chat.provider(name="custom")
    initial, _ = chat.page("/api/assistant/settings", {"provider": "custom", "model": "first"})
    changed, _ = chat.page("/api/assistant/settings", {"expected": _displayed(initial), "model": "next"})
    for action in ("test", "models", "send"):
        chat.page("/api/assistant/" + action, {**_displayed(initial), "text": "private"}, expect=400)
    chat.page("/api/assistant/key", {**_displayed(initial), "key": KEY}, expect=400)
    current, _ = chat.page("/api/assistant/key", {**_displayed(changed), "key": KEY})
    for action in ("key/delete", "key", "send"):
        chat.page("/api/assistant/" + action,
                  {**_displayed(changed), "text": "private", "key": "dummy-other"}, expect=400)
    assert chat.app.assistant.keys.get("custom", fake.url) == KEY
    assert not fake.requests
    chat.page("/api/assistant/key/delete", _displayed(current))
    assert chat.app.assistant.keys.get("custom", fake.url) is None


def test_reset_and_double_click_cannot_reuse_a_tool_confirmation(chat, monkeypatch):
    fake = chat.provider()
    chat.page("/api/assistant/key", {"provider": "deepseek", "key": KEY, "url": fake.url})
    calls = []
    monkeypatch.setattr(service, "call", lambda app, name, args, **kw: calls.append((name, args)) or {})

    def pending(method):
        args = {"video": "demo.mp4", "song": "turnin", "method": method, "translate": method == "online"}
        fake.script = [
            ("sse", [*tool_chunks("add", "add_lyrics", args), chunk(finish="tool_calls")], False),
            text_reply("done"),
        ]
        chat.page("/api/assistant/send", {"text": "lyrics"})
        snap = chat.wait(lambda s: any(t.get("state") == "waiting" for t in s["items"]))
        return next(t["id"] for t in snap["items"] if t.get("state") == "waiting")

    old = pending("recognize")
    chat.page("/api/assistant/confirm", {"item": old, "allow": False})
    chat.wait(lambda s: not s["busy"])
    chat.page("/api/assistant/reset")
    current = pending("online")
    chat.page("/api/assistant/confirm", {"item": old, "allow": True}, expect=400)
    assert old != current
    assistant = chat.app.assistant
    # Hold the lock so the worker hasn't consumed the first response yet.
    with assistant._lock:
        assistant.confirm(current, False)
        with pytest.raises(engine.ProviderError):
            assistant.confirm(current, True)
    chat.wait(lambda s: not s["busy"])
    assert not calls
