"""Preview and recording must reconstruct the same cuts from trusted identities."""
from dataclasses import replace
import json
import sys
from types import SimpleNamespace

import pytest

from povforge import execute_edit, execute_plan, execute_recording, queue_store, reel, utility, utility_motion
from povforge import execute_video, video_index
from povforge.config import Config
from povforge.gui import server, utility_library
from povforge.model import Death
from test_execute_plan import _data, _lineup, _throw, _track
from test_gui import FakeJob
from test_gui_security import http_app, session_token


@pytest.fixture
def match(tmp_path, monkeypatch):
    path = tmp_path / "game.dem"
    path.touch()
    data = _data(monkeypatch, _track("4", 175) + _track("5", 195),
                 [Death(188, "4", "7", "awp")])
    unknown = (100, 480, 90)
    raw = [_throw(145, "1", "smoke"), _throw(165, "2", "flash"), _throw(185, "3", "flash"),
           _throw(154, "1", "he", unknown), _throw(286, "2", "smoke", unknown),
           _throw(305, "3", "fire", None), _throw(306, "2", "flash", unknown),
           _throw(146, "5", "he", number=2), _throw(169, "5", "flash", team="CT"),
           _throw(172, "5", "decoy"), _throw(89, "5", "smoke")]
    monkeypatch.setattr(utility_motion, "enrich", lambda data, rows: [_lineup(r) for r in rows])
    rows, plans = execute_plan.analyze(data, raw)
    info = dict(revision=utility.revision(path), tickrate=data.tickrate, map=data.map_name,
                throws=rows, executes=plans)
    # Exercise the inspect subprocess boundary, including strict JSON numbers.
    return path, data, raw, json.loads(json.dumps(info, allow_nan=False))


def test_late_smoke_added_then_removed_without_moving_entry_or_leaking_unselected_throws(match):
    _, _, _, info = match
    plan, = info["executes"]
    assert plan["candidate_ids"] == ["1-145", "1-154", "2-165", "3-185", "2-286", "3-305"]
    assert plan["throw_ids"] == ["1-145", "2-165", "3-185"]
    assert not plan["landings"] and not plan["landing"] and plan["landing_seconds"] == 0

    def review(**edit):
        return execute_edit.preview(info, plan["id"], plan["entry"], edit)

    original = review()
    ids = ["2-286", *plan["throw_ids"][::-1]]
    added = review(ids=ids, order="watch", landing=True, names={"2-286": "  补过点烟  "})
    latest = added["plan"]
    assert latest["id"] == plan["id"] and latest["order"] == "watch"
    assert latest["throw_ids"] == [*plan["throw_ids"], "2-286"]
    assert [r["id"] for r in added["throws"]] == latest["throw_ids"]
    assert added["throws"][-1]["utility_name"] == added["throws"][-1]["utility_name_en"] == "补过点烟"
    assert latest["anchor_tick"] == plan["anchor_tick"]
    assert latest["split_tick"] > 286 and latest["entry_tick"] < latest["anchor_tick"]
    assert [c["throw_id"] for c in latest["tutorials"]] == latest["throw_ids"]
    assert latest["tutorials"][0]["end_tick"] < 154  # unselected same-player throw
    assert [c["throw_id"] for c in latest["landings"]] == latest["throw_ids"]
    assert latest["landings"][-1] == dict(throw_id="2-286", start_tick=292, end_tick=316)
    assert latest["landing_seconds"] == 8.8
    assert review(ids=plan["throw_ids"]) == original
    assert review(ids=ids)["throws"][-1]["utility_name"] != "补过点烟"
    quick = review(ids=ids, order="quick", landing=True)["plan"]
    assert not quick["landing"] and not quick["tutorials"] and not quick["landings"]
    assert quick["tutorial_seconds"] == quick["landing_seconds"] == 0
    assert quick["split_tick"] == latest["split_tick"] and quick["entry_tick"] == latest["entry_tick"]


