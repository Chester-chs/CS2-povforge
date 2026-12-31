"""Sample-accurate, bounded and failure-safe editing of isolated voice tails."""
from pathlib import Path
import wave

import numpy as np
import pytest

from povforge.commentary import pauses
from povforge.commentary.voice import RATE


def _write(path, pcm):
    with wave.open(str(path), "wb") as stream:
        stream.setparams((1, 2, RATE, len(pcm), "NONE", "NONE"))
        stream.writeframes(pcm)


def _assert_pcm(path, original, stop, count, fade):
    expected = np.zeros(count, dtype="<i2")
    expected[:stop] = original[:stop]
    if fade:
        n = min(stop, RATE // 20)
        expected[stop - n:stop] = original[stop - n:stop] * np.linspace(1., 0., n)
    with wave.open(str(path), "rb") as stream:
        assert stream.getparams()[:4] == (1, 2, RATE, count)
        assert stream.readframes(count) == expected.tobytes()


@pytest.mark.parametrize("early", [True, False])
def test_sentence_pause_preserves_fractional_clock_fade_and_padding(tmp_path, early):
    path = tmp_path / "clip.wav"
    target = 27 * RATE + 73
    length = (target - .25) / RATE
    original = np.full(target + 4 * RATE, 14000, dtype="<i2")
    # A low but nonzero background makes a misplaced fade visible.
    gap = target - 95 * 160 if early else target + 20 * 160
    original[gap:gap + 75 * 160] = -517
    _write(path, original)
    stop = gap + 16 * 160
    assert pauses.finish(path, length, 3.6) == (length if early else stop / RATE, stop / RATE)
    _assert_pcm(path, original, stop, max(target, stop), early)


@pytest.mark.parametrize("leading", [True, False])
def test_round_preserves_first_utterance_and_breath_across_feedback(tmp_path, leading):
    path = tmp_path / "round.wav"
    first = 19 * RATE + 57
    limit = first + 11 * RATE
    length = (limit + .75) / RATE
    original = np.full(limit + RATE // 2, -12901, dtype="<i2")
    # Only the 800 ms before the feedback may establish the preceding voice.
    gap = first - (80 if leading else 15) * 160
    original[gap:first + 50 * 160] = 0
    _write(path, original)
    stop = limit if leading else first + 5 * 160
    duration = length if leading else stop / RATE
    assert pauses.finish_round(path, length, earliest=(first - .25) / RATE) == (duration, duration)
    _assert_pcm(path, original, stop, stop, True)


def test_long_outro_reads_only_the_tail_when_the_cut_is_unchanged(tmp_path, monkeypatch):
    path = tmp_path / "outro.wav"
    limit = 90 * RATE + 107
    first = limit - 19 * RATE
    _write(path, np.full(limit, 5317, dtype="<i2"))
    reads = []
    read = wave.Wave_read.readframes

    def track(stream, size):
        reads.append((stream.tell(), size))
        return read(stream, size)

    monkeypatch.setattr(wave.Wave_read, "readframes", track)
    monkeypatch.setattr(pauses.tempfile, "NamedTemporaryFile", lambda **kw: pytest.fail("unexpected write"))
    length = (limit + .75) / RATE
    assert pauses.finish_outro(path, length, earliest=(first - .25) / RATE) == (length, length)
    assert all(offset >= first and size <= 8 * RATE for offset, size in reads)
    assert sum(size for _, size in reads) <= limit - first + 1


@pytest.mark.parametrize("failure", ["read", "write", "replace"])
def test_failed_edit_never_publishes_partial_audio(tmp_path, monkeypatch, failure):
    path = tmp_path / "original.wav"
    _write(path, np.full(30 * RATE, 12975, dtype="<i2"))
    before = path.read_bytes()
    read, write = wave.Wave_read.readframes, wave.Wave_write.writeframesraw

    def bounded_read(stream, size):
        assert size <= 8 * RATE
        if failure == "read" and stream.tell() == 0:
            return read(stream, size - 1)
        return read(stream, size)

    def bounded_write(stream, data):
        assert memoryview(data).nbytes <= 16 * RATE
        write(stream, data)
        if failure == "write":
            raise OSError("disk full")

    def reject(staged, target):
        assert staged.parent == path.parent and staged != target == path
        raise OSError("file in use")

    monkeypatch.setattr(wave.Wave_read, "readframes", bounded_read)
    monkeypatch.setattr(wave.Wave_write, "writeframesraw", bounded_write)
    if failure == "replace":
        monkeypatch.setattr(Path, "replace", reject)
    with pytest.raises((OSError, ValueError), match="disk full|file in use|does not cover"):
        pauses.finish_round(path, 29.6, earliest=26.)
    assert path.read_bytes() == before and list(tmp_path.iterdir()) == [path]


def test_truncated_last_partial_frame_and_linked_files_are_not_modified(tmp_path):
    path = tmp_path / "clip.wav"
    _write(path, np.full(3 * RATE + 117, 3051, dtype="<i2"))
    good = path.read_bytes()
    path.write_bytes(good[:-2])
    with pytest.raises(ValueError, match="does not cover"):
        pauses.finish_round(path, 3., earliest=2.)
    assert path.read_bytes() == good[:-2]
    path.write_bytes(good)
    alias = tmp_path / "alias.wav"
    alias.hardlink_to(path)
    with pytest.raises(ValueError, match="links"):
        pauses.finish(alias, 2., .5)
    assert path.samefile(alias) and path.read_bytes() == good
