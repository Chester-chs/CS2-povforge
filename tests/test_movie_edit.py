import json
import math
import shutil
import subprocess
import wave

import numpy as np
import pytest
from PIL import Image

from povforge import movie_edit
from povforge.media import ffprobe_for, probe


FFMPEG = shutil.which('ffmpeg')
needs_ffmpeg = pytest.mark.skipif(not FFMPEG, reason='FFmpeg required')


def ffmpeg(*args):
    return subprocess.run([FFMPEG, '-v', 'error', '-nostdin', *map(str, args)],
                          capture_output=True, check=True).stdout


def tone(path, parts):
    rate = 12000
    samples = [np.sin(2 * math.pi * hz * np.arange(round(rate * length)) / rate) for hz, length in parts]
    with wave.open(str(path), 'wb') as output:
        output.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        output.writeframes((np.concatenate(samples) * 4000).astype('<i2').tobytes())
    return path


def audio(path, stream=0):
    raw = ffmpeg('-i', path, '-map', f'0:a:{stream}', '-ar', 12000, '-ac', 1, '-f', 'f32le', 'pipe:1')
    return np.frombuffer(raw, dtype='<f4')


def amplitude(samples, at, hz):
    segment = samples[round(at * 12000):round(at * 12000) + 1800]
    window = np.hanning(len(segment))
    wavelet = np.exp(-2j * math.pi * hz * np.arange(len(segment)) / 12000)
    return 2 * abs(np.dot(segment * window, wavelet)) / window.sum()


def frame(path, at):
    raw = ffmpeg('-ss', at, '-i', path, '-frames:v', 1, '-f', 'rawvideo', '-pix_fmt', 'rgb24', 'pipe:1')
    return np.frombuffer(raw, dtype=np.uint8).reshape(90, 160, 3)


@needs_ffmpeg
def test_intro_playlist_and_fast_preview_have_the_same_game_sound_and_switch(tmp_path):
    source = tmp_path / "对局 'A'.mp4"
    ffmpeg('-f', 'lavfi', '-i', 'color=blue:s=160x90:r=20:d=5',
           '-f', 'lavfi', '-i', 'sine=frequency=300:duration=5',
           '-c:v', 'libx264', '-c:a', 'aac', '-pix_fmt', 'yuv420p', source)
    contents = source.read_bytes()
    image = tmp_path / '战绩.png'
    Image.new('RGB', (80, 80), 'red').save(image)
    first = tone(tmp_path / 'opening.wav', [(600, 2.4)])
    second = tone(tmp_path / '换歌.wav', [(800, .5), (1100, 1.5)])
    kwargs = dict(image=image, intro_seconds=1, game_volume=.6, tracks=[
        {'path': first, 'at': 0, 'volume': .4},
        {'path': second, 'at': 3.5, 'offset': .5, 'volume': .5}])
    final = tmp_path / '成片.mp4'
    preview = tmp_path / '试听.mp4'
    movie_edit.render(source, final, tmp_path / 'work', FFMPEG, **kwargs)
    movie_edit.render(source, preview, tmp_path / 'work', FFMPEG, preview_at=3.5, **kwargs)
    assert probe(final, FFMPEG).frames == 120
    assert probe(preview, FFMPEG).frames == 80
    assert source.read_bytes() == contents
    assert frame(final, .3)[45, 80, 0] > 200
    assert frame(final, .3)[45, 1].max() < 15  # square screenshot stays square
    assert frame(final, 1.0)[45, 80, 2] > 200
    full, sample = audio(final), audio(preview)
    assert amplitude(full, .3, 600) > .03
    assert amplitude(full, .3, 300) < .002  # game starts after the picture
    for at, present, absent in [(1.8, 600, 1100), (2.8, 300, 600),
                                (3.7, 1100, 800), (5.15, 300, 1100)]:
        assert amplitude(full, at, present) > .025
        assert amplitude(full, at, absent) < .002
        assert amplitude(sample, at - 1.5, present) == pytest.approx(amplitude(full, at, present), abs=.005)
    assert amplitude(full, 3.7, 300) > .035  # original audible under second song
    assert movie_edit.audio_duration(second, FFMPEG) == pytest.approx(2)
    assert list((tmp_path / 'work').iterdir()) == []


@needs_ffmpeg
def test_no_original_audio_and_track_beginning_after_preview(tmp_path):
    clip = tmp_path / 'silent.mp4'
    ffmpeg('-f', 'lavfi', '-i', 'color=s=64x48:r=15:d=4', '-c:v', 'libx264', clip)
    track = tone(tmp_path / 'later.wav', [(940, 1)])
    final, preview = tmp_path / 'full.mp4', tmp_path / 'early.mp4'
    options = dict(tracks=[{'path': track, 'at': 3.0}], game_volume=0)
    movie_edit.render(clip, final, tmp_path / 'work', FFMPEG, **options)
    movie_edit.render(clip, preview, tmp_path / 'work', FFMPEG, preview_at=0, **options)
    assert probe(final, FFMPEG).frames == 60
    assert probe(preview, FFMPEG).frames == 30
    assert np.max(np.abs(audio(preview))) < .001
    assert amplitude(audio(final), 3.2, 940) > .05


