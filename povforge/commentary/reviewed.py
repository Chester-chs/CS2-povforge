"""Proofread captions as plain text and exact times. The final cut reads them, never the recogniser."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
from typing import TYPE_CHECKING
import unicodedata

if TYPE_CHECKING:               # the subtitle writer loads Pillow: only when captions are drawn
    from .. import lyrics


VERSION = 1
MAX_BYTES = 4 * 1024 * 1024
MAX_SEGMENTS = 400
MAX_CAPTIONS = 4000      # in one segment
MAX_TEXT = 300           # characters in one caption
MIN_SECONDS = .1         # shorter than this cannot be read
START_SLACK = .25        # a legal late first frame moves the recorded start by a frame or two
_SPACES = "\t\n\v\f\r\x85\u2028\u2029"
DAMAGED = ("已确认的字幕缺失或已损坏，请回到「解说与字幕」重新检查并确认字幕。 "
           "The confirmed captions are missing or damaged. Review and confirm them again.")
MISMATCH = ("已确认的字幕与当前选段不匹配，请回到「解说与字幕」重新检查并确认字幕。 "
            "The confirmed captions do not match this selection. Review and confirm them again.")


def clean_text(value) -> str:
    """One line of ordinary text. Control and format characters never reach a subtitle file."""
    if not isinstance(value, str) or len(value) > 16 * MAX_TEXT:
        raise ValueError("字幕文字无效或过长。 Invalid or oversized caption text.")
    text = unicodedata.normalize("NFC", value)
    text = "".join(" " if c in _SPACES else c for c in text)
    # Cc: C0/C1 controls. Cf: bidi overrides, zero-width marks, BOM. Cs: lone surrogates.
    text = "".join(c for c in text if unicodedata.category(c) not in ("Cc", "Cf", "Cs"))
    text = " ".join(text.split())
    if len(text) > MAX_TEXT:
        raise ValueError(f"单条字幕最多 {MAX_TEXT} 个字符，请拆分。 "
                         f"A caption can hold up to {MAX_TEXT} characters. Split it.")
    return text


def _seconds(value) -> float:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("字幕时间无效。 Invalid caption time.")
    return round(float(value), 3)


def clean_line(row, duration: float) -> dict:
    """{start, end, text} inside [0, duration], on the clock of its own segment."""
    if not isinstance(row, dict):
        raise ValueError("字幕数据无效。 Invalid caption.")
    start, end = _seconds(row.get("start")), _seconds(row.get("end"))
    text = clean_text(row.get("text"))
    if start < 0 or end > duration + .0015:
        raise ValueError("字幕时间超出了当前片段。 A caption lies outside its segment.")
    end = min(end, round(duration, 3))
    if end - start < MIN_SECONDS - 1e-6:
        raise ValueError(f"每条字幕至少显示 {MIN_SECONDS:g} 秒，且开始须早于结束。 "
                         f"Each caption needs at least {MIN_SECONDS:g} s, starting before it ends.")
    return {"start": start, "end": end, "text": text}


def clean_lines(rows, duration: float, *, empty_text: bool = False) -> list[dict]:
    """Ordered, non-overlapping captions. ``empty_text`` keeps a row that is still being typed."""
    if not isinstance(rows, list) or len(rows) > MAX_CAPTIONS:
        raise ValueError("字幕条数过多或数据无效。 Too many captions.")
    result = []
    for row in rows:
        line = clean_line(row, duration)
        if not line["text"] and not empty_text:
            continue
        if result and line["start"] < result[-1]["end"] - .0015:
            raise ValueError("字幕时间不能重叠，也不能颠倒顺序。 Captions cannot overlap or run backwards.")
        if result:
            line["start"] = max(line["start"], result[-1]["end"])
            if line["end"] - line["start"] < MIN_SECONDS - 1e-6:
                raise ValueError("字幕时间不能重叠。 Captions cannot overlap.")
        result.append(line)
    return result


@dataclass(frozen=True)
class Segment:
    """One piece of the finished video: a stretch of the broadcast and what is said in it."""
    start: float            # on the broadcast clock, as planned before recording
    end: float
    duration: float         # where the speech ends in the piece
    steamid: str
    round: int
    last_round: int
    captions: tuple[tuple[float, float, str], ...]
    silent: bool = False    # no voice was isolated, as opposed to captions removed by hand


@dataclass(frozen=True)
class Reviewed:
    language: str
    source: str             # which broadcast the times belong to
    segments: tuple[Segment, ...]
    sha256: str = ""
    request: str = ""       # the selection it was confirmed for, as the app names it

    def check(self, source: str, language: str, planned: list[tuple[float, float]]) -> None:
        """Before CS2 opens: the plan made now must be the plan the user proofread."""
        if (source != self.source or language != self.language or len(planned) != len(self.segments)
                or any(abs(a - s.start) > .05 + 1e-9 or abs(b - s.end) > .05 + 1e-9
                       for (a, b), s in zip(planned, self.segments))):
            raise ValueError(MISMATCH)

    def spoken(self, index: int) -> bool:
        """Does piece ``index`` have captions, so that it must have commentary to carry them?"""
        return not 0 <= index < len(self.segments) or bool(self.segments[index].captions)

    def for_interval(self, index: int, at: float, length: float) -> Segment:
        if not 0 <= index < len(self.segments):
            raise ValueError(MISMATCH)
        segment = self.segments[index]
        if abs(segment.start - at) > START_SLACK or abs(segment.end - (at + length)) > START_SLACK:
            raise ValueError(MISMATCH)
        return segment

    def _fit(self, index: int, at: float, length: float,
             spoken_end: float) -> list[tuple[float, float, str, float]]:
        """Every caption of piece ``index`` on the clock of the cut that was actually recorded, with the
        seconds it lost there. One the cut has no room for ends where it starts."""
        segment = self.for_interval(index, at, length)
        shift = segment.start - at
        rows, last = [], 0.
        for start, end, text in segment.captions:
            a, b = max(last, start + shift), min(spoken_end, end + shift)
            if b - a < .05 - 1e-9:
                rows.append((a, a, text, end - start))
                continue
            rows.append((a, b, text, (end - start) - (b - a)))
            last = b
        return rows

    def lines(self, index: int, at: float, length: float, spoken_end: float) -> list[lyrics.Line]:
        """Captions of piece ``index`` on the clock of the cut that was actually recorded."""
        from .. import lyrics
        return [lyrics.Line(a, b, lyrics.Cue(round(a * 1000), text))
                for a, b, text, _ in self._fit(index, at, length, spoken_end) if b > a]

    def lost(self, index: int, at: float, length: float, spoken_end: float) -> tuple[list[str], list[str]]:
        """Confirmed captions the recorded cut cannot show as confirmed: those it has no room for,
        and those it shortens by more than a late first frame may."""
        rows = self._fit(index, at, length, spoken_end)
        return ([text for a, b, text, _ in rows if b <= a],
                [text for a, b, text, gone in rows if b > a and gone > START_SLACK + 1e-6])


def snapshot(language: str, source: str, segments: list[dict], request: str = "") -> tuple[str, str]:
    """Canonical text of a confirmed set and its SHA-256, which is also its file name."""
    rows = []
    for seg in segments:
        duration = _seconds(seg["duration"])
        rows.append({"start": float(seg["start"]), "end": float(seg["end"]), "duration": duration,
                     "steamid": str(seg["steamid"]), "round": int(seg["round"]), "last_round": int(seg["last_round"]),
                     **({"silent": True} if seg.get("silent") else {}),
                     "captions": [[c["start"], c["end"], c["text"]]
                                  for c in clean_lines(list(seg["captions"]), duration)]})
    body = json.dumps({"version": VERSION, "language": language, "source": source, "request": request,
                       "segments": rows}, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))
    if len(body.encode("utf-8")) > MAX_BYTES:
        raise ValueError("字幕内容过多，无法保存。 Too many captions to save.")
    return body, hashlib.sha256(body.encode("utf-8")).hexdigest()


def parse(body: str, sha256: str = "") -> Reviewed:
    """Fail closed on anything that is not exactly a snapshot written by snapshot()."""
    try:
        data = json.loads(body)
        if (not isinstance(data, dict) or data.get("version") != VERSION
                or not isinstance(data.get("language"), str) or not isinstance(data.get("source"), str)
                or not isinstance(data.get("request"), str) or not isinstance(data.get("segments"), list) or not 1 <= len(data["segments"]) <= MAX_SEGMENTS):
            raise ValueError
        segments = []
        for row in data["segments"]:
            start, end, duration = (float(row[k]) for k in ("start", "end", "duration"))
            if (not all(math.isfinite(v) for v in (start, end, duration)) or not 0 <= start < end <= 86400 + 60
                    or duration < 0 or type(row["round"]) is not int or type(row["last_round"]) is not int
                    or not isinstance(row["steamid"], str) or not isinstance(row["captions"], list)):
                raise ValueError
            lines = clean_lines([{"start": c[0], "end": c[1], "text": c[2]} for c in row["captions"]], duration)
            silent = row.get("silent", False)
            if type(silent) is not bool or (silent and lines):
                raise ValueError
            segments.append(Segment(start, end, duration, row["steamid"], row["round"], row["last_round"],
                                    tuple((c["start"], c["end"], c["text"]) for c in lines), silent))
        return Reviewed(data["language"], data["source"], tuple(segments), sha256, data["request"])
    except (ValueError, TypeError, KeyError, IndexError, RecursionError, OverflowError):
        raise ValueError(DAMAGED) from None


def load(path: Path | str, sha256: str = "") -> Reviewed:
    """Read a snapshot. With ``sha256`` the bytes must be the ones that were confirmed."""
    try:
        file = Path(path)
        if file.is_symlink() or not file.is_file() or file.stat().st_size > MAX_BYTES:
            raise ValueError
        raw = file.read_bytes()
        if sha256 and hashlib.sha256(raw).hexdigest() != sha256:
            raise ValueError
        return parse(raw.decode("utf-8"), sha256 or hashlib.sha256(raw).hexdigest())
    except (OSError, UnicodeDecodeError, ValueError, OverflowError):
        raise ValueError(DAMAGED) from None
