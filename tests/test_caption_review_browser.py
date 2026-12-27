"""The caption review in the real page: a stand-in review API keeps a draft the way the server does."""
import base64
import copy
import hashlib
import io
import json
import math
import os
import struct
import time
import wave
import zlib
from pathlib import Path

import pytest

from povforge import cdp
from test_commentary_editor_ui import editor  # noqa: F401
from test_workspace_browser import workspace_site  # noqa: F401


pytestmark = pytest.mark.skipif(cdp.find_browser() is None, reason="Edge/Chrome required")
API = "/api/commentary/review/"


def voice(seconds: float = 20.0) -> bytes:
    """A mono tone that gets louder and quieter, so that the waveform has a shape."""
    out, rate = io.BytesIO(), 8000
    with wave.open(out, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(b"".join(struct.pack("<h", int(9000 * abs(math.sin(n / 2600)) * math.sin(n / 6)))
                               for n in range(int(seconds * rate))))
    return out.getvalue()


def picture() -> str:
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    row = b"\0" + bytes((32, 40, 48)) * 64
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 64, 36, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(row * 36)) + chunk(b"IEND", b""))
    return "data:image/png;base64," + base64.b64encode(png).decode()


def piece(key, lines, *, round=8, last_round=None, item=0, player="NiKo", status="ok", error="", rounds=None,
          length=20.0, limit=18.0):
    original = [{"start": a, "end": b, "text": text} for a, b, text in lines]
    return {"key": key * 32, "index": 0, "item": item, "player": player, "steamid": "a", "round": round,
            "last_round": last_round or round, "rounds": rounds or [[round, 0]], "kills": 3, "length": length,
            "limit": limit, "status": status, "error": error, "stamp": 1, "audio": status != "silent",
            "next": len(lines) + 1, "original": original,
            "captions": [{"id": n + 1, **row, "ai": n} for n, row in enumerate(original)]}


LINES = [(0.8, 3.2, "尼科这波拿到了首杀"), (3.4, 6.1, "nico 现在是一打二"), (6.3, 9.0, "他的站位非常好非常冷静"),
         (9.2, 12.5, "漂亮三杀拿下这一分"), (13.0, 15.4, "FURIA 这边需要叫暂停了")]


class Review:
    """What the page talks to. It checks stamps and keeps captions as the server would."""

    def __init__(self, state, segments, language="zh"):
        self.state, self.calls, self.hold, self.stale, self.fail_save = state, [], None, False, False
        self.voices = []        # addresses to hand out before the one that works
        self.draft = {"id": "d" * 40, "revision": 1, "request": "r" * 64, "language": language, "map": "Inferno",
                      "demo": "example-final-m3-inferno.dem", "confirmed": None, "segments": segments}
        for n, segment in enumerate(segments):
            segment["index"] = n
        state["routes"] = {API + name: getattr(self, name) for name in
                           ("prepare", "status", "cancel", "load", "save", "confirm", "audio", "preview", "find")}
        state["files"] = {"/api/commentary/media/voice": (voice(), "audio/wav")}
        state["prefs"]["commentary_review"] = True

    def named(self, name):
        return [body for call, body in self.calls if call == name]

    def view(self):
        return copy.deepcopy(self.draft)

    def prepare(self, body):
        self.calls.append(("prepare", body))
        if body.get("redo"):
            assert body["id"] == self.draft["id"] and body["request"] == self.draft["request"]
            if body["revision"] != self.draft["revision"]:
                return {"error": "字幕已在另一处修改。 The captions changed.", "stale": True, "draft": self.view()}, 409
        for key in body.get("redo", []):
            segment = next(s for s in self.draft["segments"] if s["key"] == key)
            if body.get("retry"):
                assert segment["status"] == "failed"
            else:
                segment["captions"] = [{"id": n + 1, **row, "ai": n} for n, row in enumerate(segment["original"])]
            segment["stamp"] += 1
            self.draft["revision"] += 1
            if segment["status"] == "failed" and self.state.get("heal"):
                segment.update(status="ok", error="", audio=True)
        return {"job": "job-%d" % len(self.calls)}, 200

    def status(self, body):
        if self.hold:
            return {"state": "running", **self.hold}, 200
        total = len(self.draft["segments"])
        return {"state": "done", "stage": "save", "done": total, "total": total, "draft": self.view()}, 200

    def cancel(self, body):
        self.calls.append(("cancel", body))
        return {"state": "cancelled"}, 200

    def load(self, body):
        return {"draft": self.view()}, 200

    def save(self, body):
        self.calls.append(("save", body))
        if self.fail_save:
            return {"error": "磁盘已满。 The disk is full."}, 409
        if self.stale:
            self.stale = False
            self.draft["segments"][0]["stamp"] += 1
            return {"error": "字幕已更新。 The captions changed.", "stale": True, "draft": self.view()}, 409
        if body.get("revision") != self.draft["revision"]:
            return {"error": "字幕已在另一处修改。 The captions were changed elsewhere.", "stale": True,
                    "draft": self.view()}, 409
        for change in body["changes"]:
            segment = next(s for s in self.draft["segments"] if s["key"] == change["key"])
            assert change["stamp"] == segment["stamp"]
            rows = change["captions"]
            assert all(a["end"] <= b["start"] + 1e-9 for a, b in zip(rows, rows[1:])), rows
            assert all(0 <= row["start"] < row["end"] <= segment["limit"] + 1e-9 for row in rows), rows
            assert len({row["id"] for row in rows}) == len(rows)
            segment["captions"] = rows
            segment["next"] = max((row["id"] for row in rows), default=0) + 1
        self.draft["revision"] += 1
        return {"revision": self.draft["revision"]}, 200

    def confirm(self, body):
        self.calls.append(("confirm", body))
        assert body["id"] == self.draft["id"] and body["request"] == self.draft["request"]
        if body.get("revision") != self.draft["revision"]:
            return {"error": "字幕已有更新。 The captions were updated.", "stale": True, "draft": self.view()}, 409
        frozen = json.dumps([s["captions"] for s in self.draft["segments"]], ensure_ascii=False, sort_keys=True)
        self.sha = hashlib.sha256(frozen.encode()).hexdigest()
        self.frozen = copy.deepcopy([s["captions"] for s in self.draft["segments"]])
        return {"sha256": self.sha, "captions": sum(len(s["captions"]) for s in self.draft["segments"]),
                "segments": len(self.draft["segments"])}, 200

    def audio(self, body):
        self.calls.append(("audio", body))
        return {"src": "/api/commentary/media/" + (self.voices.pop(0) if self.voices else "voice"), "duration": 20.0,
                "peaks": [round(100 * abs(math.sin(n / 16))) for n in range(1000)]}, 200

    def preview(self, body):
        self.calls.append(("preview", body))
        return {"image": picture(), "scale": 100 if len(body["text"]) <= 40 else 71}, 200

    def find(self, body):
        return {"draft": self.state.get("found")}, 200


def screenshot(page, name):
    folder = os.environ.get("POVFORGE_UI_SHOTS")
    if folder:
        dest = Path(folder)
        dest.mkdir(parents=True, exist_ok=True)
        page.screenshot(dest / (name + ".png"))


def click(page, selector):
    """A real mouse click: it gives the page the user activation that playing sound needs."""
    x, y = page.evaluate("(() => { const e = document.querySelector(%s); e.scrollIntoView({block:'center'});"
                         "const r = e.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })()"
                         % json.dumps(selector))
    for kind, buttons in (("mousePressed", 1), ("mouseReleased", 0)):
        page.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", buttons=buttons, clickCount=1)


def key(page, name, code, number, modifiers=0):
    for kind in ("keyDown", "keyUp"):
        page.call("Input.dispatchKeyEvent", type=kind, key=name, code=code, windowsVirtualKeyCode=number,
                  modifiers=modifiers)


def type_into(page, selector, text, select=None):
    """Type like a person: the field is focused, a range is selected, and the text arrives as input."""
    page.evaluate("(() => { const e = document.querySelector(%s); e.focus();"
                  "e.setSelectionRange(%s, %s); })()" % (json.dumps(selector), *(select or (0, 100000))))
    page.call("Input.insertText", text=text)


def act(page, row, action):
    """Select a caption, then use one of the actions that appear under it."""
    page.evaluate("q('#cr-title').focus(); q(rowOf(%d)).click()" % row)
    assert page.wait_for("q(rowOf(%d) + ' .cr-%s')?.checkVisibility()" % (row, action), 4), action
    page.evaluate("q(rowOf(%d) + ' .cr-%s').click()" % (row, action))