@needs_ffmpeg
def test_errors_do_not_replace_input_or_existing_output_and_timeline_is_validated(tmp_path):
    clip = tmp_path / 'original.mp4'
    ffmpeg('-f', 'lavfi', '-i', 'color=s=64x48:r=24:d=1', '-c:v', 'libx264', clip)
    output = tmp_path / 'export.mp4'
    output.write_bytes(b'existing')
    with pytest.raises((ValueError, FileExistsError)):
        movie_edit.render(clip, clip, tmp_path, FFMPEG)
    with pytest.raises(FileExistsError):
        movie_edit.render(clip, output, tmp_path, FFMPEG)
    assert output.read_bytes() == b'existing'
    track = tone(tmp_path / 'short.wav', [(440, .4)])
    for tracks in ([{'path': track, 'at': .6}, {'path': track, 'at': .1}],
                   [{'path': track, 'offset': .5}], [{'path': track, 'at': float('nan')}],
                   [{'path': track, 'at': 1}], [{'path': track, 'volume': -1}]):
        with pytest.raises(ValueError):
            movie_edit.render(clip, tmp_path / 'unused.mp4', tmp_path, FFMPEG, tracks=tracks)
    assert not (tmp_path / 'unused.mp4').exists()


def test_frame_rounded_intro_duration():
    assert movie_edit.intro_length(.25, 30) == pytest.approx(8 / 30)
    assert movie_edit.intro_length(.001, 60) == pytest.approx(1 / 60)
    assert movie_edit.intro_length(0, 60) == 0
    with pytest.raises(ValueError):
        movie_edit.intro_length(float('nan'), 30)


@needs_ffmpeg
def test_second_export_uses_the_clean_stem_and_imported_game_audio_starts_after_the_intro(tmp_path):
    source = tmp_path / 'baked.mp4'
    ffmpeg('-f', 'lavfi', '-i', 'color=s=80x60:r=20:d=3', '-f', 'lavfi', '-i', 'sine=frequency=180:duration=3',
           '-c:v', 'libx264', '-c:a', 'aac', source)
    image = tmp_path / 'card.png'
    Image.new('RGB', (80, 60), 'black').save(image)
    clean = tone(tmp_path / '干净原声.wav', [(320, 2)])
    song1 = tone(tmp_path / 'one.wav', [(700, 5)])
    song2 = tone(tmp_path / 'two.wav', [(970, 5)])
    first, second = tmp_path / 'first.mp4', tmp_path / 'second.mp4'
    movie_edit.render(source, first, tmp_path / 'work', FFMPEG, image=image, intro_seconds=.5,
                      tracks=[{'path': song1}], game_source=clean, game_volume=.3)
    assert movie_edit.has_game_stem(first, FFMPEG)
    stem, mix = audio(first, 1), audio(first)
    assert amplitude(stem, .1, 320) < .002 and amplitude(stem, .7, 320) > .08
    assert amplitude(stem, 2.7, 320) < .002
    assert amplitude(stem, .7, 700) < .002
    assert amplitude(mix, .7, 320) == pytest.approx(.3 * amplitude(stem, .7, 320), abs=.004)
    movie_edit.render(first, second, tmp_path / 'work', FFMPEG, tracks=[{'path': song2}])
    remixed = audio(second)
    assert amplitude(remixed, .7, 970) > .06
    assert amplitude(remixed, .7, 320) == pytest.approx(amplitude(stem, .7, 320), abs=.005)
    assert amplitude(remixed, .7, 700) < .002 and amplitude(remixed, .7, 180) < .002
    card_only = tmp_path / 'card-only.mp4'
    movie_edit.render(first, card_only, tmp_path / 'work', FFMPEG, image=image, intro_seconds=.5)
    assert amplitude(audio(card_only), 1.2, 700) == pytest.approx(amplitude(mix, .7, 700), abs=.006)
    assert amplitude(audio(card_only, 1), 1.2, 320) == pytest.approx(amplitude(stem, .7, 320), abs=.006)
    dispositions = json.loads(subprocess.check_output([ffprobe_for(FFMPEG), '-v', 'error', '-select_streams', 'a',
        '-show_entries', 'stream_disposition=default', '-of', 'json', str(second)]))['streams']
    assert [s['disposition']['default'] for s in dispositions] == [1, 0]


