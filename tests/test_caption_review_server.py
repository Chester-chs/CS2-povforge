"""The local page prepares, saves and confirms captions; a queued task then owns its confirmed copy."""
import base64
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time

import pytest

from povforge.commentary import review, reviewed, service
from povforge.gui import prefs as gui_prefs, server
from test_caption_review import ONE, SAID, SPLIT, STAMP, Speaker, hear
from test_commentary_weapons import align, game
from test_gui import FakeJob
from test_gui_security import http_app, session_token  # noqa: F401


ADD = "/api/queue/add-reel"
REVIEW = "/api/commentary/review/"
ACTIONS = ("prepare", "status", "cancel", "load", "save", "confirm", "audio", "preview", "find")
AGAIN = "Review and confirm them again"


@pytest.fixture
def desk(http_app, monkeypatch, tmp_path):  # noqa: F811
    """The running page of one user: a listed demo, a picked broadcast and a recogniser that can be held."""
    app, output, authority, request = http_app
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path / "state"))
    app.job = FakeJob()
    app.job.busy = False
    app.queue = server.Queue(app.job, app.prefs, store=gui_prefs.app_dir() / "queue.json")
    headers = {"Origin": "http://" + authority, "X-Povforge-Token": session_token(request)}
    demo, video = tmp_path / "cast.dem", tmp_path / "cast.mp4"
    video.write_bytes(b"broadcast")
    os.utime(video, (STAMP, STAMP))
    Speaker.calls = []
    heard, gate = [], threading.Event()
    gate.set()

    def transcribe(path, language, prompt, stop=None):
        heard.append(language)
        assert gate.wait(20)
        return hear(path, language, prompt)

    monkeypatch.setattr(service, "VoiceExtractor", Speaker)
    monkeypatch.setattr(review.lyric_asr, "transcribe_voice", transcribe)
    monkeypatch.setattr(review.captions, "ensure_ready", lambda log: None)
    monkeypatch.setattr(server, "pick_file", lambda *a: str(video))

    def post(path, body, *, auth=True, raw=None, patient=False):
        payload = raw if raw is not None else json.dumps(body)
        if not patient:
            status, result = request(path, "POST", headers if auth else {}, payload)
            return status, json.loads(result)
        conn = http.client.HTTPConnection(*authority.split(":"), timeout=60)     # FFmpeg on a busy machine
        try:
            conn.request("POST", path, body=payload, headers=headers)
            answer = conn.getresponse()
            return answer.status, json.loads(answer.read())
        finally:
            conn.close()

    def stage(deaths):
        data = game(tmp_path, deaths)
        os.utime(demo, (STAMP, STAMP))
        align(monkeypatch, data)
        monkeypatch.setattr(service, "resolve_video", lambda *a: video)

    def row(n=1, **kw):
        return {"demo": str(demo.resolve()), "round": n, "mode": "kills", "steamid": "p", "name": "NiKo",
                "weapons": ["awp"], **kw}

    def body(*rows, **kw):
        return {"title": "NiKo", "items": list(rows) or [row()], "commentary": str(video.resolve()),
                "commentary_subtitles": "zh", **kw}

    def finish(job, seconds=20):
        deadline = time.time() + seconds
        while time.time() < deadline:
            status, answer = post(REVIEW + "status", {"job": job})
            assert status == 200, answer
            if answer["state"] != "running":
                return answer
            time.sleep(.03)
        pytest.fail("The preparation did not finish.")

    def prepare(deaths=ONE, *rows, **kw):
        stage(deaths)
        status, answer = post(REVIEW + "prepare", body(*rows, **kw))
        assert status == 200, answer
        done = finish(answer["job"])
        assert done["state"] == "done", done
        return done["draft"]

    stage(ONE)
    app.prefs.update(demo_folders=[], demo_files=[str(demo.resolve())])
    assert post("/api/pick", {"kind": "video", "purpose": "commentary"})[0] == 200
    return type("Desk", (), dict(app=app, post=staticmethod(post), stage=staticmethod(stage), row=staticmethod(row),
                                 body=staticmethod(body), finish=staticmethod(finish), prepare=staticmethod(prepare),
                                 heard=heard, gate=gate, demo=demo, video=video, tmp=tmp_path, headers=headers,
                                 authority=authority, request=staticmethod(request),
                                 store=review.Store(gui_prefs.app_dir() / "captions")))


def edit(desk, draft, n, text, *, at=0):
    rows = [dict(c) for c in draft["segments"][n]["captions"]]
    rows[at]["text"] = text
    seg = draft["segments"][n]
    return [{"key": seg["key"], "stamp": seg["stamp"], "captions": rows}]


def confirmed(desk, draft, text=None):
    """Save an edit when given, confirm, and name the frozen set."""
    payload = {"id": draft["id"], "request": draft["request"], "revision": draft["revision"]}
    if text is not None:
        payload["changes"] = edit(desk, draft, 0, text)
    status, done = desk.post(REVIEW + "confirm", payload)
    assert status == 200, done
    return done["sha256"]


# --- who may ask, and for what ------------------------------------------------------------------------

@pytest.mark.parametrize("action", ACTIONS + ("unknown",))
def test_every_review_action_needs_this_page_and_a_real_body(desk, action):
    assert desk.post(REVIEW + action, desk.body(), auth=False)[0] == 403
    for origin in ("https://example.invalid", "http://127.0.0.1:1"):
        status, _ = desk.request(REVIEW + action, "POST", {**desk.headers, "Origin": origin}, json.dumps(desk.body()))
        assert status == 403
    status, _ = desk.request(REVIEW + action, "POST", {"Origin": desk.headers["Origin"],
                                                       "X-Povforge-Token": "guess"}, "{}")
    assert status == 403
    assert desk.request(REVIEW + action)[0] in (403, 404)                 # reading never reaches an action
    if action == "unknown":
        assert desk.post(REVIEW + action, {})[0] == 404
        return
    for raw in ("[]", "7", '"text"', "null"):
        status, answer = desk.post(REVIEW + action, None, raw=raw)
        assert status == 400 and answer["error"]
    if action == "find":
        assert desk.post(REVIEW + action, {}) == (200, {"draft": None})
    elif action == "preview":
        assert desk.post(REVIEW + action, {"text": 7})[0] == 400
        assert desk.post(REVIEW + action, {"text": "x", "style": {"font": "Arial,1"}})[0] == 400
    else:
        status, answer = desk.post(REVIEW + action, {})
        assert status == 400 and answer["error"]
    assert not desk.app.job.started and not desk.app.queue.snapshot()["items"]
    assert not list((gui_prefs.app_dir() / "captions").rglob("*.json"))


def test_an_oversized_review_request_is_refused_unread(desk):
    status, answer = desk.request(REVIEW + "save", "POST", {**desk.headers, "Content-Length": str(9 * 1024 * 1024)}, "{}")
    assert status == 413 and "Too many captions" in json.loads(answer)["error"]
    # Without this page's token the size is never even considered.
    assert desk.request(REVIEW + "save", "POST", {"Content-Length": str(9 * 1024 * 1024)}, "{}")[0] == 403


