"""Vertical 9:16 copies of reels and edited movies (povforge/vertical.py)."""
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from povforge import effects, reel, vertical, video_index
from povforge.compose import ComposeSettings
from povforge.config import Config
from povforge.lyrics import Cue, Line
from povforge.media import ffprobe_for, probe

FFMPEG = shutil.which('ffmpeg')
needs_ffmpeg = pytest.mark.skipif(not FFMPEG, reason='FFmpeg required')


def ffmpeg(*args):
    return subprocess.run([FFMPEG, '-y', '-v', 'error', *map(str, args)], check=True, capture_output=True).stdout


def red_clip(path, size=(1920, 1080), seconds=2):
    """A red picture with a white square in the centre, and a tone."""
    w, h = size
    box = f'drawbox=x={w//2-w//19}:y={h//2-h//10}:w={2*(w//19)}:h={2*(h//10)}:color=white:t=fill'
    ffmpeg('-f', 'lavfi', '-i', f'color=c=red:s={w}x{h}:r=24:d={seconds}', '-f', 'lavfi', '-i',
           f'sine=frequency=440:duration={seconds}', '-vf', box, '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
           '-c:a', 'aac', '-shortest', path)
    return path


def frame(path, at=1.0, size=(1080, 1920)):
    data = ffmpeg('-ss', at, '-i', path, '-frames:v', 1, '-f', 'rawvideo', '-pix_fmt', 'rgb24', 'pipe:1')
    return np.frombuffer(data, dtype=np.uint8).reshape(size[1], size[0], 3).astype(int)


def has_audio(path):
    r = subprocess.run([ffprobe_for(FFMPEG), '-v', 'error', '-select_streams', 'a',
                        '-show_entries', 'stream=index', '-of', 'csv=p=0', str(path)], capture_output=True, text=True)
    return bool(r.stdout.strip())


def test_the_picture_is_only_scaled_down_and_centred():
    assert vertical.band((1920, 1080)) == (1080, 608, 0, 656)
    assert vertical.band((1280, 720)) == (1080, 608, 0, 656)
    assert vertical.band((1440, 1080)) == (1080, 810, 0, 555)
    assert vertical.band((1080, 1920)) == (1080, 1920, 0, 0)
    w, h, x, y = vertical.band((1000, 3000))
    assert h == 1920 and w % 2 == 0 and x == (1080 - w) // 2 and y == 0
    with pytest.raises(ValueError):
        vertical.band((0, 1080))
    flt = vertical.graph((1920, 1080))
    assert flt.startswith('[0:v]') and flt.endswith('[vertical]')
    assert 'scale=1080:608' in flt and 'overlay=0:656' in flt and 'gblur' in flt


def test_texts_are_one_plain_line():
    assert vertical.clean_text(' m0NESY\n高光\t集锦\x00 ', 60) == 'm0NESY 高光 集锦'
    assert vertical.clean_text(None, 60) == '' and vertical.clean_text(['x'], 60) == ''
    assert len(vertical.clean_text('a' * 100, 60)) == 60
    assert vertical.suffix('zh') == ' 竖屏' and vertical.suffix('en') == ' (vertical)'


