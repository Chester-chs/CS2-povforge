"""What an AI assistant can read and do in the running app, in short answers.

The app serves call() at /agent/v1/<name> (gui/server.py) to a caller holding the agent
token (bridge.py). Answers keep what a model needs to decide, never whole inspection
files, and a refusal says what to do next, in Chinese and English. Rounds are picked by
the reel page's rules (app.js: reelCandidates, recompute and addHighlights), so a reel
asked for in words matches one made by hand. Nothing here starts a recording by itself:
added work waits for start() while nothing records (Queue hold), and start() runs the
checks the page runs before recording."""
from __future__ import annotations

import re
import time
from pathlib import Path

from .. import __version__

# What to make -> the app's own name for it (Chinese, English).
MODES = {
    "match": ("Demo整场录制", "Whole match"),
    "kill_events": ("Demo击杀视角", "Demo kill POV"),
    "kills_deaths": ("Demo击杀和死亡视角", "Demo kills and deaths POV"),
    "duel": ("双人对位", "Head-to-head"),
    "kills": ("高光集锦", "Highlight reel"),
}
REEL_MODES = ("kill_events", "kills_deaths", "duel", "kills")
KILL_TYPES = ("smoke", "noscope", "wallbang", "blind", "air", "long")      # model.KILL_TRAITS
LIST_MAX = 200
TEXT_MAX = 8192
QUEUE_CHANGED = ("任务已变化或操作未完成，请先检查队列。 "
                 "The recording or queue changed, or the action failed. Check the queue before retrying.")

# Why a recording cannot start (preflight.environment keys), for the assistant to pass on.
BLOCKERS = {
    "windows": "录制需要 Windows / Recording needs Windows",
    "cs2": "没找到 CS2，请在 PovForge 的准备工作里设置 / CS2 was not found; set it up in PovForge",
    "hlae": "缺少 HLAE，请在 PovForge 的准备工作里安装 / HLAE is missing; install it from PovForge's setup",
    "ffmpeg": "缺少 FFmpeg，请在 PovForge 的准备工作里安装 / FFmpeg is missing; install it from PovForge's setup",
    "steam_running": "Steam 没有运行，请先打开 Steam / Steam is not running; start Steam first",
    "anticheat": "检测到反作弊客户端（FACEIT、5E、完美等），请先关闭 / Close anti-cheat clients (FACEIT, 5E, Perfect World) first",
    "cs2_running": "CS2 正在运行，请先完全退出游戏 / CS2 is running; quit the game completely first",
    "settings_pending": "上次录制改过的 CS2 设置还没恢复，请在 PovForge 里恢复 / CS2 settings from the last recording "
                        "are not restored yet; restore them in PovForge",
    "installing": "正在安装录制组件，请稍后再试 / Recording tools are being installed; try again shortly",
}


class AgentError(ValueError):
    """A refusal the assistant can act on; the text says what to do."""


def _gui():
    from ..gui import server
    return server


# --- arguments: every value comes from a model, so check it ---------------------------

def _text(value, name: str, limit: int = TEXT_MAX) -> str:
    if value is None:
        return ""
    if not isinstance(value, str) or len(value) > limit:
        raise AgentError(f"参数 {name} 应该是一段文字 / {name} must be a string")
    return value.strip()


def _texts(value, name: str, limit: int = 100) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > limit:
        raise AgentError(f"参数 {name} 应该是文字列表 / {name} must be a list of strings")
    return [_text(v, name) for v in value]


def _int(value, name: str, default: int, low: int, high: int) -> int:
    if value is None:
        return default
    if type(value) is not int or not low <= value <= high:
        raise AgentError(f"参数 {name} 应该是 {low} 到 {high} 之间的整数 / {name} must be an integer from {low} to {high}")
    return value


def _flag(value, name: str) -> bool:
    if value is None:
        return False
    if type(value) is not bool:
        raise AgentError(f"参数 {name} 应该是 true 或 false / {name} must be true or false")
    return value


_SWITCH = {"app": None, "yes": True, "no": False}


def _switch(value, name: str) -> bool | None:
    """yes or no, or None for what the user has set in the app. Not a boolean: models fill in
    false for booleans nobody mentioned, which would silently undo the user's own setting."""
    choice = _text(value, name, 20) or "app"
    if choice not in _SWITCH:
        raise AgentError(f"参数 {name} 只能是 yes、no 或 app / {name} must be yes, no or app")
    return _SWITCH[choice]


def _zh(app) -> bool:
    return app.prefs.get("lang") != "en"