def test_what_python_or_the_system_says_on_its_own_never_reaches_the_page(desk, monkeypatch):
    draft = desk.prepare()
    told = []
    for exc in (ValueError(f"'{desk.tmp}\\a' is not in the subpath of '{desk.tmp}\\b'"),
                json.JSONDecodeError("Expecting value", "{", 0), UnicodeDecodeError("utf-8", b"\xff", 0, 1, "bad"),
                KeyError("segments"), OSError(13, "Permission denied", str(desk.tmp)), RuntimeError("boom"),
                ZeroDivisionError("division by zero")):
        monkeypatch.setattr(review.Store, "require", lambda *a, exc=exc: (_ for _ in ()).throw(exc))
        status, answer = desk.post(REVIEW + "load", {"id": draft["id"]})
        told.append(answer["error"])
        assert status in (400, 409, 500) and "。" in answer["error"], exc
        assert not any(raw in answer["error"] for raw in (str(desk.tmp), "Expecting", "boom", "division", "codec",
                                                         "segments", "Permission")), exc
    assert len(told) == 7
    # A name no file can have finds nothing instead of failing.
    assert desk.post(REVIEW + "find", {"demo": "a\0b.dem", "commentary": str(desk.video.resolve()),
                                        "commentary_subtitles": "zh"}) == (200, {"draft": None})


def test_a_selection_is_checked_exactly_as_the_queue_checks_it(desk, monkeypatch):
    monkeypatch.setattr(review, "build", lambda *a, **kw: pytest.fail("An invalid selection reached the recogniser."))
    other = desk.tmp / "other.mp4"
    other.write_bytes(b"never picked")
    unlisted = desk.tmp / "unlisted.dem"
    unlisted.write_bytes(b"demo")
    good = desk.body()
    for wrong in ({"commentary": str(other)}, {"commentary": ""}, {"commentary": None}, {"commentary": ["x"]},
                  {"commentary": "https://example.org/video"}, {"commentary": "http://www.bilibili.com/video/BV1xx411c7mD/"},
                  {"commentary_subtitles": "off"}, {"commentary_subtitles": "fr"}, {"commentary_subtitles": True},
                  {"items": []}, {"items": None}, {"items": [None]}, {"items": "rows"}, {"items": [{}]},
                  {"items": [desk.row(demo=str(unlisted))]}, {"items": [desk.row(), desk.row(demo=str(unlisted))]},
                  {"items": [desk.row(mode="duel")]}, {"items": [desk.row(weapons=["../awp"])]},
                  {"items": [desk.row(round="one")]}, {"items": [desk.row(cut_start=10, cut_end=5)]},
                  {"items": [desk.row()] * 1001}, {"redo": "all"}, {"redo": ["short"]}, {"redo": [5]},
                  {"redo": ["0" * 32] * 401}):
        status, answer = desk.post(REVIEW + "prepare", {**good, **wrong})
        assert status == 400 and answer["error"], wrong
    assert getattr(desk.app, "inspecting", 0) == 0


# --- prepare, follow, cancel ------------------------------------------------------------------------

def test_preparing_recognises_in_the_background_and_returns_the_draft(desk):
    desk.gate.clear()
    desk.stage(SPLIT)
    status, first = desk.post(REVIEW + "prepare", desk.body())
    assert status == 200 and re.fullmatch(r"[\w-]{12,}", first["job"])
    deadline = time.time() + 10
    while not desk.heard and time.time() < deadline:
        time.sleep(.02)
    running = desk.post(REVIEW + "status", {"job": first["job"]})[1]
    assert running["state"] == "running" and running["stage"] == "speech" and (running["done"], running["total"]) == (1, 2)
    assert "draft" not in running
    # Asking again for the same selection follows the work under way; nothing starts twice.
    assert desk.post(REVIEW + "prepare", desk.body())[1] == first
    # The work files cannot be cleared from under a preparation, and the queue was not touched.
    assert desk.post("/api/workfiles/clean", {}) == (409, {"error": "busy"})
    assert not desk.app.job.started
    desk.gate.set()
    done = desk.finish(first["job"])
    assert done["state"] == "done" and done["error"] == "" and len(desk.heard) == 2
    draft = done["draft"]
    assert [s["status"] for s in draft["segments"]] == ["ok", "ok"]
    assert [c["text"] for c in draft["segments"][0]["captions"]] == SAID
    assert draft["language"] == "zh" and draft["demo"] == "cast.dem" and not draft["confirmed"]
    text = json.dumps(done)
    assert str(desk.tmp) not in text and "cast.mp4" not in text and "voices-v1" not in text
    assert desk.app.inspecting == 0
    # Later the same selection is ready at once.
    again = desk.prepare(SPLIT)
    assert again["revision"] == draft["revision"] and len(desk.heard) == 2
    assert desk.post(REVIEW + "load", {"id": draft["id"]})[1]["draft"] == again
    assert desk.post(REVIEW + "status", {"job": "nope"})[0] == 400
    assert desk.post(REVIEW + "status", {"job": 5})[0] == 400


def test_cancelling_ends_the_job_and_saves_nothing(desk):
    desk.gate.clear()
    status, job = desk.post(REVIEW + "prepare", desk.body())
    assert status == 200
    deadline = time.time() + 10
    while not desk.heard and time.time() < deadline:
        time.sleep(.02)
    assert desk.post(REVIEW + "cancel", {"job": job["job"]}) == (200, {"state": "running"})
    assert desk.post(REVIEW + "status", {"job": job["job"]})[1]["stage"] == "cancel"
    # A new request for the same selection is a new job, not the one being stopped.
    status, second = desk.post(REVIEW + "prepare", desk.body())
    assert status == 200 and second["job"] != job["job"]
    assert desk.post(REVIEW + "cancel", {"job": second["job"]})[0] == 200
    desk.gate.set()
    assert desk.finish(job["job"])["state"] == "cancelled"
    assert desk.finish(second["job"])["state"] == "cancelled"
    assert not list((gui_prefs.app_dir() / "captions").rglob("*.json"))
    assert desk.post(REVIEW + "cancel", {"job": "nope"})[0] == 400
    assert desk.app.inspecting == 0
    draft = desk.prepare()                             # and the next try works
    assert len(draft["segments"]) == 1


