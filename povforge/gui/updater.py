"""Updates: the newest release on GitHub, and installing it from inside the app.

Tests replace latest_release, can_self_update and run_installer here, in this module."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from contextlib import contextmanager
from pathlib import Path

from .prefs import app_dir


RELEASES_API = "https://api.github.com/repos/Chester-chs/CS2-povforge/releases/latest"
RELEASES_PAGE = "https://github.com/Chester-chs/CS2-povforge/releases/latest"


def _version_tuple(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3])


DOWNLOADS = "https://github.com/Chester-chs/CS2-povforge/releases/download/"
SETUP_ASSET = "PovForge-Setup.exe"
FILES_ASSET = "PovForge-windows.zip"     # the whole app, file by file: updates fetch only what changed
MANIFEST_ASSET = "PovForge-manifest.json"
SUMS_ASSET = "SHA256SUMS.txt"            # "<sha256>  <file>" lines; readable without GitHub's API
PROJECT_PAGES = "https://github.com/Chester-chs/CS2-povforge/"
RELEASE_TAG = re.compile(r"v[0-9A-Za-z.-]{1,40}")    # the only tags used to build download addresses


def _plain_notes(md: str, limit: int = 3000) -> str:
    """Release notes as plain text for the update sheet. Both languages are kept (the page
    shows the reader's), so the limit leaves room for both."""
    md = re.split(r"(?m)^\*\*Windows", (md or "").replace("\r", ""))[0]   # what's new only, not install help
    md = re.sub(r"(?m)^\*\*What's new.*\n", "", md)
    md = re.sub(r"(?m)^#{1,6}[ \t]*PovForge v\d[^\n]*\n?", "", md)   # the release title: the sheet has its own
    md = re.sub(r"(?m)^#{1,6}[ \t]+", "", md)                      # "### Heading" -> "Heading"
    md = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", md)             # [text](url) -> text
    md = md.replace("**", "").replace("`", "")
    md = re.sub(r"\n{3,}", "\n\n", md).strip()
    return md if len(md) <= limit else md[:limit].rsplit("\n", 1)[0] + "\n…"


def _published_sha256(tag: str, name: str) -> str:
    """The checksum a release lists for one of its files, "" when it lists none."""
    import urllib.request
    if not RELEASE_TAG.fullmatch(tag):
        return ""
    try:
        req = urllib.request.Request(f"{DOWNLOADS}{tag}/{SUMS_ASSET}", headers={"User-Agent": "PovForge"})
        with urllib.request.urlopen(req, timeout=10) as r:
            text = r.read(65536).decode("ascii", "replace")
    except Exception:
        return ""
    matches = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == name and re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
            matches.append(parts[0].lower())
    return matches[0] if len(matches) == 1 else ""


def latest_release() -> dict:
    """The newest release: version, page, installer url/size/sha256, notes. Raises on failure."""
    import urllib.request
    try:
        req = urllib.request.Request(RELEASES_API, headers={"User-Agent": "PovForge",
                                                           "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            data = json.load(r)
        tag = data.get("tag_name", "")
        if not RELEASE_TAG.fullmatch(tag) or data.get("draft") or data.get("prerelease"):
            raise ValueError("Unexpected release tag.")
        prefix = f"{DOWNLOADS}{tag}/"
        info = {"version": tag.lstrip("v"), "url": data.get("html_url", RELEASES_PAGE),
                "notes": _plain_notes(data.get("body", "")), "setup": "", "size": 0, "sha256": ""}
        for name in (FILES_ASSET, SETUP_ASSET, MANIFEST_ASSET):
            matches = [a for a in data.get("assets", []) if isinstance(a, dict) and a.get("name") == name]
            if len(matches) != 1:
                continue
            a = matches[0]
            if a.get("browser_download_url") != prefix + name or a.get("state", "uploaded") != "uploaded":
                continue
            digest = re.fullmatch(r"sha256:([a-fA-F0-9]{64})", a.get("digest") or "")
            if name == FILES_ASSET:
                info["zip"] = a.get("browser_download_url", "")
            if name == MANIFEST_ASSET and digest and data.get("immutable") is True:
                # GitHub independently records this asset's hash and locks it to the release.
                # Never use a checksum that only came from inside the downloaded ZIP.
                info["manifest_sha256"] = digest[1].lower()
            if name == SETUP_ASSET:
                info["setup"] = a.get("browser_download_url", "")
                info["size"] = int(a.get("size") or 0)
                if digest:
                    info["sha256"] = digest[1].lower()
    except Exception:
        # API blocked or rate-limited: the release page redirects to the newest tag
        req = urllib.request.Request(RELEASES_PAGE, headers={"User-Agent": "PovForge"})
        with urllib.request.urlopen(req, timeout=10) as r:
            url = r.geturl()
        tag = url.rstrip("/").rsplit("/", 1)[-1]
        if not RELEASE_TAG.fullmatch(tag) or url.rstrip("/") != PROJECT_PAGES + "releases/tag/" + tag:
            raise RuntimeError("Couldn't find the latest release.")
        info = {"version": tag.lstrip("v"), "url": url, "notes": "",
                "setup": f"{DOWNLOADS}{tag}/{SETUP_ASSET}", "size": 0, "sha256": "",
                "zip": f"{DOWNLOADS}{tag}/{FILES_ASSET}"}
    if not info["setup"].startswith(DOWNLOADS):
        info["setup"] = ""        # only ever download our own release assets
    if info["setup"] and not info["sha256"]:
        info["sha256"] = _published_sha256(tag, SETUP_ASSET)     # no API answer, or an asset without a digest
    if not str(info["url"]).startswith(PROJECT_PAGES):
        info["url"] = RELEASES_PAGE
    if not info.get("zip", "").startswith(DOWNLOADS):
        info["zip"] = ""
    return info


def check_update(current: str) -> dict | None:
    """Newest release on GitHub if it's newer than this one (quietly None on any problem)."""
    try:
        info = latest_release()
    except Exception:
        return None
    if info["version"] and _version_tuple(info["version"]) > _version_tuple(current):
        return info
    return None


def can_self_update() -> bool:
    """Only the installed Windows app can update itself (it was put there by the installer)."""
    return sys.platform == "win32" and getattr(sys, "frozen", False) and \
        (Path(sys.executable).parent / "unins000.exe").is_file()


class Updater:
    """Check for a new version, download its installer, run it quietly and quit.
    The installer closes this app, installs over it and opens the new version."""

    def __init__(self, current: str, busy, quit_app):
        # busy() says what an update has to wait for ("recording", "checking" a finished
        # video, "reading" a demo), or gives a false value; True counts as a recording.
        self.current, self.busy, self.quit_app = current, busy, quit_app
        self.lock = threading.Lock()
        self.checked = threading.Condition(self.lock)
        self._preparing = 0
        self.state, self.info, self.error, self.fraction, self.done_mb = "idle", None, "", -1.0, 0
        self.total_mb = 0
        self.waiting_for = ""

    def status(self) -> dict:
        with self.lock:
            return self.status_unlocked()

    def check(self) -> dict:
        with self.checked:
            if self.state == "checking":
                # The sheet expects a finished check. A second lookup could
                # finish late and replace an active download's state.
                self.checked.wait_for(lambda: self.state != "checking")
                return self.status_unlocked()
            if self.state in ("downloading", "installing"):
                return self.status_unlocked()
            self.state, self.error, self.waiting_for = "checking", "", ""
        info = None
        try:
            info = latest_release()
            newer = bool(info["version"]) and _version_tuple(info["version"]) > _version_tuple(self.current)
            state, error = "available" if newer else "current", ""
        except Exception as e:
            state, error = "error", str(e)
        with self.checked:
            self.info = info if state == "available" else None
            self.state, self.error = state, error
            self.checked.notify_all()
            return self.status_unlocked()

    def status_unlocked(self) -> dict:
        return {"state": self.state, "current": self.current, "info": self.info, "error": self.error,
                "busy": self.waiting_for, "fraction": self.fraction, "done_mb": self.done_mb, "total_mb": self.total_mb,
                "can_install": can_self_update() or bool(os.environ.get("POVFORGE_PLACEHOLDER"))}

    def install(self) -> dict:
        with self.lock:
            fresh = self.state not in ("available", "downloading", "installing")
        if fresh:                       # not looked up by this updater yet (or a while ago): do it now
            self.check()
        with self.lock:
            if self.state in ("downloading", "installing"):
                return self.status_unlocked()
            if self.state != "available" or not self.info or not self.info.get("setup"):
                if self.state == "available":
                    self.state, self.error = "error", "This release has no installer to download."
                return self.status_unlocked()
            if self._defer_unlocked():
                return self.status_unlocked()
            self.total_mb = 0
            self.state, self.error, self.fraction, self.done_mb = "downloading", "", 0.0, 0
        try:
            threading.Thread(target=self._work, daemon=True).start()
        except (OSError, RuntimeError) as exc:
            # Without a worker nothing can advance or clear the download.
            with self.lock:
                self.state, self.error = "error", f"Could not start the update download: {exc}"
                self.fraction, self.done_mb, self.total_mb = -1.0, 0, 0
        return self.status()

    @contextmanager
    def recording_start(self):
        """Reserve the handoff from a preflight or queue decision to a running job.

        Use the same lock as _begin_install, but never hold it for slow I/O.
        Queue dispatch and direct Job.start can nest, and multiple windows
        can preflight concurrently, so each caller owns one reservation.
        """
        with self.lock:
            allowed = self.state != "installing"
            if allowed:
                self._preparing += 1
        try:
            yield allowed
        finally:
            if allowed:
                with self.lock:
                    self._preparing -= 1

    def _defer_unlocked(self) -> bool:
        """Downloads can outlast a change in recording or inspection activity."""
        reason = "recording" if self._preparing else self.busy()
        if reason:
            self.state, self.error = "available", "busy"
            self.waiting_for = reason if isinstance(reason, str) else "recording"
            return True
        self.waiting_for = ""
        return False

    def _begin_install(self) -> bool:
        with self.lock:
            if self._defer_unlocked():
                return False
            self.state, self.fraction = "installing", 1.0
            return True

    def _quit_after_launch(self) -> None:
        # Once the helper owns the update, never fall back to another
        # installer, even if the window fails to close.
        try:
            time.sleep(1.5)
            self.quit_app()
        except Exception as exc:
            with self.lock:
                self.error = str(exc)

    def _work(self) -> None:
        info = self.info or {}
        if info.get("zip") and info.get("manifest_sha256") and can_self_update():
            from ..selfupdate import LocalConflict
            try:
                self._delta(info)
                return
            except LocalConflict as e:
                with self.lock:
                    self.state, self.error = "error", str(e)
                return
            except Exception as e:          # fall back to the full installer
                print(f"Incremental update failed, using the installer: {e}", flush=True)
                with self.lock:
                    self.state, self.fraction, self.done_mb, self.total_mb = "downloading", 0.0, 0, 0
        self._full(info)

    def _delta(self, info: dict) -> None:
        """Download only the files that changed, swap them in after quitting."""
        from .. import selfupdate

        def progress(done: int, total: int) -> None:
            with self.lock:
                self.done_mb, self.total_mb = done >> 20, max(1, round(total / 1048576))
                self.fraction = done / total if total else -1.0
        # The helper owns and clears the entire work directory. Never give it a
        # shared path that could hold a previous update's recovery files.
        state = app_dir()
        state.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix="update-", dir=state))
        try:
            plan = selfupdate.prepare(selfupdate.app_dir(), info["zip"], self.current, work, progress,
                                      manifest_sha256=info["manifest_sha256"], expected_version=info["version"])
            print(f"Update {self.current} -> {plan['version']}: {len(plan['changed'])} file(s), "
                  f"{plan['bytes'] / 1048576:.1f} MB", flush=True)
            if not self._begin_install():
                shutil.rmtree(work, ignore_errors=True)
                return
            selfupdate.apply(selfupdate.app_dir(), work, plan, state / "update.log", wait_pid=os.getpid())
        except Exception:
            shutil.rmtree(work, ignore_errors=True)
            raise
        self._quit_after_launch()

    def _full(self, info: dict) -> None:
        import hashlib
        import urllib.request
        folder = None
        try:
            if not info.get("sha256"):
                # Never run an installer that cannot be compared with what the release published.
                webbrowser.open(info.get("url") or RELEASES_PAGE)
                raise RuntimeError("This update could not be checked automatically, so it was not installed. "
                                   f"The release page was opened: download {SETUP_ASSET} there.")
            folder = Path(tempfile.mkdtemp(prefix="povforge-update-"))
            dest = folder / f"PovForge-Setup-{info['version']}.exe"
            h = hashlib.sha256()
            req = urllib.request.Request(info["setup"], headers={"User-Agent": "PovForge"})
            with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
                total = int(r.headers.get("Content-Length") or info.get("size") or 0)
                done = 0
                while chunk := r.read(1 << 20):
                    f.write(chunk)
                    h.update(chunk)
                    done += len(chunk)
                    with self.lock:
                        self.done_mb = done >> 20
                        self.fraction = done / total if total else -1.0
            if info.get("size") and done != info["size"]:
                raise RuntimeError("The download is incomplete. Try again.")
            if h.hexdigest() != info["sha256"]:
                raise RuntimeError("The download doesn't match the release (checksum differs). Try again.")
            installed = can_self_update()
            if not installed and not os.environ.get("POVFORGE_PLACEHOLDER"):
                raise RuntimeError("Only an installed Windows app can run the automatic update.")
            if not self._begin_install() or not installed:
                return
            run_installer(dest)
            folder = None  # The detached installer is now using this file.
            self._quit_after_launch()
        except Exception as e:
            with self.lock:
                self.state, self.error = "error", str(e)
        finally:
            if folder is not None:
                shutil.rmtree(folder, ignore_errors=True)


def run_installer(setup: Path) -> None:
    """Start the installer on its own (it must outlive this app). /SILENT shows only a
    progress window; /update=1 makes it open the new PovForge when it's done."""
    flags = 0x00000008 | 0x00000200          # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([str(setup), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", "/update=1"],
                     creationflags=flags, close_fds=True, cwd=str(setup.parent))
