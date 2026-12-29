"""Background music for one video: rank the user's own tracks against the kills of
the video, and find freely licensed music on Openverse (https://openverse.org)."""

from __future__ import annotations

import filecmp
import hashlib
import ipaddress
import json
import math
import os
import re
import socket
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from http.client import HTTPException
from pathlib import Path

import numpy as np

from . import __version__, music_sync
from .fsutil import publish_new

# --- the user's own tracks -------------------------------------------------------

ANALYSIS_VERSION = 1        # raise when Track or its analysis changes: kept results are then ignored
MAX_KILLS = 2000
MAX_VIDEO_SECONDS = 4 * 3600
ON_BEAT = 0.08              # seconds; the same window music_sync reports
KEPT_ANALYSES = 120         # newest kept results; older ones are of files that changed or left the list


def tempo(track: music_sync.Track) -> int | None:
    """Beats per minute, from how regularly the strong onsets repeat. None without a steady beat."""
    if len(track.beats) < 8:
        return None
    step = 0.02
    train = np.zeros(int(track.duration / step) + 1)
    np.add.at(train, np.minimum(len(train) - 1, (track.beats / step).astype(int)), track.strengths)
    train -= train.mean()
    lags = np.arange(int(60 / 190 / step), min(len(train) - 1, int(60 / 70 / step) + 1) + 1)
    if not len(lags):
        return None
    repeat = np.array([float(np.dot(train[:-lag], train[lag:])) for lag in lags])
    i = int(repeat.argmax())
    if repeat[i] <= 0:
        return None
    lag = float(lags[i])
    if 0 < i < len(repeat) - 1:     # the true period lies between two 20 ms steps
        before, here, after = repeat[i - 1], repeat[i], repeat[i + 1]
        curve = before - 2 * here + after
        if curve < 0:
            lag += max(-0.5, min(0.5, 0.5 * (before - after) / curve))
    return round(60 / (lag * step))


def analysed(path: Path, ffmpeg: str, cache: Path) -> music_sync.Track:
    """The analysis of a track, kept beside the app's state until the file changes."""
    stat = path.stat()
    key = hashlib.sha256(f"{ANALYSIS_VERSION}|{path.resolve()}|{stat.st_size}|{stat.st_mtime_ns}".encode()).hexdigest()[:32]
    kept = cache / f"{key}.npz"
    try:
        with np.load(kept, allow_pickle=False) as data:
            track = music_sync.Track(float(data["duration"]), data["beats"], data["strengths"], data["times"], data["energy"])
            # A valid archive can still contain a damaged pair of arrays.
            if (0 < track.duration <= music_sync.MAX_SECONDS
                    and all(a.ndim == 1 and a.dtype.kind in "fiu" and np.isfinite(a).all()
                            for a in (track.beats, track.strengths, track.times, track.energy))
                    and len(track.beats) == len(track.strengths) and len(track.times) == len(track.energy)
                    and all((a >= 0).all() and (a <= track.duration).all() and (a[1:] >= a[:-1]).all()
                            for a in (track.beats, track.times))):
                return track
    except (OSError, ValueError, TypeError, KeyError, OverflowError, EOFError, zipfile.BadZipFile):
        pass
    track = music_sync.analyze(path, ffmpeg)
    try:                            # keeping the result only saves time: a full disk must not stop the answer
        cache.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            writing = Path(tmp) / "analysis.npz"
            np.savez_compressed(writing, duration=track.duration, beats=track.beats, strengths=track.strengths,
                                times=track.times, energy=track.energy)
            os.replace(writing, kept)
        owned = (f for f in cache.glob("*.npz") if re.fullmatch(r"[a-f0-9]{32}", f.stem) and not f.is_symlink())
        newest_first = sorted(owned, key=lambda f: f.stat().st_mtime_ns, reverse=True)
        for old in newest_first[KEPT_ANALYSES:]:
            old.unlink(missing_ok=True)
    except OSError:
        pass
    return track


def timeline(kills, total) -> list[float]:
    """The kill times that can be used, in order. ValueError when the request is not one a page sends."""
    if not isinstance(kills, list) or len(kills) > MAX_KILLS:
        raise ValueError("Invalid kill times.")
    if type(total) not in (int, float) or not 0 < total <= MAX_VIDEO_SECONDS:
        raise ValueError("Invalid video length.")
    return sorted(float(t) for t in kills if type(t) in (int, float) and 0 <= t <= total)


