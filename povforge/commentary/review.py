"""Recognise commentary before CS2 opens, keep what the user corrects, and freeze what they confirm.

Three stores, each with one job:
- work files / commentary / voices-v1 and captions-v1: isolated cuts and what the recogniser heard.
  Both can be rebuilt, so clearing the work files only costs time.
- app folder / captions / drafts: the user's corrections beside the untouched AI text. Never rebuilt.
- app folder / captions / confirmed: what a queued task will burn in, named by its SHA-256.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile
import threading
import time
import wave

# Imported when the app starts (the queue sweeps unused confirmed sets), so nothing at this level may
# load the demo reader, the voice model or the subtitle writer. Those are imported where they are used.
from .. import fsutil, lyric_asr
from . import captions, reviewed, voices
from .inputs import _check_cache_path


VERSION = 1
DRAFT_BYTES = 16 * 1024 * 1024
KEEP_UNTOUCHED_DAYS = 30        # a draft nobody corrected is only a copy of the recogniser's output
_ASR_RULES = 1                  # raise when the recogniser's arguments change
_STEP = .01                     # captions are written and shown in hundredths of a second
EMPTY = ("没有可用的字幕。请添加字幕，或把字幕语言改为「关闭」。 "
         "There are no captions. Add one, or turn subtitles off.")
STALE = ("这个片段的字幕刚被重新识别，已为你载入最新内容。 "
         "This piece was just recognised again. Its latest captions were loaded.")
GONE = ("字幕草稿不存在，请重新打开字幕校对。 The caption draft is gone. Open the review again.")
UNREADABLE = ("字幕草稿暂时无法读取，请稍后重试。 The caption draft could not be read. Try again in a moment.")
FAILED = ("这个片段的字幕识别失败，可以单独重试。 Captions for this piece could not be recognised. Retry it.")
NO_VOICE = ("这个片段没有解说人声，成片会保留游戏原声，无法添加字幕。 "
            "This piece has no commentary voice. It keeps its game sound and cannot carry captions.")
UNHEARD = ("这个片段的解说人声还没有提取成功，请先重试这个片段，再添加字幕。 "
           "The commentary voice of this piece could not be isolated yet. Retry the piece before adding captions.")
_REUSED = "复用已识别的字幕。 Reusing the recognised captions."


class Cancelled(Exception):
    """The user closed the progress view. Nothing half-made is kept."""


class Stale(ValueError):
    """An edit was made on captions the server has since replaced."""


def _grid(limit: float) -> float:
    """The last hundredth inside a piece. The page, a saved caption and a carried one all end there."""
    return math.floor(limit * 100 + 1e-6) / 100


def _digest(fields, size: int = 40) -> str:
    return hashlib.sha256(json.dumps(fields, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:size]


def _reason(exc: Exception) -> str:
    """Only messages written for people reach the page. A system error may name a folder."""
    text = str(exc)
    return text[:600] if isinstance(exc, (RuntimeError, ValueError)) and "。" in text else FAILED


@dataclass(frozen=True)
class Piece:
    """One piece of the finished video, known from the demo and the broadcast alone."""
    index: int
    item: int                   # which selected row it comes from
    steamid: str
    player: str
    round: int
    last_round: int
    start: float                # on the broadcast clock
    end: float
    respawn_at: float | None
    result_at: float | None
    kills: int | None           # with a weapon filter: how many chosen kills it shows
    rounds: tuple[tuple[int, float], ...]   # each round in it, and where it begins in the piece
    occurrence: int = 0

    @property
    def key(self) -> str:
        limits = [None if v is None else round(v * 1000) for v in (self.respawn_at, self.result_at)]
        return _digest([self.steamid, self.round, self.last_round, self.occurrence,
                        round(self.start * 1000), round(self.end * 1000), limits], 32)


def plan(alignment, items) -> list[Piece]:
    """The cuts the reel will be joined from, in order. Excluded kills never appear here."""
    result = []
    for number, item, selection, tick, audio, ticks in alignment.planned_cuts(items):
        rate = selection.plan.tickrate
        last = tick + audio.duration * rate
        chapters = selection.plan.continuous_rounds
        stops = [r.start_tick for r in chapters[1:]] + [selection.plan.segments[0].end_tick]
        rounds = tuple((c.round_number, round(max(0., (c.start_tick - tick) / rate), 2))
                       for c, stop in zip(chapters, stops) if c.start_tick < last and stop > tick)
        result.append(Piece(len(result), number, item.steamid, selection.plan.player.name, item.round,
                            item.last_round, audio.start, audio.end, audio.respawn_at, audio.result_at,
                            None if ticks is None else len(ticks), rounds or ((item.round, 0.),)))
    # Two manual ranges can name the same audio with different anchor rounds.
    # They share recognition, but never share a draft row or a UI key.
    seen = Counter()
    for index, piece in enumerate(result):
        key = piece.key
        if seen[key]:
            result[index] = replace(piece, occurrence=seen[key])
        seen[key] += 1
    return result


_ROW_KEYS = ("demo", "steamid", "round", "end_round", "mode", "weapons", "traits", "keep_outro")
_ROW_TIMES = ("cut_start", "cut_end", "outro_seconds", "commentary_start", "commentary_end")


def request_digest(rows: list[dict], source: str, language: str) -> str:
    """Name a selection: these rounds, weapons and ranges of this broadcast, in this language."""
    body = []
    for row in rows:
        fields = [row.get(k) for k in _ROW_KEYS]
        fields[-1] = bool(fields[-1])
        body.append(fields + [None if row.get(k) is None else round(float(row[k]), 6) for k in _ROW_TIMES])
    return _digest([VERSION, source, language, body], 64)


def demo_identity(path: str) -> dict:
    file = Path(path)
    st = file.stat()
    return {"path": str(file.resolve()), "size": st.st_size, "mtime": st.st_mtime_ns, "name": file.name}


def scope(demo: dict, source: str, language: str) -> str:
    """One draft per match, broadcast and language. Captions never cross from one to another."""
    return _digest([VERSION, demo["path"].casefold(), demo["size"], demo["mtime"], source, language])


# --- what the recogniser heard ------------------------------------------------------------------

def _speech_file(name: str, language: str, players, cache: Path) -> Path:
    prompt = captions.prompt(language, players)
    key = _digest([_ASR_RULES, lyric_asr.ENGINE_TAG, lyric_asr.MODEL[2], lyric_asr.VAD[2], name, language, prompt])
    return cache / f"{key}.json"


def cached_speech(name: str, language: str, players, cache: Path) -> list[dict] | None:
    """Only reuse recogniser output. Manual edits and confirmed text never enter this cache."""
    if not name:
        return None
    file = _speech_file(name, language, players, cache)
    try:
        _check_cache_path(file, existing=True)
        if file.stat().st_size > 4 * 1024 * 1024:
            return None
        rows = json.loads(file.read_text(encoding="utf-8"))
        if (isinstance(rows, list) and all(
            isinstance(r, dict) and isinstance(r.get("text"), str) and isinstance(r.get("offsets"), dict)
            and all(type(r["offsets"][k]) in (float, int) and math.isfinite(r["offsets"][k])
                    for k in ("from", "to")) for r in rows
        )):
            return rows
    except (OSError, KeyError, ValueError, RuntimeError, OverflowError):
        pass
    return None


def speech(voice: Path, name: str, language: str, players, cache: Path, log, fresh: bool,
           stop=None) -> list[dict]:
    """Recognise one isolated cut once. The same samples, language and names give the same text.
    ``stop()`` ends a running recognition: Cancelled is raised and nothing is cached."""
    if not fresh:
        cached = cached_speech(name, language, players, cache)
        if cached is not None:
            log(_REUSED)
            return cached
    prompt = captions.prompt(language, players)
    file = _speech_file(name, language, players, cache)
    log("正在识别解说字幕。 Transcribing commentary on this PC …")
    rows = []
    try:
        heard = lyric_asr.transcribe_voice(voice, language, prompt, **({"stop": stop} if stop else {}))
    except lyric_asr.Stopped:
        raise Cancelled from None
    for seg in heard:
        try:
            rows.append({"offsets": {"from": float(seg["offsets"]["from"]), "to": float(seg["offsets"]["to"])},
                         "text": str(seg["text"])[:4096]})
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    if stop and stop():
        raise Cancelled
    try:
        _check_cache_path(file)
        fsutil.atomic_write_text(file, json.dumps(rows, ensure_ascii=False, allow_nan=False))
    except (OSError, ValueError, RuntimeError):
        pass                    # a cache that cannot be written is only slower next time
    return rows


def _ai_rows(lines, limit: float) -> list[dict]:
    """The recogniser's lines as captions a person can edit: whole hundredths, in order, readable."""
    rows = []
    for line in lines:
        try:
            text = reviewed.clean_text(line.cue.original[:reviewed.MAX_TEXT])
        except ValueError:
            continue
        start = max(round(line.start, 2), rows[-1]["end"] if rows else 0.)
        end = min(round(line.end, 2), _grid(limit))
        if end - start < reviewed.MIN_SECONDS - 1e-6:
            end = round(start + reviewed.MIN_SECONDS, 2)
            if end > limit + 1e-6:
                continue
        if text:
            rows.append({"start": round(start, 2), "end": round(end, 2), "text": text})
    return rows


