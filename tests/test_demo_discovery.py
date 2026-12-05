import os
import json
import gzip
import zipfile
from pathlib import Path

from povforge.gui import server
from test_gui_security import http_app, session_token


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
    inspection_key = server._inspection_key

    def key_during_refresh(path):
        if path == moving:
            moving.unlink()
        return inspection_key(path)

    monkeypatch.setattr(server, '_inspection_key', key_during_refresh)
    assert [row['path'] for row in server.find_demos([str(tmp_path)])] == [str(complete)]
