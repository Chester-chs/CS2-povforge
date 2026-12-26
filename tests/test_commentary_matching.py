import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from povforge import reel
from povforge.commentary import service
from povforge.commentary.match import candidates, match_round
from povforge.commentary.model import DemoRound, Kill, Observation, Timeline, Window
from povforge.commentary.scan import BOARD, Reader
from povforge.config import Config
from povforge.model import Plan, Player, Segment


ROUND = DemoRound(8, 6400, 95.0, (3, 4),
                  (Kill(31, "A", "B"), Kill(32.75, "A", "C"), Kill(70, "C", "A")),
                  (Window("A", 21, 35.75),))


def clock(offset):
    return [Observation(offset + sec + .5, (4, 3), 115 - sec, number=8) for sec in (2, 13, 22, 49, 60)]


class Feed:
    def __init__(self, rows):
        self.rows = rows

    def frames(self, region, start, span, step):
        return [(start + i * step, None) for i in range(int(span / step))]

    def observe(self, at, frame, region):
        return Observation(at, kills=tuple(pair for tick, pair in self.rows if tick <= at < tick + 5))


def test_clock_cluster_ignores_pause_replay_and_conflicting_score():
    decoys = [Observation(2, (4, 3), 115, replay=True),
              Observation(23, (6, 1), 109, number=8), Observation(31, (1, 6), 101, number=8),
              Observation(99, (4, 3), 115), Observation(105, (4, 3), 115)]
    assert candidates(ROUND, decoys + clock(300)) == [(300, 5, 5)]
    assert candidates(ROUND, decoys) == []


def test_find_new_kill_edges_and_reject_wrong_map_or_repeated_live_copy():
    sequence = [(t + k.at, (k.attacker, k.victim)) for t in (300.26, 945.26) for k in ROUND.kills]
    hit = match_round(ROUND, clock(300), Feed(sequence), 1300)
    assert hit.offset == pytest.approx(300.26, abs=.10)
    assert len(hit.pairs) >= 2
    assert match_round(ROUND, clock(300), Feed([(331, ("B", "A"))]), 1300) is None
    assert match_round(ROUND, clock(300) + clock(945), Feed(sequence), 1300) is None
    assert match_round(ROUND, clock(300)[:2], Feed(sequence[:1]), 1300) is None
    assert match_round(ROUND, clock(300), Feed([(330.9, ("A", "B")), (333.6, ("A", "C"))]), 1300) is None


def test_second_transitions_correct_a_late_kill_feed():
    import math

    class AnimatedFeed(Feed):
        def observe(self, at, frame, region):
            if region == BOARD:
                return Observation(at, clock=math.ceil(115 - (at - 300.13)))
            return super().observe(at, frame, region)

    feed = AnimatedFeed([(331.56, ("A", "B")), (333.31, ("A", "C"))])
    hit = match_round(ROUND, clock(300), feed, 600)
    assert hit.transitions == 2
    assert hit.offset == pytest.approx(300.13, abs=.055)


def test_corrupt_clock_cache_is_scanned_again(tmp_path):
    reader = Reader.__new__(Reader)
    file = tmp_path / "clock.json"
    file.write_text('[[2, ["x"], 60, null]]')
    reader.frames = lambda *a, **k: [(2, None)]
    reader.observe = lambda *a: Observation(2, (4, 3), 60)
    scanned = reader.scoreboard(8, file, lambda _: None)
    assert scanned == [Observation(2, (4, 3), 60)]
    reader.frames = lambda *a, **k: pytest.fail("unnecessary rescan")
    assert reader.scoreboard(8, file, lambda _: None) == scanned


def test_report_and_validated_cache_on_changed_media(tmp_path, monkeypatch):
    path = tmp_path / "broadcast.mp4"
    path.write_bytes(b"first")
    timeline = Timeline("de_test", 64, ("A", "B", "C"), (ROUND,))
    calls = []
    monkeypatch.setattr(service, "validate_broadcast", lambda *a: None)
    monkeypatch.setattr(service.media, "probe", lambda *a, **kw: SimpleNamespace(duration=500))

    def reader(*args):
        calls.append(args[0])
        feed = Feed([(331, ("A", "B")), (332.75, ("A", "C"))])
        feed.scoreboard = lambda *a: clock(300)
        return feed

    monkeypatch.setattr(service, "Reader", reader)
    for _ in range(2):
        hits, duration = service._locate(Config(), timeline, {8}, path, tmp_path, lambda _: None)
    assert len(calls) == 1
    report = service._report(timeline, hits, duration)
    assert report["matched"] == 1
    assert report["clips"][0]["start"] == pytest.approx(321, abs=.1)
    assert report["clips"][0]["demo_start_tick"] == 7744
    assert service._report(timeline, hits, 320)["clips"][0]["reason"] == "outside_video"
    path.write_bytes(b"second")
    service._locate(Config(), timeline, {8}, path, tmp_path, lambda _: None)
    assert len(calls) == 2


def test_ordered_reused_clips_map_to_recorded_ticks_and_final_audio(tmp_path, monkeypatch):
    job = tmp_path / "job"
    job.mkdir()
    (job / "recorded.json").write_text(json.dumps({"r08": 6401.5}))
    plan = Plan("test.dem", "de_test", 64, Player("1", "A"), [Segment(8, 6400, 12800, "round_end")])
    source = ("test.dem", "1", 8)
    start = reel._commentary_starts([(source, (Path("x"), 3.5, 20, []))], {source: (job, plan)})
    assert start == [(8, 6625.5)]
    calls = []
    voice = SimpleNamespace(ffmpeg="ffmpeg", extract=lambda src, at, length, _: calls.append((at, length)))
    aligned = service.Alignment(Path("broadcast"), 400, 64, {8: (6400, 300)}, voice, print, "off")
    assert not aligned.for_cut(7, 1, 10, tmp_path, (640, 360))
    assert aligned.for_cut(*start[0], 10, tmp_path, (640, 360)) == service.Soundtrack(tmp_path / "voice.wav", "")
    assert calls == [(303.5234375, 10.)]