def test_title_sits_above_the_picture_and_lyrics_below(tmp_path):
    lines = [Line(1, 3, Cue(1000, 'Clear skies', '晴空万里')), Line(3, 5, Cue(3000, '去远方'))]
    flt = vertical.subtitles(tmp_path, (1920, 1080), 10, title='m0NESY {\\pos(1,1)} 高光', sub='Dust2 · 4 杀',
                             lines=lines)
    text = (tmp_path / 'vertical.ass').read_text(encoding='utf-8')
    assert flt.startswith("ass=filename='") and 'PlayResX: 1080' in text and 'PlayResY: 1920' in text
    rows = [r for r in text.splitlines() if r.startswith('Dialogue:')]
    assert rows[0].startswith('Dialogue: 1,0:00:00.00,0:00:10.00,Title,')
    assert r'\pos(540,524)' in rows[0] and r'\pos(540,594)' in rows[1]
    assert r'\pos(540,1348)' in rows[2] and r'\pos(540,1406)' in rows[3] and r'\pos(540,1364)' in rows[4]
    # Typed text is drawn as text, never as an override tag.
    assert r'\pos(1,1)' not in text and '＼pos(1,1)' in text
    # Without a second line the title moves down to the picture.
    vertical.subtitles(tmp_path, (1920, 1080), 10, title='标题')
    only = (tmp_path / 'vertical.ass').read_text(encoding='utf-8')
    assert r'\pos(540,556)' in only and 'Sub,' not in only.split('[Events]')[1]
    # A long title gets a smaller font before its letters are narrowed.
    vertical.subtitles(tmp_path, (1920, 1080), 10, title='W' * 60)
    row = next(r for r in (tmp_path / 'vertical.ass').read_text(encoding='utf-8').splitlines()
               if r.startswith('Dialogue:'))
    assert r'\fs44' in row
    assert vertical.subtitles(tmp_path / 'none', (1920, 1080), 10) == ''


def test_vertical_settings_never_change_the_quick_join_or_the_look():
    fx = effects.normalize({'aspect': 'portrait', 'letterbox': True, 'vertical_title': ' A\nB ',
                            'vertical_sub': 'x' * 200})
    assert fx['aspect'] == 'portrait' and fx['letterbox'] is False
    assert fx['vertical_title'] == 'A B' and len(fx['vertical_sub']) == vertical.SUB_MAX
    assert effects.normalize({'aspect': 'square'})['aspect'] == 'landscape'
    assert effects.normalize({'aspect': 'both', 'letterbox': True})['letterbox'] is True
    assert effects.is_plain({'aspect': 'both', 'vertical_title': 'T'})
    kept = effects.for_event_reel({'aspect': 'both', 'vertical_title': 'T', 'vertical_sub': 'S', 'grade': 'vivid'})
    assert (kept['aspect'], kept['vertical_title'], kept['vertical_sub'], kept['grade']) == ('both', 'T', 'S', 'none')
    assert 'landscape + vertical 9:16' in effects.describe({'aspect': 'both'})


@needs_ffmpeg
def test_a_finished_video_gets_a_vertical_copy_with_its_markers(tmp_path):
    src = red_clip(tmp_path / 'reel.mp4')
    work = tmp_path / 'work'
    video_index.write(src, [{'at': 1, 'kind': 'kill', 'weapon': 'ak47'}],
                      cuts=[{'at': 1.0, 'kind': 'cut', 'tail': {'file': 'take.mp4', 'end': 1, 'limit': 2}}])
    assert video_index.relocate(src, src, work)
    out = tmp_path / 'vertical.mp4'
    vertical.convert(src, out, work, ComposeSettings(ffmpeg=FFMPEG), title='Test 高光', sub='Dust2')
    info = probe(out, FFMPEG)
    assert (info.width, info.height) == (1080, 1920) and abs(info.duration - 2) < .2 and has_audio(out)
    rgb = frame(out)
    assert rgb[960, 540].min() > 200                           # the centre of the picture stays in the centre
    inside, above, below = rgb[700, 60], rgb[300, 60], rgb[1700, 60]
    assert inside[0] > 200 and inside[1] < 60                  # the picture itself, unchanged
    assert above[0] < inside[0] - 25 and below[0] < inside[0] - 25   # a darker copy fills the rest
    assert rgb[490:560, 240:840].min(axis=2).max() > 200       # white title text above the picture
    data = video_index.read_data(out)
    assert data['events'] == [{'at': 1.0, 'kind': 'kill', 'weapon': 'ak47'}]
    # The copy cannot be extended from the landscape recordings.
    assert data['cuts'] == [{'at': 1.0, 'kind': 'cut'}]


