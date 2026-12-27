"""Validate an execute edit and rebuild it only from server-owned observations."""
from __future__ import annotations

import re
import unicodedata


def validate(edit):
    """The same small JSON vocabulary is accepted by the API, queue and CLI."""
    if not isinstance(edit, dict) or edit.keys() - {"order", "landing", "ids", "names"}:
        raise ValueError("无效的爆弹编辑。 Invalid execute edit.")
    order, landing = edit.get("order", "teach"), edit.get("landing", False)
    if order not in ("teach", "watch", "quick") or type(landing) is not bool:
        raise ValueError("请选择有效的播放模式。 Invalid execute mode.")

    def valid_id(key):
        return isinstance(key, str) and re.fullmatch(r"[a-zA-Z0-9_.:-]{1,100}", key)

    result = dict(order=order, landing=landing and order != "quick")
    if "ids" in edit:
        ids = edit["ids"]
        if (not isinstance(ids, list) or not 2 <= len(ids) <= 64
                or not all(map(valid_id, ids)) or len(set(ids)) != len(ids)):
            raise ValueError("请选择至少两名投手的道具。 Select throws by at least two players.")
        result["ids"] = list(ids)
    names = edit.get("names", {})
    if (not isinstance(names, dict) or len(names) > 64 or not all(map(valid_id, names))
            or ("ids" in result and not names.keys() <= set(result["ids"]))):
        raise ValueError("只能重命名已选道具。 Rename selected throws only.")
    for name in names.values():
        if (not isinstance(name, str) or not 1 <= len(name) <= 40 or not name.strip()
                or any(unicodedata.category(c) in {"Cc", "Cs", "Cf", "Zl", "Zp"} for c in name)):
            raise ValueError("道具名限 1–40 个字符，不能换行。 Enter a single-line name of 1–40 characters.")
    result["names"] = {key: name.strip() for key, name in names.items()}
    return result


def _retime(plan, throws, review, rate):
    from .execute_plan import _window

    options = []
    for row in throws:
        anchor = row.get("end_tick")
        if anchor is None or not row["tick"] <= anchor < review["stop"]:
            continue
        window = _window(throws[0]["tick"], throws[-1]["tick"], anchor, review["freeze"], rate)
        choice = review["options"].get(f"{anchor}/{window['entry_tick']}")
        if not choice or window["split_tick"] >= review["stop"]:
            continue
        # Keep the observed push when a second wave is added. If the anchoring
        # throw was removed, prefer another flash followed by actual entry.
        flash = row["kind"] == "flash"
        rank = (anchor != plan["anchor_tick"], not flash, choice["timing"])
        options.append((rank, dict(window, players=choice["players"], flash_tick=anchor if flash else None)))
    if not options:
        raise ValueError("所选道具附近没有可用的突破视角。 No entry observed near these throws.")
    return dict(plan, **min(options, key=lambda p: p[0])[1])


def _landings(throws, review, rate):
    from .execute_locations import _point

    for row in throws:
        tick = row.get("end_tick")
        if tick is None or not row["tick"] <= tick < review["stop"] or not _point(row.get("target")):
            continue
        tail = 2 if row["kind"] in ("smoke", "fire") else 1.65
        yield dict(throw_id=row["id"], start_tick=max(review["freeze"], tick - round(.35 * rate)),
                   end_tick=min(review["stop"], tick + round(tail * rate)))


def preview(result, identity, entry, edit, *, strict=False):
    """Preview may replace a stale entry after a cut changes. Queueing never does."""
    from .execute_plan import _tutorials
    from .utility import selected_rows

    source = next((p for p in result.get("executes", []) if p["id"] == identity), None)
    if not source or not isinstance(entry, str):
        raise ValueError("请先选择爆弹配合。 Select an execute first.")
    edit = validate(edit)
    plan = source.copy()
    review = plan.pop("_review", None)
    ids = edit.get("ids", plan["throw_ids"])
    candidates = plan.setdefault("candidate_ids", plan["throw_ids"])
    names = edit["names"]
    if not set(ids) <= set(candidates) or not names.keys() <= set(ids):
        raise ValueError("仅可选择该回合附近的本队道具。 Select nearby throws from this team and round.")
    throws = selected_rows(result["throws"], ids)
    if (not 2 <= len({r["steamid"] for r in throws}) <= 5
            or any(r["team"] != "T" or r["round"] != plan["round"] for r in throws)):
        raise ValueError("请选择至少两名投手的道具。 Select throws by at least two players.")

    rate = result["tickrate"]
    selected = [r["id"] for r in throws]
    changed = selected != plan["throw_ids"]
    if not review and (changed or edit["landing"]):
        raise ValueError("请重新分析比赛。 Analyze this demo again.")
    if changed:
        plan = _retime(plan, throws, review, rate)
        plan["throw_ids"] = selected
    if edit["order"] == "quick":
        if review:
            plan["start_tick"] = max(review["freeze"], throws[0]["tick"] - round(4 * rate))
        plan.update(tutorials=[], tutorial_seconds=0)
    elif changed:
        plan = _tutorials(plan, throws, review, rate)
    clips = list(_landings(throws, review, rate)) if edit["landing"] else []
    duration = sum(c["end_tick"] - c["start_tick"] for c in clips) / rate
    plan.update(order=edit["order"], landing=edit["landing"], landings=clips, landing_seconds=round(duration, 4))

    player = next((p for p in plan["players"] if p["steamid"] == entry), None)
    if player is None:
        if strict:
            raise ValueError("请选择该配合的突破手。 Choose an eligible entry player.")
        player = plan["players"][0]
    plan.update(entry=player["steamid"], entry_name=player["player"], end_tick=player.get("end_tick", plan["end_tick"]))
    rows = [dict(r, utility_name=names[r["id"]], utility_name_en=names[r["id"]]) if r["id"] in names
            else r.copy() for r in throws]
    return {"plan": plan, "throws": rows}
