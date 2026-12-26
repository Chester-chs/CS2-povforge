"""Offline checks for commentary selection, media transfer and cache publication."""
from io import BytesIO
import json
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace

import pytest
import requests

from povforge.commentary import inputs


BV = "BV1234567890"
LINK = f"https://www.bilibili.com/video/{BV}/"
DEMO = Path("furia-vs-falcons-m3-inferno.dem")
MERGED = b"".join(b"\0\0\0\x0c" + box + b"tiny" for box in (b"ftyp", b"moov", b"mdat"))


def test_bv_link_strips_share_data_and_honors_explicit_part():
    url = f" https://bilibili.com/video/{BV}?share_source=test&p=2#t=12 "
    assert inputs.normalize_source(url) == LINK + "?p=2"
    assert inputs.episode(inputs.normalize_source(url), DEMO) == LINK + "?p=2"
    assert inputs.episode(LINK, DEMO) == LINK + "?p=3"
    assert inputs.episode(LINK, Path("match.dem")) == LINK


@pytest.mark.parametrize("bad", [
    None, 42, "", "  ", "file:///video.mp4", "https://example.invalid/video/BV1234567890/",
    LINK.replace("https", "http"), LINK.replace(".com", ".com.example.invalid"),
    LINK.replace("www.", "user@www."), LINK.replace(".com", ".com:443"),
    LINK.replace(BV, "BV1234"), LINK + "extra", LINK + "\n", LINK + "?p=0",
    LINK + "?p=1&p=2", LINK + "?p=", LINK + "?p=-1", LINK + "?p=10000",
    LINK + "?p=1.5", LINK + "?x=" + "x" * 4096,
    r"\\server.invalid\share\vod.mp4", "//server.invalid/share/vod.mkv", "test.mp4:track.mp4",
    r"\/server.invalid/share/vod.mkv", LINK + "../", LINK + "?p=1%2F..",
])
def test_rejects_untrusted_sources_and_invalid_parts(bad):
    with pytest.raises(ValueError):
        inputs.normalize_source(bad)


def test_local_video_needs_no_network_or_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(inputs, "_formats", lambda *a: pytest.fail("local media must not invoke yt-dlp"))
    cache = tmp_path / "cache"
    for suffix in [".MP4", ".mkv", ".webm"]:
        video = tmp_path / ("决赛" + suffix)
        video.touch()
        assert inputs.resolve_video(str(video), DEMO, cache, "ffmpeg", print) == video.resolve()
    assert not cache.exists()
    (tmp_path / "playlist.m3u8").touch()
    (tmp_path / "folder.mp4").mkdir()
    for name in ["missing.mkv", "playlist.m3u8", "folder.mp4"]:
        with pytest.raises(ValueError):
            inputs.normalize_source(str(tmp_path / name))


