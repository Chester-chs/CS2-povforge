"""Offline Chinese callouts for verified CS2 utility destinations."""

from __future__ import annotations

# World-space boxes (name, xmin, ymin, zmin, xmax, ymax, zmax). Based on Valve
# CS2 1.42.0.2 maps/<map>.vpk, default_ents.vents_c env_cs_place and
# func_bomb_target volumes. Use interior boxes for sloping edges and include
# the floor where a detonation sits below the player trigger. Keep Z for Nuke.
# Bombsite means the named area, which is wider than the legal planting zone.
_SITES = {
    "de_ancient": (
        ("A", -2144, 336, 48, -1600, 1224, 216),
        ("A", -1600, 576, 48, -1032, 1150, 216),
        ("B", 640, -200, 100, 1400, 392, 288),
        ("B", 1184, 392, 100, 1400, 736, 288),
    ),
    "de_inferno": (
        ("A", 1600, -116, 110, 2400, 716, 297),
        ("A", 2176, 716, 110, 2416, 1188, 297),
        ("A", 2418, 138, 110, 2492, 362, 297),
        ("B", 32, 2348, 110, 992, 2988, 361),
        ("B", 32, 2988, 110, 576, 3596, 361),
        ("B", 576, 3356, 110, 816, 3596, 361),
    ),
    "de_mirage": (
        ("A", -775, -2528, -216, 176, -1424, -48),
        ("B", -2650, -256, -192, -1568, 624, 0),
        ("B", -1568, 120, -192, -1280, 624, 0),
    ),
    "de_dust2": (
        ("A", 800, 2400, 80, 1280, 3096, 328),
        ("A", 1024, 2304, 80, 1288, 2408, 256),
        ("B", -2208, 1800, -16, -1344, 2600, 448),
        ("B", -2128, 2600, 0, -1400, 2720, 448),
        ("B", -2120, 2720, 0, -1328, 3136, 448),
    ),
    "de_nuke": (
        ("A", 496, -1448, -432, 968, -328, -280),
        ("A", 328, -752, -432, 496, -328, -280),
        ("A", 325, -1392, -432, 496, -1225, -280),
        ("B", 320, -1328, -784, 936, -100, -504),
        ("B", 936, -608, -784, 1016, -432, -504),
    ),
    "de_anubis": (
        ("A", 1088, 1408, -192, 1560, 2320, 32),
        ("A", 880, 1696, -192, 1088, 1968, 32),
        ("A", 944, 1968, -192, 1088, 2112, 32),
        ("B", -1424, 224, -64, -864, 480, 176),
        ("B", -1632, 480, -16, -864, 976, 176),
    ),
    "de_overpass": (
        ("A", -2448, 392, 464, -2128, 968, 652),
        ("A", -2880, 600, 464, -2128, 968, 652),
        ("A", -2128, 600, 464, -1780, 740, 652),
        ("B", -1264, -150, 0, -650, 232, 212),
        ("B", -1088, 232, 0, -650, 488, 212),
    ),
    "de_vertigo": (
        ("A", -768, -816, 11760, -432, -528, 11936),
        ("A", -432, -816, 11760, -48, -80, 11936),
        ("A", -272, -1424, 11760, -48, -816, 11936),
        ("B", -2624, 160, 11744, -2160, 512, 11936),
        ("B", -2624, 512, 11744, -1648, 1088, 11936),
    ),
    "de_train": (
        ("A", -480, 160, -240, 688, 672, 64),
        ("A", -64, -288, -240, 688, 160, 64),
        ("A", -480, -160, -240, -288, 160, 64),
        ("A", -256, -288, -240, -64, -96, 64),
        ("B", -500, -1808, -368, 1072, -800, 0),
    ),
    "de_cache": (
        ("A", -456, 1376, 1596, 104, 2060, 1964),
        ("A", 104, 1504, 1596, 472, 1860, 1964),
        ("B", -334, -1580, 1596, 243, -772, 1964),
        ("B", -224, -772, 1596, 243, -462, 1964),
        ("B", -442, -772, 1596, -224, -462, 1784),
        ("B", -634, -1029, 1596, -334, -793, 1964),
    ),
}

