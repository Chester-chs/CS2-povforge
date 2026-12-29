"""Lyrics on a finished video (lyric_video), the add_lyrics tool and its confirmation."""

import shutil
import subprocess
import time
import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from povforge import lyric_asr, lyric_video
from povforge.agent import service
from povforge.assistant import engine

FFMPEG = shutil.which("ffmpeg")
needs_ffmpeg = pytest.mark.skipif(not FFMPEG, reason="FFmpeg required")
SUNG = "[00:00.50]Hello darkness, my old friend\n[00:02.00]I've come to talk with you again\n[00:03.50]"


@pytest.fixture(autouse=True)
def _state(tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path / "state"))


def tone_wav(path: Path, seconds: float, delay: float = 0.0, rate: int = 8000):
    """Beeps at irregular times (a "song"), optionally starting ``delay`` seconds in, over soft noise."""
    t = np.arange(int((seconds + delay) * rate)) / rate
    rng = np.random.default_rng(7)
    starts = np.cumsum(rng.uniform(0.25, 0.9, 200))
    beat = np.zeros_like(t)
    for s in starts[starts < seconds]:
        on = (t >= s + delay) & (t < s + delay + 0.12)
        beat[on] = np.sin(2 * np.pi * 440 * t[on])
    x = 0.6 * beat + 0.02 * rng.standard_normal(len(t))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


def video(path: Path, seconds: float, audio: Path | None = None):
    sound = ["-i", str(audio)] if audio else ["-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={seconds}"]
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=gray:s=320x180:r=30:d={seconds}",
                    *sound, "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(path)],
                   check=True)


def test_the_query_comes_from_the_song_file_name():
    assert lyric_video.guess_query("百万级装备听《The Sound of Silence》- Simon & Garfunkel【Hi-Res】.flac") == \
        "Simon & Garfunkel - The Sound of Silence"
    assert lyric_video.guess_query("Neck Deep - Gold Steps（JLRS日落fm）.m4a") == "Neck Deep - Gold Steps"
    assert lyric_video.guess_query("Experience.mp3") == "Experience"


@needs_ffmpeg
def test_the_song_is_found_where_it_plays_in_the_video(tmp_path):
    song, mixed = tmp_path / "song.wav", tmp_path / "mixed.wav"
    tone_wav(song, 30)
    tone_wav(mixed, 30, delay=3.2)
    clip = tmp_path / "clip.mp4"
    video(clip, 33, mixed)
    assert lyric_video.align(song, clip, FFMPEG) == pytest.approx(3.2, abs=0.05)
    other = tmp_path / "other.wav"
    tone_wav(other, 30, delay=0)
    noise = tmp_path / "noise.mp4"
    video(noise, 33)
    assert lyric_video.align(other, noise, FFMPEG) is None        # silence: no match is claimed


@needs_ffmpeg
def test_recognised_lyrics_go_on_a_copy_beside_the_video(tmp_path, monkeypatch):
    clip = tmp_path / "NiKo 集锦.mp4"
    video(clip, 5)
    before = clip.read_bytes()
    monkeypatch.setattr(lyric_asr, "ready", lambda: True)
    monkeypatch.setattr(lyric_asr, "recognize", lambda media, progress=None, **k: {"lrc": SUNG, "language": "en",
                                                                                     "lines": 2})
    result = lyric_video.add_to_video(clip, translate=False, ffmpeg=FFMPEG)
    out = Path(result["out"])
    assert out.name == "NiKo 集锦 歌词版.mp4" and out.stat().st_size > 0 and clip.read_bytes() == before
    assert result["source"] == "recognized" and result["lines"] == 2 and "lrc" not in result
    again = lyric_video.add_to_video(clip, translate=False, ffmpeg=FFMPEG)
    assert Path(again["out"]).name == "NiKo 集锦 歌词版 (2).mp4"          # never over a file


@needs_ffmpeg
@pytest.mark.parametrize("relative", [True, False])
def test_lyrics_keep_existing_partial_files_and_accept_relative_paths(tmp_path, monkeypatch, relative):
    monkeypatch.chdir(tmp_path)
    clip = Path("input.mp4") if relative else tmp_path / "input.mp4"
    video(clip, 1.5)
    other = tmp_path / "input 歌词版.part.mp4"
    other.write_bytes(b"previous work")
    monkeypatch.setattr(lyric_asr, "ready", lambda: True)
    monkeypatch.setattr(lyric_asr, "recognize", lambda *a, **kw: {"lrc": "[00:00.1]测试", "language": "zh"})
    result = lyric_video.add_to_video(clip, ffmpeg=FFMPEG)
    assert Path(result["out"]).stat().st_size > 0
    assert other.read_bytes() == b"previous work"