def fit(track: music_sync.Track, kills: list, total: float) -> dict:
    """How well a track suits a video `total` seconds long whose kills fall at `kills`.
    score is the share of kills that can land on a beat, lowered when the track has to repeat;
    energy (0 to 1) is how loud the track is around the kills and separates equal scores."""
    times = timeline(kills, total)
    repeats = track.duration < total
    start, matched = 0.0, 0
    if times and len(track.beats):
        if repeats:
            at = np.array(times) % max(track.duration, 1e-6)
            after = np.clip(np.searchsorted(track.beats, at), 0, len(track.beats) - 1)
            before = np.maximum(0, after - 1)
            nearest = np.minimum(np.abs(track.beats[before] - at), np.abs(track.beats[after] - at))
            matched = int(np.count_nonzero(nearest <= ON_BEAT))
        else:
            chosen = music_sync.choose_offset(track, times, total)
            start, matched = chosen["start"], chosen["matched"]
    share = matched / len(times) if times else 0.0
    energy = 0.0
    if times and len(track.times):
        at = np.array(times) + start
        energy = float(np.interp(at % max(track.duration, 1e-6) if repeats else at, track.times, track.energy).mean())
    return {"seconds": round(track.duration, 1), "bpm": tempo(track), "kills": len(times), "matched": matched,
            "start": round(start, 2), "repeats": repeats, "score": round(share * (0.8 if repeats else 1.0), 4),
            "energy": round(energy, 3)}


# --- freely licensed music from Openverse ---------------------------------------------

OPENVERSE = "https://api.openverse.org/v1/audio/"
# Free to use in a video that earns money and to cut to length; at most a credit is asked.
LICENSES = {"by": "CC BY", "cc0": "CC0", "pdm": "Public domain"}
LENGTHS = ("short", "medium", "long")       # Openverse's groups: 30 s to 2 min, 2 to 10 min, longer
MAX_BYTES = 80 << 20
MAX_DOWNLOAD_SECONDS = 300
AUDIO_TYPES = {"audio/mpeg": ".mp3", "audio/mp3": ".mp3", "audio/ogg": ".ogg", "application/ogg": ".ogg",
               "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/flac": ".flac", "audio/x-flac": ".flac",
               "audio/mp4": ".m4a", "audio/aac": ".aac", "audio/opus": ".opus"}
TRACK_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
# A text file that only points at other files (a playlist, a page) is not music, whatever
# the server calls it: FFmpeg would follow what it lists.
NOT_AUDIO_STARTS = (b"#EXTM3U", b"ffconcat", b"<", b"[playlist]")


class Unavailable(RuntimeError):
    """What went wrong, as a short code the page has a sentence for."""
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _https(url) -> str:
    """The address when it is a plain https one, otherwise ''."""
    if not isinstance(url, str) or len(url) > 600:
        return ""
    try:
        parts = urllib.parse.urlsplit(url)
        port = parts.port
    except ValueError:
        return ""
    plain = parts.scheme == "https" and parts.hostname and not parts.username and not parts.password and port in (None, 443)
    return url if plain else ""


def _public(url: str) -> str:
    """Refuse anything that is not https to a machine on the public internet. A name that
    answers differently a moment later still has to show a certificate for itself."""
    host = urllib.parse.urlsplit(_https(url)).hostname
    if not host:
        raise Unavailable("unavailable")
    try:
        found = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError:
        raise Unavailable("offline") from None
    if not found or not all(ipaddress.ip_address(entry[4][0]).is_global for entry in found):
        raise Unavailable("unavailable")
    return url


class _CheckedRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, _public(newurl))


def _open(url: str, timeout: float):
    request = urllib.request.Request(_public(url), headers={"User-Agent": f"POVForge/{__version__}"})
    try:
        return urllib.request.build_opener(_CheckedRedirects).open(request, timeout=timeout)
    except urllib.error.HTTPError as error:
        raise Unavailable("busy" if error.code == 429 else "unavailable") from None
    except (OSError, ValueError):
        raise Unavailable("offline") from None


def _text(value, limit: int) -> str:
    return " ".join(str(value).split())[:limit] if isinstance(value, str) else ""


def _listed(item) -> dict | None:
    """One Openverse result, reduced to what the page shows; None when it cannot be offered."""
    if (not isinstance(item, dict) or item.get("mature") or not isinstance(item.get("license"), str)
            or item["license"] not in LICENSES):
        return None
    track_id, preview = item.get("id"), _https(item.get("url"))
    if not isinstance(track_id, str) or not TRACK_ID.fullmatch(track_id) or not preview:
        return None
    licence = LICENSES[item["license"]]
    if item["license"] == "by" and _text(item.get("license_version"), 8):
        licence += " " + _text(item.get("license_version"), 8)
    duration = item.get("duration")
    try:
        seconds = (round(duration / 1000) if type(duration) in (int, float)
                   and duration > 0 and math.isfinite(duration) else None)
    except OverflowError:
        seconds = None
    return {"id": track_id, "title": _text(item.get("title"), 120) or "Untitled",
            "creator": _text(item.get("creator"), 80), "license": licence,
            "license_url": _https(item.get("license_url")), "page": _https(item.get("foreign_landing_url")),
            "preview": preview, "seconds": seconds,
            "credit": _text(item.get("attribution"), 400), "needs_credit": item["license"] == "by",
            "source": _text(item.get("source"), 40)}


def _reply(url: str, limit: int) -> dict:
    try:
        with _open(url, 20) as response:
            raw = response.read(limit + 1)
    except (OSError, HTTPException):
        raise Unavailable("offline") from None
    try:
        data = json.loads(raw) if len(raw) <= limit else None
    except (ValueError, RecursionError):
        data = None
    if not isinstance(data, dict):
        raise Unavailable("unavailable")
    return data