@needs_ffmpeg
@pytest.mark.parametrize('aspect', ['portrait', 'both'])
def test_effect_reels_make_the_vertical_video_from_the_same_picture_and_sound(tmp_path, aspect):
    clip = red_clip(tmp_path / 'clip.mp4', (640, 360), 3)
    song = tmp_path / 'song.wav'
    ffmpeg('-f', 'lavfi', '-i', 'sine=frequency=660:duration=6', song)
    out, other = tmp_path / 'reel.mp4', tmp_path / 'reel 竖屏.mp4'
    fx = {'music': str(song), 'lyrics': '[00:00.50]Clear skies | 晴空万里', 'aspect': aspect, 'letterbox': True}
    effects.build([effects.Moment(clip, 0, 3, [1.0])], fx, out, tmp_path / 'mix', (640, 360), 24,
                  ComposeSettings(ffmpeg=FFMPEG), title='m0NESY 高光集锦',
                  vertical_out=other if aspect == 'both' else None)
    portrait = out if aspect == 'portrait' else other
    info = probe(portrait, FFMPEG)
    assert (info.width, info.height) == (1080, 1920) and has_audio(portrait)
    rgb = frame(portrait, 1.5)
    assert rgb[1320:1430, 200:880].min(axis=2).max() > 200      # the lyrics below the picture
    assert rgb[460:560, 200:880].min(axis=2).max() > 200        # the default title is the reel's name
    assert video_index.read_data(portrait)['cuts'] == []                    # one moment: no cut points
    if aspect == 'both':
        landscape = probe(out, FFMPEG)
        assert (landscape.width, landscape.height) == (640, 360)
        assert video_index.read_data(out)['events'] == video_index.read_data(other)['events']
    else:
        assert not other.exists()


@needs_ffmpeg
@pytest.mark.parametrize('aspect', ['portrait', 'both'])
def test_quick_join_reels_get_the_vertical_file_and_report_it(tmp_path, capsys, aspect):
    cfg = Config(output_dir=tmp_path / 'output')
    cfg.compose.ffmpeg = FFMPEG
    folder = reel.pipeline.videos_dir(cfg)
    folder.mkdir(parents=True)
    final = red_clip(folder / 'Reel.mp4')
    work = reel.pipeline.work_root(cfg)
    video_index.write(final, [{'at': 1, 'kind': 'kill'}])
    video_index.relocate(final, final, work)
    result = reel._formats(cfg, final, {'aspect': aspect, 'vertical_title': '标题'}, 'Reel')
    copy = folder / 'Reel 竖屏.mp4'
    assert copy.is_file() and probe(copy, FFMPEG).height == 1920
    assert video_index.read_data(copy, work)['events'] == [{'at': 1.0, 'kind': 'kill'}]
    printed = capsys.readouterr().out
    if aspect == 'portrait':
        assert result == copy and not final.exists() and f'Done: {copy.resolve()}' in printed
        assert not list((work / video_index.INDEX_DIR).glob('*.json'))[1:]      # the landscape index went too
    else:
        assert result == final and final.exists() and f'Vertical: {copy.resolve()}' in printed
    assert reel._formats(cfg, final, {}, 'Reel') == final                         # landscape: nothing to do


