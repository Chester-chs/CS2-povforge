"""Find coordinated T-side utility followed by an observed push into the same site."""

from __future__ import annotations

from collections import defaultdict
import hashlib
from math import hypot, isfinite

from . import demo
from .execute_locations import destination as _destination
from .utility import KINDS
from .utility_locations import bombsite


def _waves(rows, rate):
    """Bound both the interval between launches and the full split-screen sequence."""
    wave = []
    for row in rows:
        if wave and (row["tick"] - wave[-1]["tick"] > 5 * rate
                     or row["tick"] - wave[0]["tick"] > 12 * rate):
            yield wave
            wave = []
        wave.append(row)
    if wave:
        yield wave


def _groups(wave, rate):
    yield wave
    # A coordinated attack can have two separate pairs of throwers. Keep
    # each phase selectable when both are real multi-player combinations.
    for i in range(1, len(wave)):
        if wave[i]["tick"] - wave[i - 1]["tick"] > 3 * rate:
            parts = (wave[:i], wave[i:])
            if all(len({r["steamid"] for r in part}) >= 2 for part in parts):
                yield from parts
                break


def _identity(throws, site, number):
    # Keep existing queue IDs for ordinary short sequences. Simultaneous throws
    # need a tie breaker, and long waves must still fit the queue's 100-char ID.
    prefix = f"exec-{number}-{site}-"
    ticks = [str(row["tick"]) for row in throws]
    name = prefix + "-".join(ticks)
    if len(name) <= 100 and len(set(ticks)) == len(ticks):
        return name
    identities = "\n".join(row["id"] for row in throws)
    return prefix + hashlib.sha256(identities.encode("utf-8")).hexdigest()[:32]


def _window(first, last, anchor, freeze, rate):
    split = max(anchor, last + max(1, round(0.25 * rate)))
    # Cut on the effect, or replay from just before it if a later release
    # would otherwise be hidden by the cut to the entry player.
    entry = anchor if split == anchor else max(freeze, anchor - round(0.4 * rate))
    return dict(start_tick=max(freeze, first - round(4 * rate)), split_tick=split,
                entry_tick=entry, anchor_tick=anchor)


def _plan(group, site, r, rate, flash=None):
    # One tile per thrower, but a separate cue for *every* throw.
    if not 2 <= len({row["steamid"] for row in group}) <= 5:
        return None
    throws = sorted(group, key=lambda row: (row["tick"], row["id"]))
    if flash is None:
        flash = max((row for row in throws if row["kind"] == "flash"),
                    key=lambda row: row["end_tick"], default=None)
    anchor = flash["end_tick"] if flash else max(row["end_tick"] for row in throws)
    window = _window(throws[0]["tick"], throws[-1]["tick"], anchor, r.freeze_end_tick, rate)
    if window["split_tick"] >= r.end_tick:
        return None
    return {
        "id": _identity(throws, site, r.number),
        "round": r.number, "team": "T", "site": site,
        "throw_ids": [row["id"] for row in throws],
        "flash_tick": anchor if flash else None, **window,
    }


def _end(data, plan, sid):
    r = next(r for r in data.rounds if r.number == plan["round"])
    death = min((d.tick for d in data.deaths if d.victim_steamid == sid
                 and r.freeze_end_tick <= d.tick <= r.end_tick), default=r.end_tick)
    return min(death, r.end_tick, data.last_tick, plan["anchor_tick"] + round(6 * data.tickrate))


def choose_entry(data: demo.DemoData, plan: dict, entry: str) -> dict:
    """Return a fresh plan bounded by the chosen attacker's own life."""
    player = next((p for p in plan["players"] if p["steamid"] == entry), None)
    if player is None:
        raise ValueError("Choose an attacker who entered this site during the execute.")
    end = _end(data, plan, entry)
    if end <= plan["entry_tick"]:
        raise ValueError("The selected attacker has no playable entry segment.")
    return dict(plan, entry=entry, entry_name=player["player"], end_tick=end)


def _sample_ticks(data, plans):
    rate = data.tickrate
    ticks = set()
    for plan in plans:
        anchor = plan["anchor_tick"]
        ticks.update(range(max(0, anchor - round(2 * rate)), min(data.last_tick, anchor + round(4 * rate)) + 1,
                           max(1, round(rate / 8))))
        ticks.update((anchor, plan["entry_tick"]))
    return ticks


