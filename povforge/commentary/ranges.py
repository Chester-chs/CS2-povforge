"""Record a chosen stretch of commentary on the matching, uninterrupted Demo clock."""
from __future__ import annotations

from dataclasses import dataclass, replace
import hashlib
import json
import math
from pathlib import Path

from .. import cut_rules, demo, hlae, pipeline, video_index
from ..fsutil import atomic_write_text
from ..media import probe
from ..model import MatchRound, Plan, Segment
from ..planner import continuous_match, match_round_starts, round_picture_stop
from ..reel_events import first_person_kills, select_kills
from .cuts import BroadcastRange
from .inputs import _check_cache_path


def _tick(value):
    """Avoid moving an exact integer event outside a half-open interval by float noise."""
    nearest = round(value)
    return nearest if abs(value - nearest) < 1e-6 else value


@dataclass(frozen=True)
class WeaponWindow:
    """Half-open Demo interval. Several enemies can be killed on the same tick."""
    first: float
    last: float
    ticks: tuple[int, ...]


def weapon_windows(data, item, first, last) -> tuple[WeaponWindow, ...] | None:
    """Intersect one game or broadcast selection with this player's live frags."""
    if not item.weapons:
        return None
    rate = data.tickrate
    parts = []
    for r, entry in zip(data.rounds, match_round_starts(data)):
        stop = demo.event_round_end(data, r)
        if first >= stop or last <= r.freeze_end_tick:
            continue
        # Determine deaths and barriers on the full round, even if a manual
        # opening is after the player died or just after a different weapon.
        deaths = sorted((d for d in data.deaths if r.freeze_end_tick <= d.tick < stop),
                        key=lambda d: d.tick)
        live = [d for d in first_person_kills(deaths) if d.attacker_steamid == item.steamid]
        matches, excluded = select_kills([item], live, deaths, None)
        chosen = [d for d in matches if first <= d.tick < last]
        if not chosen:
            continue
        # An explicit ending during the next buy is still this round's
        # commentary. Do not include an unselected next live round.
        buy_end = demo.next_buy_end(data, r, stop)
        if (item.broadcast_cut or item.keep_outro) and buy_end is not None and stop < last <= buy_end:
            stop = last
        for group in cut_rules.weapon_groups(chosen, excluded):
            ticks = tuple(d.tick for d in group)
            left, right = cut_rules.weapon_bounds(ticks[0], ticks[-1], excluded, rate)
            a, b = max(first, entry), min(last, stop)
            if left is not None:
                a = max(a, left, ticks[0] - round(cut_rules.ROUND_LEAD * rate))
            if right is not None:
                b = min(b, right, ticks[-1] + max(1, round(cut_rules.AFTER * rate)))
            if parts and parts[-1].last == a:
                previous = parts.pop()
                a, ticks = previous.first, previous.ticks + ticks
            parts.append(WeaponWindow(a, b, ticks))
    return tuple(parts)


@dataclass
class Selection:
    audio: BroadcastRange
    tick: float
    plan: Plan
    automatic_start: bool = False
    weapon_cuts: tuple[WeaponWindow, ...] | None = None

    def _audio_after(self, delay):
        """Keep absolute pause-search boundaries when clipping the start."""
        def earlier(seconds):
            return None if seconds is None else max(0., seconds - delay)
        return replace(self.audio, start=self.audio.start + delay,
                       respawn_at=earlier(self.audio.respawn_at), result_at=earlier(self.audio.result_at))

    def cuts(self):
        """Derive every cut directly from the calibrated clock of the original take."""
        if self.weapon_cuts is None:
            yield self.tick, self.audio, None
            return
        rate = self.plan.tickrate
        for window in self.weapon_cuts:
            tick = max(window.first, self.tick)
            if tick > window.ticks[0]:
                raise ValueError("录制错过了选中的击杀。 Recording missed a selected kill.")
            shift = (tick - self.tick) / rate
            end = self.audio.start + (window.last - self.tick) / rate
            if end < self.audio.end - 1e-8:
                # A weapon barrier is final. No pause search, hold or trailing speech.
                audio = BroadcastRange(self.audio.start + shift, end)
            else:
                # Only the original last edge may still end at a speech pause.
                audio = self._audio_after(shift)
            yield tick, audio, window.ticks

    def from_recorded_start(self, origin: float, fps: float) -> Selection:
        """Keep a legal late first frame in sync with audio, chapters and keys."""
        rate = self.plan.tickrate
        delay = (origin - self.tick) / rate
        if delay <= 0 or not self.automatic_start:
            return self
        if (origin > self.plan.segments[0].start_tick + math.ceil(2 * rate / fps)
                or delay >= self.audio.duration):
            raise ValueError("录制错过了回合开头。 Recording missed the round opening.")
        return replace(self, audio=self._audio_after(delay), tick=origin)


