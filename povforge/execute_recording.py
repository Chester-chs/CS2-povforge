"""Capture a coordinated execute on a single demo clock, then cut to the entry POV."""
from __future__ import annotations

from dataclasses import replace
import math
from pathlib import Path
import tempfile

from . import coop_capture, coop_render, cut_review, demo, hlae, pipeline, reel, utility, video_index
from .compose import free_name, safe_filename
from .media import bounded_fps
from .model import Plan


def _participants(plan, throws):
    names = {row["steamid"]: row["player"] for row in throws}
    names[plan["entry"]] = plan["entry_name"]
    return names


def selection(path, result, identity, entry, edit=None):
    """Persist confirmed identities and edits only. Never accept client timing."""
    from .execute_edit import preview, validate

    reviewed = preview(result, identity, entry, {} if edit is None else edit, strict=True)
    plan = reviewed["plan"]
    names = _participants(plan, reviewed["throws"])
    fields = {}
    if edit:
        fields["edit"] = dict(validate(edit), ids=plan["throw_ids"])
    return plan, [{"demo": str(path), "mode": "execute", "steamid": sid, "name": name,
                   "round": plan["round"], "execute_id": identity, "entry": entry,
                   "revision": result["revision"], **fields} for sid, name in names.items()]


def _resolve(cfg, items):
    from .execute_edit import preview
    from .execute_plan import analyze, choose_entry

    if (not items or any(it.mode != "execute" or it.edit != items[0].edit for it in items)
            or len({(it.demo, it.revision, it.execute_id, it.entry, it.round) for it in items}) != 1):
        raise ValueError("Select one execute per video.")
    item = items[0]
    path = Path(item.demo)
    if item.revision != utility.revision(path):
        raise ValueError("Demo 已变更，请重新选择。 The demo changed after preview.")
    data = demo.load_demo(demo.unpack_demo(path, pipeline.work_root(cfg) / "demos"))
    rows, groups = analyze(data, utility.events(data), cfg.overlay.key_bindings, identity=item.execute_id)
    if not groups:
        raise ValueError("这组爆弹配合已失效，请重新分析 Demo 并核对出手清单。 "
                         "This execute has changed. Analyze the demo again and review the throws.")
    result = {"tickrate": data.tickrate, "throws": rows, "executes": groups}
    reviewed = preview(result, item.execute_id, item.entry, item.edit or {}, strict=True)
    plan, throws = reviewed["plan"], reviewed["throws"]
    if (item.round != plan["round"] or sorted(x.steamid for x in items) != sorted(_participants(plan, throws))
            or item.revision != utility.revision(path)):
        raise ValueError("The execute no longer matches the confirmed selection.")
    return data, choose_entry(data, plan, item.entry), throws


def capture_plan(data, plan, throws):
    """One native take per player, including an entry who also contributed a flash."""
    rate = data.tickrate
    entry = plan["entry"]
    round_ = next(r for r in data.rounds if r.number == plan["round"])
    lo, hi = round_.freeze_end_tick, min(demo.event_round_end(data, round_), data.last_tick)
    first, split, cut, end = (plan[k] for k in ("start_tick", "split_tick", "entry_tick", "end_tick"))
    if not (0 < rate <= 1024 and lo <= first < split <= hi and lo <= cut < end <= hi
            and all(first <= t["tick"] < split for t in throws)):
        raise ValueError("Invalid execute window.")
    windows = {r["steamid"]: (first, split) for r in throws}
    for lesson in plan.get("tutorials", ()):
        sid = lesson["steamid"]
        a, b = windows[sid]
        windows[sid] = min(a, lesson["start_tick"]), max(b, lesson["end_tick"])
    if len(windows) == 3 and entry not in windows:
        # A fourth live POV replaces the otherwise unused corner of a 2x2 grid.
        windows[entry] = first, split
    previous_start, previous_end = windows.get(entry, (cut, end))
    windows[entry] = min(cut, previous_start), max(end, previous_end)
    players = {p.steamid: p.name for p in data.players}
    shots = []
    deaths = {}
    for sid, (a, b) in windows.items():
        if sid not in players:
            raise ValueError("A selected player is absent from the demo.")
        fallen = min((d.tick for d in data.deaths if d.victim_steamid == sid and lo <= d.tick < hi), default=hi)
        last_throw = max((t["tick"] for t in throws if t["steamid"] == sid), default=a)
        if fallen <= a or fallen <= last_throw or (sid == entry and fallen <= cut):
            raise ValueError("The player died before the requested view.")
        # Allow the observer to acquire the POV and the encoder to finish the last frame.
        start = max(0, a - math.ceil(rate * 0.65))
        stop = min(hi, b + math.ceil(rate / 4), fallen)
        shot = dict(id=f"exec_{sid}_{start}_{stop}", steamid=sid, player=players[sid], cam="pov",
                    start=start, end=stop)
        if fallen < hi and fallen <= stop:
            shot["death"] = fallen
            deaths[sid] = fallen
        shots.append(shot)
    return hlae._validated_shots(shots), deaths


