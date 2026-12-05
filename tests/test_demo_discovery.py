import os

from povforge.gui import server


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
