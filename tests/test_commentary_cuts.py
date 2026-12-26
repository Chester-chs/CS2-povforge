"""Round edits must use the freeze clock, even when recorded clips have a pre-roll."""
from pathlib import Path
import json

import pytest

from povforge import cli, demo, pipeline, recording_details, reel
from povforge.commentary import cuts, service
from povforge.config import Config
from povforge.model import Death, Plan, Player, Round, Segment


def match():
    return demo.DemoData(Path("map.dem"), "de_inferno", 64, 22000,
                         [Player("a", "A"), Player("b", "B"), Player("c", "C")],
                         [Round(1, 1000, 8000), Round(2, 10000, 19000)],
                         [Death(6400, "b", "a", "ak47"), Death(7024, "a", "c", "awp"),
                          Death(12000, "b", "a", "ak47")], round_starts=[100, 8300])


def row(n=1, sid="a", **kwargs):
    return reel.ReelItem("map.dem", sid, n, **kwargs)


@pytest.mark.parametrize("changes", [
    {"cut_start": True}, {"cut_end": False}, {"cut_start": -1}, {"cut_start": 0, "cut_end": .24},
    {"cut_start": "1:00"}, {"cut_start": float("nan")}, {"cut_end": float("inf")},
    {"cut_start": []}, {"cut_end": {}}, {"cut_start": 10**500},
    {"cut_start": 68, "cut_end": 68.24}, {"cut_start": 80, "cut_end": 30},
    {"mode": "kill_events", "cut_end": 19},
])
def test_bad_round_fields(changes):
    with pytest.raises(ValueError):
        row(**changes)


def test_short_manual_end_uses_the_actual_automatic_start():
    from povforge.commentary.ranges import game_window
    data = match()
    end = row(cut_end=.2)
    window = game_window(data, end, Config())
    assert window.first == 100 and window.last == pytest.approx(1000 + .2 * 64)
    data.round_starts[0] = 1000
    with pytest.raises(ValueError, match="0.25"):
        game_window(data, end, Config())


def test_round_limits_exclude_pre_roll_follow_death_or_next_round_and_match_the_editor():
    data = match()
    info = recording_details.build(data)
    assert info["seconds"]["a"][0] == 99.125
    assert info["pov_seconds"]["a"][0] == 96.125
    assert info["pov_seconds"]["c"][0] == (8300 - 1000) / 64
    for player in data.players:
        items = [row(sid=player.steamid, cut_start=0, cut_end=1)]
        clock = cuts.clocks_for(data, items, Config())[player.steamid, 1]
        assert (clock.stop - clock.freeze) / clock.rate == info["pov_seconds"][player.steamid][0]
    for item in (row(cut_start=90), row(cut_end=25), row(cut_start=94, cut_end=96.13),
                 row(sid="c", cut_start=10, cut_end=115), row(sid="missing"), row(3)):
        with pytest.raises(ValueError, match="Round|round"):
            cuts.clocks_for(data, [item], Config())


def test_partial_endpoints_do_not_replace_the_other_automatic_endpoint_or_other_players():
    early = row(cut_start=62.3)
    later = row(cut_end=94)
    custom = row(cut_start=10, cut_end=20)
    other = row(2)
    items = [early, later, custom, other, row(sid="c", cut_start=1, cut_end=8)]
    clocks = cuts.clocks_for(match(), items, Config())
    assert cuts.coverage(items, clocks, "a") == {1: (1640, 7016)}
    assert cuts.coverage(items, clocks, "c") == {1: (1064, 1512)}
    clock = clocks["a", 1]
    first = 900.5
    a, b = (5696 - first) / 64, (6592 - first) / 64
    span = (Path("take.mp4"), a, b, [(6400 - 5696) / 64])
    _, start, end, kills = cuts.select(early, clock, span, first, 98)
    assert start == pytest.approx(62.3 + (1000 - first) / 64)
    assert end == b and kills == pytest.approx([(6400 - 1000) / 64 - 62.3])
    assert cuts.select(later, clock, span, first, 98)[1:] == (a, (7016 - first) / 64, span[3])
    assert cuts.select(custom, clock, span, first, 98)[3] == []
    with pytest.raises(ValueError, match="recording"):
        cuts.select(custom, clock, span, 1700, 80)


