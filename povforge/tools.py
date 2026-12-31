"""The external programs povforge needs: HLAE, FFmpeg and yt-dlp.

- FFmpeg ships with the Windows app (an unmodified BtbN GPL build in the
  ``ffmpeg`` folder next to PovForge.exe, see THIRD_PARTY_NOTICES.md). When
  running from source it is downloaded on first use instead.
- HLAE has to keep up with CS2 updates, so it is always downloaded from its
  official GitHub release into a povforge folder under %LOCALAPPDATA%.

- HLAE: https://github.com/advancedfx/advancedfx/releases (MIT)
- FFmpeg: https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases (GPL build)
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
import zipfile
from pathlib import Path, PureWindowsPath
from typing import Callable, NamedTuple
from urllib.parse import urlsplit

HLAE_API = "https://api.github.com/repos/advancedfx/advancedfx/releases/latest"
HLAE_DOWNLOAD = "https://github.com/advancedfx/advancedfx/releases/download/"
HLAE_KNOWN_TAG = "v2.194.0"
HLAE_SHA256 = "82c3d4649ffcf9de93e1bc266061299280489ff465f9f2e6a38ac1877386eda1"
YTDLP_API = "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest"
YTDLP_DOWNLOAD = "https://github.com/yt-dlp/yt-dlp/releases/download/"
YTDLP_KNOWN_TAG = "2026.12.12"
YTDLP_SHA256 = "4ecf269cf8d492df9a1e5c8b52658a2b531bb18cb7739045229707fa3d8c76b6"

# The last build of a month is kept for two years. Bump the URL and the GitHub
# release asset's SHA-256 together, never pin a hash to the mutable 'latest' ZIP.
FFMPEG_DOWNLOAD = "https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/"
FFMPEG_URL = FFMPEG_DOWNLOAD + "autobuild-2026-11-30-12-45/ffmpeg-N-129410-g7deb6639f9-win64-gpl.zip"
FFMPEG_SHA256 = "18fbb8bf7aea6afd9defd850778e71f5944131b7cab49f5e32931fe8826a3822"
_RELEASE_SOURCES = (HLAE_DOWNLOAD, YTDLP_DOWNLOAD, FFMPEG_DOWNLOAD)

YTDLP_REFRESH_DAYS = 7
YTDLP_OPTIONS = ("--ignore-config", "--no-plugin-dirs", "--no-cache-dir", "--no-cookies",
                 "--no-cookies-from-browser", "--no-playlist", "--no-warnings", "--socket-timeout", "20")

Progress = Callable[[str, float], None]  # (message, fraction 0..1, or -1 if unknown)


def tools_dir() -> Path:
    base = os.environ.get("POVFORGE_STATE") or os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "povforge" / "tools"


def hlae_exe() -> Path:
    return tools_dir() / "hlae" / "HLAE.exe"


def compatible_hlae(exe: Path) -> bool:
    """Official archives start their changelog with the bundled HLAE release."""
    try:
        with exe.with_name("changelog.xml").open("rb") as stream:
            header = stream.read(2048)
    except OSError:
        return True  # A custom build may not ship the release changelog.
    version = re.search(rb"<name>HLAE</name>\s*<version>(\d+)\.(\d+)\.(\d+)</version>", header)
    return not version or tuple(map(int, version.groups())) >= (2, 193, 2)


def ffmpeg_exe() -> Path:
    return tools_dir() / "ffmpeg" / "bin" / "ffmpeg.exe"


def bundled_ffmpeg() -> Path | None:
    """The ffmpeg.exe that ships with the packaged app, if this is the packaged app."""
    if not getattr(sys, "frozen", False):
        return None
    exe = Path(sys.executable).resolve().parent / "ffmpeg" / "ffmpeg.exe"
    return exe if exe.is_file() else None


def find_ffmpeg(configured: str = "ffmpeg") -> str | None:
    """A configured path wins; then the bundled copy, the downloaded one, PATH, usual places."""
    if configured and configured != "ffmpeg" and Path(configured).is_file():
        return configured
    bundled = bundled_ffmpeg()
    if bundled:
        return str(bundled)
    if ffmpeg_exe().is_file():
        return str(ffmpeg_exe())
    on_path = shutil.which(configured or "ffmpeg")
    if on_path:
        return on_path
    for p in _usual_ffmpeg_places():
        if p.is_file():
            return str(p)
    return None


def _usual_ffmpeg_places() -> list[Path]:
    """Where people usually put ffmpeg on Windows (for when PATH isn't set up)."""
    local = Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
    pf = Path(os.environ.get("ProgramFiles", "C:/Program Files"))
    return [Path("C:/ffmpeg/bin/ffmpeg.exe"), pf / "ffmpeg/bin/ffmpeg.exe",
            local / "Microsoft/WinGet/Links/ffmpeg.exe", Path.home() / "scoop/shims/ffmpeg.exe",
            Path("C:/ProgramData/chocolatey/bin/ffmpeg.exe")]


class _ReleaseRedirect(urllib.request.HTTPRedirectHandler):
    """Only the asset CDN may receive a redirect. Metadata stays on the API host."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        dest = urlsplit(newurl)
        if (urlsplit(req.full_url).netloc == "api.github.com" or dest.scheme != "https" or
                dest.netloc not in {"release-assets.githubusercontent.com", "objects.githubusercontent.com",
                                    "github-releases.githubusercontent.com"}):
            raise RuntimeError("Unexpected redirect while downloading a GitHub release.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _get(url: str, accept: str | None = None):
    req = urllib.request.Request(url, headers={"User-Agent": "cs2-povforge"})
    if accept:
        req.add_header("Accept", accept)
    if url in (HLAE_API, YTDLP_API) or url.startswith(_RELEASE_SOURCES):
        return urllib.request.build_opener(_ReleaseRedirect()).open(req, timeout=60)
    return urllib.request.urlopen(req, timeout=60)


def _download(url: str, dest: Path, what: str, progress: Progress | None) -> None:
    with _get(url) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while chunk := r.read(1 << 20):
            f.write(chunk)
            done += len(chunk)
            if progress:
                progress(f"Downloading {what} ({done >> 20} MB)", done / total if total else -1)


def _sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _verified_download(url: str, dest: Path, digest: str, what: str, progress: Progress | None) -> None:
    if not url.startswith(_RELEASE_SOURCES):
        raise RuntimeError(f"Unexpected download address for {what}.")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise RuntimeError(f"Missing or invalid SHA-256 checksum for {what}.")
    _download(url, dest, what, progress)
    if not dest.stat().st_size or _sha256(dest) != digest:
        raise RuntimeError(f"{what} failed the SHA-256 checksum. Nothing was installed. "
                           f"{what} 的 SHA-256 校验失败，未安装。")


def _replace_directory(src: Path, target: Path) -> None:
    """Stage on the same volume. Keep the backup outside the temporary tree even if rollback fails."""
    try:
        info = target.lstat()
    except FileNotFoundError:
        src.rename(target)
        return
    if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise RuntimeError(f"The component directory is occupied by a file or link: {target.name}")
    backup = target.with_name(f".{target.name}.previous-{uuid.uuid4().hex}")
    target.rename(backup)
    try:
        src.rename(target)
    except BaseException:
        backup.rename(target)
        raise
    shutil.rmtree(backup, ignore_errors=True)


def _extract(zip_path: Path, target: Path, strip_top: bool, *,
             required: tuple[str, ...] = (), omit: tuple[str, ...] = ()) -> None:
    """Check the complete staged tree before replacing an existing installation."""
    with tempfile.TemporaryDirectory(dir=target.parent) as staging:
        tmp = Path(staging) / "unpacked"
        tmp.mkdir()
        with zipfile.ZipFile(zip_path) as z:
            seen: set[PureWindowsPath] = set()
            for m in z.infolist():
                path = PureWindowsPath(m.filename)
                # zipfile normalizes invalid characters on Windows. Reject names
                # that can silently overwrite another member during extraction.
                if (path in seen or path.anchor or ".." in path.parts or re.search(r'[<>:"|?*\x00-\x1f]', m.orig_filename)
                        or any(p.endswith((" ", ".")) or PureWindowsPath(p).is_reserved() for p in path.parts)
                        or stat.S_ISLNK(m.external_attr >> 16)):
                    raise RuntimeError(f"Unsafe path in {zip_path.name}: {m.filename}")
                seen.add(path)
            z.extractall(tmp)
        entries = list(tmp.iterdir())
        src = entries[0] if strip_top and len(entries) == 1 and entries[0].is_dir() else tmp
        for name in required:
            if not (src / name).is_file() or not (src / name).stat().st_size:
                raise RuntimeError(f"{zip_path.name} is missing {name}. Nothing was installed.")
        for name in omit:
            (src / name).unlink(missing_ok=True)
        _replace_directory(src, target)


def _hlae_url_for(tag: str) -> str:
    # tag "v2.192.8" -> asset "hlae_2_192_8.zip"
    return f"{HLAE_DOWNLOAD}{tag}/hlae_{tag.lstrip('v').replace('.', '_')}.zip"


def _ytdlp_url_for(tag: str) -> str:
    return f"{YTDLP_DOWNLOAD}{tag}/yt-dlp.exe"


class _Release(NamedTuple):
    tag: str
    url: str
    sha256: str


def _latest_release(api: str, known_tag: str, known_sha256: str,
                    url_for: Callable[[str], str], installed: bool) -> _Release:
    """Trust the official GitHub API for newer releases. A known tag must also match its local pin."""
    try:
        with _get(api, "application/vnd.github+json") as r:
            release = json.load(r)
    except OSError as e:
        # A rate-limited API must never lead to an unchecked download or a downgrade.
        if not installed:
            return _Release(known_tag, url_for(known_tag), known_sha256)
        raise RuntimeError("Could not check the official GitHub release. No update was installed.") from e
    except ValueError as e:
        raise RuntimeError("Invalid GitHub release metadata.") from e

    invalid = RuntimeError("Invalid GitHub release, unexpected asset address or missing SHA-256 checksum.")
    if not isinstance(release, dict) or release.get("draft") or release.get("prerelease"):
        raise invalid
    tag = release.get("tag_name")
    pattern = (r"v[0-9]+\.[0-9]+\.[0-9]+" if known_tag.startswith("v")
               else r"[0-9]{4}\.[0-9]{2}\.[0-9]{2}(?:\.[0-9]+)?")
    if not isinstance(tag, str) or len(tag) > 64 or not re.fullmatch(pattern, tag):
        raise invalid
    version = tuple(map(int, tag.removeprefix("v").split(".")))
    known = tuple(map(int, known_tag.removeprefix("v").split(".")))
    if version < known or (version == known and tag != known_tag):
        raise invalid
    url = url_for(tag)
    name = url.rsplit("/", 1)[1]
    assets = release.get("assets")
    if not isinstance(assets, list):
        raise invalid
    matches = [a for a in assets if isinstance(a, dict) and a.get("name") == name]
    if (len(matches) != 1 or matches[0].get("browser_download_url") != url
            or matches[0].get("state") != "uploaded"):
        raise invalid
    digest = matches[0].get("digest")
    if not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise invalid
    sha = digest.removeprefix("sha256:")
    if tag == known_tag and sha != known_sha256:
        raise RuntimeError("The GitHub release does not match its pinned SHA-256 checksum.")
    return _Release(tag, url, sha)


def _hlae_release() -> _Release:
    return _latest_release(HLAE_API, HLAE_KNOWN_TAG, HLAE_SHA256, _hlae_url_for, hlae_exe().is_file())


def latest_hlae() -> tuple[str, str]:
    """(tag, zip url) of the newest HLAE release."""
    release = _hlae_release()
    return release.tag, release.url


def install_hlae(progress: Progress | None = None) -> Path:
    tools_dir().mkdir(parents=True, exist_ok=True)
    if progress:
        progress("Looking up the latest HLAE release", -1)
    tag, url, digest = _hlae_release()
    with tempfile.TemporaryDirectory(dir=tools_dir()) as staging:
        zip_path = Path(staging) / "hlae.zip"
        _verified_download(url, zip_path, digest, f"HLAE {tag}", progress)
        if progress:
            progress("Unpacking HLAE", -1)
        _extract(zip_path, hlae_exe().parent, strip_top=False, required=("HLAE.exe",))
    return hlae_exe()


def install_ffmpeg(progress: Progress | None = None) -> Path:
    tools_dir().mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=tools_dir()) as staging:
        zip_path = Path(staging) / "ffmpeg.zip"
        _verified_download(FFMPEG_URL, zip_path, FFMPEG_SHA256, "FFmpeg", progress)
        if progress:
            progress("Unpacking FFmpeg", -1)
        _extract(zip_path, tools_dir() / "ffmpeg", strip_top=True,
                 required=("bin/ffmpeg.exe", "bin/ffprobe.exe"), omit=("bin/ffplay.exe",))
    return ffmpeg_exe()


# --- yt-dlp: fetching a finished video from a link (to read its style) -------------------

_YTDLP_LOCK = threading.Lock()
# Only trust a newer digest obtained in this process. A writable file beside the
# executable cannot prove which build an earlier installation actually checked.
_ytdlp_release: _Release | None = None


def ytdlp_exe() -> Path:
    return tools_dir() / "yt-dlp.exe"


def _windows_ytdlp(progress: Progress | None) -> Path:
    global _ytdlp_release
    exe = ytdlp_exe()
    installed = exe.is_file()
    digest = _sha256(exe) if installed else ""
    known = _ytdlp_release or _Release(YTDLP_KNOWN_TAG, _ytdlp_url_for(YTDLP_KNOWN_TAG), YTDLP_SHA256)
    if digest == known.sha256:
        # Windows can round the same instant differently in time.time() and
        # stat().st_mtime. Compare the original timestamps after verification.
        modified_ns = exe.stat().st_mtime_ns
        age_ns = time.time_ns() - modified_ns
        if 0 <= age_ns < YTDLP_REFRESH_DAYS * 86400 * 1_000_000_000:
            return exe
    if progress:
        progress("Checking the latest yt-dlp release", -1)
    release = _latest_release(YTDLP_API, known.tag, known.sha256, _ytdlp_url_for, installed)
    if digest == release.sha256:
        # The metadata lookup could have taken a minute. Do not bless a file
        # replaced during that request based on the hash read before it.
        if _sha256(exe) != digest:
            raise RuntimeError("yt-dlp changed during the SHA-256 check. Please try again.")
        os.utime(exe)
    else:
        tools_dir().mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=tools_dir()) as staging:
            part = Path(staging) / "yt-dlp.part"
            _verified_download(release.url, part, release.sha256, "yt-dlp", progress)
            part.replace(exe)
    _ytdlp_release = release
    return exe


def find_ytdlp(progress: Progress | None = None) -> list[str]:
    """Use the verified Windows download, or the user's yt-dlp installation on other platforms."""
    if sys.platform == "win32":
        with _YTDLP_LOCK:
            return [str(_windows_ytdlp(progress))]
    on_path = shutil.which("yt-dlp")
    if on_path:
        return [on_path]
    return [sys.executable, "-m", "yt_dlp"]
