"""Recovery under cloud sync, user edits and interrupted recording, without CS2."""

import json
import os

import pytest

from povforge import settings_guard as guard


@pytest.fixture
def folders(tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path / "state"))
    steam = tmp_path / "steam"
    csgo = tmp_path / "game" / "csgo"
    (csgo / "cfg").mkdir(parents=True)
    for account in ("12", "34"):
        for kind in ("local", "remote"):
            folder = steam / "userdata" / account / "730" / kind / "cfg"
            folder.mkdir(parents=True)
            (folder / "cs2_video.txt").write_bytes(f"{account}-{kind}".encode())
    return steam, csgo


def conflicts():
    return list(guard.conflict_dir().glob("*.bak"))


def test_unreadable_nested_manifest_cannot_claim_a_recording_or_modify_settings(folders):
    steam, csgo = folders
    guard.backup(steam, csgo)
    path = next(steam.rglob("cs2_video.txt"))
    before = path.read_bytes()
    (guard.guard_dir() / "manifest.json").write_text("[" * 4000 + "]" * 4000)
    assert not guard.owned_by(os.getpid())
    with pytest.raises(RuntimeError, match="can't be read"):
        guard.restore()
    assert guard.pending() and path.read_bytes() == before


def test_keep_new_files_and_deduplicate_only_identical_conflicts(folders):
    steam, csgo = folders
    settings = {p: p.read_bytes() for p in steam.rglob("cs2_video.txt")}
    assert guard.backup(steam, csgo) == 4
    new = [csgo / "cfg" / "boot.vcfg", csgo / "cfg" / "povforge_job.cfg"]
    for path in settings:
        new.extend([path.with_name("autoexec.cfg"), path.with_name("sync.vcfg"), path.with_name("notes")])
        path.write_bytes(b"synced edit")
    for path in new:
        path.write_bytes(b"unknown writer")
        os.utime(path, (2_100_000_000, 2_100_000_000))  # even an unambiguously recent timestamp
    assert guard.restore() == 4
    assert not guard.pending()
    assert all(p.read_bytes() == b"unknown writer" for p in new)
    assert {p: p.read_bytes() for p in settings} == settings
    saved = conflicts()
    assert len(saved) == 4
    assert all(p.read_bytes() == b"synced edit" for p in saved)
    for source in settings.values():
        assert any(p.name.startswith(source.decode() + "-") for p in saved)

    guard.backup(steam, csgo)
    for path in settings:
        path.write_bytes(b"synced edit")
    assert guard.restore() == 4
    assert set(conflicts()) == set(saved)
    guard.backup(steam, csgo)
    next(iter(settings)).write_bytes(b"later edit")
    assert guard.restore() == 1
    assert {p.read_bytes() for p in conflicts()} == {b"synced edit", b"later edit"}


@pytest.mark.parametrize("original", [None, b"personal launcher"])
@pytest.mark.parametrize("edited", [False, True])
def test_only_the_installed_job_cfg_is_disposable(folders, original, edited):
    steam, csgo = folders
    cfg = csgo / "cfg" / "povforge_job.cfg"
    if original:
        cfg.write_bytes(original)
    guard.backup(steam, csgo)
    guard.install_job_cfg(cfg, "example/director.js")
    if edited:
        cfg.write_bytes(b'other writer\nmirv_script_load "example/director.js"\n')
    guard.restore()
    if original:
        assert cfg.read_bytes() == original
    elif edited:
        assert cfg.read_bytes().startswith(b"other writer")
    else:
        assert not cfg.exists()
    if edited and original:
        assert [p.read_bytes() for p in conflicts()] == [b'other writer\nmirv_script_load "example/director.js"\n']
    else:
        assert not conflicts()
    assert not guard.pending()


def test_job_cfg_appearing_during_setup_is_not_overwritten(folders):
    steam, csgo = folders
    cfg = csgo / "cfg" / "povforge_job.cfg"
    guard.backup(steam, csgo)
    cfg.write_bytes(b"mine")
    with pytest.raises(FileExistsError):
        guard.install_job_cfg(cfg, "example/director.js")
    assert guard.restore() == 0
    assert cfg.read_bytes() == b"mine"