def search(query, length="", page=1, wide=False) -> dict:
    """Audio on Openverse that matches the words, under the licences in LICENSES only.
    Tracks filed as music come first; when there are none for these words, everything
    is searched instead, and "wide" in the answer says so for the following pages."""
    words = _text(query, 80)
    if not words:
        raise ValueError("Type what to search for.")
    asked = {"q": words, "license": ",".join(LICENSES), "page_size": 20,
             "page": page if type(page) is int and 1 <= page <= 10 else 1}
    if length in LENGTHS:
        asked["length"] = length
    wide = wide is True
    for everything in ((True,) if wide else (False, True)):
        data = _reply(OPENVERSE + "?" + urllib.parse.urlencode(asked if everything else {**asked, "category": "music"}), 4 << 20)
        found = data.get("results")
        tracks = [track for track in map(_listed, found if isinstance(found, list) else []) if track]
        if tracks or asked["page"] > 1:
            break
    pages = data.get("page_count")
    return {"results": tracks, "page": asked["page"], "wide": everything,
            "pages": min(10, pages) if type(pages) is int and pages > 0 else 1}


def _file_name(track: dict) -> str:
    words = "".join(c if c.isalnum() or c in " -_" else " " for c in f"{track['title']} - {track['creator']}".strip(" -"))
    return f"{' '.join(words.split())[:60].strip() or 'music'} [{track['id'][:8]}]"


def _publish_track(partial: Path, target: Path, note: str) -> Path:
    """Reuse an identical download. Different bytes or credit always get a new name."""
    for n in range(1, 1001):
        saved = target if n == 1 else target.with_name(f"{target.stem} ({n}){target.suffix}")
        sidecar = saved.with_name(saved.name + ".credit.txt")
        if saved.is_symlink() or sidecar.is_symlink():
            continue
        if saved.exists():
            if (saved.is_file() and sidecar.is_file() and sidecar.stat().st_size <= 8192
                    and sidecar.read_bytes().replace(b"\r\n", b"\n") == note.encode("utf-8")
                    and filecmp.cmp(partial, saved, shallow=False)):
                return saved
            continue
        # Claim the attribution before publishing the audio. A second writer
        # must never attach its credit to the first writer's identical bytes.
        try:
            with sidecar.open("x", encoding="utf-8") as stream:
                stamp = os.fstat(stream.fileno())
                stream.write(note)
        except FileExistsError:
            continue
        try:
            publish_new(partial, saved)
        except OSError as exc:
            try:
                if os.path.samestat(stamp, sidecar.lstat()):
                    sidecar.unlink()
            except OSError:
                pass
            if isinstance(exc, FileExistsError):
                continue
            raise
        return saved
    raise Unavailable("failed")


def fetch(track_id, folder: Path) -> dict:
    """Download one track into `folder` with its credit beside it; the entry for the music list."""
    if not isinstance(track_id, str) or not TRACK_ID.fullmatch(track_id):
        raise ValueError("Invalid track.")
    # Ask Openverse again instead of trusting an address sent by the page.
    track = _listed(_reply(f"{OPENVERSE}{track_id}/", 1 << 20))
    if not track or track["id"] != track_id:
        raise Unavailable("unavailable")
    credit = track["credit"] or f"\"{track['title']}\" by {track['creator'] or 'unknown'} ({track['license']})"
    note = "\n".join(line for line in (credit, track["page"], track["license_url"]) if line) + "\n"
    with _open(track["preview"], 60) as response:
        suffix = AUDIO_TYPES.get((response.headers.get_content_type() or "").lower())
        if not suffix:
            raise Unavailable("not_audio")
        declared = response.headers.get("Content-Length") or ""
        if declared and not re.fullmatch(r"[0-9]{1,20}", declared):
            raise Unavailable("unavailable")
        if declared and int(declared) > MAX_BYTES:
            raise Unavailable("too_large")
        target = folder / (_file_name(track) + suffix)
        size, give_up = 0, time.monotonic() + MAX_DOWNLOAD_SECONDS
        try:
            folder.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=folder) as tmp:
                partial = Path(tmp) / "track.part"
                with partial.open("xb") as out:
                    while True:
                        try:
                            chunk = response.read(1 << 16)
                        except (OSError, HTTPException):
                            raise Unavailable("offline") from None
                        if not chunk:
                            break
                        if not size and chunk.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(NOT_AUDIO_STARTS):
                            raise Unavailable("not_audio")
                        if time.monotonic() > give_up:
                            raise Unavailable("offline")
                        size += len(chunk)
                        if size > MAX_BYTES:
                            raise Unavailable("too_large")
                        out.write(chunk)
                if not size or (declared and size != int(declared)):
                    raise Unavailable("unavailable")
                saved = _publish_track(partial, target, note)
        except OSError:                     # the disk, not the network
            raise Unavailable("failed") from None
    return {"path": str(saved), "name": track["title"][:80], "credit": credit, "license": track["license"], "link": track["page"]}