def test_a_preparation_that_cannot_run_says_why_without_naming_a_folder(desk, monkeypatch):
    def broken(*a, **kw):
        raise OSError(f"[WinError 5] Access is denied: '{desk.tmp}'")

    monkeypatch.setattr(review, "build", broken)
    status, job = desk.post(REVIEW + "prepare", desk.body())
    failed = desk.finish(job["job"])
    assert failed["state"] == "error" and "。" in failed["error"]
    assert "WinError" not in failed["error"] and str(desk.tmp) not in failed["error"]
    monkeypatch.setattr(review, "build", lambda *a, **kw: (_ for _ in ()).throw(
        ValueError("所选解说范围内没有符合武器和击杀类型的第一视角击杀。 No first-person kills match.")))
    told = desk.finish(desk.post(REVIEW + "prepare", desk.body())[1]["job"])
    assert told["state"] == "error" and "No first-person kills" in told["error"]
    assert desk.app.inspecting == 0


# --- save, stale, confirm -----------------------------------------------------------------------------

def test_saving_keeps_edits_and_refuses_what_was_made_on_replaced_captions(desk):
    draft = desk.prepare(SPLIT)
    changes = edit(desk, draft, 0, "NiKo 在香蕉道拿下首杀")
    status, saved = desk.post(REVIEW + "save", {"id": draft["id"], "revision": draft["revision"], "changes": changes})
    assert (status, saved) == (200, {"revision": draft["revision"] + 1})
    loaded = desk.post(REVIEW + "load", {"id": draft["id"]})[1]["draft"]
    assert loaded["segments"][0]["captions"][0]["text"] == "NiKo 在香蕉道拿下首杀"
    assert desk.post(REVIEW + "find", {"demo": str(desk.demo), "commentary": str(desk.video.resolve()),
                                        "commentary_subtitles": "zh"})[1]["draft"]["edited"] == 1
    assert desk.post(REVIEW + "find", {"demo": str(desk.demo), "commentary": str(desk.video.resolve()),
                                        "commentary_subtitles": "en"})[1] == {"draft": None}
    assert desk.post(REVIEW + "find", {"demo": str(desk.demo), "commentary": str(desk.video.resolve()),
                                        "commentary_subtitles": "off"})[1] == {"draft": None}
    for bad in ({"id": draft["id"]}, {"id": draft["id"], "changes": []}, {"id": "f" * 40, "changes": changes},
                {"id": "../" + "f" * 37, "changes": changes}, {"id": 5, "changes": changes},
                {"id": draft["id"], "changes": [dict(changes[0], captions=[{"id": 1, "start": 2, "end": 1, "text": "x"}])]},
                {"id": draft["id"], "changes": [dict(changes[0], captions=[{"id": 1, "start": 0, "end": 1, "text": "x" * 301}])]}):
        status, answer = desk.post(REVIEW + "save", {**bad, "revision": loaded["revision"]})
        assert status == 400 and answer["error"] and "stale" not in answer, bad
    # The piece is recognised again on request: an edit made on the old text comes back with the new draft.
    key = draft["segments"][0]["key"]
    redone = desk.prepare(SPLIT, redo=[key], id=draft["id"], revision=loaded["revision"])
    assert redone["segments"][0]["captions"][0]["text"] == SAID[0] and redone["segments"][0]["stamp"] == 2
    status, stale = desk.post(REVIEW + "save", {"id": draft["id"], "revision": redone["revision"], "changes": changes})
    assert status == 409 and stale["stale"] is True and stale["error"]
    assert stale["draft"]["segments"][0]["stamp"] == 2 and stale["draft"]["segments"][0]["captions"][0]["text"] == SAID[0]
    status, stale = desk.post(REVIEW + "confirm", {"id": draft["id"], "request": draft["request"],
                                                  "revision": redone["revision"], "changes": changes})
    assert status == 409 and stale["stale"] is True
    assert not list((gui_prefs.app_dir() / "captions" / "confirmed").glob("*.json"))


def test_confirming_names_a_frozen_set_for_the_selection_on_screen(desk):
    draft = desk.prepare()
    for wrong in ({"id": draft["id"]}, {"id": draft["id"], "request": "0" * 64}, {"id": draft["id"], "request": 5},
                  {"id": "f" * 40, "request": draft["request"]}, {"request": draft["request"]}):
        status, answer = desk.post(REVIEW + "confirm", {**wrong, "revision": draft["revision"]})
        assert status == 400 and answer["error"]
    # Only the state actually shown on the page may be confirmed.
    for unseen in (draft["revision"] + 1, 0, "1", 1.0, True):
        status, answer = desk.post(REVIEW + "confirm", {"id": draft["id"], "request": draft["request"],
                                                        "revision": unseen})
        assert status == 409 and answer["stale"] is True and answer["draft"]["revision"] == draft["revision"]
    assert not list((gui_prefs.app_dir() / "captions" / "confirmed").glob("*.json"))
    status, done = desk.post(REVIEW + "confirm", {"id": draft["id"], "request": draft["request"],
                                                  "revision": draft["revision"],
                                                  "changes": edit(desk, draft, 0, "kyousuke 的 AWP", at=1)})
    assert status == 200 and done["captions"] == 3 and done["segments"] == 1
    assert set(done) == {"sha256", "captions", "segments"} and re.fullmatch(r"[0-9a-f]{64}", done["sha256"])
    frozen = reviewed.load(desk.store.confirmed(done["sha256"]), done["sha256"])
    assert [c[2] for c in frozen.segments[0].captions] == [SAID[0], "kyousuke 的 AWP", SAID[2]]
    assert desk.post(REVIEW + "load", {"id": draft["id"]})[1]["draft"]["confirmed"] is True
    # Emptied, the selection cannot be confirmed: the user is told to add a caption or turn subtitles off.
    latest = desk.post(REVIEW + "load", {"id": draft["id"]})[1]["draft"]
    seg = latest["segments"][0]
    status, answer = desk.post(REVIEW + "confirm", {"id": draft["id"], "request": draft["request"],
                                                    "revision": latest["revision"], "changes": [
        {"key": seg["key"], "stamp": seg["stamp"], "captions": []}]})
    assert status == 400 and "no captions" in answer["error"]


# --- listening and looking ----------------------------------------------------------------------------