@needs_ffmpeg
def test_odd_dimensions_and_preview_that_ends_inside_the_intro(tmp_path):
    source = tmp_path / 'odd.mkv'
    ffmpeg('-f', 'lavfi', '-i', 'testsrc=s=127x95:r=30000/1001:d=1', '-c:v', 'ffv1', source)
    image = tmp_path / 'card.png'
    Image.new('RGB', (80, 100), 'orange').save(image)
    preview = tmp_path / 'just the intro.mp4'
    movie_edit.render(source, preview, tmp_path / 'work', FFMPEG, image=image, intro_seconds=4, preview_at=0)
    info = probe(preview, FFMPEG)
    assert (info.width, info.height) == (126, 94)
    assert info.fps == pytest.approx(30000/1001)
    assert info.frames == 60
    assert np.max(np.abs(audio(preview))) < .001


@needs_ffmpeg
def test_attaching_source_for_cutting_preserves_default_packets_and_can_select_stem_without_new_music(tmp_path):
    source = tmp_path / 'original.mp4'
    ffmpeg('-f', 'lavfi', '-i', 'color=s=80x60:r=20:d=2', '-f', 'lavfi', '-i', 'sine=frequency=180:duration=2',
           '-c:v', 'libx264', '-c:a', 'aac', source)
    clean = tone(tmp_path / 'sound.wav', [(350, 1)])
    attached = tmp_path / 'cut-input.mp4'
    movie_edit.attach_game_source(source, clean, attached, FFMPEG)
    for stream in ('0:v:0', '0:a:0'):
        args = ['-map', stream, '-c', 'copy', '-f', 'hash', 'pipe:1']
        assert ffmpeg('-i', source, *args) == ffmpeg('-i', attached, *args)
    assert movie_edit.has_game_stem(attached, FFMPEG)
    assert probe(source, FFMPEG) == probe(attached, FFMPEG)
    final = tmp_path / 'game only.mp4'
    movie_edit.render(attached, final, tmp_path / 'work', FFMPEG, prefer_game_stem=True)
    selected = audio(final)
    assert amplitude(selected, .35, 350) > .065 and amplitude(selected, .35, 180) < .002
    assert amplitude(selected, 1.35, 350) < .002


@needs_ffmpeg
def test_new_highlight_reel_with_music_already_contains_a_replaceable_soundtrack(tmp_path):
    from povforge import effects
    from povforge.compose import ComposeSettings

    source = tmp_path / 'pov.mp4'
    ffmpeg('-f', 'lavfi', '-i', 'color=s=160x90:r=24:d=2', '-f', 'lavfi', '-i', 'sine=frequency=350:duration=2',
           '-c:v', 'libx264', '-c:a', 'aac', source)
    music = tone(tmp_path / 'old.wav', [(800, 3)])
    fx = effects.normalize({'music': str(music), 'game_audio': 'mute'})
    reel = tmp_path / 'shot.mp4'
    effects.build([effects.Moment(source, 0, 2, [.7])], fx, reel, tmp_path / 'effects', (160, 90), 24,
                  ComposeSettings(ffmpeg=FFMPEG), title='Test')
    assert movie_edit.has_game_stem(reel, FFMPEG)
    mix, stem = audio(reel), audio(reel, 1)
    assert amplitude(mix, .9, 800) > .04 and amplitude(mix, .9, 350) < .002
    assert amplitude(stem, .9, 350) > .06 and amplitude(stem, .9, 800) < .002


@needs_ffmpeg
def test_short_gameplay_slice_keeps_the_full_film_music_clock(tmp_path):
    game_sound = tone(tmp_path / 'section.wav', [(250, .5), (410, 5.5)])
    section = tmp_path / 'gameplay slice.mp4'
    ffmpeg('-f', 'lavfi', '-i', 'color=s=80x60:r=24:d=6', '-i', game_sound,
           '-c:v', 'libx264', '-c:a', 'aac', section)
    picture = tmp_path / 'intro.png'
    Image.new('RGB', (80, 60), 'white').save(picture)
    before = tone(tmp_path / 'before.wav', [(600, .5), (740, 5)])
    after = tone(tmp_path / 'after.wav', [(900, 5)])
    options = dict(image=picture, intro_seconds=3, preview_at=222, source_duration=396,
                   tracks=[{'path': before, 'at': 219}, {'path': after, 'at': 222}])
    preview = tmp_path / 'preview.mp4'
    movie_edit.render(section, preview, tmp_path, FFMPEG, source_start=216.25, **options)
    assert probe(preview, FFMPEG).duration == pytest.approx(4, abs=.05)
    sample = audio(preview)
    assert amplitude(sample, .15, 410) > .05 and amplitude(sample, .15, 250) < .002
    assert amplitude(sample, .15, 740) > .05 and amplitude(sample, .15, 600) < .002
    assert amplitude(sample, 2.2, 900) > .05 and amplitude(sample, 2.2, 740) < .002
    with pytest.raises(ValueError, match='cover'):
        movie_edit.render(section, tmp_path / 'wrong.mp4', tmp_path, FFMPEG, source_start=217.6, **options)
