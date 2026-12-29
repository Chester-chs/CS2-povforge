"""Recognise sung lyrics in a song or a video on this PC, as timed LRC text.

The owner asked for it on 2026-12-10 ("加一个ai助手添加歌词，让ai识别"): when no timed lyrics
can be found online, let the AI hear them. It runs:

- whisper.cpp (https://github.com/ggml-org/whisper.cpp, MIT), its Windows CPU build b5907, as a
  separate program;
- OpenAI's Whisper large-v3-turbo model in whisper.cpp's format, 5-bit (MIT,
  huggingface.co/ggerganov/whisper.cpp), and the Silero VAD model (MIT, huggingface.co/ggml-org/
  whisper-vad), so stretches without singing are skipped instead of filled with invented text.

Nothing is bundled: the three files are downloaded the first time the user recognises lyrics,
each pinned to its SHA-256, and the audio never leaves the PC. Lines are the model's own phrases,
cut again at punctuation and at most MAX_LINE characters, timed by their share of the phrase.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import threading
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

from . import tools
from .fsutil import atomic_write_text
from .media import LOCAL_INPUT

ENGINE_TAG = "b5907"
ENGINE = ("whisper.cpp " + ENGINE_TAG,
          f"https://github.com/ggml-org/whisper.cpp/releases/download/{ENGINE_TAG}/whisper-bin-x64.zip",
          "ecca07b277d943e9b9f4712856a144b857271a6b333104e511e1988e80db582b")
MODEL = ("ggml-large-v3-turbo-q5_0.bin",
         "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q5_0.bin",
         "394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2")
VAD = ("ggml-silero-v6.2.0.bin",
       "https://huggingface.co/ggml-org/whisper-vad/resolve/main/ggml-silero-v6.2.0.bin",
       "2aa269b785eeb53a82983a20501ddf7c1d9c48e33ab63a41391ac6c9f7fb6987")
DOWNLOAD_MB = 557           # the three files together
SOURCE_URL = "https://github.com/ggml-org/whisper.cpp"

MAX_LINE = 48               # characters on one lyric line
MIN_PHRASE = 20             # a comma ends a line only once the line has this many characters
CLEAR_GAP = 0.8             # a pause this long after a phrase clears the screen
RUN_TIMEOUT = 3600          # seconds; a song takes a minute or two on a CPU

_LOCK = threading.Lock()    # one download or recognition at a time


class Stopped(Exception):
    """The caller ended a recognition it had asked for. Not a failure, and nothing of it is kept."""


@contextmanager
def _turn(stop=None):
    """Wait for the engine. A caller that can stop is not held behind another recognition."""
    while not _LOCK.acquire(timeout=.25 if stop else -1):
        if stop():
            raise Stopped
    try:
        yield
    finally:
        _LOCK.release()


class NotInstalled(RuntimeError):
    """The engine or a model is missing: ask the user before downloading DOWNLOAD_MB."""


def _state_dir() -> Path:
    base = os.environ.get("POVFORGE_STATE") or os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "povforge"


def engine_dir() -> Path:
    return tools.tools_dir() / "whisper"


def model_dir() -> Path:
    return _state_dir() / "models"


def engine_exe() -> Path | None:
    found = sorted(engine_dir().rglob("whisper-cli.exe")) if engine_dir().is_dir() else []
    return found[0] if found else None


@lru_cache(maxsize=8)
def _component_digest(path: Path, stamp: tuple) -> str:
    """Hash the model once per file version, not once per commentary piece."""
    return _sha256(path)


def _verified(path: Path, sha: str) -> bool:
    """A marker alone cannot detect a same-size change to a model or archive."""
    try:
        marker = path.with_name(path.name + ".ok")
        if path.is_symlink() or not path.is_file() or marker.is_symlink() or marker.stat().st_size > 256:
            return False
        st = path.stat()
        stamp = st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns
        return (marker.read_text(encoding="utf-8").strip() == f"{sha} {st.st_size}"
                and _component_digest(path, stamp) == sha)
    except (OSError, UnicodeError):
        return False


def ready() -> bool:
    return (engine_exe() is not None and _verified(engine_dir() / "engine.zip", ENGINE[2])
            and all(_verified(model_dir() / name, sha) for name, _, sha in (MODEL, VAD)))


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def _fetch(url: str, dest: Path, sha: str, what: str, progress) -> None:
    if _verified(dest, sha):
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        part = Path(tmp) / "download.part"
        tools._download(url, part, what, progress)
        if _sha256(part) != sha:
            raise RuntimeError(f"{what} doesn't match its published checksum; it was not installed. "
                               f"{what} 的校验值不对，没有安装。")
        part.replace(dest)
        atomic_write_text(dest.with_name(dest.name + ".ok"), f"{sha} {dest.stat().st_size}")


def install(progress=None) -> None:
    """Download whisper.cpp and the two models (about DOWNLOAD_MB), each checked by SHA-256."""
    if sys.platform != "win32":
        raise RuntimeError("Lyric recognition uses whisper.cpp's Windows build. 歌词识别需要 Windows。")
    with _LOCK:
        try:
            zipped = engine_dir() / "engine.zip"
            if not (_verified(zipped, ENGINE[2]) and engine_exe() is not None):
                engine_dir().mkdir(parents=True, exist_ok=True)
                _fetch(ENGINE[1], zipped, ENGINE[2], ENGINE[0], progress)
                if progress:
                    progress("Unpacking whisper.cpp", -1)
                tools._extract(zipped, engine_dir() / "bin", strip_top=False)
            for name, url, sha in (VAD, MODEL):
                _fetch(url, model_dir() / name, sha, name, progress)
        except RuntimeError:
            raise
        except Exception as e:      # offline, a damaged zip, a file held open ...
            raise RuntimeError(f"The lyric recognition files could not be downloaded: {e}. "
                               f"歌词识别组件下载失败：{e}") from e
        if engine_exe() is None:
            raise RuntimeError("whisper.cpp was downloaded but whisper-cli.exe is missing.")


# --- recognising --------------------------------------------------------------------------

def recognize(media: Path, progress=None, *, language: str = "auto", ffmpeg: str = "ffmpeg") -> dict:
    """{"lrc": text, "language": code, "lines": n} for the singing in ``media`` (audio or video).
    Times are on ``media``'s own clock. Raises NotInstalled when the files are missing."""
    media = Path(media)
    if not media.is_file():
        raise RuntimeError(f"File not found: {media.name}. 找不到文件。")
    if not re.fullmatch(r"auto|[a-z]{2,3}", language):
        raise ValueError("language must be 'auto' or a code such as en, zh.")
    if not ready():
        raise NotInstalled(f"Lyric recognition needs a one-time download of about {DOWNLOAD_MB} MB. "
                           f"歌词识别需要先下载约 {DOWNLOAD_MB} MB 的组件（只下载一次）。")
    exe = tools.find_ffmpeg(ffmpeg) or ffmpeg
    with _LOCK, tempfile.TemporaryDirectory(prefix="povforge-asr-") as temp:
        wav, out = Path(temp) / "audio.wav", Path(temp) / "out"
        # Below normal priority: CS2 recording or the user's game keeps the CPU it needs.
        flags = (subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS) if sys.platform == "win32" else 0
        if progress:
            progress("Reading the audio", -1)
        try:
            r = subprocess.run([exe, "-nostdin", "-v", "error", "-n", *LOCAL_INPUT, "-i", str(media),
                                "-vn", "-ac", "1", "-ar", "16000",
                                "-c:a", "pcm_s16le", str(wav)], capture_output=True, text=True,
                               errors="replace", timeout=600, creationflags=flags)
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"Reading the sound of {media.name} took too long. 读取声音超时。") from None
        if r.returncode != 0 or not wav.is_file():
            raise RuntimeError(f"No sound could be read from {media.name}. 读不到这个文件的声音。")
        threads = max(1, min(16, (os.cpu_count() or 4) - 1))
        _run([str(engine_exe()), "-m", str(model_dir() / MODEL[0]), "-f", str(wav), "-l", language,
              "-ojf", "-of", str(out), "--vad", "-vm", str(model_dir() / VAD[0]), "-mc", "0", "-sns",
              "-t", str(threads), "-np", "-pp"], progress, flags)
        try:
            data = json.loads(out.with_suffix(".json").read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError) as e:
            raise RuntimeError("whisper.cpp wrote no result. 识别没有结果。") from e
    text = to_lrc(data.get("transcription") or [])
    if not text:
        raise RuntimeError(f"No singing was recognised in {media.name}. 没有识别到歌词。")
    return {"lrc": text, "language": str((data.get("result") or {}).get("language") or ""),
            "lines": sum(1 for row in text.splitlines() if not row.endswith("]"))}