def test_the_audio_of_a_piece_is_a_seekable_wav_behind_an_address_that_names_nothing(desk):
    draft = desk.prepare(SPLIT)
    first, second = draft["segments"]
    for wrong in ({"id": draft["id"]}, {"id": draft["id"], "key": "nope"}, {"id": draft["id"], "key": 5},
                  {"id": "f" * 40, "key": first["key"]}, {"key": first["key"]}):
        assert desk.post(REVIEW + "audio", wrong)[0] == 400
    status, sound = desk.post(REVIEW + "audio", {"id": draft["id"], "key": first["key"]})
    assert status == 200 and set(sound) == {"src", "duration", "peaks"}
    assert re.fullmatch(r"/api/commentary/media/[\w-]{20,}", sound["src"])
    assert sound["duration"] == first["length"] and len(sound["peaks"]) > 20
    assert all(type(p) is int and 0 <= p <= 100 for p in sound["peaks"])
    other = desk.post(REVIEW + "audio", {"id": draft["id"], "key": second["key"]})[1]
    assert other["src"] != sound["src"]

    def get(path, **headers):
        conn = http.client.HTTPConnection(*desk.authority.split(":"), timeout=5)
        try:
            conn.request("GET", path, headers=headers)
            answer = conn.getresponse()
            return answer.status, answer.getheader("Content-Type"), answer.getheader("Content-Range"), answer.read()
        finally:
            conn.close()

    status, kind, _, whole = get(sound["src"])
    assert status == 200 and kind == "audio/wav" and whole[:4] == b"RIFF" and whole[8:12] == b"WAVE"
    # A caption that starts at 1.2 s is heard by seeking 1.2 s into this very file.
    seconds = (len(whole) - 44) / 2 / 16000
    assert seconds >= first["limit"] - .01 and first["captions"][1]["start"] == 1.2
    status, kind, span, part = get(sound["src"], Range="bytes=44-1043")
    assert status == 206 and kind == "audio/wav" and part == whole[44:1044] and span == f"bytes 44-1043/{len(whole)}"
    assert get(sound["src"], Range="bytes=99999999-")[0] == 416
    assert get(sound["src"], **{"Sec-Fetch-Site": "cross-site"})[0] == 404
    assert get(sound["src"], Origin="https://example.invalid")[0] == 404
    assert get(sound["src"] + "x")[0] == 404 and get("/api/commentary/media/" + "a" * 32)[0] == 404
    # Replaced on disk, the address answers nothing; cleared with the work files, the page is told to prepare again.
    stored = next(Path(desk.app.prefs["output"]).rglob("voices-v1"))
    files = sorted(stored.glob("*.wav"))
    assert len(files) == 2
    for file in files:
        file.write_bytes(whole[:44] + b"\0" * 32000)
    assert get(sound["src"])[0] == 404 and get(other["src"])[0] == 404
    shutil.rmtree(stored)
    status, answer = desk.post(REVIEW + "audio", {"id": draft["id"], "key": first["key"]})
    assert status == 400 and "Prepare it again" in answer["error"]
    again = desk.prepare(SPLIT)                         # isolates again, recognises nothing, keeps the captions
    assert len(desk.heard) == 2 and again["segments"][0]["captions"] == first["captions"]
    assert desk.post(REVIEW + "audio", {"id": draft["id"], "key": first["key"]})[0] == 200


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs FFmpeg")
def test_the_preview_is_a_picture_drawn_by_ffmpeg(desk):
    status, shown = desk.post(REVIEW + "preview", {"text": "NiKo 拿下 {\\an8} 首杀", "style": {"size": 60}}, patient=True)
    assert status == 200 and set(shown) == {"image", "scale"} and shown["scale"] == 100
    assert shown["image"].startswith("data:image/png;base64,")
    picture = base64.b64decode(shown["image"].split(",", 1)[1])
    assert picture.startswith(b"\x89PNG") and int.from_bytes(picture[16:20], "big") == 1280
    status, narrow = desk.post(REVIEW + "preview", {"text": "很长的一句解说" * 12}, patient=True)
    assert status == 200 and narrow["scale"] < 100
    assert desk.post(REVIEW + "preview", {"text": "x" * 301})[0] == 400
    assert desk.post(REVIEW + "preview", {"text": "x", "style": {"color": "red"}})[0] == 400


# --- the queue owns what was confirmed --------------------------------------------------------------

def test_a_task_takes_only_captions_confirmed_for_exactly_its_selection(desk):
    draft = desk.prepare()
    sha = confirmed(desk, draft, "NiKo 在香蕉道拿下首杀")
    file = desk.store.confirmed(sha)
    good = desk.body(commentary_captions={"sha256": sha})
    original = file.read_bytes()
    file.write_bytes(original.replace("香蕉道".encode(), "中路".encode()))
    assert desk.post(ADD, good)[0] == 400                               # changed on disk after it was confirmed
    file.write_bytes(original)
    for wrong in ({"commentary_captions": {"sha256": "0" * 64}}, {"commentary_captions": {"sha256": "abc"}},
                  {"commentary_captions": {"sha256": "../" + sha[3:]}}, {"commentary_captions": {}},
                  {"commentary_captions": sha}, {"commentary_captions": 5}, {"commentary_captions": [sha]},
                  {"commentary_captions": {"sha256": 5}}, {"commentary_captions": False},
                  {"items": [desk.row(weapons=["ak47"])]}, {"items": [desk.row(2)]},
                  {"items": [desk.row(), desk.row(3)]}, {"items": [desk.row(cut_start=1., cut_end=9.)]},
                  {"items": [desk.row(keep_outro=True)]}, {"items": [desk.row(end_round=2)]},
                  {"items": [dict(desk.row(), steamid="b")]},
                  {"commentary_subtitles": "en"}, {"commentary_subtitles": "auto"}, {"commentary_subtitles": "off"},
                  {"commentary": ""}, {"commentary": "https://www.bilibili.com/video/BV1xx411c7mD/"}):
        status, answer = desk.post(ADD, {**good, **wrong})
        assert status == 400 and answer["error"], wrong
    assert not desk.app.job.started and not desk.app.queue.snapshot()["items"]
    status, answer = desk.post(ADD, good)
    assert status == 200
    task, = answer["queue"]["items"]
    assert task["commentary_captions"] == {"sha256": sha, "captions": 3} == desk.app.job.last["commentary_captions"]
    assert task["commentary_subtitles"] == "zh" and task["reel"][0]["weapons"] == ["awp"]
    saved = json.loads(Path(desk.app.queue.store).read_text(encoding="utf-8"))["items"][0]
    assert saved["commentary_captions"] == {"sha256": sha, "captions": 3}
    # The task holds a name, never the text or a path.
    assert "香蕉道" not in json.dumps(saved, ensure_ascii=False) and str(file.parent) not in json.dumps(saved)
    # Another look for the same words is the same selection: nothing is recognised or confirmed again.
    restyled = desk.prepare(ONE, commentary_style={"size": 60})
    assert restyled["request"] == draft["request"] and restyled["confirmed"] is True and len(desk.heard) == 1
    status, answer = desk.post(ADD, {**good, "commentary_style": {"size": 60}})
    assert status == 200 and answer["queue"]["items"][-1]["commentary_captions"]["sha256"] == sha
    assert answer["queue"]["items"][-1]["commentary_style"]["size"] == 60


def test_without_a_review_nothing_about_captions_is_stored_or_sent(desk, monkeypatch):
    for extra in ({}, {"commentary_captions": None}):
        assert desk.post(ADD, desk.body(**extra))[0] == 200
        assert "commentary_captions" not in desk.app.job.last
    assert all("commentary_captions" not in i for i in desk.app.queue.snapshot()["items"])
    assert desk.post(ADD, desk.body(commentary_subtitles="off"))[0] == 200     # the voice alone, as before
    assert desk.app.queue.snapshot()["items"][-1]["commentary_subtitles"] == "off"
    calls = launches(monkeypatch)
    restored = server.Queue(server.Job(), task_prefs(), store=desk.app.queue.store)
    restored.resume()
    spec = read_spec(calls[-1])
    assert "commentary_captions" not in spec and spec["commentary_subtitles"] == "zh"


