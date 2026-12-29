"""Time short, single-line captions to isolated speech, never to music or kill markers."""
from __future__ import annotations

import math
from pathlib import Path
import re
import unicodedata

from .. import lyric_asr


LANGUAGES = ("auto", "zh", "en", "off")
_ROSTER_NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{1,23}")
_HAN = re.compile(r"[\u3400-\u9fff]")
_WORD = re.compile(r"[A-Za-z0-9]+(?:[.'_-][A-Za-z0-9]+)*|.", re.S)
_BREAKS = " \t。！？、，；,.!?;"
_TERMS = {
    "景家": "警家", "景佳": "警家", "井家": "警家", "香药道": "香蕉道",
    "灭火焰": "灭火烟", "烟鞭": "烟边", "采火": "踩火", "包斐": "包匪",
    "烟雾蛋": "烟雾弹", "闪光蛋": "闪光弹", "包废": "包匪", "包肥": "包匪", "半旗": "半起",
    "单壁": "单 B", "控壁": "控 B", "空壁": "控 B", "神来之比": "神来之笔",
}
# Use a phonetic spelling only when that particular player is actually in the map.
_ALIASES = {"niko": ("尼扣", "尼口", "妮蔻", "尼科"), "kyousuke": ("QSK", "Q斯K"),
            "karrigan": ("凯瑞干", "卡里甘", "卡瑞甘"), "molodoy": ("摩尔队", "魔路队")}


def language(value) -> str:
    if value not in LANGUAGES:
        raise ValueError("请选择自动识别、中文、英文或关闭字幕。 Invalid commentary subtitle language.")
    return value


def ensure_ready(log):
    if not lyric_asr.ready():
        log(f"首次下载本地字幕识别组件（约 {lyric_asr.DOWNLOAD_MB} MB）。 Downloading speech recognition …")
        try:
            lyric_asr.install()
        except (OSError, RuntimeError):
            raise RuntimeError("无法安装字幕识别组件，请重试或关闭解说字幕。 "
                               "Speech recogniser unavailable. Retry or turn off commentary subtitles.") from None


def _roster(players):
    return {p.casefold(): p for p in players if _ROSTER_NAME.fullmatch(p)}


def _clean(raw, roster):
    text = unicodedata.normalize("NFC", raw).replace("\ufffd", "")
    text = lyric_asr._clean(text)
    if _HAN.search(text):
        for old, new in _TERMS.items():
            text = text.replace(old, new)
        # Chinese site callouts can sound exactly like the two letters B Y.
        text = re.sub(r"(队友|还在|守在|走到|退到)\s*(?:BY|必外|B外)(?![a-zA-Z0-9])", r"\1 B 外", text)
        for name, spellings in _ALIASES.items():
            if name in roster:
                for alias in spellings:
                    text = re.sub(r"(?<![A-Za-z])" + re.escape(alias) + r"(?![A-Za-z])", roster[name], text)
    # Keep the spelling of CS2 IDs even when speech recognition changes case.
    text = _WORD.sub(lambda m: roster.get(m[0].casefold(), m[0]), text)
    return re.sub(r"([\u3400-\u9fff]) +(?=[\u3400-\u9fff])", r"\1，", text).strip()


def _units(text):
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def _split(text):
    """Prefer punctuation and spaces. Keep a nickname or an English word together."""
    while _units(text) > 40:
        used = best = pos = 0
        for m in _WORD.finditer(text):
            used += _units(m[0])
            if used > 40:
                break
            pos = m.end()
            if used >= 15 and m[0] in _BREAKS:
                best = pos
        pos = best or pos or 40
        yield text[:pos].strip()
        text = text[pos:].strip()
    if text:
        yield text


def lines(segments, duration, players=(), *, delay=0.):
    """Whisper offsets are in milliseconds. Clamp, split and join tiny fragments per cut."""
    from .. import lyrics                   # loads Pillow: only once there is something to time
    roster = _roster(players)
    rows = []
    for seg in segments:
        try:
            start, end = (float(seg["offsets"][k]) / 1000 - delay for k in ("from", "to"))
            raw = seg["text"]
        except (KeyError, ValueError, TypeError, OverflowError):
            continue
        if not isinstance(raw, str) or not math.isfinite(start) or not math.isfinite(end):
            continue
        start, end = max(0, start), min(end, duration)
        if end <= start:
            continue
        text = _clean(raw[:4096], roster)
        if text:
            rows.append((start, end, text))
    result = []
    for start, end, text in sorted(rows):
        if result:
            start = max(start, result[-1].end)
        if end - start < .05 - 1e-9:
            continue
        chunks = list(_split(text))
        total = sum(map(_units, chunks))
        cursor, used = start, 0
        for chunk in chunks:
            used += _units(chunk)
            stop = start + (end - start) * used / total
            if result and cursor - result[-1].end < .24:
                prev = result[-1]
                previous = prev.cue.original
                tiny = min(stop - cursor, prev.end - prev.start) < .77
                if tiny and _units(previous + chunk) <= 38 and stop - prev.start <= 4.2:
                    separator = " "
                    if _HAN.search(previous + chunk):
                        separator = "" if previous[-1] in _BREAKS else "，"
                    chunk = previous + separator + chunk
                    cursor = prev.start
                    result.pop()
            result.append(lyrics.Line(cursor, stop, lyrics.Cue(round(cursor * 1000), chunk)))
            cursor = stop
    return result


def prompt(lang: str, players: tuple[str, ...]) -> str:
    """What the recogniser is told before it listens: the game, a few terms and who is playing."""
    names = ", ".join(list(_roster(players).values())[:12])
    if lang == "zh":
        return "CS2 中文解说。刚枪，反清，补枪，包匪，烟雾弹，闪光弹，A 点，B 点，警家。" + names
    return "CS2. " + names


def recognize(voice: Path, duration: float, lang: str, players: tuple[str, ...], log):
    log("正在识别解说字幕。 Transcribing commentary on this PC …")
    segments = lyric_asr.transcribe_voice(voice, lang, prompt(lang, players))
    return lines(segments, duration, players)
