"""One continuous commentary take, edited on the original Demo and VOD clocks."""
import json
import shutil
import subprocess
from types import SimpleNamespace
import wave

import numpy as np
import pytest

from povforge import demo, hlae, pipeline, reel, video_index
from povforge.commentary import ranges, service
from povforge.config import Config
from povforge.model import Death, Player, Round
from povforge.overlay import reel_keys


def game(tmp_path, deaths):
    path = tmp_path / "cast.dem"
    path.write_bytes(b"fixture")
    starts = [100, 500, 900, 1300]
    rounds = [Round(n, t + 30, t + 370) for n, t in enumerate(starts, 1)]
    return demo.DemoData(path, "de_test", 10., 1700, [Player("p", "A"), Player("b", "B")],
                         rounds, list(deaths), round_starts=starts)


def kill(tick, weapon="awp", victim="b", **kw):
    return Death(tick, victim, "p", weapon, **kw)


def item(n=1, weapons=("awp",), **kw):
    return reel.ReelItem("cast.dem", "p", n, weapons=weapons, **kw)


def align(monkeypatch, data):
    timeline = SimpleNamespace(tickrate=data.tickrate, players=("A", "B"))
    monkeypatch.setattr(service, "_read", lambda *a, **kw: (timeline, data))
    monkeypatch.setattr(service, "resolve_video", lambda *a: data.path)
    def locate(cfg, timeline, requested, *args):
        return {r.number: SimpleNamespace(offset=100. + r.freeze_end_tick / data.tickrate)
                for r in data.rounds if r.number in requested}, 1000.
    monkeypatch.setattr(service, "_locate", locate)
    monkeypatch.setattr(hlae, "record", lambda *a, **kw: pytest.fail("must not launch CS2"))


def windows(data, request):
    return [(p.first, p.last, p.ticks) for p in ranges.game_window(data, request, Config()).weapon_cuts]


def test_filtered_out_middle_selection_cannot_merge_previously_separate_clocks():
    # R1, R3, R2 were displayed in this order. R3 had no hits.
    aligned = [item(1, end_round=1), item(2, end_round=2)]
    assert ranges.group_rounds(aligned) == aligned
    assert ranges.group_rounds([item(1), item(2), item(3)]) == [item(1, end_round=3)]


@pytest.mark.parametrize("deaths,expected", [
    ([kill(160), kill(175), kill(190), kill(230, "ak47")], [(100, 220, (160, 175, 190))]),
    ([kill(430), kill(150, "ak47"), kill(440, "ak47"), kill(170), kill(230, "ak47")],
     [(160, 200, (170,)), (330, 435, (430,))]),
    ([kill(210, "ak47"), kill(211), kill(212, "ak47")], [(211, 212, (211,))]),
    ([kill(150), kill(150, "ak47", "c"), kill(190), kill(190, victim="d")],
     [(160, 498, (190, 190))]),
    ([kill(160), kill(180, "knife", teamkill=True), Death(185, "c", "x", "ak47"),
      Death(200, "p", "p", "hegrenade"), kill(380, "inferno")], [(100, 190, (160,))]),
])
def test_weapon_boundaries_on_full_round_and_simultaneous_kills(tmp_path, deaths, expected):
    assert windows(game(tmp_path, deaths), item()) == expected


def test_utility_and_traits_are_conjunctive_and_posthumous_frags_are_barriers(tmp_path):
    data = game(tmp_path, [
        kill(150, "hegrenade", utility_kind="utility_impact", traits=("smoke",)),
        kill(180, "inferno", traits=("smoke",)), kill(190, "hegrenade", utility_kind="utility_damage"),
        kill(210, "weapon_ak47", traits=("smoke",)), Death(220, "p", "z", "awp"),
        kill(230, "inferno", traits=("smoke",)),
    ])
    request = item(weapons=("utility_damage", "ak47"), traits=("smoke",))
    assert windows(data, request) == [(160, 185, (180,)), (200, 220, (210,))]
    assert windows(data, item(weapons=("utility_impact",))) == [(100, 170, (150,))]
    assert windows(data, item(weapons=("utility_damage",), cut_start=9.5, cut_end=14.)) == []
    for unfiltered in (item(weapons=()), item(weapons=(), traits=("long",))):
        assert ranges.game_window(data, unfiltered, Config()).weapon_cuts is None


