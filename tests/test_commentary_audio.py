import json
from pathlib import Path
import shutil
import subprocess

import numpy as np
import pytest

from povforge import extras
from povforge.commentary.audio import mix_voice, validate_broadcast
from povforge.compose import ComposeSettings, concat_line
from povforge.media import LOCAL_INPUT, ffprobe_for


FFMPEG = shutil.which("ffmpeg")
needs_ffmpeg = pytest.mark.skipif(not FFMPEG or not shutil.which("ffprobe"), reason="needs FFmpeg")


def run(*args):
    return subprocess.run([FFMPEG, "-v", "error", "-nostdin", *map(str, args)],
                          capture_output=True, timeout=30, check=True).stdout


def tracks(path):
    result = subprocess.check_output([ffprobe_for(FFMPEG), "-v", "error", "-show_streams",
                                      "-of", "json", str(path)], timeout=15)
    return json.loads(result)["streams"]


def video_packets(path):
    return run("-i", path, "-map", "0:v:0", "-c", "copy", "-f", "hash", "pipe:1")


def amplitude(samples, at, frequency):
    section = samples[round(at * 12000):round(at * 12000) + 1200]
    wave = np.exp(-2j * np.pi * frequency * np.arange(len(section)) / 12000)
    return 2 * abs(np.dot(section, wave)) / len(section)


def sound(path):
    raw = run("-i", path, "-ar", 12000, "-ac", 1, "-f", "f32le", "pipe:1")
    return np.frombuffer(raw, "<f4")


@needs_ffmpeg
def test_real_cut_keeps_quieter_game_sound_under_isolated_voice_and_joins(tmp_path):
    game, voice = tmp_path / "game.mp4", tmp_path / "解说 'B' & 01.wav"
    run("-f", "lavfi", "-i", "testsrc2=s=96x54:r=30:d=2",
        "-f", "lavfi", "-i", "sine=frequency=250:duration=2",
        "-c:v", "libx264", "-c:a", "aac", game)
    run("-f", "lavfi", "-i", "sine=frequency=700:duration=0.25",
        "-f", "lavfi", "-i", "sine=frequency=1300:duration=0.75",
        "-filter_complex", "[0:a][1:a]concat=n=2:v=0:a=1", "-ar", "16000", voice)
    original = voice.read_bytes()
    piece, silent = tmp_path / "piece.mp4", tmp_path / "silent.mp4"
    extras._cut(game, 0.25, 1.25, piece, ComposeSettings(ffmpeg=FFMPEG))
    run("-i", piece, "-c:v", "copy", "-an", silent)
    original_video = video_packets(piece)
    original_level = amplitude(sound(piece), 0.3, 250)
    # _cut can round a half-frame start and produce slightly less than 1 s.
    original_stream = tracks(piece)[0]
    duration = float(original_stream["duration"])
    for cut in (piece, silent):
        mix_voice(cut, voice, FFMPEG)
        assert video_packets(cut) == original_video
        video, audio = tracks(cut)
        assert (video["time_base"], video["nb_frames"]) == ("1/90000", original_stream["nb_frames"])
        assert float(video["start_time"]) == pytest.approx(0, abs=0.001)
        assert (audio["codec_name"], audio["sample_rate"], audio["channels"]) == ("aac", "48000", 2)
        assert float(audio["duration"]) == pytest.approx(float(video["duration"]), abs=0.001)
    assert voice.read_bytes() == original
    mixed, speech = sound(piece), sound(silent)
    for samples in (mixed, speech):
        assert amplitude(samples, 0.1, 700) > 0.08
        assert amplitude(samples, 0.3, 1300) > 0.08
    assert amplitude(mixed, 0.3, 250) / original_level == pytest.approx(0.35, abs=0.04)
    assert amplitude(speech, 0.3, 250) < 0.003
    assert max(abs(speech[:60])) < 0.025
    end = round(duration * 12000)
    assert max(abs(speech[end - 60:end])) < 0.025

    listing, result = tmp_path / "list.txt", tmp_path / "joined.mp4"
    listing.write_text(concat_line(piece) + concat_line(silent), encoding="utf-8")
    run("-f", "concat", "-safe", 0, "-i", listing, "-c", "copy", result)
    video, audio = tracks(result)
    assert int(video["nb_frames"]) == 2 * int(original_stream["nb_frames"])
    assert float(audio["duration"]) == pytest.approx(2 * duration, abs=0.03)


