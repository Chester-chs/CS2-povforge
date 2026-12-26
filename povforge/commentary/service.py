"""Match before recording. Mix only on the final, measured POV cut clock."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from collections.abc import Callable
import hashlib
import json
import math
from pathlib import Path

from .. import demo, lyrics, media, pipeline
from ..fsutil import atomic_write_text
from . import captions
from .audio import validate_broadcast
from .inputs import resolve_video
from .match import Match, match_round
from .model import DemoRound, Timeline
from .scan import Reader
from .source import build_timeline
from .voice import VoiceExtractor


def _identity(path: Path) -> str:
    st = path.stat()
    fields = (str(path.resolve()), st.st_size, st.st_mtime_ns)
    digest = hashlib.sha256(json.dumps(fields).encode())
    with path.open("rb") as stream:
        digest.update(stream.read(65536))
        stream.seek(max(0, st.st_size - 65536))
        digest.update(stream.read(65536))
    return digest.hexdigest()


def _cached(file: Path, r: DemoRound, duration: float) -> Match | None:
    try:
        if file.stat().st_size > 8192:
            return None
        row = json.loads(file.read_text(encoding="utf-8"))
        pairs = tuple(tuple(p) for p in row["pairs"])
        if (not pairs or len(set(pairs)) != len(pairs) or type(row["clocks"]) is not int
                or row["clocks"] < (4 if len(pairs) == 1 else 2) or type(row["offset"]) not in (int, float)
                or not set(pairs) <= {(k.attacker, k.victim) for k in r.kills}
                or not -r.duration < row["offset"] < duration):
            return None
        if type(row["transitions"]) is not int or not 0 <= row["transitions"] <= 3:
            return None
        return Match(float(row["offset"]), row["clocks"], pairs, row["transitions"])
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        return None


def _locate(cfg, timeline: Timeline, requested: set[int], path: Path, cache: Path, log):
    ffmpeg = cfg.compose.ffmpeg
    validate_broadcast(path, ffmpeg)
    duration = media.probe(path, ffmpeg, local_only=True).duration
    if not math.isfinite(duration) or not 0 < duration <= 86400:
        raise ValueError("请选择时长有效且不超过 24 小时的录像。 Invalid broadcast duration.")
    identity = _identity(path)
    folder = cache / "alignment-v1" / identity
    hits, reader, board = {}, None, None
    for r in timeline.rounds:
        if r.number not in requested:
            continue
        # Windows vary with the selected player. The full-round evidence does not.
        signature = json.dumps([timeline.map_name, timeline.players, r.freeze_tick,
                                r.duration, r.score, [asdict(k) for k in r.kills]])
        file = folder / f"r{r.number}-{hashlib.sha256(signature.encode()).hexdigest()[:24]}.json"
        match = _cached(file, r, duration)
        if not match:
            if reader is None:
                reader = Reader(path, ffmpeg, timeline.players)
                board = reader.scoreboard(duration, folder / "clock.json", log)
            match = match_round(r, board, reader, duration)
            if match:
                atomic_write_text(file, json.dumps(asdict(match), allow_nan=False))
        if match:
            hits[r.number] = match
            log(f"R{r.number} · {match.offset:.3f}s · {len(match.pairs)} kills / {match.clocks} clock readings")
        else:
            log(f"R{r.number} 未能可靠配对。 No reliable broadcast match.")
    if _identity(path) != identity:
        raise ValueError("The broadcast changed during analysis. Please retry.")
    # The cut order may be arbitrary, but live rounds must move forward in the source.
    order = sorted(hits)
    invalid = {n for a, b in zip(order, order[1:]) if hits[a].offset >= hits[b].offset for n in (a, b)}
    return {n: hit for n, hit in hits.items() if n not in invalid}, duration


def _read(cfg, source, player=None, rounds=None):
    path = demo.unpack_demo(source, pipeline.work_root(cfg) / "demos")
    data = demo.load_demo(path)
    sides = demo.round_sides(path, data.rounds)
    return build_timeline(data, sides, player=player, rounds=rounds)


def _timecode(t: float) -> str:
    seconds, ms = divmod(round(t * 1000), 1000)
    minutes, sec = divmod(seconds, 60)
    return f"{minutes // 60:02}:{minutes % 60:02}:{sec:02}.{ms:03}"


def _report(timeline, hits, duration):
    clips = []
    for r in timeline.rounds:
        hit = hits.get(r.number)
        for w in r.windows:
            row = {"round": r.number, "player": w.player, "matched": False,
                   "demo_start_tick": r.freeze_tick + round(w.start * timeline.tickrate),
                   "demo_end_tick": r.freeze_tick + round(w.end * timeline.tickrate)}
            if hit and 0 <= hit.offset + w.start < hit.offset + w.end <= duration:
                start, end = hit.offset + w.start, hit.offset + w.end
                row.update(matched=True, start=round(start, 3), end=round(end, 3),
                           start_time=_timecode(start), end_time=_timecode(end),
                           clock_readings=hit.clocks, clock_transitions=hit.transitions, confirmed_kills=hit.pairs)
            else:
                row["reason"] = "outside_video" if hit else "insufficient_or_ambiguous_evidence"
            clips.append(row)
    return {"map": timeline.map_name, "tickrate": timeline.tickrate, "total": len(clips),
            "matched": sum(c["matched"] for c in clips), "clips": clips}


def analyze(cfg, demo, source, *, player=None, rounds=None, log=print):
    """Report planned highlights without opening CS2 or running a voice model."""
    timeline = _read(cfg, demo, player, rounds)
    selected = {r.number for r in timeline.rounds if r.windows}
    if not selected:
        return _report(timeline, {}, 0)
    cache = pipeline.work_root(cfg) / "commentary"
    path = resolve_video(source, Path(demo), cache / "broadcasts", cfg.compose.ffmpeg, log)
    hits, duration = _locate(cfg, timeline, selected, path, cache, log)
    return _report(timeline, hits, duration)


@dataclass(frozen=True)
class Soundtrack:
    audio: Path
    subtitle_filter: str


@dataclass
class Alignment:
    source: Path
    duration: float
    rate: float
    offsets: dict[int, tuple[int, float]]
    extractor: VoiceExtractor
    log: Callable[[str], None]
    subtitles: str = "auto"
    players: tuple[str, ...] = ()

    def for_cut(self, number: int, tick: float, length: float, folder: Path, size: tuple[int, int]) -> Soundtrack | None:
        """Align audio and text to the same source window, before the first video encode."""
        if number not in self.offsets:
            return None
        freeze, base = self.offsets[number]
        at = base + (tick - freeze) / self.rate
        if not 0 <= at < at + length <= self.duration:
            return None
        voice = folder / "voice.wav"
        try:
            self.extractor.extract(self.source, at, length, voice)
        except ValueError as exc:
            self.log(str(exc))
            return None
        subtitle_filter = ""
        if self.subtitles != "off":
            lines = captions.recognize(voice, length, self.subtitles, self.players, self.log)
            subtitle_filter = lyrics.ass_filter(lines, folder, size, spoken=True)
            self.log(f"R{number} · {len(lines)} 条解说字幕 / commentary captions")
        return Soundtrack(voice, subtitle_filter)


def prepare_reel(cfg, items, source: str, log, *, subtitles="auto") -> Alignment:
    captions.language(subtitles)
    path = Path(items[0].demo)
    cache = pipeline.work_root(cfg) / "commentary"
    selected = {it.round for it in items}
    timeline = _read(cfg, path, rounds=selected)
    movie = resolve_video(source, path, cache / "broadcasts", cfg.compose.ffmpeg, log)
    hits, duration = _locate(cfg, timeline, selected, movie, cache, log)
    if not hits:
        raise ValueError("录像和所选回合未能可靠配对，请检查地图或分集。 No matching rounds found.")
    if subtitles != "off":
        captions.ensure_ready(log)
    offsets = {r.number: (r.freeze_tick, hits[r.number].offset) for r in timeline.rounds if r.number in hits}
    from ..gui.prefs import app_dir
    extractor = VoiceExtractor(cfg.compose.ffmpeg, app_dir() / "models", log)
    return Alignment(movie, duration, timeline.tickrate, offsets, extractor, log, subtitles, timeline.players)