def test_different_filters_do_not_merge_and_unbroken_buys_stay_continuous(tmp_path):
    requests = [item(), item(2), item(3, weapons=("ak47",)), item(4, weapons=("ak47",), traits=("long",))]
    assert [(it.round, it.last_round) for it in ranges.group_rounds(requests)] == [(1, 2), (3, 3), (4, 4)]
    data = game(tmp_path, [kill(200), kill(630), kill(1060, "knife"), kill(1470)])
    assert windows(data, item(end_round=4, cut_start=4., cut_end=15.5)) == [
        (170, 900, (200, 630)), (1300, 1485, (1470,))]
    assert windows(data, item(end_round=4, cut_start=7.1, cut_end=14.)) == [(500, 900, (630,))]
    assert windows(data, item(keep_outro=True, outro_seconds=1.75)) == [(100, 517.5, (200,))]
    assert windows(data, item(end_round=2, cut_end=0.)) == [(100, 500, (200,))]


def test_preview_uses_absolute_vod_marks_and_original_indices(tmp_path, monkeypatch):
    data = game(tmp_path, [kill(160), kill(160, victim="c"), kill(210), kill(210, "ak47", "d"), kill(280)])
    align(monkeypatch, data)
    monkeypatch.setattr(service.captions, "ensure_ready", lambda *a: pytest.fail("no ASR for preview"))
    monkeypatch.setattr(pipeline, "make_recording", lambda *a: pytest.fail("no recording for preview"))
    hit = item(2, commentary_start=115.15, commentary_end=152.23)
    miss = item(1, commentary_start=116.1, commentary_end=128.)
    request = [item(3), hit, miss, hit]
    result = service.preview_windows(Config(), request, "cast.mp4", print)
    assert [r["index"] for r in result] == [1, 1, 3, 3]
    assert [r["ticks"] for r in result] == [[160, 160], [280]] * 2
    assert [r["seconds"] for r in result] == pytest.approx([3.85, 30.23] * 2)
    assert service.preview_windows(Config(), [miss], "cast.mp4", print) == []
    data.deaths = [kill(161), kill(181)]
    exact = item(1, commentary_start=116.1, commentary_end=118.1)
    assert service.preview_windows(Config(), [exact], "cast.mp4", print) == [
        {"index": 0, "ticks": [161], "seconds": 2.}]


@pytest.mark.parametrize("request_item", [item(), item(commentary_start=116., commentary_end=120.)])
def test_empty_selections_stop_before_recording_or_models(tmp_path, monkeypatch, request_item):
    data = game(tmp_path, [kill(180, "ak47")])
    align(monkeypatch, data)
    if not request_item.broadcast_cut:
        monkeypatch.setattr(service, "resolve_video", lambda *a: pytest.fail("no VOD needed"))
    monkeypatch.setattr(service.captions, "ensure_ready", lambda *a: pytest.fail("no ASR"))
    monkeypatch.setattr(pipeline, "make_recording", lambda *a: pytest.fail("no recording"))
    with pytest.raises(ValueError, match="No first-person kills"):
        reel.run(Config(output_dir=tmp_path), "Empty", [request_item], commentary="cast.mp4")


def test_repeated_anchor_with_missing_ocr_uses_one_calibration_for_all_cuts(tmp_path, monkeypatch):
    data = game(tmp_path, [kill(620), kill(1000)])
    align(monkeypatch, data)
    # R2 lacks a clock. One cut uses the bounding clocks, another also spans R3.
    def clocks(cfg, timeline, requested, *args):
        return {n: SimpleNamespace(offset=offset) for n, offset in [(1, 113.), (3, 193.2)]
                if n in requested}, 1000.
    monkeypatch.setattr(service, "_locate", clocks)
    items = [item(2, commentary_start=158., commentary_end=166.), item(2, end_round=3)]
    aligned = service.prepare_reel(Config(), items, "cast.mp4", print, subtitles="off")
    aligned.extractor = SimpleNamespace(extract=lambda *args: None)
    tick, sound, _ = next(aligned.selections[items[0]].cuts())
    track = aligned.for_cut(2, tick, sound.duration, tmp_path, (160, 90), broadcast=sound)
    assert track and track.extra == 0


