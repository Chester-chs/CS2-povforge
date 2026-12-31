"""Command line: ``povforge <command> ...``"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .config import load_config


def _cmd_inspect(args, cfg) -> None:
    from .pipeline import work_root
    work = Path(args.work) if args.work else work_root(cfg)
    if args.utility or args.execute:
        import json
        from .utility import inspect
        result = inspect(Path(args.demo), work, executes=args.execute)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False), flush=True)
        return
    if args.json:                       # what the app reads (it runs this in a child process)
        import json
        from .gui.server import inspect_demo
        print(json.dumps(inspect_demo(args.demo, work), ensure_ascii=False), flush=True)
        return
    from .demo import load_demo, unpack_demo

    d = load_demo(unpack_demo(args.demo, work / "demos"))
    print(f"Map: {d.map_name}   Rounds: {len(d.rounds)}   Length: {d.last_tick / d.tickrate / 60:.1f} min")
    print("Players:")
    for p in d.players:
        print(f"  {p.name:<24} {p.steamid}")


def _cmd_plan(args, cfg) -> None:
    from .pipeline import make_plan, parse_rounds

    rounds = parse_rounds(args.rounds)
    cfg.record.continuous_match = rounds is None and not args.skip_waiting
    plan, job = make_plan(cfg, args.demo, args.player, rounds)
    for s in plan.segments:
        print(f"  round {s.round_number:>2}  ticks {s.start_tick}-{s.end_tick}  "
              f"{s.duration_seconds(plan.tickrate):5.1f}s  ends by {s.ends_by}")
    print(f"Job folder: {job}")


def _cmd_overlays(args, cfg) -> None:
    from .pipeline import load_plan, make_overlays

    job = Path(args.job)
    clips = [job / "clips" / f"clip_{i:03d}.mp4" for i in range(len(load_plan(job).segments))]
    make_overlays(cfg, job, clips)


def _cmd_record(args, cfg) -> None:
    from .pipeline import make_recording

    make_recording(cfg, Path(args.job), placeholder=args.placeholder)


def _cmd_compose(args, cfg) -> None:
    from .pipeline import make_recording, make_video

    if args.intro_image is not None:
        cfg.intro.image = args.intro_image
    job = Path(args.job)
    clips = make_recording(cfg, job, placeholder=args.placeholder)
    print(make_video(cfg, job, clips))


def _cmd_run(args, cfg) -> None:
    from .pipeline import parse_rounds, run

    if args.intro_image is not None:
        cfg.intro.image = args.intro_image
    if args.trial:
        from .trial import run_match
        run_match(cfg, args.demo, args.player, parse_rounds(args.rounds), args.placeholder)
        return
    rounds = parse_rounds(args.rounds)
    cfg.record.continuous_match = rounds is None and not args.skip_waiting
    run(cfg, args.demo, args.player, placeholder=args.placeholder, rounds=rounds)


def _cmd_reel(args, cfg) -> None:
    import json
    from . import reel

    spec = Path(args.spec)
    title, items = reel.load_spec(spec)
    data = json.loads(spec.read_text(encoding="utf-8"))
    commentary = data.get("commentary", "")
    subtitles = data.get("commentary_subtitles", "auto")
    style = data.get("commentary_style")
    if not isinstance(commentary, str):
        raise ValueError("The commentary source must be a video path or Bilibili link.")
    if not commentary.strip() and (style is not None or any(item.custom_cut for item in items)):
        raise ValueError("自定解说字幕或选段前请先添加赛事解说。 Choose a commentary source first.")
    if subtitles != "auto":
        from .commentary.captions import language
        language(subtitles)
        if not commentary.strip():
            raise ValueError("Choose a commentary source first.")
    confirmed = data.get("commentary_captions")
    if confirmed is not None:
        # Captions the user proofread: {"path", "sha256"}. Read before CS2 opens; the file must be the
        # confirmed one, byte for byte.
        from .commentary import reviewed
        if (not commentary.strip() or subtitles == "off" or not isinstance(confirmed, dict)
                or not isinstance(confirmed.get("path"), str) or not isinstance(confirmed.get("sha256"), str)
                or len(confirmed["sha256"]) != 64):
            raise ValueError(reviewed.DAMAGED)
        confirmed = reviewed.load(confirmed["path"], confirmed["sha256"])
    if args.trial:
        if commentary.strip():
            raise ValueError("Commentary is unavailable with --trial.")
        if any(item.mode in ("utility", "execute") for item in items):
            raise ValueError("Utility and execute reels are unavailable with --trial.")
        from .trial import run_reel
        run_reel(cfg, args.title or title, items, reel.load_effects(spec), args.placeholder)
        return
    reel.run(cfg, args.title or title, items, placeholder=args.placeholder, fx=reel.load_effects(spec),
             **({"commentary": commentary, "commentary_subtitles": subtitles} if commentary.strip() else {}),
             **({"commentary_style": style} if style is not None else {}),
             **({"commentary_captions": confirmed} if confirmed is not None else {}))


def _commentary_rounds(spec: str | None) -> set[int] | None:
    import re
    from .pipeline import parse_rounds

    if spec is None:
        return None
    # parse_rounds expands each range into a set. Bound the endpoints and list first.
    if len(spec) > 4096:
        raise ValueError("Too many --rounds entries.")
    for part in spec.split(","):
        match = re.fullmatch(r"\s*([0-9]{1,3})(?:\s*-\s*([0-9]{1,3}))?\s*", part)
        if not match or not 1 <= int(match[1]) <= int(match[2] or match[1]):
            raise ValueError("Use --rounds 1,4-7 with ascending ranges from 1 to 999.")
    return parse_rounds(spec)


def _commentary_demos(path: Path, source: str, number: int | None) -> list[Path]:
    from urllib.parse import parse_qs, urlsplit
    from .archive_library import archive_demos
    from .gui.demos import MATCH_PACK_SUFFIXES, _map_in_series, is_demo
    from .gui.prefs import app_dir

    if is_demo(path):
        demos = [path]
    elif path.is_file() and path.suffix.lower() in MATCH_PACK_SUFFIXES:
        demos = archive_demos(path, app_dir() / "match-archives", extract=True)
    else:
        raise ValueError("Choose an existing CS2 demo, RAR or ZIP file.")
    if not demos:
        raise ValueError("No CS2 demos in the archive.")
    numbered = [(_map_in_series(demo.name, packed=True)[1], demo) for demo in demos]
    if len(demos) == 1:
        if number is not None and numbered[0][0] not in (None, number):
            raise ValueError("The demo map number does not match --map.")
        return demos
    if number is None:
        if not source.startswith("https://"):
            raise ValueError("For one local video and multiple demos, select a map with --map.")
        part = parse_qs(urlsplit(source).query).get("p")
        if part:
            number = int(part[0])
    if number is not None:
        selected = [demo for n, demo in numbered if n == number]
        if len(selected) != 1:
            raise ValueError(f"Expected one demo for map {number}, found {len(selected)}. Select a demo directly.")
        return selected
    numbers = {n for n, _ in numbered}
    if None in numbers or len(numbers) != len(demos):
        raise ValueError("Missing or duplicate map numbers. Select one demo or specify a unique --map.")
    return [demo for _, demo in sorted(numbered)]


def _cmd_match_commentary(args, cfg) -> None:
    import json
    from .commentary.inputs import normalize_source
    from .commentary.service import analyze

    def log(message: str) -> None:
        print(message, file=sys.stderr, flush=True)

    if args.out and (args.out.exists() or args.out.is_symlink()):
        raise ValueError("--out must be a new file. Existing files will not be overwritten.")
    rounds = _commentary_rounds(args.rounds)
    source = normalize_source(args.video)
    try:
        demos = _commentary_demos(args.demo, source, args.map)
        reports = [analyze(cfg, demo, source, player=args.player, rounds=rounds, log=log) for demo in demos]
        result = reports[0] if len(reports) == 1 else {"maps": reports}
        text = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2)
        if args.out:
            with args.out.open("x", encoding="utf-8") as output:
                print(text, file=output)
        else:
            print(text)
    except OSError as exc:
        raise RuntimeError(f"Cannot read commentary inputs or write the report: {exc.strerror}") from None


def _cmd_analyze_style(args, cfg) -> None:
    """Work out a finished video's effects (what the app's "import a finished video" does).
    ``video`` may be a link (Bilibili, YouTube, a direct .mp4 ...): a small copy is
    downloaded with yt-dlp, read and deleted."""
    import json
    import shutil
    import tempfile
    from . import style
    video, title, tmp = args.video, "", None
    if style.is_link(video):
        tmp = Path(tempfile.mkdtemp(prefix="povforge-ref-"))
        print("Downloading the video ...", flush=True)
        try:
            video, title = style.fetch(args.video, tmp, cfg.compose.ffmpeg)
        except Exception:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
    try:
        r = style.analyze(video, cfg.compose.ffmpeg)
    finally:
        if tmp is not None:
            shutil.rmtree(tmp, ignore_errors=True)
    r["video"]["title"] = title or Path(str(video)).stem
    if args.json:
        print(json.dumps(r, ensure_ascii=False), flush=True)
        return
    v = r["video"]
    print(f"{v['title']}: {v['seconds']} s, {v['width']}x{v['height']}, {v['fps']} fps")
    for line in r["report"]:
        print("  " + ", ".join(f"{k}={val}" for k, val in line.items()))
    print("Effects: " + json.dumps(r["effects"], ensure_ascii=False))


def _cmd_reference(args, cfg) -> None:
    import json
    from . import reference
    if args.action == "prepare":
        result = reference.prepare(args.video, Path(args.folder), cfg.compose.ffmpeg)
    else:
        result = reference.analyze_selection(args.video, args.start, args.end, args.kind,
                                             args.description, cfg.compose.ffmpeg)
    print(json.dumps(result, ensure_ascii=False), flush=True)


def _cmd_self_update(args, cfg) -> None:
    """Bring an install up to date from a release zip (what the app's update does;
    also used to test it). --manifest only writes the file list of a build."""
    import json
    import tempfile
    from . import selfupdate
    app = Path(args.app).resolve()
    if args.manifest:
        m = selfupdate.make_manifest(app, __version__)
        (app / selfupdate.MANIFEST).write_text(json.dumps(m, indent=0), encoding="utf-8")
        print(f"Wrote {app / selfupdate.MANIFEST}: {len(m['files'])} files")
        return
    work = Path(tempfile.mkdtemp(prefix="povforge-update-"))
    plan = selfupdate.prepare(app, args.zip, args.current or __version__, work,
                              lambda d, t: print(f"  {d >> 20}/{t >> 20} MB", flush=True),
                              manifest_sha256=args.manifest_sha256)
    print(f"To fetch: {plan['changed']}; to remove: {plan['removed']}", flush=True)
    code = selfupdate.apply(app, work, plan, Path(args.log or work.parent / "povforge-update.log"),
                            relaunch=False, wait=True)
    if code != 0:
        raise RuntimeError(f"applying the update failed (exit {code})")
    # Check the exact list verified during preparation, not another download.
    if selfupdate.file_hash(app / selfupdate.MANIFEST) != plan["manifest_sha256"]:
        raise RuntimeError("The installed manifest doesn't match the verified update.")
    want = json.loads((app / selfupdate.MANIFEST).read_bytes())["files"]
    bad = [p for p, info in want.items() if not (app / p).is_file() or selfupdate.file_hash(app / p) != info["sha256"]]
    if bad:
        bad = bad[:5]
        raise RuntimeError(f"after the update these files differ from the release: {bad}")
    print("Update applied; every file matches the release.")


def _cmd_doctor(args, cfg) -> None:
    import importlib
    import shutil

    from . import hlae

    ok = True

    def line(good: bool, what: str, detail: str = "", warn: bool = False) -> None:
        nonlocal ok
        mark = "OK  " if good else ("WARN" if warn else "FAIL")
        if not good and not warn:
            ok = False
        print(f"[{mark}] {what}" + (f": {detail}" if detail else ""))

    line(sys.version_info >= (3, 11), "Python", sys.version.split()[0])
    try:
        # Import alone can succeed with a mismatched Polars native runtime
        # after an in-place upgrade. Exercise the same table bridge as a demo.
        importlib.import_module("demoparser2")
        polars = importlib.import_module("polars")
        table = polars.DataFrame({"tick": [64]}).to_arrow().to_pandas()
        if table["tick"].tolist() != [64]:
            raise ValueError("Invalid demo table conversion")
        line(True, "demoparser2", "with polars and pyarrow")
    except Exception as e:
        line(False, "demoparser2", f"{e} (pip install demoparser2 polars pyarrow)")
    try:
        from .cdp import find_browser
        browser = find_browser()
        if browser is None:
            raise ImportError
        line(True, "Browser", f"{browser} (FACEIT intro screenshot)")
    except ImportError:
        line(False, "Browser", "no Edge or Chrome found (needed for the FACEIT intro screenshot)", warn=True)
    from .media import ffprobe_for
    for tool in (cfg.compose.ffmpeg, ffprobe_for(cfg.compose.ffmpeg)):
        found = shutil.which(tool)
        line(bool(found), Path(tool).stem, found or "missing: run povforge setup")
    if sys.platform != "win32":
        line(False, "Windows", "recording needs Windows; --placeholder works anywhere", warn=True)
        print("\nAll good." if ok else "\nFix the FAIL lines above.")
        return
    try:
        h = hlae.find_hlae(cfg.record)
        dll = h.parent / "x64" / "AfxHookSource2.dll"
        line(dll.is_file(), "HLAE", str(h) if dll.is_file() else f"{dll} missing")
    except RuntimeError as e:
        line(False, "HLAE", str(e))
    try:
        line(True, "CS2", str(hlae.find_cs2(cfg.record)))
    except RuntimeError as e:
        line(False, "CS2", str(e))
    procs = hlae.running_processes()
    line("steam.exe" in procs, "Steam running", "" if "steam.exe" in procs else "start Steam before recording",
         warn=True)
    from . import settings_guard
    line(not settings_guard.pending(), "CS2 settings",
         "unchanged" if not settings_guard.pending() else "backup not restored yet: run povforge restore-settings")
    line("cs2.exe" not in procs, "CS2 closed", "" if "cs2.exe" not in procs else "close CS2 before recording",
         warn=True)
    for exe, name in hlae.ANTI_CHEAT.items():
        if exe in procs:
            line(False, f"{name} running", "close it before recording", warn=True)
    print("\nAll good." if ok else "\nFix the FAIL lines above.")


def _cmd_maps(args, cfg) -> None:
    from .maps import cache_dir, get_map

    for name in args.names:
        a = get_map(name, refresh=True)
        print(f"{name}: ok{' (+ lower level)' if a.radar_lower else ''}")
    print(f"Cached in {cache_dir()}")


def _cmd_gui(args, cfg) -> None:
    from .app import hide_console_windows
    from .gui.server import main as gui_main
    hide_console_windows()
    gui_main(port=args.port, open_browser=not args.no_window)


def _cmd_mcp(args, cfg=None) -> int:
    """MCP over stdin/stdout: nothing else may write to stdout, so this runs before the config is read."""
    from .agent import mcp_server
    if args.http:
        from .agent.bridge import HTTP_PORT
        return mcp_server.run_http(args.port or HTTP_PORT)
    mcp_server.run_stdio()
    return 0


def _cmd_agent_tools(args, cfg=None) -> int:
    import json
    from .agent import mcp_server
    print(json.dumps(mcp_server.tools(args.format), ensure_ascii=False, indent=2))
    return 0


def _cmd_agent_call(args, cfg=None) -> int:
    """One tool for a model without MCP: the answer (or {"error": ...}) as JSON on stdout."""
    import json
    from .agent import mcp_server
    if args.arguments == "-":
        # PowerShell pipes text with a UTF-8 BOM (or in the local code page): read bytes, decode either.
        data = sys.stdin.buffer.read()
        try:
            raw = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            import locale
            raw = data.decode(locale.getpreferredencoding(False), errors="replace")
    else:
        raw = args.arguments.lstrip("﻿")
    try:
        arguments = json.loads(raw or "{}")
    except ValueError as e:
        arguments, problem = None, f"The arguments are not JSON: {e}"
    else:
        problem = "" if isinstance(arguments, dict) else "The arguments must be a JSON object."
    if problem:
        print(json.dumps({"error": problem}, ensure_ascii=False))
        return 2
    ok, text = mcp_server.call(args.tool, arguments)
    print(text if ok else json.dumps({"error": text}, ensure_ascii=False))
    return 0 if ok else 1


def _cmd_setup(args, cfg) -> None:
    """Download HLAE and FFmpeg if they're missing."""
    from . import hlae, tools

    def show(msg: str, frac: float) -> None:
        pct = f" {frac * 100:3.0f}%" if frac >= 0 else ""
        print(f"\r  {msg}{pct}   ", end="", flush=True)

    try:
        print(f"HLAE: {hlae.find_hlae(cfg.record)}")
    except RuntimeError:
        print("HLAE: downloading ...")
        print(f"\r  installed: {tools.install_hlae(show)}            ")
    ff = tools.find_ffmpeg(cfg.compose.ffmpeg)
    if ff and not args.force:
        print(f"FFmpeg: {ff}")
    else:
        print("FFmpeg: downloading ...")
        print(f"\r  installed: {tools.install_ffmpeg(show)}            ")
    print("Ready. Check everything with: povforge doctor")


