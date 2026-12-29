"""Unattended recording must respect the latest folder, account and file state."""
import json

import pytest

from povforge import auto_mm
from test_auto_mm import make, info, write


def ready(tmp_path):
    watcher, folder, queue, calls, state, clock = make(tmp_path)
    watcher.configure({"enabled": True})
    clock.t += 60
    path = write(folder / "match.dem", at=clock.t - 10)
    watcher.tick()
    assert not calls
    return watcher, path, queue, calls, state, clock


def test_switching_folders_discards_a_previously_ready_batch(tmp_path):
    watcher, path, queue, calls, state, clock = ready(tmp_path)
    other = tmp_path / "other"
    other.mkdir()
    write(other / path.name, at=clock.t - 6)

    def change_directory():
        watcher.configure({"folder": str(other)})
        return ""

    watcher.game_busy = change_directory
    watcher.tick()
    assert not calls and not queue.reels and not watcher.seen
    watcher.game_busy = lambda: ""
    watcher.tick()
    watcher.tick()
    assert calls == [str(other / path.name)] and len(queue.reels) == 1


@pytest.mark.parametrize("unreadable", [False, True])
def test_download_replaced_while_being_inspected_is_retried_when_stable(tmp_path, unreadable):
    watcher, path, queue, calls, state, clock = ready(tmp_path)

    def growing(source):
        write(path, b"finished download", at=clock.t - 2)
        if unreadable:
            raise OSError("not complete")
        return info(source)

    watcher.inspect = growing
    watcher.tick()
    assert not queue.reels and not watcher.seen and not watcher.working
    clock.t += 20
    watcher.inspect = info
    watcher.tick()
    assert not queue.reels
    watcher.tick()
    assert len(queue.reels) == 1


def test_disabled_during_failed_inspection_is_not_recorded_as_an_error(tmp_path):
    watcher, path, queue, *_ = ready(tmp_path)

    def disabled(source):
        watcher.configure({"enabled": False})
        raise OSError("stale")

    watcher.inspect = disabled
    watcher.tick()
    assert not watcher.seen and not watcher.working and not queue.reels


def test_if_game_reopens_during_inspection_defer_recording(tmp_path):
    watcher, path, queue, calls, state, _ = ready(tmp_path)

    def restart(source):
        state["busy"] = "cs2"
        return info(source)

    watcher.inspect = restart
    watcher.tick()
    assert not queue.reels and not watcher.seen and watcher.waiting == "cs2"
    watcher.inspect = info
    state["busy"] = ""
    watcher.tick()
    assert len(queue.reels) == 1


def test_pruned_history_does_not_create_an_endless_recording_loop(tmp_path, monkeypatch):
    monkeypatch.setattr(auto_mm, "SEEN_LIMIT", 2)
    watcher, path, queue, calls, state, clock = ready(tmp_path)
    for name in ("b", "c", "d"):
        write(path.with_name(name + ".dem"), at=clock.t - 6)
    for _ in range(6):
        watcher.tick()
        clock.t += 5
    assert len(calls) == len(queue.reels) == 4
    again, _, more, *_ = make(tmp_path, prefs=watcher.prefs)
    again.clock.t = clock.t
    again.tick()
    again.tick()
    assert not more.reels


def test_malformed_match_history_keeps_processed_marks_and_working_status(tmp_path):
    watcher, path, _, *_ = ready(tmp_path)
    watcher.store.parent.mkdir(parents=True, exist_ok=True)
    history = {
        watcher._seen_key(path.parent, "match"): None,
        "bad": {"at": "not a time"},
        "corrupt": {"at": float("nan")},
        "valid": {"name": "earlier.dem", "at": 123, "state": "queued"},
    }
    watcher.store.write_text(json.dumps(history))
    again, _, more, *_ = make(tmp_path, prefs=watcher.prefs)
    again.clock.t += 100
    assert [row["name"] for row in again.status()["recent"]] == ["earlier.dem"]
    again.tick()
    again.tick()
    assert not more.reels


def test_bad_folder_does_not_partially_switch_the_account_or_mode(tmp_path):
    watcher, *_ = ready(tmp_path)
    was = watcher.prefs.copy()
    with pytest.raises(ValueError):
        watcher.configure({"mode": "match", "steamid": "76561198000000002", "folder": str(tmp_path / "missing")})
    assert watcher.prefs == was


def test_failed_save_never_enables_unattended_recording(tmp_path):
    watcher, *_ = make(tmp_path)
    def reject(_):
        raise OSError("read only")
    watcher.save_prefs = reject
    with pytest.raises(OSError):
        watcher.configure({"enabled": True})
    assert not watcher.status()["enabled"] and not watcher.status()["accounts"]


