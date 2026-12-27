"""The reviewed participants and their clocks must survive a queue round trip."""
import json
from types import SimpleNamespace

import pandas as pd
import pytest

from povforge import execute_plan, execute_recording as recording, queue_store, reel, utility, utility_video
from povforge.config import Config, load_config
from povforge.gui import server, utility_library
from povforge.key_bindings import DEFAULT_BINDINGS
from povforge.model import Death, Player, Round
from test_gui import FakeJob
from test_gui_security import http_app, session_token


def sample(path):
    people = [{"player": f"P{i}", "steamid": str(i)} for i in range(1, 5)]
    throws = [dict(p, id=f"t{i}", kind="flash" if i == 2 else "smoke", tick=1000 + i * 20,
                   end_tick=1050 + i * 20, round=1, team="T") for i, p in enumerate(people[:3])]
    plan = dict(id="team-1", round=1, site="A", team="T", entry="4", entry_name="P4",
                start_tick=800, split_tick=1080, entry_tick=1064, end_tick=1200, flash_tick=1090,
                throw_ids=["t0", "t1", "t2"], players=people)
    return dict(map="de_inferno", tickrate=64, revision=utility.revision(path), executes=[plan], throws=throws)


def test_review_rejects_wrong_entry_and_unseen_group(http_app, tmp_path, monkeypatch):
    app, _, authority, request = http_app
    path = tmp_path / "match.dem"
    path.touch()
    app.prefs.update(demo_folders=[str(tmp_path)])
    app.job = SimpleNamespace(state="running", snapshot=lambda: {})
    store = tmp_path / "tasks.json"
    app.queue = server.Queue(app.job, app.prefs, store=store)

    def analyze(p, w, *, executes):
        info = sample(p)
        if not executes:
            del info["executes"]
        return info

    monkeypatch.setattr(utility_library, "_read", analyze)
    headers = {"Origin": "http://" + authority, "X-Povforge-Token": session_token(request)}

    def post(route, **params):
        body = json.dumps(dict(path=str(path), **params)).encode()
        return request("/api/" + route, "POST", headers, body)[0]

    review = {"revision": utility.revision(path), "entry": "4", "id": "team-1"}
    url = "queue/add-execute"
    assert post("utility/analyze") == 200
    assert post(url, **review) == 400
    assert post("execute/analyze") == 200
    assert post(url, **dict(review, id="wrong")) == 400
    assert post(url, **dict(review, entry="5")) == 400
    assert post(url, **dict(review, revision="stale")) == 400
    assert post(url, **review, start_tick=1, steamid="0") == 200
    tasks, error = queue_store.load(store)
    assert not error and len(tasks) == 1
    rows = tasks[0]["reel"]
    spec = tmp_path / "reel.json"
    spec.write_text(json.dumps(dict(items=rows)), encoding="utf-8")
    _, items = reel.load_spec(spec)
    assert [it.steamid for it in items] == ["1", "2", "3", "4"]
    assert all((it.execute_id, it.entry, it.mode) == ("team-1", "4", "execute") for it in items)
    with pytest.raises(ValueError, match="overview"):
        app.queue.add_reel("bad", rows)


def test_capture_uses_one_clock_and_never_crosses_a_death(tmp_path):
    path = tmp_path / "match.dem"
    path.touch()
    info = sample(path)
    plan = info["executes"][0]
    data = SimpleNamespace(tickrate=64, rounds=[Round(1, 300, 1500)], last_tick=1600,
                           deaths=[Death(1060, "1", "5", "ak47")],
                           players=[Player(str(i), f"P{i}") for i in range(1, 5)])
    shots, deaths = recording.capture_plan(data, plan, info["throws"])
    assert len(shots) == 4 and deaths == {"1": 1060}
    assert shots[-1]["start"] == shots[1]["start"]  # entry fills the fourth tile from the start
    assert shots[0]["end"] == shots[0]["death"] == 1060
    assert shots[1]["start"] < plan["start_tick"] and shots[1]["end"] > plan["split_tick"]
    assert shots[-1]["start"] < plan["entry_tick"] and shots[-1]["end"] > plan["end_tick"]
    shots, _ = recording.capture_plan(data, dict(plan, entry="2"), info["throws"])
    assert len(shots) == 3 and shots[1]["end"] > plan["end_tick"]
    with pytest.raises(ValueError, match="died"):
        recording.capture_plan(data, dict(plan, entry="1"), info["throws"])
    with pytest.raises(ValueError, match="window"):
        recording.capture_plan(data, dict(plan, split_tick=990), info["throws"])