@pytest.fixture
def broadcast(tmp_path, monkeypatch):
    """Tiny, deliberately uneven byte ranges and dummy subprocesses only."""
    work = SimpleNamespace(cache=tmp_path / "cache", logs=[], calls=[], commands=[], probes=[], single=False,
                           part=3, duration=15, fault="", data={"video": b"0123456789", "audio": b"abcde"})
    monkeypatch.setattr(inputs, "_CHUNK", 4)
    monkeypatch.setattr(inputs.tools, "ytdlp_exe", lambda: tmp_path / "missing.exe")
    monkeypatch.setattr(inputs.tools, "find_ytdlp", lambda: ["yt-dlp"])
    monkeypatch.setattr(inputs.shutil, "disk_usage", lambda _: SimpleNamespace(free=2**30))

    def run(args, **kwargs):
        assert kwargs["timeout"] and kwargs["stderr"] == subprocess.DEVNULL
        if args[0] == "ffprobe":
            work.probes.append(args)
            common = dict(duration=work.duration, nb_frames="30", nb_read_packets="30")
            video = dict(common, codec_name="h264", codec_type="video", width=1920, height=1080)
            audio = dict(common, codec_name="aac", codec_type="audio", sample_rate="48000", channels=2)
            info = {"format": {"duration": work.duration}, "streams": [video, audio]}
            if work.fault == "audio" or (work.fault == "old_audio" and Path(args[-1]).parent == work.cache):
                info["streams"].pop()
            if work.fault == "cover":
                video["disposition"] = {"attached_pic": 1}
            if work.fault == "packets":
                video["nb_read_packets"] = "27"
            if work.fault == "short_audio":
                audio["duration"] = 1
            if work.fault == "bad_codec":
                audio["sample_rate"] = "0"
            if work.fault == "nan":
                audio["duration"] = "NaN"
            return SimpleNamespace(stdout=json.dumps(info).encode())
        work.commands.append(args)
        if args[0] == "yt-dlp":
            part = work.part if "?p=" in args[-1] else 1
            info = {"id": BV if work.single else f"{BV}_p{part}", "duration": 15, "requested_formats": [
                {"url": f"https://test.bilivideo.com/{name}?private=dummy", codec: "test",
                 "http_headers": {"Cookie": "dummy", "Authorization": "dummy", "Referer": LINK}}
                for name, codec in (("video", "vcodec"), ("audio", "acodec"))]}
            if work.fault == "format":
                info["requested_formats"].pop()
            if work.fault == "wrong_bv":
                info["id"] = "BV9876543210_p3"
            if work.fault == "bad_audio_url":
                info["requested_formats"][1]["url"] = "https://example.invalid/audio?private=dummy"
            if work.fault == "timeout":
                raise subprocess.TimeoutExpired(args, 120, stderr=b"private=dummy")
            return SimpleNamespace(stdout=json.dumps(info).encode())
        assert args[0] == "ffmpeg"
        for i, arg in enumerate(args):
            if arg == "-i":
                assert args[i-len(inputs.media.LOCAL_INPUT):i] == list(inputs.media.LOCAL_INPUT)
                track = Path(args[i+1])
                assert track.read_bytes() == work.data[track.stem]
        Path(args[-1]).write_bytes(MERGED)
        if work.fault == "mux":
            raise subprocess.CalledProcessError(1, args)

    def send(self, request, **kwargs):
        assert kwargs["stream"] and kwargs["timeout"] == (10, 25) and not kwargs["proxies"]
        url, headers = request.url, request.headers
        name = url.split("?")[0].rsplit("/", 1)[-1]
        start, stop = map(int, headers["Range"].removeprefix("bytes=").split("-"))
        work.calls.append((name, start, headers))
        body = work.data[name]
        size = len(body)
        data = body[start:stop+1]
        response = requests.Response()
        response.status_code = 206
        response.request = request
        response.url = url
        response.headers["Content-Type"] = "video/mp4"
        if name == "audio" and start > 0:
            if work.fault == "truncated":
                data = b""
            if work.fault == "size":
                size += 1
            if work.fault == "redirect":
                response.status_code = 302
                response.headers["Location"] = "https://example.invalid/"
            if work.fault == "http":
                response.status_code = 200
            if work.fault == "html":
                response.headers["Content-Type"] = "text/html; charset=utf-8"
            if work.fault == "gzip":
                response.headers["Content-Encoding"] = "gzip"
            if work.fault == "length":
                response.headers["Content-Length"] = "500"
            if work.fault == "overlong":
                data += b"x"
            if work.fault == "connection":
                raise requests.ConnectionError(url)
        span = f"bytes {start}-{min(stop, len(body)-1)}/{size}"
        response.headers["Content-Range"] = "invalid" if work.fault == "range" else span
        response.raw = BytesIO(data)
        return response

    monkeypatch.setattr(inputs.subprocess, "run", run)
    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
    monkeypatch.setattr(requests.sessions, "get_netrc_auth", lambda *_: pytest.fail("must not use saved credentials"))
    work.resolve = lambda: inputs.resolve_video(LINK + "?p=3&share_source=test", DEMO,
                                                work.cache, "ffmpeg", work.logs.append)
    return work


