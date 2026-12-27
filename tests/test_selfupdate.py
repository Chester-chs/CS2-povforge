"""Incremental updates: only changed files are downloaded (over HTTP range
requests, through a redirect like GitHub's), then swapped in by the PowerShell
step, which puts everything back if something fails."""

import hashlib
import io
import json
import os
import shutil
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from povforge import selfupdate as su

POWERSHELL = shutil.which(os.environ.get("POVFORGE_POWERSHELL", "powershell.exe")) or shutil.which("pwsh")


def write(root: Path, files: dict) -> Path:
    for rel, data in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    return root


@pytest.fixture
def release(tmp_path):
    """v1 installed; v2 published as PovForge-windows.zip behind a redirect."""
    big = os.urandom(3 << 20)
    old = write(tmp_path / "app", {"PovForge.exe": b"exe v1", "_internal/lib.dll": b"lib v1", "ffmpeg/ffmpeg.exe": big,
                                   "_internal/gone.txt": b"old only", "unins000.exe": b"uninstaller",
                                   su.INSTALL_NOTICE: b"notice"})
    new = write(tmp_path / "v2", {"PovForge.exe": b"exe v2", "_internal/lib.dll": b"lib v1", "ffmpeg/ffmpeg.exe": big,
                                  "_internal/new.txt": b"new in v2"})
    (new / "manifest.json").write_text(json.dumps(su.make_manifest(new, "2.0")))
    (old / "manifest.json").write_text(json.dumps(su.make_manifest(old, "1.0")))
    z = tmp_path / "PovForge-windows.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as f:
        for p in sorted(new.rglob("*")):
            if p.is_file():
                f.write(p, "PovForge/" + p.relative_to(new).as_posix())
    data, hits = z.read_bytes(), []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path == "/download/PovForge-windows.zip":          # like github.com -> file server
                self.send_response(302)
                self.send_header("Location", "/files/zip")
                self.end_headers()
                return
            a, b = self.headers["Range"].split("=")[1].split("-")
            a, b = int(a), min(int(b), len(data) - 1)
            hits.append(b - a + 1)
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {a}-{b}/{len(data)}")
            self.send_header("Content-Length", str(b - a + 1))
            self.end_headers()
            self.wfile.write(data[a:b + 1])
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield old, new, f"http://127.0.0.1:{srv.server_address[1]}/download/PovForge-windows.zip", hits
    srv.shutdown()


def test_only_changed_files_are_downloaded(release, tmp_path):
    old, new, url, hits = release
    plan = su.prepare(old, url, "1.0", tmp_path / "work",
                      manifest_sha256=su.file_hash(new / "manifest.json"), expected_version="2.0")
    assert sorted(plan["changed"]) == ["PovForge.exe", "_internal/new.txt"]
    assert plan["removed"] == ["_internal/gone.txt"]                  # the uninstaller is kept
    assert sum(hits) < 300_000                                       # the 3 MB file was not fetched
    assert (tmp_path / "work/stage/PovForge.exe").read_bytes() == b"exe v2"