# The most specific local names come first. Cross-checked against the game's
# annotations/official/<map>/<map>.txt destination nodes. Elbow is the T-side
# bend into Ancient mid, not all of Middle. Independent position references:
# https://cs2police.com/lineups/ancient/smoke-elbow-ba3d7e89
# https://zum.gg/en/cs2/lineups/ancient/top-mid-smoke-from-elbow
# https://cs2police.com/lineups/inferno/smoke-b-entrance-d17211fb
# https://cs2police.com/lineups/inferno/smoke-ct-5fa178bc
# https://cs2police.com/lineups/mirage/window-smoke-3535834e
_CALLOUTS = {
    "de_ancient": (
        ("匪口", -1150, -960, -32, -848, -690, 165),
        ("甜甜圈", -1624, -384, 56, -984, 80, 248),
        ("甜甜圈", -1464, 80, 56, -1256, 475, 248),
        ("甜甜圈口", -984, -270, 56, -820, -112, 184),
        ("A厅", -2128, -480, 56, -1680, 224, 200),
        ("B斜坡", 1176, -875, -15, 1375, -232, 240),
        ("B门外", 608, -880, -15, 1096, -624, 240),
        ("中路", -960, -875, 16, -304, -128, 232),
        ("中路上段", -625, 0, 96, -400, 248, 288),
        ("警家", -650, 984, 8, -80, 1820, 208),
        ("匪家", -800, -2528, -181, -224, -1536, 8),
    ),
    "de_inferno": (
        ("棺材", 465, 3047, 130, 626, 3207, 290),
        ("摩托", 2204, 765, 124, 2364, 925, 232),
        ("B警家", 880, 2560, 116, 1130, 2780, 316),
        ("B入口", 672, 2170, 104, 856, 2348, 294),
        ("香蕉道", -48, 956, 57, 464, 1836, 313),
        ("香蕉道", 240, 1836, 57, 1008, 2236, 313),
        ("中路", 56, 421, 65, 1296, 660, 239),
        ("中路", 56, 664, 69, 356, 940, 239),
        ("中路上段", 1344, 28, 113, 1504, 1228, 297),
        ("匪坡", -400, 780, -23, 24, 924, 185),
        ("下水道", 224, 44, -7, 304, 732, 57),
        ("阳台", 1952, -260, 249, 2112, -132, 393),
        ("阳台", 916, -180, 249, 984, -79, 371),
        ("后巷", 448, -772, 73, 960, -324, 233),
        ("教堂", 672, 3036, 73, 1328, 3276, 297),
        ("教堂", 832, 3276, 73, 1072, 3452, 297),
        ("教堂", 1152, 2764, 73, 1616, 3036, 297),
        ("侧道", -624, -260, -10, 952, 21, 185),
        ("侧道", 716, 20, -10, 964, 408, 225),
        ("A二楼", 992, -708, 105, 1280, 364, 409),
        ("A二楼", 1312, -388, 105, 1936, -148, 409),
        ("大坑", 2096, -516, 73, 2624, -164, 233),
        ("大坑", 2448, -164, 73, 2624, -20, 233),
        ("拱门", 1536, 1004, 153, 2144, 1228, 297),
        ("拱门", 1760, 1228, 153, 1872, 1580, 297),
        ("书房", 2304, 1404, 153, 2672, 1564, 297),
        ("书房", 2496, 1100, 153, 2672, 1404, 297),
        ("警家", 1641, 1596, 105, 2592, 2932, 305),
        ("匪家", -1728, -196, -55, -1376, 860, 153),
    ),
    "de_mirage": (
        ("中路窗口", -1264, -730, -210, -1100, -544, -104),
        ("拱门", -800, -1280, -280, -544, -824, -61),
        ("A坡", 208, -1728, -280, 536, -1424, -56),
        ("跳台", -525, -1625, -184, -400, -1304, 67),
        ("丛林", -1272, -1550, -184, -808, -1304, -61),
        ("超市", -2375, -704, -184, -1880, -300, -48),
        ("B二楼", -2075, 675, -104, -1024, 850, 59),
        ("中路", -1056, -824, -296, 50, -520, -16),
        ("中路上段", 24, -950, -240, 500, 16, -48),
    ),
    "de_dust2": (
        ("A大门", 504, 248, -16, 1272, 1216, 256),
        ("A大", 1248, 784, -24, 1608, 2304, 320),
        ("A坡", 1280, 2304, -24, 1640, 3088, 328),
        ("B门", -1344, 2040, -16, -744, 2592, 312),
        ("B洞", -2200, 1040, 8, -1288, 1408, 408),
        ("B洞", -2048, 1408, 16, -1920, 1800, 288),
        ("B一层", -1232, 1272, -128, -512, 1544, 112),
        ("中门", -512, 1504, -144, -256, 2568, 320),
        ("中路", -508, 768, -144, -260, 1504, 248),
        ("警家", -256, 1984, -144, 536, 2568, 80),
    ),
    "de_nuke": (
        ("外场", -32, -2484, -432, 1240, -1800, -280),
        ("斜坡", 312, -16, -656, 960, 928, -288),
        ("铁门", -240, -1368, -432, 225, -1200, -309),
        ("车库", 1320, -2048, -432, 1616, -1776, -288),
        ("车库", 1616, -2312, -432, 2024, -1632, -288),
    ),
    "de_anubis": (
        ("中门", 64, 400, -48, 400, 720, 224),
        ("中路", 48, 688, -64, 400, 1648, 160),
        ("运河", 720, 0, -176, 1264, 960, 0),
        ("运河", -480, 0, -176, 720, 384, -16),
        ("A二楼", 864, 2160, -80, 1072, 2400, 80),
    ),
    "de_overpass": (
        ("工地", -1272, -648, 12, -856, -520, 220),
        ("小道水管", -1192, -1000, 6, -650, -900, 134),
        ("厕所", -3250, -992, 410, -2592, -455, 608),
        ("桥", -1464, -288, 90, -1088, -175, 239),
    ),
    "de_train": (
        ("匪口", -976, 248, -240, -544, 768, -48),
        ("绿通", 720, 640, -240, 1288, 1760, -32),
    ),
    "de_vertigo": (
        ("A坡", -864, -1376, 11488, -664, -496, 11744),
        ("A坡", -656, -1376, 11504, -288, -1152, 11904),
        ("电梯", -1072, -336, 11760, -464, -112, 11920),
        ("中路", -2032, -288, 11760, -1680, 432, 11952),
    ),
    "de_cache": (
        ("A厅", 529, 806, 1596, 848, 2060, 1964),
        ("B厅", 244, -1198, 1596, 584, -452, 1964),
        ("中路", -340, -168, 1596, -98, 499, 1964),
        ("中路", -98, 46, 1596, 801, 499, 1964),
    ),
}

