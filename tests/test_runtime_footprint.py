"""Limits on idle cost, without caching any recording or safety decisions."""
from concurrent.futures import ThreadPoolExecutor
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

from povforge.gui import server


def test_idle_app_and_library_do_not_import_renderers_or_table_engines(tmp_path):
    check = r"""
import sys
before = set(sys.modules)
from povforge import app, cli, effects
from povforge.gui import server
server.App._check_update = lambda self: None
server.screen_size = lambda: (1920, 1080)
instance = server.App()
try:
    server.make_handler(instance)
    assert not instance.busy()
    assert instance._update_waits_for() == ""
    assert server.scan_demos([sys.argv[1]], extract=True)["demos"]
finally:
    instance.agent.close()
    instance.references.close()
heavy = {"numpy", "pyarrow", "pandas", "polars", "demoparser2", "openai", "anthropic",
         "PIL.Image", "onnxruntime", "cv2", "voxlock", "rapidocr"}
assert not (loaded := heavy.intersection(set(sys.modules) - before)), loaded
"""
    (tmp_path / "local.dem").write_bytes(b"PBDEMS2\0")
    env = dict(os.environ, POVFORGE_STATE=str(tmp_path / 'state'), HOME=str(tmp_path), USERPROFILE=str(tmp_path))
    subprocess.run([sys.executable, '-B', '-c', check, str(tmp_path)], env=env, check=True, timeout=90)


def test_recent_log_is_bounded_without_losing_the_recording_result():
    job = server.Job()
    for n in range(2000):
        job._take(f'line {n}')
    assert job.snapshot()["lines"] == [f'line {n}' for n in range(1800, 2000)]
    assert len(job.lines) == 200
    job._take("Recorded r5 (3/4)")
    assert job.snapshot()['recorded'] == [5]
    assert job.snapshot()['step'] == [3, 4]
    job.reset()
    assert not job.lines


def test_inspections_evict_least_recent_and_reopen_from_disk(tmp_path, monkeypatch):
    monkeypatch.setenv('POVFORGE_STATE', str(tmp_path / 'app'))
    monkeypatch.setattr(server, '_inspect_cache', {})
    monkeypatch.setattr(server, '_INSPECT_COUNT', 2)
    calls = []

    def parse(*args, **kwargs):
        calls.append(args)
        return SimpleNamespace(returncode=0, stdout=json.dumps({'rounds': len(calls)}), stderr='')

    monkeypatch.setattr(server.subprocess, 'run', parse)
    sources = [tmp_path / f'{i}.dem' for i in range(3)]
    for src in sources:
        src.write_bytes(b'PBDEMS2\0')
    for i in (0, 1, 0, 2):
        assert server.inspect_isolated(str(sources[i]), tmp_path) == {'rounds': i + 1}
    assert [k[0] for k in server._inspect_cache] == [server._inspection_key(sources[i]) for i in (0, 2)]
    assert server.inspect_isolated(str(sources[1]), tmp_path) == {'rounds': 2}
    assert len(calls) == 3


def test_concurrent_inspections_obey_heap_budget_even_for_one_giant_result(monkeypatch):
    monkeypatch.setattr(server, '_inspect_cache', {})
    row = {"players": [{"name": "abc", "kills": [1, 2, 3]}]}
    size = server._inspection_size(row)
    monkeypatch.setattr(server, '_INSPECT_BYTES', size * 3)
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda i: server._remember_inspection((str(i), (0,)), row), range(100)))
    assert len(server._inspect_cache) == 3
    keys = tuple(server._inspect_cache)
    server._remember_inspection(('large', (0,)), {"raw": 'x' * (size * 4)})
    assert tuple(server._inspect_cache) == keys
    assert all(server._cached_inspection(key) == row for key in keys)
    server._remember_inspection(keys[0], {"raw": 'x' * (size * 4)})
    assert server._cached_inspection(keys[0]) is None
    assert tuple(server._inspect_cache) == keys[1:]


