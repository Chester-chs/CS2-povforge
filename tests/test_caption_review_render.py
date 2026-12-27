"""From a confirmed review to the finished reel: every piece is cut with the captions a person confirmed.

Only CS2 and FFmpeg are stood in for. The plan, the voice cache, the subtitle writer and the join are real.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
from types import SimpleNamespace
import wave

import pytest

from povforge import cli, lyrics, pipeline, reel
from povforge.commentary import audio, review, service, voices
from povforge.config import Config
from povforge.gui import server
from test_caption_review import ONE, SAID, SPLIT, Speaker, confirm_edit, recorded, studio  # noqa: F401
from test_caption_review_server import ADD, REVIEW, desk, launches, task_prefs  # noqa: F401
from test_commentary_weapons import kill
from test_gui_security import http_app  # noqa: F401


def film(monkeypatch):
    """Stand-ins for FFmpeg alone. What each piece would have been cut, captioned and mixed with is kept:
    its subtitle file is read while the temporary folder it lives in still exists."""
    made = SimpleNamespace(cuts=[], ass=[], filters=[], mixed=[], joined=[], log=[])
    lengths = {}

    def cut(clip, a, b, piece, compose, size, fps, **options):
        files = sorted(piece.parent.glob("*/commentary.ass"))
        assert len(files) <= 1
        made.ass.append(files[0].read_text(encoding="utf-8") if files else None)
        made.filters.append((options.get("captions", ""), lyrics.filter_for(files[0]) if files else ""))
        made.cuts.append((round(a, 3), round(b, 3), options))
        lengths[piece] = b - a + options.get("hold", 0.)
        piece.write_bytes(b"piece")

    def mix(piece, voice, ffmpeg):
        with wave.open(str(voice)) as stream:
            made.mixed.append((piece.name, stream.getnframes() / stream.getframerate()))

    def run(command, **kwargs):
        assert "concat" in command, command
        made.joined.append(Path(command[command.index("-i") + 1]).read_text(encoding="utf-8"))
        Path(command[-1]).write_bytes(b"movie")
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(reel, "_cut", cut)
    monkeypatch.setattr(audio, "mix_voice", mix)
    monkeypatch.setattr(reel.subprocess, "run", run)
    monkeypatch.setattr(reel.subprocess, "Popen", lambda *a, **kw: pytest.fail("A process was started."))
    monkeypatch.setattr(reel, "probe", lambda file, ffmpeg=None: SimpleNamespace(
        duration=lengths[file], fps=30, frames=round(lengths[file] * 30)))
    monkeypatch.setattr(reel, "_log", made.log.append)
    return made


def clock(text):
    hours, minutes, seconds = text.split(":")
    return round(int(hours) * 3600 + int(minutes) * 60 + float(seconds), 2)


def spoken(body):
    """The Dialogue rows of a subtitle file: (start, end, text as drawn), in seconds."""
    rows = []
    for line in body.splitlines():
        if line.startswith("Dialogue:"):
            _, begin, finish, *_, said = line.split(",", 9)
            blocks, _, shown = said.rpartition("}")
            assert blocks.count("{") == 2           # the writer's own two override blocks, and nothing typed
            rows.append((clock(begin), clock(finish), shown))
    return rows


def no_recogniser(monkeypatch):
    monkeypatch.setattr(review.lyric_asr, "transcribe_voice", lambda *a, **kw: pytest.fail("recognised again"))
    monkeypatch.setattr(service.captions, "ensure_ready", lambda log: pytest.fail("the recogniser is not needed"))
    monkeypatch.setattr(service.captions, "recognize", lambda *a: pytest.fail("the final cut recognised again"))


def test_a_reel_is_cut_with_exactly_the_captions_that_were_confirmed(studio, monkeypatch):  # noqa: F811
    def edit(n, rows):
        if n == 0:
            rows[0]["text"] = "尼克在香蕉道拿下首杀 {\\an8}\\N; 100% [in]"       # a corrected Chinese line
            rows[1].update(start=1.05, end=2.1)
        else:
            rows[1]["text"] = "kyousuke"                                         # a corrected player ID
            del rows[2]

    items = [studio.item()]
    frozen, done = confirm_edit(studio, SPLIT, items, edit)                      # one round, two pieces
    assert done["segments"] == 2 and done["captions"] == 5
    heard, isolated = len(studio.heard), len(Speaker.calls)
    no_recogniser(monkeypatch)
    recorded(monkeypatch)
    made = film(monkeypatch)
    movie = reel.run(studio.cfg, "Proofread", items, placeholder=True, commentary="cast.mp4",
                     commentary_subtitles="zh", commentary_captions=frozen)
    assert movie.read_bytes() == b"movie" and len(made.cuts) == 2 and len(made.joined) == 1
    assert [name for name, _ in made.mixed] == ["piece_001.mp4", "piece_002.mp4"]
    for n, segment in enumerate(frozen.segments):
        drawn = spoken(made.ass[n])
        # Each piece shows its own captions, at the times and with the words that were confirmed.
        assert [(a, b) for a, b, _ in drawn] == [(round(a, 2), round(b, 2)) for a, b, _ in segment.captions]
        assert [text for *_, text in drawn] == [lyrics._escape_text(text) for *_, text in segment.captions]
        assert made.filters[n][0] == made.filters[n][1] != ""           # and the cut is given this very file
        assert made.cuts[n][2]["selected_kills"] and made.cuts[n][2]["align_start"] is True
    first, second = spoken(made.ass[0]), spoken(made.ass[1])
    assert [text for *_, text in second] == [SAID[0], "kyousuke"]
    assert first[1][:2] == (1.05, 2.1) and first[2][2] == SAID[2]
    # What was typed is text: no brace or backslash of it reaches the subtitle file.
    assert first[0][2] == "尼克在香蕉道拿下首杀 ｛＼an8｝＼N; 100% [in]"
    assert not set("".join(text for *_, text in first + second)) & set("{}\\")
    assert "an8" not in made.filters[0][0] and "\n" not in made.filters[0][0]
    # Nothing was recognised or isolated again: the samples that were listened to are the ones mixed in.
    assert len(studio.heard) == heard and len(Speaker.calls) == isolated
    assert any("使用已确认的字幕，共 5 条" in line for line in made.log)
    assert not any("警告" in line or "Warning" in line for line in made.log)
    assert not (pipeline.work_root(studio.cfg) / "reel pieces").exists()        # the temporary pieces are gone


def test_a_caption_the_recorded_piece_cannot_show_is_named_and_the_reel_is_still_made(studio, monkeypatch):  # noqa: F811
    def edit(n, rows):
        # Typed on the very first tenth of a second. A first frame that comes late leaves no room for it.
        rows.insert(0, {"id": 9, "start": 0., "end": .1, "text": "开场 {\\an8}", "ai": None})

    items = [studio.item(weapons=())]                  # the whole round: it opens on the take's first frame
    frozen, done = confirm_edit(studio, ONE, items, edit)
    assert done["captions"] == 4 and done["segments"] == 1
    no_recogniser(monkeypatch)
    recorded(monkeypatch, late=1)                      # one tick: a tenth of a second on this demo
    made = film(monkeypatch)
    reel.run(studio.cfg, "Late", items, placeholder=True, commentary="cast.mp4", commentary_subtitles="zh",
             commentary_captions=frozen)
    warnings = [line for line in made.log if "警告" in line]
    assert len(warnings) == 1 and warnings[0].startswith("R1 · 警告") and "Warning:" in warnings[0]
    assert "有 1 条已确认的字幕未能显示，0 条被缩短" in warnings[0] and "1 confirmed caption(s) could not be shown" in warnings[0]
    assert "未显示 / not shown: 「开场 {\\an8}」" in warnings[0] and "被缩短" not in warnings[0].split("not shown")[1]
    # The other captions are drawn, moved with the late start so that they stay on their words.
    drawn = spoken(made.ass[0])
    assert [text for *_, text in drawn] == SAID
    assert [row[:2] for row in drawn] == [(.1, .8), (1.1, 1.8), (2.1, 2.8)] and len(made.mixed) == 1


def test_which_captions_were_lost_is_counted_exactly():
    from povforge.commentary import reviewed
    body, sha = reviewed.snapshot("zh", "file:x", [{
        "start": 100., "end": 110., "duration": 9.7, "steamid": "p", "round": 1, "last_round": 1,
        "captions": [{"start": 0., "end": .15, "text": "太早"}, {"start": .2, "end": 1., "text": "少了一点"},
                     {"start": 7.9, "end": 9.2, "text": "结尾被切"}, {"start": 9.3, "end": 9.7, "text": "没有位置"}]}], "r")
    frozen = reviewed.parse(body, sha)
    assert frozen.lost(0, 100., 10., 9.7) == ([], [])                    # recorded as planned: all is shown
    assert len(frozen.lines(0, 100., 10., 9.7)) == 4
    # The cut began .25 s late and its speech ends half a second sooner than it did when it was proofread.
    missing, short = frozen.lost(0, 100.25, 9.75, 8.6)
    assert missing == ["太早", "没有位置"] and short == ["结尾被切"]      # .05 s off "少了一点" is the late frame
    assert [line.cue.original for line in frozen.lines(0, 100.25, 9.75, 8.6)] == ["少了一点", "结尾被切"]
    note = service._lost_note(3, missing, short)
    assert note.count("\n") == 0 and "R3 · 警告" in note and "2 条已确认的字幕未能显示，1 条被缩短" in note
    assert "未显示 / not shown: 「太早」「没有位置」; 被缩短 / shortened: 「结尾被切」" in note
    assert service._lost_note(1, ["x"] * 30, []).count("「x」") == 20 and "…(+10)" in service._lost_note(1, ["x"] * 30, [])


def test_a_piece_nobody_speaks_in_keeps_its_game_sound_and_the_other_its_captions(studio, monkeypatch):  # noqa: F811
    speak, quiet = Speaker.extract, []

    def extract(self, src, at, duration, out):
        if not quiet:
            quiet.append(round(at, 3))
        if round(at, 3) in quiet:                       # nobody speaks in the first piece, now or later
            raise ValueError("未提取到解说人声。 No audible commentary was isolated.")
        speak(self, src, at, duration, out)

    monkeypatch.setattr(Speaker, "extract", extract)
    items = [studio.item()]
    frozen, done = confirm_edit(studio, SPLIT, items, lambda n, rows: rows and rows[0].update(text="第二段的字幕"))
    assert done["segments"] == 2 and done["captions"] == 3 and not frozen.spoken(0) and frozen.spoken(1)
    assert frozen.segments[0].silent and not frozen.segments[1].silent
    monkeypatch.setattr(Speaker, "extract", lambda *a: pytest.fail("the silent piece was isolated again"))
    no_recogniser(monkeypatch)
    recorded(monkeypatch)
    made = film(monkeypatch)
    movie = reel.run(studio.cfg, "Quiet start", items, placeholder=True, commentary="cast.mp4",
                     commentary_subtitles="zh", commentary_captions=frozen)
    assert movie.is_file() and len(made.cuts) == 2
    assert made.ass[0] is None and "captions" not in made.cuts[0][2]       # no subtitle file, no filter
    assert [name for name, _ in made.mixed] == ["piece_002.mp4"]            # and no voice over the first piece
    assert [text for *_, text in spoken(made.ass[1])] == ["第二段的字幕"] + SAID[1:]
    assert any("保留游戏原声" in line for line in made.log)


def test_removing_only_the_captions_keeps_the_voice_for_that_piece(studio, monkeypatch):
    items = [studio.item()]
    frozen, _ = confirm_edit(studio, SPLIT, items, lambda n, rows: rows.clear() if not n else None)
    assert not frozen.segments[0].silent and not frozen.segments[0].captions
    recorded(monkeypatch)
    no_recogniser(monkeypatch)
    made = film(monkeypatch)
    reel.run(studio.cfg, "Speech stays", items, placeholder=True, commentary="cast.mp4",
             commentary_subtitles="zh", commentary_captions=frozen)
    assert len(made.mixed) == 2 and made.ass[0] is None and made.ass[1]


def test_a_captioned_piece_whose_voice_cannot_be_isolated_stops_the_reel(studio, monkeypatch):  # noqa: F811
    items = [studio.item()]
    frozen, _ = confirm_edit(studio, SPLIT, items, lambda n, rows: None)
    shutil.rmtree(pipeline.work_root(studio.cfg) / "commentary" / "voices-v1")     # the work files were cleared

    def nobody(self, src, at, duration, out):
        raise ValueError("未提取到解说人声。 No audible commentary was isolated.")

    monkeypatch.setattr(Speaker, "extract", nobody)
    no_recogniser(monkeypatch)
    recorded(monkeypatch)
    made = film(monkeypatch)
    with pytest.raises(ValueError, match="Missing selected commentary for round 1"):
        reel.run(studio.cfg, "Lost voice", items, placeholder=True, commentary="cast.mp4",
                 commentary_subtitles="zh", commentary_captions=frozen)
    # Captions are never drawn over game sound alone, and no half-made video is left behind.
    assert not made.cuts and not made.joined and not list(pipeline.videos_dir(studio.cfg).glob("*.mp4"))
    assert not list((pipeline.work_root(studio.cfg) / "reel pieces").rglob("*"))


def test_reels_without_a_review_keep_the_isolated_cuts_within_their_budget(studio, monkeypatch):  # noqa: F811
    items = [studio.item()]
    studio.stage(SPLIT)
    folder = pipeline.work_root(studio.cfg) / "commentary" / "voices-v1"
    folder.mkdir(parents=True)

    def leftover(name, age):
        file = folder / f"{name * 40}.wav"
        Speaker().extract(None, 0., 1., file)
        file.with_suffix(".json").write_text(json.dumps({"final": 1., "spoken_end": 1.}), encoding="utf-8")
        at = time.time() - age * 86400
        os.utime(file, (at, at))
        return file

    stale, recent = leftover("0", 60), leftover("1", 3)
    monkeypatch.setattr(service.captions, "ensure_ready", lambda log: pytest.fail("no recogniser with subtitles off"))
    monkeypatch.setattr(service.lyrics, "ass_filter", lambda *a, **kw: pytest.fail("no captions with subtitles off"))
    recorded(monkeypatch)
    made = film(monkeypatch)
    reel.run(studio.cfg, "Voice only", items, placeholder=True, commentary="cast.mp4", commentary_subtitles="off")
    assert len(made.mixed) == 2 and not studio.heard
    # Nobody opened a review, and still the cut no reel has used for weeks is gone.
    assert not stale.exists() and not stale.with_suffix(".json").exists() and recent.is_file()
    mine = sorted(set(folder.glob("*.wav")) - {recent})
    assert len(mine) == 2 and all(f.with_suffix(".json").is_file() for f in mine)
    # Over the size budget, everything but the cuts of the reel that was just made goes.
    monkeypatch.setattr(voices, "KEEP_BYTES", 0)
    isolated = len(Speaker.calls)
    reel.run(studio.cfg, "Voice only again", items, placeholder=True, commentary="cast.mp4",
             commentary_subtitles="off")
    assert sorted(folder.glob("*.wav")) == mine and len(Speaker.calls) == isolated


def test_rounds_added_one_by_one_reach_the_recording_with_the_captions_of_their_own_piece(desk, monkeypatch):  # noqa: F811
    """Rounds 1, 2 and 4 as three rows: the page, the queue and the recording child must all cut them
    into the same two pieces (1–2 and 4), or the confirmed captions would land on the wrong picture."""
    deaths = [kill(160), kill(560), kill(1360)]
    rows = [desk.row(n) for n in (1, 2, 4)]
    draft = desk.prepare(deaths, *rows)
    assert [(s["round"], s["last_round"]) for s in draft["segments"]] == [(1, 2), (4, 4)]
    assert draft["segments"][0]["rounds"] == [[1, 0.], [2, 40.]]
    first = [dict(c) for c in draft["segments"][0]["captions"]]
    first[0]["text"] = "第一回合：NiKo 拿下首杀"
    first.append({"id": 9, "start": 41.2, "end": 43., "text": "第二回合：kyousuke {\\an8} 补枪", "ai": None})
    last = [dict(c) for c in draft["segments"][1]["captions"]]
    last[1]["text"] = "R4 ZywOo 1v3"
    status, done = desk.post(REVIEW + "confirm", {
        "id": draft["id"], "request": draft["request"], "revision": draft["revision"],
        "changes": [{"key": s["key"], "stamp": s["stamp"], "captions": captions}
                    for s, captions in zip(draft["segments"], (first, last))]})
    assert status == 200 and done["segments"] == 2 and done["captions"] == 7
    assert desk.post(ADD, desk.body(*rows, commentary_captions={"sha256": done["sha256"]}))[0] == 200
    calls = launches(monkeypatch)
    restored = server.Queue(server.Job(), task_prefs(), store=desk.app.queue.store)      # the app was restarted
    restored.resume()
    spec = Path(calls[0][calls[0].index("reel") + 1])
    written = json.loads(spec.read_text(encoding="utf-8"))
    assert written["commentary_captions"]["sha256"] == done["sha256"] and len(written["items"]) == 3
    # The recording child runs this very spec. CS2 and FFmpeg are stood in for; nothing is recognised.
    no_recogniser(monkeypatch)
    recorded(monkeypatch)
    made = film(monkeypatch)
    cli._cmd_reel(SimpleNamespace(spec=spec, title=None, placeholder=True, trial=False),
                  Config(output_dir=desk.tmp / "videos"))
    assert len(made.cuts) == 2 and len(made.mixed) == 2 and len(made.joined) == 1
    one, two = spoken(made.ass[0]), spoken(made.ass[1])
    assert [text for *_, text in one] == ["第一回合：NiKo 拿下首杀", SAID[1], SAID[2], "第二回合：kyousuke ｛＼an8｝ 补枪"]
    assert one[3][:2] == (41.2, 43.) and one[0][:2] == (.2, .9)
    assert [text for *_, text in two] == [SAID[0], "R4 ZywOo 1v3", SAID[2]]
    assert [row[:2] for row in two] == [(.2, .9), (1.2, 1.9), (2.2, 2.9)]
    assert made.cuts[0][1] - made.cuts[0][0] == pytest.approx(79.8, abs=.05)
    assert made.cuts[1][1] - made.cuts[1][0] == pytest.approx(39., abs=.05)
    assert any("使用已确认的字幕，共 7 条" in line for line in made.log)
