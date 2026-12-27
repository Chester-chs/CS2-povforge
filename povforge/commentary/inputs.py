"""Only local movies and public Bilibili BV pages are commentary sources."""
from __future__ import annotations

import json
import math
import re
import shutil
import stat
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .. import media, tools


SUFFIXES = {".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v"}
_BV = re.compile(r"/video/(BV[A-Za-z0-9]{10})/?")
_CHUNK = 4 * 1024 * 1024
_LIMIT = 24 * 1024**3
_RESERVE = 512 * 1024**2
_TIMEOUT = 2 * 60 * 60
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def normalize_source(value: str) -> str:
    """Strip share identifiers before logging, queueing or resolving a URL."""
    if not isinstance(value, str) or len(value) > 4096 or not value.strip() or any(ord(c) < 32 for c in value):
        raise ValueError("请选择解说录像或填写 B 站视频链接。")
    value = value.strip()
    if "://" in value:
        url = urlsplit(value)
        match = _BV.fullmatch(url.path)
        if url.scheme != "https" or url.netloc.lower() not in {"www.bilibili.com", "bilibili.com"} or not match:
            raise ValueError("只支持公开的 B 站 BV 视频链接。 Expected a public Bilibili BV link.")
        parts = parse_qs(url.query, keep_blank_values=True, max_num_fields=100).get("p", [])
        if parts and (len(parts) != 1 or not re.fullmatch(r"[1-9][0-9]{0,3}", parts[0])):
            raise ValueError("B 站分集编号无效。 Invalid episode number.")
        return f"https://www.bilibili.com/video/{match[1]}/" + (f"?p={parts[0]}" if parts else "")
    if value.replace("\\", "/").startswith("//") or ":" in value[2:]:
        raise ValueError("请选择本机的解说录像。")
    path = Path(value).resolve()
    if str(path).startswith(("\\\\", "//")) or path.suffix.lower() not in SUFFIXES or not path.is_file():
        raise ValueError("找不到本地解说录像。 Select a local broadcast video.")
    return str(path)


def episode(source: str, demo: Path) -> str:
    from ..gui.demos import _map_in_series

    if not source.startswith("https://") or "?" in source:
        return source
    number = _map_in_series(demo.name, packed=True)[1]
    return f"{source}?p={number}" if number else source


def _formats(link: str) -> dict:
    # No user-supplied extractor flags, cookies, playlists or saved yt-dlp configuration.
    try:
        exe = [str(tools.ytdlp_exe())] if tools.ytdlp_exe().is_file() else tools.find_ytdlp()
        args = [*exe, "--ignore-config", "--no-plugin-dirs", "--no-cache-dir", "--no-cookies",
                "--no-cookies-from-browser", "--no-playlist", "--no-warnings", "--socket-timeout", "20",
                "--simulate", "--print", "%(.{id,duration,requested_formats})j",
                "-f", "bv[height<=1080][vcodec^=hev]+ba/bv[height<=1080]+ba", link]
        result = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                check=True, timeout=120, creationflags=_NO_WINDOW)
        info = json.loads(result.stdout)
        url = urlsplit(link)
        bv = _BV.fullmatch(url.path)[1]
        part = parse_qs(url.query).get("p", ["1"])[0]
        if info["id"] != f"{bv}_p{part}" and not (part == "1" and info["id"] == bv):
            raise ValueError
        formats = info["requested_formats"]
        if not isinstance(formats, list) or len(formats) != 2:
            raise ValueError
        for track, codec in zip(formats, ("vcodec", "acodec")):
            if not isinstance(track, dict) or not track.get(codec) or track[codec] == "none" or track.get("fragments"):
                raise ValueError
            _check_url(track["url"])
        if info.get("duration") is not None and not 0 < float(info["duration"]) < math.inf:
            raise ValueError
        return info
    except (subprocess.SubprocessError, ValueError, KeyError, TypeError, OverflowError, OSError):
        raise RuntimeError("无法读取该 B 站分集的公开音视频。请核对分集或选择本地录像。") from None


def _check_url(url: str) -> None:
    if not isinstance(url, str) or len(url) > 16384 or any(c <= " " or c == "\\" for c in url):
        raise ValueError("不支持此视频分发地址。")
    addr = urlsplit(url)
    host = addr.hostname
    if (addr.scheme != "https" or not host or addr.netloc != host or addr.fragment or
            not re.fullmatch(r"(?:[a-z0-9-]+\.)+bilivideo\.(?:com|cn)|upos-[a-z0-9-]+\.akamaized\.net", host)):
        raise ValueError("不支持此视频分发地址。")


