"""Selecting a throw must constrain the footage as well as the labels."""
import json
import shutil
import subprocess

import numpy as np
import pytest

from povforge import demo, hlae, pipeline, reel, reel_events, utility, utility_motion, video_index
from povforge.config import Config
from povforge.model import Death, Plan, Player, Round, Segment


def throw(key, tick, kind="smoke", sid="11", number=1, end=None):
    return dict(id=key, tick=tick, kind=kind, steamid=sid, round=number, end_tick=end,
                motion=dict(start_tick=max(0, tick - 320), aim_tick=tick - 12, release_tick=tick - 6,
                            known=True, actions=["JUMP"], mouse="left",
                            mouse_presses=[(tick - 34, tick - 6, "FIRE")]))


def scene(tmp_path, monkeypatch, rows):
    path = tmp_path / "map.dem"
    path.write_bytes(b"selection")
    data = demo.DemoData(path, "de_inferno", 64, 1400, [Player("11", "A"), Player("22", "B")],
                         [Round(1, 0, 1000), Round(2, 1100, 1330)], [], round_starts=[0, 1050])
    sources = {str(path): (data, {})}
    monkeypatch.setattr(utility, "events", lambda _: list(reversed(rows)))
    monkeypatch.setattr(utility_motion, "enrich", lambda d, rs: rs)
    monkeypatch.setattr(reel_events, "load_sources", lambda *a: sources)

    def pick(*ids):
        return [reel.ReelItem(str(path), "11", 1, "utility", throw_id=i,
                              revision=utility.revision(path)) for i in ids]
    return data, sources, pick


def check_only(sources, items, rows):
    views, lessons = utility.plan_throws(items, sources)
    wanted = {item.throw_id for item in items}
    ordered = sorted((r for r in rows if r["id"] in wanted), key=lambda r: r["tick"])
    assert [r["id"] for view in views for r in lessons[view]] == [r["id"] for r in ordered]
    for view in views:
        assert view.event_ticks == tuple(r["tick"] for r in lessons[view])
        for row in rows:
            if (row["steamid"], row["round"]) != (view.steamid, view.round):
                continue
            visible = view.start_tick <= row["tick"] < view.end_tick
            assert visible == (row["id"] in {r["id"] for r in lessons[view]})
            if visible:
                assert view.start_tick <= row["motion"]["aim_tick"] < row["motion"]["release_tick"]
            elif row["id"] not in wanted:
                assert not view.start_tick <= row["motion"]["release_tick"] < view.end_tick
    return views


@pytest.mark.parametrize("ids", [("smoke",), ("fire",), ("flash",), ("flash", "fire"),
                                  ("fire", "smoke"), ("fire", "smoke", "flash")])
def test_one_or_several_chosen_throws_with_overlapping_rolls(tmp_path, monkeypatch, ids):
    rows = [throw("flash", 320, "flash", end=400), throw("smoke", 500, end=860),
            throw("fire", 680, "fire", end=750)]
    _, sources, pick = scene(tmp_path, monkeypatch, rows)
    views = check_only(sources, pick(*ids), rows)
    assert len(views) == (2 if ids == ("flash", "fire") else 1)
    if len(ids) == 3:
        assert (views[0].start_tick, views[0].end_tick) == (0, 988)
    if ids == ("smoke",):
        assert views[0].end_tick <= 646  # even the next throw's mouse hold stays out


def test_two_close_smokes_are_distinct_and_other_players_do_not_cut_the_shot(tmp_path, monkeypatch):
    # Original R21 timings, translated to a short fixture on a 64 Hz clock.
    rows = [throw("arch", 348, end=997), throw("library", 619, end=1027),
            throw("other", 350, "flash", sid="22"), throw("later", 1200, "he", number=2)]
    _, sources, pick = scene(tmp_path, monkeypatch, rows)
    first, = check_only(sources, pick("arch"), rows)
    second, = check_only(sources, pick("library"), rows)
    assert first.start_tick == 28 and first.end_tick <= 585
    assert second.start_tick > 348 and second.end_tick == 1050
    both, = check_only(sources, pick("library", "arch"), rows)
    assert (both.start_tick, both.end_tick, both.event_ticks) == (28, 1050, (348, 619))


def test_missing_inputs_still_exclude_other_projectiles(tmp_path, monkeypatch):
    rows = [throw("a", 312, "fire"), throw("b", 400), throw("c", 460, "flash")]
    for row in rows:
        row["motion"] = utility_motion._fallback(row["tick"], 0, 64)
    _, sources, pick = scene(tmp_path, monkeypatch, rows)
    check_only(sources, pick("b"), rows)


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="FFmpeg required")
def test_one_smoke_from_cached_round_has_no_neighbouring_frames_or_markers(tmp_path, monkeypatch):
    rows = [throw("flash", 320, "flash"), throw("smoke", 512, end=880), throw("fire", 704, "fire")]
    data, sources, pick = scene(tmp_path, monkeypatch, rows)
    data.deaths = [Death(320, "21", "11", "ak47"), Death(704, "22", "11", "ak47")]
    job = tmp_path / "cached"
    clip = job / "clips" / "clip_000.mp4"
    clip.parent.mkdir(parents=True)
    plan = Plan(str(data.path), data.map_name, 64, data.players[0], [Segment(1, 0, 1024, "round_end")])
    (job / "plan.json").write_text(json.dumps(plan.to_dict()))
    (job / "recorded.json").write_text(json.dumps({hlae.clip_id(plan.segments[0]): .25}))
    monkeypatch.setattr(pipeline, "whole_match_job", lambda *_: job)
    monkeypatch.setattr(pipeline, "make_plan", lambda *a, **kw: pytest.fail("cached take was rejected"))
    monkeypatch.setattr(pipeline, "make_recording", lambda *a: pytest.fail("new recording"))
    monkeypatch.setattr(hlae, "record", lambda *a, **kw: pytest.fail("no game launch"))
    # Red during the preceding flash and following fire, including equip
    # and release. Only the blue smoke is allowed in the final edit.
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                    "color=blue:s=480x270:r=30:d=16,drawbox=color=red:t=fill:enable='lt(t,5.35)+gte(t,10.5)'",
                    "-c:v", "libx264", "-preset", "ultrafast", str(clip)], check=True)
    cfg = Config(output_dir=tmp_path / "output")
    cfg.record.width, cfg.record.height, cfg.record.fps = 480, 270, 30
    cfg.compose.preset = "ultrafast"
    cfg.overlay.utility_keyboard = False
    movie = reel.run(cfg, "Only smoke", pick("smoke"))
    frames = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(movie), "-an",
                                      "-vf", "crop=24:24:228:123,scale=2:2,format=rgb24",
                                      "-fps_mode", "passthrough", "-f", "rawvideo", "-"])
    rgb = np.frombuffer(frames, "u1").reshape(-1, 4, 3)
    assert len(rgb) >= 3 * 30 and rgb[:, :, 0].max() < 25 and rgb[:, :, 2].min() > 210
    assert [m["kind"] for m in video_index.read(movie, pipeline.work_root(cfg))] == ["round"]
