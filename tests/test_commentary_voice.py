"""Offline tests for local, time-aligned commentary extraction."""

import hashlib
import io
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace
import wave

import numpy as np
import pytest

from povforge.commentary import voice
from povforge.commentary.voice import RATE, VoiceExtractor


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def unexpected(*args):
        pytest.fail("Unexpected model download")

    monkeypatch.setattr(voice.tools, "_get", unexpected)


def extractor(tmp_path, isolate):
    instance = VoiceExtractor("ffmpeg", tmp_path, lambda _: None)
    instance._model = SimpleNamespace(isolate=isolate)
    return instance


def read_pcm(path, count):
    with wave.open(str(path), "rb") as stream:
        assert stream.getparams()[:4] == (1, 2, RATE, count)
        return np.frombuffer(stream.readframes(count), "<i2")


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs FFmpeg")
def test_real_seek_and_overlap_preserve_every_sample_and_tame_shouts(tmp_path):
    source, output = tmp_path / "解说 & recording.wav", tmp_path / "isolated.wav"
    first, count = 3 * RATE + 197, 10 * RATE + RATE // 4 + 37
    raw = np.random.default_rng(34).integers(-8000, 8000, 14 * RATE, dtype="<i2")
    raw[first + 7 * RATE] = 28_000
    with wave.open(str(source), "wb") as stream:
        stream.setparams((1, 2, RATE, 0, "NONE", ""))
        stream.writeframes(raw.tobytes())
    references = []

    def isolate(window, sample):
        assert 3 * RATE <= len(window) < count
        references.append(sample)
        return 2 * window

    extractor(tmp_path, isolate).extract(source, first / RATE, count / RATE, output)
    assert len(references) == 3 and all(s is references[0] for s in references)
    np.testing.assert_array_equal(references[0], raw[first:first + count] / 32768)
    actual = read_pcm(output, count)
    expected = np.rint(raw[first:first + count].astype(float) * (0.9 * 32768 / 28_000))
    np.testing.assert_allclose(actual, expected, atol=1, rtol=0)
    assert actual.max() == round(0.9 * 32768)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs FFmpeg")
def test_matroska_audio_delay_and_submillisecond_trim(tmp_path):
    source = tmp_path / "delay.mkv"
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin",
                    "-f", "lavfi", "-i", "color=s=64x48:r=10:d=3",
                    "-itsoffset", "0.50", "-f", "lavfi", "-i", "sine=frequency=500:duration=2:sample_rate=16000",
                    "-c:v", "ffv1", "-c:a", "pcm_s16le", str(source)], check=True, timeout=30)
    first = 1234
    audio = voice._decode("ffmpeg", source, first, RATE)
    assert len(audio) == RATE
    # The first sample of a sine is zero, so onset is one sample after 0.5 s.
    assert np.flatnonzero(np.abs(audio) > 0.0001)[0] == RATE // 2 + 1 - first


@pytest.mark.parametrize("first", [0, 4 * RATE - 1777])
def test_short_cut_borrows_context_but_keeps_only_requested_samples(first, tmp_path, monkeypatch):
    audio = np.random.default_rng(25).uniform(-0.5, 0.5, 4 * RATE).astype("f")
    monkeypatch.setattr(voice, "_decode", lambda _, src, start, n: audio[start:start + n])

    def isolate(window, sample):
        assert len(window) >= 3 * RATE and len(sample) >= 3 * RATE
        return window * 0.5

    output = tmp_path / "voice.wav"
    extractor(tmp_path, isolate).extract(tmp_path / "in.mkv", first / RATE, 1777 / RATE, output)
    np.testing.assert_array_equal(read_pcm(output, 1777), np.rint(audio[first:first + 1777] * 16384))


def test_crossfade_blends_predictions_without_a_gap_or_level_step():
    values = iter([0.2, 0.6])
    model = SimpleNamespace(isolate=lambda audio, sample: np.full_like(audio, next(values)))
    cut = voice._isolate(model, np.ones(8 * RATE, dtype="f"), 0, 8 * RATE)
    assert np.all(cut[:5 * RATE] == 0.2) and np.all(cut[-RATE:] == 0.6)
    assert np.all(np.diff(cut) >= 0) and np.max(np.diff(cut)) < 0.001


