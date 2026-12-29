import shutil
import subprocess
from types import SimpleNamespace

import pytest

from povforge import video_index
from povforge.media import VideoInfo, probe


def test_legacy_round_and_replay_starts_are_cuts_but_frags_are_not(tmp_path, monkeypatch):
    from povforge import cut_review
    movie = tmp_path / 'highlights.mp4'
    movie.write_bytes(b'movie')
    events = [{'kind': kind, 'at': at} for kind, at in
              [('round', 0), ('kill', 1.5), ('round', 2), ('death', 3), ('replay', 3.5)]]
    video_index.write(movie, events)
    monkeypatch.setattr(cut_review, 'probe', lambda *a, **kw: VideoInfo(64, 48, 5, 50, 10))
    data = cut_review.describe(movie, tmp_path, 'ffmpeg')
    assert data['source'] == 'events'
    assert [c['at'] for c in data['cuts']] == [2, 3.5]
    assert all(c['max_delta'] == 0 for c in data['cuts'])
    assert [c['min_delta'] for c in data['cuts']] == [-1.9, -1.4]
    assert cut_review.shifted_cuts(movie, tmp_path, 1.2, 'ffmpeg')[0]['at'] == 1.2


def test_edits_validate_on_frame_boundaries_and_never_consume_the_next_shot(tmp_path, monkeypatch):
    from povforge import cut_review
    movie = tmp_path / 'imported.mp4'
    movie.write_bytes(b'preserve me')
    monkeypatch.setattr(cut_review, 'probe', lambda *a, **kw: VideoInfo(64, 48, 5, 50, 10))
    for changes in ([{'at': 2, 'delta': .3}], [{'at': 2, 'delta': -2.1}],
                    [{'at': 2, 'delta': -.5}, {'at': 2.01, 'delta': 0}],
                    [{'at': float('nan'), 'delta': -.5}], [{'at': 6, 'delta': -.2}]):
        with pytest.raises(ValueError):
            cut_review.render(movie, tmp_path / 'new.mp4', tmp_path / 'work', 'ffmpeg', changes)
    with pytest.raises(ValueError):
        cut_review.render(movie, movie, tmp_path, 'ffmpeg', [])
    assert movie.read_bytes() == b'preserve me'
    assert not (tmp_path / 'new.mp4').exists()


def test_new_join_manifest_uses_exact_midpoint_of_each_rendered_transition():
    from povforge import cut_review
    marks = [[], [{'at':0,'kind':'round','round':2}], [{'at':0,'kind':'replay'}]]
    cuts = cut_review.joins([2.5, 6, 4], marks, [.4, .3])
    assert [r['at'] for r in cuts] == pytest.approx([2.3, 7.95])
    assert cuts[0]['round'] == 2 and cuts[0]['kind'] == 'transition'


def test_clean_game_stem_gets_real_sound_from_a_raw_extension():
    from povforge.cut_review import _audio_map
    tracks = [{}, {'handler_name':'PovForge Original Game Audio'}]
    assert _audio_map(tracks, [{}], raw=True) == [0,0]
    assert _audio_map(tracks, tracks, raw=False) == [0,1]
    assert _audio_map(tracks, [], raw=True) == [None,None]


def test_reopened_shortened_shot_can_extend_only_to_its_first_discarded_game_event():
    from povforge import cut_review
    info = VideoInfo(64, 48, 5, 50, 10)
    cuts = {20: {'at': 2, 'tail': {'end': 7, 'limit': 9.5, 'counter': 3, 'fade': .1}}}
    events = [{'at': t, 'kind': 'kill'} for t in (.3, 1.4, 1.9)]
    deltas = {20: -10}
    rows, mapped = cut_review._remap({'events': events}, cuts, cut_review._EditClock(deltas), deltas, info, 0, 40)
    assert [e['at'] for e in rows] == pytest.approx([.3])
    tail = mapped[0]['tail']
    assert tail['end'] == 6 and tail['limit'] == pytest.approx(6.4)
    assert tail['counter'] == 1 and not tail.get('fade')