def test_cached_clips_must_reach_the_requested_start_and_end(tmp_path, monkeypatch):
    from types import SimpleNamespace
    job = tmp_path / "whole"
    (job / "clips").mkdir(parents=True)
    clip = job / "clips/clip_000.mp4"
    clip.touch()
    (job / "recorded.json").write_text('{"r01": 5130.5}')
    (job / "kills.json").write_text('[[6400, false]]')
    plan = Plan("map.dem", "de_inferno", 64, Player("a", "A"), [Segment(1, 5130, 6700, "round_end")])
    monkeypatch.setattr(reel, "probe", lambda *_: SimpleNamespace(duration=24.5))
    monkeypatch.setattr(reel, "round_openings", lambda *_: lambda seg, first: first - 640)
    assert reel._cut_points(Config(), job, {1}, plan, cover={1: (5500, 6592)})
    for cover in ({1: (4900, 6592)}, {1: (5500, 6800)}):
        assert not reel._cut_points(Config(), job, {1}, plan, cover=cover)
        with pytest.raises(ValueError, match="recording"):
            reel._cut_points(Config(), job, {1}, plan, [clip], cover=cover)


def test_early_kill_never_exposes_buy_time_or_maps_voice_before_round_start():
    data = match()
    data.deaths = [Death(1064, "b", "a", "ak47")]
    items = [row(), row(cut_end=6)]
    clock = cuts.clocks_for(data, items, Config())["a", 1]
    span = Path("pov.mp4"), 0., 7., [4.]
    assert cuts.select(items[0], clock, span, 808, 12)[1:] == (3., 7., [1.])
    assert cuts.select(items[1], clock, span, 808, 12)[1:] == (3., 9., [1.])


def test_fractional_end_does_not_reuse_a_recording_that_the_editor_would_reject():
    item = row(cut_start=15.01, cut_end=20.1)
    clock = cuts.RoundClock(1000, 2500, 64, 1560, 2400)
    bounds = cuts.coverage([item], {("a", 1): clock}, "a")[1]
    assert bounds == (1960, 2287)
    assert not cuts.covers(bounds, 808, 1385 / 60, clock.rate)
    assert cuts.covers(bounds, 808, 1386 / 60, clock.rate)


def test_last_round_does_not_offer_minutes_of_post_match_recording():
    data = match()
    data.last_tick = 42000
    data.deaths.append(Death(19040, "a", "c", "ak47"))
    info = recording_details.build(data)
    clock = cuts.clocks_for(data, [row(2, "c")], Config())["c", 2]
    assert clock.stop == 19040 + 128
    assert info["pov_seconds"]["c"][-1] == (clock.stop - 10000) / 64
    with pytest.raises(ValueError, match="Round 2"):
        cuts.clocks_for(data, [row(2, "c", cut_start=60, cut_end=250)], Config())


def test_reusing_kill_less_round_with_a_later_end_keeps_default_last_eight_seconds():
    data = match()
    data.deaths = []
    auto = row()
    late = row(cut_start=109, cut_end=114)
    clock = cuts.clocks_for(data, [auto, late], Config())["a", 1]
    dur = (8300 - 808) / 64
    take = Path("pov.mp4"), dur - 8, dur, []
    assert cuts.select(auto, clock, take, 808, dur)[1:3] == ((7616 - 808) / 64, (8128 - 808) / 64)
    assert cuts.select(late, clock, take, 808, dur)[1:3] == (112., 117.)
    short = Path("pov.mp4"), 98., 106., []
    assert cuts.select(auto, clock, short, 808, 106) == short


def test_selected_spans_keep_order_origin_and_independent_return_visits(tmp_path, monkeypatch):
    from types import SimpleNamespace
    items = [row(cut_start=13.5, cut_end=23.5), row(), row(cut_start=60)]
    key = ("map.dem", "a", 1)
    clock = cuts.clocks_for(match(), items, Config())
    plan = Plan("map.dem", "de_inferno", 64, Player("a", "A"), [Segment(1, 880, 7152, "death")])
    (tmp_path / "recorded.json").write_text('{"r01": 881.5}')
    monkeypatch.setattr(reel, "probe", lambda *_: SimpleNamespace(duration=98))
    contexts = {key: (tmp_path, plan)}
    original = (Path("take.mp4"), 76., 89., [10.])
    spans, limits = reel._commentary_spans(Config(), items, {key: [original]}, contexts, clock)
    assert spans[1][1] == original and spans[0][1][3] == []
    assert limits == [None, (7152 - 881.5) / 64, (7152 - 881.5) / 64]
    assert reel._commentary_starts(spans, contexts) == [(1, 1000 + 64 * 13.5), (1, 881.5 + 76 * 64),
                                                        (1, 1000 + 60 * 64)]


