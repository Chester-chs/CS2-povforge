"""Lyrics for a finished video, and the lyric jobs the app and its AI assistant follow.

add_to_video() puts timed lyrics on a copy of a finished video ("<name> 歌词版.mp4" beside it,
never over a file). Where the lyrics come from:

- online (LRCLIB, as the lyrics sheet does) when the song's file is given: the song is found in
  the video's sound by cross-correlating their loudness changes, so a song that starts part-way
  in, or skips its intro, still lines up;
- otherwise, or when nothing fits, the singing in the video itself is recognised on this PC
  (lyric_asr, whisper.cpp): its times are the video's own.

English lines get Chinese below them through the same translation as the lyrics sheet; lines it
can't translate stay English only. JOBS runs this and song recognition in the background: the
page and the assistant read their progress, and results meant for a model never hold the text.
"""

from __future__ import annotations

import itertools
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

from . import fsutil, lyric_asr, lyrics, tools
from .compose import free_name
from .media import LOCAL_INPUT, probe

VIDEO_EXT = (".mp4", ".mov", ".mkv", ".webm", ".m4v")
AUDIO_EXT = (".mp3", ".m4a", ".aac", ".wav", ".flac", ".ogg", ".opus")
METHODS = ("auto", "online", "recognize")
ENVELOPE_HZ = 50
MATCH_SCORE = 8.0       # the correlation peak, in standard deviations, that proves where the song is
DURATION_SLACK = 5.0    # seconds an online lyric's song may differ from the file's length


# --- which song --------------------------------------------------------------------------

_BRACKETS = re.compile(r"【[^】]*】|「[^」]*」|\[[^\]]*\]|\([^)]*\)|（[^）]*）")


def guess_query(name: str) -> str:
    """"Artist - Title" for LRCLIB from a file name such as
    '百万级装备听《The Sound of Silence》- Simon & Garfunkel【Hi-Res】'."""
    stem = Path(name).stem if Path(name).suffix.lower() in VIDEO_EXT + AUDIO_EXT else name
    titled = re.search(r"《([^》]+)》", stem)
    rest = _BRACKETS.sub(" ", re.sub(r"《[^》]*》", " ", stem) if titled else stem)
    parts = [p.strip(" -_·") for p in re.split(r"\s+-\s+|\s*-\s*(?=[A-Za-z])|\s*–\s*", rest) if p.strip(" -_·")]
    if titled:
        artist = next((p for p in reversed(parts) if re.search(r"[A-Za-z]", p)), "")
        return f"{artist} - {titled.group(1).strip()}" if artist else titled.group(1).strip()
    return " - ".join(parts[:2]) if len(parts) >= 2 else " ".join(" ".join(parts).split())


def find_online(query: str, seconds: float | None = None) -> str | None:
    """Timed lyrics from LRCLIB: the one whose song length is nearest to ``seconds``."""
    from .gui.lyric_tools import search
    if not query.strip():
        return None
    try:
        results = search(query[:200])["results"]
    except ValueError:
        return None
    if seconds:
        results = [r for r in results if abs(r["seconds"] - seconds) <= DURATION_SLACK]
        results.sort(key=lambda r: abs(r["seconds"] - seconds))
    return results[0]["text"] if results else None


# --- where the song plays in the video ------------------------------------------------------

def _ffmpeg(ffmpeg: str) -> str:
    return tools.find_ffmpeg(ffmpeg) or ffmpeg


def _flags(low: bool = False) -> int:
    """No console window; ``low`` also runs below normal priority, so a recording in CS2 or the
    user's game keeps the CPU it needs."""
    if sys.platform != "win32":
        return 0
    return subprocess.CREATE_NO_WINDOW | (subprocess.BELOW_NORMAL_PRIORITY_CLASS if low else 0)