def _reject_redirect(response, **kwargs):
    # Even with allow_redirects=False, requests may read a redirect body to prepare Response.next.
    if 300 <= response.status_code < 400:
        response.close()
        raise RuntimeError("B 站录像地址发生跳转，请重试或选择本地录像。")


def _download(track: dict, path: Path, log, *, previous: int = 0) -> int:
    """Read bounded HTTP byte ranges. Never persist or print the signed media URL."""
    import requests

    url = track["url"]
    _check_url(url)
    headers = {k: v for k, v in track.get("http_headers", {}).items()
               if k.lower() in {"referer", "user-agent", "accept", "accept-language"}}
    headers["Accept-Encoding"] = "identity"
    deadline = time.monotonic() + _TIMEOUT

    def check_time():
        if time.monotonic() >= deadline:
            raise RuntimeError("下载 B 站录像超时，请检查网络或选择本地录像。")

    def get(start, stop, expected=None):
        for _ in range(3):
            check_time()
            try:
                with requests.Session() as session:
                    session.trust_env = False  # No implicit .netrc credentials or proxy authentication.
                    response = session.get(url, headers={**headers, "Range": f"bytes={start}-{stop}"},
                                           stream=True, timeout=(10, 25), allow_redirects=False,
                                           hooks={"response": _reject_redirect})
                with response:
                    h = response.headers
                    match = re.fullmatch(r"bytes ([0-9]{1,12})-([0-9]{1,12})/([0-9]{1,12})",
                                         h.get("Content-Range", ""))
                    if response.status_code != 206 or not match:
                        continue
                    a, b, size = map(int, match.groups())
                    length = b - a + 1
                    mime = h.get("Content-Type", "").split(";")[0].strip().lower()
                    if size + previous > _LIMIT:
                        raise RuntimeError("B 站录像过大，请选择本地录像。")
                    if (not 0 < length <= _CHUNK or (expected is not None and size != expected)
                            or a != start or b != min(size - 1, stop)
                            or h.get("Content-Length", str(length)) != str(length)
                            or h.get("Content-Encoding", "identity").lower() != "identity"
                            or mime not in {"", "application/octet-stream", "binary/octet-stream",
                                            "video/mp4", "audio/mp4", "audio/x-m4a", "video/iso.segment"}):
                        raise RuntimeError("B 站录像分段数据异常，请重试或选择本地录像。")
                    data = bytearray()
                    for chunk in response.iter_content(64 * 1024):
                        check_time()
                        if len(data) + len(chunk) > length:
                            raise RuntimeError("B 站录像分段长度异常。")
                        data.extend(chunk)
                    if len(data) == length:
                        return size, data
            except (requests.RequestException, OSError):
                continue
        raise RuntimeError("读取 B 站录像失败，请稍后重试或改用本地录像。")

    size, first = get(0, _CHUNK - 1)
    if shutil.disk_usage(path.parent).free < previous + size * 2 + _RESERVE:
        raise RuntimeError("缓存解说录像的磁盘空间不足。 Not enough space to cache this broadcast.")
    log(f"Downloading broadcast {path.stem} ({size / 2**20:.1f} MiB) ...")
    with path.open("xb") as stream, ThreadPoolExecutor(max_workers=3) as pool:
        stream.write(first)
        # A bounded batch also bounds memory if one request stalls.
        for pos in range(_CHUNK, size, 3 * _CHUNK):
            tasks = [pool.submit(get, start, min(start + _CHUNK, size) - 1, size)
                     for start in range(pos, min(pos + 3 * _CHUNK, size), _CHUNK)]
            for task in tasks:
                stream.write(task.result()[1])
            if stream.tell() < size and (pos // _CHUNK) % 24 == 1:
                log(f"Broadcast {path.stem}: {stream.tell() * 100 // size}%")
        if stream.tell() != size:
            raise RuntimeError("B 站录像下载不完整。")
    log(f"Broadcast {path.stem}: 100%")
    return size


def _check_cache_path(path: Path, *, existing: bool = False, directory: bool = False) -> None:
    """Reject links and Windows junctions throughout a cache path. Reads must not create directories."""
    unsafe = "解说缓存路径不安全，请使用普通本地文件夹。"
    if str(path).replace("\\", "/").startswith("//") or ".." in path.parts or ":" in str(path)[2:]:
        raise RuntimeError(unsafe)
    path = path.absolute()
    for item in (*reversed(path.parents), path):
        try:
            info = item.lstat()
        except FileNotFoundError:
            if existing:
                raise
            if item == path:
                return
            item.mkdir(exist_ok=True)
            info = item.lstat()
        expected = stat.S_ISREG if item == path and not directory else stat.S_ISDIR
        if not expected(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise RuntimeError(unsafe)


def _complete_mp4(path: Path) -> bool:
    # A fast-start MP4 may still report its original duration after its last packet is cut short.
    size = path.stat().st_size
    if not 0 < size <= _LIMIT + _RESERVE:
        return False
    with path.open("rb") as stream:
        boxes = set()
        for _ in range(128):  # Only the top-level boxes of our own FFmpeg mux.
            start = stream.tell()
            if start == size:
                return {b"ftyp", b"moov", b"mdat"} <= boxes
            header = stream.read(8)
            length = int.from_bytes(header[:4], "big")
            if length == 1:
                length = int.from_bytes(stream.read(8), "big")
            if length < 8 or start + length > size:
                return False
            boxes.add(header[4:])
            stream.seek(start + length)
    return False


def _valid_video(path: Path, ffmpeg: str, expected=None) -> bool:
    """Check MP4 boundaries and actual packet counts, without decoding a whole game."""
    if not _complete_mp4(path):
        return False
    cmd = [media.ffprobe_for(ffmpeg), "-v", "error", *media.LOCAL_INPUT, "-f", "mov", "-count_packets",
           "-show_entries", "stream=codec_type,codec_name,width,height,channels,sample_rate,duration,nb_frames,"
           "nb_read_packets:stream_disposition=attached_pic:format=duration", "-of", "json", str(path)]
    try:
        result = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                check=True, timeout=600, creationflags=_NO_WINDOW)
        info = json.loads(result.stdout)
        video, audio = info["streams"]
        duration = float(info["format"]["duration"])
        if (not 0 < duration < math.inf or video["codec_type"] != "video" or audio["codec_type"] != "audio"
                or video.get("disposition", {}).get("attached_pic") or min(video["width"], video["height"]) < 2
                or min(audio["channels"], int(audio["sample_rate"])) < 1):
            return False
        for track in (video, audio):
            if (not track.get("codec_name") or not 0 < int(track["nb_frames"]) == int(track["nb_read_packets"])
                    or not abs(float(track["duration"]) - duration) <= min(2, 0.1 * duration)):
                return False
        return expected is None or abs(duration - float(expected)) <= min(2, 0.1 * duration)
    except (subprocess.CalledProcessError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return False


def _cached(target: Path, ffmpeg: str, log) -> bool:
    _check_cache_path(target)
    if not target.exists():
        return False
    log(f"Checking cached broadcast {target.stem} ...")
    if _valid_video(target, ffmpeg):
        return True
    log("解说缓存不完整，将重新获取。 Incomplete broadcast cache. Downloading again.")
    return False


def resolve_video(value: str, demo: Path, cache: Path, ffmpeg: str, log) -> Path:
    source = normalize_source(value)
    if not source.startswith("https://"):
        return Path(source)
    link = episode(source, demo)
    url = urlsplit(link)
    part = parse_qs(url.query).get("p", ["1"])[0]
    bv = _BV.fullmatch(url.path)[1]
    target = cache / f"{bv}-p{part}.mp4"
    try:
        if _cached(target, ffmpeg, log):
            return target
        log(f"Reading Bilibili broadcast {bv} ...")
        # yt-dlp can echo an arbitrary ?p= on single videos. Check the original page
        # before applying a number inferred only from the demo filename.
        if source != link and part != "1":
            info = _formats(source)
            if info["id"] == bv:
                target = cache / f"{bv}-p1.mp4"
                log("该视频只有一集，使用 P1。 Single broadcast, using P1.")
                if _cached(target, ffmpeg, log):
                    return target
            else:
                info = _formats(link)
        else:
            info = _formats(link)
        video, audio = info["requested_formats"]
        _check_cache_path(target)
        with tempfile.TemporaryDirectory(dir=cache) as temp:
            root = Path(temp)
            size = _download(video, root / "video.mp4", log)
            _download(audio, root / "audio.m4a", log, previous=size)
            output = root / "broadcast.mp4"
            log(f"Merging and checking broadcast {target.stem} ...")
            subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-xerror", "-n",
                            *media.LOCAL_INPUT, "-i", str(root / "video.mp4"),
                            *media.LOCAL_INPUT, "-i", str(root / "audio.m4a"), "-map", "0:V:0", "-map", "1:a:0",
                            "-c", "copy", str(output)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           check=True, timeout=600, creationflags=_NO_WINDOW)
            _check_cache_path(output)
            if not _valid_video(output, ffmpeg, info.get("duration")):
                raise RuntimeError("B 站解说录像的音视频轨道或时长不完整，请重试或选择本地录像。")
            _check_cache_path(target)
            output.replace(target)
    except (OSError, subprocess.SubprocessError, KeyError, ValueError, TypeError, AttributeError):
        raise RuntimeError("无法缓存此分集，请检查磁盘空间、FFmpeg 或选择本地录像。") from None
    return target