def test_download_checks_both_tracks_before_reusing_cache(broadcast):
    b = broadcast
    video = b.resolve()
    assert video == b.cache / f"{BV}-p3.mp4"
    assert video.read_bytes() == MERGED
    assert b.resolve() == video
    assert list(b.cache.iterdir()) == [video]
    assert len(b.commands) == 2
    assert {"--ignore-config", "--no-playlist", "--no-cookies", "--no-cookies-from-browser",
            "--no-plugin-dirs", "--simulate"} <= set(b.commands[0])
    assert b.commands[0][-1] == LINK + "?p=3"
    assert len(b.probes) == 2 and all("-count_packets" in args for args in b.probes)
    assert all(set(inputs.media.LOCAL_INPUT) <= set(args) for args in b.probes)
    assert sorted((name, start) for name, start, *_ in b.calls) == [
        ("audio", 0), ("audio", 4), ("video", 0), ("video", 4), ("video", 8)]
    for _, _, headers in b.calls:
        assert "Cookie" not in headers and "Authorization" not in headers
        assert headers["Referer"] == LINK and headers["Accept-Encoding"] == "identity"
    assert sum("100%" in line for line in b.logs) == 2
    assert "private=" not in str(b.logs) and "share_source=" not in str(b.logs)


@pytest.mark.parametrize("fault", [
    "format", "part", "wrong_bv", "bad_audio_url", "timeout", "truncated", "redirect", "size", "mux",
    "duration", "audio", "cover", "packets", "short_audio", "bad_codec", "nan", "short_video",
    "http", "html", "gzip", "length", "overlong", "range", "connection",
])
def test_no_partial_cache_on_failure(broadcast, fault):
    b = broadcast
    b.fault = fault
    if fault == "part":
        b.part = 2
    if fault == "duration":
        b.duration = 0
    if fault == "short_video":
        b.duration = 5
    with pytest.raises(RuntimeError) as failure:
        b.resolve()
    assert not list(b.cache.iterdir())
    assert "private=" not in str(failure.value) + str(b.logs)
    if fault in {"format", "part", "wrong_bv", "bad_audio_url", "timeout"}:
        assert not b.calls
    if fault in {"connection", "truncated"}:
        assert sum((name, start) == ("audio", 4) for name, start, *_ in b.calls) == 3
    if fault == "redirect":
        assert sum((name, start) == ("audio", 4) for name, start, *_ in b.calls) == 1


@pytest.mark.parametrize("url", [
    "http://cdn.bilivideo.com/media", "https://cdn.bilivideo.com.example.invalid/media",
    "https://127.0.0.1/media", "https://user@cdn.bilivideo.cn/media", "https://cdn.bilivideo.cn:443/media",
    "https://example.invalid\\@cdn.bilivideo.com/media", "https://other.akamaized.net/media",
])
def test_unapproved_media_hosts_are_not_contacted(broadcast, tmp_path, url):
    with pytest.raises(ValueError):
        inputs._download({"url": url}, tmp_path / "video.mp4", broadcast.logs.append)
    assert not broadcast.calls


@pytest.mark.parametrize("single", [True, False])
def test_inferred_map_number_checks_if_original_bv_has_multiple_parts(broadcast, single):
    b = broadcast
    b.single = single
    target = inputs.resolve_video(LINK, DEMO, b.cache, "ffmpeg", b.logs.append)
    assert target == b.cache / f"{BV}-p{1 if single else 3}.mp4"
    assert [args[-1] for args in b.commands if args[0] == "yt-dlp"] == (
        [LINK] if single else [LINK, LINK + "?p=3"])
    assert list(b.cache.iterdir()) == [target]
    if single:
        with pytest.raises(RuntimeError):
            b.resolve()  # An explicit p=3 must not silently use the single video.