def _envelope(path: Path, ffmpeg: str) -> np.ndarray:
    """How the loudness rises, ENVELOPE_HZ times a second, normalised."""
    rate = 8000
    try:
        pcm = subprocess.run([_ffmpeg(ffmpeg), "-nostdin", "-v", "error", *LOCAL_INPUT, "-i", str(path),
                              "-vn", "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"],
                             capture_output=True, check=True, timeout=600, creationflags=_flags()).stdout
    except subprocess.SubprocessError:
        return np.zeros(0, np.float32)
    x = np.frombuffer(pcm, "<i2").astype(np.float32)
    step = rate // ENVELOPE_HZ
    n = len(x) // step
    if n < ENVELOPE_HZ * 5:
        return np.zeros(0, np.float32)
    rms = np.sqrt((x[: n * step].reshape(n, step) ** 2).mean(1) + 1.0)
    rise = np.clip(np.diff(np.log(rms), prepend=np.log(rms[0])), 0, None)
    return (rise - rise.mean()) / (rise.std() + 1e-9)


def align(song: Path, video: Path, ffmpeg: str = "ffmpeg") -> float | None:
    """The video time at which the song's time 0 plays (negative when its start is cut off),
    or None when the song can't be found in the video's sound."""
    s, v = _envelope(song, ffmpeg), _envelope(video, ffmpeg)
    if not len(s) or not len(v):
        return None
    n = 1 << int(np.ceil(np.log2(len(s) + len(v))))
    corr = np.fft.irfft(np.fft.rfft(v, n) * np.conj(np.fft.rfft(s, n)), n)
    lags = np.concatenate([np.arange(0, len(v)), np.arange(-len(s) + 1, 0)])
    corr = np.concatenate([corr[: len(v)], corr[n - len(s) + 1:]])
    best = int(np.argmax(corr))
    score = (corr[best] - corr.mean()) / (corr.std() + 1e-9)
    return lags[best] / ENVELOPE_HZ if score >= MATCH_SCORE else None


# --- making the copy ---------------------------------------------------------------------------

def _translate(text: str, progress) -> tuple[str, int]:
    """Chinese for the English lines, as far as the translation service allows: (text, missing)."""
    from .gui.lyric_tools import prepare
    result = prepare(text)
    for _ in range(result["missing"] // 4 + 3):
        if not result["missing"]:
            break
        if progress:
            progress("Translating the lyrics", -1)
        result = prepare(result["text"], translate=True)
        if result["error"]:
            break
    return result["text"], result["missing"]


def _audio_codec(path: Path, ffmpeg: str) -> str:
    from .media import ffprobe_for
    try:
        out = subprocess.run([ffprobe_for(_ffmpeg(ffmpeg)), "-v", "error", *LOCAL_INPUT, "-select_streams", "a:0",
                              "-show_entries", "stream=codec_name", "-of", "csv=p=0", str(path.absolute())],
                             capture_output=True, text=True, timeout=60, creationflags=_flags())
        return out.stdout.strip().lower()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _render(video: Path, text: str, origin: float, out: Path, ffmpeg: str, progress) -> tuple[Path, int]:
    video, out = video.absolute(), out.absolute()
    ffmpeg = _ffmpeg(ffmpeg)
    if Path(ffmpeg).is_file():
        ffmpeg = str(Path(ffmpeg).absolute())
    info = probe(video, ffmpeg, local_only=True)
    lines = lyrics.timeline(text, start=0, end=info.duration, offset=-origin, complete=False)
    if not lines:
        raise RuntimeError("None of the lyrics fall inside the video. 歌词的时间都不在视频范围内。")
    # MP4 takes AAC and MP3 as they are; other sound (Vorbis, Opus in a WebM ...) is encoded.
    sound = ["-c:a", "copy"] if _audio_codec(video, ffmpeg) in ("aac", "mp3", "") else ["-c:a", "aac", "-b:a", "192k"]
    # Keep the stage on the destination volume and out of the user's file names.
    # The FFmpeg working directory changes so every input and output must be absolute.
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".lyrics-") as temp:
        lyrics.ass_filter(lines, Path(temp), (info.width, info.height))
        part = Path(temp) / "render.mp4"
        log = Path(temp) / "ffmpeg.log"
        # FFmpeg runs in the subtitle's folder and finds it by its plain name: no drive letter or
        # non-ASCII path inside the filter. Its errors go to a file, so a full pipe can't stall it.
        with log.open("w", encoding="utf-8", errors="replace") as errors:
            proc = subprocess.Popen([ffmpeg, "-v", "error", "-n", *LOCAL_INPUT, "-i", str(video), "-vf",
                                     "ass=filename=lyrics.ass", "-map", "0:V:0", "-map", "0:a?", "-c:v", "libx264",
                                     "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p", *sound,
                                     "-movflags", "+faststart", "-progress", "pipe:1", "-nostats", str(part)],
                                    cwd=temp, stdout=subprocess.PIPE, stderr=errors, stdin=subprocess.DEVNULL,
                                    text=True, encoding="utf-8", errors="replace", creationflags=_flags(low=True))
            watchdog = threading.Timer(max(600.0, info.duration * 30), proc.kill)
            watchdog.daemon = True
            watchdog.start()
            try:
                for row in proc.stdout:
                    if row.startswith("out_time_us=") and progress and info.duration:
                        try:
                            progress("Putting the lyrics on the video", min(1.0, int(row[12:]) / 1e6 / info.duration))
                        except ValueError:
                            pass
                proc.wait()
            finally:
                watchdog.cancel()
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
        if proc.returncode != 0 or not part.is_file() or not part.stat().st_size:
            error = log.read_text(encoding="utf-8", errors="replace").strip()
            tail = error.splitlines()[-1] if error else proc.returncode
            raise RuntimeError(f"The video with lyrics could not be made: {tail}. 生成带歌词的视频失败。")
        saved = _publish(part, out)
    return saved, len({(line.cue.ms, line.cue.original) for line in lines})