def eventually(check, seconds=8):
    """What the page sent has to arrive: wait for it instead of racing it."""
    end = time.time() + seconds
    while time.time() < end and not check():
        time.sleep(.2)
    return check()


def sound(page):
    """What the player is doing, for the message of a failed check."""
    return page.evaluate("JSON.stringify([review().playing, review().position, review().single, review().stopAt,"
                         "review().audioLoading, review().audioError, q('.cr-sheet audio').currentTime,"
                         "q('.cr-sheet audio').paused, q('.cr-sheet audio').readyState])")


def spilling(page):
    """Controls of the sheet that reach outside it, by class and edges. None should."""
    return json.loads(page.evaluate("""(() => { const sheet = q('.cr-sheet').getBoundingClientRect();
        return JSON.stringify([...q('.cr-sheet').querySelectorAll('.cr-foot .btn, .cr-tools .btn, .cr-piece, .cr-wave, .cr-text, .cr-ask .btn')]
          .filter(e => e.checkVisibility() && !e.closest('.cr-pieces'))
          .map(e => [e.className, Math.round(e.getBoundingClientRect().left), Math.round(e.getBoundingClientRect().right)])
          .filter(([, left, right]) => left < sheet.left - 1 || right > sheet.right + 1)
          .concat(q('.cr-pieces').checkVisibility() && q('.cr-pieces').getBoundingClientRect().right > sheet.right + 1
            ? [['cr-pieces', 0, Math.round(q('.cr-pieces').getBoundingClientRect().right)]] : [])); })()"""))


def shade(page, selector, what):
    """How light a colour of the sheet is, from 0 (black) to 1 (white)."""
    return page.evaluate("""(() => { const probe = document.createElement('canvas').getContext('2d');
        probe.fillStyle = getComputedStyle(document.querySelector(%s))[%s]; probe.fillRect(0, 0, 1, 1);
        const [r, g, b, a] = probe.getImageData(0, 0, 1, 1).data; return a < 128 ? null : (r * .299 + g * .587 + b * .114) / 255; })()"""
                         % (json.dumps(selector), json.dumps(what)))


def start(page, state, button="queue"):
    """From the commentary page to the open review, through the timing sheet."""
    page.evaluate("""app.setCaptionReviewPref(true);
        window.rowOf = n => '.cr-list > .cr-row:nth-of-type(' + n + ')';
        window.texts = () => app.captionSeg().captions.map(c => c.text);
        window.review = () => app.captionReview;""")
    assert page.wait_for("!app.prefsSaving && app.captionReviewWanted()", 6)
    page.evaluate("q(%s).click()" % button)
    assert page.wait_for("q('.cc-editor').open && q('.cc-confirm').checkVisibility() && !q('.cc-confirm').disabled", 6)
    page.evaluate("q('.cc-confirm').click()")
    assert page.wait_for("q('.cr-sheet').open", 10), page.evaluate(
        "JSON.stringify([errors, app.commentarySubmitting, q('.cc-editor').open, review()?.phase, app.recordChecks])")


def editing(page):
    assert page.wait_for("review()?.phase === 'editing' && q('.cr-list .cr-row')", 15)


def saved(page, fake):
    assert page.wait_for("!Object.keys(review().dirty).length && !review().saving && !review().saveError", 8)
    shown = page.evaluate("JSON.stringify(review().draft.segments.map(s => s.captions.map(c => [c.id, c.start, c.end, c.text.trim(), c.ai])))")
    kept = [[[c["id"], c["start"], c["end"], c["text"], c["ai"]] for c in s["captions"]] for s in fake.draft["segments"]]
    assert json.loads(shown) == kept


@pytest.mark.parametrize("editor", ["zh"], indirect=True)
def test_old_preferences_cannot_skip_a_review_enabled_before_recording(editor):
    page, state = editor
    fake = Review(state, [piece("a", LINES)])
    state["prefs"]["commentary_review"] = False
    page.evaluate("app.refresh()", await_promise=True)
    assert page.wait_for("q('#commentary-review') && !q('#commentary-review').checked", 5)
    # Hold only one state response from before the user enables review.
    page.evaluate("""(async () => {
        const get = app.get.bind(app);
        const old = await get('/api/state');
        app.get = path => path === '/api/state'
          ? new Promise(resolve => window.releaseOld = () => resolve(old)) : get(path);
        window.pendingPoll = app.refresh();
        app.get = get;
        q('#commentary-review').click();
    })()""", await_promise=True)
    assert page.wait_for("app.prefs.commentary_review && !app.prefsSaving", 5)
    assert state["prefs"]["commentary_review"] is True
    page.evaluate("q(queue).click()")
    assert page.wait_for("q('.cc-editor').open && !q('.cc-confirm').disabled", 6)
    assert page.evaluate("""(async () => {
        releaseOld();
        await pendingPoll;
        return app.captionReviewWanted();
    })()""", await_promise=True)
    page.evaluate("q('.cc-confirm').click()")
    assert page.wait_for("q('.cr-sheet').open && app.captionReview?.phase === 'editing'", 12)
    assert fake.named("prepare") and not state.get("submitted")
    assert state["prefs"]["commentary_review"] is True