@needs_ffmpeg
def test_a_new_file_arriving_at_publication_is_never_overwritten(tmp_path, monkeypatch):
    from povforge import fsutil

    clip = tmp_path / "fixture.mp4"
    video(clip, 1.5)
    occupied = tmp_path / "fixture 歌词版.mp4"
    monkeypatch.setattr(lyric_asr, "ready", lambda: True)
    monkeypatch.setattr(lyric_asr, "recognize", lambda *a, **kw: {"lrc": "[00:00.1]测试", "language": "zh"})

    def race(operation):
        def publish(src, dest):
            if dest == occupied:
                occupied.write_bytes(b"other writer")
            return operation(src, dest)
        return publish

    # Another writer wins the destination after the name check, just before the OS operation.
    monkeypatch.setattr(Path, "replace", race(Path.replace))
    monkeypatch.setattr(fsutil, "publish_new", race(fsutil.publish_new))
    result = lyric_video.add_to_video(clip, ffmpeg=FFMPEG)
    assert occupied.read_bytes() == b"other writer"
    assert Path(result["out"]) == tmp_path / "fixture 歌词版 (2).mp4"
    assert Path(result["out"]).stat().st_size > 100
    assert not list(tmp_path.glob(".lyrics-*"))


@needs_ffmpeg
def test_library_only_sees_the_finished_lyrics_copy(tmp_path, monkeypatch):
    from povforge import recordings

    clip = tmp_path / "fixture.mp4"
    video(clip, 1.5)
    monkeypatch.setattr(lyric_asr, "ready", lambda: True)
    monkeypatch.setattr(lyric_asr, "recognize", lambda *a, **kw: {"lrc": "[00:00.1]测试", "language": "zh"})
    scans = []

    def visible():
        library = recordings.list_videos(tmp_path / "state", {"output": str(tmp_path)})
        return {Path(item["path"]).name for item in library["items"]}

    result = lyric_video.add_to_video(clip, ffmpeg=FFMPEG, progress=lambda *a: scans.append(visible()))
    assert scans and all(names == {clip.name} for names in scans)
    assert visible() == {clip.name, Path(result["out"]).name}


@needs_ffmpeg
def test_online_lyrics_are_moved_to_where_the_song_plays(tmp_path, monkeypatch):
    clip, song = tmp_path / "clip.mp4", tmp_path / "Simon & Garfunkel - The Sound of Silence.wav"
    video(clip, 6)
    tone_wav(song, 6)
    asked = {}

    def online(query, seconds=None):
        asked["query"] = query
        return SUNG
    monkeypatch.setattr(lyric_video, "find_online", online)
    monkeypatch.setattr(lyric_video, "align", lambda s, v, ffmpeg="ffmpeg": -0.4)
    monkeypatch.setattr(lyric_asr, "recognize", lambda *a, **k: pytest.fail("found online, no recognition"))
    result = lyric_video.add_to_video(clip, song=song, method="online", translate=False, ffmpeg=FFMPEG)
    assert asked["query"] == "Simon & Garfunkel - The Sound of Silence"
    assert result["source"] == "online" and result["song_starts_at_s"] == -0.4


def test_recognition_waits_for_the_download_unless_allowed(tmp_path):
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"x")
    with pytest.raises(lyric_asr.NotInstalled):
        lyric_video.add_to_video(clip, method="recognize")
    with pytest.raises(RuntimeError, match="song's file"):
        lyric_video.add_to_video(clip, method="online")
    with pytest.raises(RuntimeError, match="video"):
        lyric_video.add_to_video(tmp_path / "missing.mp4")


def wait(jobs, job):
    for _ in range(200):
        item = jobs.get(job, text=True)
        if item["state"] != "running":
            return item
        time.sleep(0.02)
    raise AssertionError("job did not finish")


def test_jobs_keep_the_lyrics_out_of_what_an_assistant_reads():
    jobs = lyric_video.Jobs()
    done = jobs.start("song", "a.flac", lambda progress: {"lrc": SUNG, "lines": 2})
    assert wait(jobs, done)["result"]["lrc"] == SUNG
    assert "lrc" not in jobs.snapshot()[0]["result"] and not jobs.busy()

    def missing(progress):
        raise lyric_asr.NotInstalled("download first")
    failed = jobs.start("video", "b.mp4", missing)
    item = wait(jobs, failed)
    assert item["state"] == "error" and item["needs_download"] and "download first" in item["error"]


def test_the_tool_starts_a_background_job_and_checks_its_arguments(tmp_path, monkeypatch):
    clip, song = tmp_path / "clip.mp4", tmp_path / "Turnin.flac"
    clip.write_bytes(b"x")
    song.write_bytes(b"x")
    app = SimpleNamespace(prefs={"music_library": [{"name": "Turnin'", "path": str(song)}]},
                          job=SimpleNamespace(busy=False, snapshot=lambda: {}))
    calls = []
    monkeypatch.setattr(lyric_video, "add_to_video", lambda *a, **k: calls.append((a, k)) or {"out": "x", "lines": 3})
    answer = service.call(app, "add_lyrics", {"video": str(clip), "song": "turnin"}, library=None)
    assert answer["started"] and answer["video"] == "clip.mp4" and "lyrics" not in answer
    wait(lyric_video.JOBS, answer["job"])
    assert calls[0][1]["song"] == song and calls[0][1]["install"] is True
    assert calls[0][1]["method"] == "recognize" and calls[0][1]["translate"] is False
    for args, words in (({"video": str(tmp_path / "nope.mp4")}, "list_videos"),
                        ({"video": str(clip), "method": "guess"}, "method"),
                        ({"video": str(clip), "method": "online"}, "song"),
                        ({"video": str(clip), "song": "Sandstorm"}, "Turnin'")):
        with pytest.raises(service.AgentError, match=words):
            service.call(app, "add_lyrics", args, library=None)
    app.job.busy = True                     # the recording keeps the PC to itself
    with pytest.raises(service.AgentError, match="recording"):
        service.call(app, "add_lyrics", {"video": str(clip)}, library=None)