def _cmd_upgrade_demo(args, cfg) -> None:
    """Convert demos from older CS2 versions so today's CS2 can play them."""
    from . import demo_upgrade
    from .demo import unpack_demo
    from .pipeline import work_root

    def show(msg: str, frac: float) -> None:
        pct = f" {frac * 100:3.0f}%" if frac >= 0 else ""
        print(f"\r  {msg}{pct}   ", end="", flush=True)

    for name in args.demos:
        raw = unpack_demo(name, work_root(cfg) / "demos")
        kind = demo_upgrade.state(raw)
        version = demo_upgrade.patch_label(demo_upgrade.patch_number(raw))
        if not kind:
            copy = demo_upgrade.converted_copy(raw)
            print(f"{Path(name).name}: " + (f"already converted ({copy})" if copy else
                                            f"CS2 {version}, plays as it is"))
            continue
        if kind == "unsupported":
            demo_upgrade.check_playable(raw)            # raises the explanation
        if not demo_upgrade.upgrader_exe().is_file():
            print(f"Downloading cs2-demo-upgrade (GPL-3.0, {demo_upgrade.SOURCE_URL}) ...")
        out = demo_upgrade.upgrade(raw, show)
        print(f"\r{Path(name).name}: converted from CS2 {version} -> {out}            ")
    print("POVForge uses the converted copies automatically; your original demos are unchanged.")