@pytest.mark.parametrize("editor", ["zh"], indirect=True)
def test_captions_are_reviewed_edited_and_confirmed_before_the_task_is_queued(editor):
    page, state = editor
    fake = Review(state, [piece("a", LINES)])
    state["found"] = {"updated": 0, "edited": 2}
    page.evaluate("app.prefs.commentary_review = true")
    assert page.wait_for("q('#commentary-review')?.checked && q('.cr-pref').innerText.includes('已保存 2 个片段的修改')", 6)
    assert "录制前检查并修改字幕（推荐）" in page.evaluate("q('.cr-pref').innerText")
    fake.hold = {"stage": "speech", "done": 2, "total": 5}
    start(page, state)
    assert page.wait_for("q('.cr-stage')?.innerText === '识别第 2 / 5 个片段' && q('.cr-progress').checkVisibility()", 8)
    assert not state.get("submitted"), "nothing is queued before the captions are confirmed"
    screenshot(page, "caption-review-progress-zh")
    fake.hold = None
    editing(page)
    facts = page.evaluate("q('.cr-facts').innerText")
    for fact in ("example-final-m3-inferno.dem", "Inferno", "NiKo", "第 8 回合", "中文", "共 5 条", "已修改 0 处", "识别完成"):
        assert fact in facts, fact
    assert page.evaluate("q(rowOf(1) + ' .cr-time').innerText") == "00:00.80 — 00:03.20"
    assert page.evaluate("q('.cr-note').innerText") == "字幕已生成，共 5 条。"
    assert page.evaluate("q('.cr-confirm').innerText") == "确认字幕并加入队列"
    assert page.evaluate("[...document.querySelectorAll('.cr-foot .btn')].map(b => b.innerText)") == [
        "返回上一步", "重新识别", "恢复原始字幕", "保存草稿", "确认字幕并加入队列"]
    assert page.wait_for("q('.cr-preview img').naturalWidth === 64 && q('.cr-wave').width > 100", 8)
    screenshot(page, "caption-review-zh")

    # Text: a Chinese sentence and an English player name, typed as a person types them.
    type_into(page, "#cr-text-2", "NiKo", (0, 4))
    assert page.wait_for("texts()[1] === 'NiKo 现在是一打二' && q(rowOf(2)).classList.contains('edited')", 4)
    type_into(page, "#cr-text-1", "NiKo 这波拿到了首杀！")
    assert page.wait_for("texts()[0] === 'NiKo 这波拿到了首杀！' && q(rowOf(1) + ' .cr-state').innerText === '已修改'", 4)
    page.evaluate("q('#cr-title').focus()")
    assert page.wait_for("q('.cr-facts').innerText.includes('已修改 2 处') && q('.cr-save').innerText === '已自动保存'", 8)
    saved(page, fake)
    assert fake.draft["segments"][0]["captions"][1]["text"] == "NiKo 现在是一打二"
    page.evaluate("q('.cr-undo').click()")
    assert page.wait_for("texts()[0] === '尼科这波拿到了首杀' && texts()[1] === 'NiKo 现在是一打二' && !q('.cr-redo').disabled", 4)
    page.evaluate("q('.cr-redo').click()")
    assert page.wait_for("texts()[0] === 'NiKo 这波拿到了首杀！' && q('.cr-redo').disabled", 4)
    act(page, 1, "restore-one")
    assert page.wait_for("texts()[0] === '尼科这波拿到了首杀' && !q(rowOf(1)).classList.contains('edited')", 4)
    page.evaluate("q('.cr-undo').click()")
    assert page.wait_for("texts()[0] === 'NiKo 这波拿到了首杀！'", 4)

    # Times: shown as mm:ss.cc, nudged, typed, and refused when they would overlap a neighbour.
    page.evaluate("q(rowOf(3) + ' .cr-time').click()")
    assert page.wait_for("q(rowOf(3) + ' .cr-times')?.checkVisibility() && q('#cr-start-3').value === '00:06.30'", 4)
    page.evaluate("q('.cr-start-later').click(); q('.cr-start-later').click()")
    assert page.wait_for("q('#cr-start-3').value === '00:06.50' && q(rowOf(3) + ' .cr-time').innerText.startsWith('00:06.50')", 4)
    page.evaluate("fill('#cr-end-3', '00:09.50', 'change')")
    assert page.wait_for("q(rowOf(3) + ' .cr-row-error').innerText.includes('00:09.20') && q('#cr-end-3').value === '00:09.00'", 4)
    page.evaluate("fill('#cr-end-3', 'abc', 'change')")
    assert page.wait_for("q(rowOf(3) + ' .cr-row-error').innerText.includes('00:12.35')", 4)
    page.evaluate("fill('#cr-end-3', '8.5', 'change')")
    assert page.wait_for("q('#cr-end-3').value === '00:08.50' && !q(rowOf(3) + ' .cr-row-error').checkVisibility()", 4)
    page.evaluate("fill('#cr-start-3', '00:05.00', 'change')")
    assert page.wait_for("q(rowOf(3) + ' .cr-row-error').innerText.includes('00:06.10') && q('#cr-start-3').value === '00:06.50'", 4)
    for _ in range(6):
        page.evaluate("q('.cr-start-earlier').click()")
    assert page.wait_for("q('#cr-start-3').value === '00:06.10'", 4), "a nudge stops at the neighbour"
    assert "tick" not in page.evaluate("q('.cr-list').innerText").lower()
    screenshot(page, "caption-review-times-zh")
    page.evaluate("q(rowOf(3) + ' .cr-time').click()")
    saved(page, fake)

    # Split at the cursor, merge with the next, add below, delete, undo.
    page.evaluate("const t = q('#cr-text-4'); t.focus(); t.setSelectionRange(4, 4)")
    key(page, "Enter", "Enter", 13, modifiers=2)
    assert page.wait_for("texts().length === 6 && texts()[3] === '漂亮三杀' && texts()[4] === '拿下这一分'", 4)
    first, second = page.evaluate("app.captionSeg().captions.slice(3, 5).map(c => [c.start, c.end, c.ai])")
    assert first[0] == 9.2 and first[1] == second[0] and second[1] == 12.5 and 9.3 <= first[1] <= 12.4
    assert first[2] == 3 and second[2] is None
    assert page.wait_for("document.activeElement.id === 'cr-text-6' && q(rowOf(5)).classList.contains('added')", 4)
    act(page, 4, "merge")
    assert page.wait_for("texts().length === 5 && texts()[3] === '漂亮三杀 拿下这一分'", 4)
    assert page.evaluate("app.captionSeg().captions[3].end") == 12.5
    act(page, 5, "add-below")
    assert page.wait_for("texts().length === 6 && document.activeElement.id === 'cr-text-7'", 4)
    assert page.evaluate("[app.captionSeg().captions[5].start, app.captionSeg().captions[5].end]") == [15.4, 17.4]
    page.call("Input.insertText", text="Falcons 追到 5 比 3")
    assert page.wait_for("texts()[5] === 'Falcons 追到 5 比 3' && q(rowOf(6) + ' .cr-state').innerText === '新增'", 4)
    act(page, 3, "delete")
    assert page.wait_for("texts().length === 5 && !texts().includes('他的站位非常好非常冷静')", 4)
    page.evaluate("q('.cr-undo').click()")
    assert page.wait_for("texts().length === 6 && texts()[2] === '他的站位非常好非常冷静'", 4)
    saved(page, fake)

    # Find and replace: the count is shown first, one undo brings the whole batch back.
    key(page, "f", "KeyF", 70, modifiers=2)
    assert page.wait_for("q('.cr-find').checkVisibility() && document.activeElement.id === 'cr-find'", 4)
    page.evaluate("fill('#cr-find', '非常')")
    assert page.wait_for("q('.cr-count').innerText === '第 1 / 2 处'", 4)
    page.evaluate("q('.cr-next').click()")
    assert page.wait_for("q('.cr-count').innerText === '第 2 / 2 处' && document.activeElement.id === 'cr-text-3'", 4)
    assert page.evaluate("[document.activeElement.selectionStart, document.activeElement.selectionEnd]") == [7, 9]
    page.evaluate("fill('#cr-replace', '特别'); q('.cr-replace-all').click()")
    assert page.wait_for("q('.cr-pending').innerText.includes('将修改 1 条字幕中的 2 处') && texts()[2].includes('非常')", 4)
    screenshot(page, "caption-review-replace-zh")
    page.evaluate("q('.cr-replace-yes').click()")
    assert page.wait_for("texts()[2] === '他的站位特别好特别冷静' && q('.cr-find-note').innerText.includes('已替换 1 条字幕中的 2 处')", 4)
    page.evaluate("q('.cr-undo').click()")
    assert page.wait_for("texts()[2] === '他的站位非常好非常冷静'", 4)
    page.evaluate("q('.cr-redo').click(); fill('#cr-find', 'niko'); fill('#cr-replace', 'NiKo')")
    assert page.wait_for("q('.cr-count').innerText === '第 1 / 2 处'", 4)
    page.evaluate("q('.cr-replace-one').click()")
    # The search does not tell upper case from lower: "NiKo" still matches, and the next one is selected.
    assert page.wait_for("q('.cr-count').innerText === '第 2 / 2 处' && texts()[0].startsWith('NiKo')", 4)
    page.evaluate("q('.cr-find-close').click()")
    assert page.wait_for("!q('.cr-find').checkVisibility()", 4)
    saved(page, fake)

    # Listening: a line starts at its own time in the isolated voice and stops at its end.
    second = ".cr-list > .cr-row:nth-of-type(2) .cr-play"
    page.evaluate("window.heard = []; q('.cr-sheet audio').addEventListener('playing', e => heard.push(e.target.currentTime))")
    click(page, second)
    assert page.wait_for("review().playing && review().position >= 3.4 && review().position < 6.1", 10), sound(page)
    assert page.evaluate("Math.abs(heard[0] - 3.4) < 0.3"), "the sound starts at the line, not where the player was"
    assert page.evaluate("q('.cr-sheet audio').src.endsWith('/api/commentary/media/voice') && review().spoken === 2")
    assert fake.named("audio")[-1] == {"id": fake.draft["id"], "key": "a" * 32}
    assert page.evaluate("q(%s).getAttribute('aria-label')" % json.dumps(second)).startswith("暂停")
    assert page.wait_for("!review().playing && Math.abs(review().position - 6.1) < 0.05", 12), sound(page)
    page.evaluate("fill('.cr-rate', '1.5', 'change'); fill('.cr-context', '1', 'change')")
    assert page.evaluate("[q('.cr-sheet audio').playbackRate, review().context]") == [1.5, 1]
    page.evaluate("app.captionSeek({clientX:q('.cr-wave').getBoundingClientRect().left + 1, currentTarget:q('.cr-wave')}); heard.length = 0")
    click(page, ".cr-list > .cr-row:nth-of-type(3) .cr-play")
    assert page.wait_for("review().playing && review().position >= 5.1 && review().position < 6.4", 10), "context"
    assert page.evaluate("Math.abs(heard[0] - (app.captionSeg().captions[2].start - 1)) < 0.3"), "one second of context before the line"
    click(page, ".cr-toggle")
    assert page.wait_for("!review().playing", 6)
    # A line far from where the player stands is found at once, at its own time.
    page.evaluate("fill('.cr-context', '0', 'change'); heard.length = 0")
    last = page.evaluate("app.captionSeg().captions.length")
    click(page, ".cr-list > .cr-row:nth-of-type(%d) .cr-play" % last)
    assert page.wait_for("review().playing && heard.length > 0", 8), sound(page)
    assert page.evaluate("Math.abs(heard[0] - app.captionSeg().captions.at(-1).start) < 0.3 && review().spoken === app.captionSeg().captions.at(-1).id")
    click(page, ".cr-toggle")
    assert page.wait_for("!review().playing", 6)
    page.evaluate("q('.cr-continuous').click()")
    click(page, ".cr-list > .cr-row:nth-of-type(1) .cr-play")
    assert page.wait_for("review().playing && review().spoken === 2 && review().active === 2", 14), "plays on and follows"
    click(page, ".cr-toggle")
    assert page.wait_for("!review().playing", 6)

    # Confirming freezes what is on screen and queues the task once, bound to that frozen set.
    shown = json.loads(page.evaluate("JSON.stringify(app.captionSeg().captions.map(c => [c.start, c.end, c.text]))"))
    page.evaluate("q('.cr-confirm').click()")
    assert page.wait_for("!q('.cr-sheet').open && !app.commentarySubmitting && !app.captionReview", 10)
    assert len(state["submitted"]) == 1
    body = state["submitted"][0]
    assert body["commentary_captions"] == {"sha256": fake.sha} and body["commentary_subtitles"] == "zh"
    assert [[c["start"], c["end"], c["text"]] for c in fake.frozen[0]] == shown
    assert shown[0][2] == "NiKo 这波拿到了首杀！" and shown[1][2] == "NiKo 现在是一打二" and shown[5][2] == "Falcons 追到 5 比 3"
    prepared, = fake.named("prepare")
    assert prepared["items"] == body["items"] and prepared["commentary"] == body["commentary"]
    assert prepared["commentary_subtitles"] == "zh" and "redo" not in prepared