def _busy(app) -> bool:
    """A recording runs (the queue's own test: Job.busy, or a stand-in's state)."""
    return bool(getattr(app.job, "busy", app.job.snapshot().get("state") == "running"))


# --- reading -----------------------------------------------------------------------------

def status(app) -> dict:
    """What records, what waits, and whether a recording could start now."""
    job, queue, setup = app.job.snapshot(), app.queue.snapshot(), app.setup.status()
    items = [{"id": i["id"], "kind": i.get("kind", ""), "name": i.get("name", ""), "state": i.get("state", ""),
              "sample": i.get("trial") is True, "result": i.get("result", ""), "error": i.get("error", "")}
             for i in queue["items"]]
    recording = job.get("state") == "running"
    waiting = sum(i["state"] == "queued" for i in items)
    out = {"version": __version__, "recording": recording,
           "queue": {"paused": bool(queue.get("paused")), "waiting": waiting, "items": items[-30:]},
           "ready": {k: bool(setup.get(k)) for k in ("cs2", "hlae", "ffmpeg", "steam_running")},
           "blockers": [BLOCKERS[k] for k in ("cs2_running", "anticheat", "settings_pending", "installing")
                        if setup.get(k)]}
    from ..lyric_video import JOBS
    lyric = [j for j in JOBS.snapshot(JOBS.KEEP) if j["kind"] == "video"][:5]   # never with the lyrics
    if lyric:
        out["lyrics"] = [{"job": j["id"], "video": j["name"], "state": j["state"], "stage": j["stage"],
                          "progress": round(j["fraction"], 2) if j["fraction"] >= 0 else None,
                          "result": j["result"], "error": j["error"]} for j in lyric]
    if recording:
        out["job"] = {"name": job.get("title") or job.get("player") or "", "stage": job.get("stage", ""),
                      "step": job.get("step"), "rounds_recorded": job.get("recorded"),
                      "rounds_planned": job.get("planned"), "elapsed_s": round(job.get("elapsed") or 0),
                      "log": (job.get("lines") or [])[-3:]}
        out["hint"] = "A recording is running; call povforge_status again to follow it."
    elif waiting and out["queue"]["paused"]:
        out["hint"] = "Work is waiting: call start_queue to record it."
    elif waiting:
        out["hint"] = "Work is queued and starts by itself."
    else:
        out["hint"] = "Nothing is queued. Find demos with list_demos, then add_match_recording or add_reel."
    return out


def demos(app, library, query: str = "", limit: int = 30) -> dict:
    """The demos in the user's folders, newest first, optionally narrowed by words."""
    rows = library()["demos"]
    words = query.casefold().split()
    out = []
    for r in rows:
        text = f"{r.get('name', '')} {r.get('map', '')} {r.get('path', '')}".casefold()
        if words and not all(w in text for w in words):
            continue
        out.append({"path": r["path"], "name": r["name"], "map": r.get("map") or "", "score": r.get("score") or "",
                    "modified": time.strftime("%Y-%m-%d %H:%M", time.localtime(r.get("mtime") or 0)),
                    "size_mb": round((r.get("size") or 0) / 1048576), "read_before": bool(r.get("cached"))})
        if len(out) >= limit:
            break
    return {"shown": len(out), "total": len(rows), "demos": out,
            "hint": "Pass a path to inspect_demo for its players and score; demos not read before take a while."}


def _read(app, path: str) -> dict:
    """The demo's inspection, through the app's cache: read once, then at once."""
    gui = _gui()
    src = Path(path.strip().strip('"'))
    if not path.strip() or not gui.is_demo(src) or not src.is_file():
        raise AgentError(f"找不到这个 demo 文件：{path} / No demo file at {path}; list_demos gives the paths")
    gui._count_inspection(app, 1)
    try:
        return gui.inspect_isolated(str(src), gui.work_dir(app.prefs), details=True)
    except Exception as e:      # the parser's own message says why
        raise AgentError(f"读不了这个 demo：{e} / The demo could not be read: {e}") from e
    finally:
        gui._count_inspection(app, -1)


def inspect(app, path: str) -> dict:
    info = _read(app, path)
    return {"path": info.get("path") or path, "map": info.get("map_pretty") or info.get("map", ""),
            "date": info.get("date", ""), "rounds": info.get("rounds", 0), "minutes": round(info.get("minutes") or 0),
            "teams": [{"name": t.get("name", ""), "score": t.get("score"),
                       "players": [{"name": p.get("name", ""), "steamid": p.get("steamid", ""), "kills": p.get("k"),
                                    "deaths": p.get("d"), "assists": p.get("a"), "adr": p.get("adr"),
                                    "headshot_percent": p.get("hs")} for p in t.get("players", [])]}
                      for t in info.get("teams", [])]}


