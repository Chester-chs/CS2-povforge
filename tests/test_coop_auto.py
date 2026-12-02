from types import SimpleNamespace
import shutil
import subprocess

import pytest

from povforge import coop, coop_render
from povforge.demo import DemoData
from povforge.model import Death, Player, Round


def sample(path):
    side = {"11": 2, "12": 2, "13": 2, "21": 3, "22": 3, "23": 3}
    deaths = [Death(260, "13", "21", "awp"), Death(300, "21", "11", "ak47"),
              Death(340, "22", "12", "ak47"), Death(370, "23", "11", "ak47")]
    data = DemoData(path, "de_test", 10, 1000, [Player(s, s) for s in side],
                    [Round(1, 100, 370), Round(2, 600, 870)],
                    deaths + [Death(d.tick + 500, d.victim_steamid, d.attacker_steamid, d.weapon)
                              for d in deaths], winners={370: 2, 870: 2}, round_starts=[60, 400])
    return data, {1: side, 2: side}


def selected(demo, rn, primary="12", mate="11"):
    return SimpleNamespace(demo=demo, round=rn, steamid=primary, teammate=mate, switches=(), auto_director=True)


@pytest.mark.parametrize("automatic", [True, False])
def test_all_clutch_replays_keep_the_victims_approach_and_the_death(automatic, tmp_path):
    data, sides = sample(tmp_path / "match.dem")
    demo = str(data.path)
    item = selected(demo, 1)
    item.auto_director = automatic
    choice = coop.normalize_camera({"victim": True, "durations": {"before": 3, "after": 1}})
    parts = coop_render._layout([item], {demo: (data, sides)}, choice, 60)
    assert [(p.start, p.death, p.end) for p in parts if p.replay] == [
        (250, 300, 330), (290, 340, 370), (320, 370, 400)]
    assert parts[-3].start < 260  # The first victim's setup predates the clutch.


def test_two_separate_rounds_keep_main_action_and_have_their_own_enemy_replays(tmp_path):
    data, sides = sample(tmp_path / "match.dem")
    demo = str(data.path)
    info = next(r for r in coop.clutch_rounds(data, sides, automatic=True)
                if r["round"] == 1 and r["players"] == ["11", "12"])
    assert (info["primary"], info["teammate"]) == ("11", "12")
    assert 100 <= info["body_start_tick"] < 260
    assert info["banner_end_tick"] == 400  # A new round interrupts the normal hold.
    pieces = coop_render._layout([selected(demo, 2), selected(demo, 1)], {demo: (data, sides)},
                                 coop.normalize_camera({"victim": True}), 60)
    assert [p.round for p in pieces] == sorted(p.round for p in pieces)
    for rn in (1, 2):
        round_parts = [p for p in pieces if p.round == rn]
        main = [p for p in round_parts if not p.replay]
        replays = [p for p in round_parts if p.replay]
        assert round_parts == main + replays
        assert [p.player for p in main] == ["11", "12", "11"]
        trigger = 340 + (rn-1)*500
        assert main[0].end > trigger and main[1].start < trigger < main[1].end
        assert main[0].end == main[1].end == main[2].start
        assert [p.player for p in replays] == ["21", "22", "23"]
        assert all(p.start < p.death < p.end and p.shot(data)["death"] == p.death for p in replays)
        assert sum(e["kind"] == "kill" for p in main for e in p.markers) == 3
        if rn == 1:
            assert sum(p.duration for p in main) == pytest.approx(info["body_seconds"])


def test_solo_from_round_start_includes_early_frag_and_living_bomb_observer(tmp_path):
    data, sides = sample(tmp_path / "solo.dem")
    data.deaths = [Death(160, "21", "11", "awp"), Death(190, "13", "22", "ak47"),
                   Death(230, "12", "22", "ak47"), Death(280, "22", "11", "awp"),
                   Death(300, "11", "23", "ak47")]
    demo = str(data.path)
    info = next(r for r in coop.clutch_rounds(data, sides, automatic=True) if r["players"] == ["11"])
    assert info["start_tick"] == 230
    assert info["body_start_tick"] == 100
    assert info["opponents"] == 2 and info["teammate"] == ""
    pieces = coop_render._layout([selected(demo, 1, "11", "")], {demo: (data, sides)},
                                 coop.normalize_camera({"victim": True}), 30)
    assert [(p.player, p.start, p.end) for p in pieces if not p.replay] == [
        ("11", 100, 300), ("23", 300, 400)]
    assert [p.player for p in pieces if p.replay] == ["21", "22"]


def test_simultaneous_posthumous_or_already_live_teammate_kills_do_not_repeat_views(tmp_path):
    data, sides = sample(tmp_path / "trades.dem")
    data.deaths = [Death(260, "13", "21", "awp"), Death(280, "11", "21", "awp"),
                   Death(288, "21", "12", "ak47"), Death(290, "22", "12", "ak47"),
                   Death(300, "12", "23", "ak47"), Death(310, "23", "12", "hegrenade")]
    demo = str(data.path)
    pieces = coop_render._layout([selected(demo, 1)], {demo: (data, sides)}, coop.normalize_camera({}), 60)
    assert all(not p.replay for p in pieces)
    assert len([p for p in pieces if p.player == "12"]) == 1
    assert sum(p.duration for p in pieces) == pytest.approx((400-pieces[0].start)/10)
    final = pieces[-1]
    assert (final.player, final.start, final.end) == ("23", 300, 400)
    assert final.shot(data)["resultFrom"] == 310