@pytest.mark.parametrize("editor", ["zh"], indirect=True)
def test_review_switch_off_and_captions_off_keep_the_automatic_flow(editor):
    page, state = editor
    fake = Review(state, [piece("a", LINES)])
    page.evaluate("app.prefs.commentary_review = true")
    assert page.wait_for("q('#commentary-review')?.checked", 5)
    page.evaluate("q('#commentary-review').click()")
    assert page.wait_for("!app.prefs.commentary_review && q('.cr-pref').innerText.includes('已关闭')", 5)
    assert eventually(lambda: state["prefs"]["commentary_review"] is False), "the choice is saved with the other settings"
    page.evaluate("q(queue).click()")
    assert page.wait_for("q('.cc-editor').open", 5)
    page.evaluate("q('.cc-confirm').click()")
    assert page.wait_for("!app.commentarySubmitting && !q('.cc-editor').open", 6)
    assert len(state["submitted"]) == 1 and not fake.named("prepare") and not page.evaluate("q('.cr-sheet').open")
    assert "commentary_captions" not in state["submitted"][0] and state["submitted"][0]["commentary_subtitles"] == "zh"
    # Captions off: the switch is not offered, nothing is recognised or reviewed, the commentary sound stays.
    page.evaluate("app.prefs.commentary_review = true; fill('#commentary-subtitles', 'off', 'change')")
    assert page.wait_for("!q('#commentary-review') && !q('.cc-style')", 5)
    page.evaluate("q(queue).click()")
    assert page.wait_for("q('.cc-editor').open", 5)
    page.evaluate("q('.cc-confirm').click()")
    assert page.wait_for("!app.commentarySubmitting && !q('.cc-editor').open", 6)
    assert len(state["submitted"]) == 2 and not fake.named("prepare")
    body = state["submitted"][1]
    assert body["commentary_subtitles"] == "off" and body["commentary"] and "commentary_captions" not in body


@pytest.mark.parametrize("editor", ["zh"], indirect=True)
def test_pieces_rounds_failures_and_replacing_across_all_pieces(editor):
    page, state = editor
    long = piece("b", [(1.0, 4.0, "第九回合开局 FURIA 抢下香蕉道"), (61.0, 64.0, "第十回合 nico 守住了包点"),
                       (66.0, 69.5, "这一局打得非常漂亮")], round=9, last_round=10, item=1,
                 rounds=[[9, 0], [10, 60.0]], length=120.0, limit=118.0)
    fake = Review(state, [piece("a", LINES), long,
                          piece("c", [], round=12, item=2, status="failed", error="语音识别没有完成。 Speech recognition failed."),
                          piece("e", [], round=14, item=3, status="silent")])
    start(page, state)
    editing(page)
    assert page.evaluate("[...document.querySelectorAll('.cr-piece')].map(b => b.innerText.replace(/\\s+/g, ' ').trim())") == [
        "第 8 回合 NiKo 5 条字幕", "第 9–10 回合 NiKo 3 条字幕", "第 12 回合 NiKo 识别失败", "第 14 回合 NiKo 无解说人声"]
    assert "4 个片段" in page.evaluate("q('.cr-facts').innerText") and "1 个片段未识别" in page.evaluate("q('.cr-facts').innerText")
    type_into(page, "#cr-text-1", "NiKo 首杀")
    page.evaluate("q('.cr-piece:nth-of-type(2)').click()")
    assert page.wait_for("texts().length === 3 && q('.cr-piece:nth-of-type(2)').getAttribute('aria-selected') === 'true'", 5)
    assert page.wait_for("q('.cr-piece:nth-of-type(1) .cr-dot').checkVisibility() && !q('.cr-piece:nth-of-type(2) .cr-dot').checkVisibility()", 5)
    assert page.evaluate("[...document.querySelectorAll('.cr-round-mark')].filter(e => e.checkVisibility()).map(e => e.innerText)") == ["第 10 回合"]
    assert page.evaluate("q(rowOf(2) + ' .cr-round-mark').checkVisibility()")
    screenshot(page, "caption-review-pieces-zh")
    # One search through every piece; the batch is undone in one step.
    page.evaluate("q('.cr-find-open').click(); fill('#cr-find', 'nico'); fill('#cr-replace', 'NiKo')")
    assert page.wait_for("q('.cr-count').innerText === '第 1 / 1 处'", 5)
    page.evaluate("q('.cr-scope-all').click()")
    assert page.wait_for("q('.cr-count').innerText === '第 1 / 2 处'", 5)
    page.evaluate("q('.cr-replace-all').click()")
    assert page.wait_for("q('.cr-pending').innerText.includes('将修改 2 条字幕中的 2 处')", 5)
    page.evaluate("q('.cr-replace-yes').click()")
    assert page.wait_for("texts()[1] === '第十回合 NiKo 守住了包点' && review().draft.segments[0].captions[1].text === 'NiKo 现在是一打二'", 5)
    saved(page, fake)
    page.evaluate("q('.cr-undo').click()")
    assert page.wait_for("texts()[1].includes('nico') && review().draft.segments[0].captions[1].text.startsWith('nico')", 5)
    page.evaluate("q('.cr-redo').click(); q('.cr-find-close').click()")
    saved(page, fake)
    # A piece that failed says so, can be retried alone, and does not block the others.
    page.evaluate("q('.cr-piece:nth-of-type(3)').click()")
    assert page.wait_for("q('.cr-banner').innerText.includes('语音识别没有完成') && q('.cr-retry-piece').checkVisibility()", 5)
    page.evaluate("q('.cr-piece:nth-of-type(4)').click()")
    assert page.wait_for("q('.cr-banner').innerText.includes('保留游戏原声') && q('.cr-add').disabled && q('.cr-toggle').disabled", 5)
    page.evaluate("q('.cr-confirm').click()")
    assert page.wait_for("q('.cr-ask').innerText.includes('有 1 个片段没有识别成功') && q('.cr-ask-confirm').checkVisibility()", 5)
    assert not state.get("submitted")
    page.evaluate("q('.cr-ask-no').click(); q('.cr-piece:nth-of-type(3)').click()")
    state["heal"] = True
    page.evaluate("q('.cr-retry-piece').click()")
    assert page.wait_for("review().phase === 'editing' && review().draft.segments[2].status === 'ok' && !q('.cr-banner').checkVisibility()", 10)
    assert len(fake.named("prepare")) == 2 and fake.named("prepare")[1]["redo"] == ["c" * 32]
    assert fake.named("prepare")[1]["retry"] is True
    assert page.evaluate("review().draft.segments[0].captions[0].text") == "NiKo 首杀", "edits survive a retry"
    page.evaluate("q('.cr-add').click()")
    assert page.wait_for("texts().length === 1 && document.activeElement.id === 'cr-text-1'", 5)
    page.call("Input.insertText", text="手动补上的一句")
    page.evaluate("q('#cr-title').focus()")
    saved(page, fake)
    # Recognising a piece again warns before it overwrites what was typed.
    page.evaluate("q('.cr-piece:nth-of-type(1)').click()")
    assert page.wait_for("texts().length === 5", 5)
    assert page.evaluate("q('.cr-recognise').innerText") == "重新识别本片段"
    page.evaluate("q('.cr-recognise').click()")
    assert page.wait_for("q('.cr-ask').innerText.includes('覆盖本片段已修改的 2 处内容')", 5)
    page.evaluate("q('.cr-ask-no').click()")
    assert len(fake.named("prepare")) == 2 and page.evaluate("texts()[0]") == "NiKo 首杀"
    page.evaluate("q('.cr-recognise').click()")
    assert page.wait_for("q('.cr-ask-redo').checkVisibility()", 5)
    page.evaluate("q('.cr-ask-redo').click()")
    assert page.wait_for("review().phase === 'editing' && texts()[0] === '尼科这波拿到了首杀' && review().draft.segments[0].stamp === 2", 10)
    assert fake.named("prepare")[2]["redo"] == ["a" * 32]
    assert page.evaluate("review().draft.segments[1].captions[1].text") == "第十回合 NiKo 守住了包点", "other pieces keep their edits"
    # Restoring the AI captions asks first and can be undone.
    page.evaluate("q('.cr-restore').click()")
    assert page.wait_for("q('.cr-ask-restore-all').checkVisibility() && !q('.cr-ask-restore').checkVisibility()", 5)
    page.evaluate("q('.cr-ask-restore-all').click()")
    assert page.wait_for("review().draft.segments[1].captions[1].text.includes('nico') && q('.cr-restore').disabled", 5)
    page.evaluate("q('.cr-undo').click()")
    assert page.wait_for("review().draft.segments[1].captions[1].text.includes('NiKo') && !q('.cr-restore').disabled", 5)
    saved(page, fake)
    page.evaluate("q('.cr-confirm').click()")
    assert page.wait_for("!q('.cr-sheet').open && !app.commentarySubmitting", 10)
    assert len(state["submitted"]) == 1 and state["submitted"][0]["commentary_captions"] == {"sha256": fake.sha}
    assert [len(rows) for rows in fake.frozen] == [5, 3, 1, 0]