def _player(info: dict, who: str, role: str = "player") -> dict:
    """A player of the demo by SteamID, by name, or by a part of the name that only one has."""
    rows = [p for t in info.get("teams", []) for p in t.get("players", [])]
    names = ", ".join(p.get("name", "") for p in rows) or "-"
    if who:
        for test in (lambda p: p.get("steamid") == who, lambda p: p.get("name", "").casefold() == who.casefold(),
                     lambda p: who.casefold() in p.get("name", "").casefold()):
            found = [p for p in rows if test(p)]
            if len(found) == 1:
                return found[0]
            if len(found) > 1:
                break
    raise AgentError(f"“{who}”对不上这场里唯一的一名选手。这场的选手：{names} / "
                     f"“{who}” does not name one {role} of this demo; its players: {names}")


def _weapon(raw) -> str:
    return str(raw or "").lower().removeprefix("weapon_")


def _filters(weapons: list[str], kill_types: list[str]) -> tuple[list[str], list[str]]:
    ws = sorted({_weapon(w) for w in weapons if w})
    if any(not re.fullmatch(r"[a-z0-9_]{1,48}", w) for w in ws):
        raise AgentError("武器要写英文代号，比如 ak47、awp、deagle / Weapons are codes such as ak47, awp, deagle")
    ks = sorted({k.lower() for k in kill_types if k})
    unknown = [k for k in ks if k not in KILL_TYPES]
    if unknown:
        raise AgentError(f"不认识的击杀类型 {unknown}，可选 {list(KILL_TYPES)} / "
                         f"unknown kill types {unknown}; choose from {list(KILL_TYPES)}")
    return ws, ks


def _at(values, i: int, default=0):
    return values[i] if isinstance(values, list) and i < len(values) else default


def _weapon_hits(info, sid, opponent, weapons, kinds):
    """Match the same individual POV kills as the editor, including mixed ticks."""
    players = {sid, opponent} if opponent else {sid}
    events = (info.get("recording_details") or {}).get("events") or []
    eligible = {(e.get("round"), e.get("attacker"), e.get("victim")) for e in info.get("duels") or []}
    kept, blocked = [], set()
    for e in events:
        attacker, victim = e.get("attacker"), e.get("victim")
        if attacker not in players or victim == attacker or e.get("teamkill"):
            continue
        duel = not opponent or (victim in players and (e.get("round"), attacker, victim) in eligible)
        if (duel and e.get("pov", True) and not e.get("posthumous")
                and (not weapons or e.get("weapon_filter") in weapons or _weapon(e.get("weapon")) in weapons)
                and (not kinds or any(k in (e.get("traits") or []) for k in kinds))):
            kept.append(e)
        elif weapons and e.get("tick") is not None:
            blocked.add((e.get("round"), e["tick"]))
    return [e for e in kept if (e.get("round"), e.get("tick")) not in blocked]


def _rounds(info: dict, player: dict, mode: str, opponent: dict | None = None,
            weapons: list[str] = (), kinds: list[str] = ()) -> list[dict]:
    """Every round of the player with what happened in it (app.js reelCandidates).
    With weapons or kill types only the kills that match count."""
    sid = player["steamid"]
    if weapons or kinds:
        hits = _weapon_hits(info, sid, opponent["steamid"] if mode == "duel" else None, weapons, kinds)
    if mode == "duel":
        pair = {sid, opponent["steamid"]}
        fights = hits if weapons or kinds else [e for e in info.get("duels") or []
                                                if {e.get("attacker"), e.get("victim")} == pair]
        return [{"round": r, "kills": sum(e.get("round") == r for e in fights), "headshots": 0, "clutch": 0,
                 "died": False, "won": None, "score": 0} for r in sorted({e.get("round") for e in fights})]
    counts = ((player.get("rounds_event_k") if mode != "kills" and player.get("rounds_event_k") else None)
              or player.get("rounds_k") or [])
    out = []
    for i, kills in enumerate(counts):
        row = {"round": i + 1, "kills": kills, "headshots": _at(player.get("rounds_hs"), i),
               "clutch": _at(player.get("rounds_clutch"), i), "died": bool(_at(player.get("rounds_died"), i, False)),
               "won": bool(_at(player.get("rounds_won"), i, False))}
        if weapons or kinds:
            mine = [e for e in hits if e.get("round") == i + 1]
            if not mine and weapons:
                continue
            row.update(kills=len(mine), headshots=sum(1 for e in mine if e.get("headshot")))
        row["score"] = row["kills"] * 10 + row["headshots"] + (25 * row["clutch"] if row["clutch"] else 0)
        out.append(row)
    return out