def test_cli_preserves_custom_cuts_and_style_and_refuses_them_without_a_broadcast(tmp_path, monkeypatch):
    path = tmp_path / "selection.json"
    style = {"font": "SimHei", "color": "#FFD067", "size": 66}
    body = {"items": [{"demo": "map.dem", "steamid": "a", "round": 1, "cut_start": 0, "cut_end": 14.7}],
            "commentary_style": style, "commentary": "cast.mp4"}
    path.write_text(json.dumps(body))
    args = cli.build_parser().parse_args(["reel", str(path)])
    calls = []
    monkeypatch.setattr(reel, "run", lambda cfg, title, items, **kwargs: calls.append((items, kwargs)))
    args.func(args, Config())
    assert calls[0][0] == [row(cut_start=0, cut_end=14.7)]
    assert calls[0][1]["commentary_style"] == style
    del body["commentary"]
    path.write_text(json.dumps(body))
    for trial in (False, True):
        args.trial = trial
        with pytest.raises(ValueError, match="commentary"):
            args.func(args, Config())
    assert len(calls) == 1


def test_invalid_selected_clock_fails_before_vod_or_recording(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "_read", lambda *a, **kw: (None, match()))
    monkeypatch.setattr(service, "resolve_video", lambda *a: pytest.fail("VOD touched"))
    monkeypatch.setattr(pipeline, "make_recording", lambda *a: pytest.fail("CS2 touched"))
    with pytest.raises(ValueError, match="Round 1"):
        reel.run(Config(output_dir=tmp_path), "Selection", [row(cut_start=2, cut_end=116)], commentary="cast.mp4")


def test_fixed_window_before_first_kill_is_a_short_distinct_recording(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from test_audit_plan_identity import fake_parser
    fake_parser(monkeypatch)
    cfg = Config(output_dir=tmp_path / "jobs")
    source = tmp_path / "map.dem"
    source.write_bytes(b"test")
    info = match()
    monkeypatch.setattr(pipeline, "load_demo", lambda _: info)
    monkeypatch.setattr(pipeline, "plan_segments", lambda *a, **kw: [Segment(1, 808, 7152, "death")])
    item = row(cut_start=10, cut_end=17)
    clocks = cuts.clocks_for(info, [item], cfg)
    cover = cuts.coverage([item], clocks, "a")
    fixed = cuts.fixed_rounds([item], "a")
    assert fixed == {1} and not cuts.fixed_rounds([item, row()], "a")
    opts = dict(rounds={1}, job_suffix="reel", trim_to_kills=(13., 9.), cover=cover)
    expanded, first_job = pipeline.make_plan(cfg, source, "a", **opts)
    plan, job = pipeline.make_plan(cfg, source, "a", fixed_rounds=fixed, **opts)
    assert expanded.segments[0].end_tick > 6400 and first_job != job
    assert plan.segments == [Segment(1, 1576, 2152, "death")]
    assert pipeline.make_plan(cfg, source, "a", fixed_rounds=fixed, **opts) == (plan, job)
    (job / "clips").mkdir()
    clip = job / "clips" / "clip_000.mp4"
    clip.touch()
    monkeypatch.setattr(reel, "probe", lambda *_: SimpleNamespace(duration=9.))
    windows = reel._cut_points(cfg, job, {1}, plan, [clip], cover=cover, fixed_rounds=fixed)
    assert cuts.select(item, clocks["a", 1], windows[1][0], 1576, 9) == (clip, 1., 8., [])


def test_manual_range_without_a_frag_can_extend_to_the_end_of_the_round(tmp_path, monkeypatch):
    from test_audit_plan_identity import fake_parser
    fake_parser(monkeypatch)
    source = tmp_path / "no-kill.dem"
    source.write_bytes(b"test")
    cfg = Config(output_dir=tmp_path / "jobs")
    data = match()
    data.deaths = []
    monkeypatch.setattr(pipeline, "load_demo", lambda _: data)
    monkeypatch.setattr(pipeline, "plan_segments", lambda *a, **kw: [Segment(1, 808, 8128, "round_end")])
    plan, _ = pipeline.make_plan(cfg, source, "a", {1}, job_suffix="reel", trim_to_kills=(13., 9.),
                                 cover={1: (8050, 8300)}, fixed_rounds={1})
    assert plan.segments == [Segment(1, 7986, 8300, "round_end")]