def test_one_capture_per_player_includes_earliest_approach_and_final_entry(tmp_path):
    path = tmp_path / "match.dem"
    path.touch()
    info = sample(path)
    plan = dict(info["executes"][0], entry="1", tutorials=[
        dict(steamid="1", start_tick=525, end_tick=1012),
        dict(steamid="1", start_tick=1012, end_tick=1125),
        dict(steamid="2", start_tick=845, end_tick=1128),
    ])
    data = SimpleNamespace(tickrate=64, rounds=[Round(1, 300, 1500)], last_tick=1600,
                           players=[Player(str(i), f"P{i}") for i in range(1, 5)], deaths=[])
    rows = info["throws"] + [dict(info["throws"][0], tick=1068, id="repeat")]
    shots, deaths = recording.capture_plan(data, plan, rows)
    assert [shot["steamid"] for shot in shots] == ["1", "2", "3"]
    assert shots[0]["start"] < 525 and shots[0]["end"] > plan["end_tick"]
    assert shots[1]["start"] < 800 and shots[1]["end"] > 1128
    assert not deaths
    data.deaths.append(Death(1056, "1", "7", "ak47"))
    with pytest.raises(ValueError, match="died"):
        recording.capture_plan(data, dict(plan, entry="4"), rows)


@pytest.mark.parametrize("switch", [True, False, None, "legacy"])
def test_execute_queue_saves_own_input_switch_and_language(tmp_path, monkeypatch, switch):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path / "prefs"))
    path = tmp_path / "match.dem"
    path.touch()
    _, rows = recording.selection(path, sample(path), "team-1", "4")
    settings = dict(output=str(tmp_path), lang="en", intro=False, utility_keyboard=False,
                    reel_keyboard=False, key_bindings=dict(DEFAULT_BINDINGS, WALK="ALT"))
    if type(switch) is bool:
        settings["execute_keyboard"] = switch
    store = tmp_path / "tasks.json"
    server.Queue(FakeJob(), settings, store=store).add_reel("R1", rows, reviewed=True, hold=True)
    tasks, error = queue_store.load(store)
    assert not error and tasks[0]["settings"]["execute_keyboard"] is (switch is not False)
    if switch == "legacy":
        del tasks[0]["settings"]["execute_keyboard"]
        queue_store.save(store, tasks)
    settings.update(lang="zh", execute_keyboard=switch is False or switch == "legacy", key_bindings={})
    captured = []
    job = FakeJob()
    job.start = lambda item, prefs: captured.append(prefs)
    server.Queue(job, settings, store=store).resume()
    prefs, = captured
    cfg = load_config(server.write_job_config(prefs))
    assert cfg.overlay.execute_keyboard is (switch is None or switch is True)
    assert cfg.overlay.key_bindings["WALK"] == "ALT" and cfg.compose.chapter_lang == "en"
    assert not settings["utility_keyboard"] and not settings["reel_keyboard"]


def test_stale_execute_must_be_reviewed_again(tmp_path, monkeypatch):
    path = tmp_path / "match.dem"
    path.touch()
    _, rows = recording.selection(path, sample(path), "team-1", "4")
    items = [reel.ReelItem(**{k: v for k, v in row.items() if k != "name"}) for row in rows]
    monkeypatch.setattr(recording.demo, "unpack_demo", lambda p, root: p)
    monkeypatch.setattr(recording.demo, "load_demo", lambda p: object())
    monkeypatch.setattr(utility, "events", lambda data: [])
    monkeypatch.setattr(execute_plan, "analyze", lambda *a, **kw: ([], []))
    with pytest.raises(ValueError, match="重新分析"):
        recording._resolve(Config(output_dir=tmp_path), items)


