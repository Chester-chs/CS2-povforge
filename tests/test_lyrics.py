"""Offline lyric parsing, explicit translation, music-clock edits and real FFmpeg frames."""
import shutil
from pathlib import Path

import numpy as np
import pytest

from povforge import effects, lyrics, movie_edit
from povforge.compose import ComposeSettings
from povforge.gui import lyric_tools
from test_movie_edit import ffmpeg, tone


def test_paired_lrc_multiple_stamps_offset_blank_and_cjk_only(monkeypatch):
    monkeypatch.setattr(lyric_tools, '_get', lambda *a: pytest.fail('This operation must remain offline.'))
    raw = ('\ufeff[ar:Example]\n[offset:+125]\n[00:01.250][00:04.250]明天见\n'
           '[00:01.25]See <00:01.67>you tomorrow\n[00:02.50]\n[00:04.25]See you tomorrow\n'
           '[00:06.00]山海相见\n[00:10]Another day | 又一天')
    prepared = lyric_tools.prepare(raw, translate=True)
    cues = lyrics.parse(prepared['text'])
    assert prepared['count'] == 4 and not prepared['missing']
    assert cues[:3] == [lyrics.Cue(1125, 'See you tomorrow', '明天见'), lyrics.Cue(2375, ''),
                        lyrics.Cue(4125, 'See you tomorrow', '明天见')]
    assert cues[3] == lyrics.Cue(5875, '山海相见')
    assert cues[4] == lyrics.Cue(9875, 'Another day', '又一天')
    assert lyrics.serialize(cues) == prepared['text']


def test_translation_only_sends_missing_distinct_lines_and_can_resume(monkeypatch):
    sent = []

    def lookup(url, params):
        assert url == 'https://api.mymemory.translated.net/get' and params['langpair'] == 'en|zh-CN'
        sent.append(params['q'])
        if len(sent) == 2:
            return {'responseStatus': 429}
        return {'responseStatus': 200, 'responseData': {'translatedText': '一路向前'}}

    monkeypatch.setattr(lyric_tools, '_get', lookup)
    text = '[00:00]We move on\n[00:02]We move on\n[00:04]山河无恙\n[00:05]Go | 出发\n[00:06]Onward'
    assert lyric_tools.prepare(text)['missing'] == 2 and not sent
    partial = lyric_tools.prepare(text, translate=True)
    assert partial['error'] and partial['missing'] == 1 and partial['text'].count('一路向前') == 2
    with pytest.raises(ValueError, match='Translate'):
        lyrics.parse(partial['text'])
    done = lyric_tools.prepare(partial['text'], translate=True)
    assert not done['error'] and not done['missing'] and done['text'].count('一路向前') == 3
    assert 'Go | 出发' in done['text'] and sent == ['We move on', 'Onward', 'Onward']


def test_lookup_ignores_plain_unsynced_results_and_duplicates(monkeypatch):
    def lookup(url, params):
        assert url == 'https://lrclib.net/api/search'
        assert params == {'artist_name': 'Singer', 'track_name': 'Song'}
        row = dict(trackName='Song', artistName='Singer', duration=123.2, syncedLyrics='[01:00]Welcome')
        return [row, row, {**row, 'syncedLyrics': 'Welcome'}, {**row, 'syncedLyrics': None}]
    monkeypatch.setattr(lyric_tools, '_get', lookup)
    result = lyric_tools.search('Singer - Song')
    assert result['results'] == [{'name': 'Song · Singer', 'seconds': 123, 'text': '[01:00]Welcome'}]
    for bad in ('plain words', '[00:00]', 3, '[00:00]x' * 20000):
        assert lyric_tools.handle('prepare', {'text': bad})[1] == 400


def test_preview_seek_intro_cutoff_and_loop_use_the_song_clock():
    text = '[00:01]一\n[00:03]二\n[00:05]\n[00:09]三'
    def timed(**params):
        return [(x.start, x.end, x.cue.original) for x in lyrics.timeline(text, **params)]
    assert timed(start=3, end=7, offset=2) == [(3, 4, '一'), (4, 6, '二')]
    assert timed(start=-2, end=4, offset=1) == [(0, 2, '二')]
    assert timed(start=0, end=5, offset=9.5, loop=10) == [(0, .5, '三'), (1.5, 3.5, '一'), (3.5, 5, '二')]
    assert timed(start=0, end=30)[-1] == (9, 17, '三')
    assert effects.for_event_reel({'music': 'song.wav', 'lyrics': text})['lyrics'] == text
    assert effects.normalize({'music': '', 'lyrics': text})['lyrics'] == ''


def test_no_ass_overrides_and_long_rows_stay_in_the_lower_band(tmp_path):
    text = r'[00:01]{\pos(1,1)}Hello\N' + 'World ' * 37 + '| 你好'
    lyrics.ass_filter(lyrics.timeline(text, start=0, end=2), tmp_path, (1920, 1080))
    rows = [s for s in (tmp_path / 'lyrics.ass').read_text(encoding='utf-8').splitlines()
            if s.startswith('Dialogue:')]
    assert len(rows) == 2 and r'\pos(960,836)' in rows[0] and r'\pos(960,876)' in rows[1]
    assert r'\fscx100' not in rows[0] and r'\pos(1,1)' not in rows[0] and r'\N' not in rows[0]


@pytest.mark.skipif(not shutil.which('ffmpeg'), reason='FFmpeg required')
def test_reel_movie_and_preview_render_visible_lyrics_only_on_the_active_track(tmp_path):
    tool = shutil.which('ffmpeg')
    folder = tmp_path / "歌词 [测试], it's local"
    folder.mkdir()
    clip = folder / 'clean.mp4'
    ffmpeg('-f', 'lavfi', '-i', 'color=black:s=640x360:r=24:d=5', '-f', 'lavfi', '-i', 'sine=duration=5',
           '-c:v', 'libx264', '-c:a', 'aac', clip)
    song = tone(folder / 'music.wav', [(440, 6)])
    text = '[00:02]Clear skies | 晴空万里\n[00:04]去远方'
    tracks = [{'path': song, 'at': 1, 'offset': 1, 'lyrics': text}, {'path': song, 'at': 3}]
    full, preview, reel = (folder / name for name in ('full.mp4', 'preview.mp4', 'reel.mp4'))
    movie_edit.render(clip, full, folder, tool, tracks=tracks)
    movie_edit.render(clip, preview, folder, tool, tracks=tracks, preview_at=3)
    effects.build([effects.Moment(clip, 0, 3, [.4])],
                  {'music': str(song), 'music_start': 1, 'lyrics': text}, reel, folder / 'mix',
                  (640, 360), 24, ComposeSettings(ffmpeg=tool))

    def pixels(path, at):
        data = ffmpeg('-ss', at, '-i', path, '-frames:v', 1, '-f', 'rawvideo', '-pix_fmt', 'gray', 'pipe:1')
        return np.frombuffer(data, dtype=np.uint8).reshape(360, 640)

    for path, at in [(full, 2.5), (preview, 1.5), (reel, 1.5)]:
        frame = pixels(path, at)
        assert frame[270:285].max() > 150 and frame[286:305].max() > 150
        assert frame[:260].max() < 12 and frame[310:].max() < 12
        assert pixels(path, at - .8).max() < 12
    assert pixels(full, 3.3).max() < 12 and pixels(preview, 2.3).max() < 12
    assert movie_edit.has_game_stem(full, tool) and movie_edit.has_game_stem(reel, tool)
    assert not (Path(folder) / 'lyrics.ass').exists()
