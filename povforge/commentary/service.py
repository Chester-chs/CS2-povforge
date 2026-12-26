"""Match before recording. Mix only on the final, measured POV cut clock."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from collections.abc import Callable
import hashlib
import json
import math
from pathlib import Path

from .. import demo, lyrics, pipeline
from ..fsutil import atomic_write_text
from . import captions, cuts, pauses, ranges
from .audio import validate_broadcast
from .inputs import resolve_video
from .match import Match, match_round
from .model import DemoRound, Timeline
from .scan import Reader
from .source import build_timeline
from .style import normalize_style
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
    duration = validate_broadcast(path, ffmpeg)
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
    return build_timeline(data, sides, player=player, rounds=rounds), data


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
    timeline, _ = _read(cfg, demo, player, rounds)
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
    extra: float = 0.  # positive for a normal extension, negative for an earlier outro pause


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
    style: dict | None = None
    clocks: dict[tuple[str, int], cuts.RoundClock] = field(default_factory=dict)
    selections: dict = field(default_factory=dict)
    data: demo.DemoData | None = None

    def for_cut(self, number: int, tick: float, length: float, folder: Path, size: tuple[int, int],
                *, tail: float | None = None, broadcast: cuts.BroadcastRange | None = None) -> Soundtrack | None:
        """None requests exact extraction. A zero tail locks the picture but still finds a speech exit."""
        if number not in self.offsets:
            return None
        freeze, base = self.offsets[number]
        at = base + (tick - freeze) / self.rate
        if broadcast:
            if (not math.isclose(at, broadcast.start, abs_tol=1e-5)
                    or not math.isclose(length, broadcast.duration, abs_tol=1e-5)):
                raise ValueError("解说与画面时间不符。 Broadcast and picture ranges differ.")
            at, length = broadcast.start, broadcast.duration
        if not 0 <= at < at + length <= self.duration + 1e-6:
            return None
        voice = folder / "voice.wav"
        # Keep a short guard past the allowed edit to distinguish a breath
        # from a pause caused only by the end of the decoded file.
        if broadcast and (broadcast.respawn_at is not None or broadcast.result_at is not None):
            look = max(0., min(.4, self.duration - at - length))
        else:
            look = 0. if tail is None else max(0., min(tail + .4, self.duration - at - length))
        try:
            try:
                self.extractor.extract(self.source, at, length + look, voice)
            except ValueError:
                # Some local recordings end their audio before the last video frame.
                if not look:
                    raise
                self.extractor.extract(self.source, at, length, voice)
        except ValueError as exc:
            self.log(str(exc))
            return None
        final, spoken_end = length, length
        if broadcast and broadcast.result_at is not None:
            final, spoken_end = pauses.finish_round(voice, length, earliest=min(broadcast.result_at, length))
            self.log(f"R{number} · 完整回合解说收尾 / commentary ends at {_timecode(at + final)}")
        elif broadcast and broadcast.respawn_at is not None:
            final, spoken_end = pauses.finish_outro(voice, length, earliest=broadcast.respawn_at)
            self.log(f"R{number} · 复活后保留 {final - broadcast.respawn_at:.2f} 秒解说 / "
                     f"commentary ends at {_timecode(at + final)}")
        elif tail is not None and not broadcast:
            final, spoken_end = pauses.finish(voice, length, tail)
            if final > length + .01:
                self.log(f"R{number} · 等解说停顿，延长 {final - length:.2f} 秒 / extended to a speech pause")
            elif spoken_end < length - .05:
                self.log(f"R{number} · 解说提前 {length - spoken_end:.2f} 秒在停顿处结束 / voice ends before the cut")
        subtitle_filter = ""
        if self.subtitles != "off":
            lines = captions.recognize(voice, spoken_end, self.subtitles, self.players, self.log)
            subtitle_filter = lyrics.ass_filter(lines, folder, size, spoken=True, style=self.style)
            self.log(f"R{number} · {len(lines)} 条解说字幕 / commentary captions")
        return Soundtrack(voice, subtitle_filter, final - length)


class _NoMatchingKills(ValueError):
    def __init__(self):
        super().__init__("所选解说范围内没有符合武器和击杀类型的第一视角击杀。 "
                         "No first-person kills match the selected weapon and kill type in these ranges.")


def preview_windows(cfg, items, source: str, log) -> list[dict]:
    """Report the exact matched weapon cuts without recording or transcribing."""
    if not items:
        return []
    try:
        alignment = prepare_reel(cfg, items, source, log, subtitles="off")
    except _NoMatchingKills:
        return []
    result = []
    for index, item in enumerate(items):
        selection = alignment.selections.get(item)
        if selection is not None:
            for _, audio, ticks in selection.cuts():
                result.append({"index": index, "seconds": audio.duration, "ticks": list(ticks or ())})
    return result


def prepare_reel(cfg, items, source: str, log, *, subtitles="auto", style=None) -> Alignment:
    captions.language(subtitles)
    style = normalize_style(style)
    path = Path(items[0].demo)
    cache = pipeline.work_root(cfg) / "commentary"
    selected = {n for it in items for n in range(it.round, it.last_round + 1)}
    timeline, data = _read(cfg, path, rounds=selected)
    windows = {item: ranges.game_window(data, item, cfg) for item in items}
    # Game-clock misses are known before opening a broadcast. Absolute VOD
    # marks must first be mapped to the Demo via their chosen anchor round.
    windows = {item: win for item, win in windows.items() if win is None or win.weapon_cuts != ()}
    if not windows:
        raise _NoMatchingKills()
    selected = {n for it in windows for n in range(it.round, it.last_round + 1)}
    freezes = {r.number: r.freeze_end_tick for r in data.rounds}
    movie = resolve_video(source, path, cache / "broadcasts", cfg.compose.ffmpeg, log)
    hits, duration = _locate(cfg, timeline, selected, movie, cache, log)
    selections, offsets, checks = {}, {}, {}

    def base(n):
        return hits[n].offset - freezes[n] / data.tickrate

    # Match the first known live clock in each run. A round with no useful
    # kill feed can still be located between two consistent neighbouring clocks.
    for item, window in windows.items():
        inside = set(range(item.round, item.last_round + 1))
        matched = sorted(inside & hits.keys())
        if not matched:
            neighbours = {item.round - 1, item.last_round + 1} & freezes.keys()
            if len(neighbours) == 2:
                found, _ = _locate(cfg, timeline, neighbours, movie, cache, log)
                hits.update(found)
                if neighbours <= hits.keys():
                    matched = sorted(neighbours)
        if not matched:
            raise ValueError(f"第 {item.round} 回合缺少可靠的解说匹配，请核对地图和分集。 "
                             f"No reliable commentary match for round {item.round}.")
        # Repeated visits to an unrecognised round may find different neighbour
        # clocks. Use a single calibration for that anchor on every later cut.
        if item.round in offsets:
            freeze, offset = offsets[item.round]
            shift = offset - freeze / data.tickrate
        else:
            shift = base(matched[0])
            offset = shift + freezes[item.round] / data.tickrate
        selection = ranges.plan_selection(data, item, window, offset, duration)
        if selection.weapon_cuts == ():
            continue
        offsets[item.round] = (freezes[item.round], offset)
        selections[item] = selection
        # Check the rounds actually crossed by an absolute selection, not
        # the extra second of non-exported camera padding on either side.
        left = selection.tick
        right = left + selection.audio.duration * data.tickrate
        chapters = selection.plan.continuous_rounds
        ends = [r.start_tick for r in chapters[1:]] + [selection.plan.segments[0].end_tick]
        covered = {r.round_number for r, stop in zip(chapters, ends)
                   if left < stop and r.start_tick < right}
        checks[item] = (shift, covered | set(matched))

    if not selections:
        raise _NoMatchingKills()
    extra = set().union(*(numbers for _, numbers in checks.values())) - selected - hits.keys()
    if extra:
        found, _ = _locate(cfg, timeline, extra, movie, cache, log)
        hits.update(found)
    for item, (shift, numbers) in checks.items():
        # A cut in the supplied broadcast cannot be represented as a single
        # continuous POV. Fail before capture rather than letting voices drift.
        if any(abs(base(n) - shift) > .75 for n in numbers & hits.keys()):
            raise ValueError(f"第 {item.round} 回合附近的录播时间有跳变，请按回合分开选段或换用连续录播。 "
                             "The broadcast clock jumps across this selection. Choose a continuous recording.")
        audio = selections[item].audio
        log(f"R{item.round}–R{item.last_round} · {_timecode(audio.start)} – {_timecode(audio.end)}")
    if subtitles != "off":
        captions.ensure_ready(log)
    from ..gui.prefs import app_dir
    extractor = VoiceExtractor(cfg.compose.ffmpeg, app_dir() / "models", log)
    return Alignment(movie, duration, timeline.tickrate, offsets, extractor, log, subtitles,
                     timeline.players, style, selections=selections, data=data)
