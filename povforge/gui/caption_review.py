"""The caption review step of the local page: prepare in the background, save, confirm, listen, look.

Nothing here opens CS2. A selection is recognised and proofread first; the queue then receives a
confirmed set by its SHA-256 and never asks the recogniser again.
"""
from __future__ import annotations

import base64
from pathlib import Path
import secrets
import subprocess
import tempfile
import threading
import time


BUSY = "上一段字幕仍在准备，请稍候。 The previous captions are still being prepared."
BAD = "请先选择比赛和解说录像。 Choose a demo and a broadcast."
FAILED = ("无法准备字幕，请检查录像、分集、可用空间或网络后重试。 "
          "Could not prepare the captions. Check the broadcast, episode, free space or network, then retry.")
KEEP_JOBS = 8
ACTIVE_JOBS = 3         # preparations that are wanted: one runs, the others wait their turn
OPEN_JOBS = 12          # with the cancelled ones that have not reached a place to stop yet


INVALID = "字幕请求无效。 Invalid caption request."
CHANGED = ("字幕已有更新，已为你载入最新内容，请检查后再确认。 "
           "The captions were updated. The latest are loaded: check them, then confirm.")
MOVED = ("字幕已在另一处修改，已为你载入最新内容。 "
         "The captions were changed elsewhere. The latest are loaded.")
OTHER_SELECTION = ("另一个窗口已切换选段，请重新打开字幕校对。 "
                   "Another window changed the selection. Reopen the caption review.")


def _written(exc: Exception) -> bool:
    """Was this message written for the user? Those are in both languages. What Python or the
    system says on its own (a parser's position, a folder that is not inside another) is not."""
    return isinstance(exc, (ValueError, RuntimeError)) and not isinstance(exc, UnicodeError) and "。" in str(exc)


def _message(exc: Exception) -> str:
    """Only messages written for the user are passed on; a raw system error says nothing to them."""
    return str(exc)[:600] if _written(exc) else FAILED