def _tracks(parser, data, ticks):
    """Sample only the brief windows around potential entries in one parser pass."""
    frame = parser.parse_ticks(["X", "Y", "Z", "team_num", "is_alive"], ticks=sorted(ticks))
    tracks = defaultdict(list)
    for p in frame.itertuples(index=False):
        sid = demo._sid(p.steamid)
        if not sid or demo._int(p.team_num) != 2 or not demo._flag(p.is_alive):
            continue
        if not all(isinstance(v, (float, int)) and isfinite(v) for v in (p.X, p.Y, p.Z)):
            continue
        tracks[sid].append((int(p.tick), p.X, p.Y, bombsite(data.map_name, [p.X, p.Y, p.Z])))
    return {sid: sorted(samples) for sid, samples in tracks.items()}


def _gunfights(parser, deaths):
    """Enemy hits involving a T, including exchanges where nobody dies."""
    kills = defaultdict(set)
    contacts = defaultdict(set)
    for death in deaths:
        if death.is_frag() and death.weapon_key not in {
                "", "hegrenade", "inferno", "molotov", "incgrenade", "flashbang", "smokegrenade", "decoy"}:
            kills[death.attacker_steamid].add(death.tick)
    try:
        hits = parser.parse_event("player_hurt", player=["team_num"])
    except Exception:
        return kills, contacts  # Some demos lack player_hurt or side information.
    if hits is None:
        return kills, contacts
    for hit in hits.itertuples(index=False):
        if getattr(hit, "hitgroup", "") not in {
                "head", "neck", "chest", "stomach", "left_arm", "right_arm", "left_leg", "right_leg"}:
            continue  # Generic damage from a grenade gives no evidence of a gunfight.
        attacker = demo._int(getattr(hit, "attacker_team_num", None))
        victim = demo._int(getattr(hit, "user_team_num", None))
        if {attacker, victim} == {2, 3}:
            sid = demo._sid(hit.attacker_steamid if attacker == 2 else hit.user_steamid)
            if sid:
                contacts[sid].add(int(hit.tick))
    return kills, contacts


def _entries(data, plan, tracks, names, kills, contacts):
    rate = data.tickrate
    anchor = plan["anchor_tick"]
    ranked = []
    for sid, track in tracks.items():
        if sid not in names:
            continue  # A position sample alone is not a selectable POV.
        end = _end(data, plan, sid)
        # Late utility can outlive the point player. The entry replay uses
        # its own clock and ends before that player's observer handoff.
        if end <= anchor + round(0.25 * rate):
            continue
        samples = [p for p in track if max(plan["start_tick"], anchor - 2 * rate) <= p[0]
                   <= min(end - 1, anchor + 4 * rate)]
        if not any(abs(p[0] - anchor) <= rate / 4 for p in samples):
            continue
        inside = [p for p in samples if p[0] >= plan["entry_tick"] and p[3] == plan["site"]]
        if not inside:
            continue
        first = inside[0][0]
        crossed = any(p[3] != plan["site"] for p in samples if p[0] < first)
        moved = max(hypot(p[1] - samples[0][1], p[2] - samples[0][2]) for p in inside)
        # An immediate gunfight on the site is stronger evidence than a
        # distant utility kill credited to the player who set up the flash.
        def first_contact(ticks):
            return min((tick for tick in ticks if anchor <= tick < end
                        and any(abs(tick - p[0]) <= rate / 2 for p in inside)), default=float("inf"))

        kill, hit = first_contact(kills[sid]), first_contact(contacts[sid])
        if not crossed and moved < 96 and not isfinite(min(kill, hit)):
            continue
        early = anchor + 1.5 * rate
        rank = (min(early + 1, kill), min(early + 1, hit), not crossed, abs(first - anchor), kill, -moved, sid)
        # Prefer the flash immediately before actual contact, not a later
        # follow-up flash once the players are already on the site.
        contact = min(kill, hit)
        timing = (contact > early, contact - anchor if contact <= early else abs(first - anchor),
                  not crossed, -anchor)
        ranked.append((rank, timing, {"steamid": sid, "player": names.get(sid, ""), "end_tick": end}))
    return sorted(ranked)


