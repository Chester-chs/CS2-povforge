"""The real page against the real local server: what is typed in the review is what the queued task owns."""
import json
import time
from types import SimpleNamespace

import pytest

from povforge import cdp, tools
from povforge.commentary import reviewed
from povforge.gui import server
from test_caption_review import SAID
from test_caption_review_browser import act, click, eventually, key, screenshot, type_into
from test_caption_review_server import ADD, REVIEW, desk  # noqa: F401
from test_gui_security import http_app  # noqa: F401


pytestmark = pytest.mark.skipif(cdp.find_browser() is None or not tools.find_ffmpeg(),
                                reason="Edge/Chrome and FFmpeg required")


def test_what_is_typed_in_the_page_reaches_the_server_the_queue_and_the_confirmed_captions(desk):  # noqa: F811
    body = desk.body()
    # The HTTP security fixture has no desktop background services. Give /api/state the
    # fields a real App provides, and wait for the first refresh before entering review.
    desk.app.update = desk.app.screen = None
    desk.app.setup = SimpleNamespace(status=lambda: dict(windows=True, ffmpeg="ffmpeg", hlae="hlae", cs2="cs2"))
    desk.app.auto = SimpleNamespace(status=lambda: dict(enabled=False, accounts=[], recent=[]))
    # Keep the fake launch guard, but give the live page the complete idle/progress fields.
    job, idle = desk.app.job.snapshot, server.Job().snapshot()
    desk.app.job.snapshot = lambda: {**idle, **job()}
    desk.app.prefs.update({**server.load_prefs(), **desk.app.prefs, "notes_seen": True, "folders_set": True,
                           "lang": "zh", "player_look": False, "auto_mm": False, "organized": True})
    with cdp.Browser(size=(1200, 820)) as browser:
        page = browser.page()
        page.call("Page.enable")
        page.call("Page.addScriptToEvaluateOnNewDocument", source="""
            window.errors = []; addEventListener('error', e => errors.push(e.message));
            addEventListener('unhandledrejection', e => errors.push(String(e.reason?.message || e.reason)));""")
        page.call("Page.navigate", url="http://%s/" % desk.authority)
        assert page.wait_for("window.Alpine && Alpine.$data(document.body)?.booted "
                             "&& typeof Alpine.$data(document.body).openCaptionReview === 'function'", 30), page.evaluate("errors")
        # The selection is the one the commentary page would send; the queue call is the page's own request.
        page.evaluate("""
            window.app = Alpine.$data(document.body); window.q = s => document.querySelector(s);
            window.body = %s; window.queued = [];
            window.rowOf = n => '.cr-list > .cr-row:nth-of-type(' + n + ')';
            window.texts = () => app.captionSeg().captions.map(c => c.text);
            window.review = () => app.captionReview;
            window.settled = () => !Object.keys(review().dirty).length && !review().saving && !review().saveError;
            app.lang = 'zh';
            app.captionRequest = () => JSON.parse(JSON.stringify({items:body.items, commentary:body.commentary,
              commentary_subtitles:body.commentary_subtitles}));
            app.submitReel = async (watch, trial, captions) => {
              queued.push(await app.post(%s, {...body, commentary_captions:captions}).catch(e => ({failed:e.message})));
              return true; };
            app.openCaptionReview(null)""" % (json.dumps(body), json.dumps(ADD)))
        assert page.wait_for("review()?.phase === 'editing' && document.querySelectorAll('.cr-list > .cr-row').length === 3", 30), \
            page.evaluate("JSON.stringify([review()?.phase, review()?.error, review()?.progress])")
        assert page.evaluate("texts()") == SAID
        facts = page.evaluate("q('.cr-facts').innerText")
        for fact in ("cast.dem", "第 1 回合", "中文", "共 3 条", "已修改 0 处"):
            assert fact in facts, (fact, facts)
        draft = page.evaluate("review().draft.id")
        piece = page.evaluate("app.captionSeg().key")

        # The picture comes from the caption renderer, the sound from the isolated voice of this piece.
        assert page.wait_for("review().preview.startsWith('data:image/png;base64,') && q('.cr-preview img')?.naturalWidth > 100", 40), \
            page.evaluate("JSON.stringify([review().previewError, review().previewBusy])")
        click(page, rowOf(2) + " .cr-play")
        assert page.wait_for("review().playing && review().single === 2 && !review().audioError", 10), \
            page.evaluate("JSON.stringify([review().audioError, review().audioLoading])")
        assert page.wait_for("!review().playing && Math.abs(review().position - 1.9) < .2", 8), "it stops where the caption ends"
        assert page.evaluate("q('dialog.cr-sheet audio').duration") > 2
        screenshot(page, "caption-review-live-zh")

        # A corrected name, a moved start and a split: each is on the server as soon as it is saved.
        type_into(page, "#cr-text-1", "NiKo", select=(0, 2))
        page.evaluate("q('#cr-title').focus()")
        assert page.wait_for("settled() && texts()[0] === 'NiKo在香蕉道拿下首杀'", 8)
        act(page, 1, "times-toggle")
        assert page.wait_for("q('.cr-start-later')?.checkVisibility()", 4)
        page.evaluate("q('.cr-start-later').click()")
        assert page.wait_for("settled() && app.captionSeg().captions[0].start === 0.3", 8)
        page.evaluate("const t = q('#cr-text-3'); t.focus(); t.setSelectionRange(3, 3)")
        key(page, "Enter", "Enter", 13, modifiers=2)
        assert page.wait_for("settled() && texts().length === 4 && texts()[2] === '漂亮的' && texts()[3] === '三杀'", 8), \
            page.evaluate("JSON.stringify([texts(), review().saveError])")
        status, kept = desk.post(REVIEW + "load", {"id": draft})
        assert status == 200
        rows = kept["draft"]["segments"][0]["captions"]
        assert [r["text"] for r in rows] == ["NiKo在香蕉道拿下首杀", SAID[1], "漂亮的", "三杀"]
        assert rows[0]["start"] == .3 and rows[2]["end"] == rows[3]["start"]
        shown = json.loads(page.evaluate("JSON.stringify(app.captionSeg().captions.map(c => [c.id, c.start, c.end, c.text, c.ai]))"))
        assert shown == [[r["id"], r["start"], r["end"], r["text"], r["ai"]] for r in rows], "page and server hold the same rows"
        found = json.loads(page.evaluate("app.post(%s, {demo:body.items[0].demo, commentary:body.commentary,"
                                         "commentary_subtitles:'zh'}).then(JSON.stringify)" % json.dumps(REVIEW + "find"),
                                         await_promise=True))
        assert found["draft"]["edited"] == 1 and found["draft"]["updated"] > 0

        # The same draft changed in another window: the page takes the newer one and says so.
        elsewhere = [dict(r) for r in rows]
        elsewhere[1]["text"] = "kyousuke 补枪"
        status, answer = desk.post(REVIEW + "save", {"id": draft, "revision": kept["draft"]["revision"], "changes": [
            {"key": piece, "stamp": kept["draft"]["segments"][0]["stamp"], "captions": elsewhere}]})
        assert status == 200, answer
        type_into(page, "#cr-text-1", "！", select=(100, 100))
        assert page.wait_for("texts()[1] === 'kyousuke 补枪' && review().note.includes('另一处')", 8), \
            page.evaluate("JSON.stringify([texts(), review().note, review().saveError])")
        type_into(page, "#cr-text-1", "！", select=(100, 100))
        page.evaluate("q('#cr-title').focus()")
        assert page.wait_for("settled() && texts()[0] === 'NiKo在香蕉道拿下首杀！'", 8)

        # Recognising this piece again is asked for first, and the server takes the piece the page names.
        page.evaluate("q('.cr-recognise').click()")
        assert page.wait_for("q('.cr-ask')?.checkVisibility()", 4)
        page.evaluate("q('.cr-ask-no').click()")
        assert page.evaluate("texts()[0]") == "NiKo在香蕉道拿下首杀！"

        # Confirmed: the queue gets the name of exactly these captions, and the file holds what was typed.
        page.evaluate("q('.cr-confirm').click()")
        assert page.wait_for("queued.length === 1 && !q('.cr-sheet').open", 15), \
            page.evaluate("JSON.stringify([review()?.error, review()?.ask, review()?.note, queued])")
        assert "failed" not in page.evaluate("queued[0]"), page.evaluate("queued[0].failed")
        assert page.evaluate("errors") == []
    assert eventually(lambda: len(desk.app.queue.items) == 1)
    task = desk.app.queue.items[0]
    name = task["commentary_captions"]["sha256"]
    frozen = reviewed.load(desk.store.confirmed(name), name)
    lines = [tuple(c[:3]) for c in frozen.segments[0].captions]
    assert [text for _, _, text in lines] == ["NiKo在香蕉道拿下首杀！", "kyousuke 补枪", "漂亮的", "三杀"]
    assert lines[0][0] == .3 and task["commentary_captions"]["captions"] == 4
    assert time.time() - desk.store.confirmed(name).stat().st_mtime < 120


def rowOf(n):
    return ".cr-list > .cr-row:nth-of-type(%d)" % n