def test_counter_tail_ignores_invalid_positions_and_preserves_old_indexes():
    from povforge import cut_review
    info = VideoInfo(1920, 1080, 5, 50, 10)
    for pos in (None, [1, 2], [True, 1, 1], [1, 2, 0], [1, float('nan'), 900],
                ['0:bad', 20, 810], [-1, 20, 810], [2000, 300, 900], [1, 2, float('inf')], [1, 2, 1081]):
        tail = {'counter': 3}
        if pos is not None:
            tail['counter_position'] = pos
        cuts, _ = cut_review._points({'cuts': [{'at': 2, 'tail': tail}]}, info)
        assert cuts[20]['tail'] == {'counter': 3}


def test_trim_keeps_a_round_marker_exactly_on_a_fractional_cut():
    from povforge import cut_review
    info = VideoInfo(64, 48, 5, 300, 60)
    # 123 / 60 * 60 evaluates to 122.99999999999999.
    data = {'events':[{'at':123/60, 'kind':'round'}, {'at':122.99/60, 'kind':'kill'}]}
    deltas = {123:-12}
    events, _ = cut_review._remap(data, {}, cut_review._EditClock(deltas), deltas, info, 0, 288)
    assert events == [{'at':111/60, 'kind':'round'}]


def test_changed_extension_source_during_encoding_is_not_published(tmp_path, monkeypatch):
    from povforge import cut_review
    movie, target = tmp_path / 'movie.mp4', tmp_path / 'edited.mp4'
    movie.write_bytes(b'original')
    work = tmp_path / 'work'
    work.mkdir()
    raw = work / 'raw.mp4'
    raw.write_bytes(b'unchanged')
    tail = {'file':'raw.mp4', 'key':video_index.file_key(raw, raw.stat()), 'end':1, 'limit':3}
    video_index.write(movie, [], cuts=[{'at':1, 'tail':tail}])
    monkeypatch.setattr(cut_review, 'probe', lambda *a, **k: VideoInfo(64, 48, 5, 50, 10))

    def encode(source, out, *args):
        raw.write_bytes(b'replaced')
        out.write_bytes(b'partial')

    monkeypatch.setattr(cut_review, '_encode_spans', encode)
    with pytest.raises(ValueError, match='source recording'):
        cut_review.render(movie, target, work, 'ffmpeg', [{'at':1, 'delta':.2}])
    assert not target.exists() and not video_index.sidecar(target).exists()


@pytest.mark.parametrize('existing', ['video', 'index', 'race'])
def test_cut_export_never_overwrites_another_movie_or_its_index(tmp_path, monkeypatch, existing):
    from povforge import cut_review
    source = tmp_path / 'movie.mp4'
    target = tmp_path / 'edited.mp4'
    source.write_bytes(b'original')
    idx = video_index.sidecar(target)
    monkeypatch.setattr(cut_review, 'probe', lambda *args, **kwargs: VideoInfo(64, 48, 4, 40, 10))
    if existing == 'race':
        write = video_index.write

        def concurrent(*args, **kwargs):
            target.write_bytes(b'other')
            return write(*args, **kwargs)

        monkeypatch.setattr(video_index, 'write', concurrent)
    else:
        (target if existing == 'video' else idx).write_bytes(b'other')
    with pytest.raises(FileExistsError):
        cut_review.render(source, target, tmp_path / 'work', 'ffmpeg', [{'at':1, 'delta':0}])
    assert source.read_bytes() == b'original'
    if existing == 'index':
        assert idx.read_bytes() == b'other' and not target.exists()
    else:
        assert target.read_bytes() == b'other' and not idx.exists()