def launches(monkeypatch):
    """Recording children that would have been started: the command lines, and no process."""
    calls = []

    def intercept(args, **kwargs):
        calls.append(args)
        raise OSError("Test ends before starting a process.")

    monkeypatch.setattr(server.subprocess, "Popen", intercept)
    monkeypatch.setattr(server, "own_displays", lambda prefs, selected=(): {"pc": None})
    monkeypatch.setattr(server, "recording_storage", lambda *args: [])
    return calls


def task_prefs():
    return {**server.load_prefs(), "player_look": False, "by_player": False}


def read_spec(args):
    return json.loads(Path(args[args.index("reel") + 1]).read_text(encoding="utf-8"))


def test_a_restarted_paused_resumed_and_retried_task_still_records_the_confirmed_captions(desk, monkeypatch):
    draft = desk.prepare(SPLIT)
    sha = confirmed(desk, draft, "NiKo 在香蕉道拿下首杀")
    assert desk.post(ADD, desk.body(commentary_captions={"sha256": sha}))[0] == 200
    # The user keeps correcting the draft after the task was added. The task's own copy does not move.
    later = desk.post(REVIEW + "load", {"id": draft["id"]})[1]["draft"]
    assert desk.post(REVIEW + "save", {"id": draft["id"], "revision": later["revision"],
                                      "changes": edit(desk, later, 0, "入队之后才改的字")})[0] == 200
    calls = launches(monkeypatch)
    monkeypatch.setattr(review.lyric_asr, "transcribe_voice", lambda *a, **kw: pytest.fail("recognised again"))
    restored = server.Queue(server.Job(), task_prefs(), store=desk.app.queue.store)      # the app was restarted
    assert restored.snapshot()["recovered"] and not calls
    assert restored.snapshot()["items"][0]["commentary_captions"] == {"sha256": sha, "captions": 6}
    restored.pause()
    restored.resume()
    spec = read_spec(calls[0])
    assert spec["commentary_captions"] == {"path": str(desk.store.confirmed(sha)), "sha256": sha}
    assert spec["commentary_subtitles"] == "zh" and spec["items"] == restored.snapshot()["items"][0]["reel"]
    # What the recording child will read is the text that was confirmed, byte for byte.
    frozen = reviewed.load(spec["commentary_captions"]["path"], spec["commentary_captions"]["sha256"])
    assert frozen.segments[0].captions[0][2] == "NiKo 在香蕉道拿下首杀" and len(frozen.segments) == 2
    assert "入队之后才改的字" not in Path(spec["commentary_captions"]["path"]).read_text(encoding="utf-8")
    item = restored.snapshot()["items"][0]
    assert item["state"] == "error"                      # only because this test starts no process
    restored.retry(item["id"])
    assert len(calls) == 2 and read_spec(calls[1])["commentary_captions"]["sha256"] == sha
    once_more = server.Queue(server.Job(), task_prefs(), store=desk.app.queue.store)     # restarted again
    once_more.retry(item["id"])
    assert len(calls) == 3 and read_spec(calls[2])["commentary_captions"]["sha256"] == sha


@pytest.mark.parametrize("damage", ["deleted", "changed", "truncated", "other language", "other rounds", "no name"])
def test_a_task_whose_captions_are_gone_or_wrong_stops_and_asks_for_a_new_confirmation(desk, monkeypatch, damage):
    draft = desk.prepare()
    sha = confirmed(desk, draft, "确认过的字幕")
    assert desk.post(ADD, desk.body(commentary_captions={"sha256": sha}))[0] == 200
    file = desk.store.confirmed(sha)
    saved = Path(desk.app.queue.store)
    tasks = json.loads(saved.read_text(encoding="utf-8"))
    if damage == "deleted":
        file.unlink()
    elif damage == "changed":
        file.write_bytes(file.read_bytes().replace("确认过的字幕".encode(), "别人换掉的字".encode()))
    elif damage == "truncated":
        file.write_bytes(file.read_bytes()[:40])
    elif damage == "other language":
        tasks["items"][0]["commentary_subtitles"] = "en"
    elif damage == "other rounds":
        tasks["items"][0]["reel"][0]["weapons"] = ["ak47"]
    else:
        tasks["items"][0]["commentary_captions"] = {"captions": 3}
    saved.write_text(json.dumps(tasks, ensure_ascii=False), encoding="utf-8")
    calls = launches(monkeypatch)
    restored = server.Queue(server.Job(), task_prefs(), store=saved)
    restored.resume()
    after = restored.snapshot()
    item, = after["items"]
    assert not calls and item["state"] == "error" and after["paused"]
    assert AGAIN in item["error"] and "重新检查并确认字幕" in item["error"]
    assert str(file.parent) not in item["error"]
    restored.retry(item["id"])                          # trying again changes nothing until it is confirmed again
    assert not calls and restored.snapshot()["items"][0]["state"] == "error"


def test_two_tasks_keep_their_own_captions_and_removing_one_leaves_the_other(desk):
    draft = desk.prepare()
    first = confirmed(desk, draft, "第一个任务的字幕")
    assert desk.post(ADD, desk.body(commentary_captions={"sha256": first}))[0] == 200
    later = desk.post(REVIEW + "load", {"id": draft["id"]})[1]["draft"]
    second = confirmed(desk, later, "第二个任务的字幕")
    assert second != first
    assert desk.post(ADD, desk.body(commentary_captions={"sha256": second}))[0] == 200
    unused = confirmed(desk, desk.post(REVIEW + "load", {"id": draft["id"]})[1]["draft"], "确认了却没有入队")
    one, two = desk.app.queue.snapshot()["items"]
    assert (one["commentary_captions"]["sha256"], two["commentary_captions"]["sha256"]) == (first, second)
    text = [reviewed.load(desk.store.confirmed(s), s).segments[0].captions[0][2] for s in (first, second)]
    assert text == ["第一个任务的字幕", "第二个任务的字幕"]
    files = {s: desk.store.confirmed(s) for s in (first, second, unused)}
    old = time.time() - 7200
    for file in files.values():
        os.utime(file, (old, old))
    drafts = sorted((gui_prefs.app_dir() / "captions" / "drafts").glob("*.json"))
    # Removing the waiting task frees its set and the one nobody queued; the running task keeps its own.
    assert desk.post("/api/queue/remove", {"id": two["id"]})[0] == 200
    assert files[first].is_file() and not files[second].exists() and not files[unused].exists()
    assert sorted((gui_prefs.app_dir() / "captions" / "drafts").glob("*.json")) == drafts
    desk.app.job.finish()
    assert desk.post("/api/queue/clear", {})[0] == 200
    assert not desk.app.queue.snapshot()["items"] and not files[first].exists()
    assert sorted((gui_prefs.app_dir() / "captions" / "drafts").glob("*.json")) == drafts
    assert desk.post(REVIEW + "load", {"id": draft["id"]})[1]["draft"]["segments"][0]["captions"][0]["text"] == "确认了却没有入队"