@pytest.mark.parametrize("editor", ["zh"], indirect=True)
def test_going_back_reopening_cancelling_and_a_draft_that_changed_elsewhere(editor):
    page, state = editor
    fake = Review(state, [piece("a", LINES)])
    start(page, state, "record")
    editing(page)
    assert page.evaluate("q('.cr-confirm').innerText") == "确认字幕并录制"
    type_into(page, "#cr-text-5", "FURIA 叫了暂停")
    # Back to the timing sheet at once: the edit is saved on the way out, never dropped.
    page.evaluate("q('.cr-foot .cr-back').click()")
    assert page.wait_for("!q('.cr-sheet').open && q('.cc-editor').open && !app.captionReview", 6)
    assert eventually(lambda: fake.draft["segments"][0]["captions"][4]["text"] == "FURIA 叫了暂停")
    assert not state.get("submitted")
    page.evaluate("q('.cc-confirm').click()")
    assert page.wait_for("q('.cr-sheet').open", 8)
    editing(page)
    assert page.evaluate("texts()[4]") == "FURIA 叫了暂停" and "已修改 1 处" in page.evaluate("q('.cr-facts').innerText")
    assert len(fake.named("prepare")) == 2
    # Escape leaves a text field first; the draft stays when the sheet is closed.
    page.evaluate("q('#cr-text-1').focus()")
    key(page, "Escape", "Escape", 27)
    assert page.wait_for("document.activeElement.id !== 'cr-text-1' && q('.cr-sheet').open", 4)
    # A draft recognised again elsewhere: the page shows the newer captions and says so.
    fake.draft["segments"][0]["captions"][0]["text"] = "别处刚识别的新字幕"
    fake.stale = True
    type_into(page, "#cr-text-2", "这次保存会被拒绝")
    page.evaluate("q('#cr-title').focus()")
    assert page.wait_for("texts()[0] === '别处刚识别的新字幕' && q('.cr-note').innerText.includes('第 8 回合 的字幕已在另一处更新')"
                         " && q('.cr-note').innerText.includes('没有保留')", 8)
    assert page.evaluate("review().draft.segments[0].stamp") == 2
    # A save the disk refuses stays on the page, is reported, and blocks confirming.
    fake.fail_save = True
    type_into(page, "#cr-text-3", "磁盘满的时候输入的字幕")
    page.evaluate("q('#cr-title').focus()")
    assert page.wait_for("q('.cr-save').classList.contains('error') && q('.cr-save').innerText.includes('磁盘已满')", 8)
    page.evaluate("q('.cr-confirm').click()")
    assert page.wait_for("q('.cr-ask').innerText.includes('磁盘已满') && q('.cr-sheet').open", 8)
    assert not state.get("submitted") and not fake.named("confirm")
    assert page.evaluate("texts()[2]") == "磁盘满的时候输入的字幕"
    fake.fail_save = False
    page.evaluate("q('.cr-ask-no').click(); q('.cr-save-draft').click()")
    assert page.wait_for("q('.cr-note').innerText.includes('草稿已保存') && q('.cr-save').innerText === '已自动保存'", 8)
    saved(page, fake)
    # The selection changed under the open review: nothing is queued with captions of another selection.
    page.evaluate("app.commentarySource.subtitles = 'en'; q('.cr-confirm').click()")
    assert page.wait_for("q('.cr-ask').innerText.includes('字幕语言已经改变') && q('.cr-ask-back').checkVisibility()", 6)
    assert not state.get("submitted")
    page.evaluate("app.commentarySource.subtitles = 'zh'; q('.cr-ask-no').click()")
    # Cancelling a recognition that is still running returns to the draft on screen.
    fake.hold = {"stage": "voice", "done": 1, "total": 1}
    page.evaluate("q('.cr-recognise').click()")
    assert page.wait_for("q('.cr-ask-redo').checkVisibility()", 5)
    page.evaluate("q('.cr-ask-redo').click()")
    assert page.wait_for("q('.cr-stage')?.innerText === '提取解说人声：第 1 / 1 个片段'", 8)
    page.evaluate("q('.cr-cancel-prepare').click()")
    assert page.wait_for("review().phase === 'editing' && q('.cr-note').innerText === '已取消识别。'", 6)
    assert eventually(lambda: fake.named("cancel")) and page.evaluate("q('.cr-sheet').open")
    fake.hold = None
    # Closing keeps the draft; nothing was queued.
    page.evaluate("q('.cr-close').click()")
    assert page.wait_for("!q('.cr-sheet').open && !app.captionReview", 5)
    assert not state.get("submitted")
    # A first recognition that fails names the reason and offers to try again.
    state["routes"][API + "status"] = lambda body: ({"state": "error", "stage": "voice", "done": 0, "total": 1,
                                                    "error": "无法读取解说录像。 The broadcast cannot be read."}, 200)
    page.evaluate("q(record).click()")
    assert page.wait_for("q('.cc-editor').open", 6)
    page.evaluate("q('.cc-confirm').click()")
    assert page.wait_for("q('.cr-failed').checkVisibility() && q('.cr-failed .cr-error').innerText === '无法读取解说录像。 The broadcast cannot be read.'", 10)
    screenshot(page, "caption-review-error-zh")
    state["routes"][API + "status"] = fake.status
    page.evaluate("q('.cr-retry').click()")
    editing(page)
    page.evaluate("q('.cr-close').click()")


