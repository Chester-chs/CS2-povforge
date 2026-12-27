"""Keyboard preferences stay with a recording from selection through retries."""
import json
from pathlib import Path

import pytest

from povforge import queue_store, record_profiles, recordings
from povforge.config import Config, load_config
from povforge.gui import server
from povforge.key_bindings import DEFAULT_BINDINGS, normalize_bindings
from test_gui_security import http_app, session_token
from test_queue_recovery import SavedJob

CUSTOM = {**DEFAULT_BINDINGS, "FORWARD": "E", "JUMP": "\\", "DUCK": "'"}
REEL = [{"demo": "m.dem", "steamid": "1", "round": 1, "mode": "kill_events"}]


@pytest.fixture(autouse=True)
def local_state(tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path / "state"))


def test_gui_defaults_are_unconfirmed_and_preserve_existing_match_switch():
    prefs = server.load_prefs()
    assert not prefs["keyboard"] and not prefs["reel_keyboard"] and prefs["key_bindings"] == {}
    server.save_prefs({"keyboard": True})
    prefs = server.load_prefs()
    assert prefs["keyboard"] and not prefs["reel_keyboard"] and prefs["key_bindings"] == {}
    server.save_prefs({"keyboard": "false", "reel_keyboard": 1, "key_bindings": {"FORWARD": "X"}})
    prefs = server.load_prefs()
    assert not prefs["keyboard"] and not prefs["reel_keyboard"] and prefs["key_bindings"] == {}


@pytest.mark.parametrize("custom, walk", [
    ({}, "SHIFT"), ({"DUCK": "shift"}, "CTRL"),
    ({"DUCK": "SHIFT", "JUMP": "CTRL", "FORWARD": "SPACE"}, "W"),
])
def test_existing_six_key_layout_keeps_every_label_when_walk_is_added(tmp_path, custom, walk):
    old = {k: custom.get(k, v) for k, v in DEFAULT_BINDINGS.items() if k != "WALK"}
    expected = {**{k: v.upper() for k, v in old.items()}, "WALK": walk}
    assert normalize_bindings(old) == expected
    assert normalize_bindings(expected) == expected
    assert "WALK" not in old
    server.save_prefs({"keyboard": True, "key_bindings": old})
    assert server.load_prefs()["key_bindings"] == expected
    prefs = {"record_profiles": [{"name": "Old", "mode": "match", "options": {"key_bindings": old}}]}
    record_profiles.apply(prefs, "Old")
    assert prefs["key_bindings"] == expected
    config = tmp_path / "legacy.toml"
    config.write_text("[overlay.key_bindings]\n" + "\n".join(f'{k} = "{v}"' for k, v in old.items()))
    assert load_config(config).overlay.key_bindings == expected
    path = tmp_path / "queue.json"
    item = {"id": 1, "kind": "reel", "state": "queued", "rounds": [], "reel": REEL,
            "settings": {"reel_keyboard": True, "key_bindings": old}}
    assert not queue_store.save(path, [item])
    original = path.read_bytes()
    jobs, error = queue_store.load(path)
    assert not error and jobs[0]["settings"]["key_bindings"] == expected
    assert path.read_bytes() == original


def test_only_a_complete_legacy_layout_gets_an_automatic_walk_label():
    with pytest.raises(ValueError):
        normalize_bindings({**DEFAULT_BINDINGS, "DUCK": "SHIFT"})
    with pytest.raises(ValueError):
        normalize_bindings({k: v for k, v in DEFAULT_BINDINGS.items() if k != "DUCK"})
    with pytest.raises(ValueError):
        normalize_bindings({**DEFAULT_BINDINGS, "WALK": "MOUSE1"})
    with pytest.raises(ValueError):
        normalize_bindings({k: "SHIFT" for k in DEFAULT_BINDINGS if k != "WALK"})