def test_recompute_entry_and_bound_real_effects(match):
    path, _, _, info = match
    plan, = info["executes"]
    edit = dict(ids=["1-145", "3-185", "3-305"], landing=True)
    updated = execute_edit.preview(info, plan["id"], "4", edit)["plan"]
    assert updated["entry"] == "5" and updated["anchor_tick"] == 195
    assert [p["steamid"] for p in updated["players"]] == ["5"]
    assert [c["throw_id"] for c in updated["landings"]] == ["1-145", "3-185"]
    with pytest.raises(ValueError, match="eligible"):
        execute_recording.selection(path, info, plan["id"], "4", edit)
    # An effect with a measured position may have only one tick left to show.
    row = next(r for r in info["throws"] if r["id"] == "2-286")
    row["end_tick"] = 379
    edit["ids"].append("2-286")
    clipped = execute_edit.preview(info, plan["id"], "5", edit)["plan"]
    assert clipped["landings"][-1] == dict(throw_id="2-286", start_tick=375, end_tick=380)


def test_invalid_edits_cannot_escape_the_review(match):
    path, _, _, info = match
    plan, = info["executes"]
    for edit in [
        {"tick": 155}, {"order": ["watch"]}, {"landing": 1}, {"ids": None},
        {"ids": ["1-145", "1-145"]}, {"ids": ["1-145", "1-154"]}, {"ids": ["1-145", []]},
        *({"ids": ["1-145", key]} for key in ["5-146", "5-169", "5-172", "2-306", "5-89", "ghost"]),
        {"names": {"1-154": "unselected"}}, {"names": {"ghost": "x"}},
        *({"names": {"1-145": value}} for value in ["", "   ", "a" * 41, "a\n", "\0", "a\u2028b",
                                                     "a\u202eb", "\ud800", True]),
    ]:
        with pytest.raises(ValueError):
            execute_recording.selection(path, info, plan["id"], plan["entry"], edit)


def test_preview_queue_restart_and_cli_share_the_review(http_app, match, monkeypatch, tmp_path):
    path, data, raw, info = match
    plan, = info["executes"]
    app, _, authority, request = http_app
    app.prefs.update(demo_folders=[str(tmp_path)])
    store = tmp_path / "queue.json"
    app.job = FakeJob()
    app.job.state = "running"
    app.queue = server.Queue(app.job, app.prefs, store=store)
    calls = []

    def analyze(*args, **kwargs):
        calls.append(args)
        return info

    monkeypatch.setattr(utility_library, "_read", analyze)
    headers = {"Origin": "http://" + authority, "X-Povforge-Token": session_token(request)}
    body = dict(path=str(path), id=plan["id"], revision=info["revision"], entry="5",
                edit=dict(order="watch", landing=True, ids=["3-185", "1-154"], names={"1-154": "自定义雷"}))

    def post(route, **overrides):
        payload = json.dumps(dict(body, **overrides)).encode()
        status, result = request("/api/" + route, "POST", headers, payload)
        return status, json.loads(result)

    assert post("execute/preview")[0] == 400
    status, display = post("execute/analyze")
    assert status == 200 and "_review" not in display["executes"][0]
    assert post("execute/preview", edit={"start_tick": 9})[0] == 400
    assert post("execute/preview", revision="stale")[0] == 400
    status, preview = post("execute/preview", start_tick=9)
    assert status == 200 and preview["plan"]["start_tick"] != 9
    assert "_review" not in preview["plan"] and not store.exists()
    assert post("queue/add-execute", entry="4")[0] == 400
    assert post("queue/add-execute")[0] == 200 and len(calls) == 1
    tasks, error = queue_store.load(store)
    assert not error and len(tasks) == 1
    resumed = FakeJob()
    server.Queue(resumed, app.prefs, store=store).resume()
    rows = resumed.last["reel"]
    assert [r["steamid"] for r in rows] == ["1", "3", "5"]
    assert all(r["edit"]["ids"] == ["1-154", "3-185"] for r in rows)
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps(dict(items=rows)), encoding="utf-8")
    _, items = reel.load_spec(spec)
    monkeypatch.setattr(execute_recording.demo, "unpack_demo", lambda p, root: p)
    monkeypatch.setattr(execute_recording.demo, "load_demo", lambda p: data)
    monkeypatch.setattr(utility, "events", lambda d: raw)
    cfg = Config(output_dir=tmp_path)
    _, actual, throws = execute_recording._resolve(cfg, items)
    assert actual == preview["plan"] and json.loads(json.dumps(throws)) == preview["throws"]
    with pytest.raises(ValueError):
        execute_recording._resolve(cfg, [replace(items[0], edit={"order": "teach"}), *items[1:]])
    path.write_bytes(b"changed")
    assert post("execute/preview")[0] == post("queue/add-execute")[0] == 400
    with pytest.raises(ValueError, match="changed"):
        execute_recording._resolve(cfg, items)