def transcribe_voice(wav: Path, language: str, prompt: str, stop=None) -> list[dict]:
    """Transcribe an already isolated, mono 16 kHz commentary cut. Times are relative to that cut.
    ``stop()`` is asked a few times a second: once true, the engine is ended and Stopped is raised."""
    if language not in ("zh", "en", "auto"):
        raise ValueError("Unsupported commentary language.")
    if not ready():
        raise NotInstalled("请先安装本地字幕识别组件。 The speech recogniser is missing.")
    flags = (subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS) if sys.platform == "win32" else 0
    with _turn(stop), tempfile.TemporaryDirectory(prefix="povforge-voice-") as temp:
        out = Path(temp) / "speech"
        args = [str(engine_exe()), "-m", str(model_dir() / MODEL[0]), "-f", str(wav.resolve()), "-l", language,
                "-ojf", "-of", str(out), "--vad", "-vm", str(model_dir() / VAD[0]), "-vsd", "320", "-vp", "140",
                "-vmsd", "14", "-mc", "0", "-sns", "-nf",
                "-t", str(max(1, min(8, (os.cpu_count() or 4) - 1))), "-np"]
        if prompt:
            args += ["--prompt", prompt]
        try:
            if stop is None:
                _run(args, None, flags)
            else:
                _run(args, None, flags, stop)
            result = json.loads(out.with_suffix(".json").read_text(encoding="utf-8", errors="replace"))
            segments = result["transcription"]
            if not isinstance(segments, list):
                raise ValueError
            return segments
        except (OSError, RuntimeError, ValueError, KeyError, TypeError):
            raise RuntimeError("本地解说字幕识别失败。请重试或关闭解说字幕。 "
                               "Could not transcribe commentary. Retry or turn off subtitles.") from None