@pytest.mark.parametrize("damaged", [b"", b"bad", MERGED[:-1], MERGED])
def test_bad_cache_rebuilt_only_after_validation(broadcast, damaged):
    b = broadcast
    b.cache.mkdir()
    target = b.cache / f"{BV}-p3.mp4"
    target.write_bytes(damaged)
    b.fault = "old_audio"  # structurally complete MP4 but ffprobe cannot see a usable audio stream
    assert b.resolve() == target
    assert b.calls and target.read_bytes() == MERGED
    assert list(b.cache.iterdir()) == [target]
    assert any("Incomplete" in message for message in b.logs)


def test_unsuccessful_replacement_preserves_old_file(broadcast):
    b = broadcast
    b.cache.mkdir()
    target = b.cache / f"{BV}-p3.mp4"
    target.write_bytes(b"bad")
    b.fault = "mux"
    with pytest.raises(RuntimeError):
        b.resolve()
    assert target.read_bytes() == b"bad"
    assert list(b.cache.iterdir()) == [target]


@pytest.mark.parametrize("link", ["parent", "target", "dangling"])
def test_cache_must_not_follow_links(broadcast, tmp_path, link):
    b = broadcast
    outside = tmp_path / "outside"
    outside.mkdir()
    try:
        if link == "parent":
            b.cache.symlink_to(outside, target_is_directory=True)
            b.cache = b.cache / "untrusted"
        else:
            b.cache.mkdir()
            destination = outside / "other.mp4"
            if link == "target":
                destination.write_bytes(MERGED)
            (b.cache / f"{BV}-p3.mp4").symlink_to(destination)
    except OSError as exc:
        pytest.skip(f"symlinks unavailable: {exc.strerror}")
    with pytest.raises(RuntimeError):
        b.resolve()
    assert not b.commands and not b.probes and not b.calls
    assert not (outside / "untrusted").exists()
    if link == "target":
        assert destination.read_bytes() == MERGED


@pytest.mark.parametrize("kind", ["traversal", "directory", "junction"])
def test_unsafe_cache_fails_before_network_or_probe(broadcast, monkeypatch, kind):
    b = broadcast
    b.cache.mkdir()
    if kind == "traversal":
        b.cache = b.cache / ".." / "outside"
    elif kind == "directory":
        (b.cache / f"{BV}-p3.mp4").mkdir()
    else:
        original = Path.lstat

        def lstat(path):
            info = original(path)
            if path == b.cache:
                return SimpleNamespace(st_mode=info.st_mode, st_file_attributes=inputs.stat.FILE_ATTRIBUTE_REPARSE_POINT)
            return info

        monkeypatch.setattr(Path, "lstat", lstat)
    with pytest.raises(RuntimeError):
        b.resolve()
    assert not b.commands and not b.probes and not b.calls


@pytest.mark.parametrize("limit", ["disk", "size", "time"])
def test_transfer_limits(broadcast, monkeypatch, limit):
    b = broadcast
    if limit == "disk":
        # The merged file and both source streams need space simultaneously.
        monkeypatch.setattr(inputs.shutil, "disk_usage", lambda _: SimpleNamespace(free=inputs._RESERVE + 19))
    if limit == "size":
        monkeypatch.setattr(inputs, "_LIMIT", 14)
    if limit == "time":
        monkeypatch.setattr(inputs, "_TIMEOUT", 0)
    with pytest.raises(RuntimeError):
        b.resolve()
    assert not list(b.cache.iterdir())
    assert all(args[0] == "yt-dlp" for args in b.commands)


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs FFmpeg and ffprobe")
def test_real_faststart_mp4_and_truncated_final_packet(tmp_path):
    target = tmp_path / "test.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=size=160x90:rate=24",
                    "-f", "lavfi", "-i", "anullsrc=r=48000", "-t", "2", "-c:v", "mpeg4", "-c:a", "aac",
                    "-movflags", "+faststart", str(target)], timeout=30, check=True)
    assert inputs._valid_video(target, "ffmpeg", 2)
    assert not inputs._valid_video(target, "ffmpeg", 5)
    target.write_bytes(target.read_bytes()[:-1])
    assert not inputs._valid_video(target, "ffmpeg")