def test_one_recording_rebases_every_event_voice_caption_and_key_interval(tmp_path, monkeypatch):
    data = game(tmp_path, [kill(160), kill(180, "ak47"), kill(320), kill(560, victim="c"),
                            Death(650, "p", "q", "usp"), kill(960, "ak47"), kill(1380)])
    align(monkeypatch, data)
    cfg = Config(output_dir=tmp_path)
    cfg.overlay.reel_keyboard = True
    starts, layers, speech, subtitles = [], [], [], []
    keys = SimpleNamespace(rate=10., layer=lambda cfg, path, tick, frames, **kw:
                           layers.append((tick, kw["hidden"])))
    monkeypatch.setattr(reel_keys.KeyTrack, "from_demo", lambda *a: keys)
    def capture(cfg, job, placeholder):
        seg, = pipeline.load_plan(job).segments
        starts.append(seg.start_tick)
        (job / "recorded.json").write_text(json.dumps({hlae.clip_id(seg): seg.start_tick + .5}))
        return [job / "take.mp4"]
    monkeypatch.setattr(pipeline, "make_recording", capture)
    monkeypatch.setattr(ranges, "probe", lambda *a: SimpleNamespace(duration=200, fps=30, frames=6000))
    items = [item(3), item(1, end_round=4, cut_start=2., cut_end=20.)]
    alignment = service.prepare_reel(cfg, items, "cast.mp4", print, subtitles="off")
    order, timed, sounds = ranges.record_order(cfg, items, alignment, placeholder=True)
    assert starts == [140] and order.weapon_filtered
    # Reopen once the AK notice has faded. All clocks must follow the new in-point.
    assert timed == [(1, 150), (1, 264), (1, 1300)]
    assert [s.start for s in sounds] == pytest.approx([115., 126.4, 230.])
    assert [s.end for s in sounds] == [117., 190., 253.]
    assert [a for _, a, _, _ in order] == pytest.approx([.95, 12.35, 115.95])
    assert [t for _, _, _, t in order] == [[1.], [5.6, 29.6], [8.]]
    markers = video_index.flatten(order.markers, [s.duration for s in sounds])
    assert [e["round"] for e in markers if e["kind"] == "round"] == [1, 2, 4]
    assert [e["victim"] for e in markers if e["kind"] == "kill"] == ["B", "B", "c", "B"]
    assert [e["at"] for e in markers if e["kind"] == "death"] == pytest.approx([40.6])
    alignment.extractor = SimpleNamespace(extract=lambda src, at, length, out: speech.append((at, length)))
    alignment.subtitles = "zh"
    def recognize(src, duration, *args):
        subtitles.append(duration)
        return []
    monkeypatch.setattr(service.captions, "recognize", recognize)
    monkeypatch.setattr(service.lyrics, "ass_filter", lambda *a, **kw: "captions")
    for i, (_, a, b, _) in enumerate(order):
        reel_keys.render_cut(cfg, order, i, tmp_path / "keys.mov")
        audio = alignment.for_cut(*timed[i], b - a, tmp_path, (160, 90), broadcast=sounds[i])
        assert audio.subtitle_filter == "captions" and audio.extra == 0
    assert layers == [(150, []), (264, [(650, 900)]), (1300, [])]
    for got, expected in zip(speech, [(115., 2.), (126.4, 63.6), (230., 23.)], strict=True):
        assert got == pytest.approx(expected)
    assert subtitles == pytest.approx([2., 63.6, 23.])


