"""What the page asks about music: how well a track of the user's list suits a video,
and, only while the user has turned it on, searching Openverse and downloading from it.
Each answer is (data, HTTP status); an error is {"error": code} with a code the page
has a sentence for."""

from __future__ import annotations

import subprocess
import threading
from pathlib import Path

from .. import music_finder, tools
from .prefs import MUSIC_DIR_NAME, MUSIC_LIBRARY_MAX, app_dir, music_entries, save_prefs

_ANALYSIS = threading.Lock()        # one track is decoded at a time
_DOWNLOAD = threading.Lock()


def score(prefs: dict, body: dict) -> tuple[dict, int]:
    """Rank one track of the music list for a video with these kill times. Nothing leaves this PC."""
    if prefs.get("music_recommend") is not True:
        return {"error": "off"}, 403
    path = body.get("path")
    if not isinstance(path, str) or not any(m["path"] == path for m in music_entries(prefs.get("music_library"))):
        return {"error": "unknown"}, 404
    try:
        music_finder.timeline(body.get("kills"), body.get("total"))
    except ValueError:
        return {"error": "invalid"}, 400
    ffmpeg = tools.find_ffmpeg()
    if not ffmpeg:
        return {"error": "no_ffmpeg"}, 409
    try:
        file = Path(path)
        if not file.is_absolute() or not file.is_file():
            return {"error": "missing"}, 404
        with _ANALYSIS:
            track = music_finder.analysed(file, ffmpeg, app_dir() / "music-analysis")
    except (OSError, ValueError, subprocess.SubprocessError):
        return {"error": "unreadable"}, 422
    return music_finder.fit(track, body["kills"], body["total"]), 200


def search(prefs: dict, body: dict) -> tuple[dict, int]:
    if prefs.get("music_online") is not True:
        return {"error": "off"}, 403
    try:
        return music_finder.search(body.get("query"), body.get("length"), body.get("page"), body.get("wide") is True), 200
    except ValueError:
        return {"error": "empty"}, 400
    except music_finder.Unavailable as e:
        return {"error": e.code}, 502


def add(prefs: dict, body: dict) -> tuple[dict, int]:
    """Download one search result into the output folder and put it on the music list."""
    if prefs.get("music_online") is not True:
        return {"error": "off"}, 403
    # The previous request may have filled the final slot, or the user may
    # have turned online music off while this request waited.
    with _DOWNLOAD:
        if prefs.get("music_online") is not True:
            return {"error": "off"}, 403
        if len(music_entries(prefs.get("music_library"))) >= MUSIC_LIBRARY_MAX:
            return {"error": "full"}, 409
        output = prefs.get("output")
        if not isinstance(output, str) or not output:
            return {"error": "failed"}, 409
        try:
            entry = music_finder.fetch(body.get("id"), Path(output) / MUSIC_DIR_NAME)
        except ValueError:
            return {"error": "invalid"}, 400
        except music_finder.Unavailable as e:
            return {"error": e.code}, 502
        listed = [m for m in music_entries(prefs.get("music_library")) if m["path"] != entry["path"]]
        if len(listed) >= MUSIC_LIBRARY_MAX:
            return {"error": "full"}, 409
        prefs["music_library"] = music_entries(listed + [entry])
        save_prefs(prefs)
    return {"prefs": prefs, "path": entry["path"]}, 200
