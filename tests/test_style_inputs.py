"""Local reference analysis reads the same video stream as the preview."""
import json
from types import SimpleNamespace

import numpy as np
import pytest

from povforge import media, style


def test_probe_ignores_cover_art_and_reports_the_first_playable_track(tmp_path, monkeypatch):
    image = dict(codec_type="video", width=720, height=720, disposition={"attached_pic": 1})
    movie = dict(codec_type="video", width=1280, height=720, avg_frame_rate="60/1")
    streams = [image, movie, dict(codec_type="audio")]
    calls = []

    def probe(cmd, **kwargs):
        calls.append(cmd)
        return SimpleNamespace(returncode=0, stdout=json.dumps({"streams": streams}))

    monkeypatch.setattr(style.subprocess, "run", probe)
    info = style.video_info(tmp_path / "clip.mp4", "ffmpeg")
    assert (info["width"], info["height"], info["fps"], info["audio"]) == (1280, 720, 60., True)
    assert set(media.LOCAL_INPUT) <= set(calls[0]) and "attached_pic" in calls[0][calls[0].index("-show_entries") + 1]
    streams.remove(movie)
    with pytest.raises(ValueError, match="no picture"):
        style.video_info(tmp_path / "cover.mp4", "ffmpeg")


def test_reference_reads_restrict_inputs_and_use_the_probed_picture(tmp_path, monkeypatch):
    pictures, sounds = [], []
    clip = tmp_path / "clip.mp4"

    def frames(cmd):
        pictures.append(cmd)
        yield np.zeros((3, style.TH, style.TW, 3), dtype=np.float32)

    def sound(cmd, **kwargs):
        sounds.append(cmd)
        return SimpleNamespace(returncode=0, stdout=bytes(24000))

    monkeypatch.setattr(style, "_frames", frames)
    monkeypatch.setattr(style.subprocess, "run", sound)
    style.read_features(clip, "ffmpeg", {"duration": 1., "fps": 30.})
    style.colour_stats([(clip, 0., 1.)], "ffmpeg")
    style.read_audio(clip, "ffmpeg")
    assert len(pictures) == 2 and len(sounds) == 1
    for cmd in pictures + sounds:
        assert set(media.LOCAL_INPUT) <= set(cmd[:cmd.index("-i")])
    assert all(cmd[cmd.index("-map") + 1] == "0:V:0" for cmd in pictures)


def test_failed_reference_does_not_echo_private_downloader_diagnostics(tmp_path, monkeypatch):
    from povforge import tools
    monkeypatch.setattr(tools, "find_ytdlp", lambda *a: ["stub"])
    monkeypatch.setattr(style.subprocess, "Popen", lambda *a, **kw: SimpleNamespace(
        stdout=["ERROR: private download details"], wait=lambda: 1))
    with pytest.raises(RuntimeError, match="Reference download failed") as failure:
        style.fetch("https://example.invalid/clip", tmp_path)
    assert "private download details" not in str(failure.value)