def test_the_app_reports_and_remembers_the_vertical_copy(tmp_path, monkeypatch):
    from povforge import recordings
    from povforge.gui import server
    from test_gui import FakeJob
    job = server.Job()
    for line in ['Vertical: C:/v/Reel 竖屏.mp4', 'Done: C:/v/Reel.mp4']:
        job._take(line)
    assert job.snapshot()['vertical'] == 'C:/v/Reel 竖屏.mp4' and job.snapshot()['result'] == 'C:/v/Reel.mp4'

    monkeypatch.setenv('POVFORGE_STATE', str(tmp_path / 'state'))
    monkeypatch.setattr(recordings, 'read_duration', lambda p: 20)
    fake = FakeJob()
    prefs = {'output': str(tmp_path), 'record_fps': 60}
    monkeypatch.setattr(server, '_known_demos', lambda: {'x.dem': {'map': 'Dust2'}})
    q = server.Queue(fake, prefs, store=tmp_path / 'queue.json')
    item = q.add_reel('Reel', [{'demo': 'x.dem', 'steamid': 'a', 'round': 1, 'name': 'Alice'}], 'Dust2',
                      {'aspect': 'both'})
    video, copy = tmp_path / 'Reel.mp4', tmp_path / 'Reel 竖屏.mp4'
    video.write_bytes(b'video')
    copy.write_bytes(b'copy')
    fake.snapshot = lambda: {'state': 'done', 'item': item['id'], 'result': str(video), 'vertical': str(copy),
                             'highlights': '', 'cover': '', 'description': '', 'title': '', 'error': '', 'elapsed': 80}
    fake.state = 'done'
    fake.on_finish()
    rows = {Path(r['path']).name: r for r in recordings.list_videos(server.app_dir(), prefs)['items']}
    assert rows['Reel 竖屏.mp4']['players'] == ['Alice'] and rows['Reel 竖屏.mp4']['name'] == 'Reel 竖屏'
    assert rows['Reel 竖屏.mp4']['maps'] == ['Dust2'] and rows['Reel 竖屏.mp4']['mode'] == 'kills'
    assert 'Reel.mp4' in rows
    saved = json.loads((tmp_path / 'queue.json').read_text(encoding='utf-8'))
    assert saved['items'][0]['vertical'] == str(copy)
    from povforge import queue_store
    assert queue_store.load(tmp_path / 'queue.json')[0][0]['vertical'] == str(copy)


def test_the_editor_format_option_is_checked():
    from povforge.gui.movie_editor import MovieEditor
    assert MovieEditor._portrait({}) is None and MovieEditor._portrait({'aspect': 'landscape'}) is None
    assert MovieEditor._portrait({'aspect': 'portrait', 'vertical_title': 'A\nB'}) == {'title': 'A B', 'sub': '',
                                                                                        'layout': 'full'}
    assert MovieEditor._portrait({'aspect': 'portrait', 'vertical_layout': 'zoom'})['layout'] == 'zoom'
    assert MovieEditor._portrait({'aspect': 'portrait', 'vertical_layout': 'tilted'})['layout'] == 'full'
    with pytest.raises(ValueError):
        MovieEditor._portrait({'aspect': 'square'})


@needs_ffmpeg
def test_the_cut_editor_exports_and_previews_vertical_movies_with_lyrics_below(tmp_path):
    from povforge import movie_edit
    clip = red_clip(tmp_path / 'clean.mp4', (640, 360), 4)
    song = tmp_path / 'song.wav'
    ffmpeg('-f', 'lavfi', '-i', 'sine=frequency=660:duration=6', song)
    tracks = [{'path': song, 'at': 0, 'lyrics': '[00:00.50]Clear skies | 晴空万里'}]
    out, preview = tmp_path / 'edited.mp4', tmp_path / 'preview.mp4'
    movie_edit.render(clip, out, tmp_path / 'work', FFMPEG, tracks=tracks, portrait={'title': '标题', 'sub': ''})
    movie_edit.render(clip, preview, tmp_path / 'work', FFMPEG, tracks=tracks, preview_at=2,
                      portrait={'title': '标题', 'sub': ''})
    for path, at in ((out, 1.5), (preview, 1.0)):
        info = probe(path, FFMPEG)
        assert (info.width, info.height) == (1080, 1920)
        rgb = frame(path, at)
        assert rgb[1320:1430, 200:880].min(axis=2).max() > 200     # lyrics below the picture
        assert rgb[520:600, 300:780].min(axis=2).max() > 200       # the title above it
        assert rgb[700:760, 40:80].min(axis=2).max() < 120         # and no lyrics over the picture