def _fresh_segment(piece: Piece, voice: str, final: float, limit: float, status: str, rows, error="") -> dict:
    return {"key": piece.key, "steamid": piece.steamid, "round": piece.round, "last_round": piece.last_round,
            "start": piece.start, "end": piece.end, "final": round(final, 3), "duration": _grid(limit),
            "voice": voice, "status": status, "error": error, "stamp": 1, "edited": False, "original": rows,
            "captions": [{"id": n + 1, **row, "ai": n} for n, row in enumerate(rows)], "next": len(rows) + 1,
            "touched": 0.}


def _describe(segment: dict, piece: Piece) -> None:
    """What only the current selection knows: order, names and where each round starts."""
    segment.update(index=piece.index, item=piece.item, player=piece.player, kills=piece.kills,
                   rounds=[list(r) for r in piece.rounds], round=piece.round, last_round=piece.last_round)


def _whole(segment) -> bool:
    """Validate the fields that decide whether edits survive a selection change or pruning."""
    try:
        if not (isinstance(segment, dict) and isinstance(segment["key"], str) and len(segment["key"]) == 32
                and not set(segment["key"]) - set("0123456789abcdef") and isinstance(segment["steamid"], str)
                and all(type(segment[k]) is int and segment[k] > 0 for k in ("stamp", "next", "round", "last_round"))
                and segment["status"] in ("ok", "silent", "failed") and type(segment["edited"]) is bool
                and all(type(segment[k]) in (int, float) and math.isfinite(segment[k]) and segment[k] >= 0
                        for k in ("start", "end", "final", "duration", "touched"))
                and segment["start"] < segment["end"] and segment["duration"] <= segment["final"] + .0015
                and isinstance(segment["voice"], str) and isinstance(segment["error"], str)):
            return False
        original, rows = segment["original"], segment["captions"]
        reviewed.clean_lines(original, segment["duration"])
        reviewed.clean_lines(rows, segment["duration"], empty_text=True)
        ids = {c["id"] for c in rows}
        links = [c["ai"] for c in rows if c.get("ai") is not None]
        return (len(ids) == len(rows) and all(type(n) is int and 0 < n < segment["next"] for n in ids)
                and len(set(links)) == len(links) and all(type(n) is int and 0 <= n < len(original) for n in links)
                and segment["edited"] == edited(segment))
    except (KeyError, TypeError, OverflowError, ValueError):
        return False