def test_poll_saves_path_lookups_but_processes_restores_and_preflight_are_live(monkeypatch):
    from povforge import hlae, settings_guard, tools

    setup = server.Setup()
    checks = []
    active = set()
    now = [10]
    monkeypatch.setattr(server.time, 'monotonic', lambda: now[0])
    monkeypatch.setattr(hlae, 'find_hlae', lambda _cfg: checks.append(1) or f'tool{len(checks)}')
    monkeypatch.setattr(hlae, 'find_cs2', lambda _cfg: 'game')
    monkeypatch.setattr(tools, 'find_ffmpeg', lambda: 'ffmpeg')
    monkeypatch.setattr(tools, 'bundled_ffmpeg', lambda: True)
    monkeypatch.setattr(hlae, 'running_processes', lambda: set(active))
    monkeypatch.setattr(settings_guard, 'pending', lambda: bool(active))
    first = setup.poll()
    assert first['hlae'] == 'tool1' and not first['cs2_running']
    active.update({'cs2.exe', next(iter(hlae.ANTI_CHEAT))})
    second = setup.poll()
    assert second['hlae'] == 'tool1'
    assert second['cs2_running'] and second['anticheat'] and second['settings_pending']
    assert setup.status()['hlae'] == 'tool2'
    assert setup.poll()['hlae'] == 'tool2'
    now[0] += 7
    assert setup.poll()['hlae'] == 'tool3'
    setup.installing = 'ffmpeg'
    assert setup.poll()['hlae'] == 'tool4'


def test_file_preview_streams_without_loading_whole_image(tmp_path, monkeypatch):
    from unittest.mock import Mock

    size = 2 * 1024 * 1024 + 11
    file = tmp_path / 'intro.png'
    file.write_bytes(b'x' * size)
    handler = server.make_handler(SimpleNamespace())
    target = Mock()
    target._write_stream = lambda *args: handler._write_stream(target, *args)
    monkeypatch.setattr(Path, 'read_bytes', lambda *_: (_ for _ in ()).throw(AssertionError('whole file')))
    handler._file(target, file)
    chunks = [call.args[0] for call in target.wfile.write.call_args_list]
    assert max(map(len, chunks)) <= 65536
    assert b''.join(chunks) == b'x' * size
    target._headers.assert_called_once_with(200, size, 'image/png')


def test_editor_close_waits_for_all_image_readers_and_releases_files(tmp_path):
    import tempfile
    import pytest
    from PIL import Image
    from povforge.gui.movie_editor import EditSession, MovieEditor, MediaFile

    video = tmp_path / 'movie.mp4'
    video.write_bytes(b'video')
    manager = MovieEditor()
    temp = tempfile.TemporaryDirectory(dir=tmp_path)
    session = EditSession(MediaFile.register(video, 'video'), {}, tmp_path, 'ffmpeg', {}, temp)
    manager.sessions['editor'] = session
    original = Image.new('RGBA', (16, 8), (30, 60, 90, 125))
    original.putpixel((0, 0), (90, 50, 30, 255))
    exif = Image.Exif()
    exif[274] = 6  # rotate 90 degrees clockwise
    stream = io.BytesIO()
    original.save(stream, 'PNG', exif=exif)
    key = manager._image(session, stream)['id']
    with manager.read_media(key) as (path, kind):
        assert kind == 'image'
        with Image.open(path) as image:
            assert image.size == (8, 16) and image.getpixel((7, 0)) == (90, 50, 30, 255)
            with manager.read_media(key):
                manager.close('editor')
                assert manager.has_session() and not manager.has_session('editor')
                with pytest.raises(KeyError):
                    manager.media(key)
            assert session.readers == 1 and path.exists()
    assert not manager.has_session() and not session.scratch.exists()
    assert video.read_bytes() == b'video'


def test_streamed_track_matches_whole_buffer_for_unaligned_reads():
    import numpy as np
    from povforge.media import rms_blocks

    class ShortReads(io.BytesIO):
        def read(self, size=-1):
            assert 0 < size <= 1024 * 160 * 2
            return super().read(min(size, 13517))

    values = np.random.default_rng(42).integers(-32768, 32768, 160 * 2049 + 73, dtype="<i2")
    whole = values.astype(np.float32)[:160 * 2049].reshape(-1, 160)
    expected = np.sqrt((whole ** 2).mean(1) + 1.0)
    got, length = rms_blocks(ShortReads(values.tobytes()).read, 160, "<i2")
    assert length == len(values)
    np.testing.assert_array_equal(got, expected)
    assert rms_blocks(io.BytesIO(b'x').read, 160, "<i2")[0].size == 0