def test_the_zoomed_layout_places_the_square_radar_and_kill_feed():
    parts = vertical.zoom_parts((1920, 1080), (5, 4, 389, 292))
    assert parts['square'] == (420, 0, 1080, 1080) and parts['square_at'] == (0, 420, 1080, 1080)
    assert parts['radar_at'] == (30, 180, 298, 224)
    x, y, w, h = parts['kill_at']
    assert x + w == 1050 and h <= 224 and x > 30 + 298                # beside the radar, inside the margin
    alone = vertical.zoom_parts((1920, 1080), None)
    assert 'radar' not in alone and alone['kill_at'][0] * 2 + alone['kill_at'][2] == 1080   # centred
    flt = vertical.graph((1920, 1080), layout='zoom', radar=(5, 4, 389, 292))
    assert 'crop=1080:1080:420:0' in flt and 'crop=389:292:5:4' in flt and 'overlay=0:420' in flt
    assert 'overlay=30:180' in flt and flt.endswith('[vertical]') and 'drawbox' in flt
    assert 'crop=389' not in vertical.graph((1920, 1080), layout='zoom')
    assert vertical.zoom_parts((1280, 720), None)['square'] == (280, 0, 720, 720)


def test_texts_move_with_the_zoomed_layout(tmp_path):
    lines = [Line(1, 3, Cue(1000, 'Clear skies', '晴空万里'))]
    vertical.subtitles(tmp_path, (1920, 1080), 10, title='标题', sub='Dust2', lines=lines, layout='zoom')
    rows = [r for r in (tmp_path / 'vertical.ass').read_text(encoding='utf-8').splitlines() if r.startswith('Dialogue:')]
    assert r'\pos(540,78)' in rows[0] and r'\pos(540,148)' in rows[1]       # above the radar row
    assert r'\pos(540,1570)' in rows[2] and r'\pos(540,1628)' in rows[3]   # below the square


def radar_clip(path, *, radar=True, size=(960, 540), seconds=6):
    """Noise that changes every frame, with a still radar panel in the corner from 1.5 s on."""
    w, h = size
    s = w / 960
    box = f'x={round(3 * s)}:y={round(2 * s)}:w={round(194 * s)}:h={round(146 * s)}'
    panel = (rf',drawbox={box}:color=0x2d1e3a:t=fill:enable=gte(t\,1.5),'
             rf'drawbox={box}:color=0x8a78a0:t={round(2 * s)}:enable=gte(t\,1.5)') if radar else ''
    ffmpeg('-f', 'lavfi', '-i', f'color=c=gray:s={w}x{h}:r=24:d={seconds}',
           '-vf', f'noise=alls=40:allf=t{panel}', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', path)
    return path


@needs_ffmpeg
def test_the_radar_is_found_by_its_still_frame_lines(tmp_path):
    found = vertical.find_radar(radar_clip(tmp_path / 'radar.mp4'), FFMPEG, (960, 540), 6)
    assert found is not None
    x, y, w, h = found
    assert abs(x - 2) <= 3 and abs(y - 1) <= 3 and abs(w - 198) <= 6 and abs(h - 150) <= 6, found
    assert vertical.find_radar(radar_clip(tmp_path / 'plain.mp4', radar=False), FFMPEG, (960, 540), 6) is None


@needs_ffmpeg
def test_a_zoomed_copy_moves_the_radar_above_the_square(tmp_path):
    src = radar_clip(tmp_path / 'reel.mp4', size=(1920, 1080))
    work = tmp_path / 'work'
    out = tmp_path / 'zoom.mp4'
    vertical.convert(src, out, work, ComposeSettings(ffmpeg=FFMPEG), title='标题', layout='zoom')
    info = probe(out, FFMPEG)
    assert (info.width, info.height) == (1080, 1920)
    rgb = frame(out, 4.0)
    x, y, w, h = vertical.zoom_parts((1920, 1080), (5, 3, 396, 300))['radar_at']
    inside = rgb[y + h // 2 - 10:y + h // 2 + 10, x + w // 2 - 10:x + w // 2 + 10].reshape(-1, 3).mean(axis=0)
    assert inside[2] > inside[1] + 8 and inside.mean() < 80, inside    # the dark purple panel, moved up
    assert abs(rgb[960, 540].mean() - 128) < 50                          # the grey square around the crosshair