@pytest.mark.skipif(shutil.which('ffmpeg') is None, reason='requires FFmpeg')
def test_counter_extension_stays_in_padded_game_picture(tmp_path):
    from povforge import cut_review, effects, reel
    from povforge.config import Config
    cfg = Config(output_dir=tmp_path)
    cfg.record.width, cfg.record.height, cfg.record.fps = 320, 180, 10
    cfg.compose.preset = 'ultrafast'
    work = reel.pipeline.work_root(cfg)
    raw = work / 'match' / 'clips' / 'clip.mp4'
    raw.parent.mkdir(parents=True)
    (raw.parent.parent / 'record-quality.json').write_text('{"look":{"game":[1280,960],"fit":"pad"}}')
    _run('ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=black:s=320x180:r=10:d=3',
         '-c:v', 'libx264', str(raw))
    order = [(raw, 0, 1, [.3]), (raw, 2, 3, [])]
    movie = reel._with_effects(cfg, 'counter', order, effects.normalize({'kill_counter': True}))
    extended = tmp_path / 'extended.mp4'
    cut_review.render(movie, extended, work, 'ffmpeg', [{'at': 1, 'delta': .4}])
    for t in (.8, 1.2):
        frame = _run('ffmpeg', '-v', 'error', '-ss', str(t), '-i', str(extended), '-frames:v', '1',
                     '-pix_fmt', 'gray', '-f', 'rawvideo', '-')
        xs = [i % 320 for i, value in enumerate(frame) if value > 120]
        assert xs and (min(xs) + max(xs)) / 2 == pytest.approx(40 + 320 * .112, abs=2)
    tail = video_index.read_data(extended, work)['cuts'][0]['tail']
    assert tail['counter_position'] == pytest.approx([75.84, 61.2, 180])


def test_every_selected_file_inspection_and_decoder_uses_the_local_input_policy(tmp_path, monkeypatch):
    from povforge import cut_review
    from povforge.media import LOCAL_INPUT
    calls = []
    def record(cmd, **options):
        calls.append(cmd)
        return SimpleNamespace(stdout=b'{"streams":[{"width":80,"height":60,"nb_frames":"60","avg_frame_rate":"30/1"}],"format":{"duration":"2"}}', stderr='')
    monkeypatch.setattr(subprocess, 'run', record)
    movie = tmp_path / 'ordinary.mp4'
    info = cut_review._clock(movie, 'ffmpeg')
    cut_review.detect(movie, tmp_path, 'ffmpeg')
    cut_review._tracks(movie, 'ffmpeg')
    cut_review._encode_piece(cut_review.Span(movie, 0, 20), 0, 20, tmp_path/'part.mov', info, [], 'ffmpeg', 0)
    for cmd in calls:
        i = cmd.index('-protocol_whitelist')
        assert tuple(cmd[i:i+len(LOCAL_INPUT)]) == LOCAL_INPUT
        assert (cmd.index(str(movie)) > i)


def test_manual_annotations_on_a_copy_leave_the_original_index_independent(tmp_path, monkeypatch):
    from povforge import cut_review
    movie, annotated, work = tmp_path/'movie.mp4', tmp_path/'annotated.mp4', tmp_path/'work'
    movie.write_bytes(b'movie')
    video_index.write(movie, [{'at':2,'kind':'kill'}])
    video_index.relocate(movie, movie, work)
    monkeypatch.setattr(cut_review, 'probe', lambda *args, **kwargs: VideoInfo(64, 48, 4, 40, 10))
    cut_review.render(movie, annotated, work, 'ffmpeg', [{'at':1.5,'delta':0}])
    assert video_index.relocate(annotated, annotated, work)
    assert cut_review.describe(movie, work, 'ffmpeg')['cuts'] == []
    assert [r['at'] for r in cut_review.describe(annotated, work, 'ffmpeg')['cuts']] == [1.5]


def _run(*args):
    return subprocess.run(args, capture_output=True, check=True).stdout


def _tone_movie(path, seconds=4):
    # First two seconds are red, remaining footage blue; the tone is present throughout.
    _run('ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
         'color=red:s=80x60:r=10,drawbox=color=blue:t=fill:enable=gte(t\\,2)',
         '-f', 'lavfi', '-i', 'sine=frequency=660:sample_rate=48000', '-t', str(seconds),
         '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', str(path))


