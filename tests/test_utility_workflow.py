"""Inspect and review a throw before a queue job can reach the recorder."""
import json
from types import SimpleNamespace

import pytest

from povforge import queue_store, reel, utility
from povforge.gui import server, utility_library
from povforge.model import Round
from test_gui_security import http_app, session_token


def sample(path):
    def row(key, kind, tick, sid="1", team="CT"):
        return {"id": key, "round": 1, "tick": tick, "time": (tick-100)/10, "team": team,
                "steamid": sid, "player": "Pro"+sid, "kind": kind, "end_tick": tick+15,
                "origin": [0, 1, 2], "target": [3, 4, 5], "spawn": [200, 400, -5]}
    return {"revision": utility.revision(path), "map": "de_ancient", "tickrate": 10,
            "throws": [row("one", "smoke", 110), row("two", "flash", 141),
                       row("three", "fire", 188, "2", "T"), row("four", "he", 401)]}


def test_only_reviewed_events_are_queued_and_revalidated(http_app, tmp_path, monkeypatch):
    app, output, authority, request = http_app
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path / "state"))
    path = tmp_path / "match.dem"
    path.touch()
    app.prefs.update(demo_folders=[str(tmp_path)])
    app.job = SimpleNamespace(snapshot=lambda: {}, state="running")
    store = tmp_path / "jobs.json"
    app.queue = server.Queue(app.job, app.prefs, store=store)
    monkeypatch.setattr(utility_library, "_read", lambda p, w, **kw: sample(p))
    headers = {"Origin": "http://" + authority, "X-Povforge-Token": session_token(request)}

    def post(route, **fields):
        status, payload = request("/api/" + route, "POST", headers,
                                  json.dumps({"path": str(path), **fields}).encode())
        return status, json.loads(payload)

    revision = utility.revision(path)
    task = "queue/add-utility"
    assert post(task, revision=revision, ids=["two"])[0] == 400
    assert post("utility/analyze", path="unknown.dem")[0] == 400
    assert post("utility/analyze")[1] == sample(path)
    for ids in ([], ["not_a_throw"], ["one", "one"], "one", [None]):
        assert post(task, ids=ids, revision=revision)[0] == 400
    assert post(task, ids=["one"], revision="wrong")[0] == 400
    assert post(task, ids=["two", "one"], revision=revision, steamid="bad", tick=-100)[0] == 200
    items, error = queue_store.load(store)
    assert not error and len(items) == 1
    assert [(r["steamid"], r["throw_id"]) for r in items[0]["reel"]] == [("1", "one"), ("1", "two")]
    path.write_bytes(b"replacement")
    assert post(task, ids=["one"], revision=revision)[0] == 400


def test_throw_clips_cover_effect_and_use_actual_player_without_kills(tmp_path, monkeypatch):
    path = tmp_path / "match.dem"
    path.touch()
    result = sample(path)
    data = SimpleNamespace(rounds=[Round(1, 100, 480)], deaths=[], tickrate=10, last_tick=500)
    monkeypatch.setattr(utility, "events", lambda d: result["throws"])
    entries = [dict(demo=str(path), steamid=row["steamid"], round=1, mode="utility",
                    revision=result["revision"], throw_id=row["id"]) for row in result["throws"]]
    spec = tmp_path / "reel.json"
    spec.write_text(json.dumps({"items": entries}), encoding="utf-8")
    _, items = reel.load_spec(spec)
    sources = {str(path): (data, {})}
    windows = utility.views(items[::-1], sources)
    assert [(w.steamid, w.start_tick, w.end_tick, w.event_ticks) for w in windows] == [
        ("1", 100, 176, (110, 141)), ("2", 138, 223, (188,)), ("1", 351, 436, (401,))]
    assert all(not w.kill_ticks for w in windows)
    def changed_during_analysis(_):
        path.write_bytes(b"changed")
        return result["throws"]

    monkeypatch.setattr(utility, "events", changed_during_analysis)
    with pytest.raises(ValueError, match="changed"):
        utility.views(items, sources)
    with pytest.raises(ValueError, match="changed"):
        utility.views(items, sources)


def test_decoys_cannot_be_selected():
    with pytest.raises(ValueError):
        utility.selected_rows([dict(id="decoy", kind="decoy")], ["decoy"])


def test_inspection_preserves_unicode_names(tmp_path, monkeypatch):
    report = {"throws": [{"player": "first\u2028second\u0085third"}]}
    payload = "progress\n" + json.dumps(report, ensure_ascii=False) + "\n"
    monkeypatch.setattr(utility_library.subprocess, "run", lambda *a, **kw: SimpleNamespace(stdout=payload))
    assert utility_library._read(tmp_path / "demo.dem", tmp_path) == report