def group_rounds(items):
    """Coalesce neighbours in presentation order. Never reorder a deliberate drag."""
    result = []
    previous_explicit = False
    for item in items:
        prev = result[-1] if result else None
        # A filtered preview can drop an intervening selection. Do not turn
        # two already aligned windows into one new broadcast clock on submit.
        explicit = bool(item.weapons) and item.end_round is not None
        if (prev and not previous_explicit and not explicit and prev.last_round + 1 == item.round
                and (prev.demo, prev.steamid) == (item.demo, item.steamid)
                and (prev.weapons, prev.traits) == (item.weapons, item.traits)
                and not prev.broadcast_cut and not item.broadcast_cut
                and prev.cut_end is None and not prev.keep_outro and item.cut_start is None):
            result[-1] = replace(prev, end_round=item.last_round, cut_end=item.cut_end,
                                 keep_outro=item.keep_outro, outro_seconds=item.outro_seconds)
        else:
            result.append(item)
        previous_explicit = explicit
    return result


@dataclass(frozen=True)
class GameWindow:
    first: float
    last: float
    respawn: int | None = None
    feedback: int | None = None
    weapon_cuts: tuple[WeaponWindow, ...] | None = None


def game_window(data, item, cfg) -> GameWindow | None:
    """Manual times refer to the first and last freeze ends. Blank means a full round."""
    by_n = {r.number: (r, start) for r, start in zip(data.rounds, match_round_starts(data))}
    numbers = range(item.round, item.last_round + 1)
    if (not all(n in by_n for n in numbers)
            or not any(p.steamid == item.steamid for p in data.players)):
        raise ValueError(f"未找到选手或回合。 Missing player or round {item.round}.")
    if item.broadcast_cut:
        return None
    first_round, entry = by_n[item.round]
    last_round, _ = by_n[item.last_round]
    rate = data.tickrate
    first_stop = demo.event_round_end(data, first_round)
    respawn = demo.event_round_end(data, last_round)
    events = [d for d in data.deaths if last_round.freeze_end_tick <= d.tick < respawn]
    final = last_round == data.rounds[-1]
    stop = round_picture_stop(last_round, respawn, events, rate, final=final,
                              post_round=cfg.plan.post_round_seconds)
    first = entry if item.cut_start is None else first_round.freeze_end_tick + item.cut_start * rate
    last = stop if item.cut_end is None else last_round.freeze_end_tick + item.cut_end * rate
    if first >= first_stop or last > stop + 1e-6:
        raise ValueError(f"请检查首尾回合的起止时间。 Round {item.round}: time outside the chosen rounds.")
    outro = feedback = None
    if item.keep_outro:
        live = demo.next_buy_end(data, last_round, respawn)
        if live is None:
            raise ValueError("没有下一回合的购买阶段。 No following buy phase.")
        if item.outro_seconds is None:
            last, outro = live, respawn
        else:
            last = respawn + item.outro_seconds * rate
            if last > live + 1e-6:
                raise ValueError(f"复活后最多可保留 {(live - respawn) / rate:g} 秒。 "
                                 "The selected time exceeds the next buy phase.")
            last = min(last, live)
    elif item.cut_end is None:
        # Never display the next spawn in an ordinary cut. Retain the result
        # and late exit kills before looking for a speech pause at this one join.
        event = max([last_round.end_tick, *(d.tick for d in events)])
        if not final:
            last = max(event + 1, stop - max(2, math.ceil(rate / cfg.record.fps)))
            last = min(stop, last)
        feedback = min(last, max(event + round(.5 * rate), first + .25 * rate))
    if last - first < .25 * rate - 1e-6:
        raise ValueError(f"选段须至少 0.25 秒。 Round {item.round}: choose at least 0.25 seconds.")
    if item.weapons:
        first, last = _tick(first), _tick(last)
    return GameWindow(first, last, outro, feedback, weapon_windows(data, item, first, last))


