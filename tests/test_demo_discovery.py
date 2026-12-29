import os
import json
import gzip
import zipfile
from pathlib import Path

from povforge.gui import demos, server
from test_gui_security import http_app, session_token


def test_unwritable_history_does_not_fail_inspection(tmp_path, monkeypatch):
    monkeypatch.setenv('POVFORGE_STATE', str(tmp_path))
    index = tmp_path / 'povforge' / 'demos.json'
    index.mkdir(parents=True)
    demos._remember_demo('game.dem', 'Ancient', '16:13')
    assert index.is_dir() and list(index.parent.iterdir()) == [index]


def test_invalid_history_cannot_break_the_library(tmp_path, monkeypatch):
    monkeypatch.setenv('POVFORGE_STATE', str(tmp_path))
    index = tmp_path / 'povforge' / 'demos.json'
    index.parent.mkdir()
    index.write_text('[]', encoding='utf-8')
    demos._remember_demo('game.dem', 'Ancient', '16:13')
    assert demos._known_demos()['game.dem']['score'] == '16:13'


def test_replacing_demo_at_same_path_clears_old_map_and_score(tmp_path, monkeypatch):
    monkeypatch.setenv('POVFORGE_STATE', str(tmp_path))
    demo = tmp_path / 'game.dem'
    demo.write_bytes(b'match one')
    demos._remember_demo(str(demo), 'Ancient', '16:13')
    assert demos.find_demos([], files=[demo])[0]['score'] == '16:13'
    demo.write_bytes(b'a different match')
    row, = demos.find_demos([], files=[demo])
    assert not row.get('map') and not row.get('score')


def test_picked_match_pack_orders_its_maps_even_with_a_renamed_loose_copy(tmp_path, monkeypatch):
    monkeypatch.setenv('POVFORGE_STATE', str(tmp_path / 'state'))
    source = tmp_path / 'final-bo3.zip'
    names = ['falcons-vs-100-thieves-m3-nuke.dem', 'falcons-vs-100-thieves-m1-cache.dem',
             'falcons-vs-100-thieves-m2-mirage.dem', 'extra.dem']
    with zipfile.ZipFile(source, 'w') as pack:
        for name in names:
            pack.writestr(name, b'PBDEMS2\x00' + name.encode())
    renamed = tmp_path / 'first recording.dem'
    renamed.write_bytes(b'PBDEMS2\x00' + names[1].encode())

    scan = server.scan_demos([str(tmp_path)], files=[source], selected=[source], extract=True)
    rows = scan['demos']
    assert [r['name'] for r in rows] == [renamed.name, names[2], names[0], names[3]]
    assert [r.get('map_number') for r in rows] == [1, 2, 3, None]
    assert scan['paths'] == [r['path'] for r in rows]
    assert server.find_demos([str(tmp_path)]) == rows


def test_loose_series_keep_the_newest_series_first_and_numbered_maps_together(tmp_path, monkeypatch):
    monkeypatch.setenv('POVFORGE_STATE', str(tmp_path / 'state'))
    names = ['Alpha-vs-Beta-M2-nuke.DEM.ZST', 'solo-match730_72727.dem', 'Alpha-vs-Beta-m1-dust2.dem',
             '决赛-图三-cache.dem', '决赛-第一张图-mirage.dem', '决赛-图2-ancient.dem',
             'Alpha-vs-Beta-map_03-inferno.dem.gz']
    for i, name in enumerate(names):
        path = tmp_path / name
        path.touch()
        os.utime(path, (1_700_000_000 + i, 1_700_000_000 + i))
    rows = server.find_demos([str(tmp_path)])
    assert [r['name'] for r in rows] == [names[i] for i in (2, 0, 6, 4, 5, 3, 1)]
    assert [r.get('map_number') for r in rows] == [1, 2, 3, 1, 2, 3, None]