def _automatic(rows: list[dict], mode: str, filtered: bool) -> list[dict]:
    """The rounds the reel page puts in by itself (app.js recompute)."""
    from ..cut_rules import HIGHLIGHT_KILLS
    if mode == "duel":
        return rows
    if mode == "kill_events":
        return [r for r in rows if r["kills"] > 0]
    if mode == "kills_deaths":
        return [r for r in rows if r["kills"] > 0 or r["died"]]
    if filtered:
        return [r for r in rows if r["kills"] > 0]
    return [r for r in rows if r["kills"] >= HIGHLIGHT_KILLS or r["clutch"] >= 1]


def _clutch(n) -> str:
    return f"1v{n}" if n else ""


def _paths(demos: list[str]) -> list[str]:
    limit = _gui().MATCH_SELECTION_LIMIT
    paths = list(dict.fromkeys(p for p in demos if p))
    if not paths:
        raise AgentError("请给出 demo 路径（list_demos 可以列出）/ Give demo paths; list_demos lists them")
    if len(paths) > limit:
        raise AgentError(f"一次最多 {limit} 场 / Up to {limit} demos at a time")
    return paths


def highlights(app, demos: list[str], player: str, min_kills: int = 3,
               weapons: list[str] = (), kill_types: list[str] = ()) -> dict:
    """The player's best rounds: min_kills or more kills, or a won or lost clutch."""
    ws, ks = _filters(weapons, kill_types)
    out, best = [], []
    for n, path in enumerate(_paths(demos), 1):
        info = _read(app, path)
        p = _player(info, player)
        rows = [r for r in _rounds(info, p, "kills", weapons=ws, kinds=ks)
                if r["kills"] >= min_kills or r["clutch"] >= 1]
        found = [{"round": r["round"], "kills": r["kills"], "headshots": r["headshots"], "clutch": _clutch(r["clutch"]),
                  "won": r["won"], "died": r["died"], "score": r["score"]} for r in rows]
        out.append({"demo": n, "path": path, "map": info.get("map_pretty") or info.get("map", ""),
                    "player": p.get("name", ""), "kills": p.get("k"), "deaths": p.get("d"), "rounds": found})
        best += [{"demo": n, "map": out[-1]["map"], **r} for r in found]
    best.sort(key=lambda r: -r["score"])
    return {"demos": out, "best": best[:10],
            "hint": 'add_reel with mode "kills" picks these rounds by itself; pass rounds such as "2:16" to choose.'}


def videos(app, query: str = "", limit: int = 20) -> dict:
    """Finished videos in the library, newest first."""
    from ..gui.prefs import app_dir
    from ..recordings import list_videos
    rows = sorted(list_videos(app_dir(), app.prefs)["items"], key=lambda r: -(r.get("mtime") or 0))
    words = query.casefold().split()
    out = []
    for r in rows:
        text = " ".join([r.get("name", ""), *r.get("players", []), *[m or "" for m in r.get("maps", [])]]).casefold()
        if words and not all(w in text for w in words):
            continue
        out.append({"path": r.get("path", ""), "name": r.get("name", ""), "players": r.get("players", []),
                    "maps": [m for m in r.get("maps", []) if m], "mode": r.get("mode", ""),
                    "duration_s": round(r.get("duration") or 0),
                    "made": time.strftime("%Y-%m-%d %H:%M", time.localtime(r.get("mtime") or 0)),
                    "size_mb": round((r.get("size") or 0) / 1048576)})
        if len(out) >= limit:
            break
    return {"shown": len(out), "total": len(rows), "videos": out}


# --- adding work -------------------------------------------------------------------------

WAITING_MAX = 200     # waiting items an assistant may pile up; the queue file holds 2000


def _room(app) -> None:
    if sum(i["state"] == "queued" for i in app.queue.snapshot()["items"]) >= WAITING_MAX:
        raise AgentError(f"队列里已经有 {WAITING_MAX} 个任务在等，先录完或移除一些 / "
                         f"{WAITING_MAX} items already wait in the queue; record or remove some first")