def plan_selection(data, item, window, offset, duration) -> Selection:
    """Use the selected round as the synchronisation point, never as an edit boundary."""
    rate = data.tickrate
    freeze = next(r.freeze_end_tick for r in data.rounds if r.number == item.round)
    if item.broadcast_cut:
        audio = BroadcastRange(item.commentary_start, item.commentary_end)
        first = freeze + (audio.start - offset) * rate
    else:
        first = window.first
        start = offset + (first - freeze) / rate
        end = offset + (window.last - freeze) / rate
        # Some broadcasts open partway through the initial buy. Only clip
        # footage before the first live action, never silently move a manual mark.
        if start < 0 and item.cut_start is None and offset >= 0:
            first -= start * rate
            start = 0.
        if window.respawn is not None:
            end = min(duration, end)
        audio = BroadcastRange(start, end,
                               (window.respawn - first) / rate if window.respawn is not None else None,
                               (window.feedback - first) / rate if window.feedback is not None else None)
    last = first + audio.duration * rate
    if item.weapons:
        first, last = _tick(first), _tick(last)
    if (not 0 <= audio.start < audio.end <= duration or audio.duration < .25 - 1e-8
            or (audio.respawn_at is not None and audio.respawn_at >= audio.duration)):
        raise ValueError(f"第 {item.round} 回合的解说录像没有覆盖选段。 "
                         f"Round {item.round}: the broadcast does not cover the selection.")

    _, rounds = continuous_match(data, item.steamid)
    if first < rounds[0].start_tick - 1e-6 or last > data.last_tick + 1e-6:
        raise ValueError(f"所选解说时间超出了这张地图的录像范围，请检查分集和第 {item.round} 回合。 "
                         f"Selected broadcast times fall outside this map. Check the episode and round {item.round}.")
    # Seek a little early so a fractional recorded start never drops a word.
    # When the chosen opening falls in a death view, acquire the player before
    # the death and let the normal match observer follow through the respawn.
    first_chapter = next(r for r in rounds if r.round_number == item.round)
    begin = max(rounds[0].start_tick, math.floor(first - rate))
    stop = min(data.last_tick, math.ceil(last + rate))
    if not item.broadcast_cut:
        # A default run starts at the actual round_start, not at a previous
        # player's death view. The last round's camera never enters another
        # buy phase unless explicitly requested.
        begin = max(begin, first_chapter.start_tick)
        last_round = next(r for r in data.rounds if r.number == item.last_round)
        respawn = demo.event_round_end(data, last_round)
        max_stop = demo.next_buy_end(data, last_round, respawn) if item.keep_outro else respawn
        stop = min(stop, max_stop)
    opening = next(r for r in reversed(rounds) if r.start_tick <= begin)
    if opening.death_tick is not None and opening.death_tick <= begin:
        begin = max(opening.start_tick, math.floor(opening.death_tick - rate))
    chapters = []
    for r, end in zip(rounds, [r.start_tick for r in rounds[1:]] + [data.last_tick]):
        left, right = max(begin, r.start_tick), min(stop, end)
        if left >= right:
            continue
        # A partial first chapter can open after freeze time. The last one
        # can consist solely of buying, including a full commentary outro.
        freeze = min(right - 1, max(left, r.freeze_end_tick))
        death = r.death_tick if r.death_tick is not None and left <= r.death_tick < right else None
        chapters.append(MatchRound(r.round_number, left, freeze, min(right, max(freeze, r.end_tick)), death))
    player = next(p for p in data.players if p.steamid == item.steamid)
    seg = Segment(chapters[0].round_number, begin, stop, "continuous")
    plan = Plan(str(Path(data.path).resolve()), data.map_name, rate, player, [seg], chapters)
    windows = weapon_windows(data, item, first, last) if item.broadcast_cut else window.weapon_cuts
    return Selection(audio, first, plan, not item.broadcast_cut and item.cut_start is None, windows)