def test_late_job_edit_between_inspection_and_removal_is_not_lost(folders, monkeypatch):
    steam, csgo = folders
    cfg = csgo / "cfg" / "povforge_job.cfg"
    guard.backup(steam, csgo)
    guard.install_job_cfg(cfg, "example/director.js")
    digest = guard._digest

    def edit_after_inspection(path):
        result = digest(path)
        if path == cfg:
            cfg.write_bytes(b"last-second edit")
        return result

    monkeypatch.setattr(guard, "_digest", edit_after_inspection)
    assert guard.restore() == 0
    assert cfg.read_bytes() == b"last-second edit"
    assert not guard.pending()


@pytest.mark.parametrize("failure", ["permission", "count", "bytes"])
def test_failed_conflict_save_keeps_both_versions_and_retries(folders, monkeypatch, failure):
    steam, csgo = folders
    path, other = sorted(steam.rglob("cs2_video.txt"))[:2]
    previous, also = path.read_bytes(), other.read_bytes()
    guard.backup(steam, csgo)
    path.write_bytes(b"concurrent edit")
    other.unlink()
    with monkeypatch.context() as patch:
        if failure == "permission":
            stage = guard._stage

            def denied(folder, source):
                if folder == guard.conflict_dir():
                    raise PermissionError("denied")
                return stage(folder, source)

            patch.setattr(guard, "_stage", denied)
        else:
            patch.setattr(guard, "_MAX_CONFLICTS" if failure == "count" else "_MAX_CONFLICT_BYTES", 0)
        with pytest.raises(OSError, match="denied|storage is full"):
            guard.restore()
    assert guard.pending()
    assert path.read_bytes() == b"concurrent edit"
    assert guard.original(path).read_bytes() == previous
    assert other.read_bytes() == also  # one problem must not strand the other files
    assert guard.restore() == 1
    assert path.read_bytes() == previous
    assert [p.read_bytes() for p in conflicts()] == [b"concurrent edit"]
    assert not guard.pending()


def test_a_second_change_during_restore_is_preserved_on_retry(folders, monkeypatch):
    steam, csgo = folders
    path = next(steam.rglob("cs2_video.txt"))
    original = path.read_bytes()
    guard.backup(steam, csgo)
    path.write_bytes(b"first")
    preserve = guard._preserve

    def intervene(live, digest):
        preserve(live, digest)
        live.write_bytes(b"second")

    with monkeypatch.context() as patch:
        patch.setattr(guard, "_preserve", intervene)
        with pytest.raises(OSError, match="changed during recovery"):
            guard.restore()
    assert guard.pending() and path.read_bytes() == b"second"
    assert guard.restore() == 1
    assert path.read_bytes() == original
    assert {p.read_bytes() for p in conflicts()} == {b"first", b"second"}


def test_file_replaced_at_the_last_check_survives(folders, monkeypatch):
    steam, csgo = folders
    path = next(steam.rglob("cs2_video.txt"))
    original = path.read_bytes()
    guard.backup(steam, csgo)
    path.write_bytes(b"first")
    publish = guard._publish

    def late_edit(staged, target, expected):
        if target == path and expected is not None:
            digest = guard._digest

            def edit_after_inspection(candidate):
                result = digest(candidate)
                if candidate == path:
                    patch.setattr(guard, "_digest", digest)
                    tmp = path.with_suffix(".incoming")
                    tmp.write_bytes(b"last edit")
                    tmp.replace(path)
                return result

            patch.setattr(guard, "_digest", edit_after_inspection)
        publish(staged, target, expected)

    with monkeypatch.context() as patch:
        patch.setattr(guard, "_publish", late_edit)
        with pytest.raises(OSError, match="changed during recovery"):
            guard.restore()
    assert guard.pending() and path.read_bytes() == b"last edit"
    assert guard.restore() == 1
    assert path.read_bytes() == original
    assert {p.read_bytes() for p in conflicts()} == {b"first", b"last edit"}