def _queued(app, item: dict, **extra) -> dict:
    s = status(app)
    waits = s["queue"]["paused"] and not s["recording"]
    return {"queued": {"id": item["id"], "name": item.get("name", ""), "sample": item.get("trial") is True, **extra},
            "recording": s["recording"], "queue_paused": s["queue"]["paused"],
            "next": ("Nothing records yet: call start_queue when the user wants it recorded." if waits
                     else "It records after the work before it.")}


def add_match(app, demo: str, player: str, rounds: list[int] = (), sample: bool = False) -> dict:
    """One whole match from the player's first-person view, or only some of its rounds."""
    gui = _gui()
    _room(app)
    info = _read(app, demo)
    p = _player(info, player)
    total = int(info.get("rounds") or 0)
    wanted = sorted(set(rounds))
    outside = [r for r in wanted if not 1 <= r <= total]
    if outside:
        raise AgentError(f"这场只有 {total} 个回合，没有 {outside} / This demo has {total} rounds; {outside} do not exist")
    source = str(gui.demo_source(Path(demo.strip().strip('"'))).resolve())
    item = app.queue.add(source, p["steamid"], p.get("name", ""), wanted, info.get("map_pretty") or info.get("map", ""),
                         trial=sample, hold=True)
    return _queued(app, item, player=p.get("name", ""), rounds=wanted or "all")


def _music(app, fx: dict, choice: str) -> dict:
    """"" keeps the app's own choice; "none" takes the music away; else a track of the library."""
    if not choice:
        return fx
    if choice.casefold() in ("none", "off", "no music", "无", "不加音乐"):
        fx.update(music="", lyrics="", music_sync=False)
        return fx
    library = [m for m in app.prefs.get("music_library") or [] if isinstance(m, dict) and m.get("path")]
    found = [m for m in library if m["path"] == choice or str(m.get("name", "")).casefold() == choice.casefold()]
    if not found:
        found = [m for m in library if choice.casefold() in str(m.get("name", "")).casefold()]
    if len(found) != 1:
        names = ", ".join(str(m.get("name", "")) for m in library) or "-"
        raise AgentError(f"曲库里找不到唯一的“{choice}”。曲库：{names}。新歌请在 PovForge 里加入曲库 / "
                         f"No single track of the music library matches “{choice}”; library: {names}. "
                         f"New songs are added in PovForge")
    if fx.get("music") != found[0]["path"]:
        fx["lyrics"] = ""
    fx["music"] = found[0]["path"]
    if fx.get("game_audio") == "keep":
        fx["game_audio"] = "low"
    return fx


def _song(app, choice: str, *, preview: bool = False) -> Path | None:
    """A song for add_lyrics: a file path, or a track of the music library by (part of) its name."""
    if not choice:
        return None
    path = Path(choice.strip().strip('"'))
    if not preview and path.is_file():
        return path
    library = [m for m in app.prefs.get("music_library") or [] if isinstance(m, dict) and m.get("path")]
    found = [m for m in library if str(m.get("name", "")).casefold() == choice.casefold()]
    found = found or [m for m in library if choice.casefold() in str(m.get("name", "")).casefold()]
    if preview:  # Do not probe a model-supplied path (even a network share) before approval.
        return Path(found[0]["path"]) if len(found) == 1 else path
    if len(found) != 1 or not Path(found[0]["path"]).is_file():
        names = ", ".join(str(m.get("name", "")) for m in library) or "-"
        raise AgentError(f"找不到唯一的歌曲“{choice}”，请给出歌曲文件路径或曲库里的歌名。曲库：{names} / "
                         f"No single song matches “{choice}”; give the song's file path or a track of the "
                         f"music library: {names}")
    return Path(found[0]["path"])


LYRIC_METHODS = ("auto", "online", "recognize")


def lyric_query(app, song: str, query: str) -> str:
    """Freeze the exact LRCLIB search text before showing the in-app confirmation."""
    from ..lyric_video import guess_query
    text = _text(query, "query", 200)
    if not text:
        music = _song(app, _text(song, "song"), preview=True)
        text = guess_query(str(music).replace("\\", "/").rsplit("/", 1)[-1])[:200].strip() if music else ""
    if not text or any(c in text for c in "\\\r\n") or text.startswith("/") or text[1:3] == ":/":
        raise AgentError("请填写歌手和歌名作为查询词 / Enter an artist and song title as the query")
    return text