@pytest.mark.parametrize("editor", ["en"], indirect=True)
def test_english_dark_narrow_input_method_special_characters_and_long_captions(editor):
    page, state = editor
    fake = Review(state, [piece("a", [(0.5, 3.0, "niko takes the opening kill"), (3.2, 6.0, "he is in a one versus two"),
                                      (6.4, 9.0, "what a round from the falcons star")])], language="en")
    start(page, state)
    editing(page)
    assert page.evaluate("q('#cr-title').innerText") == "Caption review"
    assert page.evaluate("[...document.querySelectorAll('.cr-foot .btn')].map(b => b.innerText)") == [
        "Back", "Recognise again", "Restore AI captions", "Save draft", "Confirm and add to queue"]
    facts = page.evaluate("q('.cr-facts').innerText")
    for fact in ("Round 8", "Captions: English", "3 captions", "0 changed", "Recognised"):
        assert fact in facts, fact
    assert page.wait_for("q('.cr-preview img').naturalWidth === 64", 8)
    # Dark appearance: light text on a dark sheet, in the caption fields and in the buttons.
    assert page.evaluate("document.documentElement.dataset.appearance || document.body.dataset.appearance || ''") in ("dark", "")
    assert shade(page, ".cr-sheet", "backgroundColor") < .35 and shade(page, "#cr-text-1", "color") > .75
    assert shade(page, ".cr-foot .cr-back", "color") > .7 and shade(page, ".cr-time", "color") > .5
    screenshot(page, "caption-review-en-dark")
    # An input method composes "你好" in several steps: the field is never rewritten under it,
    # nothing half-typed is saved, and the finished text arrives once.
    before = len(fake.named("save"))
    page.evaluate("const t = q('#cr-text-2'); t.focus(); t.setSelectionRange(0, t.value.length)")
    page.call("Input.imeSetComposition", text="ni", selectionStart=2, selectionEnd=2)
    assert page.wait_for("review().composing && q('#cr-text-2').value === 'ni'", 4)
    page.call("Input.imeSetComposition", text="nihao", selectionStart=5, selectionEnd=5)
    assert page.wait_for("q('#cr-text-2').value === 'nihao' && review().composing", 4)
    time.sleep(1.5)
    assert len(fake.named("save")) == before, "nothing is saved in the middle of a composition"
    page.call("Input.insertText", text="你好，NiKo！")
    assert page.wait_for("!review().composing && texts()[1] === '你好，NiKo！'", 4)
    page.evaluate("q('#cr-title').focus()")
    saved(page, fake)
    # What a caption can hold is plain text, whatever it looks like.
    odd = "{\\an8}{\\b1}<b>NiKo</b> & s1mple: 100% \"ace\" \\N -vf C:\\x;drawtext= 😀"
    type_into(page, "#cr-text-1", odd)
    assert page.wait_for("texts()[0] === %s" % json.dumps(odd), 4)
    assert page.evaluate("q(rowOf(1)).querySelector('b') === null && q('#cr-text-1').value === %s" % json.dumps(odd))
    page.evaluate("q('#cr-title').focus()")
    saved(page, fake)
    assert fake.draft["segments"][0]["captions"][0]["text"] == odd
    assert fake.named("preview")[-1]["text"] in (odd, "你好，NiKo！")
    # A pasted block with line breaks becomes one line; the 300 character limit holds.
    page.evaluate("q('#cr-text-3').focus(); q('#cr-text-3').select()")
    page.call("Input.insertText", text="first line\nsecond\tline   " + "x" * 400)
    page.evaluate("q('#cr-title').focus()")
    assert page.wait_for("texts()[2].startsWith('first line second line x') && !/[\\n\\t]/.test(texts()[2])", 4)
    assert 290 < page.evaluate("texts()[2].length") <= 300
    assert page.wait_for("q('.cr-warn').checkVisibility() && q('.cr-warn').innerText.includes('71%')", 8)
    assert page.evaluate("q('#cr-text-3').scrollHeight <= q('#cr-text-3').clientHeight + 2"), "a long caption is shown whole"
    saved(page, fake)
    # The style is changed here without recognising anything again.
    page.evaluate("q('.cr-style summary').click()")
    assert page.wait_for("q('.cr-size').checkVisibility()", 4)
    previews = len(fake.named("preview"))
    page.evaluate("fill('.cr-size', '64'); fill('.cr-color', '#ffd60a')")
    assert page.wait_for("app.commentarySource.commentaryStyle?.size === 64", 4)
    assert eventually(lambda: len(fake.named("preview")) > previews and fake.named("preview")[-1]["style"]["color"] == "#FFD60A")
    assert fake.named("preview")[-1]["style"] == {"font": "Microsoft YaHei", "size": 64, "color": "#FFD60A"}
    assert len(fake.named("prepare")) == 1
    # Narrow windows: nothing spills out of the sheet and every control stays reachable.
    for width, height in ((900, 700), (390, 740)):
        page.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=False)
        assert page.wait_for("q('.cr-sheet').getBoundingClientRect().width <= innerWidth", 4)
        assert spilling(page) == [], (width, height)
        assert page.evaluate("q('.cr-list').clientHeight > 80 && q('.cr-confirm').getBoundingClientRect().bottom <= innerHeight + 1"), (width, height)
        screenshot(page, "caption-review-en-%d" % width)
    page.call("Emulation.setDeviceMetricsOverride", width=1200, height=820, deviceScaleFactor=1, mobile=False)
    page.evaluate("q('.cr-confirm').click()")
    assert page.wait_for("!q('.cr-sheet').open && !app.commentarySubmitting", 10)
    body, = state["submitted"]
    assert body["commentary_captions"] == {"sha256": fake.sha}
    assert body["commentary_style"] == {"font": "Microsoft YaHei", "size": 64, "color": "#FFD60A"}
    assert [c["text"] for c in fake.frozen[0]][:2] == [odd, "你好，NiKo！"]


def elsewhere(fake, segment, row, text):
    """Another window saved an edit: the draft on the server moves on."""
    fake.draft["segments"][segment]["captions"][row]["text"] = text
    fake.draft["revision"] += 1


@pytest.mark.parametrize("editor", ["zh"], indirect=True)
def test_the_review_opens_with_a_weapon_filter_and_with_custom_times(editor):
    page, state = editor
    fake = Review(state, [piece("a", LINES, round=1)])
    # Light appearance: dark text on a light sheet.
    # A weapon filter leaves a round out, makes the timing sheet store the matched windows and lists the
    # pieces anew: the review is for exactly what will be recorded.
    page.evaluate("""for (const e of app.commentarySource.info.recording_details.events) if (e.round === 5) e.weapon = 'awp';
        document.querySelector('[data-weapon=all]').click()""")
    assert page.wait_for("app.reel.items.length === 0", 4)
    page.evaluate("document.querySelector('[data-weapon=ak47]').click()")
    assert page.wait_for("app.reel.items.length === 2 && app.weaponFiltered && !q(queue).disabled", 6)
    start(page, state)
    editing(page)
    assert shade(page, ".cr-sheet", "backgroundColor") > .8 and shade(page, "#cr-text-1", "color") < .3
    assert shade(page, ".cr-foot .cr-back", "color") < .35
    sent = fake.named("prepare")[0]
    assert [item["round"] for item in sent["items"]] == [1, 3], "the round without an AK-47 kill is not reviewed"
    assert all(item["weapons"] == ["ak47"] and item["end_round"] == item["round"] for item in sent["items"])
    page.evaluate("q('.cr-foot .cr-back').click()")
    assert page.wait_for("!q('.cr-sheet').open && q('.cc-editor').open && !app.captionReview", 6)
    # Times typed into the sheet are stored when it is confirmed, and the review opens all the same.
    page.evaluate("q(row(1,'advanced')+' summary').click(); fill(row(1,'unit'),'elapsed','change')")
    assert page.wait_for("q(row(1,'unit')).checkVisibility() && q(row(1,'unit')).value === 'elapsed'", 3)
    page.evaluate("fill(row(1,'start'),'2.5')")
    assert page.wait_for("!q('.cc-confirm').disabled && q('.cc-confirm').innerText !== '按默认时间入队'", 4)
    page.evaluate("q('.cc-confirm').click()")
    assert page.wait_for("q('.cr-sheet').open", 10), page.evaluate("JSON.stringify([app.commentarySubmitting, errors])")
    editing(page)
    sent = fake.named("prepare")[1]
    assert [item.get("cut_start") for item in sent["items"]].count(2.5) == 1
    type_into(page, "#cr-text-1", "NiKo 拿到了首杀")
    page.evaluate("q('.cr-confirm').click()")
    assert page.wait_for("!q('.cr-sheet').open && !app.commentarySubmitting", 10)
    body = state["submitted"][0]
    assert body["commentary_captions"] == {"sha256": fake.sha} and fake.frozen[0][0]["text"] == "NiKo 拿到了首杀"
    assert body["items"] == sent["items"], "what was proofread is what is queued"
    assert [item["round"] for item in body["items"]] == [1, 3]