def _capture_config(cfg, plan, throws, rate):
    """Keep one sample of even a one-tick lineup without changing delivery FPS."""
    if cfg.record.fps >= rate:
        return cfg
    by_id = {row["id"]: row for row in throws}
    for lesson in plan.get("tutorials", ()):
        if not lesson["hold_seconds"]:
            continue
        motion = by_id[lesson["throw_id"]]["motion"]
        begin = max(lesson["start_tick"], motion["aligned_tick"])
        end = min(motion["release_tick"], motion.get("jump_tick") or motion["release_tick"])
        if 0 < (end - begin) * cfg.record.fps < rate:
            # All POVs in the same take use the same clock. The final edit still
            # uses the requested frame rate for video, keys and chapter markers.
            native = int(bounded_fps(math.ceil(rate)))
            return replace(cfg, record=replace(cfg.record, fps=native))
    return cfg


def _record(cfg, data, shots, deaths, work, key, placeholder):
    if placeholder:
        raw = {}
        for shot in shots:
            path = work / (shot["id"] + ".mp4")
            coop_render._placeholder(cfg, path, (shot["end"] - shot["start"]) / data.tickrate)
            raw[shot["id"]] = path, shot["start"], "native", None
    else:
        first = next(p for p in data.players if p.steamid == shots[0]["steamid"])
        take = Plan(str(data.path.resolve()), data.map_name, data.tickrate, first)
        root = pipeline.work_root(cfg) / "execute takes" / key
        raw = coop_capture.record_shots(take, root, cfg.record, cfg.compose.ffmpeg, shots)
    takes = {}
    for shot in shots:
        path, actual, fit, safe = raw[shot["id"]]
        sid = shot["steamid"]
        if sid in deaths:
            safe = min(deaths[sid], safe) if safe is not None else deaths[sid]
        takes[sid] = path, actual, fit, safe
    return takes


def run_execute(cfg, title, items, placeholder=False):
    from .execute_video import render
    from .overlay.reel_keys import KeyTrack

    data, plan, throws = _resolve(cfg, items)
    shots, deaths = capture_plan(data, plan, throws)
    keys = {}
    if cfg.overlay.execute_keyboard and not placeholder:
        margin = math.ceil(abs(cfg.overlay.sync_offset_frames) * data.tickrate / cfg.record.fps)
        streams = demo.load_key_window(data.path, [s["steamid"] for s in shots],
                                       min(s["start"] for s in shots) - margin,
                                       min(data.last_tick, max(s["end"] for s in shots) + margin))
        keys = {sid: KeyTrack._read(trace, data.tickrate) for sid, trace in streams.items()}
        if len(keys) < len(shots):
            reel._log("部分视角缺少完整按键数据。 Some POVs lack a full input trace.")
    if items[0].revision != utility.revision(Path(items[0].demo)):
        raise ValueError("Demo 已变更，请重新分析。 The demo changed during preparation.")
    root = pipeline.work_root(cfg)
    root.mkdir(parents=True, exist_ok=True)
    output = pipeline.videos_dir(cfg)
    output.mkdir(parents=True, exist_ok=True)
    final = free_name(output, safe_filename(title))
    reel._log(f"R{plan['round']} · {plan['site']} · {len(shots)} POVs · {plan['entry_name']}")
    with tempfile.TemporaryDirectory(prefix=".execute-", dir=output) as tmp:
        work = Path(tmp)
        capture = _capture_config(cfg, plan, throws, data.tickrate)
        if capture.record.fps != cfg.record.fps:
            reel._log(f"保留短暂瞄点 / Lineup capture {capture.record.fps} FPS → {cfg.record.fps} FPS")
        key = items[0].revision[:24]
        takes = _record(capture, data, shots, deaths, work, key, placeholder)
        # Separate POV captures must all refer to the reviewed match, even
        # when the user skipped the optional landing camera.
        utility.verify_source(items[0])
        options = {}
        if plan.get("landings"):
            from .execute_landings import capture_landings
            options["landings"] = capture_landings(cfg, data, plan, throws, work, key, placeholder)
            utility.verify_source(items[0])
        made = work / "execute.mp4"
        stages = render(cfg, made, work, plan, throws, takes, data.tickrate, tracks=keys, **options)
        with reel._reel_destination(final, root) as staged:
            made.replace(staged)
            meta = {"round": plan["round"], "map": data.map_name, "source": data.path.name}
            # Index only the stages and holds that survived rendering, in playback order.
            markers, durations = [], []
            for stage in stages:
                event = {**meta, "kind": "replay" if stage["kind"] == "entry" else "round", "at": 0.}
                if stage.get("player"):
                    event["player"] = stage["player"]
                markers.append([event])
                durations.append(stage["frames"] / cfg.record.fps)
            video_index.write(staged, video_index.flatten(markers, durations),
                              cuts=cut_review.joins(durations, markers))
    reel._log(f"Done: {final.resolve()}")
    return final
