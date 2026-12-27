"""Site association and bilingual callouts for coordinated throws only."""
from __future__ import annotations

from math import dist, hypot

from .utility import _NAMES
from .utility_locations import _CALLOUTS, _SITES, _lookup, bombsite, english_callout


# CS2 1.42.0.2 de_mirage.vpk, env_cs_place and their PHYS volumes.
# Only the top of Connector opens onto A. The lower entrance is a mid throw.
_MIRAGE_A = tuple(box for box in _CALLOUTS["de_mirage"] if box[0] in {"跳台", "丛林"}) + (
    ("拱门", -800, -1424, -200, -544, -1200, -61),
    ("二楼木架", -48, -2200, -40, 152, -1856, 71),
    ("二楼下", -48, -2200, -200, 152, -1856, -120),
)

# Landing centres, not throwing positions. Each practice target has an
# 80-unit tolerance. Valve's annotations/official/de_mirage/de_mirage.txt
# gives the CT smoke. Others are measured CS2 annotation destinations:
# https://cs2police.com/lineups/mirage/smoke-stairs-bb4277a1
# https://cs2police.com/lineups/mirage/smoke-jungle-and-connector-from-palace-6f38392e
# https://cs2police.com/lineups/mirage/top-conn-smoke-ee36e993
_MIRAGE_SMOKES = (
    ("跳台", (-520.4, -1590.6, -38)),
    ("过点", (-702.2, -1605.5, -166)),
    ("警家", (-881.15, -2455.67, -108.84)),
    ("拱门", (-611.5, -1368.8, -166)),
)

_EN = {"过点": "Jungle / Connector", "二楼木架": "Palace balcony", "二楼下": "Under palace",
       "灯柱": "Ramp lamp", "A点上空": "Above A"}


def _point(value):
    return (isinstance(value, (list, tuple)) and len(value) == 3
            and all(type(v) in (int, float) and -32768 <= v <= 32768 for v in value))


def _mirage_a(row):
    target = row["target"]
    if row.get("kind") == "smoke":
        for name, point in _MIRAGE_SMOKES:
            if dist(target, point) <= 80:
                return name
    if row.get("kind") == "flash":
        # The A ramp door lineup needs BOTH the actual release position and
        # a matching burst above ramp. A nearby pop alone is inconclusive.
        # https://csgrinder.com/en/guides/de_mirage/a-ramp
        # https://www.bilibili.com/video/BV1594y1Y7wF/ (A1外假门 常规灯柱闪)
        origin = row.get("origin")
        if (_point(origin) and dist(origin, (838.9, -1036.2, -252)) <= 18
                and dist(target, (72, -1507, 212)) <= 40):
            return "灯柱"
        # Mirage has no second bombsite above A. The observed high flash
        # reaches z=890. Limit this exception to the actual A footprint.
        x, y, z = target
        if -775 <= x <= 176 and -2528 <= y <= -1424 and 256 <= z <= 976:
            return "A点上空"
    return _lookup(_MIRAGE_A, target)


def destination(map_name: str, row: dict) -> str:
    """Return one supported site, or nothing for a missing or ambiguous target."""
    point = row.get("target")
    if not _point(point):
        return ""
    site = bombsite(map_name, point)
    if site:
        return site
    if map_name == "de_mirage" and _mirage_a(row):
        return "A"
    # Keep the planner's 128-unit buffer around a site. On Nuke, the gap
    # between the two stacked trigger volumes cannot identify either floor.
    x, y, z = point
    if map_name == "de_nuke" and -504 < z < -432:
        return ""
    overhead = 512 if row.get("kind") == "flash" else 48
    nearby = {name for name, x1, y1, low, x2, y2, high in _SITES.get(map_name, ())
              if low - 32 <= z <= high + overhead
              and hypot(max(x1 - x, x - x2, 0), max(y1 - y, y - y2, 0)) <= 128}
    return next(iter(nearby)) if len(nearby) == 1 else ""


def enrich(map_name: str, rows: list[dict]) -> list[dict]:
    """Refine teaching rows without recomputing input hints or modifying them."""
    result = []
    for row in rows:
        item = row.copy()
        result.append(item)
        site = destination(map_name, row)
        if not site or row.get("kind") not in _NAMES:
            continue
        item["site"] = site
        label = _mirage_a(row) if map_name == "de_mirage" and site == "A" else ""
        if not label and row.get("location"):
            continue  # Preserve already identified destinations on all maps.
        label = label or site + "包点"
        english = _EN.get(label) or english_callout(label, map_name)
        short, _, kind = _NAMES[row["kind"]]
        zh, en = label + short, f"{english} {kind}"
        if label == "A点上空":
            zh, en = "A点高闪", "High A flash"
        elif label == "灯柱":
            zh = "灯柱闪"
        item.update(location=label, location_en=english, utility_name=zh, utility_name_en=en)
    return result
