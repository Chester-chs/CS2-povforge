"""Only the optional post-round cut may keep the entire buy-time discussion."""
import wave

import numpy as np
import pytest

from povforge.commentary.pauses import RATE, finish_outro, finish_round


def _write(path, seconds, speech, *, rate=RATE):
    pcm = np.zeros(round(seconds * rate), dtype="<i2")
    for start, end, level in speech:
        part = pcm[round(start * rate):round(end * rate)]
        part[:] = level * np.sin(2 * np.pi * 340 * np.arange(len(part)) / rate)
    with wave.open(str(path), "wb") as f:
        f.setparams((1, 2, rate, 0, "NONE", "NONE"))
        f.writeframes(pcm.tobytes())
    return pcm


def _read(path):
    with wave.open(str(path), "rb") as f:
        assert (f.getnchannels(), f.getsampwidth(), f.getframerate()) == (1, 2, RATE)
        return np.frombuffer(f.readframes(f.getnframes()), dtype="<i2")


@pytest.mark.parametrize("lead", [0., 48.125])
@pytest.mark.parametrize("guard", [0., .4])
def test_multiple_sentences_keep_the_last_breath_before_the_new_call(tmp_path, lead, guard):
    # Very loud action followed by a quieter discussion with several long pauses.
    # The start of the next call is not part of this edit.
    path = tmp_path / "cast.wav"
    speech = [(0, lead, 26000)] + [
        (lead + a, lead + b, 650)
        for a, b in [(0, 3), (5, 9), (10, 13), (14, 16.1), (16.2, 17.5), (18.8, 20.4)]
    ]
    pcm = _write(path, lead + 20 + guard, speech)
    length, end = finish_outro(path, lead + 20, earliest=lead)
    assert length == end == pytest.approx(lead + 17.8, abs=.015)
    out = _read(path)
    assert np.array_equal(out, pcm[:round(length * RATE)])
    assert np.any(out[round((lead + 17.3) * RATE):]) and not np.any(out[-RATE // 5:])


@pytest.mark.parametrize("speech", [
    [],                                              # No speech boundary at all.
    [(0, 10.4, 12000)],                              # No break before play resumes.
    [(0, 8.9, 12000), (9.03, 10.4, 12000)],          # Short gap inside a phrase.
    [(0, 4, 12000), (5, 10.4, 12000)],                # Do not discard a whole last sentence.
    [(0, 8, 12000), (9, 9.86, 12000), (10, 10.4, 12000)],  # Already quiet at the limit.
    [(0, 10.05, 12000)],                             # Guard-only pause.
])
def test_no_late_pause_keeps_the_limit_without_leaking_the_guard(tmp_path, speech):
    path = tmp_path / "voice.wav"
    pcm = _write(path, 10.4, speech)
    assert finish_outro(path, 10, earliest=2) == (10, 10)
    assert np.array_equal(_read(path), pcm[:10 * RATE])


def test_trailing_silence_ends_at_a_breath_instead_of_padding_to_the_limit(tmp_path):
    path = tmp_path / "voice.wav"
    pcm = _write(path, 13, [(0, 3, 4500), (4.7, 8, 4500)])
    length, end = finish_outro(path, 13, earliest=4)
    assert length == end == pytest.approx(8.3, abs=.015)
    assert np.array_equal(_read(path), pcm[:round(length * RATE)])


@pytest.mark.parametrize("earliest", [4.01, 4.95, 5.])
def test_never_rewind_to_a_pause_before_respawn(tmp_path, earliest):
    path = tmp_path / "voice.wav"
    pcm = _write(path, 5.4, [(0, 3, 7000), (4, 5.4, 7000)])
    assert finish_outro(path, 5, earliest=earliest) == (5, 5)
    assert np.array_equal(_read(path), pcm[:5 * RATE])


@pytest.mark.parametrize("finish", [finish_outro, finish_round])
@pytest.mark.parametrize("length, earliest", [
    (0., 0.), (1., -1.), (1., 1.01), (float("inf"), 0.), (1., float("nan")), (3., 0.),
])
def test_invalid_interval_or_short_file_does_not_modify_voice(tmp_path, length, earliest, finish):
    path = tmp_path / "voice.wav"
    pcm = _write(path, 2, [(0, 2, 4500)])
    with pytest.raises(ValueError):
        finish(path, length, earliest=earliest)
    assert np.array_equal(_read(path), pcm)


def test_rejects_unexpected_sample_rate(tmp_path):
    path = tmp_path / "wrong.wav"
    _write(path, 2, [], rate=8000)
    with pytest.raises(ValueError, match="16 kHz"):
        finish_outro(path, 2, earliest=0)


def test_round_keeps_feedback_and_final_sentence_but_not_the_next_call(tmp_path):
    path = tmp_path / "round.wav"
    pcm = _write(path, 10.4, [(0, 6, 9000), (6.6, 7.5, 9000), (8, 8.8, 9000),
                               (8.88, 9.4, 9000), (9.90, 10.4, 16000)])
    duration, end = finish_round(path, 10., earliest=7.)
    assert duration == end == pytest.approx(9.6, abs=.015)
    result = _read(path)
    assert np.array_equal(result, pcm[:round(duration * RATE)])
    assert np.any(result[9 * RATE:]) and not np.any(result[-RATE // 10:])


def test_round_never_cuts_before_feedback_even_if_pause_started_earlier(tmp_path):
    path = tmp_path / "round.wav"
    _write(path, 10.4, [(0, 8.65, 8000), (9.4, 10.4, 10000)])
    duration, end = finish_round(path, 10., earliest=9.0034)
    assert duration == end and 9.0034 <= end < 9.4
    assert len(_read(path)) == round(duration * RATE)


def test_round_can_close_in_a_noisy_lull(tmp_path):
    path = tmp_path / "crowd.wav"
    pcm = _write(path, 10.4, [(0, 8.9, 10000), (8.9, 9.3, 1600), (9.3, 10.4, 10000)])
    duration, end = finish_round(path, 10., earliest=7.8)
    assert duration == end and 8.95 <= end < 9.3
    result = _read(path)
    assert len(result) == round(duration * RATE) and result[-1] == 0
    assert np.array_equal(result[:8 * RATE], pcm[:8 * RATE])


def test_round_leading_silence_does_not_erase_the_first_utterance(tmp_path):
    path = tmp_path / "voice.wav"
    _write(path, 2.4, [(.6, 2.4, 7000)])
    assert finish_round(path, 2., earliest=0.) == (2., 2.)
    assert np.any(_read(path)[RATE:])


@pytest.mark.parametrize("earliest", [8.0, 9.93, 10.0])
@pytest.mark.parametrize("guard", [0., .4])
def test_uninterrupted_round_fades_without_adding_or_removing_time(tmp_path, earliest, guard):
    path = tmp_path / "end.wav"
    pcm = _write(path, 10 + guard, [(0, 7.4, 9000), (7.95, 9, 9000), (9.07, 10, 9000),
                                     (10, 10.4, 23000)])
    assert finish_round(path, 10., earliest=earliest) == (10., 10.)
    result = _read(path)
    assert len(result) == 10 * RATE and result[-1] == 0
    assert np.array_equal(result[:-800], pcm[:10 * RATE - 800])
    assert 0 < np.max(abs(result[-160:])) < 2000