def test_interrupted_preview_ends_the_connection_instead_of_sending_json():
    from unittest.mock import Mock

    handler = server.make_handler(SimpleNamespace())
    for failure in (b"", OSError("read failed")):
        target = Mock(close_connection=False)
        stream = Mock()
        stream.read.side_effect = [b"x" * 65536, failure]
        handler._write_stream(target, stream, 65537)
        assert target.close_connection is True
        target.wfile.write.assert_called_once_with(b"x" * 65536)
        target._json.assert_not_called()


def test_alignment_accounts_for_skipped_intro_without_a_full_lag_vector(monkeypatch):
    import numpy as np
    from povforge import lyric_video

    full = np.random.default_rng(45).normal(size=5000)
    for song, movie, lag in ((full, full[211:], -211), (full[379:], full, 379), (full, full, 0)):
        samples = iter((song, movie))
        monkeypatch.setattr(lyric_video, '_envelope', lambda *_: next(samples))
        assert lyric_video.align(Path('song'), Path('movie')) == lag / lyric_video.ENVELOPE_HZ


def test_alignment_rejects_partial_audio_if_decoder_failed(monkeypatch):
    from unittest.mock import MagicMock
    from povforge import lyric_video

    proc = MagicMock(stdout=io.BytesIO(bytes(16000 * 8)))
    proc.wait.return_value = 1
    proc.poll.return_value = 1
    popen = MagicMock()
    popen.return_value.__enter__.return_value = proc
    monkeypatch.setattr(lyric_video.subprocess, 'Popen', popen)
    monkeypatch.setattr(lyric_video, '_ffmpeg', lambda f: f)
    timer = MagicMock()
    monkeypatch.setattr(lyric_video.threading, 'Timer', timer)
    assert not lyric_video._envelope(Path('clip'), 'ffmpeg').size
    timer.assert_called_once()
    assert timer.call_args.args[0] == 600 and callable(timer.call_args.args[1])
    timer.return_value.start.assert_called_once()
    timer.return_value.cancel.assert_called_once()


def test_streamed_audio_timeout_kills_decoder_and_preserves_timeout_error(monkeypatch):
    import pytest
    from unittest.mock import MagicMock
    from povforge import media

    proc = MagicMock(stdout=io.BytesIO(b''))
    proc.poll.side_effect = (None, 1)
    proc.wait.return_value = 1
    popen = MagicMock()
    popen.return_value.__enter__.return_value = proc
    monkeypatch.setattr(media.subprocess, 'Popen', popen)
    timer = MagicMock()

    def start_timer(seconds, stop):
        assert seconds == 180
        timer.start.side_effect = stop
        return timer

    monkeypatch.setattr(media.threading, 'Timer', start_timer)
    with pytest.raises(subprocess.TimeoutExpired):
        media.decode_rms(['ffmpeg'], 160, "<f4", timeout=180)
    proc.kill.assert_called_once()
    timer.cancel.assert_called_once()


def test_music_analysis_in_chunks_matches_exact_features_and_offset():
    import numpy as np
    from povforge import music_sync
    from povforge.media import rms_blocks

    rng = np.random.default_rng(114)
    for length in (0, 137, 640, 801, 160 * 2057 + 121):
        samples = rng.uniform(-0.5, 0.5, length).astype('<f4')
        reference = music_sync.analyze_samples(samples, 8000)
        rms, size = rms_blocks(io.BytesIO(samples.tobytes()).read, 160, "<f4")
        result = music_sync._features(rms, size / 8000, 160, 8000)
        assert reference.duration == result.duration == length / 8000
        for key in ('beats', 'strengths', 'times', 'energy'):
            np.testing.assert_array_equal(getattr(result, key), getattr(reference, key))
        assert music_sync.choose_offset(result, [1, 3], 4) == music_sync.choose_offset(reference, [1, 3], 4)