def test_a_set_just_confirmed_is_not_swept_before_it_reaches_the_queue(desk):
    draft = desk.prepare()
    sha = confirmed(desk, draft)
    assert desk.post(ADD, desk.body())[0] == 200                         # another task, without a review
    assert desk.post("/api/queue/clear", {})[0] == 200
    server.Queue(FakeJob(), desk.app.prefs, store=desk.app.queue.store)   # and a restart
    assert desk.store.confirmed(sha).is_file()
    assert desk.post(ADD, desk.body(commentary_captions={"sha256": sha}))[0] == 200
    # Hours later the same text is confirmed once more while the task that used it is removed:
    # the set is the one just confirmed, so it is still there for the task about to be added.
    old = time.time() - 7200
    os.utime(desk.store.confirmed(sha), (old, old))
    assert confirmed(desk, desk.post(REVIEW + "load", {"id": draft["id"]})[1]["draft"]) == sha
    assert desk.post("/api/queue/remove", {"id": desk.app.queue.snapshot()["items"][-1]["id"]})[0] == 200
    desk.app.job.finish()
    assert desk.post("/api/queue/clear", {})[0] == 200
    assert desk.store.confirmed(sha).is_file()
    assert desk.post(ADD, desk.body(commentary_captions={"sha256": sha}))[0] == 200


def test_an_unreadable_task_list_never_costs_a_confirmed_set(desk):
    draft = desk.prepare()
    sha = confirmed(desk, draft)
    assert desk.post(ADD, desk.body(commentary_captions={"sha256": sha}))[0] == 200
    old = time.time() - 7200
    os.utime(desk.store.confirmed(sha), (old, old))
    Path(desk.app.queue.store).write_text("{ not json", encoding="utf-8")
    broken = server.Queue(FakeJob(), desk.app.prefs, store=desk.app.queue.store)
    assert not broken.snapshot()["items"] and desk.store.confirmed(sha).is_file()
    broken.clear_finished()    # first save moves the broken queue aside for the user to recover
    backup, = Path(desk.app.queue.store).parent.glob("queue.json.corrupt-*")
    assert backup.read_text(encoding="utf-8") == "{ not json" and not broken.snapshot()["save_error"]
    assert desk.store.confirmed(sha).is_file()
    reopened = server.Queue(FakeJob(), desk.app.prefs, store=desk.app.queue.store)
    assert not reopened.snapshot()["items"] and desk.store.confirmed(sha).is_file()
    server.Queue(FakeJob(), desk.app.prefs)                               # a queue that keeps nothing on disk
    assert desk.store.confirmed(sha).is_file()


# --- the switch -----------------------------------------------------------------------------------------

def test_reviewing_before_recording_is_on_until_the_user_turns_it_off(desk):
    assert server.load_prefs()["commentary_review"] is True
    for value in ("no", 0, None, [], 1):
        assert desk.post("/api/prefs", {"commentary_review": value})[0] == 200
        assert server.load_prefs()["commentary_review"] is True
    status, answer = desk.post("/api/prefs", {"commentary_review": False})
    assert status == 200 and answer["commentary_review"] is False
    assert server.load_prefs()["commentary_review"] is False
    file = gui_prefs.app_dir() / "app.json"
    saved = json.loads(file.read_text(encoding="utf-8"))
    file.write_text(json.dumps({**saved, "commentary_review": "yes"}), encoding="utf-8")
    assert server.load_prefs()["commentary_review"] is True              # a damaged value falls back to on


# --- two windows, a lost draft, many requests, a slow recogniser, a cold start -----------------------

def test_saving_must_name_the_state_it_was_made_on(desk):
    draft = desk.prepare(SPLIT)
    first = {"id": draft["id"], "changes": edit(desk, draft, 0, "第一处修改")}
    for missing in ({}, {"revision": None}):
        for action in ("save", "confirm"):
            status, refused = desk.post(REVIEW + action, {**first, "request": draft["request"], **missing})
            assert status == 400 and refused["error"]
    assert desk.post(REVIEW + "load", {"id": draft["id"]})[1]["draft"] == draft
    assert not list((gui_prefs.app_dir() / "captions" / "confirmed").glob("*.json"))
    status, saved = desk.post(REVIEW + "save", {**first, "revision": draft["revision"]})
    assert (status, saved) == (200, {"revision": draft["revision"] + 1})
    # Naming the state that is current, it is accepted too, and answers with the next one.
    status, saved = desk.post(REVIEW + "save", {"id": draft["id"], "revision": saved["revision"],
                                                "changes": edit(desk, draft, 0, "第二处修改")})
    assert (status, saved) == (200, {"revision": draft["revision"] + 2})
    # Another window still shows an older state. Its save is refused and it is handed the current draft.
    for unseen in (draft["revision"], draft["revision"] + 1, draft["revision"] + 3, 0, -1, "2", 2.0, True, [2]):
        status, answer = desk.post(REVIEW + "save", {"id": draft["id"], "revision": unseen,
                                                     "changes": edit(desk, draft, 0, "过期窗口里的修改")})
        assert status == 409 and answer["stale"] is True and "changed elsewhere" in answer["error"], unseen
        assert answer["draft"]["revision"] == draft["revision"] + 2
        assert answer["draft"]["segments"][0]["captions"][0]["text"] == "第二处修改"
    loaded = desk.post(REVIEW + "load", {"id": draft["id"]})[1]["draft"]
    assert loaded["revision"] == draft["revision"] + 2 and loaded["segments"][0]["captions"][0]["text"] == "第二处修改"
    # The current revision still works. A draft that does not exist is gone, not stale.
    status, saved = desk.post(REVIEW + "save", {"id": draft["id"], "revision": loaded["revision"],
                                                "changes": edit(desk, draft, 0, "第三处修改")})
    assert (status, saved) == (200, {"revision": draft["revision"] + 3})
    status, answer = desk.post(REVIEW + "save", {"id": "f" * 40, "revision": 1, "changes": edit(desk, draft, 0, "x")})
    assert status == 400 and "stale" not in answer and "draft is gone" in answer["error"]


