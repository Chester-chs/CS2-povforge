"""Captions are recognised before recording, corrected by a person and burnt in exactly as confirmed."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from types import SimpleNamespace
import wave

import numpy as np
import pytest

from povforge import cli, hlae, lyric_asr, lyrics, pipeline, reel
from povforge.commentary import inputs, review, reviewed, service, voices
from povforge.config import Config
from povforge.model import Death
from test_commentary_weapons import align, game, kill


STAMP = 1_700_000_000       # the fixture files keep one age, as a real demo and broadcast do between visits
SAID = ["尼克在香蕉道拿下首杀", "kyousuke 补枪成功", "漂亮的三杀"]


class Speaker:
    """Stands in for the voice model: a steady tone as long as the requested cut."""
    calls: list = []

    def __init__(self, *args):
        pass

    def extract(self, src, at, duration, out):
        Speaker.calls.append((round(at, 3), round(duration, 3)))
        pcm = (np.sin(np.arange(round(duration * 16000)) * .11) * 7000).astype("<i2")
        with wave.open(str(out), "wb") as stream:
            stream.setparams((1, 2, 16000, 0, "NONE", "NONE"))
            stream.writeframes(pcm.tobytes())


def hear(path, language, prompt):
    return [{"offsets": {"from": 200 + 1000 * n, "to": 900 + 1000 * n}, "text": text} for n, text in enumerate(SAID)]


@pytest.fixture
def studio(tmp_path, monkeypatch):
    """A demo, a broadcast and a recogniser that hears the same sentences in every cut."""
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path / "state"))
    Speaker.calls = []
    heard = []

    def transcribe(path, language, prompt, stop=None):
        heard.append((Path(path).name, language))
        return hear(path, language, prompt)

    monkeypatch.setattr(service, "VoiceExtractor", Speaker)
    monkeypatch.setattr(review.lyric_asr, "transcribe_voice", transcribe)
    monkeypatch.setattr(review.captions, "ensure_ready", lambda log: None)
    monkeypatch.setattr(service.captions, "recognize", lambda *a: pytest.fail("The final cut must not recognise again."))
    cfg = Config(output_dir=tmp_path / "output")
    store = review.Store(tmp_path / "state" / "captions")
    demo, video = tmp_path / "cast.dem", tmp_path / "cast.mp4"
    video.write_bytes(b"broadcast")
    os.utime(video, (STAMP, STAMP))

    def item(n=1, weapons=("awp",), **kw):
        return reel.ReelItem(str(demo), "p", n, weapons=weapons, **kw)

    def stage(deaths):
        data = game(tmp_path, deaths)
        os.utime(demo, (STAMP, STAMP))
        align(monkeypatch, data)
        monkeypatch.setattr(service, "resolve_video", lambda *a: video)
        return data

    def prepare(deaths, items, *, language="zh", source="cast.mp4", redo=frozenset(), steps=None, stop=lambda: False):
        stage(deaths)
        rows = [{"demo": it.demo, "steamid": it.steamid, "round": it.round, "end_round": it.last_round,
                 "weapons": list(it.weapons)} for it in items]
        request = review.request_digest(rows, source, language)
        draft = review.build(cfg, items, source, language, request, store, log=lambda _: None,
                             step=(lambda *a: steps.append(a)) if steps is not None else (lambda *a: None),
                             cancelled=stop, redo=redo, label=source)
        return draft, request

    return SimpleNamespace(cfg=cfg, store=store, heard=heard, prepare=prepare, stage=stage, item=item,
                           tmp=tmp_path, demo=demo, video=video)


SPLIT = [kill(430), kill(150, "ak47"), kill(440, "ak47"), kill(170), kill(230, "ak47")]     # one round, two cuts
ONE = [kill(160), kill(175), kill(190), kill(230, "ak47")]
LONGER = ONE[:3] + [kill(205), kill(260, "ak47")]                   # the same cut with one more kill: 1.5 s longer


def rows_of(view, n=0):
    return [dict(c) for c in view["segments"][n]["captions"]]


def change(view, n, rows):
    return [{"key": view["segments"][n]["key"], "stamp": view["segments"][n]["stamp"], "captions": rows}]


# --- plain text, exact times ------------------------------------------------------------------------

@pytest.mark.parametrize("typed,kept", [
    ("  NiKo\t拿下 首杀\r\n", "NiKo 拿下 首杀"),
    ("a\u202eb\u200bc\ufeffd\x00e\x1bf", "abcdef"),
    ("e\u0301", "\u00e9"),
    ("{\\an8}\\N{\\fs200}100%", "{\\an8}\\N{\\fs200}100%"),
    ("-vf drawtext=text='x':fontfile=C\\:/a;[in]", "-vf drawtext=text='x':fontfile=C\\:/a;[in]"),
    ("ZywOo 1v3 — 100% ‘clutch’ ¥5,000 ★", "ZywOo 1v3 — 100% ‘clutch’ ¥5,000 ★"),
])
def test_caption_text_is_ordinary_text(typed, kept):
    assert reviewed.clean_text(typed) == kept


@pytest.mark.parametrize("value", ["x" * 301, "界" * 301, 7, None, ["a"], b"a", "y" * 5000])
def test_caption_text_has_a_type_and_a_length(value):
    with pytest.raises(ValueError):
        reviewed.clean_text(value)


def test_special_characters_cannot_become_subtitle_or_filter_commands(tmp_path):
    hostile = "{\\an8}{\\fs200}顶部\\N换行 [Events] ' ; : , % [in]"
    typed = reviewed.clean_text(hostile + "\nDialogue: 0,0:00:00.00,0:00:09.00,Lyric,,0,0,0,,injected\r\n{\\pos(0,0)}")
    folder = tmp_path / "it's a folder, with [marks]; 100%"
    folder.mkdir()
    caption = lyrics.ass_filter([lyrics.Line(0., 2., lyrics.Cue(0, typed))], folder, (1280, 720), spoken=True)
    assert "\n" not in caption and "顶部" not in caption and "injected" not in caption     # only a file is named
    body = (folder / "commentary.ass").read_text(encoding="utf-8")
    events = [line for line in body.splitlines() if line.startswith("Dialogue:")]
    assert len(events) == 1                                         # the typed "Dialogue:" is text, not a row
    said = events[0].split(",", 9)[9]
    blocks, _, shown = said.rpartition("}")                        # the writer's own two override blocks come first
    assert blocks.count("{") == 2 and "顶部" in shown and "injected" in shown and "pos(0,0)" in shown
    assert not set(shown) & set("{}\\") and "\\pos(0,0)" not in said and "\\an8" not in said


def test_times_must_be_ordered_inside_the_piece_and_long_enough():
    ok = [{"start": 0, "end": 1.2, "text": "a"}, {"start": 1.2, "end": 3, "text": "b"}]
    assert [(r["start"], r["end"]) for r in reviewed.clean_lines(ok, 3.)] == [(0., 1.2), (1.2, 3.)]
    for bad in ([{"start": 1, "end": 1.05, "text": "a"}], [{"start": 2, "end": 1, "text": "a"}],
                [{"start": -.1, "end": 1, "text": "a"}], [{"start": 0, "end": 3.2, "text": "a"}],
                [{"start": 0, "end": 2, "text": "a"}, {"start": 1.5, "end": 3, "text": "b"}],
                [{"start": 1, "end": 2, "text": "a"}, {"start": 0, "end": .5, "text": "b"}],
                [{"start": "0", "end": 1, "text": "a"}], [{"start": 0, "end": float("nan"), "text": "a"}],
                [{"start": True, "end": 1, "text": "a"}], [{"start": 0, "end": float("inf"), "text": "a"}],
                [{"start": 0, "end": 1}], [None], "rows", None):
        with pytest.raises(ValueError):
            reviewed.clean_lines(bad, 3.)
    assert reviewed.clean_lines([{"start": 0, "end": 1, "text": "  "}], 3.) == []
    assert len(reviewed.clean_lines([{"start": 0, "end": 1, "text": ""}], 3., empty_text=True)) == 1


def test_a_confirmed_set_is_read_back_exactly_or_not_at_all(tmp_path):
    seg = {"start": 100., "end": 112., "duration": 11.5, "steamid": "p", "round": 1, "last_round": 1,
           "captions": [{"start": .2, "end": .9, "text": "NiKo 首杀"}, {"start": 1.2, "end": 1.9, "text": ""}]}
    body, sha = reviewed.snapshot("zh", "file:abc", [seg], "request")
    file = tmp_path / f"{sha}.json"
    file.write_bytes(body.encode("utf-8"))
    frozen = reviewed.load(file, sha)
    assert frozen.segments[0].captions == ((.2, .9, "NiKo 首杀"),) and frozen.request == "request"
    assert frozen.sha256 == sha and reviewed.load(file).sha256 == sha
    assert reviewed.snapshot("zh", "file:abc", [seg], "request") == (body, sha)
    assert reviewed.snapshot("zh", "file:abc", [seg], "another")[1] != sha
    frozen.check("file:abc", "zh", [(100.02, 112.)])
    for source, language, planned in (("file:other", "zh", [(100., 112.)]), ("file:abc", "en", [(100., 112.)]),
                                      ("file:abc", "zh", [(100.2, 112.)]), ("file:abc", "zh", [(100., 112.), (1., 2.)]),
                                      ("file:abc", "zh", [(100., 111.)]), ("file:abc", "zh", [])):
        with pytest.raises(ValueError, match="do not match"):
            frozen.check(source, language, planned)
    # The first recorded frame came 2 frames late: every caption moves with the picture, none drifts.
    line, = frozen.lines(0, 100.033, 11.967, 11.4)
    assert (line.start, line.end, line.cue.original) == (pytest.approx(.167), pytest.approx(.867), "NiKo 首杀")
    # Speech that ends earlier in the recorded cut ends the caption with it.
    assert frozen.lines(0, 100., 12., .5)[0].end == .5 and frozen.lines(0, 100., 12., .2) == []
    assert frozen.spoken(0) and frozen.spoken(5)
    with pytest.raises(ValueError, match="do not match"):
        frozen.lines(0, 101., 11., 11.)
    with pytest.raises(ValueError, match="do not match"):
        frozen.lines(0, 100., 11., 11.)
    with pytest.raises(ValueError, match="do not match"):
        frozen.lines(1, 100., 12., 11.)
    file.write_bytes(body.replace("首杀", "首杀!").encode("utf-8"))
    with pytest.raises(ValueError, match="missing or damaged"):
        reviewed.load(file, sha)
    for broken in ("", "[]", "{}", "null", body.replace('"version":1', '"version":2'), body.replace("11.5", "-1"),
                   body.replace('"segments":[', '"segments":[7,'), body.replace('"request":"request"', '"request":5'),
                   body.replace('"segments":[', '"segments":[],"x":['), body.replace("0.9", "0.1")):
        with pytest.raises(ValueError, match="missing or damaged"):
            reviewed.parse(broken)
    with pytest.raises(ValueError, match="missing or damaged"):
        reviewed.load(tmp_path / "absent.json")
    with pytest.raises(ValueError, match="missing or damaged"):
        reviewed.load(tmp_path)


# --- recognised once, before recording --------------------------------------------------------------

def test_one_round_split_by_a_weapon_filter_is_proofread_as_two_pieces(studio):
    steps = []
    draft, request = studio.prepare(SPLIT, [studio.item()], steps=steps)
    view = review.view(draft)
    assert [s["status"] for s in view["segments"]] == ["ok", "ok"]
    assert [(s["round"], s["kills"], s["index"]) for s in view["segments"]] == [(1, 1, 0), (1, 1, 1)]
    assert view["segments"][0]["key"] != view["segments"][1]["key"]
    assert [c["text"] for c in rows_of(view)] == SAID
    assert all(c["ai"] == n and c["id"] == n + 1 for n, c in enumerate(rows_of(view)))
    assert view["language"] == "zh" and view["map"] == "de_test" and view["request"] == request
    assert not view["confirmed"] and view["demo"] == "cast.dem"
    # Nothing the page gets names a file, a tick or a broadcast clock.
    assert not {"voice", "start", "end", "source", "final", "duration"} & set(view["segments"][0])
    assert str(studio.tmp) not in json.dumps(view) and "cast.mp4" not in json.dumps(view)
    assert len(studio.heard) == 2 and len(Speaker.calls) == 2
    assert [s[0] for s in steps][:2] == ["read", "matched"] and steps[-1] == ("save", 2, 2)
    assert ("speech", 1, 2) in steps and ("speech", 2, 2) in steps and ("voice", 1, 2) in steps
    # The same selection again: no isolation, no recognition, the same draft.
    again, _ = studio.prepare(SPLIT, [studio.item()])
    assert len(studio.heard) == 2 and len(Speaker.calls) == 2 and again["revision"] == draft["revision"]


def test_consecutive_rounds_are_one_piece_with_round_marks_and_separate_rounds_are_two(studio):
    deaths = [kill(200), kill(630), kill(1470)]
    together, _ = studio.prepare(deaths, [studio.item(1, end_round=2)])
    one, = review.view(together)["segments"]
    assert (one["round"], one["last_round"]) == (1, 2) and [r[0] for r in one["rounds"]] == [1, 2]
    assert one["rounds"][0][1] == 0 and 0 < one["rounds"][1][1] < one["length"]
    apart, _ = studio.prepare(deaths, [studio.item(1), studio.item(4)])
    first, second = review.view(apart)["segments"]
    assert (first["round"], second["round"]) == (1, 4) and (first["item"], second["item"]) == (0, 1)
    assert together["scope"] == apart["scope"]          # one match, one broadcast, one language


def test_language_and_broadcast_never_share_captions(studio):
    zh, _ = studio.prepare(ONE, [studio.item()])
    view = review.view(zh)
    rows = rows_of(view)
    rows[0]["text"] = "中文草稿里改过的字"
    studio.store.update(zh["scope"], change(view, 0, rows))
    en, _ = studio.prepare(ONE, [studio.item()], language="en")
    assert zh["scope"] != en["scope"] and len(studio.heard) == 2 and studio.heard[1][1] == "en"
    assert [c["text"] for c in rows_of(review.view(en))] == SAID
    studio.video.write_bytes(b"another broadcast of another match")
    replaced, _ = studio.prepare(ONE, [studio.item()])
    assert replaced["scope"] not in (zh["scope"], en["scope"]) and len(studio.heard) == 3
    assert [c["text"] for c in rows_of(review.view(replaced))] == SAID
    assert all(c["ai"] is not None for s in replaced["segments"].values() for c in s["captions"])
    # The corrected draft of the first broadcast is still there, untouched.
    assert rows_of(review.view(studio.store.require(zh["scope"])))[0]["text"] == "中文草稿里改过的字"
    with pytest.raises(ValueError):
        studio.prepare(ONE, [studio.item()], language="off")
    with pytest.raises(ValueError):
        studio.prepare(ONE, [studio.item()], language="fr")


def test_another_player_of_the_same_match_never_inherits_corrections(studio):
    mine, _ = studio.prepare(ONE, [studio.item()])
    view = review.view(mine)
    rows = rows_of(view)
    rows[0]["text"] = "只属于 p 的修改"
    studio.store.update(mine["scope"], change(view, 0, rows))
    studio.stage([Death(tick, "p", "b", "awp") for tick in (160, 175, 190)])     # the same seconds, seen by b
    other = reel.ReelItem(str(studio.demo), "b", 1, weapons=("awp",))
    request = review.request_digest([{"demo": other.demo, "steamid": "b", "round": 1}], "cast.mp4", "zh")
    draft = review.build(studio.cfg, [other], "cast.mp4", "zh", request, studio.store, log=lambda _: None,
                         step=lambda *a: None, cancelled=lambda: False)
    segment, = review.view(draft)["segments"]
    assert segment["steamid"] == "b" and [c["text"] for c in segment["captions"]] == SAID
    assert all(c["ai"] is not None for c in segment["captions"])


def test_edits_are_kept_across_a_restart_and_a_stale_edit_is_refused(studio):
    draft, request = studio.prepare(SPLIT, [studio.item()])
    view = review.view(draft)
    rows = rows_of(view)
    rows[0]["text"] = "NiKo 在香蕉道拿下首杀"
    rows[1].update(start=1.1, end=2.05)
    studio.store.update(draft["scope"], change(view, 0, rows))
    fresh = review.Store(studio.store.root)             # the app was closed and opened again
    kept = review.view(fresh.require(draft["scope"]))
    assert rows_of(kept)[0]["text"] == "NiKo 在香蕉道拿下首杀" and rows_of(kept)[1]["start"] == 1.1
    assert rows_of(kept)[0]["ai"] == 0                   # still linked to what the AI wrote, so it can be restored
    assert kept["segments"][0]["original"][0]["text"] == SAID[0]
    assert rows_of(kept, 1) == rows_of(view, 1)          # the other piece is untouched
    assert fresh.find(str(studio.demo), "cast.mp4", "zh")["edited"] == 1
    assert fresh.find(str(studio.demo), "cast.mp4", "en") is None
    assert fresh.find(str(studio.demo), "other.mp4", "zh") is None
    assert fresh.find(str(studio.tmp / "other.dem"), "cast.mp4", "zh") is None
    # Preparing the same selection again keeps every correction and recognises nothing.
    again, _ = studio.prepare(SPLIT, [studio.item()])
    assert rows_of(review.view(again))[0]["text"] == "NiKo 在香蕉道拿下首杀" and len(studio.heard) == 2
    assert review.view(again)["segments"][0]["stamp"] == view["segments"][0]["stamp"]
    # Recognising one piece again replaces it on request only, and edits made on the old text are refused.
    redone, _ = studio.prepare(SPLIT, [studio.item()], redo=frozenset({view["segments"][0]["key"]}))
    after = review.view(redone)
    assert rows_of(after)[0]["text"] == SAID[0] and len(studio.heard) == 3
    assert after["segments"][0]["stamp"] == view["segments"][0]["stamp"] + 1
    assert after["segments"][1]["stamp"] == view["segments"][1]["stamp"]
    with pytest.raises(review.Stale):
        studio.store.update(draft["scope"], change(view, 0, rows))
    assert rows_of(review.view(studio.store.require(draft["scope"])))[0]["text"] == SAID[0]


def test_an_edit_is_checked_as_a_whole_and_never_half_saved(studio):
    draft, _ = studio.prepare(SPLIT, [studio.item()])
    view = review.view(draft)
    rows = rows_of(view)
    limit = view["segments"][0]["limit"]
    good = change(view, 1, [dict(rows_of(view, 1)[0], text="第二段的好修改")])
    for bad in (rows + [dict(rows[0])],                                             # the same id twice
                [dict(rows[0], ai=5)], [dict(rows[0], ai=0), dict(rows[1], ai=0)],   # links to no or one AI line
                [dict(rows[0], end=limit + 1)], [dict(rows[0], start=.5, end=.55)],
                [dict(rows[1]), dict(rows[0])], [dict(rows[0], id="1")], [dict(rows[0], text="x" * 301)],
                [dict(rows[0], id=0)], [dict(rows[0], ai=True)], [dict(rows[0], text=None)], "rows", None):
        with pytest.raises(ValueError):
            # A good change to one piece beside a bad one to another: neither is saved.
            studio.store.update(draft["scope"], good + change(view, 0, bad))
    for name, changes in ((draft["scope"], []), (draft["scope"], "x"), ("f" * 40, change(view, 0, rows)),
                          ("../" + "f" * 37, change(view, 0, rows)), (None, change(view, 0, rows)),
                          (draft["scope"], [{"key": "nope", "stamp": 1, "captions": rows}]),
                          (draft["scope"], [dict(change(view, 0, rows)[0], stamp=99)])):
        with pytest.raises(ValueError):
            studio.store.update(name, changes)
    unchanged = review.view(studio.store.require(draft["scope"]))
    assert rows_of(unchanged) == rows and rows_of(unchanged, 1) == rows_of(view, 1)
    assert unchanged["revision"] == view["revision"]
    # Delete, add, split and merge are all the same thing to the store: a new list of rows.
    edited = [dict(rows[0], end=.5), {"id": 9, "start": .5, "end": .9, "text": "拆出来的后半句", "ai": None},
              {"id": 10, "start": 2.2, "end": 2.9, "text": "", "ai": None}]
    saved = review.view(studio.store.update(draft["scope"], change(view, 0, edited)))
    assert [c["id"] for c in rows_of(saved)] == [1, 9, 10] and saved["segments"][0]["next"] == 11
    assert saved["revision"] == view["revision"] + 1


def test_a_slightly_longer_selection_keeps_the_corrections_made_in_the_shorter_one(studio):
    short, _ = studio.prepare(ONE, [studio.item()])
    view = review.view(short)
    rows = rows_of(view)
    rows[0]["text"] = "人工改过的第一句"
    studio.store.update(short["scope"], change(view, 0, rows))
    longer, _ = studio.prepare(LONGER, [studio.item()])
    wide, = review.view(longer)["segments"]
    assert wide["key"] != view["segments"][0]["key"] and wide["limit"] > view["segments"][0]["limit"]
    assert [c["text"] for c in wide["captions"]] == ["人工改过的第一句"] + SAID[1:]
    # The corrected line still knows which AI line it replaced; the untouched ones are not marked as changed.
    assert [c["ai"] for c in wide["captions"]] == [0, 1, 2]
    assert wide["original"][0]["text"] == SAID[0] and len(studio.heard) == 2
    # Back to the short one: its own corrected piece returns from the archive, without recognising.
    back, _ = studio.prepare(ONE, [studio.item()])
    assert rows_of(review.view(back))[0]["text"] == "人工改过的第一句"
    assert len(back["archive"]) == 1 and len(studio.heard) == 2


def test_a_silent_piece_is_named_and_does_not_fail_the_others(studio, monkeypatch):
    speak, quiet = Speaker.extract, []

    def extract(self, src, at, duration, out):
        if not quiet:
            quiet.append(at)
            raise ValueError("未提取到解说人声。 No audible commentary was isolated.")
        speak(self, src, at, duration, out)

    monkeypatch.setattr(Speaker, "extract", extract)
    draft, request = studio.prepare(SPLIT, [studio.item()])
    view = review.view(draft)
    assert [s["status"] for s in view["segments"]] == ["silent", "ok"]
    assert not view["segments"][0]["captions"] and not view["segments"][0]["audio"] and view["segments"][1]["audio"]
    confirmed = studio.store.confirm(draft["scope"], request)
    assert confirmed["segments"] == 2 and confirmed["captions"] == 3
    frozen = reviewed.load(studio.store.confirmed(confirmed["sha256"]), confirmed["sha256"])
    assert not frozen.spoken(0) and frozen.spoken(1)


def test_recognition_that_fails_for_one_piece_can_be_retried_alone(studio, monkeypatch):
    attempts = []

    def flaky(path, language, prompt, stop=None):
        attempts.append(path)
        if len(attempts) == 1:
            raise RuntimeError("本地解说字幕识别失败。请重试或关闭解说字幕。 Could not transcribe commentary.")
        return [{"offsets": {"from": 100, "to": 900}, "text": "第二次识别成功"}]

    monkeypatch.setattr(review.lyric_asr, "transcribe_voice", flaky)
    draft, request = studio.prepare(SPLIT, [studio.item()])
    view = review.view(draft)
    assert [s["status"] for s in view["segments"]] == ["failed", "ok"]
    assert "Could not transcribe" in view["segments"][0]["error"] and not view["segments"][0]["captions"]
    again, _ = studio.prepare(SPLIT, [studio.item()])           # failed pieces are tried again, good ones are not
    after = review.view(again)
    assert [s["status"] for s in after["segments"]] == ["ok", "ok"] and len(attempts) == 3
    assert after["segments"][0]["error"] == "" and after["segments"][0]["stamp"] > view["segments"][0]["stamp"]


def test_a_failure_never_shows_a_path_or_a_raw_system_error(studio, monkeypatch):
    def broken(path, language, prompt, stop=None):
        raise OSError(f"[WinError 5] Access is denied: '{path}'")

    monkeypatch.setattr(review.lyric_asr, "transcribe_voice", broken)
    draft, _ = studio.prepare(ONE, [studio.item()])
    segment, = review.view(draft)["segments"]
    assert segment["status"] == "failed" and segment["error"]
    assert "WinError" not in segment["error"] and str(studio.tmp) not in segment["error"]
    assert "。" in segment["error"]                     # Chinese first, then English, as every message of the app


def test_captions_typed_by_hand_into_a_failed_piece_are_never_replaced_unasked(studio, monkeypatch):
    mood = ["fail"]

    def moody(path, language, prompt, stop=None):
        studio.heard.append(mood[0])
        if mood[0] == "fail":
            raise RuntimeError("本地解说字幕识别失败。请重试或关闭解说字幕。 Could not transcribe commentary.")
        return hear(path, language, prompt)

    monkeypatch.setattr(review.lyric_asr, "transcribe_voice", moody)
    draft, request = studio.prepare(ONE, [studio.item()])
    view = review.view(draft)
    segment, = view["segments"]
    assert segment["status"] == "failed" and segment["audio"]          # it can still be listened to
    typed = [{"id": 1, "start": .3, "end": 1.4, "text": "自己听写的一句", "ai": None}]
    studio.store.update(draft["scope"], change(view, 0, typed))
    mood[0] = "work"
    again, _ = studio.prepare(ONE, [studio.item()])                    # opening the review again retries nothing
    assert [c["text"] for c in rows_of(review.view(again))] == ["自己听写的一句"] and studio.heard == ["fail"]
    assert studio.store.confirm(draft["scope"], request)["captions"] == 1
    # Asked for, the piece is recognised again. If that fails, what was there stays and the reason is shown.
    mood[0] = "fail"
    kept, _ = studio.prepare(ONE, [studio.item()], redo=frozenset({segment["key"]}))
    after, = review.view(kept)["segments"]
    assert [c["text"] for c in after["captions"]] == ["自己听写的一句"] and "Could not transcribe" in after["error"]
    assert after["stamp"] == review.view(again)["segments"][0]["stamp"]
    mood[0] = "work"
    redone, _ = studio.prepare(ONE, [studio.item()], redo=frozenset({segment["key"]}))
    final, = review.view(redone)["segments"]
    assert final["status"] == "ok" and [c["text"] for c in final["captions"]] == SAID and final["error"] == ""


def test_what_is_typed_while_a_selection_is_prepared_is_not_undone(studio, monkeypatch):
    calls = []

    def first_fails(path, language, prompt, stop=None):
        calls.append(path)
        if len(calls) == 1:
            raise RuntimeError("本地解说字幕识别失败。请重试或关闭解说字幕。 Could not transcribe commentary.")
        if len(calls) == 3:
            # The retry of the failed piece is running. Meanwhile the user types into both pieces.
            view = review.view(studio.store.require(scope[0]))
            studio.store.update(scope[0], change(view, 0, [{"id": 1, "start": 0, "end": 1, "text": "等不及，自己写", "ai": None}])
                                + change(view, 1, [dict(rows_of(view, 1)[0], text="第二段也改了")]))
        return hear(path, language, prompt)

    monkeypatch.setattr(review.lyric_asr, "transcribe_voice", first_fails)
    scope = [studio.prepare(SPLIT, [studio.item()])[0]["scope"]]
    done, _ = studio.prepare(SPLIT, [studio.item()])
    view = review.view(done)
    assert len(calls) == 3
    assert [c["text"] for c in rows_of(view)] == ["等不及，自己写"] and rows_of(view, 1)[0]["text"] == "第二段也改了"
    assert view["segments"][0]["audio"]


def test_a_piece_without_a_voice_cannot_carry_captions(studio, monkeypatch):
    def nobody(self, src, at, duration, out):
        raise ValueError("未提取到解说人声。 No audible commentary was isolated.")

    monkeypatch.setattr(Speaker, "extract", nobody)
    draft, request = studio.prepare(ONE, [studio.item()])
    view = review.view(draft)
    assert view["segments"][0]["status"] == "silent"
    with pytest.raises(ValueError, match="no commentary voice"):
        studio.store.update(draft["scope"], change(view, 0, [{"id": 1, "start": 0, "end": 1, "text": "x", "ai": None}]))
    studio.store.update(draft["scope"], change(view, 0, []))
    with pytest.raises(ValueError, match="no captions"):
        studio.store.confirm(draft["scope"], request)


def test_a_draft_that_cannot_be_opened_right_now_is_left_alone(studio, monkeypatch):
    draft, _ = studio.prepare(ONE, [studio.item()])
    view = review.view(draft)
    studio.store.update(draft["scope"], change(view, 0, [dict(rows_of(view)[0], text="锁住之前的修改")]))
    file = studio.store.root / "drafts" / f"{draft['scope']}.json"
    body = file.read_bytes()
    read = Path.read_text

    def locked(self, *args, **kwargs):
        if self == file:
            raise PermissionError(13, "The file is in use")
        return read(self, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_text", locked)
        with pytest.raises(RuntimeError, match="could not be read"):
            studio.store.load(draft["scope"])
        with pytest.raises(RuntimeError, match="could not be read"):
            studio.prepare(ONE, [studio.item()])
        assert studio.store.find(str(studio.demo), "cast.mp4", "zh") is None
    assert file.read_bytes() == body and list(file.parent.iterdir()) == [file]
    assert rows_of(review.view(studio.store.require(draft["scope"])))[0]["text"] == "锁住之前的修改"


def test_old_cuts_are_cleared_but_never_those_of_the_selection_being_proofread(studio):
    studio.prepare(SPLIT, [studio.item()])
    folder = next(studio.tmp.rglob("voices-v1"))
    mine = sorted(folder.glob("*.wav"))
    assert len(mine) == 2
    stray = folder / ("0" * 40 + ".wav")
    shutil.copyfile(mine[0], stray)
    shutil.copyfile(mine[0].with_suffix(".json"), stray.with_suffix(".json"))
    old = STAMP - 60 * 86400
    for file in (*mine, stray):
        os.utime(file, (old, old))
    again, _ = studio.prepare(SPLIT, [studio.item()])
    assert all(f.is_file() and f.with_suffix(".json").is_file() for f in mine)
    assert not stray.exists() and not stray.with_suffix(".json").exists()
    assert len(studio.heard) == 2 and len(Speaker.calls) == 2          # nothing isolated or recognised again
    assert all(s["audio"] for s in review.view(again)["segments"])
    assert all(review.voice_file(folder.parent.parent, s) in mine for s in again["segments"].values())


def test_cancelling_keeps_no_draft(studio):
    asked = []

    def stop():
        asked.append(1)
        return len(asked) > 2

    with pytest.raises(review.Cancelled):
        studio.prepare(SPLIT, [studio.item()], stop=stop)
    assert not list(studio.store.root.rglob("*.json"))
    # What was isolated before the stop is reused by the next try.
    isolated = len(Speaker.calls)
    draft, _ = studio.prepare(SPLIT, [studio.item()])
    assert len(Speaker.calls) == max(isolated, 2) and len(draft["order"]) == 2


def test_a_damaged_draft_is_set_aside_not_overwritten(studio):
    draft, _ = studio.prepare(ONE, [studio.item()])
    file = studio.store.root / "drafts" / f"{draft['scope']}.json"
    file.write_text("{ not json", encoding="utf-8")
    assert studio.store.load(draft["scope"]) is None
    kept, = file.parent.iterdir()                               # set aside under another name
    assert kept != file and kept.read_text(encoding="utf-8") == "{ not json"
    with pytest.raises(ValueError, match="draft is gone"):
        studio.store.require(draft["scope"])


def test_drafts_nobody_corrected_are_forgotten_and_corrected_ones_never(studio):
    plain, _ = studio.prepare(ONE, [studio.item()])
    edited, _ = studio.prepare(ONE, [studio.item()], language="en")
    view = review.view(edited)
    studio.store.update(edited["scope"], change(view, 0, [dict(rows_of(view)[0], text="NiKo opens")]))
    old = STAMP
    for scope in (plain["scope"], edited["scope"]):
        os.utime(studio.store.root / "drafts" / f"{scope}.json", (old, old))
    studio.store.prune()
    assert studio.store.load(plain["scope"]) is None and studio.store.load(edited["scope"]) is not None


# --- confirmed captions in the final cut ------------------------------------------------------------

def confirm_edit(studio, deaths, items, edit):
    draft, request = studio.prepare(deaths, items)
    view = review.view(draft)
    for n in range(len(view["segments"])):
        rows = rows_of(view, n)
        edit(n, rows)
        studio.store.update(draft["scope"], change(view, n, rows))
    done = studio.store.confirm(draft["scope"], request)
    return reviewed.load(studio.store.confirmed(done["sha256"]), done["sha256"]), done


def test_confirming_freezes_a_copy_that_later_edits_cannot_change(studio):
    def first(n, rows):
        rows[0]["text"] = f"第 {n + 1} 段：NiKo 首杀"

    frozen, done = confirm_edit(studio, SPLIT, [studio.item()], first)
    assert done["captions"] == 6 and done["segments"] == 2
    draft = studio.store.require(next((studio.store.root / "drafts").glob("*.json")).stem)
    view = review.view(draft)
    assert view["confirmed"]
    rows = rows_of(view)
    rows[0]["text"] = "之后又改了一次"
    studio.store.update(draft["scope"], change(view, 0, rows))
    assert not review.view(studio.store.require(draft["scope"]))["confirmed"]
    again = reviewed.load(studio.store.confirmed(done["sha256"]), done["sha256"])
    assert again.segments[0].captions[0][2] == "第 1 段：NiKo 首杀" == frozen.segments[0].captions[0][2]
    second = studio.store.confirm(draft["scope"], draft["request"])
    assert second["sha256"] != done["sha256"] and studio.store.confirmed(done["sha256"]).is_file()
    assert studio.store.confirm(draft["scope"], draft["request"])["sha256"] == second["sha256"]
    for wrong in ("0" * 64, "", None, 5):
        with pytest.raises(ValueError, match="do not match"):
            studio.store.confirm(draft["scope"], wrong)
    # Unused sets go once they are old enough; a set a task still names always stays, and so does the draft.
    studio.store.sweep({second["sha256"]})
    assert studio.store.confirmed(done["sha256"]).is_file()         # may still be on its way to the queue
    studio.store.sweep({second["sha256"]}, older=0)
    assert not studio.store.confirmed(done["sha256"]).exists() and studio.store.confirmed(second["sha256"]).is_file()
    assert studio.store.require(draft["scope"])


def test_a_selection_without_any_caption_cannot_be_confirmed(studio):
    draft, request = studio.prepare(ONE, [studio.item()])
    view = review.view(draft)
    studio.store.update(draft["scope"], change(view, 0, [dict(rows_of(view)[0], text="")]))
    with pytest.raises(ValueError, match="no captions"):
        studio.store.confirm(draft["scope"], request)
    assert not list((studio.store.root / "confirmed").glob("*.json"))


def recorded(monkeypatch, late=0.):
    """A take of the planned segment, as CS2 would have recorded it; ``late`` ticks after the planned start."""
    def capture(cfg, job, placeholder):
        seg, = pipeline.load_plan(job).segments
        (job / "recorded.json").write_text(json.dumps({hlae.clip_id(seg): seg.start_tick + late}))
        return [job / "take.mp4"]
    monkeypatch.setattr(pipeline, "make_recording", capture)
    monkeypatch.setattr(service.ranges, "probe", lambda *a: SimpleNamespace(duration=200, fps=30, frames=6000))


@pytest.mark.parametrize("late", [0., .5])
def test_the_final_cut_draws_the_confirmed_text_and_never_asks_the_recogniser(studio, monkeypatch, late):
    def edit(n, rows):
        rows[0]["text"] = "NiKo 在香蕉道拿下首杀" if n == 0 else "kyousuke 的 AWP {\\an8}"
        rows[1].update(start=1.05, end=2.1)
        del rows[2]

    items = [studio.item()]
    frozen, _ = confirm_edit(studio, SPLIT, items, edit)
    heard, isolated = len(studio.heard), len(Speaker.calls)
    monkeypatch.setattr(review.lyric_asr, "transcribe_voice", lambda *a, **kw: pytest.fail("recognised again"))
    monkeypatch.setattr(service.captions, "ensure_ready", lambda log: pytest.fail("the recogniser is not needed"))
    recorded(monkeypatch, late)
    alignment = service.prepare_reel(studio.cfg, items, "cast.mp4", print, subtitles="zh", reviewed=frozen)
    alignment.reviewed.check(alignment.source_key, "zh",
                             [(audio.start, audio.end) for *_, audio, _ in alignment.planned_cuts(items)])
    order, timed, sounds = service.ranges.record_order(studio.cfg, items, alignment, placeholder=True)
    drawn = []
    monkeypatch.setattr(service.lyrics, "ass_filter",
                        lambda lines, *a, **kw: drawn.append([(x.start, x.end, x.cue.original) for x in lines]) or "f")
    for name in ("cut0", "cut1", "x", "y", "z"):
        (studio.tmp / name).mkdir()
    for n, (_, a, b, _) in enumerate(order):
        track = alignment.for_cut(*timed[n], b - a, studio.tmp / f"cut{n}", (160, 90), broadcast=sounds[n], piece=n)
        assert track.subtitle_filter == "f"
    assert [[text for _, _, text in piece] for piece in drawn] == [
        ["NiKo 在香蕉道拿下首杀", "kyousuke 补枪成功"], ["kyousuke 的 AWP {\\an8}", "kyousuke 补枪成功"]]
    for n in (0, 1):
        # A caption stays on the words it was set to, wherever the recorded cut really begins.
        shift = frozen.segments[n].start - sounds[n].start
        assert drawn[n][1][0] == pytest.approx(1.05 + shift) and drawn[n][1][1] == pytest.approx(2.1 + shift)
    assert len(studio.heard) == heard
    if not late:
        assert len(Speaker.calls) == isolated       # the very samples that were proofread are mixed in
    # A piece that is not the proofread one stops before anything is drawn.
    cut = (*timed[0], order[0][2] - order[0][1])
    with pytest.raises(ValueError, match="do not match"):
        alignment.for_cut(*cut, studio.tmp / "x", (160, 90), broadcast=sounds[0], piece=1)
    with pytest.raises(ValueError, match="do not match"):
        alignment.for_cut(*cut, studio.tmp / "y", (160, 90), broadcast=sounds[0])
    with pytest.raises(ValueError, match="do not match"):
        alignment.for_cut(*cut, studio.tmp / "z", (160, 90), broadcast=sounds[0], piece=7)


def test_an_outro_into_the_next_round_is_proofread_and_drawn_with_its_own_piece(studio, monkeypatch):
    deaths = [kill(160), kill(175), kill(190), kill(630)]
    items = [studio.item(keep_outro=True, outro_seconds=1.75), studio.item(2)]
    draft, request = studio.prepare(deaths, items)
    view = review.view(draft)
    first, second = view["segments"]
    # The first piece runs 1.75 s into round 2 and says where that round begins; the second is round 2 itself.
    assert first["rounds"] == [[1, 0.], [2, 40.]] and first["limit"] == 41.75
    assert (second["round"], second["rounds"]) == (2, [[2, 0.]]) and first["key"] != second["key"]
    closing = {"id": 9, "start": 40.2, "end": 41.7, "text": "下一回合开始前的收尾解说", "ai": None}
    with pytest.raises(ValueError, match="outside"):
        studio.store.update(draft["scope"], change(view, 0, rows_of(view) + [dict(closing, end=41.8)]))
    studio.store.update(draft["scope"], change(view, 0, rows_of(view) + [closing]))
    done = studio.store.confirm(draft["scope"], request)
    frozen = reviewed.load(studio.store.confirmed(done["sha256"]), done["sha256"])
    monkeypatch.setattr(review.lyric_asr, "transcribe_voice", lambda *a, **kw: pytest.fail("recognised again"))
    recorded(monkeypatch)
    alignment = service.prepare_reel(studio.cfg, items, "cast.mp4", print, subtitles="zh", reviewed=frozen)
    alignment.reviewed.check(alignment.source_key, "zh",
                             [(audio.start, audio.end) for *_, audio, _ in alignment.planned_cuts(items)])
    order, timed, sounds = service.ranges.record_order(studio.cfg, items, alignment, placeholder=True)
    drawn = []
    monkeypatch.setattr(service.lyrics, "ass_filter",
                        lambda lines, *a, **kw: drawn.append([(x.start, x.end, x.cue.original) for x in lines]) or "f")
    for n, (_, a, b, _) in enumerate(order):
        (studio.tmp / f"cut{n}").mkdir()
        alignment.for_cut(*timed[n], b - a, studio.tmp / f"cut{n}", (160, 90), broadcast=sounds[n], piece=n)
    # The closing words are drawn at the end of the first piece and never open the second.
    assert [text for _, _, text in drawn[0]] == SAID + ["下一回合开始前的收尾解说"]
    shift = frozen.segments[0].start - sounds[0].start
    assert drawn[0][3][0] == pytest.approx(40.2 + shift) and drawn[0][3][1] == pytest.approx(41.7 + shift)
    assert [text for _, _, text in drawn[1]] == SAID
    # Without the outro the selection is another one: these captions are refused, not cut short.
    plain = service.prepare_reel(studio.cfg, [studio.item(), studio.item(2)], "cast.mp4", print, subtitles="zh",
                                 reviewed=frozen)
    with pytest.raises(ValueError, match="do not match"):
        plain.reviewed.check(plain.source_key, "zh", [(audio.start, audio.end) for *_, audio, _
                                                      in plain.planned_cuts([studio.item(), studio.item(2)])])


def test_with_subtitles_off_the_voice_is_mixed_and_nothing_is_recognised_or_drawn(studio, monkeypatch):
    items = [studio.item()]
    studio.stage(ONE)
    monkeypatch.setattr(service.captions, "ensure_ready", lambda log: pytest.fail("no recogniser with subtitles off"))
    monkeypatch.setattr(service.lyrics, "ass_filter", lambda *a, **kw: pytest.fail("no captions with subtitles off"))
    recorded(monkeypatch)
    alignment = service.prepare_reel(studio.cfg, items, "cast.mp4", print, subtitles="off")
    order, timed, sounds = service.ranges.record_order(studio.cfg, items, alignment, placeholder=True)
    (_, a, b, _), = order
    (studio.tmp / "cut").mkdir()
    track = alignment.for_cut(*timed[0], b - a, studio.tmp / "cut", (160, 90), broadcast=sounds[0], piece=0)
    assert track.subtitle_filter == "" and track.audio.is_file() and not studio.heard


def test_without_a_review_the_final_cut_recognises_as_before(studio, monkeypatch):
    items = [studio.item()]
    studio.stage(ONE)
    asked = []
    monkeypatch.setattr(service.captions, "ensure_ready", lambda log: asked.append("ready"))
    monkeypatch.setattr(service.captions, "recognize",
                        lambda voice, duration, lang, players, log: asked.append(lang) or [])
    monkeypatch.setattr(service.lyrics, "ass_filter", lambda lines, *a, **kw: "auto")
    recorded(monkeypatch)
    alignment = service.prepare_reel(studio.cfg, items, "cast.mp4", print, subtitles="zh")
    assert alignment.reviewed is None
    order, timed, sounds = service.ranges.record_order(studio.cfg, items, alignment, placeholder=True)
    (_, a, b, _), = order
    (studio.tmp / "cut").mkdir()
    assert alignment.for_cut(*timed[0], b - a, studio.tmp / "cut", (160, 90), broadcast=sounds[0]).subtitle_filter == "auto"
    assert asked == ["ready", "zh"]


def test_a_reel_refuses_captions_confirmed_for_another_selection_before_recording(studio, monkeypatch):
    frozen, _ = confirm_edit(studio, SPLIT, [studio.item()], lambda n, rows: None)
    monkeypatch.setattr(pipeline, "make_recording", lambda *a: pytest.fail("recorded with the wrong captions"))
    studio.stage(ONE)
    for language in ("zh", "en"):
        with pytest.raises(ValueError, match="do not match"):
            reel.run(studio.cfg, "Wrong", [studio.item()], commentary="cast.mp4", commentary_subtitles=language,
                     commentary_captions=frozen)
    studio.stage(SPLIT)
    studio.video.write_bytes(b"the same rounds of another broadcast")
    with pytest.raises(ValueError, match="do not match"):
        reel.run(studio.cfg, "Other video", [studio.item()], commentary="cast.mp4", commentary_subtitles="zh",
                 commentary_captions=frozen)
    with pytest.raises(ValueError):
        reel.run(studio.cfg, "No commentary", [studio.item()], commentary_captions=frozen)


def test_the_recording_child_reads_the_confirmed_file_named_in_its_spec(studio, monkeypatch, tmp_path):
    frozen, done = confirm_edit(studio, ONE, [studio.item()], lambda n, rows: rows[0].update(text="改过的字幕"))
    file = studio.store.confirmed(done["sha256"])
    spec = tmp_path / "reel.json"
    used = []
    monkeypatch.setattr(reel, "run", lambda cfg, title, items, **kw: used.append(kw))
    args = SimpleNamespace(spec=spec, title=None, placeholder=False, trial=False)
    body = {"title": "T", "items": [{"demo": str(studio.demo), "steamid": "p", "round": 1, "weapons": ["awp"]}],
            "commentary": "cast.mp4", "commentary_subtitles": "zh",
            "commentary_captions": {"path": str(file), "sha256": done["sha256"]}}
    spec.write_text(json.dumps(body), encoding="utf-8")
    cli._cmd_reel(args, studio.cfg)
    assert used[0]["commentary_captions"].segments[0].captions[0][2] == "改过的字幕"
    assert used[0]["commentary_captions"].sha256 == done["sha256"] and used[0]["commentary_subtitles"] == "zh"
    spec.write_text(json.dumps({k: v for k, v in body.items() if k != "commentary_captions"}), encoding="utf-8")
    cli._cmd_reel(args, studio.cfg)
    assert "commentary_captions" not in used[1]          # without a review the automatic flow is unchanged
    for broken in ({"path": str(file), "sha256": "0" * 64}, {"path": str(tmp_path / "gone.json"), "sha256": done["sha256"]},
                   {"path": str(file)}, "captions.json", {"path": 5, "sha256": done["sha256"]}, [], 0, False,
                   {"path": str(file), "sha256": done["sha256"][:40]}):
        spec.write_text(json.dumps({**body, "commentary_captions": broken}), encoding="utf-8")
        with pytest.raises(ValueError, match="missing or damaged"):
            cli._cmd_reel(args, studio.cfg)
    for wrong in ({"commentary_subtitles": "off"}, {"commentary": ""}):
        spec.write_text(json.dumps({**body, **wrong}), encoding="utf-8")
        with pytest.raises(ValueError):
            cli._cmd_reel(args, studio.cfg)
    file.write_bytes(file.read_bytes().replace("改过的字幕".encode(), "被别人改掉".encode()))
    spec.write_text(json.dumps(body), encoding="utf-8")
    with pytest.raises(ValueError, match="missing or damaged"):
        cli._cmd_reel(args, studio.cfg)
    assert len(used) == 2


# --- listening and looking ----------------------------------------------------------------------------

def test_every_piece_has_its_own_isolated_audio_and_a_waveform(studio):
    draft, _ = studio.prepare(SPLIT, [studio.item()])
    work = pipeline.work_root(studio.cfg)
    files = [review.voice_file(work, draft["segments"][key]) for key in draft["order"]]
    assert all(files) and files[0] != files[1]
    for file, key in zip(files, draft["order"]):
        with wave.open(str(file)) as stream:
            seconds = stream.getnframes() / stream.getframerate()
        # Caption times are seconds into this very file, so playing a caption seeks straight to it.
        segment = draft["segments"][key]
        assert seconds >= segment["duration"] - .01 and segment["captions"][-1]["end"] <= segment["duration"]
        assert segment["duration"] <= segment["final"] + .001
        peaks = review.peaks(file)
        assert len(peaks) == pytest.approx(seconds * 50, abs=1) and max(peaks) <= 100 and min(peaks) >= 0
        assert max(peaks) > 30
    # After the work files were cleared the captions stay, and the audio is isolated again on request.
    shutil.rmtree(work)
    assert review.voice_file(work, draft["segments"][draft["order"][0]]) is None
    again, _ = studio.prepare(SPLIT, [studio.item()])
    first = again["segments"][again["order"][0]]
    assert len(studio.heard) == 2 and review.voice_file(work, first)
    assert voices.find(work / "commentary" / "voices-v1", first["voice"])
    assert review.voice_file(work, {"voice": "../../secret"}) is None and review.voice_file(work, {}) is None


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs FFmpeg")
def test_the_preview_is_drawn_by_the_same_writer_and_filter_as_the_video(tmp_path):
    def band(image):
        raw = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-f", "png_pipe", "-i", "-",
                                       "-f", "rawvideo", "-pix_fmt", "gray", "-"], input=image)
        picture = np.frombuffer(raw, np.uint8).reshape(360, 640)
        return int(picture[250:330].max()), int(picture[:200].max())

    image, scale = review.render_preview("NiKo 拿下 {\\an8} 首杀", {"size": 60}, "ffmpeg", tmp_path / "a", size=(640, 360))
    assert image.startswith(b"\x89PNG") and scale == 100
    low, top = band(image)
    assert low > 200 and top < 80            # white text at the bottom; the typed {\an8} did not move it up
    empty, _ = review.render_preview("", None, "ffmpeg", tmp_path / "b", size=(640, 360))
    assert band(empty)[0] < 80
    _, narrow = review.render_preview("很长的一句解说" * 12, {"size": 80}, "ffmpeg", tmp_path / "c", size=(640, 360))
    assert narrow < 100
    for style in ({"font": "Arial,1"}, {"color": "red"}, {"size": 999}, "big"):
        with pytest.raises(ValueError):
            review.render_preview("x", style, "ffmpeg", tmp_path / "d")
    with pytest.raises(ValueError):
        review.render_preview("x" * 301, None, "ffmpeg", tmp_path / "e")


# --- limits, carried work and what a failure may cost ------------------------------------------------

NAME = "a" * 40
META = {"demo": {"path": "c:/cast.dem", "size": 1, "mtime": 1, "name": "cast.dem"}, "source": "file:x",
        "label": "cast.mp4", "language": "zh", "map": "", "request": "r"}


def cut(start, end):
    """One piece of a selection, as the plan names it."""
    return review.Piece(0, 0, "p", "NiKo", 1, 1, start, end, None, None, None, ((1, 0.),))


def lay(store, piece, limit, rows, status="ok"):
    """Put a freshly recognised piece into the draft, as the end of a preparation does."""
    return store.merge(NAME, META, [piece], {piece.key: review._fresh_segment(piece, "b" * 40, limit, limit, status, rows)})


@pytest.mark.parametrize("shift", [.008, -.004])
@pytest.mark.parametrize("limit,edge", [(9.716, 9.71), (12.346, 12.34), (9.999999, 9.99), (3., 3.), (4.1, 4.1)])
def test_a_caption_may_reach_the_last_whole_hundredth_of_its_piece_and_no_further(tmp_path, limit, edge, shift):
    store = review.Store(tmp_path / "captions")
    first = cut(100., 100. + limit)
    said = [{"start": .2, "end": .9, "text": "第一句"}, {"start": round(edge - 1., 2), "end": edge, "text": "最后一句"}]
    draft = lay(store, first, limit, said)
    view = review.view(draft)
    # The speech may end between two hundredths. What can be typed, saved and confirmed ends on the last one.
    assert view["segments"][0]["limit"] == edge == draft["segments"][first.key]["duration"]
    rows = rows_of(view)
    rows[1]["text"] = "人工改过的最后一句"
    with pytest.raises(ValueError, match="outside"):
        store.update(NAME, change(view, 0, [rows[0], dict(rows[1], end=round(edge + .01, 2))]))
    store.update(NAME, change(view, 0, rows))
    assert store.confirm(NAME, "r")["captions"] == 2
    # A draft saved before the limit was put on that grid holds thousandths. It is shown on the grid too.
    file = store.root / "drafts" / f"{NAME}.json"
    data = json.loads(file.read_text(encoding="utf-8"))
    data["segments"][first.key]["duration"] = round(limit, 3)
    file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    assert review.view(store.require(NAME))["segments"][0]["limit"] == int(round(limit, 3) * 100 + 1e-6) / 100
    # The selection moves by a few milliseconds. The corrected caption is carried into the new piece and
    # must end inside it: one hundredth too far, and nothing of that piece could ever be saved again.
    moved = cut(100. - shift, 100. + limit)
    wide = review.view(lay(store, moved, limit, [{"start": .2, "end": .9, "text": "再次识别的第一句"}]))
    carried = rows_of(wide)
    assert [c["text"] for c in carried] == ["第一句", "人工改过的最后一句"] and wide["segments"][0]["limit"] == edge
    assert carried[-1]["end"] <= edge and carried[-1]["end"] >= edge - .02
    assert len(reviewed.clean_lines(carried, edge)) == 2
    store.update(NAME, change(wide, 0, carried))                    # saved again as it is
    carried[0]["text"] = "搬过来之后又改了一次"
    store.update(NAME, change(wide, 0, carried))
    assert store.confirm(NAME, "r") == {"sha256": store.require(NAME)["confirmed"]["sha256"], "captions": 2,
                                        "segments": 1}


def test_what_was_typed_into_a_piece_that_failed_is_carried_like_any_other_work(tmp_path):
    store = review.Store(tmp_path / "captions")
    failed = review.view(lay(store, cut(100., 110.), 10., [], status="failed"))     # heard, but not recognised
    typed = [{"id": 1, "start": 1., "end": 3., "text": "自己听写的一句", "ai": None}]
    store.update(NAME, change(failed, 0, typed))
    heard = [{"start": 1.2, "end": 2.4, "text": "识别出的同一句"}, {"start": 10.5, "end": 11.5, "text": "多出来的一句"}]
    wide = review.view(lay(store, cut(100., 112.), 12., heard))
    assert [c["text"] for c in rows_of(wide)] == ["自己听写的一句", "多出来的一句"]
    assert [c["ai"] for c in rows_of(wide)] == [None, 1] and len(wide["segments"][0]["original"]) == 2


def test_a_piece_emptied_by_hand_or_without_a_voice_gives_nothing_to_its_successor(tmp_path):
    heard = [{"start": 1.2, "end": 2.4, "text": "识别出的一句"}]
    store = review.Store(tmp_path / "emptied")
    view = review.view(lay(store, cut(100., 110.), 10., heard))
    store.update(NAME, change(view, 0, []))                         # every caption deleted: edited, and empty
    assert store.require(NAME)["segments"][view["segments"][0]["key"]]["edited"] is True
    assert [c["text"] for c in rows_of(review.view(lay(store, cut(100., 112.), 12., heard)))] == ["识别出的一句"]
    quiet = review.Store(tmp_path / "silent")
    lay(quiet, cut(100., 110.), 10., [], status="silent")
    after = review.view(lay(quiet, cut(100., 112.), 12., heard))["segments"][0]
    assert [c["text"] for c in after["captions"]] == ["识别出的一句"] and after["captions"][0]["ai"] == 0


def test_a_failed_piece_that_cannot_be_heard_takes_captions_only_after_a_retry(studio, monkeypatch):
    speak, broken = Speaker.extract, [True]

    def extract(self, src, at, duration, out):
        if broken[0]:
            raise RuntimeError("解说人声提取失败，请重试。 The commentary voice could not be isolated. Try again.")
        speak(self, src, at, duration, out)

    monkeypatch.setattr(Speaker, "extract", extract)
    draft, request = studio.prepare(ONE, [studio.item()])
    view = review.view(draft)
    segment, = view["segments"]
    assert segment["status"] == "failed" and not segment["audio"] and "Try again" in segment["error"]
    typed = [{"id": 1, "start": .3, "end": 1.4, "text": "听不到也想写", "ai": None}]
    # Nothing can be listened to, and the final cut could not carry these: the piece is retried first.
    with pytest.raises(ValueError, match="Retry the piece before adding captions"):
        studio.store.update(draft["scope"], change(view, 0, typed))
    with pytest.raises(ValueError, match="Retry the piece"):
        studio.store.update(draft["scope"], change(view, 0, [dict(typed[0], text="")]))     # not even an empty row
    studio.store.update(draft["scope"], change(view, 0, []))
    assert review.view(studio.store.require(draft["scope"]))["segments"][0]["captions"] == []
    with pytest.raises(ValueError, match="no captions"):
        studio.store.confirm(draft["scope"], request)
    broken[0] = False
    again, _ = studio.prepare(ONE, [studio.item()], redo=frozenset({segment["key"]}))       # the page's "retry"
    after, = review.view(again)["segments"]
    assert after["status"] == "ok" and after["audio"] and [c["text"] for c in after["captions"]] == SAID
    studio.store.update(again["scope"], change(review.view(again), 0, typed))
    assert studio.store.confirm(again["scope"], request)["captions"] == 1


@pytest.mark.parametrize("asked", [False, True])
def test_corrections_reach_a_changed_piece_even_when_its_first_recognition_failed(studio, monkeypatch, asked):
    draft, _ = studio.prepare(ONE, [studio.item()])
    view = review.view(draft)
    rows = rows_of(view)
    rows[0]["text"] = "人工改过的第一句"
    studio.store.update(draft["scope"], change(view, 0, rows))
    mood = ["fail"]

    def moody(path, language, prompt, stop=None):
        if mood[0] == "fail":
            raise RuntimeError("本地解说字幕识别失败。请重试或关闭解说字幕。 Could not transcribe commentary.")
        return hear(path, language, prompt)

    monkeypatch.setattr(review.lyric_asr, "transcribe_voice", moody)
    failed, _ = studio.prepare(LONGER, [studio.item()])                 # one more kill: the piece is longer
    wide, = review.view(failed)["segments"]
    assert wide["status"] == "failed" and not wide["captions"] and wide["key"] != view["segments"][0]["key"]
    mood[0] = "work"
    # The next visit tries the failed piece again by itself; the page's "retry" names it. Either way the
    # correction made on the shorter piece is not lost on the way.
    retried, _ = studio.prepare(LONGER, [studio.item()], redo=frozenset({wide["key"]}) if asked else frozenset())
    after, = review.view(retried)["segments"]
    assert after["status"] == "ok" and after["stamp"] == wide["stamp"] + 1 and after["error"] == ""
    assert [c["text"] for c in after["captions"]] == ["人工改过的第一句"] + SAID[1:]
    assert [c["ai"] for c in after["captions"]] == [0, 1, 2] and after["original"][0]["text"] == SAID[0]
    # Asked to recognise a piece that holds text, the user gets the recogniser's words and no old correction.
    redone, _ = studio.prepare(LONGER, [studio.item()], redo=frozenset({wide["key"]}))
    final, = review.view(redone)["segments"]
    assert [c["text"] for c in final["captions"]] == SAID and final["stamp"] == after["stamp"] + 1


def test_a_piece_nobody_speaks_in_is_listened_to_again_only_when_asked(studio, monkeypatch):
    speak, mute, tried = Speaker.extract, [True], []

    def extract(self, src, at, duration, out):
        tried.append(round(at, 3))
        if mute[0] and round(at, 3) == tried[0]:
            raise ValueError("未提取到解说人声。 No audible commentary was isolated.")
        speak(self, src, at, duration, out)

    monkeypatch.setattr(Speaker, "extract", extract)
    draft, _ = studio.prepare(SPLIT, [studio.item()])
    quiet, loud = review.view(draft)["segments"]
    assert (quiet["status"], loud["status"]) == ("silent", "ok")
    attempts = len(tried)
    again, _ = studio.prepare(SPLIT, [studio.item()])               # isolating is the slow part: not on every visit
    assert len(tried) == attempts and again["revision"] == draft["revision"]
    mute[0] = False
    still, _ = studio.prepare(SPLIT, [studio.item()])
    assert len(tried) == attempts and review.view(still)["segments"][0]["status"] == "silent"
    asked, _ = studio.prepare(SPLIT, [studio.item()], redo=frozenset({quiet["key"]}))
    first, second = review.view(asked)["segments"]
    assert len(tried) == attempts + 1 and first["status"] == "ok" and first["audio"]
    assert [c["text"] for c in first["captions"]] == SAID and first["stamp"] == quiet["stamp"] + 1
    assert second["stamp"] == loud["stamp"] and len(studio.heard) == 2


def test_a_damaged_draft_that_cannot_be_set_aside_is_never_taken_for_no_draft(studio, monkeypatch):
    draft, _ = studio.prepare(ONE, [studio.item()])
    file = studio.store.root / "drafts" / f"{draft['scope']}.json"
    file.write_text("{ not json", encoding="utf-8")
    with monkeypatch.context() as patch:
        patch.setattr(review.fsutil, "quarantine", lambda path: None)        # the folder cannot be written just now
        with pytest.raises(RuntimeError, match="could not be read"):
            studio.store.load(draft["scope"])
        with pytest.raises(RuntimeError, match="could not be read"):
            studio.prepare(ONE, [studio.item()])                              # so nothing is written over it
        assert studio.store.find(str(studio.demo), "cast.mp4", "zh") is None
    assert file.read_text(encoding="utf-8") == "{ not json" and list(file.parent.iterdir()) == [file]
    assert not studio.store.recovered
    # Once it can be moved it is kept under another name, and whoever rebuilds the draft is told: once.
    assert studio.store.load(draft["scope"]) is None and studio.store.recovered == {draft["scope"]}
    kept, = file.parent.iterdir()
    assert kept.read_text(encoding="utf-8") == "{ not json"
    rebuilt, _ = studio.prepare(ONE, [studio.item()])
    assert rebuilt["scope"] == draft["scope"] and sorted(file.parent.iterdir()) == sorted([file, kept])
    assert studio.store.take_recovered(draft["scope"]) is True
    assert studio.store.take_recovered(draft["scope"]) is False and not studio.store.recovered
    # A file that went away while it was being looked at is simply no draft.
    file.write_text("[]", encoding="utf-8")

    def vanished(path):
        Path(path).unlink()

    monkeypatch.setattr(review.fsutil, "quarantine", vanished)
    assert studio.store.load(draft["scope"]) is None and not studio.store.recovered


def test_a_number_too_large_to_be_a_time_is_damage_not_a_crash(studio, tmp_path):
    _, done = confirm_edit(studio, ONE, [studio.item()], lambda n, rows: None)
    body = json.loads(studio.store.confirmed(done["sha256"]).read_text(encoding="utf-8"))
    assert reviewed.parse(json.dumps(body)).segments
    for n, place in enumerate(("start", "end", "duration", "caption start", "caption end")):
        huge = json.loads(json.dumps(body))
        if place.startswith("caption"):
            huge["segments"][0]["captions"][0][place.endswith("end")] = 10 ** 400
        else:
            huge["segments"][0][place] = 10 ** 400
        text = json.dumps(huge)
        with pytest.raises(ValueError, match="missing or damaged"):
            reviewed.parse(text)
        file = tmp_path / f"huge-{n}.json"
        file.write_text(text, encoding="utf-8")
        with pytest.raises(ValueError, match="missing or damaged"):
            reviewed.load(file)


# --- stopping a recognition that is under way --------------------------------------------------------

def test_a_running_engine_is_ended_when_its_caller_stops(monkeypatch):
    started = []
    launch = subprocess.Popen

    def spy(*args, **kwargs):
        started.append(launch(*args, **kwargs))
        return started[-1]

    monkeypatch.setattr(lyric_asr.subprocess, "Popen", spy)
    asked = []

    def stop():
        asked.append(1)
        return len(asked) > 2

    began = time.monotonic()
    with pytest.raises(lyric_asr.Stopped):
        lyric_asr._run([sys.executable, "-c", "import time; print('listening', flush=True); time.sleep(120)"],
                       None, 0, stop)
    assert time.monotonic() - began < 60 and started[0].poll() is not None      # ended, not left behind
    # Nobody stopping it, the same call runs to its end as it always did.
    lyric_asr._run([sys.executable, "-c", "print('done')"], None, 0)
    lyric_asr._run([sys.executable, "-c", "print('done')"], None, 0, lambda: False)
    assert [p.poll() for p in started] == [started[0].returncode, 0, 0]


def test_a_stop_reaches_the_engine_and_is_not_reported_as_a_failed_recognition(tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path))
    monkeypatch.setattr(lyric_asr, "ready", lambda: True)
    monkeypatch.setattr(lyric_asr, "engine_exe", lambda: Path("whisper-cli.exe"))
    given = []

    def run(cmd, progress, flags, stop=None):
        given.append(stop)
        raise lyric_asr.Stopped

    def hook():
        return True

    monkeypatch.setattr(lyric_asr, "_run", run)
    with pytest.raises(lyric_asr.Stopped):
        lyric_asr.transcribe_voice(tmp_path / "voice.wav", "zh", "", stop=hook)
    assert given == [hook]
    # Waiting behind another recognition, a stop ends the wait: the engine is not even started.
    assert lyric_asr._LOCK.acquire(timeout=5)
    try:
        with pytest.raises(lyric_asr.Stopped):
            lyric_asr.transcribe_voice(tmp_path / "voice.wav", "zh", "", stop=hook)
    finally:
        lyric_asr._LOCK.release()
    assert given == [hook] and lyric_asr._LOCK.acquire(blocking=False)
    lyric_asr._LOCK.release()


def test_cancelling_while_a_piece_is_recognised_ends_at_once_and_caches_nothing(studio, monkeypatch):
    state = {"closed": False, "calls": 0}

    def listening(path, language, prompt, stop=None):
        state["calls"] += 1
        state["closed"] = True                      # the user closes the progress view during this piece
        if stop is not None and stop():
            raise lyric_asr.Stopped                 # what the engine does once its process was ended
        return hear(path, language, prompt)

    monkeypatch.setattr(review.lyric_asr, "transcribe_voice", listening)
    with pytest.raises(review.Cancelled):
        studio.prepare(SPLIT, [studio.item()], stop=lambda: state["closed"])
    assert state["calls"] == 1                                                  # the second piece never began
    assert not list(studio.store.root.rglob("*.json"))
    cache = pipeline.work_root(studio.cfg) / "commentary" / "captions-v1"
    assert not list(cache.glob("*.json"))
    # The isolated cuts stay. The next try recognises both pieces, and only then are they remembered.
    isolated = len(Speaker.calls)
    state["closed"] = False
    draft, _ = studio.prepare(SPLIT, [studio.item()])
    assert [s["status"] for s in review.view(draft)["segments"]] == ["ok", "ok"] and state["calls"] == 3
    assert len(Speaker.calls) == isolated == 2 and len(list(cache.glob("*.json"))) == 2


# --- one Bilibili video, one episode -----------------------------------------------------------------

def test_captions_belong_to_one_bilibili_video_and_one_episode_of_it(studio, monkeypatch):
    video, other = "https://www.bilibili.com/video/BV1xx411c7mD/", "https://www.bilibili.com/video/BV1yy411c7mE/"
    items = [studio.item()]
    rows = [{"demo": it.demo, "steamid": it.steamid, "round": it.round, "end_round": it.last_round,
             "weapons": list(it.weapons)} for it in items]
    downloads = []

    def cached(target, ffmpeg, log):
        """Stands in for the download alone: the file name is the one the real resolver chose."""
        if not target.exists():
            downloads.append(target.name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(f"download {len(downloads)} of {target.stem}".encode())
        return True

    def stage():
        studio.stage(ONE)
        monkeypatch.setattr(inputs, "_cached", cached)
        monkeypatch.setattr(service, "resolve_video", inputs.resolve_video)

    def prepare(link):
        stage()
        request = review.request_digest(rows, link, "zh")
        return review.build(studio.cfg, items, link, "zh", request, studio.store, log=lambda _: None,
                            step=lambda *a: None, cancelled=lambda: False, label=link), request

    first, request = prepare(video)
    assert first["source"] == "bilibili:BV1xx411c7mD-p1" and downloads == ["BV1xx411c7mD-p1.mp4"]
    view = review.view(first)
    edited = rows_of(view)
    edited[0]["text"] = "这一集的人工修改"
    studio.store.update(first["scope"], change(view, 0, edited))
    done = studio.store.confirm(first["scope"], request)
    frozen = reviewed.load(studio.store.confirmed(done["sha256"]), done["sha256"])
    # Another episode and another video are other broadcasts: each has a draft of its own, with the AI's text.
    second, second_request = prepare(video + "?p=2")
    third, _ = prepare(other)
    assert (second["source"], third["source"]) == ("bilibili:BV1xx411c7mD-p2", "bilibili:BV1yy411c7mE-p1")
    assert len({first["scope"], second["scope"], third["scope"]}) == 3 and second_request != request
    for fresh in (second, third):
        assert [c["text"] for c in rows_of(review.view(fresh))] == SAID
    assert len(list((studio.store.root / "drafts").glob("*.json"))) == 3
    # The same episode named with its number or through a share link is the same broadcast.
    for same in (video + "?p=1", video + "?p=1&vd_source=0123456789abcdef&spm_id_from=333.788"):
        assert prepare(same)[0]["scope"] == first["scope"]
    # Captions confirmed for one of them are refused for the others before anything is recorded.
    def planned(link):
        stage()
        alignment = service.prepare_reel(studio.cfg, items, link, lambda _: None, subtitles="zh", reviewed=frozen)
        return alignment, [(a.start, a.end) for *_, a, _ in alignment.planned_cuts(items)]

    alignment, cuts = planned(video)
    alignment.reviewed.check(alignment.source_key, "zh", cuts)
    for wrong in (video + "?p=2", other):
        alignment, cuts = planned(wrong)
        with pytest.raises(ValueError, match="do not match"):
            alignment.reviewed.check(alignment.source_key, "zh", cuts)
        stage()
        monkeypatch.setattr(pipeline, "make_recording", lambda *a: pytest.fail("recorded with another video's captions"))
        with pytest.raises(ValueError, match="do not match"):
            reel.run(studio.cfg, "Other", items, commentary=wrong, commentary_subtitles="zh",
                     commentary_captions=frozen)
    # The work files were cleared and the video is downloaded again, as other bytes. It is still that
    # video: the draft with its correction is found, and nothing is recognised a second time.
    heard = len(studio.heard)
    shutil.rmtree(pipeline.work_root(studio.cfg))
    again, _ = prepare(video)
    assert downloads.count("BV1xx411c7mD-p1.mp4") == 2 and again["scope"] == first["scope"]
    assert rows_of(review.view(again))[0]["text"] == "这一集的人工修改" and len(studio.heard) == heard
    alignment, cuts = planned(video)
    alignment.reviewed.check(alignment.source_key, "zh", cuts)                # and the confirmed set still fits
