"""Only complete, local, app-owned isolated cuts may be reused or pruned."""
import json
import os
from pathlib import Path
import stat
import struct
from types import SimpleNamespace
import wave

import pytest

from povforge.commentary import voices
from povforge.commentary.voice import RATE


NAME = "a" * 40


def wav(file, count=3200, *, rate=RATE, channels=1, width=2):
    samples = bytes((n % 251 for n in range(count * channels * width)))
    with wave.open(str(file), "wb") as stream:
        stream.setparams((channels, width, rate, 0, "NONE", "NONE"))
        stream.writeframes(samples)
    return samples


def pair(folder, name=NAME):
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / f"{name}.wav"
    wav(file)
    note = file.with_suffix(".json")
    note.write_text(json.dumps({"final": .2, "spoken_end": .18}), encoding="utf-8")
    return file, note


def redirect(link, target):
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


def test_only_owned_pairs_are_pruned_even_when_over_budget(tmp_path, monkeypatch):
    folder = tmp_path / "voices"
    owned = pair(folder)
    kept = pair(folder, "b" * 40)
    unrelated = pair(folder, "interview")
    other = pair(folder, "c" * 40)
    other[1].write_text('{"author":"recordist"}', encoding="utf-8")
    single = folder / ("d" * 40 + ".wav")
    wav(single)
    monkeypatch.setattr(voices, "KEEP_BYTES", 0)
    voices.prune(folder, {"b" * 40})
    assert not any(f.exists() for f in owned)
    assert all(f.is_file() for f in (*kept, *unrelated, *other, single))


def test_a_cache_miss_and_a_sweep_never_create_a_folder(tmp_path):
    folder = tmp_path / "missing" / "voices"
    assert voices.find(folder, NAME) is None
    voices.prune(folder)
    assert not folder.parent.exists()


def test_junction_ancestors_are_never_followed_for_read_write_or_cleanup(tmp_path, monkeypatch):
    other, link = tmp_path / "other", tmp_path / "link"
    file, note = pair(other / "voices")
    before = file.read_bytes(), note.read_bytes()
    redirect(link, other)
    folder = link / "voices"
    local = tmp_path / "new.wav"
    wav(local, 1600)
    assert voices.find(folder, NAME) is None
    assert voices.fetch(folder, NAME, tmp_path / "out.wav") is None
    assert not voices.trim_start(folder / file.name, tmp_path / "out.wav", .05)
    assert not voices.trim_start(local, link / "out.wav", .05)
    pair(tmp_path / "local")
    assert voices.fetch(tmp_path / "local", NAME, link / "out.wav") is None
    assert not (tmp_path / "out.wav").exists() and not (other / "out.wav").exists()
    voices.store(folder, NAME, local, .1, .1)
    voices.store(tmp_path / "safe", NAME, folder / file.name, .2, .2)
    assert voices.find(tmp_path / "safe", NAME) is None
    monkeypatch.setattr(voices, "KEEP_BYTES", 0)
    voices.prune(folder)
    assert (file.read_bytes(), note.read_bytes()) == before


def test_sample_rounding_and_a_failed_timestamp_update_do_not_force_reisolation(tmp_path, monkeypatch):
    folder = tmp_path / "voices"
    source, dest = tmp_path / "voice.wav", tmp_path / "copy.wav"
    wav(source)
    duration = 3200.9 / RATE        # a pause search uses floor(length * RATE)
    voices.store(folder, NAME, source, duration, duration)

    def read_only(*args):
        raise PermissionError

    monkeypatch.setattr(voices.os, "utime", read_only)
    assert voices.fetch(folder, NAME, dest) == (duration, duration)
    assert dest.read_bytes() == source.read_bytes()


def test_same_length_pcm_damage_is_not_played_or_mixed(tmp_path):
    folder, source, dest = tmp_path / "voices", tmp_path / "voice.wav", tmp_path / "copy.wav"
    wav(source)
    voices.store(folder, NAME, source, .2, .18)
    file = voices.path(folder, NAME)
    file.write_bytes(file.read_bytes()[:44] + bytes(6400))
    dest.write_bytes(b"previous output")
    assert voices.find(folder, NAME) is None
    assert voices.fetch(folder, NAME, dest) is None
    assert dest.read_bytes() == b"previous output"
    voices.store(folder, NAME, source, .2, .18)
    assert voices.fetch(folder, NAME, dest) == (.2, .18)
    assert dest.read_bytes() == source.read_bytes()


def test_a_copy_changed_after_inspection_never_replaces_an_existing_output(tmp_path, monkeypatch):
    folder, source, dest = tmp_path / "voices", tmp_path / "voice.wav", tmp_path / "copy.wav"
    wav(source)
    voices.store(folder, NAME, source, .2, .18)
    dest.write_bytes(b"previous output")

    def changed(src, staged):
        staged.write_bytes(src.read_bytes()[:44] + bytes(6400))

    monkeypatch.setattr(voices.shutil, "copyfile", changed)
    assert voices.fetch(folder, NAME, dest) is None
    assert dest.read_bytes() == b"previous output"