def test_decoder_deadline_includes_pipe_inherited_from_finished_launcher(monkeypatch):
    import threading
    import pytest
    from unittest.mock import MagicMock
    from povforge import media

    r, w = os.pipe()
    with os.fdopen(r, 'rb') as stream, os.fdopen(w, 'wb', buffering=0) as writer:
        writer.write(bytes(320))
        proc = MagicMock(stdout=stream)
        proc.wait.return_value = proc.poll.return_value = 0
        launch = MagicMock()
        launch.return_value.__enter__.return_value = proc
        monkeypatch.setattr(media.subprocess, "Popen", launch)
        # Even a regression must not hang this test indefinitely.
        fallback = threading.Timer(5, writer.close)
        fallback.start()
        try:
            with pytest.raises(subprocess.TimeoutExpired):
                media.decode_rms(['wrapper'], 160, '<i2', timeout=.2)
            assert not writer.closed
            proc.kill.assert_not_called()
        finally:
            fallback.cancel()
            fallback.join()


def test_video_catalog_visits_each_folder_once_and_ignores_work_and_grandchildren(tmp_path, monkeypatch):
    from povforge import recordings

    output = tmp_path / 'out'
    player = output / 'player'
    for directory in (output, player, player / 'private', output / '工作文件', output / '.execute-staging'):
        directory.mkdir()
        (directory / 'round.mp4').write_bytes(b'clip')
    calls = []
    original = os.scandir

    def track(path):
        calls.append(Path(path))
        return original(path)

    with monkeypatch.context() as patches:
        patches.setattr(os, "scandir", track)
        items = recordings.list_videos(tmp_path, {'output': str(output)})['items']
    assert calls == [output, player]
    assert {Path(i['path']) for i in items} == {player / 'round.mp4', output / 'round.mp4'}
    assert all(i['size'] == 4 and not i['missing'] for i in items)


def test_empty_quality_history_does_not_resolve_every_path(tmp_path, monkeypatch):
    from povforge import video_quality

    manager = video_quality.Manager(tmp_path)
    calls = []
    monkeypatch.setattr(video_quality, '_key', lambda path: calls.append(path) or str(path))
    assert not manager.status('clip.mp4')
    assert not video_quality.read(tmp_path, 'clip.mp4', data={})
    assert not calls
    manager.pending.append('clip.mp4')
    assert manager.status('clip.mp4') == {'state': 'checking', 'issues': []}
    assert calls == ['clip.mp4']


def test_catalog_coalesces_repeated_roots_but_expands_explicit_children(tmp_path, monkeypatch):
    from povforge import recordings

    root = tmp_path / 'movies'
    player = root / 'player'
    extra = player / 'extra'
    extra.mkdir(parents=True)
    (root / 'a.mp4').touch()
    (player / 'b.mp4').touch()
    (extra / 'c.mp4').touch()
    folders = {str(n): {'path': str(root)} for n in range(100)}
    folders['other'] = {'path': str(player)}
    visits = []
    scan = os.scandir
    with monkeypatch.context() as patches:
        patches.setattr(os, 'scandir', lambda p: visits.append(p) or scan(p))
        rows = recordings.list_videos(tmp_path, {'output': str(root), 'player_folders': folders})['items']
    assert visits.count(root) == 1
    assert sorted(r['name'] for r in rows) == ['a', 'b', 'c']


def test_catalog_does_not_follow_junctions_or_redirected_back_catalog(tmp_path, monkeypatch):
    import stat
    from povforge import recordings

    root = tmp_path / 'movies'
    linked = root / 'mount'
    linked.mkdir(parents=True)
    movie = linked / 'video.mp4'
    movie.touch()
    prefs = {'output': str(root), 'player_folders': {'player': {'path': str(linked)}}}
    lstat, resolve = Path.lstat, Path.resolve
    mount = SimpleNamespace(st_mode=stat.S_IFDIR, st_reparse_tag=getattr(stat, 'IO_REPARSE_TAG_MOUNT_POINT', -1))
    with monkeypatch.context() as patches:
        patches.setattr(Path, 'lstat', lambda p: mount if p == linked else lstat(p))
        assert not recordings.list_videos(tmp_path, prefs)['items']
        (tmp_path / 'recordings.json').write_text(json.dumps([{'path': str(movie), 'size': 0, 'mtime': 1}]))
        patches.setattr(Path, 'resolve', lambda p, **kw: tmp_path / 'outside' if p == linked else resolve(p, **kw))
        rows = recordings.list_videos(tmp_path, prefs)['items']
        assert len(rows) == 1 and rows[0]['missing']