@pytest.mark.parametrize("editor", ["zh"], indirect=True)
def test_captions_changed_elsewhere_are_shown_before_anything_is_saved_over_or_confirmed(editor):
    page, state = editor
    second = piece("b", [(1.0, 4.0, "第九回合开局"), (5.0, 8.0, "守住了包点")], round=9, item=1)
    fake = Review(state, [piece("a", LINES), second])
    start(page, state)
    editing(page)
    # The other piece changed elsewhere: what was typed here stays, is saved, and the newer piece is shown.
    elsewhere(fake, 1, 0, "别处改过的第九回合")
    type_into(page, "#cr-text-2", "NiKo 现在是一打二")
    page.evaluate("q('#cr-title').focus()")
    assert page.wait_for("q('.cr-note').innerText.includes('你在本页的修改都还在')", 8)
    assert page.evaluate("texts()[1]") == "NiKo 现在是一打二"
    assert page.evaluate("review().draft.segments[1].captions[0].text") == "别处改过的第九回合"
    saved(page, fake)
    assert fake.draft["segments"][0]["captions"][1]["text"] == "NiKo 现在是一打二"
    # The same piece changed elsewhere: the newer captions are shown, and the note names the piece.
    elsewhere(fake, 0, 4, "别处改过的最后一句")
    type_into(page, "#cr-text-1", "这一句会让位给别处的修改")
    page.evaluate("q('#cr-title').focus()")
    assert page.wait_for("q('.cr-note').innerText.includes('第 8 回合 的字幕已在另一处更新') && texts()[4] === '别处改过的最后一句'", 8)
    assert page.evaluate("texts()[0]") == "尼科这波拿到了首杀" and page.evaluate("texts()[1]") == "NiKo 现在是一打二"
    saved(page, fake)
    # Changed elsewhere just before confirming: nothing unseen is frozen or queued.
    elsewhere(fake, 1, 1, "确认前别处又改了一句")
    page.evaluate("q('.cr-confirm').click()")
    assert page.wait_for("q('.cr-note').innerText.includes('另一处更新') && !review().confirming", 8)
    assert page.evaluate("q('.cr-sheet').open") and not state.get("submitted") and not hasattr(fake, "sha")
    assert page.evaluate("review().draft.segments[1].captions[1].text") == "确认前别处又改了一句"
    assert fake.named("confirm")[-1]["revision"] == fake.draft["revision"] - 1
    # An edit that is still being saved when the other change arrives never slips into a confirmation.
    elsewhere(fake, 1, 0, "保存途中别处改的")
    type_into(page, "#cr-text-3", "确认时还没保存的一句")
    page.evaluate("q('.cr-confirm').click()")
    assert page.wait_for("q('.cr-note').innerText.includes('你在本页的修改都还在') && !review().confirming", 8)
    assert page.evaluate("q('.cr-sheet').open") and not state.get("submitted") and not hasattr(fake, "sha")
    saved(page, fake)
    page.evaluate("q('.cr-confirm').click()")
    assert page.wait_for("!q('.cr-sheet').open && !app.commentarySubmitting", 10)
    assert state["submitted"][0]["commentary_captions"] == {"sha256": fake.sha}
    assert [row["text"] for row in fake.frozen[0]] == ["尼科这波拿到了首杀", "NiKo 现在是一打二", "确认时还没保存的一句",
                                                    "漂亮三杀拿下这一分", "别处改过的最后一句"]
    assert [row["text"] for row in fake.frozen[1]] == ["保存途中别处改的", "确认前别处又改了一句"]


@pytest.mark.parametrize("editor", ["zh"], indirect=True)
def test_navigating_away_flushes_all_dirty_pieces_in_one_guarded_request(editor):
    page, state = editor
    fake = Review(state, [piece("a", LINES), piece("b", LINES, round=9, item=1)])
    start(page, state)
    editing(page)
    assert page.evaluate("errors") == []
    page.evaluate("""review().draft.segments.forEach((s, i) => {
        s.captions[0].text = '关窗前的第' + (i + 1) + '段';
        app.captionTouch(s.key);
      });
      location.replace('about:blank')""")
    assert page.wait_for("location.href === 'about:blank'", 8)
    assert eventually(lambda: fake.draft["revision"] == 2)
    closing, = fake.named("save")
    assert closing["id"] == fake.draft["id"] and closing["request"] == fake.draft["request"] and closing["revision"] == 1
    assert [s["captions"][0]["text"] for s in fake.draft["segments"]] == ["关窗前的第1段", "关窗前的第2段"]
    assert not state.get("submitted")


@pytest.mark.parametrize("editor", ["zh"], indirect=True)
def test_an_oversized_last_save_warns_before_unload_and_uses_a_normal_request(editor):
    page, state = editor
    lines = [(round(i * .2, 2), round(i * .2 + .15, 2), "原文") for i in range(80)]
    fake = Review(state, [piece("a", lines)])
    start(page, state)
    editing(page)
    # Deliberately between 64 KiB in bytes and 64K characters. Chromium counts UTF-8 bytes.
    warned = page.evaluate("""(() => {
        const original = window.fetch;
        window.saves = [];
        window.fetch = (url, options) => {
          if (String(url).endsWith('/review/save')) saves.push([!!options.keepalive, new Blob([options.body]).size]);
          return original(url, options);
        };
        app.captionSeg().captions.forEach(c => c.text = '字'.repeat(280));
        app.captionTouch(app.captionSeg().key);
        return !dispatchEvent(new Event('beforeunload', {cancelable:true}));
      })()""")
    assert warned is True
    saved(page, fake)
    keepalive, size = page.evaluate("saves[0]")
    assert not keepalive and size > 64 * 1024
    assert page.evaluate("dispatchEvent(new Event('beforeunload', {cancelable:true}))") is True
    assert not state.get("submitted")


@pytest.mark.parametrize("editor", ["zh"], indirect=True)
def test_recognising_again_refuses_unseen_edits_and_retries_the_same_piece_after_a_failure(editor):
    page, state = editor
    fake = Review(state, [piece("a", LINES)])
    start(page, state)
    editing(page)
    elsewhere(fake, 0, 0, "另一处刚改过")
    page.evaluate("q('.cr-recognise').click()")
    assert page.wait_for("review().phase === 'editing' && texts()[0] === '另一处刚改过' && review().note.includes('另一处')", 8)
    stale = fake.named("prepare")[-1]
    assert stale["revision"] == 1 and stale["id"] == fake.draft["id"] and fake.draft["segments"][0]["stamp"] == 1
    refused = []

    def unavailable(body):
        refused.append(body)
        return {"error": "识别暂时不可用。 Try again."}, 409

    state["routes"][API + "prepare"] = unavailable
    page.evaluate("q('.cr-recognise').click()")
    assert page.wait_for("q('.cr-ask-redo').checkVisibility()", 4)
    page.evaluate("q('.cr-ask-redo').click()")
    assert page.wait_for("q('.cr-failed').checkVisibility() && q('.cr-retry').checkVisibility()", 8)
    assert refused[0]["redo"] == ["a" * 32] and refused[0]["revision"] == 2 and refused[0]["retry"] is False
    state["routes"][API + "prepare"] = fake.prepare
    page.evaluate("q('.cr-retry').click()")
    assert page.wait_for("review().phase === 'editing' && app.captionSeg().stamp === 2 && texts()[0] === '尼科这波拿到了首杀'", 8)
    assert fake.named("prepare")[-1] == refused[0] and not state.get("submitted")