@pytest.mark.parametrize("failure", ["copy", "copy_late", "wrong_shape", "nan", "silent", "exception"])
def test_invalid_or_unseparated_output_never_replaces_an_existing_file(tmp_path, monkeypatch, failure):
    audio = np.linspace(-0.3, 0.5, 12 * RATE, dtype="f")
    monkeypatch.setattr(voice, "_decode", lambda *args: audio)
    (tmp_path / "source").write_bytes(b"original")
    output = tmp_path / "voice.wav"
    output.write_bytes(b"previous")

    def isolate(window, sample):
        if failure == "copy":
            return window.copy()
        if failure == "copy_late":
            result = window.copy() if window[0] > 0 else window * 0.5
            result[0] = 0  # even if the warm-up changed, the actual cut was copied
            return result
        if failure == "wrong_shape":
            return window[:-1]
        if failure == "nan":
            return np.full_like(window, np.nan)
        if failure == "silent":
            return np.zeros_like(window)
        raise RuntimeError("inference failed")

    with pytest.raises((RuntimeError, ValueError)):
        extractor(tmp_path, isolate).extract(tmp_path / "source", 3, 8, output)
    assert output.read_bytes() == b"previous"


@pytest.mark.parametrize("invalid", [np.zeros(3 * RATE - 1), np.full(3 * RATE, np.inf)])
def test_missing_context_or_invalid_audio_fails_before_loading_model(tmp_path, monkeypatch, invalid):
    monkeypatch.setattr(voice, "_decode", lambda *args: invalid)
    instance = VoiceExtractor("ffmpeg", tmp_path, print)
    with pytest.raises(ValueError, match="Insufficient"):
        instance.extract(tmp_path / "source", 0, 0.5, tmp_path / "out.wav")
    assert not list(tmp_path.iterdir())


def test_local_only_bounded_decode_and_source_protection(tmp_path, monkeypatch):
    source = tmp_path / "-movie.mkv"
    source.write_bytes(b"broadcast")
    calls = []

    def timeout(cmd, **options):
        calls.append(cmd)
        pos = cmd.index("-protocol_whitelist")
        assert tuple(cmd[pos:pos + len(voice.media.LOCAL_INPUT)]) == voice.media.LOCAL_INPUT
        assert cmd[cmd.index("-i") + 1] == str(source.resolve())
        assert not options.get("shell") and options["stdin"] == subprocess.DEVNULL
        assert options["timeout"] > 0 and options["check"]
        raise subprocess.TimeoutExpired(cmd, 1)

    monkeypatch.setattr(subprocess, "run", timeout)
    instance = VoiceExtractor("ffmpeg", tmp_path, print)
    for path, at, duration in [(source, -1, 1), (source, 0, float("inf")), (source, 1, 0),
                               (Path("//server/share/file.mkv"), 0, 2)]:
        with pytest.raises(ValueError):
            instance.extract(path, at, duration, tmp_path / "out.wav")
    with pytest.raises(ValueError, match="separate"):
        instance.extract(source, 1, 1, source)
    assert not calls
    with pytest.raises(RuntimeError, match="decode"):
        instance.extract(source, 1, 1, tmp_path / "out.wav")
    assert len(calls) == 1 and source.read_bytes() == b"broadcast"


def test_downloads_only_pinned_models_and_verifies_cache_offline(tmp_path, monkeypatch):
    data = {"enroll.onnx": b"sample", "chunk_int8.onnx": b"chunk"}
    weights = [(n, len(b), hashlib.sha256(b).hexdigest()) for n, b in data.items()]
    monkeypatch.setattr(voice, "_WEIGHTS", weights)
    requests, engines = [], []

    def download(url):
        requests.append(url)
        return io.BytesIO(data[url.split("/")[-1]])

    def load(**options):
        engines.append(options)
        return object()

    monkeypatch.setitem(sys.modules, "voxlock", SimpleNamespace(VoxLock=load))
    with monkeypatch.context() as patch:
        patch.setattr(voice.tools, "_get", download)
        instance = VoiceExtractor("ffmpeg", tmp_path, print)
        assert instance._engine() is instance._engine()
    assert requests == [voice._BASE + n for n in data]
    folder = tmp_path / "voxlock-v2"
    assert engines == [dict(model_dir=folder, precision="int8", threads=1)]
    assert voice._models(tmp_path, print) == folder

    bad = folder / "enroll.onnx"
    bad.write_bytes(b"broken")  # same size as the valid model
    for corrupted in (b"wrong!", b"short", b"sample-oversized"):
        monkeypatch.setattr(voice.tools, "_get", lambda url: io.BytesIO(corrupted))
        with pytest.raises(RuntimeError, match="SHA-256"):
            VoiceExtractor("ffmpeg", tmp_path, print)._engine()
        assert bad.read_bytes() == b"broken" and len(engines) == 1
