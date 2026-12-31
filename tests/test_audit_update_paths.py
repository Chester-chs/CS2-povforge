"""Update manifests cannot address files outside the staging/install roots."""

import hashlib
import json
import zipfile
import os
import shutil
import subprocess

import pytest

from povforge import selfupdate


SHELLS = [exe for exe in ('powershell.exe', 'pwsh') if shutil.which(exe)]


@pytest.mark.parametrize("rel", ["../outside.txt", "folder/../../outside.txt", "folder/../outside.txt"])
def test_update_rejects_parent_traversal_before_staging(tmp_path, rel):
    app, work = tmp_path / "app", tmp_path / "work"
    app.mkdir()
    payload = b"unexpected replacement"
    manifest = {"version": "2", "files": {rel: {"size": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}}}
    archive = tmp_path / "release.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("PovForge/manifest.json", json.dumps(manifest))
        z.writestr("PovForge/" + rel, payload)
    with pytest.raises(ValueError, match="[Uu]nsafe"):
        selfupdate.prepare(app, archive, "1", work)
    assert not (work / "outside.txt").exists()


@pytest.mark.parametrize("rel", ["../outside.txt", "C:/outside.txt", "C:outside.txt", "/outside.txt", "folder\\..\\outside.txt"])
def test_update_rejects_unsafe_removal_paths(rel):
    with pytest.raises(ValueError, match="[Uu]nsafe"):
        selfupdate.changes({"version": "2", "files": {}},
                           {"version": "1", "files": {rel: {"sha256": "old"}}})