def test_different_packs_with_same_filename_keep_independent_map_orders(tmp_path, monkeypatch):
    monkeypatch.setenv('POVFORGE_STATE', str(tmp_path / 'state'))
    packs = []
    for stage in ('qualifier', 'final'):
        folder = tmp_path / stage
        folder.mkdir()
        source = folder / 'series.zip'
        with zipfile.ZipFile(source, 'w') as pack:
            for name in ('03-cache.dem', '02-nuke.dem', '01-mirage.dem'):
                pack.writestr(name, b'PBDEMS2\x00' + (stage + name).encode())
        packs.append(source)
    scan = server.scan_demos([], files=packs, selected=packs, extract=True)
    assert [r.get('map_number') for r in scan['demos']] == [1, 2, 3, 1, 2, 3]
    assert all(r['archives'] == ['series.zip'] for r in scan['demos'])
    for start in (0, 3):
        assert len({Path(r['path']).parents[1] for r in scan['demos'][start:start+3]}) == 1
    assert scan['paths'] == [r['path'] for r in scan['demos']]


def test_pack_order_breaks_map_number_ties_and_preserves_unlabelled_maps(tmp_path, monkeypatch):
    monkeypatch.setenv('POVFORGE_STATE', str(tmp_path / 'state'))
    source = tmp_path / 'match.zip'
    names = ['nuke.dem', 'team-m1-first.dem', 'ancient.dem', 'team-m1-second.dem', 'mirage.dem']
    with zipfile.ZipFile(source, 'w') as pack:
        for name in names:
            pack.writestr(name, b'PBDEMS2\x00' + name.encode())
    rows = server.scan_demos([], files=[source], extract=True)['demos']
    assert [r['name'] for r in rows] == [names[i] for i in (1, 3, 0, 2, 4)]
    assert [r.get('map_number') for r in rows] == [1, 1, None, None, None]


def test_archive_map_and_verified_single_demo_use_one_selection(tmp_path, monkeypatch):
    monkeypatch.setenv('POVFORGE_STATE', str(tmp_path / 'state'))
    content = b'PBDEMS2\x00same map'
    raw, compressed = tmp_path / 'loose.dem', tmp_path / 'loose.dem.gz'
    raw.write_bytes(content)
    compressed.write_bytes(gzip.compress(content))
    pack = tmp_path / 'series.zip'
    with zipfile.ZipFile(pack, 'w') as archive:
        archive.writestr('map-1.dem', content)
    # An unindexed loose sibling by itself is not proof of equivalent bytes.
    def scan():
        picked = [pack, compressed]
        return server.scan_demos([], files=picked, selected=picked, extract=True)

    before = scan()
    cached_map = next(r['path'] for r in before['demos'] if r['name'] == 'map-1.dem')
    assert len(before['demos']) == 2
    raw.with_name(raw.name + '.source.json').write_text(json.dumps({
        'source': {'path': str(compressed), 'size': compressed.stat().st_size,
                   'mtime_ns': compressed.stat().st_mtime_ns},
        'output': [raw.stat().st_size, raw.stat().st_mtime_ns]}))
    after = scan()
    assert [r['path'] for r in after['demos']] == [str(compressed)]
    assert after['paths'] == [str(compressed)]
    assert cached_map in after['demos'][0]['aliases']
    raw.write_bytes(b'PBDEMS2\x00different map')
    assert len(scan()['demos']) == 2


def test_authenticated_refresh_expands_archives_and_keeps_healthy_matches(http_app, tmp_path, monkeypatch):
    app, _, authority, request = http_app
    monkeypatch.setenv('POVFORGE_STATE', str(tmp_path / 'state'))
    library = tmp_path / 'series'
    library.mkdir()
    solo = library / 'solo.dem'
    solo.touch()
    archive = library / 'major.ZIP'
    with zipfile.ZipFile(archive, 'w') as pack:
        pack.writestr('rounds/m1.dem', b'PBDEMS2\0map one')
        pack.writestr('rounds/m2.dem', b'PBDEMS2\0map two')
    (library / 'broken.rar').write_bytes(b'broken archive')
    app.prefs['demo_folders'] = [str(library)]
    headers = {'Origin': 'http://' + authority, 'X-Povforge-Token': session_token(request)}
    url = '/api/demos/refresh'
    assert [r['path'] for r in json.loads(request('/api/demos')[1])] == [str(solo)]
    assert request(url, 'POST')[0] == 403
    status, payload = request(url, 'POST', headers, '{}')
    assert status == 200, payload
    scan = json.loads(payload)
    assert [i['archive'] for i in scan['issues']] == ['broken.rar']
    assert {r['name'] for r in scan['demos']} == {'solo.dem', 'm1.dem', 'm2.dem'}
    assert all(Path(r['path']).is_file() for r in scan['demos'])
    assert json.loads(request('/api/demos')[1]) == scan['demos']

    monkeypatch.setattr(server, 'pick_file', lambda *_, **__: [str(archive)])
    status, payload = request('/api/browse', 'POST', headers, '{"multiple":true}')
    assert status == 200, payload
    assert set(json.loads(payload)['paths']) == {r['path'] for r in scan['demos'] if r['name'] != 'solo.dem'}
    assert app.prefs['demo_files'] == [str(archive)]
    extracted = next(Path(r['path']) for r in scan['demos'] if r['name'] == 'm1.dem')
    loose = library / 'm1.dem'
    loose.write_bytes(extracted.read_bytes())
    merged = json.loads(request('/api/demos')[1])
    assert len(merged) == 3
    assert next(r for r in merged if r['path'] == str(loose))['aliases'] == [str(extracted)]
    loose.unlink()
    # If a watched pack disappears, its extracted files aren't orphaned library rows.
    archive.unlink()
    assert [r['path'] for r in json.loads(request('/api/demos')[1])] == [str(solo)]