class Reviews:
    """One per server. ``rows`` validates a posted selection exactly as the queue does;
    ``grant`` turns a cache file into a one-session media address."""

    def __init__(self, app, files: set[str], *, rows, source, config, work, library, grant, keep_alive):
        from ..commentary.review import Store
        from .prefs import app_dir

        self.app, self.files = app, files
        self._rows, self._source, self._config, self._work = rows, source, config, work
        self._library, self._grant, self._keep_alive = library, grant, keep_alive
        self.lock = threading.Lock()
        self.work_lock = threading.Lock()       # one selection is prepared at a time
        self.preview_lock = threading.Lock()
        self.jobs: dict[str, dict] = {}
        self.store = Store(app_dir() / "captions")
        # A tab can close while its autosave is still on the wire. Only its own last write can
        # advance the closing request's revision. This table is accessed under the store lock.
        self.last_save: dict[str, tuple[int, str]] = {}

    # --- requests ------------------------------------------------------------------------------

    def handle(self, action: str, body) -> tuple[dict, int]:
        from ..commentary.review import Stale, view
        if not isinstance(body, dict):
            return {"error": BAD}, 400
        try:
            if action == "prepare":
                return self.prepare(body), 200
            if action == "status":
                return self.status(body.get("job")), 200
            if action == "cancel":
                return self.cancel(body.get("job")), 200
            if action == "load":
                return {"draft": view(self.store.require(body.get("id")))}, 200
            if action == "save":
                with self.store.lock:
                    self._current(body, MOVED, after=body.get("after"))
                    name, token = body["id"], body.get("save_id")
                    draft = self.store.update(name, body.get("changes"))
                    self.last_save.pop(name, None)
                    if isinstance(token, str) and 0 < len(token) <= 64:
                        if len(self.last_save) >= OPEN_JOBS:
                            self.last_save.pop(next(iter(self.last_save)))
                        self.last_save[name] = (draft["revision"], token)
                return {"revision": draft["revision"]}, 200
            if action == "confirm":
                with self.store.lock:       # the last edits and the freeze are one step: nothing slips between
                    if not isinstance(body.get("request"), str) or not body["request"]:
                        raise ValueError(INVALID)
                    self._current(body, CHANGED)
                    if body.get("changes"):
                        self.store.update(body.get("id"), body.get("changes"))
                    return self.store.confirm(body.get("id"), body.get("request")), 200
            if action == "audio":
                return self.audio(body), 200
            if action == "preview":
                return self.preview(body), 200
            if action == "find":
                return self.find(body), 200
        except Stale as exc:
            try:
                draft = self.store.require(body.get("id"))
                current = view(draft) if body.get("request", draft["request"]) == draft["request"] else None
            except (ValueError, RuntimeError):
                current = None
            return {"error": str(exc), "stale": True, "draft": current}, 409
        except ValueError as exc:
            # The checks shared with the queue answer in plain English sentences; those pass as they are.
            text = str(exc)
            plain = type(exc) is ValueError and text.isascii() and 0 < len(text) <= 200 and not set(text) & set("\\/:'\"")
            return {"error": text[:600] if _written(exc) or plain else INVALID}, 400
        except (KeyError, TypeError, OverflowError, AttributeError):
            return {"error": INVALID}, 400
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            return {"error": _message(exc)}, 409
        except Exception as exc:        # the page gets a sentence; the console gets the kind of error
            print(f"Caption review: {action} failed: {type(exc).__name__}", flush=True)
            return {"error": FAILED}, 500
        return {"error": "not found"}, 404

    def _current(self, body: dict, message: str, *, after=None) -> dict:
        from ..commentary.review import Stale
        seen = body.get("revision")
        if seen is None:
            raise ValueError(INVALID)
        draft = self.store.require(body.get("id"))
        if "request" in body and body["request"] != draft.get("request"):
            raise ValueError(OTHER_SELECTION)
        revision = draft["revision"]
        if type(seen) is not int or (revision != seen and not (
                isinstance(after, str) and revision == seen + 1
                and self.last_save.get(body["id"]) == (revision, after))):
            raise Stale(message)
        return draft

    def _selection(self, body: dict):
        """The same checks as adding to the queue, and the same name for the selection."""
        from ..commentary import ranges, review
        from ..reel import ReelItem

        src = body.get("commentary")
        language = body.get("commentary_subtitles", "auto")
        if (not isinstance(src, str) or not src.strip() or not isinstance(body.get("items"), list)
                or not 1 <= len(body["items"]) <= 1000):
            raise ValueError(BAD)
        src = src.strip()
        if not src.lower().startswith("https://") and src not in self.files:
            raise ValueError("请用文件选择框选择赛事录像。 Choose the broadcast in the video file dialog.")
        rows = self._rows(body["items"], src)
        source = self._source(src, {"kind": "reel", "reel": rows, "commentary_subtitles": language})
        if language == "off":
            raise ValueError("字幕已关闭，无需校对。 Subtitles are off.")
        demo = rows[0]["demo"]
        if not any(r["path"] == demo for r in self._library()["demos"]):
            raise ValueError("请从比赛库选择一场比赛。 Choose one demo from the library.")
        items = [ReelItem(**{k: v for k, v in row.items() if k not in ("name", "teammate_name")}) for row in rows]
        return ranges.group_rounds(items), source, language, review.request_digest(rows, source, language)

    def prepare(self, body: dict) -> dict:
        items, source, language, request = self._selection(body)
        redo, retry = body.get("redo", []), body.get("retry", False)
        if (not isinstance(redo, list) or len(redo) > 400 or type(retry) is not bool or (retry and len(redo) != 1)
                or not all(isinstance(k, str) and len(k) == 32 and not set(k) - set("0123456789abcdef") for k in redo)):
            raise ValueError(BAD)
        scope = revision = None
        if redo:
            with self.store.lock:
                draft = self._current({**body, "request": request}, MOVED)
                if not set(redo).issubset(draft["order"]):
                    raise ValueError(INVALID)
                if retry and draft["segments"][redo[0]]["status"] != "failed":
                    raise ValueError(INVALID)
                scope, revision = draft["scope"], draft["revision"]
        with self.lock:
            for job in self.jobs.values():
                # The page asks again after a reload or a double click: follow the work already under way.
                if (job["state"] == "running" and not job["cancel"].is_set() and job["request"] == request
                        and (job["expected_scope"], job["expected_revision"]) == (scope, revision)
                        and job["redo"] == frozenset(redo) and job["retry"] == retry):
                    return {"job": job["id"]}
            # A cancelled preparation ends at its next step, or at once if it is being recognised. Until
            # then its thread is alive, so it does not block a new request but still counts to a ceiling.
            open_jobs = [j for j in self.jobs.values() if j["state"] == "running"]
            if (sum(1 for j in open_jobs if not j["cancel"].is_set()) >= ACTIVE_JOBS
                    or len(open_jobs) >= OPEN_JOBS):
                raise RuntimeError(BUSY)
            job = {"id": secrets.token_urlsafe(12), "state": "running", "stage": "wait", "done": 0, "total": 0,
                   "error": "", "draft": None, "recovered": False, "request": request, "redo": frozenset(redo),
                   "expected_scope": scope, "expected_revision": revision, "retry": retry,
                   "cancel": threading.Event(), "started": time.time()}
            for name in [k for k, j in self.jobs.items() if j["state"] != "running"][:-KEEP_JOBS]:
                del self.jobs[name]
            self.jobs[job["id"]] = job
        threading.Thread(target=self._run, args=(job, items, source, language), daemon=True).start()
        return {"job": job["id"]}

    def _run(self, job: dict, items, source: str, language: str) -> None:
        from ..commentary import review

        def step(stage, done, total):
            with self.lock:
                job.update(stage=stage, done=done, total=total)

        try:
            with self._keep_alive():
                with self.work_lock:
                    if job["cancel"].is_set():
                        raise review.Cancelled
                    draft = review.build(self._config(), items, source, language, job["request"], self.store,
                                         log=lambda _: None, step=step, cancelled=job["cancel"].is_set,
                                         redo=job["redo"], label=source, expected_scope=job["expected_scope"],
                                         expected_revision=job["expected_revision"], retry=job["retry"])
                    self.store.prune({draft["scope"]})
                    # The saved draft could not be read and was set aside: this preparation started over.
                    recovered = self.store.take_recovered(draft["scope"])
                with self.lock:
                    job.update(state="done", draft=draft["scope"], recovered=recovered)
        except review.Cancelled:
            with self.lock:
                job["state"] = "cancelled"
        except review.Stale:
            with self.lock:
                job.update(state="error", stale=True, error=MOVED, draft=job["expected_scope"])
        except Exception as exc:        # a worker thread must always leave an answer for the page
            with self.lock:
                job.update(state="error", error=_message(exc))
        finally:
            self.app.last_seen = time.time()

    def _job(self, name) -> dict:
        job = self.jobs.get(name) if isinstance(name, str) else None
        if job is None:
            raise ValueError("这次字幕准备已结束，请重新开始。 This preparation has ended. Start it again.")
        return job

    def status(self, name) -> dict:
        from ..commentary.review import view
        with self.lock:
            job = self._job(name)
            answer = {k: job[k] for k in ("state", "stage", "done", "total", "error")}
            scope, recovered = job["draft"], job["recovered"]
            stale, request = job.get("stale"), job["request"]
            if job["state"] == "running" and job["cancel"].is_set():
                answer["stage"] = "cancel"
        if answer["state"] == "done" or stale:
            draft = self.store.require(scope)
            if draft.get("request") != request:
                answer.update(state="error", error=OTHER_SELECTION)
                return answer
            answer["draft"] = view(draft)
            if stale:
                answer["stale"] = True
            if recovered:
                answer["draft"]["recovered"] = True
        return answer

    def cancel(self, name) -> dict:
        with self.lock:
            job = self._job(name)
            job["cancel"].set()
            return {"state": job["state"]}

    def busy(self) -> bool:
        with self.lock:
            return any(j["state"] == "running" for j in self.jobs.values())

    # --- listening and looking -----------------------------------------------------------------

    def _segment(self, body: dict) -> dict:
        draft = self.store.require(body.get("id"))
        segment = draft["segments"].get(body.get("key")) if isinstance(body.get("key"), str) else None
        if segment is None or segment["key"] not in draft["order"]:
            raise ValueError("找不到这个片段，请重新打开字幕校对。 This piece is gone. Open the review again.")
        return segment

    def audio(self, body: dict) -> dict:
        from ..commentary import review
        segment = self._segment(body)
        file = review.voice_file(self._work(), segment)
        if file is None:
            raise ValueError("这个片段的试听已被清理，请点「重新准备试听」。 "
                             "The audio of this piece was cleared. Prepare it again.")
        folder = (self._work() / "commentary" / "voices-v1").absolute()
        return {"src": self._grant(file, folder, ".wav", "audio/wav"), "duration": segment["final"],
                "peaks": review.peaks(file)}

    def preview(self, body: dict) -> dict:
        """One caption as FFmpeg will draw it, on the shape of the video that will be recorded."""
        from .. import tools
        from ..commentary import review
        from .server import record_size

        if not self.preview_lock.acquire(timeout=4):
            raise RuntimeError(BUSY)
        try:
            width, height = record_size(self.app.prefs)
            size = (max(2, round(width * 720 / height / 2) * 2), 720)
            with tempfile.TemporaryDirectory(prefix="povforge-caption-") as tmp:
                image, scale = review.render_preview(body.get("text", ""), body.get("style"),
                                                     tools.find_ffmpeg() or "ffmpeg", Path(tmp), size=size)
            return {"image": "data:image/png;base64," + base64.b64encode(image).decode("ascii"), "scale": scale}
        finally:
            self.preview_lock.release()

    def find(self, body: dict) -> dict:
        from ..commentary.captions import language
        from ..commentary.inputs import normalize_source
        demo, src = body.get("demo"), body.get("commentary")
        if (not isinstance(demo, str) or not 0 < len(demo) <= 8192 or not isinstance(src, str) or not src.strip()
                or language(body.get("commentary_subtitles", "auto")) == "off"):
            return {"draft": None}
        try:
            label = normalize_source(src.strip())
        except ValueError:
            return {"draft": None}
        return {"draft": self.store.find(demo, label, body.get("commentary_subtitles", "auto"))}