_PLACES = {
    "bombsitea": "A包点", "asite": "A包点", "bombsiteb": "B包点", "bsite": "B包点",
    "tspawn": "匪家", "ctspawn": "警家", "middle": "中路", "mid": "中路",
    "topofmid": "中路上段", "topmid": "中路上段", "lowermid": "中路下段",
    "connector": "连接", "ramp": "斜坡", "tunnel": "隧道", "stairs": "楼梯",
}
_MAP_PLACES = {
    "de_ancient": {"elbow": "匪口", "midelbow": "匪口", "donut": "甜甜圈",
                   "mainhall": "A厅", "ramp": "B斜坡", "cave": "小黑屋"},
    "de_inferno": {"banana": "香蕉道", "pit": "大坑", "arch": "拱门",
                   "secondmid": "侧道", "library": "书房", "coffins": "棺材"},
    "de_mirage": {"connector": "拱门", "window": "中路窗口", "palace": "宫殿"},
    "de_dust2": {"longa": "A大", "shorta": "A小", "bdoors": "B门"},
    "de_nuke": {"outside": "外场", "lobby": "大厅"},
}

# Additional landing areas measured from live player positions in the demo.
# Keep the Canal / Main boundary separate from the bridge on the level above.
_TUTORIAL_AREAS = {
    "de_anubis": (
        ("A点喷泉", 1568, 1808, -112, 1776, 2016, -40),
        ("A门水下", 1184, 800, -164, 1344, 912, -116),
    ),
}

