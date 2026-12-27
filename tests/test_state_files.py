"""Saved state that cannot be read is kept aside, never silently overwritten."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from povforge import auto_mm, cut_rules, fsutil, settings_guard
from povforge.gui import server
from povforge.gui.server import Queue
from test_gui import FakeJob
from test_gui_security import http_app, session_token  # noqa: F401  (fixture)


def leftovers(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir() if p.name.endswith(".tmp"))


def kept_copies(path: Path) -> list[Path]:
    return sorted(path.parent.glob(path.name + ".corrupt-*"))


def fail_replace_onto(monkeypatch, target: Path) -> None:
    replace = Path.replace

    def failing(path, destination):
        if Path(destination) == target:
            raise OSError("disk full")
        return replace(path, destination)
    monkeypatch.setattr(Path, "replace", failing)


# --- fsutil ---------------------------------------------------------------------

@pytest.mark.parametrize("sync", [False, True])
def test_atomic_write_replaces_the_file_and_leaves_no_temporary_file(tmp_path, sync):
    target = tmp_path / "nested" / "state.json"
    fsutil.atomic_write_text(target, "first", sync=sync)
    fsutil.atomic_write_text(target, "second ✓", sync=sync)
    assert target.read_text(encoding="utf-8") == "second ✓"
    assert leftovers(target.parent) == []


def test_failed_atomic_write_keeps_the_previous_file_and_cleans_up(tmp_path, monkeypatch):
    target = tmp_path / "state.json"
    fsutil.atomic_write_text(target, "previous")
    fail_replace_onto(monkeypatch, target)
    with pytest.raises(OSError, match="disk full"):
        fsutil.atomic_write_text(target, "new")
    assert target.read_text(encoding="utf-8") == "previous"
    assert leftovers(tmp_path) == []


def test_quarantine_keeps_every_unreadable_file_under_its_own_name(tmp_path, monkeypatch):
    monkeypatch.setattr(fsutil.time, "strftime", lambda pattern: "20261207-120000")   # same second twice
    target = tmp_path / "queue.json"
    target.write_text("{first")
    one = fsutil.quarantine(target)
    target.write_text("{second")
    two = fsutil.quarantine(target)
    assert not target.exists()
    assert one != two and {one.read_text(), two.read_text()} == {"{first", "{second"}
    assert [one.name, two.name] == ["queue.json.corrupt-20261207-120000", "queue.json.corrupt-20261207-120000-1"]
    assert fsutil.quarantine(target) is None, "nothing to keep when the file is gone"


# --- task queue -----------------------------------------------------------------

def test_unreadable_tasks_are_kept_aside_before_new_tasks_are_saved(tmp_path):
    store = tmp_path / "queue.json"
    store.write_text("{broken")
    queue = Queue(FakeJob(), {}, store=store)
    assert store.read_text() == "{broken", "reading alone must not move the file"
    queue.add("x.dem", "1", "A", [], "")
    assert [p.read_text() for p in kept_copies(store)] == ["{broken"]
    assert [i["name"] for i in json.loads(store.read_text(encoding="utf-8"))["items"]] == ["A"]
    assert not queue.snapshot()["save_error"]
    queue.add("x.dem", "2", "B", [], "")
    assert len(kept_copies(store)) == 1, "a readable snapshot is not kept aside again"


def test_unreadable_tasks_are_not_overwritten_when_they_cannot_be_kept_aside(tmp_path, monkeypatch):
    store = tmp_path / "queue.json"
    store.write_text("{broken")
    queue = Queue(FakeJob(), {}, store=store)
    monkeypatch.setattr(fsutil, "quarantine", lambda path: None)
    queue.add("x.dem", "1", "A", [], "")
    assert store.read_text() == "{broken"
    assert "not saved" in queue.snapshot()["save_error"], "the notice must say that new tasks are not kept"


# --- app preferences ------------------------------------------------------------

@pytest.mark.parametrize("damaged", ['{"output": "D:/my videos", "demo_fol', "[1, 2]", "\x00\x00\x00"])
def test_unreadable_preferences_are_kept_aside_and_reported(tmp_path, monkeypatch, damaged):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path))
    target = server.app_dir() / "app.json"
    target.parent.mkdir(parents=True)
    target.write_text(damaged, encoding="utf-8")
    prefs = server.load_prefs()
    assert prefs["folders_set"] is False and prefs["player_folders"] == {}
    copies = kept_copies(target)
    assert [p.read_text(encoding="utf-8") for p in copies] == [damaged]
    assert server.prefs_notice() == {"kept": copies[0].name}
    server.save_prefs(prefs)
    assert kept_copies(target)[0].read_text(encoding="utf-8") == damaged
    assert json.loads(target.read_text(encoding="utf-8"))["folders_set"] is False


def test_readable_preferences_report_nothing_and_are_left_in_place(tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path))
    server.save_prefs({"output": "D:/v"})
    target = server.app_dir() / "app.json"
    assert server.load_prefs()["output"] == "D:/v"
    assert server.prefs_notice() is None and kept_copies(target) == []


def test_preferences_notice_ends_once_the_file_reads_again(tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path))
    target = server.app_dir() / "app.json"
    target.parent.mkdir(parents=True)
    target.write_text("{broken", encoding="utf-8")
    server.save_prefs(server.load_prefs())
    assert server.prefs_notice()
    server.load_prefs()
    assert server.prefs_notice() is None


def test_settings_that_could_not_be_opened_stay_in_place_until_a_save_needs_the_name(tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path))
    server.save_prefs({"output": "D:/v"})
    target = server.app_dir() / "app.json"
    healthy = target.read_text(encoding="utf-8")
    read_text = Path.read_text

    def in_use(path, *args, **kwargs):
        if path == target:
            raise PermissionError("in use by another program")
        return read_text(path, *args, **kwargs)
    monkeypatch.setattr(Path, "read_text", in_use)
    prefs = server.load_prefs()
    monkeypatch.setattr(Path, "read_text", read_text)
    assert target.read_text(encoding="utf-8") == healthy and kept_copies(target) == []
    assert server.prefs_notice() == {"kept": ""}
    server.save_prefs(prefs)
    copies = kept_copies(target)
    assert [p.read_text(encoding="utf-8") for p in copies] == [healthy]
    assert server.prefs_notice() == {"kept": copies[0].name}


def test_unreadable_settings_are_not_overwritten_when_they_cannot_be_kept_aside(tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path))
    target = server.app_dir() / "app.json"
    target.parent.mkdir(parents=True)
    target.write_text("{broken", encoding="utf-8")
    monkeypatch.setattr(fsutil, "quarantine", lambda path: None)
    prefs = server.load_prefs()
    assert server.prefs_notice() == {"kept": ""}
    with pytest.raises(OSError, match="not saved"):
        server.save_prefs(prefs)
    assert target.read_text(encoding="utf-8") == "{broken"
    assert leftovers(target.parent) == []


def test_app_state_reports_reset_settings_and_the_page_shows_it(http_app, tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path / "state"))
    app, _, _, request = http_app
    app.update = None
    app.screen = None
    app.setup = app.job = app.queue = app.auto = SimpleNamespace(status=dict, snapshot=dict)
    target = server.app_dir() / "app.json"
    target.parent.mkdir(parents=True)
    target.write_text("{broken", encoding="utf-8")

    def notice():
        status, body = request("/api/state")
        assert status == 200
        return json.loads(body)["prefs_notice"]
    assert notice() is None
    server.load_prefs()
    assert notice() == {"kept": kept_copies(target)[0].name}
    assert json.loads(request("/api/state")[1])["cut_rules"] == cut_rules.for_page()
    static = Path(server.__file__).parent / "static"
    page = (static / "index.html").read_text(encoding="utf-8")
    script = (static / "app.js").read_text(encoding="utf-8")
    assert 'x-show="prefsNotice"' in page and "prefsNotice.kept" in page
    assert "this.prefsNotice = s.prefs_notice || null" in script


# --- automatic matchmaking ------------------------------------------------------

def test_other_programs_can_read_the_app_state(http_app, tmp_path, monkeypatch):
    # PowerShell, which also tries out every release, can't read an answer that contains an
    # empty name or two names that differ only in upper and lower case.
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path / "state"))
    app, _, _, request = http_app
    app.update = app.screen = None
    app.prefs, app.job, app.setup = server.load_prefs(), server.Job(), server.Setup()
    app.queue = server.Queue(app.job, app.prefs)
    app.auto = SimpleNamespace(status=dict)

    def names(pairs):
        keys = [key for key, _ in pairs]
        assert all(keys), keys
        assert len({key.lower() for key in keys}) == len(keys), keys
        return dict(pairs)

    def unreadable():
        raise OSError("Steam's files can't be read")
    for accounts, known in ((lambda: ["76561198000000001"], ["76561198000000001", "pc"]), (unreadable, ["pc"])):
        monkeypatch.setattr(server, "own_accounts", accounts)
        status, body = request("/api/state")
        assert status == 200
        state = json.loads(body, object_pairs_hook=names)
        assert state["version"] and state["own_displays"] is None
        status, body = request("/api/own-displays", "POST", {"X-Povforge-Token": session_token(request)},
                               json.dumps({"players": ["76561198000000001"]}))
        assert status == 200 and list(json.loads(body, object_pairs_hook=names)) == known


def test_failed_matchmaking_state_save_leaves_no_temporary_file(tmp_path, monkeypatch):
    store = tmp_path / "state"
    watcher = auto_mm.Watcher({"lang": "zh"}, store, inspect=lambda path: {}, queue=None,
                              game_busy=lambda: "", save_prefs=lambda prefs: None,
                              folder_finder=lambda: None, accounts_finder=lambda: [])
    watcher.seen = {"a.dem": {"at": 1.0}}
    watcher._save()
    assert json.loads(watcher.store.read_text(encoding="utf-8")) == {"a.dem": {"at": 1.0}}
    fail_replace_onto(monkeypatch, watcher.store)
    watcher.seen["b.dem"] = {"at": 2.0}
    watcher._save()
    assert list(json.loads(watcher.store.read_text(encoding="utf-8"))) == ["a.dem"]
    assert leftovers(watcher.store.parent) == []


# --- CS2 settings backup --------------------------------------------------------

def game_folders(tmp_path):
    steam = tmp_path / "steam"
    folder = steam / "userdata" / "1" / "730" / "local" / "cfg"
    folder.mkdir(parents=True)
    user = folder / "cs2_user_convars.vcfg"
    user.write_bytes(b"original user settings")
    csgo = tmp_path / "game" / "csgo"
    (csgo / "cfg").mkdir(parents=True)
    return steam, csgo, user


def test_interrupted_backup_leaves_no_half_written_pending_mark(tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path / "state"))
    steam, csgo, user = game_folders(tmp_path)
    original = Path.write_text

    def interrupted(path, text, **kwargs):
        if path.parent == settings_guard.guard_dir():
            original(path, text[:8], **kwargs)
            raise OSError("power lost")
        return original(path, text, **kwargs)
    monkeypatch.setattr(Path, "write_text", interrupted)
    with pytest.raises(OSError, match="power lost"):
        settings_guard.backup(steam, csgo)
    assert not settings_guard.pending(), "CS2 has not started: nothing needs restoring"
    monkeypatch.setattr(Path, "write_text", original)
    assert settings_guard.backup(steam, csgo) == 1
    assert settings_guard.pending()


@pytest.mark.parametrize("damaged", ['{"time": 1, "fil', "[]", '{"time": 1, "folders": [], "files": [{"path": 5}]}'])
def test_damaged_backup_list_is_explained_and_the_copies_are_never_deleted(tmp_path, monkeypatch, damaged):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path / "state"))
    steam, csgo, user = game_folders(tmp_path)
    settings_guard.backup(steam, csgo)
    user.write_bytes(b"recording settings")
    manifest = settings_guard.guard_dir() / "manifest.json"
    manifest.write_text(damaged, encoding="utf-8")
    copies = sorted(p.name for p in (settings_guard.guard_dir() / "files").iterdir())
    for action in (settings_guard.restore, lambda: settings_guard.backup(steam, csgo)):
        with pytest.raises(RuntimeError, match="can't be read") as raised:
            action()
        assert str(settings_guard.guard_dir() / "files") in str(raised.value)
        assert sorted(p.name for p in (settings_guard.guard_dir() / "files").iterdir()) == copies
        assert manifest.read_text(encoding="utf-8") == damaged
        assert user.read_bytes() == b"recording settings", "an unknown backup changes no game file"
    assert settings_guard.pending()
