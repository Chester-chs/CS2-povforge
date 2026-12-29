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
from . import captions, cuts, pauses, ranges, voices
from .audio import validate_broadcast
from .inputs import resolve_video
from .match import Match, match_round
from .model import DemoRound, Timeline
from .reviewed import MISMATCH, START_SLACK, Reviewed
from .scan import Reader
from .source import build_timeline
from .style import normalize_style
from .voice import IncompleteAudio, VoiceExtractor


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
    reviewed: Reviewed | None = None    # proofread captions: the recogniser is not asked again
    source_key: str = ""                # which broadcast, as a proofread caption set names it
    identity: str = ""                  # of the broadcast file, for cuts that were already isolated
    voices: Path | None = None
    used: set[str] = field(default_factory=set)     # the kept cuts this run read or wrote
    planned: tuple[cuts.BroadcastRange, ...] = ()  # before a late first frame moved the in-point

    def planned_cuts(self, items):
        """Every piece of the finished video in order, on the broadcast clock, before anything is recorded."""
        for index, item in enumerate(items):
            selection = self.selections.get(item)
            if selection is not None:
                for tick, audio, ticks in selection.cuts():
                    yield index, item, selection, tick, audio, ticks

    def _look(self, at: float, length: float, tail: float | None, broadcast) -> float:
        # Keep a short guard past the allowed edit to distinguish a breath
        # from a pause caused only by the end of the decoded file.
        if broadcast and (broadcast.respawn_at is not None or broadcast.result_at is not None):
            return max(0., min(.4, self.duration - at - length))
        return 0. if tail is None else max(0., min(tail + .4, self.duration - at - length))

    def voice_name(self, at: float, length: float, *, tail: float | None = None,
                   broadcast: cuts.BroadcastRange | None = None) -> str:
        """Where the isolated cut is kept, or '' when cuts are not kept."""
        if self.voices is None or not self.identity:
            return ""
        return voices.key(self.identity, at, length, self._look(at, length, tail, broadcast), tail, broadcast)

    def cut_voice(self, number: int, at: float, length: float, voice: Path, *, tail: float | None = None,
                  broadcast: cuts.BroadcastRange | None = None) -> tuple[float, float] | None:
        """Isolate one cut and close it at a speech pause: where its picture and its speech end."""
        if not 0 <= at < at + length <= self.duration + 1e-6:
            return None
        look = self._look(at, length, tail, broadcast)
        stored = self.voice_name(at, length, tail=tail, broadcast=broadcast)
        if stored:
            self.used.add(stored)
            # The same samples were isolated for proofreading, or for an earlier take of this cut.
            ends = voices.fetch(self.voices, stored, voice)
            if ends is not None:
                self.log(f"R{number} · 复用已提取的解说人声 / reusing the isolated commentary")
                return ends
        try:
            try:
                self.extractor.extract(self.source, at, length + look, voice)
            except ValueError:
                # Some local recordings end their audio before the last video frame.
                if not look:
                    raise
                self.extractor.extract(self.source, at, length, voice)
        except IncompleteAudio:
            raise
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
        if stored:
            voices.store(self.voices, stored, voice, final, spoken_end)
        return final, spoken_end

    def _original(self, piece, broadcast):
        """Undo only Selection.from_recorded_start, never a change to an edit or a weapon boundary."""
        if broadcast and piece is not None and 0 <= piece < len(self.planned):
            planned = self.planned[piece]
            delta = broadcast.start - planned.start

            def shifted(expected, actual):
                if expected is None or actual is None:
                    return actual == expected
                return abs(actual - max(0., expected - delta)) < 1e-6

            if (0 < delta <= START_SLACK and abs(planned.end - broadcast.end) < 1e-6
                    and shifted(planned.result_at, broadcast.result_at)
                    and shifted(planned.respawn_at, broadcast.respawn_at)):
                return planned, delta
        return broadcast, 0.

    def for_cut(self, number: int, tick: float, length: float, folder: Path, size: tuple[int, int],
                *, tail: float | None = None, broadcast: cuts.BroadcastRange | None = None,
                piece: int | None = None) -> Soundtrack | None:
        """None requests exact extraction. A zero tail locks the picture but still finds a speech exit.
        ``piece`` is the cut's place in the finished video, which names its proofread captions."""
        if number not in self.offsets:
            return None
        freeze, base = self.offsets[number]
        at = base + (tick - freeze) / self.rate
        if broadcast:
            if (not math.isclose(at, broadcast.start, abs_tol=1e-5)
                    or not math.isclose(length, broadcast.duration, abs_tol=1e-5)):
                raise ValueError("解说与画面时间不符。 Broadcast and picture ranges differ.")
            at, length = broadcast.start, broadcast.duration
        if self.reviewed is not None:
            if piece is None:
                raise ValueError(MISMATCH)
            if self.reviewed.for_interval(piece, at, length).silent:
                return None  # the user confirmed a game-only piece, not another isolation attempt
        # A late first frame changes the samples mixed into this take, never the recogniser's
        # input. Isolate the planned interval once and trim only the copy for this export.
        original, delay = self._original(piece, broadcast)
        voice = folder / "voice.wav"
        samples = folder / "planned.wav" if delay else voice
        source_start, source_length = (original.start, original.duration) if original else (at, length)
        ends = self.cut_voice(number, source_start, source_length, samples, tail=tail, broadcast=original)
        if ends is None:
            return None
        final, spoken_end = ends
        if delay:
            if final <= delay or not voices.trim_start(samples, voice, delay):
                raise ValueError("无法同步解说人声。 Could not align the commentary with the first frame.")
            final -= delay
            spoken_end = max(0., spoken_end - delay)
        subtitle_filter = ""
        if self.subtitles != "off":
            if self.reviewed is not None:
                # The user already read and corrected these. Recognising again would undo that.
                lines = self.reviewed.lines(piece, at, length, spoken_end)
                self.log(f"R{number} · 使用已确认的 {len(lines)} 条字幕 / proofread captions")
                missing, short = self.reviewed.lost(piece, at, length, spoken_end)
                if missing or short:
                    # The video is still made. What it could not show as confirmed is named, never hidden.
                    self.log(_lost_note(number, missing, short))
            else:
                if original and piece is not None and self.voices is not None and self.identity:
                    from . import review
                    name = self.voice_name(source_start, source_length, tail=tail, broadcast=original)
                    heard = review.speech(samples, name, self.subtitles, self.players,
                                          self.voices.parent / "captions-v1", self.log, False)
                    lines = captions.lines(heard, spoken_end, self.players, delay=delay)
                else:
                    lines = captions.recognize(voice, spoken_end, self.subtitles, self.players, self.log)
                self.log(f"R{number} · {len(lines)} 条解说字幕 / commentary captions")
            subtitle_filter = lyrics.ass_filter(lines, folder, size, spoken=True, style=self.style)
        return Soundtrack(voice, subtitle_filter, final - length)


