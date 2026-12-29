"""Simulated chat, queue and application transport. No providers, credentials or live app."""
import asyncio
import json
from types import SimpleNamespace

import pytest

from povforge.agent import bridge, client, mcp_server, service
from povforge.assistant import engine
from povforge.assistant.openai_compat import OpenAIChat
from povforge.gui import server


def conversation(tmp_path, adapter):
    app = SimpleNamespace(prefs={}, queue=SimpleNamespace(snapshot=lambda: {"items": []}))
    assistant = engine.Assistant(app, tmp_path, lambda _: None)
    chat = engine._Chat({"id": "test"}, "model", "test", adapter, "")
    assistant._chat = chat
    return assistant, chat


@pytest.mark.parametrize("reason", ["initial", "retry"])
def test_stop_prevents_starting_or_retrying_another_request(tmp_path, reason):
    calls = []

    def respond(sink):
        calls.append(1)
        chat.cancel.set()
        raise engine.RetryTurn

    assistant, chat = conversation(tmp_path, SimpleNamespace(respond=respond))
    if reason == "initial":
        chat.cancel.set()
    assert assistant._respond(chat) is None
    assert len(calls) == (reason == "retry")


def test_a_broken_stream_cannot_leave_a_permanent_typing_indicator(tmp_path):
    def respond(sink):
        sink.text("partial response")
        raise ValueError("internal diagnostics")

    assistant, chat = conversation(tmp_path, SimpleNamespace(add_user=lambda text: None, respond=respond))
    assistant._turn(chat, "test", None)
    snap = assistant.snapshot()
    assert not snap["busy"] and snap["items"][0]["done"]
    assert "internal diagnostics" not in json.dumps(snap)


def streamed_reply(names, finish):
    # Stream the real adapter's input objects without constructing an SDK client.
    adapter = OpenAIChat.__new__(OpenAIChat)
    adapter.sdk = SimpleNamespace(APIError=RuntimeError)
    adapter.model, adapter.system, adapter.tools, adapter.history = "test", "", [], []
    calls = []
    for slot, (call_id, name) in enumerate(names):
        args = {"demo": "sample.dem", "player": "A"} if name == "add_match_recording" else {}
        function = SimpleNamespace(name=name, arguments=json.dumps(args))
        calls.append(SimpleNamespace(index=slot, id=call_id, function=function, model_extra={}))
    delta = SimpleNamespace(content="hello", tool_calls=calls, model_extra={})
    choice = SimpleNamespace(index=0, finish_reason=finish, delta=delta)
    replies = iter([[SimpleNamespace(choices=[choice])], []])
    adapter._create = lambda **kwargs: (chunk for chunk in next(replies))
    return adapter


@pytest.mark.parametrize("names, finish, error", [
    ([("a", "add_match_recording")], None, "ended early"),
    ([("a", "povforge_status"), ("b", "pause_queue")], None, "ended early"),
    ([("a", "add_match_recording"), ("a", "add_match_recording")], "tool_calls", "repeated"),
])
def test_an_ambiguous_tool_reply_never_writes_or_enters_history(tmp_path, monkeypatch, names, finish, error):
    adapter = streamed_reply(names, finish)
    assistant, chat = conversation(tmp_path, adapter)
    calls = []
    monkeypatch.setattr(service, "call", lambda *args, **kw: calls.append(args) or {})
    assistant._turn(chat, "test", None)
    assert not calls and adapter.history == [{"role": "user", "content": "test"}]
    assert error in assistant.snapshot()["items"][-1]["en"]


@pytest.mark.parametrize("names, finish", [
    ([], None),
    ([("a", "povforge_status")], None),
    ([("a", "add_match_recording")], "stop"),
    ([("a", "add_match_recording"), ("b", "add_match_recording")], "tool_calls"),
])
def test_compatible_streams_still_deliver_text_and_distinct_calls(tmp_path, names, finish):
    adapter = streamed_reply(names, finish)
    assistant, chat = conversation(tmp_path, adapter)
    reply = assistant._respond(chat)
    assert reply.text == "hello" and [(c.id, c.name) for c in reply.calls] == names
    assert assistant.snapshot()["items"][0]["done"]


