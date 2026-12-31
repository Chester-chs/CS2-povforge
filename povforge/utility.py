"""Turn the match's actual throws into a reviewable selection and POV cuts."""
from __future__ import annotations

import hashlib
import math
from dataclasses import replace
from pathlib import Path

KINDS = ("smoke", "flash", "fire", "he")
HOLD_SECONDS = 3

_NAMES = {"smoke": ("烟", "烟雾弹", "smoke"), "flash": ("闪光", "闪光弹", "flash"),
          "fire": ("火", "燃烧弹", "fire"), "he": ("雷", "高爆手雷", "HE grenade")}


def _movement_label(motion: dict, bindings=None) -> tuple[str, str]:
    """Short captions describing the measured actions, never the player's physical bindings."""
    from .key_bindings import normalize_bindings

    if not motion.get("known"):
        return "动作未确认", "Input unknown"
    labels = normalize_bindings(bindings)
    actions = motion["actions"]
    jump, duck = "JUMP" in actions, "DUCK" in actions
    dirs = {"FORWARD": "前", "BACK": "后", "LEFT": "左", "RIGHT": "右"}
    moving = [d for d in dirs if d in actions]
    keys = " + ".join(labels[d] for d in moving)
    if moving and motion.get("one_step"):
        action = ("蹲" if duck else "") + ("跳投" if jump else "投掷")
        english = ("crouch " if duck else "") + ("jump throw" if jump else "throw")
        prefix = "按 " if jump else ""
        return f"{prefix}{keys} 走一步{action}", f"{keys} one-step {english}"
    if not moving:
        if jump:
            return ("蹲跳投", "Crouch jump throw") if duck else ("原地跳投", "Jump throw")
        return ("蹲投", "Crouch throw") if duck else ("站投", "Standing throw")
    if duck:
        return (f"{keys} 蹲跳投", f"{keys} crouch jump throw") if jump else (f"{keys} 蹲投", f"{keys} crouch throw")
    direction = dirs[moving[0]] if len(moving) == 1 else ""
    if jump:
        return f"{keys} {direction}跳投", f"{keys} jump throw"
    return f"{keys} {'向' + direction if direction else ''}跑投", f"{keys} running throw"


def instruction(motion: dict, bindings=None) -> tuple[str, str]:
    zh, en = _movement_label(motion, bindings)
    mouse = {"left": ("左键", "LMB"), "right": ("右键", "RMB"), "both": ("双键", "LMB + RMB")}
    buttons = mouse.get(motion.get("mouse"))
    if not buttons:
        return zh, en
    return f"{buttons[0]} · {zh}", f"{buttons[1]} · {en}"


def describe(row, bindings=None, map_name=""):
    """One destination + grenade name, one method. No spawn/throw position in the caption."""
    from .utility_locations import english_callout

    location = row.get("location", "")
    en = english_callout(location, map_name)
    short, full, name = _NAMES[row["kind"]]
    method, method_en = instruction(row["motion"], bindings)
    return dict(row, utility_name=location + short if location else full, location_en=en,
                utility_name_en=f"{en} {name}" if en else name[0].upper() + name[1:],
                instruction=method, instruction_en=method_en)


def teaching_rows(data, rows, bindings=None):
    from . import utility_locations, utility_motion

    name = getattr(data, "map_name", "")
    named = utility_locations.enrich(name, rows, tutorial=True)
    return [describe(row, bindings, name) for row in utility_motion.enrich(data, named)]


def revision(path: Path) -> str:
    st = path.stat()
    version = (str(path.resolve()), st.st_size, st.st_mtime_ns, st.st_ino)
    return hashlib.sha256(repr(version).encode()).hexdigest()


def events(data):
    """Only offer throws whose player can be resolved for POV recording."""
    from .utility_events import analyze
    players = {p.steamid for p in data.players}
    return [row for row in analyze(data) if row["kind"] in KINDS and row["steamid"] in players]


def inspect(path: Path, work: Path, *, executes=False) -> dict:
    # The GUI imports revision and selected_rows, but parsing runs in a child.
    from . import demo

    key = revision(path)
    data = demo.load_demo(demo.unpack_demo(path, work / "demos"))
    raw = events(data)
    if executes:
        from .execute_plan import analyze
        rows, groups = analyze(data, raw)
    else:
        rows = teaching_rows(data, raw)
    result = {"revision": key, "map": data.map_name, "tickrate": data.tickrate, "throws": rows}
    if executes:
        result["executes"] = groups
    if revision(path) != key:
        raise ValueError("The demo was replaced during analysis.")
    return result


def selected_rows(rows: list[dict], ids) -> list[dict]:
    if (not isinstance(ids, list) or not 1 <= len(ids) <= 5000
            or not all(isinstance(key, str) and 1 <= len(key) <= 100 for key in ids)):
        raise ValueError("请勾选要录制的道具。 Select throws to record.")
    wanted = set(ids)
    found = [row for row in rows if row["id"] in wanted and row["kind"] in KINDS]
    if len(wanted) != len(ids) or len(found) != len(ids) or {r["id"] for r in found} != wanted:
        raise ValueError("道具选择已失效，请重新分析。 Invalid or stale throw selection.")
    return sorted(found, key=lambda r: (r["tick"], r["id"]))


def verify_source(item):
    if revision(Path(item.demo)) != item.revision:
        raise ValueError("Demo 已变更，请重新选择道具。 Demo changed since preview.")