@needs_ffmpeg
def test_voice_duration_and_broadcast_tracks_are_checked_before_mixing(tmp_path):
    piece, source = tmp_path / "piece.mp4", tmp_path / "broadcast.mp4"
    run("-f", "lavfi", "-i", "color=s=64x48:r=24:d=1", "-c:v", "libx264", piece)
    run("-i", piece, "-f", "lavfi", "-i", "sine=frequency=700:duration=1",
        "-c:v", "copy", "-c:a", "aac", source)
    validate_broadcast(source, FFMPEG)
    with pytest.raises(ValueError, match="audio"):
        validate_broadcast(piece, FFMPEG)
    with pytest.raises(ValueError, match="mono WAV"):
        mix_voice(piece, source, FFMPEG)
    before = piece.read_bytes()
    for duration in (0.4, 1.2):
        voice = tmp_path / f"{duration}.wav"
        run("-f", "lavfi", "-i", f"sine=frequency=700:duration={duration}", voice)
        with pytest.raises(ValueError, match="duration"):
            mix_voice(piece, voice, FFMPEG)
        assert piece.read_bytes() == before
    assert not list(tmp_path.glob(".commentary-*.mp4"))
    voice = tmp_path / "short.wav"
    run("-f", "lavfi", "-i", "sine=frequency=700:duration=0.965", voice)
    with pytest.raises(ValueError, match="video"):
        validate_broadcast(voice, FFMPEG)
    mix_voice(piece, voice, FFMPEG)
    assert float(tracks(piece)[1]["duration"]) == pytest.approx(1, abs=0.001)
    assert max(abs(sound(piece)[11520:12000])) < 0.025


@needs_ffmpeg
def test_limiter_keeps_loud_overlapping_voice_and_game_below_full_scale(tmp_path):
    piece, voice = tmp_path / "loud.mp4", tmp_path / "shout.wav"
    tone = "sine=frequency=500:sample_rate=48000:duration=1,volume=7.5"
    run("-f", "lavfi", "-i", "color=s=64x48:r=24:d=1", "-f", "lavfi", "-i", tone,
        "-c:v", "libx264", "-c:a", "aac", "-ac", 2, piece)
    run("-f", "lavfi", "-i", tone, voice)
    mix_voice(piece, voice, FFMPEG)
    # Inspect both stored channels directly. Downmixing correlated stereo to
    # mono adds gain in FFmpeg and can create a peak absent from the export.
    raw = run("-i", piece, "-f", "f32le", "pipe:1")
    stereo = np.frombuffer(raw, "<f4").reshape(-1, 2)
    peaks = np.abs(stereo).max(axis=0)
    assert np.all((0.8 < peaks) & (peaks < 1.0))


def test_absent_broadcast_and_same_file_never_start_ffmpeg(tmp_path, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("unexpected process")

    monkeypatch.setattr(subprocess, "run", unexpected)
    piece = tmp_path / "piece.mp4"
    piece.write_bytes(b"original")
    with pytest.raises(ValueError, match="local"):
        validate_broadcast(tmp_path / "missing.mp4", "ffmpeg")
    with pytest.raises(ValueError, match="separate"):
        mix_voice(piece, piece, "ffmpeg")
    assert piece.read_bytes() == b"original"


def test_local_input_timeout_cleans_only_own_staging_file(tmp_path, monkeypatch):
    piece, source, other = [tmp_path / n for n in ("piece.mp4", "-voice.wav", ".commentary-other.mp4")]
    for path in (piece, source, other):
        path.write_bytes(b"original")

    def timeout(cmd, **options):
        assert options["timeout"] > 0 and options["stdin"] == subprocess.DEVNULL
        assert not options.get("shell")
        if cmd[0] == "ffprobe":
            assert tuple(cmd[3:3 + len(LOCAL_INPUT)]) == LOCAL_INPUT
            kind = "video" if cmd[-1] == str(piece) else "audio"
            info = {"streams": [{"index": 0, "codec_type": kind, "duration": "1", "channels": 1}],
                    "format": {"format_name": "wav" if kind == "audio" else "mov"}}
            return subprocess.CompletedProcess(cmd, 0, json.dumps(info).encode())
        first, second = [i for i, arg in enumerate(cmd) if arg == "-i"]
        for args in (cmd[:first], cmd[first + 2:second]):
            i = args.index(LOCAL_INPUT[0])
            assert tuple(args[i:i + len(LOCAL_INPUT)]) == LOCAL_INPUT
        assert cmd[first + 1] == str(piece) and cmd[second + 1] == str(source)
        staged = Path(cmd[-1])
        assert staged.parent == tmp_path and staged not in (piece, source, other)
        staged.write_bytes(b"incomplete")
        raise subprocess.TimeoutExpired(cmd, 1)

    monkeypatch.setattr(subprocess, "run", timeout)
    with pytest.raises(RuntimeError, match="Timed out"):
        mix_voice(piece, source, "ffmpeg")
    assert set(tmp_path.iterdir()) == {piece, source, other}
    assert all(p.read_bytes() == b"original" for p in (piece, source, other))