@pytest.mark.parametrize("action", ["start_queue", "cancel_recording", "remove_queued"])
def test_queue_approval_never_applies_to_a_changed_target(tmp_path, monkeypatch, action):
    assistant, chat = conversation(tmp_path, None)
    queue = [{"id": 1, "name": "fixture", "state": "queued"}]
    job = {"item": 1, "state": "running", "title": "fixture"}
    assistant.app.queue.snapshot = lambda: {"items": [dict(i) for i in queue]}
    assistant.app.job = SimpleNamespace(snapshot=lambda: dict(job))
    calls = []

    def approve(*args):
        # Same title and count, but a different recording or queue item by the time of the click.
        job["item"] = 2
        queue[0]["id"] = 2
        return True

    monkeypatch.setattr(assistant, "_ask", approve)
    monkeypatch.setattr(engine, "_invalid", lambda call: "")
    monkeypatch.setattr(service, "call", lambda *a, **kw: calls.append(1) or {})
    args = {"id": 1} if action == "remove_queued" else {}
    ok, text = assistant._tool(chat, engine.Call("call", action, args), None)
    assert not ok and not calls and "changed" in text
    assert assistant.snapshot()["items"][-1]["state"] == "error"


@pytest.fixture
def approved_queue(tmp_path, monkeypatch):
    """Exercise real queue transitions without starting a process or inspecting this PC."""
    from povforge import preflight

    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path))
    assistant, chat = conversation(tmp_path, None)
    app = assistant.app
    app.setup = SimpleNamespace(status=lambda: {})
    app.job = server.Job()
    app.queue = server.Queue(app.job, app.prefs)
    monkeypatch.setattr(app.job, "_launch", lambda *args: None)
    monkeypatch.setattr(server, "recording_storage", lambda *args: [])
    monkeypatch.setattr(preflight, "environment", lambda *args: [])
    monkeypatch.setattr(assistant, "_ask", lambda *args: True)
    app.queue.add("a.dem", "1", "A", [1], "", hold=True)

    def call(name, **args):
        return assistant._tool(chat, engine.Call("call", name, args), None)

    return app.queue, app.job, call


def test_start_rechecks_the_approved_queue_after_preflight(approved_queue, monkeypatch):
    queue, job, call = approved_queue

    def replace_waiting(prefs, first):
        assert first["id"] == 1
        queue.remove(1)
        queue.add("b.dem", "2", "B", [1], "", hold=True)
        return []

    monkeypatch.setattr(server, "recording_storage", replace_waiting)
    assert call("start_queue") == (False, service.QUEUE_CHANGED)
    assert job.state == "idle" and queue.paused
    assert [(i["id"], i["state"]) for i in queue.items] == [(2, "queued")]


def test_resume_checks_the_waiting_items_even_during_a_recording(approved_queue, monkeypatch):
    queue, job, call = approved_queue
    queue.resume()
    queue.pause()
    queue.add("b.dem", "2", "B", [1], "", hold=True)
    resume = queue.resume

    def add_first(**kwargs):
        queue.add("c.dem", "3", "C", [1], "", hold=True)
        return resume(**kwargs)

    monkeypatch.setattr(queue, "resume", add_first)
    assert call("start_queue") == (False, service.QUEUE_CHANGED)
    assert queue.paused and job.item == 1


@pytest.mark.parametrize("retry", [False, True])
def test_cancel_cannot_stop_the_next_recording_or_a_retry(approved_queue, monkeypatch, retry):
    queue, job, call = approved_queue
    queue.resume()
    job.started -= 10  # The retry is a different run, even with a coarse system clock.
    if not retry:
        queue.add("b.dem", "2", "B", [1], "", hold=True)
    cancel = job.cancel

    def finish_first(**kwargs):
        # After service.cancel checked busy, before Job.cancel takes its lock.
        with job.lock:
            job.state = "error" if retry else "done"
        job.on_finish()
        if retry:
            queue.retry(1)
        return cancel(**kwargs)

    monkeypatch.setattr(job, "cancel", finish_first)
    assert call("cancel_recording") == (False, service.QUEUE_CHANGED)
    assert job.state == "running" and job.item == (1 if retry else 2)