def edited(segment: dict) -> bool:
    original, rows = segment["original"], segment["captions"]
    return len(rows) != len(original) or any(
        c.get("ai") != n or (c["start"], c["end"], c["text"]) != (o["start"], o["end"], o["text"])
        for n, (c, o) in enumerate(zip(rows, original)))


def _carry(segment: dict, donors: list[dict]) -> bool:
    """A piece made a little longer or shorter keeps the corrections made where the two overlap."""
    def snap(seconds: float) -> float:
        # Move all boundaries the same way at a half-centisecond. Rounding the two
        # ends of a 100 ms correction in opposite directions would discard it.
        return math.floor(seconds * 100 + .5 + 1e-6) / 100

    def clipped(captions, spans, shift=0.):
        # A line must fit in a single remaining interval. Never split or
        # duplicate a sentence across a correction made in a newer draft.
        for c in captions:
            start, end = c["start"] + shift, c["end"] + shift
            required = max(reviewed.MIN_SECONDS, .5 * (end - start))
            for left, right in spans:
                if left >= end:
                    break
                a, b = max(left, start), min(right, end)
                if b - a >= required - 1e-6:
                    # At the edge of the new selection, exactly half is enough.
                    # At a shared boundary the newer piece can already contain
                    # that half of this sentence, so it wins the tie.
                    shared = a > max(0., start) + 1e-6 or b < min(top, end) - 1e-6
                    if shared and 2 * (b - a) <= end - start + 1e-6:
                        continue
                    yield c, snap(a), min(snap(b), top)
                    break

    minimum, top = reviewed.MIN_SECONDS, _grid(segment["duration"])
    remaining = [(0., top)]
    kept = []
    for old in donors:
        # Anything a person typed is worth keeping: also what they wrote by hand into a piece whose
        # recognition had failed. A piece nobody speaks in has nothing to give.
        if (old.get("steamid") != segment["steamid"] or not old.get("edited") or not old.get("captions")
                or old["last_round"] < segment["round"] or old["round"] > segment["last_round"]
                or old.get("status") == "silent"):
            continue
        lo = max(0., old["start"] - segment["start"])
        hi = min(top, old["start"] + old["duration"] - segment["start"])
        # Ignore incidental sub-second intersections, but a complete short
        # piece can itself be a deliberate selection (as short as 250 ms).
        if hi <= lo or hi - lo < min(1., old["duration"]) - 1e-6:
            continue
        # Most recently edited first. A newer piece owns its whole overlap,
        # including deliberately deleted lines and gaps between merged ones.
        spans = [(max(a, lo), min(b, hi)) for a, b in remaining if a < hi and lo < b]
        if not spans:
            continue
        remaining = ([(a, min(b, lo)) for a, b in remaining if a < lo]
                     + [(max(a, hi), b) for a, b in remaining if b > hi])
        shift = old["start"] - segment["start"]
        for c, a, b in clipped(old["captions"], spans, shift):
            if c["text"]:
                row = {"start": a, "end": b, "text": c["text"]}
                link = c.get("ai")
                if type(link) is int and 0 <= link < len(old["original"]):
                    was = old["original"][link]       # what the AI wrote where the user corrected
                    row["was"] = (was["start"] + shift, was["end"] + shift, was["text"])
                kept.append(row)
        if not remaining:
            break
    if remaining == [(0., top)]:
        return False
    outside = [{**c, "start": a, "end": b} for c, a, b in clipped(segment["captions"], remaining)]
    rows = []
    for row in sorted(outside + kept, key=lambda r: (r["start"], r["end"])):
        start = max(row["start"], rows[-1]["end"] if rows else 0.)
        if row["end"] - start >= minimum - 1e-6:
            rows.append({**row, "start": round(start, 2)})
    segment["captions"] = rows
    original = segment["original"]
    # Captions of this piece's own recognition keep their line. A carried one is linked to the AI line
    # it still equals, or to the line it was a correction of, so only real corrections are marked
    # and each of them can still be put back.
    used = {row["ai"] for row in segment["captions"] if "id" in row and row.get("ai") is not None}
    links = []
    for row in segment["captions"]:
        if "id" in row:
            links.append(row.get("ai"))
            continue
        wanted = [(row["start"], row["end"], row["text"])] + ([row["was"]] if "was" in row else [])
        match = next((i for start, end, text in wanted for i, o in enumerate(original)
                      if i not in used and o["text"] == text
                      and abs(o["start"] - start) < .06 and abs(o["end"] - end) < .06), None)
        if match is not None:
            used.add(match)
        links.append(match)
    segment["captions"] = [{"id": n + 1, "start": row["start"], "end": row["end"], "text": row["text"], "ai": link}
                           for n, (row, link) in enumerate(zip(segment["captions"], links))]
    segment["next"] = len(segment["captions"]) + 1
    segment["edited"] = edited(segment)
    return True