def _run(cmd: list[str], progress, flags: int, stop=None) -> None:
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                            text=True, encoding="utf-8", errors="replace", creationflags=flags)
    expired, stopped, ended = threading.Event(), threading.Event(), threading.Event()

    def overdue():
        expired.set()
        proc.kill()

    def watch():
        while not ended.wait(.2):
            if stop():
                stopped.set()
                proc.kill()
                return

    watchdog = threading.Timer(RUN_TIMEOUT, overdue)
    watchdog.daemon = True
    watchdog.start()
    if stop is not None:
        threading.Thread(target=watch, daemon=True).start()
    tail: list[str] = []
    try:
        for line in proc.stdout:
            m = re.search(r"progress\s*=\s*(\d+)%", line)
            if m and progress:
                progress("Recognising lyrics", int(m.group(1)) / 100)
            elif line.strip():
                tail = (tail + [line.strip()])[-4:]
        proc.wait()
    finally:
        ended.set()
        watchdog.cancel()
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    if stopped.is_set():
        raise Stopped
    if expired.is_set():
        raise RuntimeError("Recognising the lyrics took too long and was stopped. 识别超时，已停止。")
    if proc.returncode != 0:
        raise RuntimeError(f"whisper.cpp stopped: {tail[-1] if tail else proc.returncode}. 识别失败。")


# --- from the model's phrases to lyric lines ------------------------------------------------

_NOISE = re.compile(r"\[[^\]]*\]|\([^)]*\)|（[^）]*）|[♪♫♬*]")
_WORD = re.compile(r"\w", re.U)


def _clean(text: str) -> str:
    text = _NOISE.sub(" ", str(text or ""))
    text = " ".join(text.split()).strip(" -–—")
    return text if _WORD.search(text) else ""


_PUNCT_END = re.compile(r"[,.;!?，。！？；]$")
_CJK = re.compile(r"[㐀-鿿]")


def _words(segments: list) -> list[tuple[float, float, str]]:
    """Every word with its time: a segment's time shared out by the characters before it.
    Text without spaces (Chinese) is cut at its punctuation and every MAX_LINE // 2 characters."""
    words = []
    for seg in segments:
        try:
            a = float(seg["offsets"]["from"]) / 1000
            b = float(seg["offsets"]["to"]) / 1000
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        text = _clean(seg.get("text", ""))
        if not text or not math.isfinite(a) or not math.isfinite(b) or b <= a:
            continue
        n = len(text)
        for m in re.finditer(r"\S+", text):
            chunks = [m.group()]
            if _CJK.search(m.group()):
                chunks = [c for c in re.split(r"(?<=[，。！？；,.!?;])", m.group()) if c]
                chunks = [c[i:i + MAX_LINE // 2] for c in chunks for i in range(0, len(c), MAX_LINE // 2)]
            at = m.start()
            for c in chunks:
                words.append((a + (b - a) * at / n, a + (b - a) * (at + len(c)) / n, c))
                at += len(c)
    words.sort(key=lambda w: w[0])
    return words


def _join(parts: list[str]) -> str:
    out = ""
    for p in parts:
        out += p if (out and _CJK.search(out[-1]) and _CJK.search(p[0])) or not out else " " + p
    return out


def _stamp(t: float) -> str:
    cs = max(0, round(t * 100))
    return f"[{cs // 6000:02}:{cs // 100 % 60:02}.{cs % 100:02}]"


def to_lrc(segments: list) -> str:
    """LRC text from whisper.cpp's segments. The words of the whole song are joined and cut into
    lines at punctuation (once a line has MIN_PHRASE characters), at a pause, or before MAX_LINE;
    an empty stamp clears the screen when the singing pauses."""
    lines: list[tuple[float, float, str]] = []
    current: list[tuple[float, float, str]] = []

    def flush():
        if current:
            lines.append((current[0][0], current[-1][1], _join([w[2] for w in current])))
            current.clear()

    for word in _words(segments):
        if current and (word[0] - current[-1][1] >= CLEAR_GAP
                        or len(_join([w[2] for w in current] + [word[2]])) > MAX_LINE):
            flush()
        current.append(word)
        if _PUNCT_END.search(word[2]) and len(_join([w[2] for w in current])) >= MIN_PHRASE:
            flush()
    flush()
    out: list[str] = []
    for i, (start, end, text) in enumerate(lines):
        stamp = _stamp(start)
        if out and out[-1].startswith(stamp):
            out.pop()               # two lines at one time: the later one wins
        out.append(stamp + text)
        following = lines[i + 1][0] if i + 1 < len(lines) else None
        if following is None or following - end >= CLEAR_GAP:
            out.append(_stamp(end))
    return "\n".join(out)