def test_keyboard_preferences_save_together_or_not_at_all(http_app, monkeypatch):
    app, _, authority, request = http_app
    headers = {"Origin": "http://" + authority, "X-Povforge-Token": session_token(request)}

    def post(**body):
        return request("/api/prefs", "POST", headers, json.dumps(body))[0]

    assert post(keyboard=False, reel_keyboard=True, key_bindings={**CUSTOM, "FORWARD": "e"}) == 200
    saved = server.load_prefs()
    assert saved["key_bindings"] == CUSTOM and saved["reel_keyboard"] and not saved["keyboard"]
    for invalid in (None, [], {"JUMP": "SPACE"}, {**CUSTOM, "JUMP": "a"}, {**CUSTOM, "DUCK": "[output]\n"}):
        assert post(keyboard=True, key_bindings=invalid) == 400
    assert post(keyboard="true") == post(reel_keyboard=0) == 400
    assert app.prefs["key_bindings"] == CUSTOM and not app.prefs["keyboard"]

    def fail_save(_):
        raise OSError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr(server, "save_prefs", fail_save)
        assert post(keyboard=True, reel_keyboard=False, key_bindings=DEFAULT_BINDINGS) == 500
    assert app.prefs["key_bindings"] == CUSTOM and app.prefs["reel_keyboard"] and not app.prefs["keyboard"]
    assert server.load_prefs()["key_bindings"] == CUSTOM
    assert post(key_bindings={}) == 200
    assert server.load_prefs()["key_bindings"] == {}


def test_presets_keep_the_original_switches_and_layout():
    prefs = {"keyboard": False, "reel_keyboard": True, "key_bindings": CUSTOM.copy()}
    record_profiles.save(prefs, "Reel", "kills", [])
    prefs["key_bindings"]["JUMP"] = "X"
    prefs.update(keyboard=True, reel_keyboard=False)
    record_profiles.apply(prefs, "Reel")
    assert prefs["key_bindings"] == CUSTOM and prefs["reel_keyboard"] and not prefs["keyboard"]
    prefs["record_profiles"].append({"name": "Legacy", "mode": "match", "options": {"keyboard": True}})
    record_profiles.apply(prefs, "Legacy")
    assert prefs["keyboard"] and not prefs["reel_keyboard"] and prefs["key_bindings"] == {}


@pytest.mark.parametrize("mode", record_profiles.MODES)
def test_catalog_compares_only_visible_keycaps(mode):
    on = {"keyboard": mode == "match", "reel_keyboard": mode != "match"}
    off = {k: not v for k, v in on.items()}
    shown = recordings.signature({**on, "key_bindings": CUSTOM}, mode)
    assert shown["keyboard"] and shown["key_bindings"] == CUSTOM
    assert recordings.signature(on, mode)["key_bindings"] == DEFAULT_BINDINGS
    hidden = recordings.signature({**off, "key_bindings": CUSTOM}, mode)
    assert hidden == recordings.signature(off, mode)
    assert not hidden["keyboard"] and "key_bindings" not in hidden


def test_cli_defaults_and_example_keep_the_match_overlay():
    for cfg in Config(), load_config(Path(__file__).parents[1] / "config.example.toml"):
        assert cfg.overlay.keyboard and not cfg.overlay.reel_keyboard
        assert cfg.overlay.key_bindings == DEFAULT_BINDINGS


def test_empty_toml_layout_resolves_to_independent_default_labels(tmp_path):
    config = tmp_path / "empty.toml"
    config.write_text("[overlay]\nkey_bindings = {}\nreel_keyboard = true", encoding="utf-8")
    overlay = load_config(config).overlay
    assert overlay.reel_keyboard and overlay.key_bindings == DEFAULT_BINDINGS
    overlay.key_bindings["JUMP"] = "X"
    assert Config().overlay.key_bindings["JUMP"] == "SPACE"


@pytest.mark.parametrize("bad", ['keyboard = "false"', "reel_keyboard = 1", "key_bindings = []",
                                  'key_bindings = { JUMP = "X" }'])
