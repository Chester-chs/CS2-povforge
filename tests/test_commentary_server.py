"""The local UI hands one broadcast to the recording child, including after a restart."""

import json
from pathlib import Path

import pytest

from povforge.gui import server
from test_gui import FakeJob
from test_gui_security import http_app, session_token


ADD = "/api/queue/add-reel"
PICK = {"kind": "video", "purpose": "commentary"}
ROW = {"demo": "map.dem", "round": 1, "mode": "kills", "steamid": "1"}
URL = "https://www.bilibili.com/video/BV1xx411c7mD/"


@pytest.fixture
def api(http_app, monkeypatch, tmp_path):
    app, output, authority, request = http_app
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path / "state"))
    app.job = FakeJob()
    app.queue = server.Queue(app.job, app.prefs, store=tmp_path / "queue.json")
    headers = {"Origin": "http://" + authority, "X-Povforge-Token": session_token(request)}

    def post(path, body, *, auth=True):
        status, result = request(path, "POST", headers if auth else {}, json.dumps(body))
        return status, json.loads(result)

    return app, post


def test_only_a_native_commentary_pick_grants_access_to_the_selected_file(api, tmp_path, monkeypatch):
    app, post = api
    video, other = tmp_path / "比赛直播.mkv", tmp_path / "other.mkv"
    for path in (video, other):
        path.write_bytes(b"local video")
    row = {"items": [ROW], "commentary": str(video)}
    monkeypatch.setattr(server, "pick_file", lambda *a: str(video))
    assert post("/api/pick", PICK, auth=False)[0] == 403
    assert post("/api/pick", {**PICK, "path": str(other)})[0] == 400
    assert post("/api/pick", {**PICK, "kind": "audio"})[0] == 400
    assert post("/api/pick", {"kind": "video"})[0] == 200
    with monkeypatch.context() as patch:
        def no_probe(source):
            raise AssertionError("A posted local path must be rejected before any file access.")
        patch.setattr("povforge.commentary.inputs.normalize_source", no_probe)
        assert post(ADD, row)[0] == 400
    assert not app.job.started

    status, picked = post("/api/pick", PICK)
    assert status == 200 and picked == {"path": str(video.resolve())}
    assert post(ADD, {**row, "commentary": str(other)})[0] == 400
    with monkeypatch.context() as patch:
        # A replaced symlink or directory junction must not authorize another file.
        patch.setattr("povforge.commentary.inputs.normalize_source", lambda path: str(other.resolve()))
        assert post(ADD, {**row, "commentary": picked["path"]})[0] == 400
    status, response = post(ADD, {**row, "commentary": picked["path"]})
    assert status == 200
    assert response["queue"]["items"][0]["commentary"] == picked["path"] == app.job.last["commentary"]
    assert "commentary" not in app.job.last["reel"][0]


def test_cancel_or_an_unsupported_file_grants_nothing(api, tmp_path, monkeypatch):
    app, post = api
    monkeypatch.setattr(server, "pick_file", lambda *a: None)
    assert post("/api/pick", PICK) == (200, {"path": None})
    text = tmp_path / "input.txt"
    text.write_text("unsupported", encoding="utf-8")
    monkeypatch.setattr(server, "pick_file", lambda *a: str(text))
    assert post("/api/pick", PICK)[0] == 400
    assert post(ADD, {"items": [ROW], "commentary": str(text)})[0] == 400
    assert not app.queue.snapshot()["items"]


def test_url_tracking_is_removed_before_queue_storage_and_retry(api):
    app, post = api
    row = {"items": [ROW, {**ROW, "round": 2}], "effects": {}, "commentary": URL + "?spm_id_from=tracking&p=2"}
    assert post(ADD, row, auth=False)[0] == 403
    assert post(ADD, row)[0] == 200
    saved = app.job.last
    assert saved["commentary"] == URL + "?p=2"
    snapshot = app.queue.store.read_text(encoding="utf-8")
    assert "spm_id_from" not in snapshot and json.loads(snapshot)["items"][0]["commentary"] == saved["commentary"]
    app.job.finish("error")
    assert post("/api/queue/retry", {"id": saved["id"]})[0] == 200
    assert app.job.started == ["Highlights", "Highlights"]
    assert app.job.last["commentary"] == saved["commentary"]


def test_incompatible_requests_are_rejected_before_any_job_starts(api):
    app, post = api
    valid = {"items": [ROW], "commentary": URL}
    assert post("/api/queue/add", {"path": "map.dem", "steamid": "1", "commentary": URL})[0] == 400
    for changes in [
        {"commentary_subtitles": "--translate"},
        {"commentary_subtitles": True},
        {"commentary_subtitles": []},
        {"commentary": "", "commentary_subtitles": "zh"},
        {"items": [ROW, {**ROW, "demo": "other.dem"}]},
        {"items": [{**ROW, "mode": "kill_events"}]},
        {"trial": True},
        {"trial": "true"},
        {"commentary": ["video.mp4"]},
        {"commentary": "https://www.bilibili.com.example.org/video/BV1xx411c7mD/"},
        {"commentary": "http://www.bilibili.com/video/BV1xx411c7mD/"},
        {"effects": {"kill_slowmo": True}},
        {"effects": {"skip_quiet": True}},
        {"effects": {"pace": "tight"}},
        {"effects": {"camera": {"victim": True}}},
        {"effects": {"music": "track.wav"}},
    ]:
        status, response = post(ADD, {**valid, **changes})
        assert status == 400 and response["error"], changes
    assert not app.job.started and not app.queue.snapshot()["items"]


@pytest.mark.parametrize("use_video", [True, False])
def test_recovered_reel_spec_preserves_commentary_only_when_selected(api, tmp_path, monkeypatch, use_video):
    app, post = api
    video = tmp_path / "match.mp4"
    video.write_bytes(b"sample")
    monkeypatch.setattr(server, "pick_file", lambda *a: str(video))
    source = post("/api/pick", PICK)[1]["path"] if use_video else ""
    assert post(ADD, {"items": [ROW], "commentary": source,
                      "commentary_subtitles": "zh" if use_video else "auto"})[0] == 200
    assert ("commentary" in app.job.last) is use_video

    calls = []

    def intercept(args, **kwargs):
        calls.append(args)
        raise OSError("Test ends before starting a process.")

    monkeypatch.setattr(server.subprocess, "Popen", intercept)
    monkeypatch.setattr(server, "own_displays", lambda prefs: {"pc": None})
    monkeypatch.setattr(server, "recording_storage", lambda *args: [])
    prefs = {**server.load_prefs(), "player_look": False, "by_player": False}
    restored = server.Queue(server.Job(), prefs, store=app.queue.store)
    assert restored.snapshot()["recovered"] and not calls
    restored.resume()
    args, = calls
    spec = json.loads(Path(args[args.index("reel") + 1]).read_text(encoding="utf-8"))
    assert ("commentary" in spec) is use_video
    assert spec.get("commentary", "") == source
    assert spec.get("commentary_subtitles") == ("zh" if use_video else None)
    assert spec["items"] == app.job.last["reel"]
    assert spec["effects"] == app.job.last["effects"]
    if use_video:
        assert source not in args
        video.rename(tmp_path / "moved.mp4")
        restored.retry(app.job.last["id"])
        item, = restored.snapshot()["items"]
        assert item["state"] == "error" and item["error"] and len(calls) == 1