def _keep_handwritten(segment: dict, known: dict) -> None:
    """Fill gaps on a successful retry, without moving or replacing a hand-written caption."""
    typed = reviewed.clean_lines(known["captions"], _grid(segment["duration"]), empty_text=True)
    rows = [dict(line, id=c["id"], ai=None) for c, line in zip(known["captions"], typed, strict=True)]
    cursor, next_id = 0, known["next"]
    for line in segment["captions"]:
        while cursor < len(typed) and typed[cursor]["end"] <= line["start"]:
            cursor += 1
        if cursor < len(typed) and typed[cursor]["start"] < line["end"]:
            continue
        rows.append(dict(line, id=next_id))
        next_id += 1
    segment.update(captions=sorted(rows, key=lambda c: c["start"]), next=next_id, touched=known["touched"])
    segment["edited"] = edited(segment)


# --- drafts and confirmed captions ----------------------------------------------------------------

class Store:
    """The user's work, in the app's own folder: clearing the work files never touches it."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.lock = threading.RLock()
        self.recovered: set[str] = set()    # drafts that could not be read and were set aside

    def take_recovered(self, name: str) -> bool:
        """Was the draft of this name set aside as unreadable? Told once, to whoever rebuilt it."""
        with self.lock:
            found = name in self.recovered
            self.recovered.discard(name)
            return found

    def _draft(self, name) -> Path:
        if not isinstance(name, str) or len(name) != 40 or any(c not in "0123456789abcdef" for c in name):
            raise ValueError(GONE)
        return self.root / "drafts" / f"{name}.json"

    def confirmed(self, sha256) -> Path:
        if not isinstance(sha256, str) or len(sha256) != 64 or any(c not in "0123456789abcdef" for c in sha256):
            raise ValueError(reviewed.DAMAGED)
        return self.root / "confirmed" / f"{sha256}.json"

    def load(self, name: str) -> dict | None:
        """None when there is no draft. A file that holds no draft is set aside, never overwritten;
        one that only could not be opened just now stays where it is. If it cannot be set aside
        either, this fails: answering "no draft" would let the next save replace it."""
        file = self._draft(name)
        with self.lock:
            try:
                _check_cache_path(file, existing=True)
                if file.stat().st_size > DRAFT_BYTES:
                    raise ValueError
                draft = json.loads(file.read_text(encoding="utf-8"))
                if (not isinstance(draft, dict) or draft.get("version") != VERSION or draft.get("scope") != name
                        or not isinstance(draft.get("segments"), dict) or not isinstance(draft.get("order"), list)
                        or not isinstance(draft.get("archive"), list) or type(draft.get("revision")) is not int
                        or not isinstance(draft.get("language"), str) or not isinstance(draft.get("demo"), dict)
                        or draft["revision"] < 0 or not isinstance(draft.get("source"), str)
                        or not isinstance(draft.get("request"), str)
                        or not isinstance(draft.get("confirmed"), (dict, type(None)))
                        or not 1 <= len(draft["order"]) == len(draft["segments"]) <= reviewed.MAX_SEGMENTS
                        or not all(isinstance(k, str) for k in draft["order"])
                        or set(draft["order"]) != draft["segments"].keys()
                        or not all(_whole(s) and k == s["key"] for k, s in draft["segments"].items())
                        or not all(_whole(s) and s["key"] not in draft["segments"] for s in draft["archive"])
                        or len({s["key"] for s in draft["archive"]}) != len(draft["archive"])):
                    raise ValueError
                return draft
            except FileNotFoundError:
                return None
            except (OSError, RuntimeError):
                # In use or not permitted for a moment. Answering "no draft" would let the next save replace it.
                raise RuntimeError(UNREADABLE) from None
            except (ValueError, OverflowError):
                if fsutil.quarantine(file) is None:
                    if os.path.lexists(file):
                        raise RuntimeError(UNREADABLE) from None
                    return None             # it went away meanwhile: there is nothing to protect
                self.recovered.add(name)
                return None

    def _write(self, draft: dict) -> None:
        # The post-rounding data must survive a reload. In particular a 100 ms
        # caption can round down to 90 ms, and a carried set can exceed the limit.
        if (not 1 <= len(draft["order"]) == len(draft["segments"]) <= reviewed.MAX_SEGMENTS
                or not all(_whole(piece) for piece in draft["segments"].values())):
            raise ValueError("字幕条数、文字或时间无效，原草稿已保留。 Invalid captions. The previous draft was kept.")
        draft["updated"] = time.time()
        body = json.dumps(draft, ensure_ascii=False, allow_nan=False)
        if len(body.encode("utf-8")) > DRAFT_BYTES:
            raise ValueError("字幕草稿过大，无法保存。 The caption draft is too large to save.")
        file = self._draft(draft["scope"])
        _check_cache_path(file)
        fsutil.atomic_write_text(file, body, sync=True)

    def require(self, name: str) -> dict:
        draft = self.load(name)
        if draft is None:
            raise ValueError(GONE)
        return draft

    def merge(self, name: str, meta: dict, pieces: list[Piece], fresh: dict[str, dict],
              redo: frozenset[str] = frozenset(), notes: dict[str, dict] | None = None,
              *, expected_revision: int | None = None, retry: bool = False, cancelled=None) -> dict:
        """Lay a newly prepared selection over the draft as it is now. Corrections outside it are
        archived, not lost. ``fresh`` replaces pieces; ``notes`` only sets the voice or the error of
        pieces that stay, so what the user typed while the selection was prepared is never undone."""
        with self.lock:
            draft = self.load(name) or {"version": VERSION, "scope": name, "segments": {}, "order": [],
                                        "archive": [], "revision": 0, "confirmed": None}
            if expected_revision is not None and (draft["revision"] != expected_revision
                                                  or draft.get("request") != meta["request"]):
                raise Stale(STALE)
            before = json.dumps([draft["order"], draft["segments"]], sort_keys=True)
            current = draft["segments"]
            keys = {p.key for p in pieces}
            shelf = {s["key"]: s for s in draft["archive"]}
            donors = sorted([s for k, s in current.items() if k not in keys] + list(shelf.values()),
                            key=lambda s: -s.get("touched", 0.))
            segments = {}
            for piece in pieces:
                key = piece.key
                segment = fresh.get(key)
                known = current.get(key) or shelf.get(key)
                note = dict((notes or {}).get(key) or {})
                if segment is not None and known is not None and known.get("edited") and key not in redo:
                    # Corrected between the start of this preparation and now: the user's work stays.
                    if segment["status"] == "ok":
                        note.setdefault("voice", segment["voice"])
                    segment = None
                if segment is None:
                    segment = known
                    if segment is None:
                        raise ValueError(GONE)
                    segment.update({k: v for k, v in note.items() if k in ("voice", "error")})
                else:
                    if known is not None:
                        segment["stamp"] = known["stamp"] + 1     # edits of the replaced text are refused
                    # A piece that held nothing of the user's (new, or one that had failed or was silent)
                    # takes the corrections made where it overlaps earlier pieces. One the user asked to
                    # recognise again, over text that was there, gets the recogniser's words and no more.
                    again = known is not None and (known.get("status") == "ok" or bool(known.get("edited")))
                    if segment["status"] == "ok":
                        if retry and key in redo and known is not None and known["edited"]:
                            _keep_handwritten(segment, known)
                        elif not again:
                            _carry(segment, donors)
                _describe(segment, piece)
                segments[key] = segment
                shelf.pop(key, None)
            for key, segment in current.items():
                if key not in keys and segment.get("edited"):
                    shelf[key] = segment
            # Every archived piece contains manual work. The draft byte limit
            # rejects an oversized write while leaving the previous file intact.
            archive = sorted(shelf.values(), key=lambda s: -s.get("touched", 0.))
            draft.update(meta, segments=segments, order=[p.key for p in pieces], archive=archive)
            if json.dumps([draft["order"], draft["segments"]], sort_keys=True) != before:
                draft["revision"] += 1
            if cancelled and cancelled():
                raise Cancelled
            self._write(draft)
            return draft

    def update(self, name: str, changes) -> dict:
        """Save what the user typed. Each piece is checked on its own, so one cannot spoil another."""
        if not isinstance(changes, list) or not 1 <= len(changes) <= reviewed.MAX_SEGMENTS:
            raise ValueError("字幕数据无效。 Invalid captions.")
        with self.lock:
            draft = self.require(name)
            for change in changes:
                if not isinstance(change, dict):
                    raise ValueError("字幕数据无效。 Invalid captions.")
                segment = draft["segments"].get(change.get("key")) if isinstance(change.get("key"), str) else None
                if segment is None or change.get("stamp") != segment["stamp"]:
                    raise Stale(STALE)
                rows = change.get("captions")
                lines = reviewed.clean_lines(rows, segment["duration"], empty_text=True)
                if rows and segment["status"] == "silent":
                    raise ValueError(NO_VOICE)
                if rows and segment["status"] == "failed" and not segment.get("voice"):
                    # Nothing to listen to, and the final cut could not carry them: retry the piece first.
                    raise ValueError(UNHEARD)
                seen, links, result = set(), set(), []
                for row, line in zip(rows, lines):
                    number, link = row.get("id"), row.get("ai")
                    if type(number) is not int or not 0 < number < 10**9 or number in seen:
                        raise ValueError("字幕数据无效。 Invalid captions.")
                    if link is not None and (type(link) is not int or not 0 <= link < len(segment["original"])
                                             or link in links):
                        raise ValueError("字幕数据无效。 Invalid captions.")
                    seen.add(number)
                    links.add(link)
                    result.append({"id": number, "start": round(line["start"], 2), "end": round(line["end"], 2),
                                   "text": line["text"], "ai": link})
                segment["captions"] = result
                segment["next"] = max(seen, default=0) + 1
                segment["edited"] = edited(segment)
                segment["touched"] = time.time()
            draft["revision"] += 1
            self._write(draft)
            return draft

    def confirm(self, name: str, request: str) -> dict:
        """Freeze the captions of the selection on screen. The result is what a queued task will use."""
        with self.lock:
            draft = self.require(name)
            if not isinstance(request, str) or not request or draft.get("request") != request:
                raise ValueError(reviewed.MISMATCH)
            rows = []
            for key in draft["order"]:
                s = draft["segments"][key]
                rows.append({"start": s["start"], "end": s["end"], "duration": s["duration"], "steamid": s["steamid"],
                             "round": s["round"], "last_round": s["last_round"], "captions": s["captions"],
                             "silent": s["status"] == "silent"})
            body, sha = reviewed.snapshot(draft["language"], draft["source"], rows, request)
            frozen = reviewed.parse(body, sha)
            count = sum(len(s.captions) for s in frozen.segments)
            if not count:
                raise ValueError(EMPTY)
            file = self.confirmed(sha)
            _check_cache_path(file)
            try:
                same = file.read_text(encoding="utf-8") == body
            except (OSError, UnicodeDecodeError):
                same = False
            if not same:
                fsutil.atomic_write_text(file, body, sync=True)
            else:
                try:
                    os.utime(file)      # confirmed again just now: never swept on its way to the queue
                except OSError:
                    pass
            draft["confirmed"] = {"sha256": sha, "revision": draft["revision"], "request": request,
                                  "at": time.time()}
            self._write(draft)
            return {"sha256": sha, "captions": count, "segments": len(rows)}

    def find(self, demo: str, label: str, language: str) -> dict | None:
        """Is there saved work for this match, broadcast and language? Shown as a hint on the page."""
        try:
            wanted = str(Path(demo).resolve()).casefold()
            files = sorted((self.root / "drafts").glob("*.json"), key=lambda f: -f.stat().st_mtime)[:300]
        except (OSError, ValueError):       # not a name a file can have: nothing was saved for it
            return None
        for file in files:
            try:
                draft = self.load(file.stem)
            except (ValueError, RuntimeError):
                continue
            demo = draft.get("demo") if draft else None
            if (draft and draft.get("language") == language and draft.get("label") == label
                    and isinstance(demo, dict) and str(demo.get("path", "")).casefold() == wanted):
                pieces = list(draft["segments"].values()) + draft["archive"]
                changed = sum(1 for s in pieces if s.get("edited"))
                if changed:
                    return {"updated": draft.get("updated", 0), "edited": changed}
        return None

    def prune(self, keep: set[str] = frozenset()) -> None:
        """Forget drafts that hold nothing a person typed. Corrected ones stay until the user removes them."""
        try:
            folder = self.root / "drafts"
            _check_cache_path(folder, existing=True, directory=True)
            files = list(folder.glob("*.json"))
        except (OSError, RuntimeError):
            return
        now = time.time()
        for file in files:
            try:
                with self.lock:
                    if file.stem in keep or file != self._draft(file.stem):
                        continue
                    _check_cache_path(file, existing=True)
                    if now - file.stat().st_mtime < KEEP_UNTOUCHED_DAYS * 86400:
                        continue
                    draft = self.load(file.stem)
                    if draft and not any(s.get("edited") for s in [*draft["segments"].values(), *draft["archive"]]):
                        file.unlink()
            except (OSError, ValueError, RuntimeError):
                continue

    def sweep(self, used: set[str], *, older: float = 3600.) -> None:
        """Remove confirmed sets that no task names any more. Fresh ones may be on their way to the queue."""
        try:
            folder = self.root / "confirmed"
            _check_cache_path(folder, existing=True, directory=True)
            files = list(folder.glob("*.json"))
        except (OSError, RuntimeError):
            return
        now = time.time()
        for file in files:
            try:
                if file.stem in used or file != self.confirmed(file.stem):
                    continue
                _check_cache_path(file, existing=True)
                if now - file.stat().st_mtime >= older:
                    file.unlink()
            except (OSError, RuntimeError, ValueError):
                continue


def view(draft: dict) -> dict:
    """What the page needs. Broadcast clocks, ticks and file names stay on this side."""
    segments = []
    for key in draft["order"]:
        s = draft["segments"][key]
        segments.append({"key": key, "index": s.get("index", len(segments)), "item": s.get("item", 0),
                         "player": s.get("player", ""), "steamid": s["steamid"], "round": s["round"],
                         "last_round": s["last_round"], "rounds": s.get("rounds") or [[s["round"], 0.]],
                         "kills": s.get("kills"), "length": s["final"], "limit": _grid(s["duration"]),
                         "status": s["status"], "error": s.get("error", ""), "stamp": s["stamp"],
                         "audio": bool(s.get("voice")), "next": s["next"],
                         "original": s["original"], "captions": s["captions"]})
    done = draft.get("confirmed") or {}
    return {"id": draft["scope"], "revision": draft["revision"], "request": draft.get("request", ""),
            "language": draft["language"], "map": draft.get("map", ""), "demo": draft.get("demo", {}).get("name", ""),
            "confirmed": done.get("revision") == draft["revision"] and done.get("request") == draft.get("request"),
            "archived": sum(1 for s in draft["archive"] if s["edited"]), "segments": segments}


# --- preparing a selection --------------------------------------------------------------------------

def build(cfg, items, source: str, language: str, request: str, store: Store, *, log, step, cancelled,
          redo: frozenset[str] = frozenset(), label: str = "", expected_revision: int | None = None,
          expected_scope: str | None = None, retry: bool = False) -> dict:
    """Match, isolate and recognise every piece that is not already known, then return the draft.
    ``step(stage, done, total)`` reports progress; ``cancelled()`` is asked between pieces, and a few
    times a second while a piece is being recognised."""
    from .. import pipeline
    from . import service

    captions.language(language)
    if language == "off":
        raise ValueError("字幕已关闭，无需校对。 Subtitles are off.")
    step("read", 0, 0)
    alignment = service.prepare_reel(cfg, items, source, log, subtitles="off")
    pieces = plan(alignment, items)
    if not pieces or not alignment.source_key or len(pieces) > reviewed.MAX_SEGMENTS:
        raise ValueError("没有可以校对字幕的片段。 No piece of this selection can be captioned.")
    step("matched", 0, len(pieces))
    if cancelled():
        raise Cancelled
    demo = demo_identity(items[0].demo)
    name = scope(demo, alignment.source_key, language)
    if expected_scope is not None and name != expected_scope:
        raise Stale(STALE)
    draft = store.load(name)
    if (expected_revision is not None
            and (not draft or draft["revision"] != expected_revision or draft.get("request") != request
                 or not redo.issubset(draft["segments"]) or not redo.issubset(p.key for p in pieces))):
        raise Stale(STALE)
    if retry and (not draft or not redo
                  or any(draft["segments"].get(k, {}).get("status") != "failed" for k in redo)):
        raise Stale(STALE)
    known = dict(draft["segments"], **{s["key"]: s for s in draft["archive"]}) if draft else {}
    cache = pipeline.work_root(cfg) / "commentary" / "captions-v1"
    fresh: dict[str, dict] = {}         # pieces that are new or replaced
    notes: dict[str, dict] = {}         # pieces that stay: their voice was isolated again, or what went wrong
    waiting = []                        # isolated, still to be recognised
    heard: set[str] = set()             # the cuts of this selection: kept however old they are

    def failed(piece, old, exc, voice="", final=None, limit=None):
        """One piece that fails is named and can be tried again. Captions that exist are never the price."""
        reason = _reason(exc)
        if old is not None and (old.get("status") == "ok" or old.get("edited")):
            notes[piece.key] = {"error": reason}
        else:
            length = piece.end - piece.start
            fresh[piece.key] = _fresh_segment(piece, voice, length if final is None else final,
                                              length if limit is None else limit, "failed", [], reason)

    with tempfile.TemporaryDirectory(prefix="povforge-review-") as tmp:
        # cut_voice publishes a separate cache file. Only that verified file
        # goes into waiting, so the next cut can reuse the same staging path.
        staged = Path(tmp) / "voice.wav"
        for n, piece in enumerate(pieces, 1):
            if cancelled():
                raise Cancelled
            old = known.get(piece.key)
            asked = piece.key in redo
            if redo and not asked and old is not None:
                # A single-piece retry must not change another failed piece. Its voice
                # still belongs to the open draft and must survive cache housekeeping.
                if old.get("voice"):
                    heard.add(old["voice"])
                continue
            # What the user corrected is replaced only when they ask for it.
            worked = old is not None and bool(old.get("edited")) and not asked
            if old is not None and old.get("status") == "silent" and not asked:
                # Nobody spoke here the last time. Isolating is the slow part, so only a retry checks again.
                continue
            audio, length = _range(piece), piece.end - piece.start
            try:
                voice = alignment.voice_name(piece.start, length, broadcast=audio)
                found = voices.find(alignment.voices, voice) if voice else None
                if found is None:
                    step("voice", n, len(pieces))
                    ends = alignment.cut_voice(piece.round, piece.start, length, staged, broadcast=audio)
                    found = voices.find(alignment.voices, voice) if voice and ends else None
                    if ends is not None and found is None:
                        raise RuntimeError("无法保存提取的解说人声，请检查输出文件夹的可用空间。 "
                                           "Could not keep the isolated commentary. Check the output folder.")
            except (OSError, RuntimeError, ValueError) as exc:
                failed(piece, old, exc)
                continue
            if found is None:
                # Outside the broadcast, or nobody speaks: the piece keeps its game sound and no captions.
                if old is not None and (old["edited"] or old["status"] == "ok"):
                    notes[piece.key] = {"error": NO_VOICE}
                elif not worked and (asked or old is None or old.get("status") != "silent"):
                    fresh[piece.key] = _fresh_segment(piece, "", length, length, "silent", [])
                continue
            heard.add(voice)
            if asked or old is None or (old.get("status") == "failed" and not worked):
                waiting.append((n, piece, old, voice, found))
            else:
                # Isolated again after the work files were cleared, or an earlier retry had failed.
                note = {"voice": voice, **({"error": ""} if old.get("status") == "ok" else {})}
                if any(old.get(k) != v for k, v in note.items()):
                    notes[piece.key] = note
    # Release the demo, isolation sessions and unused draft rows before the
    # recogniser starts. The queued jobs only need their files and roster.
    players, voice_dir = alignment.players, alignment.voices
    meta = {"demo": demo, "source": alignment.source_key, "label": label or source, "language": language,
            "map": alignment.data.map_name if alignment.data is not None else "", "request": request}
    del alignment, draft, known
    engine_ready = False
    for n, piece, old, voice, (file, final, limit) in waiting:
        if cancelled():
            raise Cancelled
        # Use each warm entry as we find it. Avoid parsing every cached
        # transcript twice or holding an entire reel of recognition results.
        asked = piece.key in redo
        cached = None if engine_ready or asked else cached_speech(voice, language, players, cache)
        if not engine_ready and cached is None:
            step("engine", n, len(pieces))
            captions.ensure_ready(log)
            engine_ready = True
            if cancelled():
                raise Cancelled
        step("speech", n, len(pieces))
        try:
            if cached is None:
                rows = speech(file, voice, language, players, cache, log, asked, cancelled)
            else:
                log(_REUSED)
                rows = cached
            lines = _ai_rows(captions.lines(rows, limit, players), limit)
            fresh[piece.key] = _fresh_segment(piece, voice, final, limit, "ok", lines)
            log(f"R{piece.round} · {len(lines)} 条解说字幕 / commentary captions")
        except (OSError, RuntimeError, ValueError) as exc:
            # The voice is there: the piece can be listened to and captioned by hand, or tried again.
            failed(piece, old, exc, voice, final, limit)
    if cancelled():
        raise Cancelled
    voices.prune(voice_dir, heard)
    step("save", len(pieces), len(pieces))
    if cancelled():
        raise Cancelled
    return store.merge(name, meta, pieces, fresh, redo, notes, expected_revision=expected_revision,
                       retry=retry, cancelled=cancelled)


def _range(piece: Piece):
    from .cuts import BroadcastRange
    return BroadcastRange(piece.start, piece.end, piece.respawn_at, piece.result_at)


# --- listening and looking ----------------------------------------------------------------------

def voice_file(work: Path, segment: dict) -> Path | None:
    """The isolated cut of one piece, if it is still among the work files."""
    try:
        found = voices.find(Path(work) / "commentary" / "voices-v1", segment.get("voice") or "")
    except ValueError:
        return None
    return found[0] if found else None


def peaks(file: Path, per_second: int = 50, limit: int = 8000) -> list[int]:
    """Loudness of a cut for a waveform: 0–100 per slice, never the samples themselves."""
    import numpy as np
    from .voice import RATE
    with wave.open(str(file), "rb") as stream:
        if (stream.getframerate(), stream.getsampwidth(), stream.getnchannels()) != (RATE, 2, 1):
            raise ValueError("Unexpected voice format.")
        frames = stream.getnframes()
        if not frames:
            return []
        count = max(1, min(limit, math.ceil(frames / RATE * per_second)))
        size = math.ceil(frames / count)
        maxima = np.zeros(count, dtype=np.float32)
        batch = 8 * RATE
        for offset in range(0, frames, batch):
            n = min(batch, frames - offset)
            data = np.frombuffer(stream.readframes(n), "<i2")
            if len(data) != n:
                raise ValueError("Incomplete voice track.")
            # Convert before taking the absolute value so -32768 stays loud.
            samples = np.abs(data, dtype=np.float32)
            index, used = divmod(offset, size)
            if used:  # the previous batch ended partway through this slice
                take = min(size - used, n)
                maxima[index] = max(maxima[index], samples[:take].max())
                samples = samples[take:]
                index += 1
            if len(samples):
                peaks = np.maximum.reduceat(samples, np.arange(0, len(samples), size))
                maxima[index:index + len(peaks)] = peaks
    level = np.sqrt(maxima / 32768)
    return [int(v) for v in np.rint(np.clip(level, 0, 1) * 100)]


def render_preview(text: str, style, ffmpeg: str, folder: Path, *, size=(1280, 720),
                   frame: tuple[Path, float] | None = None) -> tuple[bytes, int]:
    """One caption drawn by the same subtitle writer and FFmpeg filter as the final video.
    Returns the PNG and how much the line was narrowed to fit (100 = not at all)."""
    import subprocess
    from .. import lyrics, media
    from .style import fit_scale, normalize_style

    text = reviewed.clean_text(text)
    look = normalize_style(style)
    folder.mkdir(parents=True, exist_ok=True)
    scale = fit_scale(lyrics._escape_text(text), look["font"], look["size"], 1.78 * round(540 * size[0] / size[1]))
    lines = [lyrics.Line(0., 5., lyrics.Cue(0, text))] if text else []
    caption = lyrics.ass_filter(lines, folder, size, spoken=True, style=look)
    grid = f"scale={size[0]}:{size[1]}:force_original_aspect_ratio=decrease,pad={size[0]}:{size[1]}:(ow-iw)/2:(oh-ih)/2"
    if frame is not None:
        source = [*media.LOCAL_INPUT, "-ss", f"{max(0., frame[1]):.3f}", "-i", str(frame[0])]
    else:
        source = ["-f", "lavfi", "-i", f"color=c=0x202830:s={size[0]}x{size[1]}:d=1"]
    target = folder / "preview.png"
    command = [ffmpeg, "-nostdin", "-v", "error", "-y", *source, "-vf", ",".join(f for f in (grid, caption) if f),
               "-frames:v", "1", "-an", "-c:v", "png", "-f", "image2", str(target)]
    try:
        subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       check=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return target.read_bytes(), scale
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError("无法生成字幕预览。 Could not render the caption preview.") from None