def test_bad_toml_types_are_rejected_before_conversion(tmp_path, bad):
    config = tmp_path / "bad.toml"
    config.write_text("[overlay]\n" + bad, encoding="utf-8")
    with pytest.raises(ValueError):
        load_config(config)


def test_invalid_snapshot_does_not_launch_or_rewrite_the_queue(tmp_path):
    store = tmp_path / "queue.json"
    item = {"id": 1, "kind": "reel", "state": "queued", "reel": REEL, "rounds": [],
            "settings": {"reel_keyboard": True, "key_bindings": {**CUSTOM, "LEFT": "D"}}}
    assert not queue_store.save(store, [item])
    before = store.read_bytes()
    queue = server.Queue(SavedJob(), {}, store=store)
    assert queue.save_error and not queue.job.started
    assert store.read_bytes() == before


@pytest.mark.parametrize("kind", ["match", "reel"])
def test_legacy_task_does_not_inherit_live_labels_or_reel_switch(tmp_path, kind):
    path = tmp_path / "queue.json"
    item = {"id": 1, "kind": kind, "state": "queued", "name": "Old", "rounds": [], "settings": {"keyboard": True}}
    item.update({"reel": REEL} if kind == "reel" else {"path": "m.dem", "steamid": "1"})
    assert not queue_store.save(path, [item])
    live = {"keyboard": False, "reel_keyboard": True, "key_bindings": CUSTOM, "intro": False, "output": str(tmp_path)}
    job = SavedJob()
    queue = server.Queue(job, live, store=path)
    queue.resume()
    overlay = load_config(server.write_job_config(job.prefs)).overlay
    assert overlay.keyboard and not overlay.reel_keyboard and overlay.key_bindings == DEFAULT_BINDINGS
    profile = job.last["_record_profile"]
    assert profile["keyboard"] == (kind == "match")
    assert profile.get("key_bindings") == (DEFAULT_BINDINGS if kind == "match" else None)


def test_reel_trial_keeps_bindings_through_restart_retry_and_full_job(tmp_path, monkeypatch):
    store = tmp_path / "queue.json"
    live = dict(server.load_prefs(), output=str(tmp_path / "videos"), player_look=False,
                keyboard=False, reel_keyboard=True, key_bindings=CUSTOM.copy())
    first = server.Queue(SavedJob(), live, store=store)
    trial = first.add_reel("Reel", REEL, trial=True)
    live["key_bindings"]["JUMP"] = "X"
    live.update(keyboard=True, reel_keyboard=False)
    first.job.finish("error")
    job = SavedJob()
    restored = server.Queue(job, live, store=store)
    restored.retry(trial["id"])
    assert job.prefs["key_bindings"] == CUSTOM and job.prefs["reel_keyboard"] and not job.prefs["keyboard"]
    job.finish()
    full = restored.record_trial_selection(trial["id"])
    assert full["settings"] == trial["settings"]
    assert full["_record_profile"]["key_bindings"] == CUSTOM

    # Exercise the real launch path up to, but never including, process creation.
    commands = []

    def stop_before_launch(command, **kwargs):
        commands.append(command)
        raise OSError("isolated job")

    monkeypatch.setattr(server, "recording_storage", lambda *_: [])
    monkeypatch.setattr(server, "task_sizes", lambda *_: {"frame": (1920, 1080), "everyone": None})
    monkeypatch.setattr(server.subprocess, "Popen", stop_before_launch)
    queue = server.Queue(server.Job(), live, store=store)
    queue.resume()
    command, = commands
    assert "reel" in command and "--trial" not in command
    overlay = load_config(command[command.index("--config") + 1]).overlay
    assert not overlay.keyboard and overlay.reel_keyboard and overlay.key_bindings == CUSTOM
    assert server.load_prefs()["key_bindings"]["JUMP"] == "X"
