"""Cross-check the automatic and reviewed paths on the same broadcast clock."""
import json

import pytest

from povforge import pipeline, reel
from povforge.commentary import captions, review
from test_caption_review import (ONE, SAID, SPLIT, Speaker, change, confirm_edit, hear, recorded, rows_of,
                                 studio)  # noqa: F401
from test_caption_review_render import film, no_recogniser, spoken


_recognize = captions.recognize


def test_automatic_review_and_late_first_frame_share_the_original_samples(studio, monkeypatch):  # noqa: F811
    items = [studio.item(weapons=())]
    studio.stage(ONE)
    monkeypatch.setattr(captions, "recognize", _recognize)
    made = film(monkeypatch)
    for take, late in enumerate((1., 0., .5, 1.)):
        recorded(monkeypatch, late)
        reel.run(studio.cfg, f"Auto {take}", items, placeholder=True, commentary="cast.mp4", commentary_subtitles="zh")
        assert len(Speaker.calls) == len(studio.heard) == 1
        assert spoken(made.ass[-1])[0] == (round(.2 - late / 10, 2), round(.9 - late / 10, 2), SAID[0])
        assert made.mixed[-1][1] == pytest.approx(made.cuts[-1][1] - made.cuts[-1][0], abs=.001)
    # Opening the review should reuse that automatic text, not another window's draft.
    frozen, _ = confirm_edit(studio, ONE, items, lambda n, rows: rows[0].update(text="人工校对"))
    assert len(Speaker.calls) == len(studio.heard) == 1
    recorded(monkeypatch, .5)
    reel.run(studio.cfg, "Checked", items, placeholder=True, commentary="cast.mp4",
             commentary_subtitles="zh", commentary_captions=frozen)
    assert spoken(made.ass[-1])[0] == (.15, .85, "人工校对")
    assert len(Speaker.calls) == len(studio.heard) == 1
    reel.run(studio.cfg, "No draft", items, placeholder=True, commentary="cast.mp4", commentary_subtitles="zh")
    assert spoken(made.ass[-1])[0][2] == SAID[0]
    assert len(Speaker.calls) == len(studio.heard) == 1
    reel.run(studio.cfg, "English", items, placeholder=True, commentary="cast.mp4", commentary_subtitles="en")
    assert len(Speaker.calls) == 1 and [lang for _, lang in studio.heard] == ["zh", "en"]


def test_an_invalid_cached_transcript_is_rebuilt_without_separating_again(studio, monkeypatch):  # noqa: F811
    items = [studio.item(weapons=())]
    studio.stage(ONE)
    monkeypatch.setattr(captions, "recognize", _recognize)
    recorded(monkeypatch)
    made = film(monkeypatch)
    for name in ("First", "Recovered"):
        reel.run(studio.cfg, name, items, placeholder=True, commentary="cast.mp4", commentary_subtitles="zh")
        assert spoken(made.ass[-1])[0][2] == SAID[0]
        if name == "First":
            path, = (pipeline.work_root(studio.cfg) / "commentary" / "captions-v1").glob("*.json")
            path.write_text('[{"offsets":{"from":0,"to":1}}]', encoding="utf-8")
    assert len(Speaker.calls) == 1 and len(studio.heard) == 2


def test_the_only_caption_missing_on_a_late_frame_warns_instead_of_failing(studio, monkeypatch):  # noqa: F811
    def edit(n, rows):
        rows[:] = [{"id": 9, "start": 0., "end": .1, "text": "开场", "ai": None}]
    items = [studio.item(weapons=())]
    frozen, _ = confirm_edit(studio, ONE, items, edit)
    recorded(monkeypatch, late=1)
    made = film(monkeypatch)
    no_recogniser(monkeypatch)
    output = reel.run(studio.cfg, "Late", items, placeholder=True, commentary="cast.mp4",
                      commentary_subtitles="zh", commentary_captions=frozen)
    assert output.exists() and len(made.mixed) == 1 and made.ass == [None]
    assert any("警告" in row and "「开场」" in row for row in made.log)
    assert len(Speaker.calls) == 1