def _review(data, plan, current, nearby, tracks, names, kills, contacts):
    """Cache entry choices, not whole tracks. Every edit has only two possible
    cuts per observed effect. The 4s lead always contains the 2s entry lookback.
    """
    freeze = current.freeze_end_tick
    stop = min(current.end_tick, data.last_tick)
    options = {}
    for anchor in {r["end_tick"] for r in nearby if r.get("end_tick") is not None}:
        if not freeze <= anchor < stop:
            continue
        for cut in {anchor, max(freeze, anchor - round(.4 * data.tickrate))}:
            view = dict(plan, start_tick=freeze, anchor_tick=anchor, entry_tick=cut)
            ranked = _entries(data, view, tracks, names, kills, contacts)
            if ranked:
                options[f"{anchor}/{cut}"] = dict(timing=list(ranked[0][1]),
                                                  players=[p for _, _, p in ranked])
    return dict(freeze=freeze, stop=stop, options=options)


def find_executes(data: demo.DemoData, rows: list[dict]) -> list[dict]:
    """Prefer confirmed flashes, and require an observed attacker inside the site."""
    rounds = {r.number: r for r in data.rounds}
    names = {p.steamid: p.name for p in data.players}
    by_site = defaultdict(list)
    by_round = defaultdict(list)
    for row in rows:
        r = rounds.get(row["round"])
        if (not r or row["steamid"] not in names or row["team"] != "T" or row["kind"] not in KINDS
                or not r.freeze_end_tick <= row["tick"] < min(r.end_tick, data.last_tick)):
            continue
        # Keep the confirmed release even if its destination could not be
        # classified. Only confirmed effects can anchor an automatic plan.
        by_round[r.number].append(row)
        if row.get("end_tick") is None or not row["tick"] <= row["end_tick"] < r.end_tick:
            continue
        site = _destination(data.map_name, row)
        if site:
            by_site[r.number, site].append(row)
    candidates = defaultdict(list)
    for (number, site), items in by_site.items():
        items.sort(key=lambda row: (row["tick"], row["id"]))
        for wave in _waves(items, data.tickrate):
            for group in _groups(wave, data.tickrate):
                # All candidate flashes share the same requested set of throws.
                flashes = {row["end_tick"]: row for row in group if row["kind"] == "flash"}
                for flash in list(flashes.values()) or [None]:
                    plan = _plan(group, site, rounds[number], data.tickrate, flash)
                    if plan:
                        candidates[plan["id"]].append(plan)
    if not candidates:
        return []
    parser = demo._parser(data.path)
    original = _sample_ticks(data, (p for variants in candidates.values() for p in variants))
    by_id = {r["id"]: r for r in rows}
    nearby = {}
    margin = round(12 * data.tickrate)
    for key, variants in candidates.items():
        plan = variants[0]
        ids = plan["throw_ids"]
        lo, hi = by_id[ids[0]]["tick"] - margin, by_id[ids[-1]]["tick"] + margin
        nearby[key] = sorted((r for r in by_round[plan["round"]] if lo <= r["tick"] <= hi),
                             key=lambda r: (r["tick"], r["id"]))
    effects = {r["end_tick"] for group in nearby.values() for r in group if r.get("end_tick") is not None}
    extra = _sample_ticks(data, (dict(anchor_tick=t, entry_tick=max(0, t - round(.4 * data.tickrate)))
                                 for t in effects))
    tracks = _tracks(parser, data, original | extra)
    # Additional samples for editing must not affect the automatic v1.3 picks.
    baseline = {sid: [p for p in samples if p[0] in original] for sid, samples in tracks.items()}
    kills, contacts = _gunfights(parser, data.deaths)
    result = []
    for variants in candidates.values():
        options = []
        for plan in variants:
            ranked = _entries(data, plan, baseline, names, kills, contacts)
            if ranked:
                plan["players"] = [player for _, _, player in ranked]
                options.append((ranked[0][1], plan))
        if options:
            _, plan = min(options, key=lambda option: option[0])
            group = nearby[plan["id"]]
            plan["candidate_ids"] = [r["id"] for r in group]
            plan["_review"] = _review(data, plan, rounds[plan["round"]], group, tracks, names, kills, contacts)
            result.append(choose_entry(data, plan, plan["players"][0]["steamid"]))
    return sorted(result, key=lambda p: (p["flash_tick"] is None, p["round"], p["start_tick"],
                                         -len(p["throw_ids"]), p["id"]))