@pytest.mark.parametrize("after_install", [False, True])
def test_interrupted_swap_recovers_without_losing_either_version(folders, monkeypatch, after_install):
    steam, csgo = folders
    path = next(steam.rglob("cs2_video.txt"))
    original = path.read_bytes()
    guard.backup(steam, csgo)
    path.write_bytes(b"concurrent")
    move, unlink = guard._move_new, type(path).unlink

    def interrupt_after_move(source, target):
        move(source, target)
        if source == path and target.suffix == ".swap":
            raise KeyboardInterrupt

    def interrupt_before_cleanup(target, *args, **kwargs):
        if target.suffix == ".swap":
            raise KeyboardInterrupt
        return unlink(target, *args, **kwargs)

    with monkeypatch.context() as patch:
        if after_install:
            patch.setattr(type(path), "unlink", interrupt_before_cleanup)
        else:
            patch.setattr(guard, "_move_new", interrupt_after_move)
        with pytest.raises(KeyboardInterrupt):
            guard.restore()
    assert guard.pending() and path.exists() == after_install
    assert len(list(path.parent.glob(".povforge-*.swap"))) == 1
    guard.restore()
    assert path.read_bytes() == original
    assert [p.read_bytes() for p in conflicts()] == [b"concurrent"]
    assert not list(path.parent.glob(".povforge-*.swap"))
    assert not guard.pending()


def test_legacy_manifest_recovers_originals_but_cannot_claim_new_files(folders):
    steam, csgo = folders
    path = next(steam.rglob("cs2_video.txt"))
    original = path.read_bytes()
    files = guard.guard_dir() / "files"
    files.mkdir(parents=True)
    name = "0000_" + path.name
    (files / name).write_bytes(original)
    unrelated = files / "unrelated-backup"
    unrelated.write_bytes(b"do not touch")
    legacy = {"time": 1, "folders": [[str(path.parent), "*"], [str(csgo / "cfg"), "povforge_job.cfg"]],
              "files": [{"path": str(path), "backup": name}]}
    (guard.guard_dir() / "manifest.json").write_text(json.dumps(legacy), encoding="utf-8")
    path.write_bytes(b"cloud update")
    cfg = csgo / "cfg" / "povforge_job.cfg"
    cfg.write_bytes(b"untracked")
    assert guard.restore() == 1
    assert path.read_bytes() == original and cfg.read_bytes() == b"untracked"
    assert [p.read_bytes() for p in conflicts()] == [b"cloud update"]
    guard.backup(steam, csgo)
    guard.restore()
    assert unrelated.read_bytes() == b"do not touch"


@pytest.mark.parametrize("damage", ["missing", "modified", "redirected"])
def test_damaged_snapshot_fails_before_any_overwrite(folders, damage):
    steam, csgo = folders
    guard.backup(steam, csgo)
    first, *_, last = sorted(steam.rglob("cs2_video.txt"))
    first.write_bytes(b"keep")
    copy = guard.original(last)
    if damage == "missing":
        copy.unlink()
    elif damage == "modified":
        copy.write_bytes(b"corrupt")
    else:
        manifest = guard.guard_dir() / "manifest.json"
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["files"][-1]["path"] = str(steam / "outside.txt")
        manifest.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises((RuntimeError, OSError)):
        guard.restore()
    assert first.read_bytes() == b"keep" and guard.pending()
    assert not (steam / "outside.txt").exists()
    assert not conflicts()


@pytest.mark.parametrize("archived", [True, False])
def test_hard_stop_preserves_original_and_new_console_logs(folders, tmp_path, archived):
    steam, csgo = folders
    log = csgo / "console.log"
    log.write_bytes(b"prior private log")
    guard.backup(steam, csgo)
    guard.prepare_console_log()
    assert not log.exists()
    log.write_bytes(b"current log")
    if archived:
        guard.save_console_log(tmp_path / "export.log")
        assert (tmp_path / "export.log").read_bytes() == b"current log"
        log.write_bytes(b"written after export")
    guard.restore()
    assert log.read_bytes() == b"prior private log"
    assert [p.read_bytes() for p in conflicts()] == [b"written after export" if archived else b"current log"]
    assert not list(csgo.glob(".povforge-*.log"))
    assert not guard.pending()


def test_unwritable_log_destination_cannot_prevent_restoration(folders, tmp_path, monkeypatch):
    from povforge import hlae

    steam, csgo = folders
    log = csgo / "console.log"
    log.write_bytes(b"prior")
    path = next(steam.rglob("cs2_video.txt"))
    original = path.read_bytes()
    guard.backup(steam, csgo)
    guard.prepare_console_log()
    path.write_bytes(b"recording settings")
    log.write_bytes(b"recording log")
    saved = tmp_path / "already-exists.log"
    saved.write_bytes(b"another writer")
    monkeypatch.setattr(hlae, "running_processes", lambda: set())
    monkeypatch.setattr(hlae.time, "sleep", lambda _: None)
    with pytest.raises(FileExistsError):
        hlae._put_settings_back(True, saved_log=saved)
    assert saved.read_bytes() == b"another writer"
    assert path.read_bytes() == original
    assert log.read_bytes() == b"prior"
    assert {p.read_bytes() for p in conflicts()} == {b"recording settings", b"recording log"}
    assert not guard.pending()