@pytest.mark.parametrize("first", ["autosave", "closing", "other tab"])
def test_closing_a_tab_can_follow_its_own_autosave_but_never_overwrite_another_tab(desk, first):
    draft = desk.prepare(SPLIT)
    base = {k: draft[k] for k in ("id", "request", "revision")}
    autosave = {**base, "save_id": "pending-a", "changes": edit(desk, draft, 0, "还在保存")}
    closing = {**base, "after": "pending-a", "changes": edit(desk, draft, 0, "最后输入")
               + edit(desk, draft, 1, "另一段也改了")}
    if first == "autosave":
        assert desk.post(REVIEW + "save", autosave)[0] == 200
        # An in-flight save never authorises confirming unseen edits, or guessing the next revision.
        assert desk.post(REVIEW + "confirm", {**base, "after": "pending-a"})[0] == 409
        assert desk.post(REVIEW + "save", {**closing, "after": "pending-b"})[0] == 409
    elif first == "other tab":
        assert desk.post(REVIEW + "save", {**base, "save_id": "pending-b", "changes": edit(desk, draft, 0, "另一窗")})[0] == 200
        status, refused = desk.post(REVIEW + "save", closing)
        assert status == 409 and refused["stale"] and refused["draft"]["segments"][0]["captions"][0]["text"] == "另一窗"
        assert refused["draft"]["segments"][1] == draft["segments"][1]
        return
    assert desk.post(REVIEW + "save", closing)[0] == 200
    assert desk.post(REVIEW + "save", autosave)[0] == 409
    assert desk.post(REVIEW + "save", closing)[0] == 409  # the same exception cannot be used again
    loaded = desk.post(REVIEW + "load", {"id": draft["id"]})[1]["draft"]
    assert [s["captions"][0]["text"] for s in loaded["segments"]] == ["最后输入", "另一段也改了"]


def test_an_old_job_does_not_show_a_different_selection_in_the_same_draft(desk):
    status, job = desk.post(REVIEW + "prepare", desk.body())
    assert status == 200
    first = desk.finish(job["job"])["draft"]
    second = desk.prepare(ONE, desk.row(cut_start=1.))
    assert first["id"] == second["id"] and first["request"] != second["request"]
    late = desk.finish(job["job"])
    assert late["state"] == "error" and "selection" in late["error"] and "draft" not in late
    for action in ("confirm", "save"):
        status, refused = desk.post(REVIEW + action, {"id": first["id"], "request": first["request"],
                                                     "revision": second["revision"], "changes": edit(desk, second, 0, "旧选段")})
        assert status == 400 and "draft" not in refused
    assert desk.post(REVIEW + "load", {"id": first["id"]})[1]["draft"] == second


def test_explicit_recognition_is_guarded_at_start_and_when_the_result_is_saved(desk):
    draft = desk.prepare()
    key = draft["segments"][0]["key"]
    args = desk.body(redo=[key], id=draft["id"], revision=draft["revision"])
    for bad in ({"id": None}, {"revision": None}, {"id": "a" * 40}, {"redo": ["0" * 32]},
                {"retry": 1}, {"retry": "yes"}, {"retry": None}, {"retry": True}):
        assert desk.post(REVIEW + "prepare", {**args, **bad})[0] == 400, bad
    assert desk.post(REVIEW + "prepare", desk.body(redo=[key]))[0] == 400
    assert desk.post(REVIEW + "prepare", desk.body(retry=True))[0] == 400
    assert len(desk.heard) == 1
    desk.gate.clear()
    try:
        status, job = desk.post(REVIEW + "prepare", args)
        assert status == 200 and desk.post(REVIEW + "prepare", args) == (200, job)
        deadline = time.time() + 10
        while len(desk.heard) < 2 and time.time() < deadline:
            time.sleep(.02)
        assert len(desk.heard) == 2
        status, saved = desk.post(REVIEW + "save", {"id": draft["id"], "revision": draft["revision"],
                                                   "changes": edit(desk, draft, 0, "等待时刚改的字")})
        assert status == 200
        status, stale = desk.post(REVIEW + "prepare", args)
        assert status == 409 and stale["stale"] and stale["draft"]["revision"] == saved["revision"]
    finally:
        desk.gate.set()
    conflict = desk.finish(job["job"])
    assert conflict["state"] == "error" and conflict["stale"] and conflict["draft"] == stale["draft"]
    assert conflict["draft"]["segments"][0]["captions"][0]["text"] == "等待时刚改的字"
    assert conflict["draft"]["segments"][0]["stamp"] == draft["segments"][0]["stamp"]


def test_retrying_a_failed_piece_keeps_manual_captions_and_overwrite_is_a_separate_request(desk, monkeypatch):
    def failed(*args, **kwargs):
        raise RuntimeError("识别失败。 Could not recognise this piece.")

    with monkeypatch.context() as patch:
        patch.setattr(review.lyric_asr, "transcribe_voice", failed)
        draft = desk.prepare()
    seg, = draft["segments"]
    assert seg["status"] == "failed" and seg["audio"]
    typed = {"id": 1, "start": .3, "end": 1.4, "text": "手写的一句", "ai": None}
    status, saved = desk.post(REVIEW + "save", {"id": draft["id"], "revision": draft["revision"],
                                               "changes": [{"key": seg["key"], "stamp": seg["stamp"], "captions": [typed]}]})
    assert status == 200
    args = desk.body(redo=[seg["key"]], id=draft["id"], revision=saved["revision"])
    desk.gate.clear()
    try:
        status, retry = desk.post(REVIEW + "prepare", {**args, "retry": True})
        assert status == 200
        deadline = time.time() + 10
        while not desk.heard and time.time() < deadline:
            time.sleep(.02)
        assert desk.heard
        status, overwrite = desk.post(REVIEW + "prepare", args)
        assert status == 200 and retry["job"] != overwrite["job"]
        assert desk.post(REVIEW + "cancel", overwrite)[0] == 200
    finally:
        desk.gate.set()
    restored = desk.finish(retry["job"])["draft"]
    after, = restored["segments"]
    assert after["status"] == "ok" and after["original"] and not after["error"]
    assert any(c["text"] == typed["text"] for c in after["captions"])
    assert desk.finish(overwrite["job"])["state"] == "cancelled"
    replaced = desk.prepare(ONE, id=restored["id"], revision=restored["revision"], redo=[seg["key"]])
    assert [c["text"] for c in replaced["segments"][0]["captions"]] == SAID


def test_a_draft_that_could_not_be_read_is_rebuilt_and_the_page_is_told_once(desk):
    draft = desk.prepare()
    assert "recovered" not in draft
    assert desk.post(REVIEW + "save", {"id": draft["id"], "revision": draft["revision"],
                                      "changes": edit(desk, draft, 0, "只在坏掉的草稿里")})[0] == 200
    file = gui_prefs.app_dir() / "captions" / "drafts" / f"{draft['id']}.json"
    half = file.read_bytes()[:400]
    file.write_bytes(half)                                  # the PC lost power while the draft was written
    status, gone = desk.post(REVIEW + "load", {"id": draft["id"]})
    assert status == 400 and "draft is gone" in gone["error"]
    kept, = file.parent.iterdir()
    assert kept.name.startswith(file.name + ".corrupt-") and kept.read_bytes() == half      # set aside, not lost
    status, answer = desk.post(REVIEW + "prepare", desk.body())
    done = desk.finish(answer["job"])
    assert done["state"] == "done" and done["draft"]["recovered"] is True
    assert done["draft"]["segments"][0]["captions"][0]["text"] == SAID[0] and len(desk.heard) == 1
    assert desk.finish(answer["job"])["draft"]["recovered"] is True         # asked twice, this job answers alike
    # Told with the preparation that started over, and with no other: not on loading, not on the next visit.
    assert "recovered" not in desk.post(REVIEW + "load", {"id": draft["id"]})[1]["draft"]
    assert "recovered" not in desk.prepare()
    assert kept.read_bytes() == half and len(list(file.parent.iterdir())) == 2