def test_only_original_last_edge_can_finish_at_a_speech_pause(tmp_path):
    data = game(tmp_path, [kill(170), kill(220, "ak47"), kill(260)])
    def cuts(request):
        w = ranges.game_window(data, request, Config())
        full = ranges.plan_selection(data, request, w, 113., 1000.)
        return list(full.from_recorded_start(100.5, 10).cuts())
    before, after = cuts(item(keep_outro=True))
    assert before[0] == 100.5 and before[1] == service.cuts.BroadcastRange(110.05, 120.)
    assert (after[0], after[1].start, after[1].end, after[1].respawn_at) == pytest.approx((230, 123., 153., 27.))
    before, after = cuts(item())
    assert before[1].result_at is None
    assert after[1].result_at == pytest.approx(24.5)
    data.deaths.append(kill(300, "deagle"))
    assert cuts(item(keep_outro=True))[-1][1] == service.cuts.BroadcastRange(123., 129.)


def test_late_first_frame_cannot_shift_manual_weapon_cut_across_its_end(tmp_path, monkeypatch):
    data = game(tmp_path, [kill(110), kill(111, "ak47")])
    data.rounds[0] = Round(1, 100, 470)
    align(monkeypatch, data)
    cfg = Config(output_dir=tmp_path)
    cfg.record.fps = 30
    request = item(cut_start=0., cut_end=5.)
    aligned = service.prepare_reel(cfg, [request], "cast.mp4", print, subtitles="off")
    seg, = aligned.selections[request].plan.segments
    monkeypatch.setattr(hlae, "actual_starts", lambda job: {hlae.clip_id(seg): 100.25})
    monkeypatch.setattr(pipeline, "make_recording", lambda *a: [tmp_path / "fake.mp4"])
    monkeypatch.setattr(ranges, "probe", lambda *a: SimpleNamespace(duration=6., fps=30, frames=180))
    with pytest.raises(ValueError, match="Recording missed the selected opening"):
        ranges.record_order(cfg, [request], aligned, placeholder=True)


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="needs FFmpeg")
def test_real_mux_removes_red_weapon_interval_and_keeps_two_distinct_voice_cuts(tmp_path, monkeypatch):
    """Use a red middle strip for the excluded frag. Check the decoded film and its index."""
    data = game(tmp_path, [kill(110), kill(125, "ak47"), kill(140, victim="c")])
    data.rounds[0] = Round(1, 100, 470)
    align(monkeypatch, data)
    cfg = Config(output_dir=tmp_path / "output")
    cfg.record.width, cfg.record.height, cfg.record.fps = 320, 180, 30
    cfg.compose.preset = "ultrafast"
    clip = tmp_path / "take.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                    "color=black:s=320x180:r=30:d=2[k];color=red:s=320x180:r=30:d=1[r];"
                    "color=blue:s=320x180:r=30:d=3[b];[k][r][b]concat=n=3:v=1:a=0",
                    "-f", "lavfi", "-i", "anullsrc=d=6", "-c:v", "libx264", "-c:a", "aac", str(clip)],
                   check=True)
    monkeypatch.setattr(pipeline, "make_recording", lambda *a: [clip])
    speech = []
    class Speaker:
        def __init__(self, *args):
            pass
        def extract(self, src, at, duration, out):
            speech.append((at, duration))
            pcm = (np.sin(np.arange(round(duration * 16000)) * .11) * 7000).astype("<i2")
            with wave.open(str(out), "wb") as stream:
                stream.setparams((1, 2, 16000, 0, "NONE", "NONE"))
                stream.writeframes(pcm.tobytes())
    monkeypatch.setattr(service, "VoiceExtractor", Speaker)
    movie = reel.run(cfg, "Separated", [item(cut_start=0., cut_end=5.)], placeholder=True,
                     commentary="cast.mp4", commentary_subtitles="off")
    assert len(speech) == 2
    assert speech[0] == pytest.approx((110., 1.8))
    assert speech[1] == pytest.approx((113.3, 1.7))
    events = video_index.read(movie, pipeline.work_root(cfg))
    kills = [e for e in events if e["kind"] == "kill"]
    assert [e["weapon"] for e in kills] == ["awp", "awp"]
    assert [e["at"] for e in kills] == pytest.approx([1., 2.5], abs=.05)
    raw = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-i", str(movie), "-an",
                                   "-vf", "scale=2:2,format=rgb24", "-f", "rawvideo", "-"])
    rgb = np.frombuffer(raw, "u1").reshape(-1, 3)
    assert rgb[:, 0].max() < 20 and rgb[:, 2].max() > 180
