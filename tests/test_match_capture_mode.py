"""The same recording choice reaches the queue, its snapshot and the child CLI."""
from uuid import uuid4

import pytest

from povforge import cli, pipeline, queue_store
from povforge.config import Config
from povforge.gui import server
from test_gui import FakeJob


@pytest.mark.parametrize("options,continuous", [([], True), (["--skip-waiting"], False), (["--rounds", "1-3"], False)])
def test_match_cli_modes(monkeypatch, options, continuous):
    args = cli.build_parser().parse_args(["run", "match.dem", "a", *options])
    calls = []
    monkeypatch.setattr(pipeline, "run", lambda cfg, *a, **kw: calls.append(cfg.record.continuous_match))
    args.func(args, Config())
    assert calls == [continuous]


def test_mode_persists_through_sample_and_batch(tmp_path):
    queue = server.Queue(FakeJob(), {}, store=tmp_path / "tasks.json")
    for choice in [True, False]:
        sample = queue.add("a.dem", "1", "A", [], "Mirage", trial=True, continuous_match=choice)
        sample["state"] = "done"
        assert queue.record_trial_selection(sample["id"])["continuous_match"] is choice
    assert not queue.add("a.dem", "1", "A", [1], "Mirage")["continuous_match"]
    a, b = tmp_path / "one.dem", tmp_path / "two.dem"
    a.touch()
    b.touch()
    queue.add_matches([{"path": str(a), "steamid": "1"},
                       {"path": str(b), "steamid": "1", "continuous_match": False}], str(uuid4()))
    loaded, error = queue_store.load(queue.store)
    assert not error
    assert [i["continuous_match"] for i in loaded] == [True, True, False, False, False, True, False]


def test_legacy_queue_remains_cut_and_malformed_flag_is_rejected(tmp_path):
    path = tmp_path / "task.json"
    task = {"id": 1, "state": "queued", "kind": "match", "path": "m.dem", "steamid": "a", "rounds": []}
    assert not queue_store.save(path, [task])
    assert not queue_store.load(path)[0][0].get("continuous_match")
    assert not queue_store.save(path, [dict(task, continuous_match="false")])
    assert queue_store.load(path)[1]


@pytest.mark.parametrize("selection,continuous", [
    ({"continuous_match": True}, True),
    ({}, False),
    ({"continuous_match": False}, False),
    ({"continuous_match": True, "trial": True}, False),
    ({"continuous_match": True, "rounds": [2]}, False),
    ({"continuous_match": True, "kind": "reel"}, False),
])
def test_live_job_reports_only_uninterrupted_recordings(monkeypatch, selection, continuous):
    job = server.Job()
    monkeypatch.setattr(job, "_launch", lambda *_: None)
    job.start({"name": "A", **selection}, {})
    assert job.snapshot()["continuous_match"] is continuous
    job.reset()
    assert job.snapshot()["continuous_match"] is False