def _lessons(data, plan, by_id, prior, following):
    """Full-screen views in release order, with no duplicated throws between two lessons."""
    from .utility import HOLD_SECONDS

    rate = data.tickrate
    current = next(r for r in data.rounds if r.number == plan["round"])
    freeze = current.freeze_end_tick
    stop = min(current.end_tick, data.last_tick)
    lessons = {}
    for identity in plan.get("candidate_ids", plan["throw_ids"]):
        row = by_id[identity]
        sid, tick, motion = row["steamid"], row["tick"], row["motion"]
        death = min((d.tick for d in data.deaths if d.victim_steamid == sid
                     and freeze <= d.tick < stop), default=stop)
        # Respect a real approach/run-up. A player who just released a different
        # grenade gets the remainder of that follow-through, never the prior throw.
        start = max(freeze, min(motion["start_tick"], motion["aim_tick"]))
        end = min(death, tick + max(1, round(rate * .9)))
        if identity in prior:
            start = max(start, prior[identity])
        if identity in following:
            end = min(end, following[identity])
        if not start <= tick < end:
            continue
        aimed = (start <= motion["aim_tick"] < tick and motion.get("known") and motion.get("aim_verified")
                 and motion["aligned_tick"] < min(motion["release_tick"], motion.get("jump_tick") or tick))
        lessons[identity] = {"throw_id": identity, "steamid": sid, "start_tick": start, "end_tick": end,
                             "hold_seconds": HOLD_SECONDS if aimed else 0}
    if set(plan["throw_ids"]) - lessons.keys():
        return None
    review = dict(plan.get("_review", {}), freeze=freeze, stop=stop, lessons=lessons)
    plan = dict(plan, _review=review, candidate_ids=list(lessons), order="teach", landing=False,
                landing_seconds=0, landings=[])
    return _tutorials(plan, [by_id[key] for key in plan["throw_ids"]], review, rate)


def _tutorials(plan, throws, review, rate):
    split_start = plan["start_tick"]
    lessons = []
    for row in throws:
        lesson = review["lessons"][row["id"]]
        if lesson["hold_seconds"]:
            split_start = min(split_start, max(review["freeze"], row["motion"]["aim_tick"] - round(rate * .15)))
        lessons.append(lesson)
    duration = sum((v["end_tick"] - v["start_tick"]) / rate + v["hold_seconds"] for v in lessons)
    return dict(plan, start_tick=split_start, tutorials=lessons, tutorial_seconds=round(duration, 4))


def analyze(data, raw, bindings=None, *, identity=None):
    """Same map, motion, entry and lesson decisions for the selection page and recorder."""
    from . import execute_locations, utility, utility_locations

    rows = utility_locations.enrich(data.map_name, raw, tutorial=True)
    plans = candidates = find_executes(data, rows)
    if identity is not None:
        plans = [p for p in plans if p["id"] == identity]
        # The next throw by the same player can be part of another group.
        # Its aim still bounds the preceding lesson, just as in the full preview.
        rounds = {p["round"] for p in plans}
        candidates = [p for p in candidates if p["round"] in rounds]
    wanted = {key for plan in candidates for key in plan.get("candidate_ids", plan["throw_ids"])}
    lessons = utility.teaching_rows(data, [r for r in rows if r["id"] in wanted], bindings)
    by_id = {r["id"]: r for r in execute_locations.enrich(data.map_name, lessons)}
    ordered = [by_id.get(r["id"], r) for r in rows]
    prior, following, previous = {}, {}, {}
    for row in sorted(ordered, key=lambda r: (r["tick"], r["id"])):
        key = row["round"], row["steamid"]
        earlier = previous.get(key)
        if earlier:
            # The boundary is shared by both views of a rapid second throw.
            tick = earlier["tick"]
            gap = row["tick"] - tick
            aim = row.get("motion", {}).get("aim_tick", row["tick"])
            boundary = tick + max(1, min(round(.65 * data.tickrate), gap // 2, aim - tick))
            prior[row["id"]] = following[earlier["id"]] = boundary
        previous[key] = row
    return ordered, [ready for plan in plans
                     if (ready := _lessons(data, plan, by_id, prior, following)) is not None]
