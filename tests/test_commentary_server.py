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
WINDOWS = "/api/commentary/windows"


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


def test_matching_weapon_windows_requires_a_picked_video_and_listed_demo(api, tmp_path, monkeypatch):
    app, post = api
    demo, video = tmp_path / "test.dem", tmp_path / "test.mkv"
    demo.write_bytes(b"demo")
    video.write_bytes(b"broadcast")
    app.prefs.update(demo_folders=[], demo_files=[str(demo.resolve())])
    row = dict(ROW, demo=str(demo.resolve()), name="NiKo", weapons=["weapon_awp"],
               commentary_start=60, commentary_end=78, end_round=3)
    body = {"items": [row], "commentary": str(video.resolve())}
    calls = []

    def match(cfg, items, source, log):
        assert cfg.output_dir == Path(app.prefs["output"]) and cfg.work_dir_name == server.WORK_DIR_NAME
        assert len(items) == 1 and items[0].weapons == ("awp",)
        assert items[0].commentary_start == 60 and items[0].last_round == 3
        calls.append(source)
        return [{"index": 0, "seconds": 7.25, "ticks": [120, 120]}]

    monkeypatch.setattr("povforge.commentary.service.preview_windows", match)
    monkeypatch.setattr(server, "pick_file", lambda *a: str(video))
    assert post(WINDOWS, body, auth=False)[0] == 403
    assert post(WINDOWS, body)[0] == 400
    assert post("/api/pick", PICK)[0] == 200
    for rows in (None, [], [None], [ROW], [{**row, "weapons": []}], [{**row, "mode": "duel"}],
                 [{**row, "demo": "unlisted.dem"}], [row, dict(row, demo="unlisted.dem")],
                 [dict(row, commentary_end=33)], [dict(row, weapons=["../awp"])]):
        assert post(WINDOWS, dict(body, items=rows))[0] == 400
    assert post(WINDOWS, dict(body, commentary="https://example.org/video"))[0] == 400
    assert not calls
    assert post(WINDOWS, body) == (200, {"windows": [{"index": 0, "seconds": 7.25, "ticks": [120, 120]}]})
    assert post(WINDOWS, dict(body, commentary=URL))[0] == 200
    assert len(calls) == 2 and calls[0] == str(video.resolve())
    assert not app.job.started and not app.queue.snapshot()["items"] and app.inspecting == 0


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
        {"commentary_style": {"font": "SimHei,1,2"}},
        {"commentary_style": {"color": "red"}},
        {"commentary_style": {"size": 999}},
        {"commentary": "", "commentary_style": {"font": "Arial"}},
        {"commentary": "", "items": [{**ROW, "cut_start": 0}]},
        {"items": [{**ROW, "cut_start": 10, "cut_end": 5}]},
        {"items": [{**ROW, "cut_start": "0:50"}]},
        {"items": [{**ROW, "end_round": True}]},
        {"items": [{**ROW, "end_round": -1}]},
        {"items": [{**ROW, "commentary_start": 10}]},
        {"items": [{**ROW, "commentary_start": 15, "commentary_end": 10}]},
        {"items": [{**ROW, "commentary_start": 15, "commentary_end": 21, "cut_start": 2}]},
        {"items": [{**ROW, "keep_outro": 1}]},
        {"items": [{**ROW, "keep_outro": True, "cut_end": 3}]},
        {"items": [{**ROW, "outro_seconds": 3}]},
        {"items": [{**ROW, "keep_outro": True, "outro_seconds": -1}]},
        {"items": [{**ROW, "commentary_start": 0, "commentary_end": 30}], "commentary": ""},
        {"items": [{**ROW, "end_round": 10}], "commentary": ""},
        {"items": [{**ROW, "keep_outro": True}], "commentary": ""},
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
    rows = [{**ROW, "cut_start": 0, "cut_end": 47.62}, {**ROW, "round": 2},
            {**ROW, "round": 8, "end_round": 10, "commentary_start": 1115.42, "commentary_end": 1186.77},
            {**ROW, "round": 12, "keep_outro": True, "outro_seconds": 4.25}] if use_video else [ROW]
    style = {"font": "SimHei", "color": "#ffa011", "size": 62} if use_video else None
    assert post(ADD, {"items": rows, "commentary": source, "commentary_style": style,
                      "commentary_subtitles": "zh" if use_video else "auto"})[0] == 200
    assert ("commentary" in app.job.last) is use_video

    calls = []

    def intercept(args, **kwargs):
        calls.append(args)
        raise OSError("Test ends before starting a process.")

    monkeypatch.setattr(server.subprocess, "Popen", intercept)
    monkeypatch.setattr(server, "own_displays", lambda prefs, selected=(): {"pc": None})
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
    assert ("commentary_style" in spec) is use_video
    if use_video:
        assert spec["commentary_style"] == {**style, "color": "#FFA011"}
        assert spec["items"][0]["cut_start"] == 0 and spec["items"][0]["cut_end"] == 47.62
        assert "cut_start" not in spec["items"][1] and "cut_end" not in spec["items"][1]
        from povforge.reel import load_spec
        _, restored_rows = load_spec(Path(args[args.index("reel") + 1]))
        assert (restored_rows[2].round, restored_rows[2].last_round) == (8, 10)
        assert (restored_rows[2].commentary_start, restored_rows[2].commentary_end) == (1115.42, 1186.77)
        assert restored_rows[3].keep_outro and restored_rows[3].outro_seconds == 4.25
    assert spec["items"] == app.job.last["reel"]
    assert spec["effects"] == app.job.last["effects"]
    if use_video:
        assert source not in args
        video.rename(tmp_path / "moved.mp4")
        restored.retry(app.job.last["id"])
        item, = restored.snapshot()["items"]
        assert item["state"] == "error" and item["error"] and len(calls) == 1


def test_audition_is_picker_scoped_range_seekable_and_does_not_expose_the_source(api, http_app, tmp_path, monkeypatch):
    from povforge.commentary import preview
    app, post = api
    _, _, _, request = http_app
    url = "/api/commentary/preview"
    selected = tmp_path / "cast.mp4"
    selected.write_bytes(b"unpublished video")
    payload = {"demo": "match-m3-inferno.dem", "commentary": str(selected)}
    monkeypatch.setattr(server, "pick_file", lambda *a: str(selected))
    assert post(url, payload, auth=False)[0] == 403
    assert post(url, payload)[0] == 400
    assert post("/api/pick", PICK)[0] == 200
    assert post(url, {**payload, "commentary": str(tmp_path / "other.mp4")})[0] == 400
    paths = []
    def fake(source, cache, ffmpeg):
        assert source == selected
        cache.mkdir(exist_ok=True, parents=True)
        target = cache / "preview.m4a"
        target.write_bytes(b"0123456789")
        paths.append(target)
        return target, 1.25
    monkeypatch.setattr(preview, "prepare_audio", fake)
    status, body = post(url, payload)
    assert status == 200 and body["duration"] == 1.25
    src = body["src"]
    assert src.startswith("/api/commentary/media/") and "cast.mp4" not in src and "preview.m4a" not in src
    assert request(src, headers={"Range": "bytes=2-5"}) == (206, b"2345")
    assert request(src, headers={"Range": "bytes=100-300"})[0] == 416
    assert request(src, headers={"Sec-Fetch-Site": "cross-site"})[0] == 404
    assert request(src, headers={"Origin": "https://example.invalid"})[0] == 404
    assert request(src + "/../cast.mp4")[0] == 404
    paths[0].write_bytes(b"replacement")
    assert request(src)[0] == 404
    assert not app.job.started and not app.queue.snapshot()["items"]