_EN = {
    "A包点": "A site", "B包点": "B site", "匪口": "Elbow", "甜甜圈": "Donut",
    "甜甜圈口": "Donut entrance", "A厅": "A hall", "B厅": "B hall", "B斜坡": "B ramp",
    "中路": "Mid", "中路上段": "Top mid", "中路下段": "Lower mid", "中路窗口": "Window",
    "警家": "CT spawn", "匪家": "T spawn", "B警家": "B CT", "B入口": "B entrance",
    "棺材": "Coffins", "香蕉道": "Banana", "大坑": "Pit", "拱门": "Arch", "书房": "Library",
    "摩托": "Moto", "匪坡": "T ramp", "下水道": "Underpass", "阳台": "Balcony", "后巷": "Back alley",
    "教堂": "Church", "侧道": "Second mid", "A二楼": "A apartments", "B二楼": "B apartments",
    "A坡": "A ramp", "跳台": "Stairs", "丛林": "Jungle", "超市": "Market", "A大门": "Long doors",
    "A大": "Long A", "B门": "B doors", "B门外": "Outside B doors", "B洞": "B tunnels",
    "B一层": "Lower tunnels", "中门": "Mid doors", "外场": "Outside", "斜坡": "Ramp",
    "铁门": "Squeaky", "车库": "Garage", "连接": "Connector", "隧道": "Tunnel", "楼梯": "Stairs",
    "运河": "Canal", "工地": "Construction", "小道水管": "Short pipe", "厕所": "Bathrooms",
    "桥": "Bridge", "绿通": "Ivy", "电梯": "Elevator", "小黑屋": "Cave",
    "A点喷泉": "A fountain", "A门水下": "A main canal",
}


def english_callout(location, map_name=""):
    if location == "拱门" and map_name == "de_mirage":
        return "Connector"
    return _EN.get(location, "")


def _smoke_edge(boxes, target):
    """Smoke landing just outside a doorway can cover it. Never cross floors or pick a tie."""
    if (not isinstance(target, (tuple, list)) or len(target) != 3
            or not all(type(c) in (float, int) and -32768 <= c <= 32768 for c in target)):
        return ""
    x, y, z = target
    near = {label for label, x0, y0, z0, x1, y1, z1 in boxes
            if z0 <= z <= z1 and max(0, x0 - x, x - x1)**2 + max(0, y0 - y, y - y1)**2 <= 32**2}
    return near.pop() if len(near) == 1 else ""


def _lookup(boxes, position) -> str:
    if not isinstance(position, (list, tuple)) or len(position) != 3:
        return ""
    if not all(type(v) in (int, float) and -32768 <= v <= 32768 for v in position):
        return ""
    x, y, z = position
    for name, left, bottom, low, right, top, high in boxes:
        if left <= x <= right and bottom <= y <= top and low <= z <= high:
            return name
    return ""


def bombsite(map_name: str, position) -> str:
    """Return A or B for a known site volume, otherwise an empty string."""
    return _lookup(_SITES.get(map_name, ()), position)


def enrich(map_name: str, rows: list[dict], *, tutorial=False) -> list[dict]:
    """Preserve the source events. The thrower's place is not the destination."""
    result = []
    for row in rows:
        target = row.get("target")
        place = row.get("target_place")
        key = place.lower().replace("_", "").replace(" ", "") if isinstance(place, str) else ""
        site = bombsite(map_name, target)
        # A precise callout may be a subset of the game's broader place name.
        location = (_MAP_PLACES.get(map_name, {}).get(key)
                    or _lookup(_CALLOUTS.get(map_name, ()), target)
                    or _PLACES.get(key)
                    or (site + "包点" if site else ""))
        if tutorial and not location:
            location = _lookup(_TUTORIAL_AREAS.get(map_name, ()), target)
            if not location and row.get("kind") == "smoke":
                location = _smoke_edge(_CALLOUTS.get(map_name, ()), target)
        result.append(dict(row, location=location, site=site))
    return result