def capture(cfg, selection, data, placeholder, keys):
    """A separate cache prevents the new mode from touching whole-match and highlight jobs."""
    from ..overlay.reel_keys import KeyTrack
    plan = selection.plan
    sid = plan.player.steamid
    src = Path(plan.demo_path)
    st = src.stat()
    raw = json.dumps(plan.to_dict(), sort_keys=True, ensure_ascii=False)
    identity = [raw, st.st_mtime_ns, st.st_size, bool(placeholder)]
    digest = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    job = pipeline.work_root(cfg) / "commentary" / "takes-v1" / digest[:32]
    _check_cache_path(job / "plan.json")
    atomic_write_text(job / "plan.json", raw)
    events = video_index.record_events(job, data, sid)
    if cfg.overlay.reel_keyboard and sid not in keys:
        keys[sid] = KeyTrack.from_demo(src, sid, plan.tickrate)
    clip, = pipeline.make_recording(cfg, job, placeholder)
    seg = plan.segments[0]
    origin = hlae.actual_starts(job).get(hlae.clip_id(seg), seg.start_tick if placeholder else None)
    if origin is None or not math.isfinite(origin):
        raise ValueError("未能确认录制起点。 Missing recording origin.")
    selection = selection.from_recorded_start(origin, cfg.record.fps)
    info = probe(clip, cfg.compose.ffmpeg)
    a = (selection.tick - origin) / plan.tickrate
    b = a + selection.audio.duration
    tolerance = 1 / cfg.record.fps
    if (not info.fps or a < -tolerance
            or b > min(info.duration, info.frames / info.fps) + tolerance):
        raise ValueError("录制画面未覆盖所选解说时间。 The recording does not cover the selected commentary.")
    span, markers, hidden = _span(clip, origin, selection.plan, events, selection.tick, selection.audio)
    return span, markers, hidden, (keys.get(sid), origin), selection


def _span(clip, origin, plan, events, tick, audio, targets=None, seen=None):
    """Rebuild the chapter and event clocks, including a death that precedes the cut."""
    if targets is not None and tick < origin - 1e-6:
        # Clamping the in-point to frame zero would move the end across a barrier.
        raise ValueError("录制未覆盖手动选段的开头。 Recording missed the selected opening.")
    a = max(0., (tick - origin) / plan.tickrate)
    end = _tick(tick + audio.duration * plan.tickrate)
    src = Path(plan.demo_path)
    meta = {"player": plan.player.name, "map": plan.map_name, "source": src.name}
    markers, hidden = [], []
    chapters = plan.continuous_rounds
    stops = [r.start_tick for r in chapters[1:]] + [plan.segments[0].end_tick]
    for chapter, right in zip(chapters, stops):
        if chapter.start_tick >= end or right <= tick:
            continue
        at = max(0., (chapter.start_tick - tick) / plan.tickrate)
        marker = {**meta, "at": at, "kind": "round", "round": chapter.round_number}
        if seen is not None:
            if chapter.round_number in seen:
                marker["again"] = True
            seen.add(chapter.round_number)
        markers.append(marker)
        if chapter.death_tick is not None and chapter.death_tick < end:
            hidden.append((chapter.death_tick, right))
    for event in events:
        if event["kind"] == "kill" and targets is not None and event["tick"] not in targets:
            continue
        if tick <= event["tick"] < end:
            markers.append({**meta, **event, "at": (event["tick"] - tick) / plan.tickrate})
    markers.sort(key=lambda e: e["at"])
    kills = [m["at"] for m in markers if m["kind"] == "kill"]
    return (clip, a, a + audio.duration, kills), markers, hidden


def record_order(cfg, items, alignment, placeholder):
    """Keep one cached take per run and edit all requested pieces on its measured clock."""
    new = video_index.IndexedOrder()
    new.weapon_filtered = any(item.weapons for item in items)
    new.markers = []
    new.key_sources = {}
    new.hidden_keys = {}
    timed, endings, keys = [], [], {}
    for item in items:
        selection = alignment.selections.get(item)
        if selection is None:
            continue  # No matching first-person kills in this selection.
        sound = selection.audio
        alignment.log(f"R{item.round}–R{item.last_round} · 解说选段 / broadcast {sound.start:.2f}–{sound.end:.2f}s")
        span, markers, hidden, keyboard, selection = capture(cfg, selection, alignment.data, placeholder, keys)
        events = [e for e in markers if e["kind"] != "round"]
        seen = set()
        for tick, audio, targets in selection.cuts():
            if targets is not None:
                span, markers, hidden = _span(span[0], keyboard[1], selection.plan, events,
                                              tick, audio, targets, seen)
            if keyboard[0] is not None:
                new.key_sources[span[0]] = keyboard
                new.hidden_keys[len(new)] = hidden
            new.append(span)
            new.markers.append(markers)
            timed.append((item.round, tick))
            endings.append(audio)
    return new, timed, endings