def test_window_keys_parse_players_together_and_keep_tap_edges_separate(monkeypatch):
    calls = []
    fire = recording.demo.BUTTON_BITS["FIRE"]
    walk = recording.demo.BUTTON_BITS["WALK"]

    def parse(fields, *, players, ticks):
        calls.append((players, fields[0], ticks))
        if fields[0] == "buttons":
            return pd.DataFrame({"steamid": [3], "tick": [128], "buttons": [walk]})
        return pd.DataFrame([
            dict(steamid=sid, tick=tick, usercmd_buttonstate_1=mask, usercmd_buttonstate_2=change)
            for sid, tick, mask, change in [(2, 128, 0, 0), (1, 128, 0, 0), (1, 127, 0, fire),
                                             (2, 127, walk, 0), (3, 128, None, None)]
        ])

    monkeypatch.setattr(recording.demo, "_parser", lambda _: SimpleNamespace(parse_ticks=parse))
    traces = recording.demo.load_key_window("test.dem", ["3", "1", "2"], 128, 200)
    assert len(calls) == 2 and calls[0][0] == [1, 2, 3] and calls[1][0] == [3]
    assert calls[0][2][0] < 127 and calls[0][2][-1] == 200
    assert traces["1"]["FIRE"].all() and not traces["1"]["WALK"].any()
    assert not traces["2"]["FIRE"].any() and traces["2"]["WALK"].all()
    assert traces["3"]["WALK"].all() and traces["3"].attrs["source"] == "buttons"


def test_one_tick_lineup_is_captured_before_downsampling_without_changing_delivery_rate():
    cfg = Config()
    cfg.record.fps = 60
    lesson = dict(throw_id="flash", start_tick=38527, end_tick=38654, hold_seconds=3)
    plan = dict(tutorials=[lesson])
    row = dict(id="flash", tick=38612, motion=dict(known=True, aligned_tick=38605,
                                                   aim_tick=38605, release_tick=38606))
    # A 60 FPS take from tick 38030 goes from 38604.93 to 38606, missing the aim.
    first = 38030 + 466 * 64 / 60
    assert utility_video.plan_cues([row], first, 64, 60, 119, 60)[0].source_aim is None
    native = recording._capture_config(cfg, plan, [row], 64)
    assert cfg.record.fps == 60 and native.record.fps == 64
    for shift in (0, .125, .5, .99):
        cue, = utility_video.plan_cues([row], 38527 + shift, 64, 60, 119, native.record.fps)
        assert 38605 <= 38527 + shift + cue.source_aim < 38606
    row["motion"]["aligned_tick"] -= 1
    assert recording._capture_config(cfg, plan, [row], 64) is cfg
    row["motion"]["jump_tick"] = 38605
    assert recording._capture_config(cfg, plan, [row], 64).record.fps == 64
    lesson["hold_seconds"] = 0
    assert recording._capture_config(cfg, plan, [row], 64) is cfg


@pytest.mark.parametrize("mode", ["utility", "execute"])
def test_video_library_keeps_site_map_before_an_ordinary_inspection(mode, tmp_path, monkeypatch):
    from povforge import recordings

    path = tmp_path / "game.dem"
    path.touch()
    out = tmp_path / "custom.mp4"
    out.write_bytes(b"mock")
    monkeypatch.setattr(server, "app_dir", lambda: tmp_path)
    monkeypatch.setattr(server, "_known_demos", lambda: {})
    monkeypatch.setattr(recordings, "read_duration", lambda video: 40)
    job = FakeJob()
    snapshot = job.snapshot
    job.snapshot = lambda: dict(snapshot(), result=str(out))
    q = server.Queue(job, {"output": str(tmp_path)}, store=tmp_path / "tasks.json")
    result = sample(path)
    if mode == "execute":
        _, rows = recording.selection(path, result, "team-1", "4")
    else:
        rows = [dict(demo=str(path), steamid="1", name="P1", mode=mode, round=1,
                     throw_id="t0", revision=result["revision"])]
    q.add_reel("custom", rows, result["map"], reviewed=True)
    job.finish()
    row, = recordings._read(tmp_path)
    assert row["name"] == "custom" and row["mode"] == mode
    assert row["maps"] == ["Inferno"]