@pytest.mark.parametrize("start", [10., 100.])
def test_exactly_fifty_milliseconds_left_plays_at_any_broadcast_time(start):
    from povforge.commentary import reviewed
    segment = reviewed.Segment(start, start + 5., 5., "p", 1, 1, ((0., .1, "opening"),))
    frozen = reviewed.Reviewed("en", "file:x", (segment,))
    frozen.check("file:x", "en", [(start + .05, start + 5.)])
    assert frozen.lost(0, start + .05, 4.95, 4.95) == ([], [])
    line, = frozen.lines(0, start + .05, 4.95, 4.95)
    assert line.start == 0 and line.end == pytest.approx(.05)
    assert frozen.lost(0, start + .051, 4.949, 4.949) == (["opening"], [])
    assert len(captions.lines([{"offsets":{"from": 200, "to": 250}, "text":"opening"}], 1.)) == 1


def test_truncated_broadcast_is_retryable_and_not_remembered_as_silence(studio, monkeypatch):
    import numpy as np
    from povforge.commentary import voice

    def truncated(self, source, at, duration, out):
        voice.VoiceExtractor("ffmpeg", studio.tmp, lambda _: None).extract(source, at, duration, out)

    with monkeypatch.context() as patch:
        patch.setattr(Speaker, "extract", truncated)
        patch.setattr(voice, "_decode", lambda *a: np.zeros(10))
        draft, _ = studio.prepare(ONE, [studio.item()])
    piece, = review.view(draft)["segments"]
    assert piece["status"] == "failed" and not piece["audio"] and "Insufficient" in piece["error"]
    retried, _ = studio.prepare(ONE, [studio.item()])
    assert review.view(retried)["segments"][0]["status"] == "ok"


@pytest.mark.parametrize("field,damage", [("edited", None), ("touched", "yesterday"), ("duration", 10 ** 400),
                                           ("key", "0" * 32), ("stamp", -1), ("next", 0)])
def test_a_broken_field_cannot_destroy_manually_written_text(studio, field, damage):  # noqa: F811
    draft, _ = studio.prepare(ONE, [studio.item()])
    path = studio.store.root / "drafts" / (draft["scope"] + ".json")
    segment, = draft["segments"].values()
    segment["captions"][0]["text"] = "校对稿不能丢"
    segment["edited"] = True
    if damage is None:
        segment.pop(field)
    else:
        segment[field] = damage
    raw = json.dumps(draft, ensure_ascii=False).encode()
    path.write_bytes(raw)
    studio.prepare(ONE, [studio.item()])
    backup, = path.parent.glob(path.name + ".corrupt-*")
    assert backup.read_bytes() == raw
    assert studio.store.take_recovered(draft["scope"])


def test_retry_keeps_a_failed_pieces_manual_work_and_restores_the_original(studio, monkeypatch):  # noqa: F811
    items = [studio.item()]
    def broken(*a, **kw):
        raise RuntimeError("未识别。 Failed.")
    monkeypatch.setattr(review.lyric_asr, "transcribe_voice", broken)
    draft, request = studio.prepare(ONE, items)
    view = review.view(draft)
    segment, = view["segments"]
    typed = [{"id": 1, "start": .3, "end": 1.4, "text": "自己听写的一句", "ai": None}]
    saved = studio.store.update(view["id"], change(view, 0, typed))
    monkeypatch.setattr(review.lyric_asr, "transcribe_voice", lambda *a, **kw: hear(*a[:3]))
    def retry():
        return review.build(studio.cfg, items, "cast.mp4", "zh", request, studio.store, log=lambda _: None,
                            step=lambda *a: None, cancelled=lambda: False, redo=frozenset({segment["key"]}),
                            expected_revision=saved["revision"], expected_scope=view["id"], retry=True)
    retried, = review.view(retry())["segments"]
    assert retried["status"] == "ok" and not retried["error"]
    assert retried["captions"][0]["text"] == typed[0]["text"] and retried["captions"][0]["end"] == 1.4
    assert [c["text"] for c in retried["captions"]] == [typed[0]["text"], SAID[2]]
    assert [c["text"] for c in retried["original"]] == SAID
    with pytest.raises(review.Stale):
        retry()