def test_agent_jobs_contact_only_the_individually_requested_lyric_services(tmp_path, monkeypatch):
    from povforge.gui import lyric_tools

    clip, song = tmp_path / "clip.mp4", tmp_path / "Artist - Track.wav"
    clip.touch()
    song.touch()
    app = SimpleNamespace(prefs={}, job=SimpleNamespace(busy=False, snapshot=lambda: {}))
    calls = []
    text = "[00:01.00]A test line\n[00:02.00]"

    def request(endpoint, params):
        calls.append((endpoint, params))
        if endpoint == lyric_tools._SEARCH:
            return [{"syncedLyrics": text, "duration": 5}]
        return {"responseStatus": 200, "responseData": {"translatedText": "测试行"}}

    monkeypatch.setattr(lyric_tools, "_get", request)
    monkeypatch.setattr(lyric_asr, "ready", lambda: True)
    monkeypatch.setattr(lyric_asr, "recognize", lambda *a, **kw: {"lrc": text, "language": "en"})
    monkeypatch.setattr(lyric_video, "JOBS", lyric_video.Jobs())
    monkeypatch.setattr(lyric_video, "_render", lambda *a: (a[3], 1))
    monkeypatch.setattr(lyric_video, "probe_seconds", lambda *a: 5)
    monkeypatch.setattr(lyric_video, "align", lambda *a: 0.0)
    assert lyric_video.add_to_video(clip, song=song)["source"] == "recognized"
    assert not calls
    search = (lyric_tools._SEARCH, {"artist_name": "Artist", "track_name": "Track"})
    translate = (lyric_tools._TRANSLATE, {"langpair": "en|zh-CN", "q": "A test line"})
    for options, expected in [
        ({}, []), ({"method": "auto", "query": "do not send"}, []), ({"translate": True}, [translate]),
        ({"method": "online"}, [search]), ({"method": "online", "translate": True}, [search, translate]),
    ]:
        calls.clear()
        args = {"video": str(clip), "song": str(song), **options}
        task = service.call(app, "add_lyrics", args, library=None)
        result = wait(lyric_video.JOBS, task["job"])
        assert result["state"] == "done", result["error"]
        assert calls == expected


def test_one_video_at_a_time_and_names_are_never_shared(tmp_path):
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"x")
    key = lyric_video._claim(clip)
    try:
        with pytest.raises(RuntimeError, match="already"):
            lyric_video.add_to_video(clip)
    finally:
        lyric_video._ACTIVE.discard(key)
    part, target = tmp_path / "part", tmp_path / "clip 歌词版.mp4"
    part.write_bytes(b"first")
    first = lyric_video._publish(part, target)
    part.write_bytes(b"second")
    second = lyric_video._publish(part, target)
    assert first.name == "clip 歌词版.mp4" and second.name == "clip 歌词版 (2).mp4" and first.exists()
    assert first.read_bytes() == b"first" and second.read_bytes() == b"second"


def test_the_chat_asks_before_adding_lyrics(monkeypatch):
    assert "add_lyrics" in engine.CONFIRM and engine.CALLS["add_lyrics"] == "add_lyrics"
    app = SimpleNamespace(queue=SimpleNamespace(snapshot=lambda: {"items": []}))
    monkeypatch.setattr(lyric_asr, "ready", lambda: False)
    ask = engine._question(app, engine.Call("1", "add_lyrics", {"video": "C:\\V\\NiKo 集锦.mp4",
                                                                "song": "D:\\配乐\\Silence.flac"}))
    assert "NiKo 集锦.mp4" in ask["zh"] and "C:/V" in ask["zh"] and "Silence.flac" in ask["zh"]
    assert "557 MB" in ask["zh"] and "557 MB" in ask["en"] and "C:/V" in ask["en"]
    assert "不在线搜词" in ask["zh"] and "No lyrics go to a translation service" in ask["en"]
    online = engine._question(app, engine.Call("2", "add_lyrics", {"video": "clip.mp4", "method": "online",
                                                                  "query": "Artist - Song", "translate": True}))
    for question in online.values():
        assert "LRCLIB" in question and "Artist - Song" in question and "MyMemory" in question
        assert "MB" not in question
    translated = engine._question(app, engine.Call("3", "add_lyrics", {"video": "clip.mp4", "translate": True}))
    for question in translated.values():
        assert "LRCLIB" not in question and "MyMemory" in question and "557 MB" in question
    monkeypatch.setattr(lyric_asr, "ready", lambda: True)
    assert "MB" not in engine._question(app, engine.Call("1", "add_lyrics", {"video": "a.mp4"}))["zh"]