@pytest.mark.skipif(POWERSHELL is None, reason="needs PowerShell")
def test_apply_swaps_files_in(release, tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_POWERSHELL", POWERSHELL)
    old, new, url, _ = release
    work = tmp_path / "work"
    plan = su.prepare(old, url, "1.0", work, manifest_sha256=su.file_hash(new / "manifest.json"))
    here = write(tmp_path / "here", {"logs/keep.txt": b""})
    monkeypatch.chdir(here)                                           # self-update --log logs/update.log
    assert su.apply(old, work, plan, Path("logs/update.log"), relaunch=False, wait=True) == 0
    assert su.make_manifest(old, "2.0")["files"] == json.loads((new / "manifest.json").read_text())["files"]
    assert (old / "unins000.exe").exists() and not (old / "_internal/gone.txt").exists()
    assert json.loads((old / "manifest.json").read_text())["version"] == "2.0"
    assert not work.exists()                                          # cleaned up
    assert "updated to 2.0" in (here / "logs/update.log").read_text(encoding="utf-8")


@pytest.mark.skipif(POWERSHELL is None, reason="needs PowerShell")
def test_a_failed_swap_puts_the_old_files_back(release, tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_POWERSHELL", POWERSHELL)
    old, new, url, _ = release
    before = su.make_manifest(old, "1.0")
    work = tmp_path / "work"
    plan = su.prepare(old, url, "1.0", work, manifest_sha256=su.file_hash(new / "manifest.json"))
    (work / "stage/_internal/new.txt").unlink()                       # the second copy will fail
    assert su.apply(old, work, plan, tmp_path / "update.log", relaunch=False, wait=True) == 1
    assert su.make_manifest(old, "1.0")["files"] == before["files"]   # exactly as before
    assert "putting the old files back" in (tmp_path / "update.log").read_text(encoding="utf-8")


@pytest.mark.skipif(POWERSHELL is None or os.name != "nt", reason="needs Windows")
def test_files_of_the_last_update_still_in_use_do_not_stop_this_one(release, tmp_path, monkeypatch):
    """An AI client keeps the povforge-cli.exe it started running, also once an update has moved it
    aside. Windows lets nobody replace or delete it there, and the next update used to give up."""
    monkeypatch.setenv("POVFORGE_POWERSHELL", POWERSHELL)
    old, new, url, _ = release
    work = tmp_path / "work"
    write(work / "backup", {"PovForge.exe": b"exe v0", "_internal/gone.txt": b"v0", "_internal/other.txt": b"v0"})
    plan = su.prepare(old, url, "1.0", work, manifest_sha256=su.file_hash(new / "manifest.json"))
    with open(work / "backup/PovForge.exe", "rb"):
        assert su.apply(old, work, plan, tmp_path / "update.log", relaunch=False, wait=True) == 0
        assert su.make_manifest(old, "2.0")["files"] == json.loads((new / "manifest.json").read_text())["files"]
        left = [p.relative_to(work).as_posix() for p in work.rglob("*") if p.is_file()]
        assert left == ["backup/PovForge.exe"]                        # all that is not in use is gone
        assert su.unused_backup(work) == work / "backup-2"


def test_many_changed_files_come_down_in_few_requests(tmp_path):
    """The switch to separate code files changes thousands of small files at once."""
    import http.server
    app = write(tmp_path / "app", {"PovForge.exe": b"old"})
    (app / "manifest.json").write_text(json.dumps(su.make_manifest(app, "1.0")))
    new = write(tmp_path / "v2", {f"_internal/m{i:04d}.pyc": os.urandom(2000) for i in range(800)})
    (new / "manifest.json").write_text(json.dumps(su.make_manifest(new, "2.0")))
    z = tmp_path / "r.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as f:
        for p in sorted(new.rglob("*")):
            f.write(p, "PovForge/" + p.relative_to(new).as_posix())
    data, ranges = z.read_bytes(), []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            a, b = (int(x) for x in self.headers["Range"].split("=")[1].split("-"))
            b = min(b, len(data) - 1)
            ranges.append((a, b))
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {a}-{b}/{len(data)}")
            self.send_header("Content-Length", str(b - a + 1))
            self.end_headers()
            self.wfile.write(data[a:b + 1])
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        plan = su.prepare(app, f"http://127.0.0.1:{srv.server_address[1]}/r.zip", "1.0", tmp_path / "work",
                          manifest_sha256=su.file_hash(new / "manifest.json"))
    finally:
        srv.shutdown()
    assert len(plan["changed"]) == 800 and plan["removed"] == ["PovForge.exe"]
    assert len(ranges) < 15                                   # not one request per file


def test_online_manifest_must_match_the_independent_digest_and_version(release, tmp_path):
    old, new, url, hits = release
    work = tmp_path / "work"
    with pytest.raises(ValueError, match="trusted manifest"):
        su.prepare(old, url, "1.0", work)
    assert hits == []
    with pytest.raises(ValueError, match="checksum"):
        su.prepare(old, url, "1.0", work, manifest_sha256=hashlib.sha256(b"other").hexdigest())
    with pytest.raises(ValueError, match="version"):
        su.prepare(old, url, "1.0", work, manifest_sha256=su.file_hash(new / "manifest.json"), expected_version="3.0")
    assert not (work / "stage").exists()


def test_old_installer_must_be_replaced_before_any_incremental_update(release, tmp_path):
    old, new, url, hits = release
    (old / su.INSTALL_NOTICE).unlink()
    with pytest.raises(RuntimeError, match="full installer"):
        su.prepare(old, url, "1.0", tmp_path / "work", manifest_sha256=su.file_hash(new / "manifest.json"))
    assert not hits


@pytest.mark.parametrize("folder", [False, True])
def test_unrelated_files_and_folders_block_replacement(release, tmp_path, folder):
    old, new, url, _ = release
    conflict = old / "_internal/new.txt"
    if folder:
        conflict.mkdir()
        conflict = conflict / "personal.txt"
    conflict.write_bytes(b"keep")
    with pytest.raises(su.LocalConflict):
        su.prepare(old, url, "1.0", tmp_path / "work", manifest_sha256=su.file_hash(new / "manifest.json"))
    assert conflict.read_bytes() == b"keep"


@pytest.mark.skipif(POWERSHELL is None, reason="needs PowerShell")
def test_folder_arriving_after_staging_is_not_moved_or_deleted(release, tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_POWERSHELL", POWERSHELL)
    old, new, url, _ = release
    work = tmp_path / "work"
    plan = su.prepare(old, url, "1.0", work, manifest_sha256=su.file_hash(new / "manifest.json"))
    conflict = old / "_internal/new.txt"
    conflict.mkdir()
    (conflict / "note").write_bytes(b"mine")
    assert su.apply(old, work, plan, tmp_path / "log", relaunch=False, wait=True) == 1
    assert (conflict / "note").read_bytes() == b"mine"
    assert (old / "PovForge.exe").read_bytes() == b"exe v1"
    assert json.loads((old / su.MANIFEST).read_bytes())["version"] == "1.0"


def test_changed_install_file_is_repaired_even_if_the_local_list_says_it_matches(release, tmp_path):
    old, new, url, _ = release
    (old / "_internal/lib.dll").write_bytes(b"broken")
    plan = su.prepare(old, url, "1.0", tmp_path / "work", manifest_sha256=su.file_hash(new / "manifest.json"))
    assert "_internal/lib.dll" in plan["changed"]


@pytest.mark.skipif(POWERSHELL is None, reason="needs PowerShell")
def test_staging_change_blocks_install_and_preserves_existing_files(release, tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_POWERSHELL", POWERSHELL)
    old, new, url, _ = release
    work = tmp_path / "work"
    plan = su.prepare(old, url, "1.0", work, manifest_sha256=su.file_hash(new / "manifest.json"))
    (work / "stage/PovForge.exe").write_bytes(b"broken")
    assert su.apply(old, work, plan, tmp_path / "log", relaunch=False, wait=True) == 1
    assert (old / "PovForge.exe").read_bytes() == b"exe v1"


@pytest.mark.skipif(POWERSHELL is None, reason="needs PowerShell")
def test_retired_file_edited_after_staging_survives(release, tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_POWERSHELL", POWERSHELL)
    old, new, url, _ = release
    work = tmp_path / "work"
    plan = su.prepare(old, url, "1.0", work, manifest_sha256=su.file_hash(new / "manifest.json"))
    (old / "_internal/gone.txt").write_bytes(b"changed by user")
    assert su.apply(old, work, plan, tmp_path / "log", relaunch=False, wait=True) == 0
    assert (old / "_internal/gone.txt").read_bytes() == b"changed by user"


@pytest.mark.parametrize("prior", [None, {"version": "other", "files": {}}, {"version": "1.0", "files": {}}])
def test_missing_or_outdated_manifest_does_not_grant_ownership(tmp_path, prior):
    old = write(tmp_path / "app", {"_internal/new.txt": b"personal"})
    if prior is not None:
        (old / su.MANIFEST).write_text(json.dumps(prior))
    new = write(tmp_path / "v2", {"_internal/new.txt": b"release"})
    archive = tmp_path / "r.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr(su.ZIP_ROOT + su.ARCHIVE_MANIFEST, json.dumps(su.make_manifest(new, "2.0")))
        z.write(new / "_internal/new.txt", su.ZIP_ROOT + "_internal/new.txt")
    with pytest.raises(su.LocalConflict):
        su.prepare(old, archive, "1.0", tmp_path / "work")
    assert (old / "_internal/new.txt").read_bytes() == b"personal"
    assert not (tmp_path / "work/stage").exists()


def test_parent_file_is_a_conflict_before_staging(tmp_path):
    old = write(tmp_path / "app", {"folder": b"personal"})
    new = write(tmp_path / "v2", {"folder/new.txt": b"release"})
    archive = tmp_path / "r.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr(su.ZIP_ROOT + su.ARCHIVE_MANIFEST, json.dumps(su.make_manifest(new, "2.0")))
        z.write(new / "folder/new.txt", su.ZIP_ROOT + "folder/new.txt")
    with pytest.raises(su.LocalConflict):
        su.prepare(old, archive, "1.0", tmp_path / "work")
    assert (old / "folder").read_bytes() == b"personal"


@pytest.mark.skipif(POWERSHELL is None, reason="needs PowerShell")
def test_changed_local_manifest_aborts_and_rolls_back(release, tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_POWERSHELL", POWERSHELL)
    old, new, url, _ = release
    work = tmp_path / "work"
    plan = su.prepare(old, url, "1.0", work, manifest_sha256=su.file_hash(new / su.MANIFEST))
    (old / su.MANIFEST).write_bytes(b"concurrent update")
    assert su.apply(old, work, plan, tmp_path / "log", relaunch=False, wait=True) == 1
    assert (old / su.MANIFEST).read_bytes() == b"concurrent update"
    assert (old / "PovForge.exe").read_bytes() == b"exe v1"
    assert (old / "_internal/gone.txt").read_bytes() == b"old only"


def test_changed_legacy_archive_is_accepted_only_if_its_content_matches(tmp_path):
    app = tmp_path / "app"
    new = write(tmp_path / "v2", {"PovForge.exe": b"release"})
    encoded = json.dumps(su.make_manifest(new, "2.0")).encode()
    archive = tmp_path / "r.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr(su.ZIP_ROOT + su.MANIFEST, encoded)
        z.writestr(su.ZIP_ROOT + "PovForge.exe", b"altered")
    with pytest.raises(RuntimeError, match="checksum"):
        su.prepare(app, archive, "1.0", tmp_path / "work", manifest_sha256=hashlib.sha256(encoded).hexdigest())
    assert not app.exists()


def test_gui_delta_keeps_an_earlier_recovery_directory(tmp_path, monkeypatch):
    from povforge.gui import updater
    prior = write(tmp_path / "update", {"backup/file": b"recovery"})
    monkeypatch.setattr(updater, "app_dir", lambda: tmp_path)

    def interrupted(app, url, current, work, *args, **kwargs):
        assert work != prior and work.parent == tmp_path
        write(work, {"stage/partial": b"incomplete"})
        raise su.LocalConflict("cannot replace this file")

    monkeypatch.setattr(su, "prepare", interrupted)
    client = updater.Updater("1.0", lambda: False, lambda: pytest.fail("must not quit"))
    with pytest.raises(su.LocalConflict):
        client._delta({"zip": "fixture.zip", "version": "2.0", "manifest_sha256": "a" * 64})
    assert list(tmp_path.iterdir()) == [prior]
    assert (prior / "backup/file").read_bytes() == b"recovery"


@pytest.mark.parametrize("mode", ["duplicate", "incomplete"])
def test_incomplete_or_ambiguous_manifest_asset_disables_delta(mode, monkeypatch):
    from povforge.gui import updater
    asset = {"name": updater.MANIFEST_ASSET, "digest": "sha256:" + "a" * 64,
             "browser_download_url": updater.DOWNLOADS + "v2.0/" + updater.MANIFEST_ASSET,
             "state": "starter" if mode == "incomplete" else "uploaded"}
    data = {"tag_name": "v2.0", "immutable": True, "assets": [asset] * (2 if mode == "duplicate" else 1)}
    monkeypatch.setattr(su.urllib.request, "urlopen", lambda *a, **kw: io.BytesIO(json.dumps(data).encode()))
    assert "manifest_sha256" not in updater.latest_release()


@pytest.mark.parametrize("prefetch", [False, True])
def test_short_range_stops_download(prefetch, monkeypatch):
    class ShortResponse(io.BytesIO):
        status = 206
        headers = {"Content-Range": "bytes 0-0/128"}

        def geturl(self):
            return "https://example.invalid/fixture.zip"

    responses = iter((ShortResponse(b"0"), ShortResponse(b"")))
    monkeypatch.setattr(su.urllib.request, "urlopen", lambda *a, **kw: next(responses))
    with su.HttpRangeFile("https://example.invalid/fixture.zip") as remote:
        with pytest.raises(RuntimeError, match="Incomplete"):
            if prefetch:
                remote.prefetch(0, 10)
            else:
                remote.read(10)


@pytest.mark.skipif(POWERSHELL is None, reason="needs PowerShell")
def test_missing_manifest_rebuilt_from_intact_files_without_deleting_extras(tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_POWERSHELL", POWERSHELL)
    app = write(tmp_path / "app", {"PovForge.exe": b"release", "_internal/file": b"release"})
    expected = json.dumps(su.make_manifest(app, "2.0")).encode()
    archive = tmp_path / "archive.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr(su.ZIP_ROOT + su.ARCHIVE_MANIFEST, expected)
        for rel in ("PovForge.exe", "_internal/file"):
            z.write(app / rel, su.ZIP_ROOT + rel)
    write(app, {"personal.txt": b"mine", "_internal/personal.txt": b"mine"})
    work = tmp_path / "work"
    plan = su.prepare(app, archive, "1.0", work, manifest_sha256=hashlib.sha256(expected).hexdigest())
    assert not plan["changed"] and not plan["removed"]
    assert su.apply(app, work, plan, tmp_path / "log", relaunch=False, wait=True) == 0
    assert (app / su.MANIFEST).read_bytes() == expected
    for rel in ("personal.txt", "_internal/personal.txt"):
        assert (app / rel).read_bytes() == b"mine"