def test_cancelled_preparations_do_not_block_new_ones_and_cannot_pile_up(desk):
    desk.gate.clear()
    starts = (n / 100 for n in range(1, 200))

    def ask():
        return desk.post(REVIEW + "prepare", desk.body(desk.row(cut_start=next(starts))))

    def cancel(jobs):
        for job in jobs:
            assert desk.post(REVIEW + "cancel", {"job": job})[0] == 200

    status, first = desk.post(REVIEW + "prepare", desk.body())
    assert status == 200
    deadline = time.time() + 10
    while not desk.heard and time.time() < deadline:
        time.sleep(.02)
    assert desk.heard                                       # the first is being recognised and holds the turn
    wanted = [ask()[1]["job"] for _ in range(2)]           # two more wait for it
    status, answer = ask()
    assert status == 409 and "still being prepared" in answer["error"]      # three that are wanted is the limit
    everyone = [first["job"], *wanted]
    # A cancelled one waits behind the first until it can stop. It no longer stands in the way of a new
    # request, and still there is a ceiling to how many of them may wait.
    while len(everyone) < 12:
        cancel(wanted)
        wanted = []
        for _ in range(min(2, 12 - len(everyone))):
            status, answer = ask()
            assert status == 200, (len(everyone), answer)
            wanted.append(answer["job"])
            everyone.append(answer["job"])
        if len(everyone) < 12:
            assert ask()[0] == 409                          # again three are wanted
    cancel(wanted)
    status, answer = ask()                                  # nothing but the first is wanted, and yet: twelve
    assert status == 409 and "still being prepared" in answer["error"]
    assert all(desk.post(REVIEW + "status", {"job": job})[1]["state"] == "running" for job in everyone)
    desk.gate.set()
    assert desk.finish(first["job"])["state"] == "done"
    assert [desk.finish(job)["state"] for job in everyone[1:]] == ["cancelled"] * 11
    assert len(desk.heard) == 1 and desk.app.inspecting == 0
    status, answer = ask()                                  # with all of them ended, work is accepted again
    assert status == 200 and desk.finish(answer["job"])["state"] == "done"


def test_cancelling_during_recognition_ends_the_job_without_waiting_for_the_recogniser(desk, monkeypatch):
    started, release = threading.Event(), threading.Event()

    def listening(path, language, prompt, stop=None):
        started.set()
        deadline = time.time() + 30
        while not release.is_set() and time.time() < deadline:
            if stop is not None and stop():
                raise review.lyric_asr.Stopped              # what the engine does once its process was ended
            time.sleep(.01)
        return hear(path, language, prompt)

    monkeypatch.setattr(review.lyric_asr, "transcribe_voice", listening)
    desk.stage(SPLIT)
    status, job = desk.post(REVIEW + "prepare", desk.body())
    assert status == 200 and started.wait(10)
    assert desk.post(REVIEW + "cancel", {"job": job["job"]})[0] == 200
    done = desk.finish(job["job"], seconds=10)
    assert done["state"] == "cancelled" and not release.is_set()        # it did not wait for the recogniser
    assert not list((gui_prefs.app_dir() / "captions").rglob("*.json"))
    assert not list(desk.tmp.rglob("captions-v1/*.json"))               # and remembered nothing half-heard
    release.set()
    draft = desk.prepare(SPLIT)                                         # the next try works, and is remembered
    assert [s["status"] for s in draft["segments"]] == ["ok", "ok"]
    assert len(list(desk.tmp.rglob("captions-v1/*.json"))) == 2 and desk.app.inspecting == 0


def test_starting_the_app_does_not_load_the_demo_reader_or_the_voice_model(tmp_path):
    """The queue sweeps unused confirmed captions when it is built, on every start of the app. That has to
    stay cheap: none of the libraries the demo reader, the voice model and the subtitle writer need may
    be loaded for it. Asked in a fresh process, where nothing else has imported them."""
    code = '''
import json, os, sys, time
from povforge.gui import caption_review, prefs, server
unused = prefs.app_dir() / "captions" / "confirmed" / ("a" * 64 + ".json")
unused.parent.mkdir(parents=True)
unused.write_text("{}", encoding="utf-8")
os.utime(unused, (time.time() - 7200,) * 2)
other = unused.with_name("notes.json")
other.write_text("{}", encoding="utf-8")
os.utime(other, (time.time() - 7200,) * 2)
queue = server.Queue(server.Job(), server.load_prefs(), store=prefs.app_dir() / "queue.json")
saved = prefs.app_dir() / "queue.json"
saved.write_text(json.dumps({"version": 1, "items": [{
    "id": 1, "kind": "reel", "rounds": [8], "state": "queued",
    "reel": [{"demo": "game.dem", "steamid": "p", "round": 8, "weapons": ["ak47"]}],
    "commentary": "cast.mp4", "commentary_captions": {"sha256": "b" * 64}
}]}), encoding="utf-8")
restored = server.Queue(server.Job(), server.load_prefs(), store=saved)
assert restored.recovered and restored.paused and len(restored.items) == 1 and not restored.save_error
store = server.caption_store()
from povforge.commentary import captions, review, reviewed, voices
print(json.dumps({"file": server.__file__, "swept": not unused.exists(), "other": other.is_file(), "items": len(queue.items),
                  "store": type(store).__name__, "review": "povforge.commentary.review" in sys.modules,
                  "heavy": sorted(m for m in ("povforge.pipeline", "pandas", "numpy", "pyarrow", "PIL",
                                             "demoparser2", "onnxruntime") if m in sys.modules)}))
'''
    root = Path(__file__).resolve().parents[1]
    done = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True, text=True, timeout=180,
                          env={**os.environ, "POVFORGE_STATE": str(tmp_path / "state"), "PYTHONIOENCODING": "utf-8"})
    assert done.returncode == 0, done.stderr[-3000:]
    told = json.loads(done.stdout.strip().splitlines()[-1])
    assert Path(told["file"]).resolve().is_relative_to(root)            # this checkout, not an installed copy
    assert told["swept"] and told["review"] and told["store"] == "Store" and told["items"] == 0
    assert told["other"]
    assert told["heavy"] == []
