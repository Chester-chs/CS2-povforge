"""Lyric recognition (lyric_asr) without whisper.cpp: its JSON stands in for the engine."""

import json
import shutil
import wave
from pathlib import Path

import pytest

from povforge import lyric_asr, lyrics, tools

FFMPEG = shutil.which("ffmpeg")
needs_ffmpeg = pytest.mark.skipif(not FFMPEG, reason="FFmpeg required")


@pytest.fixture(autouse=True)
def _state(tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path / "state"))


def seg(a, b, text):
    return {"offsets": {"from": int(a * 1000), "to": int(b * 1000)}, "text": text}


def test_phrases_become_lines_at_punctuation_across_the_models_segments():
    text = lyric_asr.to_lrc([seg(4.13, 13.64, " Twinkle, twinkle, little star, how I wonder what you are, up above the"
                                               " world so high, like"),
                             seg(13.64, 18.0, " a diamond in the sky.")])
    rows = text.splitlines()
    assert rows[0].startswith("[00:04.13]Twinkle, twinkle,")
    assert "[00:" in rows[-1] and rows[-1].endswith("]")          # the screen clears after the last line
    words = [r.split("]", 1)[1] for r in rows if not r.endswith("]")]
    assert "like a diamond in the sky." in words and not any(w.endswith(" like") for w in words)
    assert all(len(w) <= lyric_asr.MAX_LINE for w in words)
    starts = [lyrics.parse(text, require_complete=False)[i].ms for i in range(len(words))]
    assert starts == sorted(starts)


def test_a_pause_clears_the_screen_and_noise_is_dropped():
    text = lyric_asr.to_lrc([seg(1.0, 3.0, "Hello darkness, my old friend"), seg(3.0, 9.0, "[Music] ♪"),
                             seg(9.0, 11.0, "(instrumental)"), seg(12.0, 14.0, "I've come to talk with you again")])
    rows = text.splitlines()
    assert rows == ["[00:01.00]Hello darkness, my old friend", "[00:03.00]",
                    "[00:12.00]I've come to talk with you again", "[00:14.00]"]


def test_chinese_is_cut_into_short_lines():
    text = lyric_asr.to_lrc([seg(0, 8, "我们一起走过的路，都变成了最好的回忆，留在那个夏天的晚上和风里面一直一直到很久很久以后")])
    words = [r.split("]", 1)[1] for r in text.splitlines() if not r.endswith("]")]
    assert len(words) >= 2 and all(len(w) <= lyric_asr.MAX_LINE for w in words)


def test_nothing_sung_gives_nothing():
    assert lyric_asr.to_lrc([seg(0, 5, "[Music]"), {"bad": 1}]) == ""


def test_not_installed_until_every_file_is_checked():
    assert not lyric_asr.ready()


def test_a_same_size_change_or_a_corrupt_marker_fails_component_verification(tmp_path):
    model = tmp_path / "sample"
    model.write_bytes(b"good")
    digest = lyric_asr._sha256(model)
    marker = tmp_path / "sample.ok"
    marker.write_text(f"{digest} 4", encoding="utf-8")
    assert lyric_asr._verified(model, digest)
    other = tmp_path / "replacement"
    other.write_bytes(b"oops")
    other.replace(model)
    assert not lyric_asr._verified(model, digest)
    marker.write_bytes(b"\xff\xfe")
    assert not lyric_asr._verified(model, digest)


def test_bad_recognizer_offsets_cannot_spoil_an_otherwise_usable_result():
    rows = [{"offsets": {"from": bad, "to": 1000}, "text": "broken"}
            for bad in (float("nan"), -float("inf"), 10**400)]
    assert lyric_asr.to_lrc(rows + [seg(1, 2, "test")]) == "[00:01.00]test\n[00:02.00]"


def test_a_download_with_the_wrong_checksum_is_refused(monkeypatch):
    monkeypatch.setattr(lyric_asr.sys, "platform", "win32")
    monkeypatch.setattr(tools, "_download", lambda url, dest, what, progress: Path(dest).write_bytes(b"not it"))
    with pytest.raises(RuntimeError, match="checksum"):
        lyric_asr.install()
    assert not lyric_asr.ready()
    assert not list(lyric_asr.engine_dir().glob("*.part"))


def test_offline_install_says_so(monkeypatch):
    monkeypatch.setattr(lyric_asr.sys, "platform", "win32")

    def offline(*a, **k):
        raise OSError("no network")
    monkeypatch.setattr(tools, "_download", offline)
    with pytest.raises(RuntimeError, match="could not be downloaded: no network"):
        lyric_asr.install()


def test_recognize_asks_for_the_download_first(tmp_path):
    song = tmp_path / "song.wav"
    song.write_bytes(b"x")
    with pytest.raises(lyric_asr.NotInstalled, match="557 MB"):
        lyric_asr.recognize(song)


@needs_ffmpeg
def test_recognize_reads_the_engines_result(tmp_path, monkeypatch):
    song = tmp_path / "song.wav"
    with wave.open(str(song), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\0\0" * 16000)
    monkeypatch.setattr(lyric_asr, "ready", lambda: True)
    monkeypatch.setattr(lyric_asr, "engine_exe", lambda: tmp_path / "whisper-cli.exe")
    seen = {}

    def engine(cmd, progress, flags):
        seen["cmd"] = cmd
        out = Path(cmd[cmd.index("-of") + 1])
        out.with_suffix(".json").write_text(json.dumps({"result": {"language": "en"},
                                                        "transcription": [seg(0.5, 2.5, "Hello darkness, my old friend")]}),
                                            encoding="utf-8")
        progress("Recognising lyrics", 1.0)
    monkeypatch.setattr(lyric_asr, "_run", engine)
    steps = []
    result = lyric_asr.recognize(song, lambda stage, f: steps.append(stage), ffmpeg=FFMPEG)
    assert result == {"lrc": "[00:00.50]Hello darkness, my old friend\n[00:02.50]", "language": "en", "lines": 1}
    assert "--vad" in seen["cmd"] and "-ojf" in seen["cmd"] and seen["cmd"][seen["cmd"].index("-l") + 1] == "auto"
    assert "Recognising lyrics" in steps
    with pytest.raises(ValueError):
        lyric_asr.recognize(song, language="en; del")