def test_library_lists_all_nested_matches_and_keeps_explicit_imports(tmp_path, monkeypatch):
    monkeypatch.setenv('POVFORGE_STATE', str(tmp_path / 'state'))
    library = tmp_path / 'library'
    event = library / 'season' / 'event'
    event.mkdir(parents=True)
    matches = []
    extensions = ('.dem', '.DEM.ZST', '.dem.gz', '.dem.bz2')
    for i in range(46):
        # Five recent files at the top level, the rest in tournament folders.
        folder = library if i >= 41 else event
        match = folder / f'game-{i}{extensions[i % len(extensions)]}'
        match.touch()
        os.utime(match, (1_700_000_000 + i, 1_700_000_000 + i))
        matches.append(match)
    imported = tmp_path / 'extra.dem'
    imported.touch()
    os.utime(imported, (1_600_000_000, 1_600_000_000))
    roots = [str(library), str(library / 'season'), str(tmp_path / 'gone')]
    files = [str(imported), str(matches[0])]

    rows = server.find_demos(roots, files=files)
    assert [row['path'] for row in rows] == [str(p) for p in [*reversed(matches), imported]]
    limited = server.find_demos(roots, limit=2, files=files)
    assert [row['path'] for row in limited] == [str(p) for p in (matches[-1], matches[-2], matches[0], imported)]


def test_library_skips_generated_demos_and_directory_links(tmp_path, monkeypatch):
    monkeypatch.setenv('POVFORGE_STATE', str(tmp_path / 'state'))
    library = tmp_path / 'library'
    event = library / 'event'
    event.mkdir(parents=True)
    match = event / 'game.dem'
    match.touch()
    for cache in (event / '.povforge-demos', library / server.WORK_DIR_NAME / 'demos'):
        cache.mkdir(parents=True)
        (cache / 'unpacked.dem').touch()
    outside = tmp_path / 'other'
    outside.mkdir()
    (outside / 'other.dem').touch()
    for name, target in [('cycle', library), ('other', outside)]:
        if os.name == 'nt':
            import _winapi
            _winapi.CreateJunction(str(target), str(event / name))
        else:
            (event / name).symlink_to(target, target_is_directory=True)

    assert [row['path'] for row in server.find_demos([str(library)])] == [str(match)]
    # A directory link deliberately picked as a library root is a valid source.
    linked_root = event / 'other'
    expected = [str(outside / 'other.dem')]
    assert [row['path'] for row in server.find_demos([str(linked_root)])] == expected
    assert [row['path'] for row in server.find_demos([str(outside), str(linked_root)])] == expected


def test_disappearing_download_does_not_hide_other_matches(tmp_path, monkeypatch):
    monkeypatch.setenv('POVFORGE_STATE', str(tmp_path / 'state'))
    complete, moving = tmp_path / 'complete.dem', tmp_path / 'moving.dem'
    complete.touch()
    moving.touch()
    inspection_key = demos._inspection_key

    def key_during_refresh(path):
        if path == moving:
            moving.unlink()
        return inspection_key(path)

    monkeypatch.setattr(demos, '_inspection_key', key_during_refresh)
    assert [row['path'] for row in server.find_demos([str(tmp_path)])] == [str(complete)]
