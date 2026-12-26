"""Picture, keys, subtitles and isolated speech must agree on the final cut clock."""
import shutil
import subprocess
import wave

import numpy as np
import pytest

from povforge import lyric_asr, reel, video_index
from povforge.commentary import pauses, service
from povforge.commentary.voice import RATE
from povforge.config import Config
from povforge.media import probe


def signal(length, speaking):
    pcm = np.zeros(round(RATE * length), dtype="<i2")
    for start, end in speaking:
        chunk = pcm[round(start * RATE):round(end * RATE)]
        chunk[:] = 16000 * np.sin(2 * np.pi * 520 * np.arange(len(chunk)) / RATE)
    return pcm


class Speaker:
    def __init__(self, speaking):
        self.speaking = speaking
        self.calls = []

    def extract(self, source, at, length, output):
        self.calls.append((at, length))
        with wave.open(str(output), "wb") as w:
            w.setparams((1, 2, RATE, 0, "NONE", "NONE"))
            w.writeframes(signal(length, self.speaking).tobytes())


def samples(path):
    with wave.open(str(path), "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")


def test_sentence_carries_past_cut_but_next_clause_does_not_leak(tmp_path, monkeypatch):
    speaker = Speaker([(0, 2.35), (2.42, 3.1), (3.7, 5.)])
    alignment = service.Alignment(tmp_path / "match.mp4", 90., 64., {3: (4000, 42.)},
                                  speaker, print, "zh", (), {"font": "SimHei", "color": "#FFAA20", "size": 64})

    def transcribe(path, language, prompt):
        pcm = samples(path)
        assert 3.2 < len(pcm) / RATE < 3.4
        assert np.any(pcm[3 * RATE:]) and not np.any(pcm[-1200:])
        return [{"offsets": {"from": 1920, "to": 3100}, "text": "他也进不来啊"},
                {"offsets": {"from": 3700, "to": 4900}, "text": "下一句"}]
    monkeypatch.setattr(lyric_asr, "transcribe_voice", transcribe)
    track = alignment.for_cut(3, 4032., 2., tmp_path, (1920, 1080), tail=4.)
    assert speaker.calls == [(42.5, 6.4)]
    assert track.extra == pytest.approx(1.26, abs=.025)
    text = (tmp_path / "commentary.ass").read_text(encoding="utf-8")
    assert "他也进不来啊" in text and "下一句" not in text
    assert "SimHei" in text and "&H0020AAFF" in text


def test_manual_end_holds_game_duration_without_the_next_half_sentence(tmp_path):
    speaker = Speaker([(0, 1.65), (2.2, 4.)])
    alignment = service.Alignment(tmp_path / "cast.mp4", 30., 64, {8: (500, 20.)}, speaker, print, "off")
    track = alignment.for_cut(8, 500, 2.65, tmp_path, (1280, 720), tail=0.)
    pcm = samples(track.audio)
    assert track.extra == 0 and not track.subtitle_filter
    assert len(pcm) == round(2.65 * RATE) and not np.any(pcm[2 * RATE:])
    assert np.any(pcm[round(1.5 * RATE):])


def test_quiet_end_already_safe_small_gaps_ignored_and_never_exceed_source(tmp_path):
    assert pauses.boundary(signal(3, [(0, 1.6), (2.4, 3)]), 2 * RATE, 3 * RATE) == 2 * RATE
    assert pauses.boundary(signal(3, [(0, 3)]), 2 * RATE, 3 * RATE) == 2 * RATE
    assert pauses.boundary(signal(3, []), 2 * RATE, 3 * RATE) == 2 * RATE
    assert pauses.boundary(signal(3, [(0, 2.1), (2.15, 2.45)]), 2 * RATE, 3 * RATE) > 2.45 * RATE
    speaker = Speaker([(0, 1.8), (1.9, 2.55)])
    alignment = service.Alignment(tmp_path / "cast.mp4", 12.45, 64, {1: (0, 10)}, speaker, print, "off")
    track = alignment.for_cut(1, 0, 2, tmp_path, (640, 360), tail=6.)
    assert speaker.calls[0][1] == pytest.approx(2.45)
    assert len(samples(track.audio)) <= round(2.45 * RATE)
    assert alignment.for_cut(1, 0, 3, tmp_path, (640, 360), tail=6.) is None
    assert len(speaker.calls) == 1