_ACTIVE: set[str] = set()       # videos being given lyrics now
_ACTIVE_LOCK = threading.Lock()


def _claim(video: Path) -> str:
    key = str(video.resolve()).casefold()
    with _ACTIVE_LOCK:
        if key in _ACTIVE:
            raise RuntimeError(f"Lyrics are already being added to {video.name}. 这个视频正在加歌词，请等它完成。")
        _ACTIVE.add(key)
    return key


def _publish(part: Path, target: Path) -> Path:
    """Publish only a completed video. Retry a naming collision without encoding again."""
    for _ in range(1000):
        out = free_name(target.parent, target.stem)
        try:
            fsutil.publish_new(part, out)
            return out
        except FileExistsError:
            continue
    raise RuntimeError("No free file name for the video with lyrics. 找不到可用的文件名。")


def add_to_video(video: Path, *, song: Path | None = None, query: str = "", method: str = "recognize",
                 translate: bool = False, progress=None, ffmpeg: str = "ffmpeg", install: bool = False) -> dict:
    """Make "<video> 歌词版.mp4" beside the video. The answer says what was done, without the lyrics."""
    video = Path(video)
    if not video.is_file() or video.suffix.lower() not in VIDEO_EXT:
        raise RuntimeError("Choose a finished video (.mp4, .mov, .mkv, .webm). 请选择一个视频文件。")
    if song is not None and (not Path(song).is_file() or Path(song).suffix.lower() not in AUDIO_EXT + VIDEO_EXT):
        raise RuntimeError("The song file was not found. 找不到歌曲文件。")
    if method not in METHODS:
        raise ValueError(f"method must be one of {METHODS}")
    key = _claim(video)
    try:
        return _add(video, song, query, method, translate, progress, ffmpeg, install)
    finally:
        with _ACTIVE_LOCK:
            _ACTIVE.discard(key)


def _add(video, song, query, method, translate, progress, ffmpeg, install) -> dict:
    text, origin, source, language = None, 0.0, "", ""
    if method in ("auto", "online"):
        if song is None:
            if method == "online":
                raise RuntimeError("Online lyrics need the song's file, to find where it plays in the video. "
                                   "在线歌词需要提供歌曲文件，用来对齐时间。")
        else:
            if progress:
                progress("Looking for the lyrics online", -1)
            found = find_online(query or guess_query(Path(song).name), probe_seconds(song, ffmpeg))
            at = align(Path(song), video, ffmpeg) if found else None
            if found and at is not None:
                text, origin, source = found, at, "online"
            elif method == "online":
                raise RuntimeError("No matching timed lyrics were found online, or the song wasn't found in the "
                                   "video. 网上没有找到对得上的歌词。")
    if text is None:
        if not lyric_asr.ready():
            if not install:
                raise lyric_asr.NotInstalled(
                    f"Recognising lyrics needs a one-time download of about {lyric_asr.DOWNLOAD_MB} MB. "
                    f"识别歌词需要先下载约 {lyric_asr.DOWNLOAD_MB} MB 的组件（只下载一次）。")
            lyric_asr.install(progress)
        heard = lyric_asr.recognize(video, progress, ffmpeg=ffmpeg)
        text, source, language = heard["lrc"], "recognized", heard["language"]
    missing = None
    if translate:
        text, missing = _translate(text, progress)
    target = video.with_name(f"{video.stem} 歌词版.mp4")
    out, count = _render(video, text, origin, target, ffmpeg, progress)
    cues = lyrics.parse(text, require_complete=False)
    return {"out": str(out), "lines": count, "source": source, "language": language,
            "song_starts_at_s": round(origin, 2), "translated": sum(bool(c.translation) for c in cues),
            "untranslated": sum(c.missing for c in cues) if missing is not None else None}