def test_rerecognition_cannot_erase_a_concurrent_correction(studio, monkeypatch):  # noqa: F811
    items = [studio.item()]
    draft, request = studio.prepare(ONE, items)
    view = review.view(draft)
    rows = rows_of(view)
    rows[0]["text"] = "刚保存的修改"

    def simultaneous(*args, **kwargs):
        studio.store.update(view["id"], change(view, 0, rows))
        return hear(*args[:3])

    monkeypatch.setattr(review.lyric_asr, "transcribe_voice", simultaneous)
    with pytest.raises(review.Stale):
        review.build(studio.cfg, items, "cast.mp4", "zh", request, studio.store, log=lambda _: None,
                     step=lambda *a: None, cancelled=lambda: False, redo=frozenset(draft["order"]),
                     expected_revision=view["revision"], expected_scope=view["id"])
    assert rows_of(review.view(studio.store.require(view["id"]))) == rows


def test_retry_is_limited_to_the_requested_piece_even_if_both_failed(studio, monkeypatch):
    items = [studio.item()]
    def broken(*a, **kw):
        raise RuntimeError("无法识别。 Failed.")

    with monkeypatch.context() as m:
        m.setattr(review.lyric_asr, "transcribe_voice", broken)
        draft, request = studio.prepare(SPLIT, items)
    first, second = draft["order"]
    assert all(piece["status"] == "failed" for piece in draft["segments"].values())
    active = set()
    monkeypatch.setattr(review.voices, "prune", lambda folder, keep: active.update(keep))
    retried = review.build(studio.cfg, items, "cast.mp4", "zh", request, studio.store, log=lambda _: None,
                           step=lambda *a: None, cancelled=lambda: False, redo=frozenset({first}),
                           expected_revision=draft["revision"], expected_scope=draft["scope"], retry=True)
    assert len(studio.heard) == 1
    assert retried["segments"][first]["status"] == "ok"
    assert retried["segments"][second] == draft["segments"][second]
    assert active == {piece["voice"] for piece in draft["segments"].values()}