@pytest.mark.parametrize("edit", [None, {"order": "quick", "landing": True}, {"order": "watch", "landing": True}])
def test_optional_camera_shares_recording_key_and_index_uses_rendered_frames(match, monkeypatch, tmp_path, edit):
    path, data, raw, info = match
    source, = info["executes"]
    _, rows = execute_recording.selection(path, info, source["id"], source["entry"], edit)
    items = [reel.ReelItem(**{k: v for k, v in row.items() if k != "name"}) for row in rows]
    monkeypatch.setattr(execute_recording.demo, "unpack_demo", lambda p, root: p)
    monkeypatch.setattr(execute_recording.demo, "load_demo", lambda p: data)
    monkeypatch.setattr(utility, "events", lambda d: raw)
    cfg = Config(output_dir=tmp_path)
    calls = []

    def record(cfg, demo, shots, deaths, work, key, placeholder):
        calls.append((work, key, placeholder))
        return {}

    def capture(cfg, demo, plan, throws, work, key, placeholder):
        calls.append((work, key, placeholder))
        assert [c["throw_id"] for c in plan["landings"]] == [r["id"] for r in throws]
        return {"1-145": "take"}

    def render(cfg, out, work, plan, throws, takes, rate, *, tracks, **kwargs):
        out.write_bytes(b"mock")
        stages = [dict(kind="split", frames=cfg.record.fps), dict(kind="entry", frames=cfg.record.fps)]
        if plan["order"] == "watch":
            assert kwargs == {"landings": {"1-145": "take"}}
            stages.append(dict(kind="landing", player="P1", frames=10))
        else:
            assert not kwargs
        return stages

    monkeypatch.setattr(execute_recording, "_record", record)
    monkeypatch.setitem(sys.modules, "povforge.execute_landings", SimpleNamespace(capture_landings=capture))
    monkeypatch.setattr(execute_video, "render", render)
    output = execute_recording.run_execute(cfg, "Edited", items, placeholder=True)
    assert calls[0][1:] == (info["revision"][:24], True)
    markers = video_index.read(output, execute_recording.pipeline.work_root(cfg))
    if edit and edit["order"] == "watch":
        assert calls == [calls[0]] * 2
        assert markers[-1]["player"] == "P1" and markers[-1]["at"] == 2
    else:
        assert len(calls) == 1 and len(markers) == 2


@pytest.mark.parametrize("landing", [True, False])
def test_replaced_demo_after_capture_stops_before_landing_or_render(match, monkeypatch, tmp_path, landing):
    path, data, _, info = match
    source, = info["executes"]
    edit = {"landing": landing}
    plan, rows = execute_recording.selection(path, info, source["id"], source["entry"], edit)
    items = [reel.ReelItem(**{k: v for k, v in row.items() if k != "name"}) for row in rows]
    throws = utility.selected_rows(info["throws"], plan["throw_ids"])
    monkeypatch.setattr(execute_recording, "_resolve", lambda *_: (data, plan, throws))
    monkeypatch.setattr(execute_recording, "_record", lambda *_: path.write_bytes(b"replaced"))
    monkeypatch.setattr(execute_video, "render", lambda *a, **k: pytest.fail("stale POVs"))
    monkeypatch.setitem(sys.modules, "povforge.execute_landings",
                        SimpleNamespace(capture_landings=lambda *_: pytest.fail("stale demo")))
    with pytest.raises(ValueError, match="changed"):
        execute_recording.run_execute(Config(output_dir=tmp_path), "Stale", items, placeholder=True)
