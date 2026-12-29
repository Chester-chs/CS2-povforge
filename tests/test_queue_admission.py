"""Invalid selections must not change the queue, the saved snapshot or who runs next."""
import io
import json
import os
from types import SimpleNamespace

import pytest

from povforge import queue_store
from povforge.gui import server
from test_gui import FakeJob


def post(queue, path, body):
    """Exercise request parsing and dispatch without a socket, app startup or a child process."""
    handler = server.make_handler(SimpleNamespace(job=queue.job, queue=queue, prefs={}))
    request = object.__new__(handler)
    request.path = path
    request.server = SimpleNamespace(server_address=("127.0.0.1", 12345))
    payload = json.dumps(body).encode()
    request.rfile = io.BytesIO(payload)
    request.headers = {"Content-Length": str(len(payload)), "Host": "127.0.0.1:12345",
                       "X-Povforge-Token": handler.csrf_token}
    response = {}
    request._json = lambda data, code=200: response.update(code=code, data=data)
    request.do_POST()
    return response["code"]


MATCH = {"path": "match.dem", "steamid": "1"}
CLIP = {"demo": "clip.dem", "steamid": "1", "round": 2}


@pytest.mark.parametrize("route,body", [
    ("/api/run", {**MATCH, "rounds": [0]}),
    ("/api/queue/add", {**MATCH, "rounds": [1001]}),
    ("/api/queue/add", {**MATCH, "rounds": "12"}),
    ("/api/queue/add", {**MATCH, "rounds": [True]}),
    ("/api/queue/add", {**MATCH, "rounds": [1.9]}),
    ("/api/queue/add", {**MATCH, "steamid": ""}),
    ("/api/queue/add", {**MATCH, "name": 1}),
    ("/api/queue/add", {**MATCH, "name": "\ud800"}),
    ("/api/queue/add", {**MATCH, "map": "x" * 8193}),
    ("/api/queue/add-reel", {"title": 123, "items": [CLIP]}),
    ("/api/queue/add-reel", {"items": [{**CLIP, "round": True}]}),
    ("/api/queue/add-reel", {"items": [{**CLIP, "round": 1.5}]}),
    ("/api/queue/add-reel", {"items": [CLIP] * 10001}),
])
def test_invalid_request_keeps_the_existing_snapshot(tmp_path, route, body):
    store = tmp_path / "queue.json"
    queue = server.Queue(FakeJob(), {}, store=store)
    queue.add("held.dem", "1", "held", [], "", hold=True)
    before = store.read_bytes()
    assert post(queue, route, body) == 400
    assert queue.next_id == 2 and len(queue.items) == 1 and not queue.job.started
    assert not queue.save_error and store.read_bytes() == before
    assert queue_store.load(store) == (queue.items, "")


def test_non_http_task_also_validated_before_admission(tmp_path):
    queue = server.Queue(FakeJob(), {}, store=tmp_path / "queue.json")
    with pytest.raises(ValueError):
        queue.add("match.dem", "1", "bad", [0], "")
    with pytest.raises(ValueError):
        queue.add_reel("bad clip", [{**CLIP, "round": 1001}])
    assert not queue.items and not queue.job.started and queue.next_id == 1
    assert not queue.store.exists()


def test_partial_recovery_keeps_original_and_protects_caps_for_skipped_rows(tmp_path):
    store = tmp_path / "queue.json"
    digest = "a" * 64
    confirmed = tmp_path / "captions" / "confirmed" / (digest + ".json")
    confirmed.parent.mkdir(parents=True)
    confirmed.write_bytes(b"saved captions")
    os.utime(confirmed, (1000, 1000))
    good = dict(MATCH, id=1, kind="match", state="running", rounds=[1])
    bad = dict(good, id=7, rounds=[0], commentary_captions={"sha256": digest})
    assert not queue_store.save(store, [bad, good])
    original = store.read_bytes()

    queue = server.Queue(FakeJob(), {}, store=store)
    assert queue.save_error and queue.paused and queue.recovered and not queue.job.started
    assert store.read_bytes() == original and confirmed.exists()
    assert [(i["id"], i["state"], i["name"]) for i in queue.items] == [(1, "queued", "")]
    assert queue.add("next.dem", "2", "next", [], "")["id"] == 8
    assert not queue.save_error and not queue.job.started
    assert [p.read_bytes() for p in tmp_path.glob("queue.json.corrupt-*")] == [original]
    restored = server.Queue(FakeJob(), {}, store=store)
    assert confirmed.exists() and not restored.save_error
    restored.resume()
    assert restored.job.started == [""]
    restored.job.finish("error")
    assert restored.job.started == ["", "next"]


def test_ambiguous_and_invalid_ids_are_not_restored(tmp_path):
    good = dict(MATCH, id=1, kind="match", state="queued", rounds=[])
    store = tmp_path / "queue.json"
    assert not queue_store.save(store, [good, dict(good, id=True), dict(good, id=2), dict(good, id=2), None])
    tasks, warning = queue_store.load(store)
    assert warning and [task["id"] for task in tasks] == [1]


def test_deeply_nested_snapshot_does_not_break_app_startup(tmp_path):
    store = tmp_path / "queue.json"
    original = "[" * 5000 + "]" * 5000
    store.write_text(original)
    queue = server.Queue(FakeJob(), {}, store=store)
    assert queue.save_error and not queue.items and not queue.job.started
    assert store.read_text() == original


def test_retrying_a_failure_does_not_start_a_different_recovered_task(tmp_path):
    store = tmp_path / "queue.json"
    queue = server.Queue(FakeJob(), {}, store=store)
    queue.add("a.dem", "1", "A", [], "")
    queue.add("b.dem", "1", "B", [], "")
    queue.job.finish("error")
    queue.job.finish("error")
    queue.retry(1)
    assert queue.job.started == ["A", "B", "A"]
    restored = server.Queue(FakeJob(), {}, store=store)
    assert post(restored, "/api/queue/retry", {"id": 2}) == 200
    assert restored.recovered and restored.paused and not restored.job.started
    assert [i["state"] for i in restored.items] == ["queued", "queued"]
    restored.resume()
    assert restored.job.started == ["A"]