def _pixel(path, at):
    return tuple(_run('ffmpeg', '-v', 'error', '-ss', str(at), '-i', str(path), '-frames:v', '1',
                      '-vf', 'scale=1:1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-')[:3])


@pytest.mark.skipif(shutil.which('ffmpeg') is None, reason='requires FFmpeg')
def test_export_and_preview_render_the_same_edit_and_preserve_audio_and_index(tmp_path):
    from povforge import cut_review
    work = tmp_path / 'work'
    movie = tmp_path / 'original.mp4'
    _tone_movie(movie, 7)
    events = [{'at': 1.1, 'kind': 'kill'}, {'at': 1.8, 'kind': 'kill'}, {'at': 2, 'kind': 'round'},
              {'at': 3.5, 'kind': 'kill'}, {'at': 5, 'kind': 'replay'}, {'at': 6, 'kind': 'death'}]
    video_index.write(movie, events, cuts=[{'at': 2}, {'at': 5}])
    edits = [{'at': 2, 'delta': -.5}, {'at': 5, 'delta': -.2}]
    out, preview = tmp_path / 'edited.mp4', tmp_path / 'preview.mp4'
    rows = cut_review.render(movie, out, work, 'ffmpeg', edits)
    assert probe(out).frames == 63
    assert [round(e['at'], 3) for e in rows] == [1.1, 1.5, 3, 4.3, 5.3]
    assert [c['at'] for c in cut_review.describe(out, work, 'ffmpeg')['cuts']] == [1.5, 4.3]
    assert _pixel(out, 1.4)[0] > 220 and _pixel(out, 1.5)[2] > 220
    cut_review.render(movie, preview, work, 'ffmpeg', edits, preview_at=5)
    assert probe(preview).frames == 40
    assert _pixel(preview, 2.0) == _pixel(out, 4.3)
    samples = _run('ffmpeg', '-v', 'error', '-i', str(preview), '-map', '0:a', '-f', 's16le', '-')
    assert len(samples) >= 380000 and max(samples) > 200
    window = work / 'audition.mp4'
    cut_review.render(movie, window, work, 'ffmpeg', edits, output_range=(1.4, 1.7))
    assert probe(window).frames == 3
    assert _pixel(window, 0)[0] > 220 and _pixel(window, .1)[2] > 220
    assert video_index.read(window, work)[0]['at'] == pytest.approx(.1)
    assert video_index.sidecar(window).is_file()


@pytest.mark.skipif(shutil.which('ffmpeg') is None, reason='requires FFmpeg')
def test_plain_reel_extension_requires_the_unchanged_captured_source(tmp_path):
    from povforge import cut_review
    movie, work = tmp_path / 'movie.mp4', tmp_path / '工作文件'
    folder = work / 'match' / 'clips'
    folder.mkdir(parents=True)
    raw = folder / 'clip_000.mp4'
    _tone_movie(movie)
    _tone_movie(raw, 5)
    order = [(raw, 0, 1, []), (raw, 2, 4, [])]
    cuts = cut_review.reel_cuts(order, [2, 2], [], work, 'ffmpeg')
    video_index.write(movie, [], cuts=cuts)
    assert cut_review.describe(movie, work, 'ffmpeg')['cuts'][0]['max_delta'] >= .5
    out = tmp_path / 'extended.mp4'
    cut_review.render(movie, out, work, 'ffmpeg', [{'at': 2, 'delta': .5}])
    assert probe(out).frames == 45
    assert _pixel(out, 2.3)[0] > 190 and _pixel(out, 2.5)[2] > 220
    raw.write_bytes(b'changed capture')
    assert cut_review.describe(movie, work, 'ffmpeg')['cuts'][0]['max_delta'] == 0
    with pytest.raises(ValueError):
        cut_review.render(movie, tmp_path / 'bad.mp4', work, 'ffmpeg', [{'at': 2, 'delta': .5}])


