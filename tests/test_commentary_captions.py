"""Speech-only recognition, media clocks and subtitle rendering. Never fetch weights."""
from pathlib import Path
import shutil
import subprocess
import wave

import numpy as np
import pytest

from povforge import lyric_asr, lyrics, reel
from povforge.commentary import captions, service
from povforge.config import Config
from povforge.media import probe


def segment(lo, hi, text):
    return {"offsets": {"from": lo, "to": hi}, "text": text}


def test_caption_bounds_names_and_missing_data():
    rows = [segment(4000, 6000, "Niko进景家"), segment(-100, 600, "来了"),
            segment(600, 1400, "QSK 补枪"), segment(1500, 2100, "[Music]"),
            segment(4900, 6400, "outside"), segment(2500, 500, "reversed"),
            segment("nan", 10, "bad"), {}, None]
    cues = captions.lines(rows, 5, ("NiKo", "kyousuke"))
    assert [(c.start, c.end) for c in cues] == [(0, 1.4), (4, 5)]
    assert "kyousuke" in cues[0].cue.original and cues[1].cue.original == "NiKo进警家"
    assert captions.lines([segment(0, 800, "QSK")], 1)[0].cue.original == "QSK"


def test_spoken_callouts_are_not_english_prepositions():
    assert captions.lines([segment(0, 1200, "那队友BY")], 2)[0].cue.original == "那队友 B 外"
    assert captions.lines([segment(0, 1200, "队友必外")], 2)[0].cue.original == "队友 B 外"
    assert captions.lines([segment(0, 1200, "看到那个包肥")], 2)[0].cue.original == "看到那个包匪"
    assert captions.lines([segment(0, 1200, "HE WALKED BY")], 2)[0].cue.original == "HE WALKED BY"


@pytest.mark.parametrize("text", [
    "这是个非常长的中文解说句子，我们得保证每段都可以放在画面当中。" * 2,
    "The flash has landed and NiKo pushes into the site. His teammate covers the angle.",
    "A" * 120,
])
def test_split_long_cues_without_drift(text):
    lines = captions.lines([segment(200, 6700, text)], 10)
    assert len(lines) > 1 and all(captions._units(c.cue.original) <= 40 for c in lines)
    assert all(a.end == b.start for a, b in zip(lines, lines[1:]))
    assert lines[0].start == .2 and lines[-1].end == 6.7
    assert "".join(c.cue.original for c in lines).replace(" ", "") == text.replace(" ", "")


def test_no_filter_or_ass_commands_in_recognised_text(tmp_path):
    bad = r"test{\pos(1,2)}\N" + "\nDialogue: unexpected"
    cues = captions.lines([segment(0, 800, bad)], 1)
    lyrics.ass_filter(cues, tmp_path, (1280, 720), spoken=True)
    text = (tmp_path / "commentary.ass").read_text(encoding="utf-8")
    assert text.count("\nDialogue:") == 1
    assert r"\pos(1,2)" not in text and r"\N" not in text


def test_caption_engine_install_failure_is_visible(monkeypatch):
    monkeypatch.setattr(lyric_asr, "ready", lambda: False)
    monkeypatch.setattr(lyric_asr, "install", lambda: (_ for _ in ()).throw(RuntimeError("network failure")))
    with pytest.raises(RuntimeError, match="字幕"):
        captions.ensure_ready(lambda _: None)


def test_isolated_wave_is_the_only_recognizer_input(tmp_path, monkeypatch):
    wav = tmp_path / "voice.wav"
    calls = []
    monkeypatch.setattr(lyric_asr, "ready", lambda: True)
    monkeypatch.setattr(lyric_asr, "engine_exe", lambda: Path("whisper-cli.exe"))

    def run(cmd, progress, flags):
        calls.append(cmd)
        Path(cmd[cmd.index("-of") + 1] + ".json").write_text(
            '{"transcription":[{"text":"Niko!","offsets":{"from":0,"to":800}}]}')

    monkeypatch.setattr(lyric_asr, "_run", run)
    result = captions.recognize(wav, 1, "en", ("NiKo", "-f", r"bad}name"), lambda _: None)
    assert result[0].cue.original == "NiKo!"
    cmd, = calls
    assert cmd[cmd.index("-f") + 1] == str(wav.resolve()) and cmd[cmd.index("-l") + 1] == "en"
    assert "bad" not in cmd[cmd.index("--prompt") + 1] and "--translate" not in cmd
    with pytest.raises(ValueError):
        lyric_asr.transcribe_voice(wav, "-l", "")


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="needs FFmpeg")
def test_rendered_caption_clears_at_cut_and_voice_is_not_double_encoded(tmp_path, monkeypatch):
    if " ass " not in subprocess.check_output(["ffmpeg", "-hide_banner", "-filters"], text=True):
        pytest.skip("FFmpeg built without libass")
    cfg = Config(output_dir=tmp_path / "精彩回合")
    cfg.record.width, cfg.record.height, cfg.record.fps = 640, 360, 30
    cfg.compose.preset = "ultrafast"
    source = tmp_path / "take.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=640x360:r=30:d=2",
                    "-f", "lavfi", "-i", "anullsrc=d=2", "-c:v", "libx264", "-c:a", "aac", str(source)], check=True)

    class FakeVoice:
        def extract(self, path, at, length, output):
            with wave.open(str(output), "wb") as f:
                f.setparams((1, 2, 16000, 0, "NONE", "NONE"))
                f.writeframes(bytes(round(16000 * length) * 2))

    def recognize(path, language, prompt):
        assert path.name == "voice.wav" and language == "zh"
        return [segment(200, 800, "NiKo   进点！")]

    monkeypatch.setattr(lyric_asr, "transcribe_voice", recognize)
    track = service.Alignment(source, 3, 64, {1: (0, 0)}, FakeVoice(), print, "zh")
    movie = reel._plain_join(cfg, "captions", [(source, 0, 1, []), (source, 1, 2, [])],
                             alignment=track, commentary_starts=[(1, 0), (2, 64)])
    assert probe(movie).frames == 60
    buf = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(movie), "-vf", "crop=420:54:110:252",
                                   "-pix_fmt", "gray", "-f", "rawvideo", "-"])
    frames = np.frombuffer(buf, dtype=np.uint8).reshape(-1, 54, 420)
    assert frames[15].max() > 190 and frames[:5].max() < 10 and frames[26:].max() < 10