@pytest.mark.parametrize("names", [["folder/NUL.txt"], ["tool.dll", "TOOL.dll"], ["file./part.dll"]])
def test_ambiguous_local_file_list_is_a_local_conflict(tmp_path, names):
    folder = tmp_path / "app"
    folder.mkdir()
    manifest = {"version": "1", "files": {name: {"sha256": "a" * 64} for name in names}}
    (folder / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(selfupdate.LocalConflict):
        selfupdate.local_manifest(folder, "1")


def test_case_only_update_rename_never_removes_its_replacement():
    changed, removed = selfupdate.changes({"files": {"LIB.dll": {"sha256": "new"}}},
                                          {"files": {"lib.dll": {"sha256": "old"}}})
    assert changed == ["LIB.dll"]
    assert removed == []


@pytest.mark.skipif(os.name != "nt", reason="Windows case-insensitive filesystem")
def test_case_only_rename_keeps_the_installed_dll(tmp_path):
    app, work = tmp_path / "app", tmp_path / "work"
    app.mkdir()
    (app / "lib.dll").write_bytes(b"old")
    stage = work / "stage"
    stage.mkdir(parents=True)
    (stage / "LIB.dll").write_bytes(b"new")
    (stage / "manifest.json").write_text('{}', encoding="utf-8")
    changed, removed = selfupdate.changes({"files": {"LIB.dll": {"sha256": "new"}}},
                                          {"files": {"lib.dll": {"sha256": "old"}}})
    result = selfupdate.apply(app, work, {"version": "2", "changed": changed, "removed": removed},
                              tmp_path / "log.txt", relaunch=False, wait=True)
    assert result == 0
    assert (app / "LIB.dll").read_bytes() == b"new"


@pytest.mark.parametrize("files", [{"LIB.dll": {}, "lib.dll": {}}, {"lib./file.dll": {}}, {"lib /file.dll": {}}])
def test_update_rejects_ambiguous_windows_names(files):
    files = {name: {"sha256": "new"} for name in files}
    with pytest.raises(ValueError, match="Unsafe"):
        selfupdate.changes({"files": files}, {"files": {}})


@pytest.mark.skipif(os.name != "nt", reason="Windows directory junction")
def test_update_does_not_follow_junction_outside_installation(tmp_path):
    app, work, external = tmp_path / "app", tmp_path / "work", tmp_path / "external"
    app.mkdir()
    external.mkdir()
    keep = external / "keep.dll"
    keep.write_bytes(b"original external file")
    stage = work / "stage"
    (stage / "lib").mkdir(parents=True)
    (stage / "lib" / "keep.dll").write_bytes(b"replacement")
    (stage / "manifest.json").write_text('{}', encoding="utf-8")
    link = app / "lib"
    subprocess.run(["cmd.exe", "/c", "mklink", "/J", str(link), str(external)], check=True, capture_output=True)
    try:
        with pytest.raises(ValueError, match="Unsafe"):
            selfupdate.apply(app, work, {"version": "2", "changed": ["lib/keep.dll"], "removed": []},
                             tmp_path / "log.txt", relaunch=False, wait=True)
        assert keep.read_bytes() == b"original external file"
    finally:
        link.rmdir()


@pytest.mark.parametrize('shell', SHELLS)
def test_swap_checks_literal_paths_and_creates_nested_parents(tmp_path, monkeypatch, shell):
    monkeypatch.setenv('POVFORGE_POWERSHELL', shell)
    app, work = tmp_path / 'app [test]', tmp_path / 'work [test]'
    app.mkdir()
    relative = 'assets/[icons]/中文/ui.dll'
    stage = work / 'stage'
    (stage / relative).parent.mkdir(parents=True)
    (stage / relative).write_bytes(b'new')
    (stage / 'manifest.json').write_bytes(b'{}')
    other = tmp_path / 'app t' / 'assets/i/中文/ui.dll'
    other.parent.mkdir(parents=True)
    other.write_bytes(b'unchanged')
    plan = {'version': '2', 'changed': [relative], 'removed': []}
    assert selfupdate.apply(app, work, plan, tmp_path / 'swap.log', relaunch=False, wait=True) == 0
    assert (app / relative).read_bytes() == b'new'
    assert other.read_bytes() == b'unchanged'


@pytest.mark.skipif(os.name != 'nt', reason='Windows directory junction')
@pytest.mark.parametrize('shell', SHELLS)
def test_swap_rechecks_parent_of_missing_target_after_python_preflight(tmp_path, monkeypatch, shell):
    monkeypatch.setenv('POVFORGE_POWERSHELL', shell)
    app, work, outside = tmp_path / 'app', tmp_path / 'work', tmp_path / 'outside'
    app.mkdir()
    outside.mkdir()
    (app / 'first.txt').write_bytes(b'original')
    stage = work / 'stage'
    (stage / 'lib').mkdir(parents=True)
    (stage / 'first.txt').write_bytes(b'changed')
    (stage / 'lib/second.txt').write_bytes(b'new')
    (stage / 'manifest.json').write_bytes(b'{}')

    junction = tmp_path / 'pending'
    link = app / 'lib'
    subprocess.run([shell, '-NoProfile', '-NonInteractive', '-Command',
                    'New-Item -ItemType Junction -Path $env:PF_TEST_LINK -Target $env:PF_TEST_TARGET '
                    '-ErrorAction Stop | Out-Null'], check=True,
                   env=dict(os.environ, PF_TEST_LINK=str(junction), PF_TEST_TARGET=str(outside)))
    original = subprocess.Popen

    def launch(*args, **kwargs):
        # Simulate a directory being redirected between staging and the swap.
        junction.rename(link)
        return original(*args, **kwargs)

    monkeypatch.setattr(subprocess, 'Popen', launch)
    try:
        plan = {'version': '2', 'changed': ['first.txt', 'lib/second.txt'], 'removed': []}
        log = tmp_path / 'swap.log'
        assert selfupdate.apply(app, work, plan, log, relaunch=False, wait=True) == 1
        assert 'Unsafe linked update path' in log.read_text(encoding='utf-8-sig')
        assert (app / 'first.txt').read_bytes() == b'original'
        assert not list(outside.iterdir())
    finally:
        for path in (link, junction):
            if path.exists() and path.resolve() == outside:
                path.rmdir()


@pytest.mark.parametrize('shell', SHELLS)
def test_rollback_saves_an_edit_made_after_replacement(tmp_path, monkeypatch, shell):
    monkeypatch.setenv('POVFORGE_POWERSHELL', shell)
    app, work = tmp_path / 'app', tmp_path / 'work'
    app.mkdir()
    old = app / 'notes.txt'
    old.write_bytes(b'previous')
    (app / 'manifest.json').write_text(json.dumps(selfupdate.make_manifest(app, '1')), encoding='utf-8')
    release = tmp_path / 'release.zip'
    payload = b'replacement'
    manifest = {'version': '2', 'files': {old.name: {
        'size': len(payload), 'sha256': hashlib.sha256(payload).hexdigest()}}}
    with zipfile.ZipFile(release, 'w') as archive:
        archive.writestr('PovForge/manifest.json', json.dumps(manifest))
        archive.writestr('PovForge/notes.txt', payload)
    plan = selfupdate.prepare(app, release, '1', work)
    # Deterministically model a local edit just before a later swap fails.
    hook = '    $index++'
    race = """    if ($rel -eq 'notes.txt') {
      [IO.File]::WriteAllText($dst, 'edited during swap')
      throw 'simulated later failure'
    }
"""
    assert hook in selfupdate.APPLY_PS1
    monkeypatch.setattr(selfupdate, 'APPLY_PS1', selfupdate.APPLY_PS1.replace(hook, race + hook, 1))
    log = tmp_path / 'restore.log'
    assert selfupdate.apply(app, work, plan, log, relaunch=False, wait=True) == 1
    assert old.read_bytes() == b'previous'
    assert json.loads((app / 'manifest.json').read_bytes())['version'] == '1'
    recovered = list(work.glob('recovered-*/notes.txt'))
    assert len(recovered) == 1 and recovered[0].read_bytes() == b'edited during swap'
    assert str(recovered[0]) in log.read_text(encoding='utf-8-sig')