def test_remove_does_not_report_success_if_the_recording_started(approved_queue, monkeypatch):
    queue, job, call = approved_queue
    remove = queue.remove

    def start_first(item_id, **kwargs):
        queue.resume()
        return remove(item_id, **kwargs)

    monkeypatch.setattr(queue, "remove", start_first)
    assert call("remove_queued", id=1) == (False, service.QUEUE_CHANGED)
    assert job.state == "running" and queue.items[0]["id"] == 1


def test_unchanged_approvals_still_apply(approved_queue):
    queue, job, call = approved_queue
    queue.add("b.dem", "2", "B", [1], "", hold=True)
    assert call("remove_queued", id=2)[0] and [i["id"] for i in queue.items] == [1]
    assert call("start_queue")[0] and job.state == "running"
    assert call("cancel_recording")[0] and job.state == "cancelled"


def test_json_arguments_cannot_override_an_empty_approval(approved_queue):
    queue, job, _ = approved_queue
    app = SimpleNamespace(queue=queue, job=job, prefs={}, setup=SimpleNamespace(status=lambda: {}))
    with pytest.raises(service.AgentError, match="changed"):
        service.call(app, "start", {"expected": None}, library=None, expected=())
    assert queue.paused and job.state == "idle"


def test_unexpected_tool_errors_are_not_sent_to_the_model_or_console(tmp_path, capsys, monkeypatch):
    assistant, chat = conversation(tmp_path, None)
    monkeypatch.setattr(engine, "_invalid", lambda call: "")

    def failure(*a, **kw):
        raise RuntimeError("private internal diagnostics")

    monkeypatch.setattr(service, "call", failure)
    ok, text = assistant._tool(chat, engine.Call("call", "povforge_status", {}), None)
    assert not ok and "private internal diagnostics" not in text + json.dumps(assistant.snapshot()) + capsys.readouterr().out


@pytest.mark.parametrize("action", ["add_match", "add_reel", "add_lyrics", "start", "cancel", "remove", "pause"])
def test_a_missing_reply_never_repeats_a_write(tmp_path, monkeypatch, action):
    api = client.AppClient(tmp_path, launch=False)
    calls = []

    def lost(*args):
        calls.append(action)
        raise TimeoutError

    monkeypatch.setattr(api, "_connect", lambda **kw: {})
    monkeypatch.setattr(api, "_post", lost)
    with pytest.raises(client.AppError, match="status"):
        api.call(action, {})
    assert calls == [action]


def test_read_requests_can_still_reconnect(tmp_path, monkeypatch):
    api = client.AppClient(tmp_path, launch=False)
    monkeypatch.setattr(api, "_connect", lambda **kw: kw)

    def attempt(info, *a):
        if not info.get("after_failure"):
            raise TimeoutError
        return {"ok": True}

    monkeypatch.setattr(api, "_post", attempt)
    assert api.call("status") == {"ok": True}


@pytest.mark.parametrize("suffix", ["0/", "99999/", "4567/path/", "abcd/"])
def test_a_damaged_app_address_is_not_used(tmp_path, suffix):
    (tmp_path / bridge.FILE).write_text(json.dumps({"pid": 1, "token": "sample",
                                                    "url": "http://127.0.0.1:" + suffix}), encoding="utf-8")
    assert not bridge.read(tmp_path)


def test_non_ascii_bearer_input_is_refused_without_a_server_error():
    messages = []

    async def send(item):
        messages.append(item)

    bad = {"type": "http", "headers": [(b"authorization", b"Bearer \xff")]}
    asyncio.run(mcp_server._Bearer(None, "sample")(bad, None, send))
    assert messages[0]["status"] == 401
