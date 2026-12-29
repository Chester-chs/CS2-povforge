"""Recording requests stay bound to the user's queue and the correct capture."""
import json
from dataclasses import replace

import pytest

from povforge import hlae, queue_store
from povforge.gui import server
from test_camera_recording import fake_game, plan_at, shot
from test_gui import FakeJob


@pytest.mark.parametrize("trigger", ["match", "reel", "retry-missing", "retry-queued"])
def test_paused_queue_does_not_launch_unrelated_work(tmp_path, trigger):
    job = FakeJob()
    q = server.Queue(job, {}, store=tmp_path / "queue.json")
    q.add("held.dem", "1", "held", [], "", hold=True)
    if trigger == "match":
        q.add("new.dem", "2", "manual or automatic", [], "")
    elif trigger == "reel":
        q.add_reel("more", [{"demo": "new.dem", "steamid": "2", "round": 1}])
    else:
        q.retry(999 if trigger == "retry-missing" else 1)
    assert q.paused and job.started == []
    assert all(item["state"] == "queued" for item in q.items)
    q.resume()
    assert job.started == ["held"]


def test_explicit_pause_during_recording_survives_new_work():
    job = FakeJob()
    q = server.Queue(job, {})
    q.add("first.dem", "1", "first", [], "")
    q.pause()
    q.add("auto.dem", "2", "next", [], "")
    job.finish("done")
    assert q.paused and job.started == ["first"]
    q.resume()
    assert job.started == ["first", "next"]


def test_invalid_retry_does_not_release_restored_queue(tmp_path):
    store = tmp_path / "queue.json"
    server.Queue(FakeJob(), {}, store=store).add("one.dem", "1", "original", [1], "")
    job = FakeJob()
    restarted = server.Queue(job, {}, store=store)
    restarted.retry(1)
    assert restarted.recovered and restarted.paused and not job.started


def test_single_add_respects_limit_without_damaging_snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr(queue_store, "MAX_ITEMS", 1)
    store = tmp_path / "queue.json"
    q = server.Queue(FakeJob(), {}, store=store)
    q.add("one.dem", "1", "one", [], "")
    saved = store.read_bytes()
    with pytest.raises(ValueError, match="full"):
        q.add("two.dem", "2", "two", [], "")
    assert q.next_id == 2 and len(q.items) == 1 and not q.save_error
    assert store.read_bytes() == saved


@pytest.mark.parametrize("late_error", [False, True])
def test_cancel_during_preflight_never_spawns_a_recording(tmp_path, monkeypatch, late_error):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path / "profile"))
    prefs = server.load_prefs()
    prefs.update(output=str(tmp_path / "out"), player_look=False, by_player=False)
    job = server.Job()
    queue = server.Queue(job, prefs)
    launches = []
    observed = []

    def checked(*args):
        job.cancel()
        observed.append(job.busy)
        if late_error:
            raise ValueError("a slow preflight ended")
        return []

    def spawn(*args, **kwargs):
        launches.append(args)
        raise OSError("test never starts a process")

    monkeypatch.setattr(server, "recording_storage", checked)
    monkeypatch.setattr(server, "task_sizes", lambda *_: {"frame": (1920, 1080)})
    monkeypatch.setattr(server, "write_job_config", lambda *_: tmp_path / "test.toml")
    monkeypatch.setattr(server.subprocess, "Popen", spawn)
    queue.add("one.dem", "1", "one", [], "")
    assert observed == [True] and not launches
    assert not job.busy and job.snapshot()["state"] == "cancelled"
    assert queue.paused and queue.items[0]["state"] == "cancelled"
    assert not job.error


@pytest.mark.parametrize("options", [
    {"game_hud": "killfeed"}, {"player_hud": True}, {"video_options": "-c:v libx264 -crf 14"},
    {"spec_mode": "4"}, {"preroll_seconds": 4}, {"window_mode": "fullscreen"},
])
def test_real_capture_uses_the_requested_hud_and_director_options(tmp_path, options):
    original = hlae.RecordSettings()
    hlae.prepare_quality_cache(tmp_path, original)
    changed = replace(original, **options)
    assert not hlae.quality_matches(tmp_path, changed)
    assert hlae.quality_key(original, placeholder=True) == hlae.quality_key(changed, placeholder=True)
    assert hlae.quality_matches(tmp_path, replace(original, timeout_factor=12))


@pytest.mark.parametrize("damage", ["entry", "complete", "root", "truncated", "start-null", "invalid-tick"])
def test_malformed_shot_cache_never_counts_as_verified(tmp_path, monkeypatch, damage):
    plan = plan_at(tmp_path)
    state, *_ = fake_game(tmp_path, monkeypatch)
    job = tmp_path / "job"

    def capture():
        return hlae.record(plan, job, hlae.RecordSettings(), extra_shots=[shot()], shots_only=True)

    capture()
    name = shot()["id"]
    path = job / "shots" / "manifest.json"
    metadata = json.loads(path.read_bytes())
    if damage == "entry":
        metadata[name] = None
    if damage == "complete":
        metadata[name]["complete"] = "false"
    if damage == "root":
        metadata = []
    path.write_text("{" if damage == "truncated" else json.dumps(metadata), encoding="utf-8")
    if damage in ("start-null", "invalid-tick"):
        (job / "recorded.json").write_text("null" if damage == "start-null" else json.dumps({name: True}))
    state["checks"] = state["launched"] = 0
    capture()
    assert state["launched"] == 1
    assert json.loads(path.read_bytes())[name]["complete"] is True
    assert hlae.actual_starts(job)[name] == 1020.5