def test_same_clock_different_rounds_have_independent_corrections(studio):  # noqa: F811
    items = [studio.item(n, weapons=(), commentary_start=115., commentary_end=120.) for n in (1, 3)]
    draft, request = studio.prepare(ONE, items)
    view = review.view(draft)
    assert [s["round"] for s in view["segments"]] == [1, 3]
    assert len(set(draft["order"])) == 2
    assert len(Speaker.calls) == len(studio.heard) == 1
    rows = rows_of(view, 1)
    rows[0]["text"] = "第二段"
    saved = studio.store.update(view["id"], change(view, 1, rows))
    loaded = review.view(saved)
    assert rows_of(loaded, 0)[0]["text"] == SAID[0] and rows_of(loaded, 1)[0]["text"] == "第二段"
    assert studio.store.confirm(view["id"], request)["segments"] == 2
    for n in (1, 3):
        single, _ = studio.prepare(ONE, [items[n // 2]])
        assert rows_of(review.view(single))[0]["text"] == (SAID[0] if n == 1 else "第二段")
    restored, _ = studio.prepare(ONE, list(reversed(items)))
    assert [rows_of(review.view(restored), i)[0]["text"] for i in (0, 1)] == ["第二段", SAID[0]]
    assert len(Speaker.calls) == len(studio.heard) == 1


def test_cancellation_during_cache_housekeeping_cannot_replace_the_draft(studio, monkeypatch):
    items = [studio.item()]
    draft, _ = studio.prepare(ONE, items)
    view = review.view(draft)
    rows = rows_of(view)
    rows[0]["text"] = "保留这次手写的修改"
    saved = studio.store.update(view["id"], change(view, 0, rows))
    stop = []
    monkeypatch.setattr(review.voices, "prune", lambda *a: stop.append(True))
    with pytest.raises(review.Cancelled):
        studio.prepare(ONE, items, redo=frozenset(draft["order"]), stop=lambda: bool(stop))
    assert studio.store.require(view["id"]) == saved


def test_shortest_manual_caption_survives_a_longer_selection(studio):
    from test_caption_review import LONGER
    draft, _ = studio.prepare(ONE, [studio.item()])
    view = review.view(draft)
    short = [{"id": 1, "start": 1.1, "end": 1.2, "text": "好", "ai": None}]
    studio.store.update(view["id"], change(view, 0, short))
    moved, _ = studio.prepare(LONGER, [studio.item()])
    assert rows_of(review.view(moved))[0]["text"] == "好"


@pytest.mark.parametrize("shift", [.125, -.125])
def test_a_half_centisecond_tie_cannot_shorten_and_drop_a_carried_caption(tmp_path, shift):
    from test_caption_review import NAME, cut, lay
    store = review.Store(tmp_path)
    first = review.view(lay(store, cut(100., 105.), 5., []))
    lines = [{"id": 1, "start": .32, "end": .42, "text": "好", "ai": None},
             {"id": 2, "start": .42, "end": .52, "text": "球", "ai": None}]
    store.update(NAME, change(first, 0, lines))
    lay(store, cut(100. - shift, 105.), 5. + shift, [])
    carried = rows_of(review.view(store.require(NAME)))
    assert [c["text"] for c in carried] == ["好", "球"]
    assert all(c["end"] - c["start"] == pytest.approx(.1) for c in carried)
    assert carried[0]["end"] == carried[1]["start"]
    assert store.confirm(NAME, "r")["captions"] == 2


@pytest.mark.parametrize("overlap", [0., .01, 1.])
def test_overlapping_pieces_keep_both_independent_corrections(tmp_path, overlap):
    from test_caption_review import NAME, cut, lay
    store = review.Store(tmp_path)
    first = review.view(lay(store, cut(100., 105.), 5., []))
    store.update(NAME, change(first, 0, [{"id": 1, "start": 1., "end": 2., "text": "first"}]))
    second = review.view(lay(store, cut(105. - overlap, 109.), 4. + overlap, []))
    store.update(NAME, change(second, 0, [{"id": 1, "start": 2., "end": 3., "text": "second"}]))
    both = lay(store, cut(100., 109.), 9., [{"start": 1., "end": 2., "text": "AI first"}])
    rows = rows_of(review.view(both))
    assert [c["text"] for c in rows] == ["first", "second"]
    assert [c["start"] for c in rows] == pytest.approx([1., 7. - overlap])
    assert store.confirm(NAME, "r")["captions"] == 2


def test_newer_piece_owns_its_deleted_and_merged_lines_but_not_its_neighbours(tmp_path):
    from test_caption_review import NAME, cut, lay
    store = review.Store(tmp_path)
    old = review.view(lay(store, cut(100., 110.), 10., []))
    rows = [{"id": i + 1, "start": t, "end": t + .5, "text": text}
            for i, (t, text) in enumerate([(1., "left"), (4., "deleted"), (5., "part A"),
                                           (6., "part B"), (8., "right")])]
    store.update(NAME, change(old, 0, rows))
    middle = review.view(lay(store, cut(103., 107.), 4., []))
    assert [c["text"] for c in rows_of(middle)] == ["deleted", "part A", "part B"]
    store.update(NAME, change(middle, 0, [{"id": 2, "start": 2., "end": 3.5, "text": "merged"}]))
    extended = lay(store, cut(100., 112.), 12., [
        {"start": 4., "end": 4.5, "text": "AI deleted"}, {"start": 10., "end": 11., "text": "new"}])
    rows = rows_of(review.view(store.require(NAME)))
    assert [c["text"] for c in rows] == ["left", "merged", "right", "new"]
    assert [c["id"] for c in rows] == [1, 2, 3, 4]
    assert rows[-1]["ai"] == 1
    assert store.confirm(NAME, extended["request"])["captions"] == 4


def test_a_sentence_halved_by_a_newer_edit_is_never_shown_twice(tmp_path):
    from test_caption_review import NAME, cut, lay
    store = review.Store(tmp_path)
    first = review.view(lay(store, cut(100., 106.), 6., []))
    store.update(NAME, change(first, 0, [{"id": 1, "start": 4.5, "end": 5.5, "text": "shared"}]))
    second = review.view(lay(store, cut(105., 111.), 6., []))
    half, = rows_of(second)
    assert (half["start"], half["end"]) == (0., .5)
    store.update(NAME, change(second, 0, [half, {"id": 2, "start": 2., "end": 3., "text": "next"}]))
    both = review.view(lay(store, cut(100., 111.), 11., []))
    assert [c["text"] for c in rows_of(both)] == ["shared", "next"]
    assert store.confirm(NAME, "r")["captions"] == 2


@pytest.mark.parametrize("start,expected", [(100., "manual"), (100.05, "AI")])
def test_short_piece_carries_only_when_fully_covered(tmp_path, start, expected):
    from test_caption_review import NAME, cut, lay
    store = review.Store(tmp_path)
    short = review.view(lay(store, cut(100., 100.75), .75, []))
    store.update(NAME, change(short, 0, [{"id": 1, "start": .2, "end": .4, "text": "manual"}]))
    wide = lay(store, cut(start, start + 3.), 3., [{"start": .2, "end": .4, "text": "AI"}])
    assert [c["text"] for c in rows_of(review.view(wide))] == [expected]


def test_a_large_selection_keeps_every_saved_piece_when_switching_away_and_back(tmp_path):
    from test_caption_review import META, NAME, cut, lay
    store = review.Store(tmp_path)
    pieces = [cut(5. * n, 5. * n + 5) for n in range(81)]
    fresh = {p.key: review._fresh_segment(p, "b" * 40, 5., 5., "ok", []) for p in pieces}
    view = review.view(store.merge(NAME, META, pieces, fresh))
    store.update(NAME, [change(view, n, [{"id": 1, "start": .1, "end": .5, "text": str(n)}])[0]
                        for n in range(len(pieces))])
    lay(store, cut(1000., 1005.), 5., [])
    assert review.view(store.require(NAME))["archived"] == len(pieces)
    restored = review.view(store.merge(NAME, META, pieces, {}))
    assert [rows_of(restored, n)[0]["text"] for n in range(len(pieces))] == [str(i) for i in range(len(pieces))]


def test_invalid_rounded_row_and_oversized_piece_do_not_damage_a_valid_draft(studio):
    draft, _ = studio.prepare(ONE, [studio.item()])
    view = review.view(draft)
    short = [{"id": 1, "start": .005, "end": .105, "text": "小数", "ai": None}]
    with pytest.raises(ValueError, match="previous draft"):
        studio.store.update(view["id"], change(view, 0, short))
    assert studio.store.require(view["id"]) == draft
    from test_caption_review import cut
    piece = cut(100., 600.)
    too_many = [dict(start=n / 10, end=(n + 1) / 10, text="x") for n in range(4001)]
    fresh = review._fresh_segment(piece, "a" * 40, 500., 500., "ok", too_many)
    with pytest.raises(ValueError, match="previous draft"):
        studio.store.merge(view["id"], {}, [piece], {piece.key: fresh})
    assert studio.store.require(view["id"]) == draft


def test_same_clock_cannot_substitute_another_player_before_recording(studio, monkeypatch):
    items = [studio.item(weapons=())]
    frozen, _ = confirm_edit(studio, ONE, items, lambda n, rows: None)
    other = [reel.ReelItem(items[0].demo, "b", 1)]
    from povforge.commentary import ranges
    monkeypatch.setattr(ranges, "record_order", lambda *a: pytest.fail("recording should be refused"))
    with pytest.raises(ValueError, match="do not match"):
        reel.run(studio.cfg, "Wrong player", other, placeholder=True, commentary="cast.mp4",
                 commentary_subtitles="zh", commentary_captions=frozen)