def _cmd_restore_settings(args, cfg) -> None:
    from . import hlae, settings_guard

    if not settings_guard.pending():
        print("Nothing to restore: your CS2 settings are as they were.")
        return
    if "cs2.exe" in hlae.running_processes():
        raise RuntimeError("Close CS2 first, then run this again.")
    n = settings_guard.restore()
    if settings_guard.pending():
        raise RuntimeError(f"Some files could not be restored. The backup is kept in {settings_guard.guard_dir()}")
    print(f"Your CS2 settings are back as before ({n} file(s) put back).")


def _restore_leftover_settings() -> None:
    """A recording that was cut off may have left the backup unrestored."""
    from . import hlae, settings_guard

    if not settings_guard.pending() or "cs2.exe" in hlae.running_processes():
        return
    try:
        n = settings_guard.restore()
        print(f"Restored your CS2 settings left over from an interrupted recording ({n} file(s)).")
    except Exception as e:
        print(f"Warning: could not restore your CS2 settings ({e}). Run: povforge restore-settings")


def _cmd_faceit(args, cfg) -> None:
    from pathlib import Path

    from . import faceit

    mid = faceit.match_id(args.demo)
    if not mid:
        raise RuntimeError(f"No FACEIT match id (1-xxxxxxxx-...) in '{args.demo}'")
    out = Path(args.out or f"faceit_{mid}.png").resolve()
    print(f"Opening {faceit.room_url(mid)} ...", flush=True)
    faceit.screenshot_room(mid, out, (cfg.record.width, cfg.record.height),
                           headless=not (args.show or cfg.intro.show_browser))
    print(f"Saved {out}")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="povforge",
        description="Turn CS2 demos into full-match POV videos of one player.",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("-c", "--config", help="settings file (default: ./povforge.toml if present)")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("inspect", help="show map, rounds and players of a demo")
    s.add_argument("demo")
    analysis = s.add_mutually_exclusive_group()
    analysis.add_argument("--utility", action="store_true", help="report every live smoke, flash, fire and HE throw as JSON")
    analysis.add_argument("--execute", action="store_true", help="find synchronized attacking utility and entry POVs")
    s.add_argument("--json", action="store_true", help="everything the app shows, as one JSON line")
    s.add_argument("--work", help="output folder (with --json)")
    s.set_defaults(func=_cmd_inspect)

    s = sub.add_parser("plan", help="work out which parts of each round to record")
    s.add_argument("demo")
    s.add_argument("player", help="player name (or part of it) or steamid")
    s.add_argument("--rounds", help="only these rounds, e.g. 1-3,7 (handy for a quick test)")
    s.add_argument("--skip-waiting", action="store_true", help="cut buying, pauses and time after death from the full match")
    s.set_defaults(func=_cmd_plan)

    s = sub.add_parser("overlays", help="render the configured overlay layers for a job")
    s.add_argument("job", help="job folder created by 'plan'")
    s.set_defaults(func=_cmd_overlays)

    for name, func, helptext in (
        ("record", _cmd_record, "record the planned clips in CS2 (via HLAE)"),
        ("compose", _cmd_compose, "add overlays and join clips into the final video"),
    ):
        s = sub.add_parser(name, help=helptext)
        s.add_argument("job", help="job folder created by 'plan'")
        s.add_argument("--placeholder", action="store_true",
                       help="use grey test clips instead of recording (no CS2 needed)")
        s.add_argument("--intro-image", help="intro background: 'auto', 'latest', a file, or '' "
                                             "(compose only)")
        s.set_defaults(func=func)

    s = sub.add_parser("run", help="plan, render overlays, record and compose in one go")
    s.add_argument("demo")
    s.add_argument("player", help="player name (or part of it) or steamid")
    s.add_argument("--placeholder", action="store_true",
                   help="use grey test clips instead of recording (no CS2 needed)")
    s.add_argument("--rounds", help="only these rounds, e.g. 1-3,7 (handy for a quick test)")
    s.add_argument("--intro-image", help="intro background: 'auto' (default: FACEIT match room, "
                                         "screenshotted automatically), 'latest', a file, or '' for "
                                         "the scoreboard card")
    s.add_argument("--trial", action="store_true", help="record a short gameplay sample from the selection")
    s.add_argument("--skip-waiting", action="store_true", help="cut buying, pauses and time after death from the full match")
    s.set_defaults(func=_cmd_run)

    s = sub.add_parser("reel", help="highlight reel: the kills of chosen rounds, from one or more demos")
    s.add_argument("spec", help='JSON file: {"title": "...", "items": [{"demo": path, "steamid": id, "round": n}, ...]}. '
                   'Optional top-level "commentary" takes a local broadcast video or Bilibili link (no --trial). '
                   'For commentary, adjacent rounds play continuously. Optional end_round is inclusive. '
                   'Item cut_start/cut_end are seconds after freeze time in the first/last round. '
                   'Use keep_outro=true instead of cut_end to include the next buy phase. '
                   'Optional outro_seconds counts from the next respawn. '
                   'Alternatively provide commentary_start and commentary_end in seconds on the broadcast clock. '
                   'Top-level commentary_style accepts font, size (28 to 80), and color (#RRGGBB).')
    s.add_argument("--title", help="file name for the reel (default: the title in the spec)")
    s.add_argument("--placeholder", action="store_true", help="grey test clips instead of recording in CS2")
    s.add_argument("--trial", action="store_true", help="record a short sample using the reel settings")
    s.set_defaults(func=_cmd_reel)

    s = sub.add_parser("match-commentary", help="match highlight times to a broadcast without recording")
    s.add_argument("demo", type=Path, help="CS2 demo, compressed demo, or tournament RAR/ZIP")
    s.add_argument("video", help="local broadcast video or public Bilibili BV link")
    s.add_argument("--map", type=int, choices=range(1, 10), metavar="N",
                   help="map number in the archive (default: explicit Bilibili part, else all numbered maps)")
    s.add_argument("--player", help="player name or Steam ID")
    s.add_argument("--rounds", help="only these rounds, e.g. 1,4-7")
    s.add_argument("--out", type=Path, metavar="JSON", help="new JSON report file (default: stdout)")
    s.set_defaults(func=_cmd_match_commentary)

    s = sub.add_parser("analyze-style", help="work out the effects of a finished highlight video")
    s.add_argument("video", help="a video file, or a link to one (Bilibili, YouTube, a direct .mp4 ...)")
    s.add_argument("--json", action="store_true", help="print the result as JSON")
    s.set_defaults(func=_cmd_analyze_style)

    s = sub.add_parser("reference", help="prepare a reference preview or propose one selected effect")
    s.add_argument("action", choices=("prepare", "analyze"))
    s.add_argument("video")
    s.add_argument("--folder", default="")
    s.add_argument("--start", type=float, default=0)
    s.add_argument("--end", type=float, default=5)
    s.add_argument("--kind", default="auto")
    s.add_argument("--description", default="")
    s.set_defaults(func=_cmd_reference)

    s = sub.add_parser("self-update", help="update an install from a release zip (or write a build's file list)")
    s.add_argument("--app", required=True, help="the PovForge folder")
    s.add_argument("--zip", help="PovForge-windows.zip (path or URL)")
    s.add_argument("--manifest-sha256", default="", help="trusted SHA-256 of the release manifest (required for URLs)")
    s.add_argument("--current", help="the installed version (default: this one)")
    s.add_argument("--log", help="log file")
    s.add_argument("--manifest", action="store_true", help="only write manifest.json for the folder")
    s.set_defaults(func=_cmd_self_update)

    s = sub.add_parser("doctor", help="check that everything needed is installed")
    s.set_defaults(func=_cmd_doctor)

    s = sub.add_parser("maps", help="download or refresh radar images")
    s.add_argument("names", nargs="+", help="map names, e.g. de_dust2 de_mirage")
    s.set_defaults(func=_cmd_maps)

    s = sub.add_parser("gui", help="open the PovForge app window")
    s.add_argument("--port", type=int, default=0, help=argparse.SUPPRESS)
    s.add_argument("--no-window", action="store_true", help="only start the server")
    s.set_defaults(func=_cmd_gui)

    s = sub.add_parser("mcp", help="serve PovForge to AI assistants (MCP) over stdin/stdout, or at an address")
    s.add_argument("--http", action="store_true", help="serve at http://127.0.0.1:PORT/mcp with a token instead "
                                                     "(the app starts this when its address option is on)")
    s.add_argument("--port", type=int, default=0, help="port for --http (default 18765)")
    s.set_defaults(func=_cmd_mcp)

    s = sub.add_parser("agent", help="the MCP tools for models without MCP: list them or call one")
    agent = s.add_subparsers(dest="agent_command", required=True)
    t = agent.add_parser("tools", help="print the tools as JSON (MCP or OpenAI function definitions)")
    t.add_argument("--format", choices=("mcp", "openai"), default="mcp")
    t.set_defaults(func=_cmd_agent_tools)
    t = agent.add_parser("call", help="run one tool by name with a JSON object of arguments")
    t.add_argument("tool")
    t.add_argument("arguments", nargs="?", default="{}", help="a JSON object of arguments; - reads it from stdin")
    t.set_defaults(func=_cmd_agent_call)

    s = sub.add_parser("setup", help="download HLAE and FFmpeg if they're missing")
    s.add_argument("--force", action="store_true", help="download FFmpeg even if one is found")
    s.set_defaults(func=_cmd_setup)

    s = sub.add_parser("upgrade-demo", help="convert demos from older CS2 versions so CS2 can play them")
    s.add_argument("demos", nargs="+", help="demo files (.dem, .dem.zst, .dem.gz, .dem.bz2)")
    s.set_defaults(func=_cmd_upgrade_demo)

    s = sub.add_parser("restore-settings", help="put your CS2 settings back (normally automatic)")
    s.set_defaults(func=_cmd_restore_settings)

    s = sub.add_parser("faceit", help="screenshot a FACEIT match room (what the intro uses)")
    s.add_argument("demo", help="FACEIT demo file name, or the match id")
    s.add_argument("--out", help="image file (default: faceit_<match id>.png here)")
    s.add_argument("--show", action="store_true", help="show the browser window")
    s.set_defaults(func=_cmd_faceit)
    return p


def _utf8_output() -> None:
    """When the app reads our output through a pipe, write UTF-8. The packaged
    program ignores PYTHONIOENCODING, and Windows would otherwise use its local
    code page (GBK on Chinese Windows): file paths with Chinese in them reached
    the app garbled, so "Play video" and "Show in folder" found no file."""
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None and not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def main(argv: list[str] | None = None) -> int:
    _utf8_output()
    args = build_parser().parse_args(argv)
    if args.command in ("mcp", "agent"):      # before the config: MCP owns stdout
        return args.func(args)
    try:
        # Only before recording: a read-only command (the app reading a demo, say)
        # may run while a recording has just backed the settings up and is starting
        # CS2, and must not put them back under it.
        if args.func in (_cmd_run, _cmd_record, _cmd_reel):
            _restore_leftover_settings()
        cfg = load_config(args.config)
        from . import tools
        cfg.compose.ffmpeg = tools.find_ffmpeg(cfg.compose.ffmpeg) or cfg.compose.ffmpeg
        args.func(args, cfg)
    except (ValueError, RuntimeError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