@pytest.mark.parametrize("editor", ["zh"], indirect=True)
def test_piece_end_replacing_one_by_one_closing_unsaved_and_the_keyboard(editor):
    page, state = editor
    ending = piece("a", [(0.8, 3.2, "simp 一号"), (3.4, 6.1, "simp 二号"), (14.0, 17.2, "最后一句")], limit=18.006)
    kept = piece("b", [(1.0, 4.0, "原来的一句")], round=9, item=1, error="语音识别没有完成。 Speech recognition failed.")
    broken = piece("c", [], round=12, item=2, status="failed", error="语音识别没有完成。 Speech recognition failed.")
    broken["audio"] = True
    mute = piece("d", [], round=13, item=3, status="failed", error="无法提取解说人声。 The voice could not be isolated.")
    mute["audio"] = False
    fake = Review(state, [ending, kept, broken, mute])
    fake.voices = ["gone"]              # the first address has lapsed: the page asks for another by itself
    start(page, state)
    editing(page)
    assert eventually(lambda: len(fake.named("audio")) == 2) and page.wait_for("!review().audioLoading && !review().audioError", 6)
    click(page, ".cr-list > .cr-row:nth-of-type(1) .cr-play")
    assert page.wait_for("review().position > 0.9", 8), sound(page)
    page.evaluate("app.captionPause()")
    # A caption added in the last gap ends inside the piece, to the hundredth: the server takes it.
    act(page, 3, "add-below")
    assert page.wait_for("texts().length === 4", 4)
    assert page.evaluate("JSON.stringify(app.captionSeg().captions[3])") == json.dumps(
        {"id": 4, "start": 17.2, "end": 18, "text": "", "ai": None}, separators=(",", ":"))
    page.call("Input.insertText", text="补在结尾的一句")
    page.evaluate("q('#cr-title').focus()")
    saved(page, fake)
    act(page, 4, "times-toggle")
    assert page.wait_for("q(rowOf(4) + ' .cr-end-later')?.checkVisibility()", 4)
    page.evaluate("q(rowOf(4) + ' .cr-end-later').click()")
    assert page.evaluate("app.captionSeg().captions[3].end") == 18
    # Straight after a split the cursor is in the new line: Ctrl+Z still takes the split back.
    act(page, 3, "split")
    assert page.wait_for("texts().length === 5 && document.activeElement.classList.contains('cr-text')", 4)
    key(page, "z", "KeyZ", 90, modifiers=2)
    assert page.wait_for("texts().length === 4 && texts()[2] === '最后一句'", 4)
    # Replacing one at a time moves on: what was just written is not replaced again.
    # Alpine schedules x-show on a later animation frame. The find field must already
    # be visible and focused when the DOM flush that opens it completes.
    assert page.evaluate("""q('.cr-find-open').click();
        new Promise(done => app.$nextTick(() => done(q('#cr-find').checkVisibility()
            && document.activeElement === q('#cr-find'))))""", await_promise=True)
    page.evaluate("fill('#cr-find', 'simp'); fill('#cr-replace', 'simple')")
    assert page.wait_for("q('.cr-count').innerText === '第 1 / 2 处'", 5)
    page.evaluate("q('.cr-replace-one').click()")
    assert page.wait_for("texts()[0] === 'simple 一号' && review().active === 2", 4)
    # Refocus in the same turn as the second click, before any delayed reveal runs.
    page.evaluate("""q('.cr-replace-one').click(); q('#cr-find').focus();
        new Promise(done => app.$nextTick(() => done(true)))""", await_promise=True)
    assert page.wait_for("texts()[1] === 'simple 二号'", 4)
    assert page.evaluate("texts().slice(0, 2)") == ["simple 一号", "simple 二号"]
    # Enter in the find field goes to the next match and keeps the cursor in the field.
    assert page.evaluate("document.activeElement.id") == "cr-find"
    key(page, "Enter", "Enter", 13)
    assert page.wait_for("review().find.index === 1 && review().active === 2 && document.activeElement.id === 'cr-find'", 4)
    key(page, "Enter", "Enter", 13)
    assert page.wait_for("review().find.index === 0 && review().active === 1 && document.activeElement.id === 'cr-find'", 4)
    page.evaluate("q('.cr-find-close').click()")
    saved(page, fake)
    # Recognising again failed: the captions that were there stay, and the piece says so.
    page.evaluate("q('.cr-piece:nth-of-type(2)').click()")
    assert page.wait_for("q('.cr-banner').innerText.includes('原来的字幕都还在') && !q('.cr-retry-piece').checkVisibility()", 5)
    page.evaluate("q('.cr-recognise').click()")
    assert page.wait_for("review().phase === 'editing' && q('.cr-note').innerText.includes('重新识别没有成功')", 10)
    assert fake.named("prepare")[-1]["redo"] == ["b" * 32] and "字幕已生成" not in page.evaluate("q('.cr-note').innerText")
    # Where the voice could not be isolated there is nothing to listen to yet: no captions are typed blind.
    page.evaluate("q('.cr-piece:nth-of-type(4)').click()")
    assert page.wait_for("q('.cr-banner').innerText.includes('无法提取解说人声') && q('.cr-add').disabled && q('.cr-retry-piece').checkVisibility()", 5)
    # A retry recovers the recognition without replacing this piece's manual captions.
    page.evaluate("q('.cr-piece:nth-of-type(3)').click()")
    assert page.wait_for("q('.cr-retry-piece').checkVisibility()", 5)
    page.evaluate("q('.cr-add').click()")
    assert page.wait_for("texts().length === 1 && document.activeElement.id === 'cr-text-1'", 5)
    page.call("Input.insertText", text="手写的一句")
    page.evaluate("q('#cr-title').focus()")
    saved(page, fake)
    state["heal"] = True
    assert len(fake.named("prepare")) == 2
    page.evaluate("q('.cr-retry-piece').click()")
    assert page.wait_for("review().phase === 'editing' && app.captionSeg().status === 'ok' && !review().ask", 10)
    assert page.evaluate("texts()") == ["手写的一句"]
    retried = fake.named("prepare")[2]
    assert retried["redo"] == ["c" * 32] and retried["retry"] is True
    # Only the separate overwrite action asks to discard what was typed, then names the same piece.
    page.evaluate("q('.cr-recognise').click()")
    assert page.wait_for("q('.cr-ask').innerText.includes('覆盖本片段已修改的 1 处内容') && q('.cr-ask-redo').checkVisibility()", 5)
    assert len(fake.named("prepare")) == 3
    page.evaluate("q('.cr-ask-redo').click()")
    assert page.wait_for("review().phase === 'editing' && review().draft.segments[2].stamp === 3", 10)
    assert fake.named("prepare")[3]["redo"] == ["c" * 32] and fake.named("prepare")[3]["retry"] is False
    assert page.evaluate("texts()") == []
    # A small window: the question stays above the buttons, in view and not covered by them.
    page.call("Emulation.setDeviceMetricsOverride", width=820, height=560, deviceScaleFactor=1, mobile=False)
    page.evaluate("q('.cr-piece:nth-of-type(1)').click()")
    assert page.wait_for("texts().length === 4", 5)
    page.evaluate("q('.cr-restore').click()")
    assert page.wait_for("q('.cr-ask-restore').checkVisibility()", 5)
    assert page.evaluate("""(() => { const box = q('.cr-ask-restore').getBoundingClientRect(), foot = q('.cr-foot').getBoundingClientRect();
        const top = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
        return top?.closest('.cr-ask-restore') !== null && box.bottom <= foot.top + 1 && foot.bottom <= innerHeight + 1; })()""")
    screenshot(page, "caption-review-ask-small-zh")
    page.evaluate("q('.cr-ask-no').click()")
    # A phone-wide window in Chinese: nothing spills out of the sheet, and the button that finishes is in view.
    page.call("Emulation.setDeviceMetricsOverride", width=390, height=740, deviceScaleFactor=1, mobile=False)
    assert page.wait_for("q('.cr-sheet').getBoundingClientRect().width <= innerWidth", 4)
    assert spilling(page) == []
    assert page.evaluate("q('.cr-list').clientHeight > 80 && q('.cr-confirm').getBoundingClientRect().bottom <= innerHeight + 1")
    screenshot(page, "caption-review-zh-390")
    page.call("Emulation.setDeviceMetricsOverride", width=1200, height=820, deviceScaleFactor=1, mobile=False)
    # A caption size that cannot be drawn is reported here, before anything is confirmed or closed.
    page.evaluate("q('.cr-style summary').click()")
    assert page.wait_for("q('.cr-size').checkVisibility()", 4)
    page.evaluate("fill('.cr-size', '90'); q('.cr-confirm').click()")
    assert page.wait_for("q('.cr-ask p').innerText === app.t('commentarySizeError') && q('.cr-sheet').open", 5)
    assert not fake.named("confirm") and not state.get("submitted")
    page.evaluate("q('.cr-ask-no').click(); fill('.cr-size', '62')")
    assert page.wait_for("!app.commentaryStyleError()", 4)
    # Closing while the disk refuses the save: the sheet stays and asks. Nothing typed is dropped unasked.
    fake.fail_save = True
    type_into(page, "#cr-text-3", "磁盘满时改的一句")
    page.evaluate("q('.cr-close').click()")
    assert page.wait_for("q('.cr-ask').innerText.includes('有修改还没能保存') && q('.cr-ask-abandon').checkVisibility()", 8)
    assert page.evaluate("q('.cr-sheet').open && texts()[2]") == "磁盘满时改的一句"
    fake.fail_save = False
    page.evaluate("q('.cr-ask-no').click(); q('.cr-foot .cr-back').click()")
    assert page.wait_for("!q('.cr-sheet').open && q('.cc-editor').open && !app.captionReview", 8)
    assert fake.draft["segments"][0]["captions"][2]["text"] == "磁盘满时改的一句"
    page.evaluate("q('.cc-confirm').click()")
    assert page.wait_for("q('.cr-sheet').open", 8)
    editing(page)
    fake.fail_save = True
    type_into(page, "#cr-text-3", "这次选择放弃")
    page.evaluate("q('.cr-close').click()")
    assert page.wait_for("q('.cr-ask-abandon').checkVisibility()", 8)
    page.evaluate("q('.cr-ask-abandon').click()")
    assert page.wait_for("!q('.cr-sheet').open && !app.captionReview", 5)
    fake.fail_save = False
    assert fake.draft["segments"][0]["captions"][2]["text"] == "磁盘满时改的一句" and not state.get("submitted")
    # Confirmed, but the check before recording says no: the page says that nothing was added.
    page.evaluate("q(queue).click()")
    assert page.wait_for("q('.cc-editor').open", 6)
    page.evaluate("q('.cc-confirm').click()")
    assert page.wait_for("q('.cr-sheet').open", 8)
    editing(page)
    page.evaluate("app.checkRecording = async () => false; q('.cr-confirm').click()")
    assert page.wait_for("q('.cr-ask-confirm')?.checkVisibility()", 5)      # one piece still has no captions
    page.evaluate("q('.cr-ask-confirm').click()")
    assert page.wait_for("!q('.cr-sheet').open && app.toasts.some(m => m.text.includes('这次没有加入队列'))", 8)
    assert fake.named("confirm") and not state.get("submitted")