@pytest.mark.skipif(shutil.which('ffmpeg') is None, reason='requires FFmpeg')
def test_old_unindexed_picture_can_find_real_scene_changes_on_request(tmp_path):
    from povforge import cut_review
    movie = tmp_path / 'old clip.mp4'
    _tone_movie(movie)
    assert cut_review.describe(movie, tmp_path, 'ffmpeg')['cuts'] == []
    suggested = cut_review.detect(movie, tmp_path, 'ffmpeg')
    assert [p['at'] for p in suggested] == [2.0]
    assert all(p['kind'] == 'scene' and p['max_delta'] == 0 for p in suggested)


@pytest.mark.skipif(shutil.which('ffmpeg') is None, reason='requires FFmpeg')
def test_frame_accurate_144fps_edits_keep_both_tagged_audio_streams(tmp_path):
    from povforge import cut_review
    movie, output = tmp_path / 'stems.mp4', tmp_path / 'edited.mp4'
    _run('ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
         'nullsrc=s=80x64:r=144,geq=lum=if(mod(N\\,2)\\,210\\,30):cb=128:cr=128',
         '-f', 'lavfi', '-i', 'sine=frequency=440', '-f', 'lavfi', '-i', 'sine=frequency=880',
         '-t', '2', '-map', '0:v', '-map', '1:a', '-map', '2:a', '-c:v', 'libx264', '-c:a', 'aac',
         '-metadata:s:a:1', 'handler_name=PovForge Original Game Audio', str(movie))
    edits = [{'at': f / 144, 'delta': -1 / 144} for f in (50, 100, 150, 200, 250)]
    cut_review.render(movie, output, tmp_path / 'work', 'ffmpeg', edits)
    result = probe(output)
    assert result.frames == 288 - len(edits)
    assert abs(result.fps - 144) < .05
    def luma(path):
        samples = _run('ffmpeg','-v','error','-i',str(path),'-map','0:v:0','-vf','scale=1:1',
                       '-fps_mode','passthrough','-pix_fmt','gray','-f','rawvideo','-')
        return [v > 100 for v in samples]
    old = luma(movie)
    excluded = {49, 99, 149, 199, 249}
    assert luma(output) == [v for i, v in enumerate(old) if i not in excluded]
    tags = cut_review._tracks(output, 'ffmpeg')
    assert len(tags) == 2 and tags[1]['handler_name'] == 'PovForge Original Game Audio' and not tags[1]['default']
    assert [round(c['at'] * 144) for c in cut_review.describe(output, tmp_path / 'work', 'ffmpeg')['cuts']] == [49,98,147,196,245]


@pytest.mark.skipif(shutil.which('ffmpeg') is None, reason='requires FFmpeg')
def test_counter_reel_publishes_a_real_join_with_a_compatible_outgoing_tail(tmp_path):
    from povforge import cut_review, effects
    from povforge.compose import ComposeSettings
    work, out = tmp_path/'工作文件', tmp_path/'reel.mp4'
    folder = work/'match'/'clips'
    folder.mkdir(parents=True)
    raw = folder/'clip_000.mp4'
    _tone_movie(raw, 5)
    first = effects.Moment(raw, 0, 1, [.3], events=[{'at':.3,'kind':'kill'}])
    second = effects.Moment(raw, 2, 4, [1], events=[{'at':1,'kind':'kill'}])
    effects.build([first, second], {'kill_counter':True}, out, work/'assembly', (80,60), 10,
                  ComposeSettings(preset='ultrafast'), source_root=work, source_events={str(raw):[.3,1.7,3]})
    assert video_index.relocate(out, out, work)
    data = cut_review.describe(out, work, 'ffmpeg')
    assert data['source'] == 'recorded'
    assert [(p['at'], p['max_delta']) for p in data['cuts']] == [(1, .7)]
    longer = tmp_path/'longer.mp4'
    cut_review.render(out, longer, work, 'ffmpeg', [{'at':1,'delta':.4}])
    assert _pixel(longer, 1.2)[0] > 200 and _pixel(longer, 1.4)[2] > 200
    assert [r['at'] for r in video_index.read(longer, work) if r['kind']=='kill'] == pytest.approx([.3,2.4])
