import hashlib
import json
import shutil
import subprocess
from array import array

import pytest

from povforge import hlae, reel, reel_events, video_index
from povforge.coop import event_key
from povforge.config import Config
from povforge.demo import DemoData
from povforge.media import probe
from povforge.model import Death, Player, Round


def match(tmp_path):
    demo = tmp_path / "match.dem"
    demo.touch()
    sides = {1: {"11": 2, "12": 2, "13": 2, "21": 3, "22": 3, "23": 3}}
    data = DemoData(demo, "de_test", 10, 160, [Player(s, s) for s in sides[1]],
                    [Round(1, 20, 120)], [Death(30, "13", "21", "awp"),
                    Death(55, "21", "12", "ak47"), Death(68, "22", "11", "ak47"),
                    Death(80, "11", "23", "awp"), Death(100, "12", "23", "awp")],
                    winners={120: 3})
    return data, sides


def test_coop_spec_keeps_camera_cuts(tmp_path):
    row = {"demo": "demo.dem", "mode": "coop", "round": 1, "steamid": "11",
           "teammate": "12", "switches": [[60, "12"]]}
    spec = tmp_path / "reel.json"
    spec.write_text(json.dumps({"items": [row]}))
    item = reel.load_spec(spec)[1][0]
    assert item.teammate == "12" and item.switches == ((60, "12"),)
    assert len({item, reel.ReelItem(**row)}) == 1
    for bad in ({"teammate": "11"}, {"switches": [[True, "12"]]}, {"switches": [[50, "23"]]}):
        with pytest.raises(ValueError):
            reel.ReelItem(**{**row, **bad})


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="requires FFmpeg")
def test_local_video_preserves_coop_switch_handoff_and_selected_victim_only_at_end(tmp_path, monkeypatch):
    from povforge import coop_capture
    data, sides = match(tmp_path)
    demo = str(data.path)
    cfg = Config(output_dir=tmp_path / "out")
    cfg.record.width, cfg.record.height, cfg.record.fps = 160, 90, 30
    cfg.compose.preset = "ultrafast"
    monkeypatch.setattr(reel_events, "load_sources", lambda *_: {demo: (data, sides)})
    sessions = []

    def record(plan, job, settings, ffmpeg, extra_shots):
        assert plan.demo_path == demo and plan.player.steamid == "11"
        # CS2 keeps the round-result HUD when the director seeks backwards
        # after round_end. No earlier replay should be captured after a later POV.
        boundaries = [(shot["end"], shot["start"]) for shot in extra_shots]
        assert boundaries == sorted(boundaries)
        legacy = hashlib.sha256(str(data.path.resolve()).casefold().encode()).hexdigest()[:20]
        body_cache = cfg.output_dir / cfg.work_dir_name / "coop takes" / legacy
        if sessions:
            assert job != body_cache
            assert {shot["steamid"] for shot in extra_shots} == {"21"}
        else:
            assert job == body_cache
            assert {shot["steamid"] for shot in extra_shots} == {"11", "12"}
        job.mkdir(parents=True, exist_ok=True)
        sessions.append(extra_shots)
        recorded = {}
        for shot in extra_shots:
            sid, shot_id = shot["steamid"], shot["id"]
            assert sid in {"11", "12", "21"}
            assert shot["player"] == sid  # These fixture nicknames are their SteamIDs.
            start = shot["start"] + 1  # HLAE started a tick late; the pad still covers the cut.
            out = job / (shot_id + ".mp4")
            color = {"11": "red", "12": "blue", "21": "lime"}[sid]
            subprocess.run([ffmpeg, "-y", "-v", "error", "-f", "lavfi", "-i", f"color={color}:s=160x90:r=30",
                            "-f", "lavfi", "-i", "anullsrc", "-t", str((shot["end"] - start) / 10),
                            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(out)], check=True)
            recorded[shot_id] = out, start, "native", None
        return recorded

    monkeypatch.setattr(coop_capture, "record_shots", record)
    item = reel.ReelItem(demo, "11", 1, mode="coop", teammate="12",
                         switches=[[56, "12"], [65, "11"]])
    # The teammate's kill at 55 qualifies regardless of which POV is on screen.
    fx = {"camera": {"victim": True, "placement": "after_kill",
                     "selected": [event_key(demo, "12", 55, "21")]}}
    out = reel.run(cfg, "Cooperation", [item], fx=fx)
    assert len(sessions) == 2
    assert probe(out).duration == pytest.approx(9.1 + 3.5 + 3.0, abs=.12)
    for time, channel in [(1, 0), (2.8, 2), (4, 0), (6, 2), (8, None), (9.6, 1)]:
        pixels = subprocess.check_output(["ffmpeg", "-v", "error", "-ss", str(time), "-i", str(out),
                                         "-frames:v", "1", "-vf", "scale=1:1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
        if channel is None:  # Both teammates are down; the source is now the neutral round status.
            assert max(pixels) - min(pixels) < 35
        else:
            assert pixels[channel] > 2 * max(pixels[(channel + 1) % 3], pixels[(channel + 2) % 3])
    markers = video_index.read(out)
    replay = [e for e in markers if e["kind"] == "replay"]
    assert len(replay) == 1 and replay[0]["player"] == replay[0]["victim"] == "21"
    assert replay[0]["at"] == pytest.approx(9.1)
    assert [e["at"] for e in markers if e["kind"] == "round"] == [0]
    assert {e["victim"] for e in markers if e["kind"] == "kill"} == {"21", "22"}


def test_invalid_later_round_stops_before_game_launch(tmp_path, monkeypatch):
    data, sides = match(tmp_path)
    demo = str(data.path)
    monkeypatch.setattr(reel_events, "load_sources", lambda *_: {demo: (data, sides)})
    monkeypatch.setattr(hlae, "record", lambda *a, **kw: pytest.fail("must validate all rounds first"))
    with pytest.raises(ValueError):
        reel.run(Config(), "Coop", [reel.ReelItem(demo, "11", r, mode="coop", teammate="12") for r in (1, 2)])


def test_identical_shot_ids_in_both_phases_read_their_own_take(tmp_path, monkeypatch):
    from dataclasses import replace
    from types import SimpleNamespace
    from pathlib import Path
    from povforge import coop_capture, coop_render

    data, sides = match(tmp_path)
    demo = str(data.path)
    cfg = Config(output_dir=tmp_path)
    item = reel.ReelItem(demo, "11", 1, mode="coop", teammate="12")
    body = coop_render.Piece(demo, "11", 30, 50, 2.0, [], 1, True)
    replay = replace(body, replay=True)
    monkeypatch.setattr(reel_events, "load_sources", lambda *_: {demo: (data, sides)})
    monkeypatch.setattr(coop_render, "_layout", lambda *_: [body, replay])
    shot = body.shot(data)
    assert replay.shot(data) == shot
    group = hashlib.sha256(str(data.path.resolve()).casefold().encode()).hexdigest()[:20]
    old_cache = tmp_path / cfg.work_dir_name / "coop takes" / group
    old_cache.mkdir(parents=True)
    (old_cache / (shot["id"] + ".mp4")).write_bytes(b"verified existing body")
    sessions, used = [], []

    def record(plan, job, settings, ffmpeg, extra_shots):
        assert [s["id"] for s in extra_shots] == [shot["id"]]
        sessions.append(job)
        job.mkdir(parents=True, exist_ok=True)
        path = job / (shot["id"] + ".mp4")
        if not path.exists():
            path.write_bytes(b"fresh victim POV")
        return {shot["id"]: (path, shot["start"], "native", None)}

    monkeypatch.setattr(coop_capture, "record_shots", record)
    monkeypatch.setattr(coop_render, "probe", lambda *_: SimpleNamespace(fps=60, frames=180))
    monkeypatch.setattr(coop_render, "_write_part",
                        lambda cfg, part, inputs, frames, samples, scaling, **kw: used.append(Path(inputs[-1]).read_bytes()))
    monkeypatch.setattr(coop_render, "_publish", lambda *_: None)
    coop_render.run_coop(cfg, "Same interval", [item], False, {})
    assert sessions[0] == old_cache and sessions[0] != sessions[1]
    assert used == [b"verified existing body", b"fresh victim POV"]


def test_director_nickname_does_not_invalidate_coop_footage(tmp_path, monkeypatch):
    from test_camera_recording import fake_game, plan_at, shot

    plan = plan_at(tmp_path)
    state, *_ = fake_game(tmp_path, monkeypatch)
    job = tmp_path / "job"
    original = {**shot(), "id": "coop_11_1020_1100"}
    hlae.record(plan, job, hlae.RecordSettings(), extra_shots=[original], shots_only=True)
    labeled = dict(original, player="Actual teammate")
    hlae.record(plan, job, hlae.RecordSettings(), extra_shots=[labeled], shots_only=True)
    assert state["launched"] == 1
    assert hlae.build_job(plan, [], job, hlae.RecordSettings(), extra_shots=[labeled])["clips"][0]["player"] == labeled["player"]


def test_source_audio_ranges_touch_at_fractional_frame_switches(tmp_path):
    from povforge.coop import normalize_camera
    from povforge.coop_render import _layout

    data, sides = match(tmp_path)
    demo = str(data.path)
    item = reel.ReelItem(demo, "11", 1, mode="coop", teammate="12", switches=[[56, "12"], [63, "11"]])
    pieces = _layout([item], {demo: (data, sides)}, normalize_camera({}), 24)
    assert any(abs(p.frame_offset) > .001 for p in pieces)
    for left, right in zip(pieces, pieces[1:]):
        assert left.start / data.tickrate + left.frame_offset + left.duration == pytest.approx(
            right.start / data.tickrate + right.frame_offset)


def test_simultaneous_kills_and_unselected_enemies_keep_separate_replay_ids(tmp_path):
    from povforge.coop import normalize_camera
    from povforge.coop_render import _layout

    data, sides = match(tmp_path)
    demo = str(data.path)
    data.deaths[2] = Death(55, "22", "12", "hegrenade")
    item = reel.ReelItem(demo, "11", 1, mode="coop", teammate="12")
    for chosen in ([], ["21"], ["22", "21"]):
        selected = [event_key(demo, "12", 55, victim) for victim in chosen]
        pieces = _layout([item], {demo: (data, sides)}, normalize_camera({"victim": True, "selected": selected}), 60)
        replays = [p for p in pieces if any(e["kind"] == "replay" for e in p.markers)]
        assert sorted(p.player for p in replays) == sorted(chosen)
        assert all((p.start, p.death, p.end) == (20, 55, 85) for p in replays)
        if replays:
            assert pieces[-len(replays):] == replays


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="requires FFmpeg")
def test_seek_at_144fps_rounds_only_main_footage_and_checks_the_replay_clock(tmp_path):
    from povforge.coop_render import Piece, _publish, _write_part

    cfg = Config(output_dir=tmp_path)
    cfg.record.width, cfg.record.height, cfg.record.fps = 64, 36, 144
    cfg.compose.preset = "ultrafast"
    source = tmp_path / "native.mov"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "nullsrc=s=64x36:r=144,geq=lum='16+8*N':cb=128:cr=128,trim=end_frame=19",
                    "-f", "lavfi", "-i", "sine=frequency=900:r=48000:d=0.15",
                    "-c:v", "libx264", "-video_track_timescale", "90000", "-c:a", "pcm_s16le", str(source)],
                   check=True)
    # The source has exactly 17 frames remaining after this seek.
    inputs = ["-ss", f"{2/144-.000002:.9f}", "-i", str(source)]
    main, victim = tmp_path / "main.mov", tmp_path / "victim.mov"
    _write_part(cfg, main, inputs, 18, 6000, pad_rounding=True)
    with pytest.raises(RuntimeError, match="frame count"):
        _write_part(cfg, victim, inputs, 18, 6000)
    _write_part(cfg, victim, inputs, 17, round(35 * 48000 / 144) - 6000)
    pieces = [Piece("match", str(i), i, i+1, n/144, [{"at": 0, "kind": "replay", "player": str(i)}], 1, True)
              for i, n in enumerate([18, 17])]
    result = _publish(cfg, "Seek boundary", pieces, [main, victim], tmp_path)
    pixels = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(result), "-vf", "scale=1:1",
                                      "-pix_fmt", "gray", "-f", "rawvideo", "-"])
    assert len(pixels) == 35 and abs(pixels[16] - pixels[17]) <= 1
    assert all(b > a for a, b in zip(pixels[18:], pixels[19:]))
    assert [m["at"] for m in video_index.read(result)] == pytest.approx([0, 18/144])


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="requires FFmpeg")
def test_72_one_frame_camera_cuts_keep_video_audio_and_events_on_the_same_clock(tmp_path):
    from povforge.coop_render import Piece, _publish, _write_part

    cfg = Config(output_dir=tmp_path)
    cfg.record.width, cfg.record.height, cfg.record.fps = 64, 36, 144
    cfg.compose.preset = "ultrafast"
    pieces, files, cache = [], [], {}
    for i in range(72):
        sid = str(1 + i % 2)
        samples = round((i + 1) * 48000 / 144) - round(i * 48000 / 144)
        key = sid, samples
        if key not in cache:
            color = "red" if sid == "1" else "blue"
            inputs = ["-f", "lavfi", "-i", f"color=c={color}:s=64x36:r=144:d=0.1",
                      "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=0.1"]
            path = tmp_path / f"{sid}-{samples}.mov"
            _write_part(cfg, path, inputs, 1, samples)
            cache[key] = path
        files.append(cache[key])
        marker = {"kind": "kill", "at": 0, "player": sid}
        pieces.append(Piece("match.dem", sid, i, i + 1, 1 / 144, [marker], 1, True))
    movie = _publish(cfg, "Rapid cuts", pieces, files, tmp_path)
    streams = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
            "stream=codec_type,nb_frames,start_time,duration", "-of", "json", str(movie)]))["streams"]
    assert int(streams[0]["nb_frames"]) == 72
    assert [float(s["start_time"]) for s in streams] == [0, 0]
    assert all(abs(float(s["duration"]) - .5) < 1 / 48000 for s in streams)
    marks = video_index.read(movie)
    assert [m["at"] for m in marks] == pytest.approx([i / 144 for i in range(72)])
    audio = array("h", subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(movie), "-vn",
                                              "-ac", "1", "-ar", "48000", "-f", "s16le", "-"]))
    # A fresh AAC priming gap at any internal cut would silence these 4 ms samples.
    for i in range(1, 72):
        boundary = round(i * 48000 / 144)
        assert max(abs(v) for v in audio[boundary-96:boundary+96]) > 1000
