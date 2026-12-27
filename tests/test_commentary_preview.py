"""Local audio playback must use the same time origin as voice extraction."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from povforge.commentary import audio, preview, voice


_MEDIA = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs FFmpeg")


def _broadcast(path, *, delay=0., offset=0., gap=False, muted=False):
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=s=64x48:r=10:d=3"]
    if not muted:
        cmd += ["-itsoffset", str(delay), "-f", "lavfi", "-i",
                f"sine=frequency=673:duration={3 - delay}:sample_rate=48000",
                "-c:a", "pcm_s16le" if path.suffix == ".mkv" else "aac"]
        if gap:
            cmd += ["-af", "aselect='not(between(t,1,1.55))'"]
    subprocess.run([*cmd, "-c:v", "libx264", "-threads", "1", "-output_ts_offset", str(offset), str(path)],
                   check=True, timeout=30)


def _play(path, *, duration=None):
    # Do not seek on the first packet: AAC priming starts before time zero.
    # FFmpeg 8 can emit the final AAC frame's padding on a raw pipe. Use the
    # file's independently checked playback duration for audition, but still
    # compare the entire unbounded decode when testing stream copies.
    limit = ["-t", duration] if duration is not None else []
    raw = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-vn",
                                   *limit, "-ac", "1", "-ar", str(voice.RATE), "-f", "f32le", "-"], timeout=30)
    return np.frombuffer(raw, "<f4")


@_MEDIA
@pytest.mark.parametrize("suffix, delay, offset, gap", [
    (".mp4", .5, 5., False), (".mkv", .5, 5., False), (".mp4", 0., 0., True),
])
def test_seek_delay_nonzero_clock_and_dropped_packets(tmp_path, suffix, delay, offset, gap):
    source = tmp_path / ("-解说 & filter [0]" + suffix)
    _broadcast(source, delay=delay, offset=offset, gap=gap)
    result, duration = preview.prepare_audio(source, tmp_path / "cache", "ffmpeg")
    assert result.suffix == ".m4a" and duration == pytest.approx(3., abs=.001)
    assert audio.validate_broadcast(source, "ffmpeg") == pytest.approx(duration, abs=.001)
    info = preview._inspect(result, "ffmpeg")
    assert len(info["streams"]) == 1
    track = info["streams"][0]
    assert int(track["sample_rate"]) == 48_000
    assert float(track["start_time"]) == float(info["format"]["start_time"]) == 0.
    assert float(track["duration"]) == float(info["format"]["duration"]) == 3.
    rate = voice.RATE
    original = voice._decode("ffmpeg", source, 0, 3 * rate)
    actual = _play(result, duration=track["duration"])
    assert len(original) == 3 * rate
    assert len(actual) == 3 * rate
    assert np.corrcoef(original, actual)[0, 1] > .99
    # A small timing error or premature silence at the tail can hide in the
    # whole-track correlation. Check the last 50 ms on their own.
    tail = rate // 20
    assert np.corrcoef(original[-tail:], actual[-tail:])[0, 1] > .99
    if delay:
        assert np.flatnonzero(abs(actual) > .01)[0] / rate == pytest.approx(delay, abs=.001)
    if gap:
        assert np.max(abs(actual[round(1.12 * rate):round(1.4 * rate)])) < .001
    # Seek past any gap and give the decoder one packet to warm up.
    first = 2 * rate + 135
    sought = voice._decode("ffmpeg", result, first, rate // 2)
    assert len(sought) == rate // 2
    assert np.corrcoef(sought[800:], original[first + 800:first + rate // 2])[0, 1] > .99
    # End a sub-millisecond seek exactly on the last playable sample.
    last = voice._decode("ffmpeg", result, first, 3 * rate - first)
    assert len(last) == 3 * rate - first
    assert np.corrcoef(last[-tail:], original[-tail:])[0, 1] > .99


@_MEDIA
def test_stream_copy_is_sample_identical_and_published_once(tmp_path, monkeypatch):
    source, cache = tmp_path / "cast.mp4", tmp_path / "preview"
    _broadcast(source)
    before = source.read_bytes()
    render = preview._render
    calls = []

    def record(*args):
        calls.append(args[-1])
        return render(*args)

    monkeypatch.setattr(preview, "_render", record)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.map(lambda _: preview.prepare_audio(source, cache, "ffmpeg"), range(2))
    assert first == second and calls == [True]
    result, duration = first
    assert result.parent == cache and duration == 3.
    assert np.array_equal(_play(source), _play(result))
    assert source.read_bytes() == before
    # A truncated fast-start file can still have a readable duration.
    result.write_bytes(result.read_bytes()[:-512])
    assert preview.prepare_audio(source, cache, "ffmpeg") == first
    assert calls == [True, True]
    assert np.array_equal(_play(result), _play(source))
    changed = tmp_path / "replacement.mp4"
    _broadcast(changed, delay=.5)
    changed.replace(source)
    newer, _ = preview.prepare_audio(source, cache, "ffmpeg")
    assert newer != result and result.is_file() and calls[-1] is False


@_MEDIA
def test_no_audio_or_fake_movie_fails_without_publication(tmp_path):
    source, cache = tmp_path / "no-audio.mp4", tmp_path / "cache"
    _broadcast(source, muted=True)
    with pytest.raises(ValueError, match="audio"):
        preview.prepare_audio(source, cache, "ffmpeg")
    source.write_bytes(b"invalid media")
    with pytest.raises(RuntimeError):
        preview.prepare_audio(source, cache, "ffmpeg")
    assert not list(cache.iterdir())


def test_unsafe_or_oversized_inputs_stop_before_ffmpeg(tmp_path, monkeypatch):
    source = tmp_path / "example.mp4"
    source.write_bytes(b"example")
    monkeypatch.setattr(preview.audio, "_run", lambda *_: pytest.fail("should not start ffmpeg"))
    for bad in [Path("//host/share/clip.mp4"), tmp_path / "sample.m3u8", tmp_path / "../file.mp4",
                tmp_path / "file.mp4:stream.mp4", tmp_path / "missing.mp4"]:
        with pytest.raises(ValueError):
            preview.prepare_audio(bad, tmp_path, "ffmpeg")
    with pytest.raises(RuntimeError):
        preview.prepare_audio(source, tmp_path / ".." / "escape", "ffmpeg")
    monkeypatch.setattr(preview.inputs, "_LIMIT", 3)
    monkeypatch.setattr(preview.inputs, "_RESERVE", 0)
    with pytest.raises(ValueError, match="oversized"):
        preview.prepare_audio(source, tmp_path, "ffmpeg")


def test_linked_output_cannot_replace_original(tmp_path, monkeypatch):
    source = tmp_path / "example.mp4"
    source.write_bytes(b"example")
    target = tmp_path / (preview._identity(source) + ".m4a")
    try:
        target.hardlink_to(source)
    except OSError:
        pytest.skip("hard links unavailable")
    monkeypatch.setattr(preview.audio, "_run", lambda *_: pytest.fail("unexpected media access"))
    with pytest.raises(ValueError, match="Unsafe"):
        preview.prepare_audio(source, tmp_path, "ffmpeg")
    assert source.read_bytes() == b"example"


def test_symlinked_cache_is_not_followed(tmp_path, monkeypatch):
    source, cache, other = tmp_path / "cast.mp4", tmp_path / "cache", tmp_path / "other"
    source.write_bytes(b"example")
    other.mkdir()
    try:
        cache.symlink_to(other, target_is_directory=True)
    except OSError:
        if sys.platform != "win32":
            pytest.skip("symlinks unavailable")
        # Standard Windows accounts can create junctions without developer mode.
        import _winapi
        _winapi.CreateJunction(str(other), str(cache))
    monkeypatch.setattr(preview.audio, "_run", lambda *_: pytest.fail("unexpected media access"))
    with pytest.raises(RuntimeError):
        preview.prepare_audio(source, cache, "ffmpeg")
    assert not list(other.iterdir())


def test_no_shell_flags_or_network_protocols_from_media_name(tmp_path, monkeypatch):
    source = tmp_path / "-cast -map 0 [0] & test.mp4"
    target = tmp_path / "preview.m4a"
    commands = []
    monkeypatch.setattr(preview.audio, "_run", lambda cmd, timeout: commands.append(cmd))
    monkeypatch.setattr(preview.shutil, "disk_usage", lambda _: SimpleNamespace(free=2**31))
    preview._render(source, target, "ffmpeg", 10., False)
    command, = commands
    assert command[command.index("-i") + 1] == str(source)
    assert command[command.index("-protocol_whitelist") + 1] == "file"
    assert "-map" not in command and "-n" in command and command[-1] == str(target)


def test_disk_failure_and_mid_render_change_never_publish(tmp_path, monkeypatch):
    source, cache = tmp_path / "cast.mp4", tmp_path / "cache"
    source.write_bytes(b"example")
    monkeypatch.setattr(preview, "_broadcast", lambda *_: (60., False))
    monkeypatch.setattr(preview.shutil, "disk_usage", lambda _: SimpleNamespace(free=1))
    with pytest.raises(RuntimeError, match="space"):
        preview.prepare_audio(source, cache, "ffmpeg")
    assert not list(cache.iterdir())

    def change(path, output, *args):
        output.write_bytes(b"new audio")
        path.write_bytes(b"replacement")

    monkeypatch.setattr(preview, "_render", change)
    monkeypatch.setattr(preview, "_playable", lambda path, *_: path.is_file())
    with pytest.raises(ValueError, match="changed"):
        preview.prepare_audio(source, cache, "ffmpeg")
    assert not list(cache.iterdir())


@pytest.mark.parametrize("duration", [0, -1, 86401, "NaN", "inf"])
def test_media_duration_must_be_bounded(tmp_path, monkeypatch, duration):
    source = tmp_path / "cast.mp4"
    source.write_bytes(b"example")
    info = {"streams": [{"codec_type": "video"}, {"codec_type": "audio", "sample_rate": 48000, "channels": 1}],
            "format": {"duration": duration}}
    monkeypatch.setattr(preview, "_inspect", lambda *_: info)
    with pytest.raises(ValueError, match="duration"):
        preview.prepare_audio(source, tmp_path, "ffmpeg")