@pytest.mark.parametrize("suffix", [".wav", ".json"])
def test_a_reparse_point_on_either_file_protects_the_pair(tmp_path, monkeypatch, suffix):
    folder = tmp_path / "voices"
    file, note = pair(folder)
    original = file.read_bytes(), note.read_bytes()
    real = Path.lstat

    def marked(path):
        result = real(path)
        if path == file.with_suffix(suffix):
            return SimpleNamespace(st_mode=result.st_mode, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
        return result

    source = tmp_path / "other.wav"
    wav(source, 1600)
    monkeypatch.setattr(Path, "lstat", marked)
    monkeypatch.setattr(voices, "KEEP_BYTES", 0)
    assert voices.find(folder, NAME) is None
    voices.store(folder, NAME, source, .1, .1)
    voices.prune(folder)
    assert (file.read_bytes(), note.read_bytes()) == original


@pytest.mark.parametrize("damage", ["header", "one_byte", "wrong_length", "bad_chunk", "stereo", "wrong_rate"])
def test_corrupt_cached_voice_is_isolated_again_and_the_repair_is_reused(tmp_path, damage):
    from povforge.commentary import service
    from povforge.commentary.cuts import BroadcastRange

    calls = []

    def extract(source, at, length, out):
        calls.append((at, length))
        wav(out, round(length * RATE))

    folder = tmp_path / "voices"
    plan = service.Alignment(Path("mock.mp4"), 100., 64., {}, SimpleNamespace(extract=extract),
                             lambda _: None, identity="mock", voices=folder)
    cut = BroadcastRange(5., 5.2)
    name = plan.voice_name(cut.start, cut.duration, broadcast=cut)
    file, _ = pair(folder, name)
    if damage in ("header", "one_byte"):
        file.write_bytes(file.read_bytes()[:44 if damage == "header" else -1])
    elif damage == "wrong_length":
        wav(file, 1600)
    elif damage == "bad_chunk":
        file.write_bytes(b"RIFF" + struct.pack("<I", 8) + b"WAVEJUNK" + b"\xff" * 4)
    elif damage == "stereo":
        wav(file, channels=2)
    elif damage == "wrong_rate":
        wav(file, rate=8000)
    assert voices.find(folder, name) is None
    for index in (1, 2):
        result = plan.cut_voice(1, cut.start, cut.duration, tmp_path / f"{index}.wav", broadcast=cut)
        assert result == pytest.approx((.2, .2))
    assert calls == [(cut.start, cut.duration)]
    assert file.read_bytes() == (tmp_path / "1.wav").read_bytes() == (tmp_path / "2.wav").read_bytes()


@pytest.mark.parametrize("body", [
    "not json", "[]", "{" * 4200, "[" * 1500 + "]" * 1500,
    '{"final":' + "9" * 400 + ',"spoken_end":0}',
    '{"final":true,"spoken_end":0}', '{"final":0,"spoken_end":0}',
    '{"final":1e400,"spoken_end":0}', '{"final":0.2,"spoken_end":NaN}',
    '{"final":0.2,"spoken_end":-0.1}', '{"final":0.2,"spoken_end":0.21}',
    '{"final":2,"spoken_end":0.2}',
], ids=["invalid", "list", "oversized", "recursive", "huge", "bool", "empty", "inf", "nan", "negative",
        "past_end", "wrong_length"])
def test_bad_end_times_are_cache_misses_and_can_be_replaced(tmp_path, body):
    folder = tmp_path / "voices"
    _, note = pair(folder)
    note.write_text(body, encoding="utf-8")
    assert voices.find(folder, NAME) is None
    source = tmp_path / "source.wav"
    wav(source)
    voices.store(folder, NAME, source, .2, .18)
    assert voices.fetch(folder, NAME, tmp_path / "new" / "voice.wav") == (.2, .18)


@pytest.mark.parametrize("rate,channels,width", [(RATE, 1, 2), (44100, 2, 3)])
def test_trim_start_preserves_exact_pcm_and_format_across_blocks(tmp_path, rate, channels, width):
    source, out = tmp_path / "voice.wav", tmp_path / "mix" / "voice.wav"
    samples = wav(source, 180000, rate=rate, channels=channels, width=width)
    original = source.read_bytes()
    seconds = 17.6 / rate
    assert voices.trim_start(source, out, seconds)
    assert source.read_bytes() == original
    with wave.open(str(out), "rb") as stream:
        assert (stream.getframerate(), stream.getnchannels(), stream.getsampwidth()) == (rate, channels, width)
        assert stream.getnframes() == 180000 - 18
        assert stream.readframes(stream.getnframes()) == samples[18 * channels * width:]
    assert voices.trim_start(source, out, 0.)
    assert out.read_bytes() == original


def test_failed_trim_preserves_input_and_existing_destination(tmp_path):
    source, out = tmp_path / "voice.wav", tmp_path / "copy.wav"
    wav(source)
    original = source.read_bytes()
    out.write_bytes(b"before")
    for seconds in (-.01, .2, 3., float("nan"), float("inf"), True, 10**400):
        assert not voices.trim_start(source, out, seconds)
    assert not voices.trim_start(source, source, .1)
    assert source.read_bytes() == original
    source.write_bytes(original[:-1])
    assert not voices.trim_start(source, out, .1)
    assert not voices.trim_start(tmp_path / "missing.wav", out, .1)
    assert out.read_bytes() == b"before"


def test_trim_keeps_a_single_remaining_sample_and_rejects_a_link_to_the_input(tmp_path):
    source, out = tmp_path / "voice.wav", tmp_path / "copy.wav"
    pcm = wav(source)
    assert voices.trim_start(source, out, 3199 / RATE)
    with wave.open(str(out), "rb") as stream:
        assert stream.getnframes() == 1 and stream.readframes(1) == pcm[-2:]
    alias = tmp_path / "alias.wav"
    try:
        alias.hardlink_to(source)
    except OSError:
        pytest.skip("hard links unavailable")
    assert not voices.trim_start(source, alias, .1)
    assert alias.samefile(source)