@pytest.mark.parametrize("damage", [{}, {"auto_mm_since": 0}, {"auto_mm_since": "bad"},
                                     {"auto_mm_since": 1, "auto_mm_folder": "relative"}])
def test_missing_matchmaking_boundary_never_scans_the_backlog(tmp_path, monkeypatch, damage):
    from povforge.gui import prefs
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path))
    prefs.save_prefs({"auto_mm": True, **damage})
    assert not prefs.load_prefs()["auto_mm"]
    watcher, folder, queue, calls, _, clock = make(tmp_path, prefs={"auto_mm": True, **damage})
    write(folder / "old.dem", at=clock.t - 120 * 86400)
    watcher.tick()
    watcher.tick()
    assert not calls and not queue.reels


def test_another_preference_save_cannot_publish_a_pending_enable(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from povforge.gui import server
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path))
    watcher, *_ = make(tmp_path)

    def reject(pending):
        assert pending["auto_mm"] is True
        server._save_controls(SimpleNamespace(prefs=watcher.prefs), {"record_fps": 120})
        raise OSError("read only")

    watcher.save_prefs = reject
    with pytest.raises(OSError):
        watcher.configure({"enabled": True})
    saved = server.load_prefs()
    assert not watcher.status()["enabled"] and not saved["auto_mm"] and saved["record_fps"] == 120


@pytest.mark.parametrize("original", ["{incomplete", "[]", "[" * 5000 + "]" * 5000])
def test_damaged_history_requires_new_cutoff_and_keeps_original(tmp_path, original):
    watcher, path, first, *_ = ready(tmp_path)
    watcher.tick()
    assert len(first.reels) == 1
    watcher.store.write_text(original)
    again, _, queue, calls, _, clock = make(tmp_path, prefs=watcher.prefs)
    clock.t += 120
    again.tick()
    again.tick()
    assert not calls and not again.status()["enabled"]
    assert again.status()["recent"][0]["state"] == "error"
    assert again.store.read_text() == original
    again.configure({"enabled": True})
    assert [p.read_text() for p in again.store.parent.glob("auto-demos.json.corrupt-*")] == [original]
    clock.t += 60
    new = write(path.with_name("new.dem"), at=clock.t - 5)
    again.tick()
    again.tick()
    assert calls == [str(new)] and len(queue.reels) == 1


@pytest.mark.parametrize("mode", ["match", "kills"])
@pytest.mark.parametrize("limit", ["MAX_BYTES", "MAX_ITEMS"])
def test_failed_automatic_add_is_retried_only_after_capacity_returns(tmp_path, monkeypatch, mode, limit):
    from povforge import queue_store
    from povforge.gui import server
    from test_gui import FakeJob
    watcher, path, *_ = ready(tmp_path)
    watcher.configure({"mode": mode})
    store = tmp_path / "queue.json"
    watcher.queue = server.Queue(FakeJob(), {}, store=store)
    watcher.queue.add("held.dem", "1", "held", [], "", hold=True)
    original = store.read_bytes()
    with monkeypatch.context() as blocked:
        blocked.setattr(queue_store, limit, len(original) if limit == "MAX_BYTES" else 1)
        watcher.tick()
    assert not watcher.seen and watcher.status()["recent"][0]["state"] == "error"
    assert store.read_bytes() == original and len(watcher.queue.items) == 1 and watcher.queue.next_id == 2
    watcher.tick()
    watcher.tick()
    assert not watcher.queue.job.started
    assert len(queue_store.load(store)[0]) == 2
    assert watcher.status()["recent"][0]["name"] == path.name
    assert watcher.status()["recent"][0]["state"] == "queued"


def test_rejected_match_does_not_block_a_later_download(tmp_path, monkeypatch):
    watcher, path, queue, *_ = ready(tmp_path)
    other = write(path.with_name("next.dem"), at=watcher.clock.t - 5)
    add = queue.add_reel

    def reject_first(title, rows, *args, **kwargs):
        if rows[0]["demo"] == str(path):
            raise ValueError("invalid selection")
        add(title, rows, *args, **kwargs)

    monkeypatch.setattr(queue, "add_reel", reject_first)
    watcher.tick()
    watcher.tick()
    assert len(queue.reels) == 1 and queue.reels[0]["items"][0]["demo"] == str(other)
    assert {r["name"]: r["state"] for r in watcher.status()["recent"]} == {
        path.name: "error", other.name: "queued"}