def _lost_note(number: int, missing: list[str], short: list[str]) -> str:
    """One line for the task log: the confirmed captions a recorded piece could not show as confirmed."""
    def named(texts):
        return "".join(f"「{text}」" for text in texts[:20]) + (f" …(+{len(texts) - 20})" if len(texts) > 20 else "")

    told = []
    if missing:
        told.append(f"未显示 / not shown: {named(missing)}")
    if short:
        told.append(f"被缩短 / shortened: {named(short)}")
    return (f"R{number} · 警告：这个片段有 {len(missing)} 条已确认的字幕未能显示，{len(short)} 条被缩短超过 "
            f"{START_SLACK:g} 秒（录制的片段起点或解说结束处与校对时不同）。 "
            f"Warning: in this piece {len(missing)} confirmed caption(s) could not be shown and {len(short)} "
            f"lost more than {START_SLACK:g} s. " + "; ".join(told))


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


def source_key(source: str, movie: Path, identity: str = "") -> str:
    """Name the broadcast in a way that survives clearing the work files and downloading it again."""
    if source.strip().lower().startswith("https://"):
        return "bilibili:" + movie.stem        # BV id and episode, as resolve_video names the download
    return "file:" + (identity or _identity(movie))


def prepare_reel(cfg, items, source: str, log, *, subtitles="auto", style=None,
                 reviewed: Reviewed | None = None) -> Alignment:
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
    from ..gui.prefs import app_dir
    extractor = VoiceExtractor(cfg.compose.ffmpeg, app_dir() / "models", log)
    try:
        identity = _identity(movie)
    except OSError:
        identity = ""       # nothing is kept or reused for a broadcast that cannot be read
    alignment = Alignment(movie, duration, timeline.tickrate, offsets, extractor, log, subtitles,
                          timeline.players, style, selections=selections, data=data,
                          reviewed=reviewed if subtitles != "off" else None,
                          source_key=source_key(source, movie, identity) if identity else "",
                          identity=identity, voices=cache / "voices-v1")
    alignment.planned = tuple(audio for *_, audio, _ in alignment.planned_cuts(items))
    if subtitles != "off" and reviewed is None:
        from . import review
        for audio in alignment.planned:
            name = alignment.voice_name(audio.start, audio.duration, broadcast=audio)
            if review.cached_speech(name, subtitles, timeline.players, cache / "captions-v1") is None:
                captions.ensure_ready(log)  # a missing component must be found before recording
                break
    return alignment