def probe_seconds(path: Path, ffmpeg: str = "ffmpeg") -> float | None:
    from .media import ffprobe_for
    try:
        out = subprocess.run([ffprobe_for(_ffmpeg(ffmpeg)), "-v", "error", *LOCAL_INPUT, "-show_entries", "format=duration",
                              "-of", "csv=p=0", str(Path(path).absolute())],
                             capture_output=True, text=True, creationflags=_flags(), timeout=60)
        return float(out.stdout.strip())
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def recognize_song(path: Path, *, progress=None, ffmpeg: str = "ffmpeg", install: bool = False) -> dict:
    """Timed lyrics of a song file, on the song's clock, for the lyrics sheet to check and apply."""
    if not lyric_asr.ready():
        if not install:
            raise lyric_asr.NotInstalled(
                f"Recognising lyrics needs a one-time download of about {lyric_asr.DOWNLOAD_MB} MB. "
                f"识别歌词需要先下载约 {lyric_asr.DOWNLOAD_MB} MB 的组件（只下载一次）。")
        lyric_asr.install(progress)
    return lyric_asr.recognize(Path(path), progress, ffmpeg=ffmpeg)


# --- background jobs -------------------------------------------------------------------------

class Jobs:
    """Lyric work in the background, newest first. A song job's result holds its LRC for the page;
    snapshot() leaves it out unless asked, so what an assistant reads never has the lyrics."""
    KEEP = 20

    def __init__(self):
        self._lock = threading.Lock()
        self._items: dict[int, dict] = {}
        self._ids = itertools.count(1)

    def start(self, kind: str, name: str, work) -> int:
        with self._lock:
            job = next(self._ids)
            self._items[job] = {"id": job, "kind": kind, "name": name[:160], "state": "running", "stage": "",
                                "fraction": -1.0, "result": None, "error": "", "started": time.time()}
            for old in sorted(self._items)[:-self.KEEP]:
                if self._items[old]["state"] != "running":
                    del self._items[old]

        def progress(stage, fraction):
            with self._lock:
                self._items[job].update(stage=str(stage)[:120], fraction=float(fraction))

        def run():
            try:
                result = work(progress)
                with self._lock:
                    self._items[job].update(state="done", result=result, fraction=1.0, stage="")
            except Exception as e:         # said to the user as it is
                with self._lock:
                    self._items[job].update(state="error", error=str(e) or type(e).__name__, stage="",
                                            needs_download=isinstance(e, lyric_asr.NotInstalled))

        threading.Thread(target=run, daemon=True).start()
        return job

    def get(self, job: int, *, text: bool = False) -> dict | None:
        with self._lock:
            item = self._items.get(job)
            return self._public(item, text) if item else None

    def snapshot(self, limit: int = 10, *, text: bool = False) -> list[dict]:
        with self._lock:
            return [self._public(self._items[i], text) for i in sorted(self._items, reverse=True)[:limit]]

    def busy(self) -> bool:
        with self._lock:
            return any(i["state"] == "running" for i in self._items.values())

    @staticmethod
    def _public(item: dict, text: bool) -> dict:
        out = dict(item)
        if isinstance(out.get("result"), dict) and not text:
            out["result"] = {k: v for k, v in out["result"].items() if k != "lrc"}
        return out


JOBS = Jobs()