def test_retry_after_locked_setting_leaves_the_restored_console_alone(folders, monkeypatch):
    steam, csgo = folders
    live = csgo / "console.log"
    original = b"pre-existing log"
    live.write_bytes(original)
    setting = next(steam.rglob("cs2_video.txt"))
    previous = setting.read_bytes()
    guard.backup(steam, csgo)
    guard.prepare_console_log()
    live.write_bytes(b"capture")
    setting.write_bytes(b"edited during replay")
    publish = guard._publish

    def while_locked(src, dst, digest):
        if dst == setting:
            raise PermissionError("busy setting")
        publish(src, dst, digest)

    with monkeypatch.context() as m:
        m.setattr(guard, "_publish", while_locked)
        with pytest.raises(PermissionError, match="busy setting"):
            guard.restore()
    assert guard.pending() and live.read_bytes() == original
    with live.open("ab") as stream:
        stream.write(b"\nnext game")
    assert guard.restore() == 1
    assert live.read_bytes() == original + b"\nnext game"
    assert not guard.pending() and setting.read_bytes() == previous
    assert {p.read_bytes() for p in conflicts()} == {b"capture", b"edited during replay"}
    guard.backup(steam, csgo)
    assert guard.restore() == 0


def test_last_log_line_before_parking_is_part_of_the_original(folders, monkeypatch):
    steam, csgo = folders
    live = csgo / "console.log"
    live.write_bytes(b"prior")
    guard.backup(steam, csgo)
    move = guard._move_new

    def append_before_move(src, dst):
        if src == live:
            with src.open("ab") as stream:
                stream.write(b"-late")
        move(src, dst)

    with monkeypatch.context() as m:
        m.setattr(guard, "_move_new", append_before_move)
        guard.prepare_console_log()
    live.write_bytes(b"this recording")
    assert guard.restore() == 0
    assert live.read_bytes() == b"prior-late"
    assert [p.read_bytes() for p in conflicts()] == [b"this recording"]
    assert not guard.pending()


@pytest.mark.parametrize("after", [False, True])
def test_interruption_while_parking_console_is_recoverable(folders, monkeypatch, after):
    steam, csgo = folders
    live = csgo / "console.log"
    live.write_bytes(b"original")
    guard.backup(steam, csgo)
    move = guard._move_new

    def interrupt(src, dst):
        if src == live:
            if after:
                move(src, dst)
            raise OSError("interrupted")
        move(src, dst)

    with monkeypatch.context() as m:
        m.setattr(guard, "_move_new", interrupt)
        with pytest.raises(OSError, match="interrupted"):
            guard.prepare_console_log()
    assert guard.pending()
    if after:
        live.write_bytes(b"outside changes")
    else:
        with live.open("ab") as stream:
            stream.write(b"-late")
    guard.restore()
    assert live.read_bytes() == (b"original" if after else b"original-late")
    assert [p.read_bytes() for p in conflicts()] == ([b"outside changes"] if after else [])
    assert not guard.pending() and not list(csgo.glob(".povforge-*.log"))


def test_backup_cleanup_failure_does_not_undo_success(folders, monkeypatch, caplog):
    steam, csgo = folders
    original = next(steam.rglob("cs2_video.txt"))
    prior = original.read_bytes()
    guard.backup(steam, csgo)
    blocked = guard.original(original)
    original.write_bytes(b"written during recording")
    unlink = type(blocked).unlink

    def deny_one_file(path, *args, **kwargs):
        if path == blocked:
            raise PermissionError("file locked")
        return unlink(path, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(type(blocked), "unlink", deny_one_file)
        assert guard.restore() == 1
    assert "unused backup" in caplog.text
    assert not guard.pending() and guard.restore() == 0
    assert original.read_bytes() == blocked.read_bytes() == prior
    assert list(blocked.parent.iterdir()) == [blocked]