def add_lyrics(app, video: str, song: str = "", query: str = "", method: str = "recognize",
               translate: bool = False) -> dict:
    """Put timed lyrics on a copy of a finished video, in the background: povforge_status follows
    it. The lyrics themselves never come back here, so they never reach the model."""
    from .. import lyric_asr, lyric_video
    if method not in LYRIC_METHODS:
        raise AgentError(f"method 只能是 {list(LYRIC_METHODS)} / method must be one of {list(LYRIC_METHODS)}")
    # Old clients may still pass the former default explicitly. Never infer consent to a
    # search from "auto", a file name, or a query. Translation has its own independent opt-in.
    method = "online" if method == "online" else "recognize"
    translate = _flag(translate, "translate")
    path = Path(video.strip().strip('"')) if video else None
    if path is None or not path.is_file() or path.suffix.lower() not in lyric_video.VIDEO_EXT:
        raise AgentError("找不到这个视频，请用 list_videos 给出的路径 / The video was not found; use a path "
                         "from list_videos")
    if _busy(app):
        raise AgentError("正在录制，识别和压制歌词会和录制抢电脑资源，请录完再加歌词 / A recording is running; "
                         "add lyrics after it, so the recording keeps the PC's power")
    music = _song(app, song)
    if method == "online" and music is None:
        raise AgentError("在线歌词需要歌曲文件来对齐时间，请给出 song，或用 recognize / Online lyrics need the "
                         "song (its file or library name) to line them up; give song, or use recognize")
    query = lyric_query(app, str(music), query) if method == "online" else ""
    job = lyric_video.JOBS.start("video", path.name, lambda progress: lyric_video.add_to_video(
        path, song=music, query=query, method=method, translate=translate, progress=progress, install=True))
    answer = {"started": True, "job": job, "video": path.name,
              "note": "Runs in the background and makes a new file beside the video; povforge_status "
                      "shows its progress and the new file. The lyrics are not shown here."}
    if method == "recognize" and not lyric_asr.ready():
        answer["downloading_mb"] = lyric_asr.DOWNLOAD_MB
    return answer


def _picks(rounds: list[str], count: int) -> list[tuple[int, int]] | None:
    """Chosen rounds: "16" for the only demo, "2:16" for round 16 of the second demo."""
    if not rounds:
        return None
    out = []
    for raw in rounds:
        demo, _, rnd = raw.rpartition(":")
        try:
            n, r = int(demo or 1), int(rnd)
        except ValueError:
            raise AgentError(f"回合“{raw}”写法不对，应该像 16 或 2:16 / Round “{raw}” should look like 16 or 2:16") from None
        if not demo and count > 1:
            raise AgentError("有多场 demo 时，回合要写成“第几场:回合”，比如 2:16 / "
                             "With several demos write a round as demo:round, such as 2:16")
        if not 1 <= n <= count:
            raise AgentError(f"没有第 {n} 场 demo / There is no demo {n}")
        if (n - 1, r) not in out:
            out.append((n - 1, r))
    return out


