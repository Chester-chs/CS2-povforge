"""Offline checks for bounded commentary processing and exact audio reuse."""
import errno
import hashlib
from pathlib import Path
import io
import math
from types import SimpleNamespace
import wave
import weakref

import numpy as np
import pytest

from povforge.commentary import review, service, voice
from povforge.commentary.voice import RATE
from test_caption_review import SPLIT, Speaker, studio


def test_unchanged_speaker_is_enrolled_once_per_cut_and_state_restarts():
    # Run VoxLock's real sample selection, framing, overlap-add and flushing
    # offline. Only the two ONNX session calls are replaced.
    from voxlock import core

    references = []

    def enroll(_, inputs):
        sample = inputs["enroll"]
        references.append(sample.copy())
        return sample[:, :1], 0, 0

    def predict(_, inputs):
        x, h, c = inputs["wav"], inputs["h"], inputs["c"]
        frames = np.lib.stride_tricks.sliding_window_view(x, core.NFFT, axis=1)[:, ::core.HOP]
        # Depend on both the speaker and recurrent states, so carrying a
        # previous window's memory across a flush is audible in this test.
        y = frames * core.WIN2 * (inputs["enroll_n"] + h + c)
        return y, h + .25, c + .125

    model = core.VoxLock.__new__(core.VoxLock)
    model.enroll = SimpleNamespace(run=enroll)
    model.chunk = SimpleNamespace(run=predict)
    model.state = (1,)
    count = 17 * RATE + 19
    first = 3 * RATE
    audio = np.random.default_rng(23).uniform(-.2, .2, first + count + RATE // 2).astype("f")
    # The file API makes a completely new stream for every overlapping window.
    expected = voice._isolate(SimpleNamespace(isolate=model.isolate), audio, first, count)
    assert len(references) == 4
    original = references[0]
    references.clear()
    actual = voice._isolate(model, audio, first, count)
    assert len(references) == 1
    np.testing.assert_array_equal(references[0], original)
    np.testing.assert_array_equal(actual, expected)
    voice._isolate(model, -audio, first, count)
    assert len(references) == 2
    np.testing.assert_array_equal(references[1], -original)


def test_model_download_allows_short_reads_and_caps_buffers(tmp_path, monkeypatch):
    data = b"data" * 600_000
    name = "voice.onnx"
    monkeypatch.setattr(voice, "_WEIGHTS", [(name, len(data), hashlib.sha256(data).hexdigest())])

    class SlowResponse(io.BytesIO):
        def read(self, size=-1):
            assert 0 < size <= 1024 * 1024
            return super().read(min(size, 180_011))

    response = SlowResponse(data)
    monkeypatch.setattr(voice.tools, "_get", lambda _: response)
    assert (voice._models(tmp_path, lambda _: None) / name).read_bytes() == data
    assert response.closed


def test_interrupted_model_download_never_replaces_an_existing_file(tmp_path, monkeypatch):
    folder = tmp_path / "voxlock-v2"
    folder.mkdir()
    previous = folder / "voice.onnx"
    previous.write_bytes(b"existing")
    monkeypatch.setattr(voice, "_WEIGHTS", [(previous.name, 11, "invalid")])

    class Interrupted(io.BytesIO):
        def read(self, size=-1):
            if self.tell():
                raise OSError("connection lost")
            return super().read(size)

    response = Interrupted(b"partial")
    monkeypatch.setattr(voice.tools, "_get", lambda _: response)
    with pytest.raises(RuntimeError, match="download VoxLock"):
        voice._models(tmp_path, lambda _: None)
    assert response.closed and previous.read_bytes() == b"existing"
    assert list(folder.iterdir()) == [previous]


def test_model_staging_distinguishes_full_disk_from_network_failure(tmp_path, monkeypatch):
    response = io.BytesIO(b"verified")
    monkeypatch.setattr(voice.tools, "_get", lambda _: response)
    monkeypatch.setattr(voice, "_WEIGHTS", [("model.onnx", 8, "not published")])
    original_open = Path.open

    class Full(io.BytesIO):
        def write(self, data):
            raise OSError(errno.ENOSPC, "Disk full")

    def open_staging(file, *args, **kwargs):
        if file.name == "model.onnx" and args == ("wb",):
            return Full()
        return original_open(file, *args, **kwargs)

    monkeypatch.setattr(Path, "open", open_staging)
    with pytest.raises(OSError) as error:
        voice._models(tmp_path, lambda _: None)
    assert error.value.errno == errno.ENOSPC and response.closed
    assert not list((tmp_path / "voxlock-v2").iterdir())


def test_pcm_write_is_bounded_and_matches_whole_cut_gain(tmp_path, monkeypatch):
    count = 17 * RATE + 41
    audio = np.random.default_rng(17).uniform(-1.5, 1.5, count + RATE // 2).astype("f")
    model = SimpleNamespace(isolate=lambda window, sample: window * .83)
    cut = voice._isolate(model, audio, 0, count)
    cut *= .9 / float(np.max(np.abs(cut)))
    expected = np.rint(cut * 32768).astype("<i2").tobytes()
    extractor = voice.VoiceExtractor("ffmpeg", tmp_path, lambda _: None)
    extractor._model = model
    monkeypatch.setattr(voice, "_decode", lambda *args: audio)
    write = wave.Wave_write.writeframesraw

    def bounded(stream, samples):
        assert memoryview(samples).nbytes <= 2 * voice._BLOCK
        return write(stream, samples)

    monkeypatch.setattr(wave.Wave_write, "writeframesraw", bounded)
    file = tmp_path / "voice.wav"
    extractor.extract(tmp_path / "source", 0, count / RATE, file)
    with wave.open(str(file), "rb") as src:
        assert src.getnframes() == count
        assert src.readframes(count) == expected


@pytest.mark.parametrize("frames,limit", [
    (0, 8000), (1, 8000), (9 * RATE + 123, 8000), (35 * RATE + 91, 1),
    (24 * RATE + 13, 11), (161 * RATE + 211, 8000),
])
def test_waveform_keeps_slice_boundaries_and_full_scale(tmp_path, monkeypatch, frames, limit):
    data = np.random.default_rng(91).integers(-12000, 12000, frames, dtype="<i2")
    if frames:
        data[-1] = -32768
    if frames > 8 * RATE:
        data[8 * RATE - 1] = 30000
        data[8 * RATE] = -25000
    file = tmp_path / "voice.wav"
    with wave.open(str(file), "wb") as dest:
        dest.setparams((1, 2, RATE, 0, "NONE", "NONE"))
        dest.writeframes(data.tobytes())
    read = wave.Wave_read.readframes

    def bounded(stream, n):
        assert n <= 8 * RATE
        return read(stream, n)

    monkeypatch.setattr(wave.Wave_read, "readframes", bounded)
    expected = []
    if frames:
        count = max(1, min(limit, math.ceil(frames / RATE * 50)))
        size = math.ceil(frames / count)
        padded = np.zeros(count * size, dtype=np.float32)
        padded[:frames] = np.abs(data.astype(np.float32)) / 32768
        expected = np.rint(np.sqrt(padded.reshape(count, size).max(axis=1)) * 100).astype(int).tolist()
    assert review.peaks(file, limit=limit) == expected


def test_review_releases_isolation_model_before_asr_and_reuses_staging(studio, monkeypatch):
    models, staging = [], []

    class Extractor(Speaker):
        def __init__(self, *args):
            models.append(weakref.ref(self))

        def extract(self, src, at, duration, out):
            staging.append(out)
            super().extract(src, at, duration, out)

    def ready(log):
        assert len(models) == 1 and models[0]() is None

    monkeypatch.setattr(service, "VoiceExtractor", Extractor)
    monkeypatch.setattr(review.captions, "ensure_ready", ready)
    studio.prepare(SPLIT, [studio.item()])
    assert len(staging) == 2 and staging[0] == staging[1]
    assert len(studio.heard) == 2 and studio.heard[0] != studio.heard[1]


def test_review_reuses_each_warm_transcript_in_a_single_read(studio, monkeypatch):
    items = [studio.item()]
    original, request = studio.prepare(SPLIT, items)
    reads = []
    lookup = review.cached_speech

    def counted(name, *args):
        reads.append(name)
        return lookup(name, *args)

    monkeypatch.setattr(review, "cached_speech", counted)
    monkeypatch.setattr(review.captions, "ensure_ready", lambda _: pytest.fail("unexpected engine start"))
    restored = review.build(studio.cfg, items, "cast.mp4", "zh", request, review.Store(studio.tmp / "other"),
                            log=lambda _: None, step=lambda *a: None, cancelled=lambda: False)
    assert len(reads) == len(set(reads)) == len(studio.heard) == 2
    for key in original["order"]:
        assert original["segments"][key]["captions"] == restored["segments"][key]["captions"]