def confirmed(items, data, *, include_neighbours=False) -> list[dict]:
    """Recheck queue snapshots against the live demo before the game starts."""
    if len({(it.demo, it.revision) for it in items}) != 1:
        raise ValueError("Choose throws from one version of a demo.")
    verify_source(items[0])
    all_throws = events(data)
    rows = selected_rows(all_throws, [it.throw_id for it in items])
    verify_source(items[0])
    selected = {it.throw_id: it for it in items}
    for row in rows:
        it = selected[row["id"]]
        if (row["steamid"], row["round"]) != (it.steamid, it.round):
            raise ValueError("The selected throw no longer matches this player or round.")
    if include_neighbours:
        scope = {(r["steamid"], r["round"]) for r in rows}
        return sorted((r for r in all_throws if (r["steamid"], r["round"]) in scope),
                      key=lambda r: (r["tick"], r["id"]))
    return rows


def views(items, sources):
    return plan_throws(items, sources)[0]


def _setup(row):
    """First known input of the throw, not the start of its five-second lead-in."""
    motion = row["motion"]
    return min([motion["aim_tick"], motion["release_tick"]]
               + [a for a, _, _ in motion.get("mouse_presses", ())])


def _neighbours(rows, wanted):
    """Keep unselected throws as boundaries, never as cues, even between two selected throws."""
    latest, nearby = {}, {}
    for row in rows:
        key = row["steamid"], row["round"]
        if row["id"] not in wanted:
            latest[key] = row
        elif key in latest:
            nearby[row["id"]] = latest[key]
    return nearby


def _bound_throw(row, start, end, previous, following, rate):
    """A neighbouring grenade can be released long before the selected one goes off."""
    tick = row["tick"]
    guard = max(1, round(rate))
    if previous:
        prior = previous["tick"]
        # Skip the previous follow-through while retaining this grenade's hold.
        start = max(start, prior + 1, min(prior + guard, _setup(row)))
    if following:
        after = following["tick"]
        # Stop before the next pull/aim, even when the next throw has the same
        # type. Keep a short follow-through if the throws are very close.
        limit = min(after - min(guard, (after - tick) // 2), _setup(following))
        end = min(end, after, max(tick + 1, limit))
    if not start <= tick < end:
        raise ValueError("相邻投掷无法分开，请检查所选道具。 Cannot isolate these throws.")
    return start, end


def plan_throws(items, sources, bindings=None):
    """One ordered edit. Nearby throws share a continuous take, each retains its own cue."""
    from . import demo
    from .reel_events import View

    if len(sources) != 1 or any(i.mode != "utility" for i in items):
        raise ValueError("Choose one map for the utility reel.")
    path = items[0].demo
    data = sources[path][0]
    rounds = {r.number: r for r in data.rounds}
    rate = data.tickrate
    if not math.isfinite(rate) or rate <= 0:
        raise ValueError("Invalid demo tickrate.")
    # Analyze one scoped set so a long flight or early lineup cannot bring a
    # deselected throw back into the exported footage. No extra Demo pass.
    rows = teaching_rows(data, confirmed(items, data, include_neighbours=True), bindings)
    verify_source(items[0])
    wanted = {item.throw_id for item in items}
    previous = _neighbours(rows, wanted)
    following = _neighbours(reversed(rows), wanted)
    windows, cues = [], []
    for row in rows:
        if row["id"] not in wanted:
            continue
        r = rounds[row["round"]]
        sid, tick = row["steamid"], row["tick"]
        start = max(r.freeze_end_tick, row["motion"]["start_tick"])
        stop = demo.event_round_end(data, r)
        death = min((d.tick for d in data.deaths if d.victim_steamid == sid
                     and r.freeze_end_tick <= d.tick < stop), default=stop)
        # Never continue the thrower's keys or lineup on a spectator handoff.
        end = min(stop, death + 1, max(tick + round(3 * rate), (row["end_tick"] or tick + round(4 * rate))
                                       + round(2 * rate)))
        if not start <= tick < end:
            raise ValueError("所选投掷没有可录制的第一视角。 No live POV for a selected throw.")
        start, end = _bound_throw(row, start, end, previous.get(row["id"]), following.get(row["id"]), rate)
        last = windows[-1] if windows else None
        if last and (last.steamid, last.round) == (sid, r.number) and start <= last.end_tick:
            windows[-1] = replace(last, start_tick=min(last.start_tick, start), end_tick=max(last.end_tick, end),
                                  event_ticks=(*last.event_ticks, tick))
            cues[-1].append(row)
        else:
            windows.append(View(path, sid, r.number, start, end, (tick,), ()))
            cues.append([row])
    # A → B → A must stay in release order. Split A's overlapping footage
    # once, after the first throw and before the next setup, even if the
    # second clip subsequently merged with more throws from A.
    latest = {}
    for i, view in enumerate(windows):
        key = view.steamid, view.round
        j = latest.get(key)
        latest[key] = i
        if j is None or windows[j].end_tick <= view.start_tick:
            continue
        previous_tick = windows[j].event_ticks[-1]
        if previous_tick >= view.event_ticks[0]:
            raise ValueError("相邻投掷无法分开，请检查所选道具。 Cannot isolate these throws.")
        cut = max(previous_tick + 1, view.start_tick,
                  min(windows[j].end_tick, previous_tick + round(.65 * rate), _setup(cues[i][0])))
        windows[j] = replace(windows[j], end_tick=cut)
        windows[i] = replace(view, start_tick=cut)
    return windows, dict(zip(windows, cues, strict=True))