def add_reel(app, demos: list[str], player: str, mode: str = "kills", rounds: list[str] = (), opponent: str = "",
             weapons: list[str] = (), kill_types: list[str] = (), title: str = "", music: str = "",
             sample: bool = False, skip_quiet: bool | None = None) -> dict:
    """Clips of one player from one or more demos, joined into one video (see MODES).
    ``skip_quiet``: leave out long stretches without a kill; None = as the app's switch is set."""
    from .. import effects
    if mode not in REEL_MODES:
        raise AgentError(f"模式只能是 {list(REEL_MODES)} / mode must be one of {list(REEL_MODES)}")
    if mode == "duel" and not opponent:
        raise AgentError("双人对位要指定对手 opponent / A head-to-head needs an opponent")
    _room(app)
    paths = _paths(demos)
    ws, ks = _filters(weapons, kill_types)
    picks = _picks(rounds, len(paths))
    clips, name = [], ""
    for n, path in enumerate(paths):
        info = _read(app, path)
        p = _player(info, player)
        o = _player(info, opponent, "opponent") if mode == "duel" else None
        name = name or p.get("name", "")
        rows = _rounds(info, p, mode, o, ws, ks)
        if ks:
            # Highlight searches also report clutches. A reel with a kill-type
            # filter needs an actual matching POV kill in every selected round.
            rows = [r for r in rows if r["kills"]]
        if picks is None:
            chosen = _automatic(rows, mode, bool(ws or ks))
        else:
            by_round = {r["round"]: r for r in rows}
            total = int(info.get("rounds") or 0)
            wanted = [r for d, r in picks if d == n]
            outside = [r for r in wanted if not 1 <= r <= total]
            if outside:
                raise AgentError(f"第 {n + 1} 场只有 {total} 个回合，没有 {outside} / "
                                 f"demo {n + 1} has {total} rounds; {outside} do not exist")
            chosen = [by_round.get(r) or {"round": r, "score": 0} for r in wanted
                      if not (ws or ks) or r in by_round]
        for r in chosen:
            clips.append({"demo": path, "steamid": p["steamid"], "round": r["round"], "mode": mode,
                          "name": f"{p.get('name', '')} → {o.get('name', '')}" if o else p.get("name", ""),
                          "opponent": o["steamid"] if o else "", "weapons": ws, "traits": ks,
                          "order": (n, r["score"] if mode == "kills" else r["round"])})
    if not clips:
        raise AgentError("没有符合条件的回合：换个模式、选手或筛选，或者用 rounds 指定回合 / "
                         "No rounds fit: try another mode, player or filter, or name rounds")
    if picks is None:
        # Chronological modes keep the match order; a highlight reel saves its best clip for last.
        clips.sort(key=lambda c: c["order"])
    else:
        order = {pick: i for i, pick in enumerate(picks)}
        clips.sort(key=lambda c: order[(paths.index(c["demo"]), c["round"])])
    saved = app.prefs.get("reel_fx") or {}
    fx = effects.normalize(saved) if mode == "kills" else effects.for_event_reel(saved)
    fx = _music(app, fx, music)
    if skip_quiet is not None:
        fx["skip_quiet"] = skip_quiet
    if mode == "duel":
        fx["camera"]["victim"] = False
        fx["kill_counter"] = fx["skip_quiet"] = False
    zh = _zh(app)
    if fx.get("intro") == "title" and not fx.get("intro_sub"):
        fx["intro_sub"] = name
    if fx.get("outro") == "card" and not fx.get("outro_text"):
        fx["outro_text"] = "感谢观看" if zh else "Thanks for watching"
    title = title[:80] or f"{name} {MODES[mode][0 if zh else 1]}"
    matches = len({c["demo"] for c in clips})
    summary = f"{matches} 场比赛 · {len(clips)} 段" if zh else f"{matches} matches · {len(clips)} rounds"
    if ws and zh:
        summary = f"{matches} 场比赛 · {len(clips)} 回合"
    items = [{k: v for k, v in c.items() if k != "order"} for c in clips]
    item = app.queue.add_reel(title, items, summary, fx, trial=sample, hold=True)
    return _queued(app, item, mode=mode, clips=len(items),
                   rounds=[f"{paths.index(c['demo']) + 1}:{c['round']}" for c in clips][:60],
                   music=Path(fx["music"]).stem if fx.get("music") else "", skip_quiet=fx["skip_quiet"])


# --- the queue ---------------------------------------------------------------------------

FOLDERS = {"output": ("成片保存位置", "video folder"), "work": ("工作文件夹", "work folder"),
           "destination": ("这条视频的保存文件夹", "folder for this video")}


def _problem(check: dict) -> str:
    """One failed check before recording, as the user should hear it."""
    if check["key"] in BLOCKERS:
        return BLOCKERS[check["key"]]
    zh, en = FOLDERS.get(check["key"], (check["key"], check["key"]))
    if check.get("reason") == "low_space":
        return f"{zh}剩余空间不足，请清理磁盘或在 PovForge 里换个位置 / Not enough free space in the {en}"
    return f"{zh}无法写入，请在 PovForge 里换个位置 / The {en} cannot be written to; choose another in PovForge"


def _apply_queue_action(action, *args, expected: tuple | None) -> None:
    """The queue or job rechecks a chat approval under its own lock, at the point of mutation."""
    applied = action(*args) if expected is None else action(*args, expected=expected)
    if applied is False:
        raise AgentError(QUEUE_CHANGED)


def start(app, *, expected: tuple | None = None) -> dict:
    """Record what waits, after the checks the page runs before recording."""
    with _gui().recording_start(app) as allowed:
        if not allowed:
            raise AgentError("更新正在安装，请稍后再试。 An update is being installed.")
        return _start_checked(app, expected)