def test_extra_footage_updates_visible_death_and_key_layer():
    order = video_index.IndexedOrder([("take", 5., 7., [])])
    order.markers = [[{"kind": "round", "at": 0.}]]
    order.marker_sources = {"take": [{"kind": "death", "at": 7.1}, {"kind": "kill", "at": 9.}]}
    reel._extend_picture(order, 0, 9.)
    assert order[0][2] == 9.
    assert len(order.markers[0]) == 2 and order.markers[0][-1]["kind"] == "death"
    assert order.markers[0][-1]["at"] == pytest.approx(2.1)


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="needs FFmpeg")
def test_shortest_selection_allows_frame_rounding_but_not_a_missing_voice_tail(tmp_path):
    from povforge.commentary.audio import _mix_filter, mix_voice
    take, voice = tmp_path / "short.mp4", tmp_path / "voice.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=160x90:r=30:d=1",
                    "-t", "0.25", "-c:v", "libx264", str(take)], check=True)
    Speaker([(0, .25)]).extract(take, 0, .25, voice)
    mix_voice(take, voice, "ffmpeg")
    assert probe(take).frames == 8
    with pytest.raises(ValueError, match="duration"):
        _mix_filter({"index": 0, "duration": .20}, None, 8 / 30, 1 / 30)


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="needs FFmpeg")
def test_seek_just_past_frame_does_not_shorten_a_manual_cut(tmp_path):
    from povforge import extras
    src, out = tmp_path / "src.mp4", tmp_path / "short.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=160x90:r=30:d=5",
                    "-c:v", "libx264", str(src)], check=True)
    extras._cut(src, 1.003, 4.903, out, Config().compose, (160, 90), 30, align_start=True)
    assert probe(out).frames == 117


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="needs FFmpeg")
@pytest.mark.parametrize("limit", [1., 1.4, 2., None])
def test_real_video_stops_before_next_view_and_indexes_the_following_round(tmp_path, limit):
    cfg = Config(output_dir=tmp_path)
    cfg.record.width, cfg.record.height, cfg.record.fps = 320, 180, 30
    cfg.compose.preset = "ultrafast"
    # The red frames belong to another camera. They must not bleed into a held POV.
    src = tmp_path / "take.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
                    "color=black:s=320x180:r=30:d=1,drawbox=c=black:t=fill[b];"
                    "color=red:s=320x180:r=30:d=1[r];[b][r]concat=n=2:v=1:a=0",
                    "-f", "lavfi", "-i", "anullsrc=d=2", "-c:v", "libx264", "-c:a", "aac", str(src)], check=True)
    speaker = Speaker([(.1, 1.5)])
    alignment = service.Alignment(src, 30., 64, {3: (0, 0)}, speaker, print, "off")
    order = video_index.IndexedOrder([(src, 0., 1., []), (src, 1., 2., [])])
    order.markers = [[{"kind": "round", "round": n, "at": 0.}] for n in (3, 8)]
    movie = reel._plain_join(cfg, "spoken", order, alignment=alignment,
                             commentary_starts=[(3, 0), (8, 64)], commentary_limits=[limit, None])
    duration = 1. if limit is None else 1.66
    assert probe(movie).duration == pytest.approx(duration + 1., abs=.06)
    marker = video_index.read(movie)[-1]
    assert marker["round"] == 8 and marker["at"] == pytest.approx(duration, abs=.05)
    if limit == 1.:
        frame = subprocess.check_output(["ffmpeg", "-v", "error", "-ss", "1.3", "-i", str(movie),
                                         "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
        assert frame and max(frame) < 12
        raw = subprocess.check_output(["ffmpeg", "-v", "error", "-ss", "1.2", "-i", str(movie),
                                       "-t", "0.2",
                                       "-ac", "1", "-f", "s16le", "-"])
        assert np.max(np.abs(np.frombuffer(raw, dtype="<i2"))) > 1500