def test_team_replay_default_and_explicit_opt_out_preserve_manual_jobs():
    assert coop.normalize_camera(None, automatic=True)["victim"]
    assert not coop.normalize_camera({"victim": False}, automatic=True)["victim"]
    assert not coop.normalize_camera(None)["victim"]
    raw = {"victim": True, "selected": ["one"], "durations": {"victim": .7}}
    assert coop.normalize_camera(raw)["durations"] == {"before": 5.0, "after": 3.0}
    assert coop.normalize_camera(raw)["selected"] == ["one"]


def test_teammate_trade_chain_appears_as_one_replay_after_the_final_frag(tmp_path):
    data, sides = sample(tmp_path / "chain.dem")
    # Two extra defenders let the top fragger remain the primary.
    sides[1].update({"24": 3, "25": 3})
    data.players.extend([Player("24", "24"), Player("25", "25")])
    data.deaths.extend([Death(342, "24", "12", "ak47"), Death(349, "25", "11", "ak47")])
    demo = str(data.path)
    parts = coop_render._layout([selected(demo, 1)], {demo: (data, sides)}, coop.normalize_camera({}), 60)
    assert [p.player for p in parts] == ["11", "12", "11"]
    assert parts[0].end == parts[1].end == parts[2].start > 342
    assert parts[1].start < 340


def test_encoded_replay_stops_at_verified_observer_handoff(tmp_path, monkeypatch):
    from povforge import coop_capture, reel_events
    from povforge.config import Config

    data, sides = sample(tmp_path / "match.dem")
    demo = str(data.path)
    cfg = Config(output_dir=tmp_path)
    monkeypatch.setattr(reel_events, "load_sources", lambda *_: {demo: (data, sides)})

    def capture(plan, job, settings, ffmpeg, shots):
        return {s["id"]: (tmp_path / (s["id"] + ".mp4"), s["start"], "stretched",
                          s["death"] + 1 if "death" in s else None) for s in shots}

    monkeypatch.setattr(coop_capture, "record_shots", capture)
    monkeypatch.setattr(coop_render, "probe", lambda *_: SimpleNamespace(fps=60, frames=60*120))
    encoded = []
    def encode(cfg, part, inputs, frames, samples, scaling, *, hold_frames=0, live_samples=None):
        encoded.append((frames, scaling, hold_frames, live_samples, samples))
    monkeypatch.setattr(coop_render, "_write_part", encode)
    monkeypatch.setattr(coop_render, "_publish", lambda cfg, title, pieces, parts, work: pieces)
    pieces = coop_render.run_coop(cfg, "Team", [selected(demo, 1)], False, {})
    assert len([p for p in pieces if p.replay]) == 3
    for piece, (frames, geometry, hold, source_samples, samples) in zip(pieces, encoded, strict=True):
        assert geometry == "stretched"
        if piece.replay:
            live = round((piece.death + 1 - piece.start) / data.tickrate * cfg.record.fps)
            assert frames == live + hold and hold == cfg.record.fps
            assert samples - source_samples == 48000


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="requires FFmpeg")
def test_encoded_hold_uses_last_victim_frame_and_silence(tmp_path):
    import numpy as np
    from povforge.config import Config

    cfg = Config()
    cfg.record.width, cfg.record.height, cfg.record.fps = 96, 54, 20
    output = tmp_path / "hold.mov"
    inputs = ["-f", "lavfi", "-i", "color=blue:s=96x54:r=20:d=3,"
              "drawbox=w=iw:h=ih:c=red:t=fill:enable='gte(t,1)',"
              "drawbox=w=iw:h=ih:c=green:t=fill:enable='gte(t,1.5)'",
              "-f", "lavfi", "-i", "sine=r=48000:d=3"]
    coop_render._write_part(cfg, output, inputs, 50, 120000, hold_frames=20, live_samples=72000)
    pixels = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(output), "-vf", "scale=1:1",
                                      "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
    rgb = np.frombuffer(pixels, dtype=np.uint8).reshape(-1, 3)
    assert len(rgb) == 50 and np.all(rgb[:20, 2] > 200) and np.all(rgb[20:, 0] > 200)
    audio = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(output), "-vn",
                                     "-ac", "1", "-f", "s16le", "-"])
    pcm = np.frombuffer(audio, dtype="<i2")
    assert len(pcm) == 120000 and pcm[71000:72000].any() and not pcm[72000:].any()


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="requires FFmpeg")
def test_native_four_three_is_pillarboxed_or_stretched_per_view(tmp_path):
    from povforge.config import Config

    cfg = Config()
    cfg.record.width, cfg.record.height, cfg.record.fps = 128, 72, 30
    inputs = ["-f", "lavfi", "-i", "color=red:s=80x60:r=30:d=0.5",
              "-f", "lavfi", "-i", "anullsrc=d=0.5"]
    for scaling in ("stretched", "black_bars"):
        output = tmp_path / (scaling + ".mov")
        coop_render._write_part(cfg, output, inputs, 3, 4800, scaling)
        pixels = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(output), "-frames:v", "1",
                                         "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
        left, center = ((128*36 + x)*3 for x in (2, 64))
        assert pixels[center] > 200
        if scaling == "stretched":
            assert pixels[left] > 200
        else:
            assert max(pixels[left:left+3]) < 10