def _start_checked(app, expected: tuple | None) -> dict:
    from ..preflight import environment
    waiting = [i for i in app.queue.snapshot()["items"] if i["state"] == "queued"]
    if not waiting:
        return {"started": False, "reason": "Nothing is queued."}
    if _busy(app):
        _apply_queue_action(app.queue.resume, expected=expected)
        return {"started": True, "note": "A recording is running; the waiting work follows it."}
    checks = _gui().recording_storage(app.prefs, waiting[0]) + environment(dict(app.setup.status()))
    problems = [_problem(c) for c in checks if c["state"] == "error"]
    if problems:
        return {"started": False, "problems": problems,
                "hint": "Tell the user what to fix, then call start_queue again."}
    _apply_queue_action(app.queue.resume, expected=expected)
    return {"started": True, "note": "Recording; PovForge starts CS2 itself and restores the user's settings afterwards."}


def pause(app) -> dict:
    app.queue.pause()
    return {"paused": True, "note": "A running recording finishes; nothing after it starts until start_queue."}


def cancel(app, *, expected: tuple | None = None) -> dict:
    if not _busy(app):
        return {"cancelled": False, "reason": "Nothing is recording."}
    _apply_queue_action(app.job.cancel, expected=expected)
    return {"cancelled": True, "note": "The queue pauses after a cancelled recording; start_queue goes on."}


def remove(app, item_id: int, *, expected: tuple | None = None) -> dict:
    item = next((i for i in app.queue.snapshot()["items"] if i["id"] == item_id), None)
    if item is None:
        raise AgentError(f"队列里没有编号 {item_id} / No queued item {item_id}")
    if item["state"] == "running":
        raise AgentError("这个任务正在录制，先用 cancel_recording 停下 / It is recording; cancel_recording stops it")
    _apply_queue_action(app.queue.remove, item_id, expected=expected)
    return {"removed": item_id}


def call(app, name: str, args: dict, *, library, expected: tuple | None = None) -> dict:
    """The /agent/v1/<name> request. Only the in-app chat supplies expected, never the JSON arguments."""
    if not isinstance(args, dict):
        raise AgentError("参数必须是 JSON 对象 / Arguments must be a JSON object")
    a = args
    if name == "status":
        return status(app)
    if name == "demos":
        return demos(app, library, _text(a.get("query"), "query", 200), _int(a.get("limit"), "limit", 30, 1, LIST_MAX))
    if name == "inspect":
        return inspect(app, _text(a.get("path"), "path"))
    if name == "highlights":
        return highlights(app, _texts(a.get("demos"), "demos"), _text(a.get("player"), "player", 160),
                          _int(a.get("min_kills"), "min_kills", 3, 1, 5), _texts(a.get("weapons"), "weapons"),
                          _texts(a.get("kill_types"), "kill_types"))
    if name == "videos":
        return videos(app, _text(a.get("query"), "query", 200), _int(a.get("limit"), "limit", 20, 1, LIST_MAX))
    if name == "add_match":
        # null is "not given", as for every other argument. Other malformed
        # values must not turn into a request for the whole match.
        rounds = a.get("rounds")
        if rounds is None:
            rounds = []
        if not isinstance(rounds, list) or len(rounds) > 1000 or any(type(r) is not int for r in rounds):
            raise AgentError("rounds 应该是回合号列表，比如 [1, 5] / rounds must be a list of round numbers")
        return add_match(app, _text(a.get("demo"), "demo"), _text(a.get("player"), "player", 160), rounds,
                         _flag(a.get("sample"), "sample"))
    if name == "add_reel":
        return add_reel(app, _texts(a.get("demos"), "demos"), _text(a.get("player"), "player", 160),
                        _text(a.get("mode"), "mode", 20) or "kills", _texts(a.get("rounds"), "rounds", 1000),
                        _text(a.get("opponent"), "opponent", 160), _texts(a.get("weapons"), "weapons"),
                        _texts(a.get("kill_types"), "kill_types"), _text(a.get("title"), "title", 160),
                        _text(a.get("music"), "music"), _flag(a.get("sample"), "sample"),
                        _switch(a.get("skip_quiet"), "skip_quiet"))
    if name == "add_lyrics":
        return add_lyrics(app, _text(a.get("video"), "video"), _text(a.get("song"), "song"),
                          _text(a.get("query"), "query", 200), _text(a.get("method"), "method", 20) or "recognize",
                          _flag(a.get("translate"), "translate"))
    if name == "start":
        return start(app, expected=expected)
    if name == "pause":
        return pause(app)
    if name == "cancel":
        return cancel(app, expected=expected)
    if name == "remove":
        return remove(app, _int(a.get("id"), "id", 0, 1, 10**9), expected=expected)
    raise KeyError(name)
