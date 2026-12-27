"""No personal Steam files, external requests or real installations in these checks."""
import hashlib
import json
import threading
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from povforge import auto_mm, hlae, own_video, selfupdate
from povforge.agent.bridge import Bridge
from povforge.gui import server, updater
from test_gui_security import http_app, session_token  # noqa: F401


SID = "76561198000000003"


def test_default_application_binds_only_loopback_and_starts_no_mcp(tmp_path, monkeypatch):
    """Exercise the real GUI socket without opening a window or accessing a game."""
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path))
    prefs = server.load_prefs()
    assert prefs["agent_access"] is prefs["agent_http"] is False
    agent = Bridge(prefs, tmp_path)
    monkeypatch.setattr(agent, "_run_http", lambda: pytest.fail("MCP must be opt-in"))
    cleanup = SimpleNamespace(close=lambda: None)
    app = SimpleNamespace(agent=agent, prefs=prefs, references=cleanup, checker=cleanup)
    monkeypatch.setattr(server, "App", lambda: app)
    monkeypatch.setattr(server, "threading", SimpleNamespace(
        Thread=lambda **kw: SimpleNamespace(start=lambda: None), Lock=threading.Lock))
    bound = []
    class CheckSocket(server.ThreadingHTTPServer):
        def serve_forever(self):
            address, port = self.socket.getsockname()
            bound.append(address)
            assert port > 0 and agent.url == f"http://127.0.0.1:{port}/"
            assert agent.child is None and not agent.file.exists()
    monkeypatch.setattr(server, "ThreadingHTTPServer", CheckSocket)
    server.main(open_browser=False)
    assert bound == ["127.0.0.1"]


def test_matchmaking_off_never_scans_accounts_or_exposes_cached_ids(tmp_path):
    reads = []
    prefs = {"auto_mm": False}
    watcher = auto_mm.Watcher(prefs, tmp_path, inspect=None, game_busy=None, queue=None,
                              accounts_finder=lambda: reads.append("accounts") or [{"steamid": SID, "name": "A"}],
                              folder_finder=lambda: None)
    assert watcher.status()["accounts"] == []
    assert watcher.accounts(refresh=True) == []
    assert watcher.account() is None
    assert not reads
    watcher.configure({"enabled": True})
    assert watcher.status()["steamid"] == SID
    watcher.configure({"steamid": SID})
    watcher.configure({"enabled": False})
    assert not watcher.status()["accounts"] and not watcher._accounts
    assert SID not in json.dumps(prefs)
    assert reads == ["accounts"]
    with pytest.raises(ValueError):
        watcher.configure({"enabled": "false"})


def test_idle_and_player_resolution_do_not_read_login_history(http_app, tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path / "state"))
    app, _, _, request = http_app
    app.update = app.screen = None
    app.prefs, app.job, app.setup = server.load_prefs(), server.Job(), SimpleNamespace(status=dict)
    app.queue = server.Queue(app.job, app.prefs)
    reads = []
    app.auto = auto_mm.Watcher(app.prefs, tmp_path, inspect=None, game_busy=None, queue=None,
                               accounts_finder=lambda: reads.append("watcher") or [], folder_finder=lambda: None)
    monkeypatch.setattr(auto_mm, "detect_accounts", lambda: reads.append(1) or [])
    steam = tmp_path / "mock-steam"
    monkeypatch.setattr(hlae, "_steam_dir", lambda: steam)
    video = own_video.video_file(steam, SID)
    video.parent.mkdir(parents=True)
    video.write_text('"setting.defaultres" "1280"\n"setting.defaultresheight" "960"')
    status, response = request("/api/state")
    assert status == 200 and SID not in response.decode()
    assert not reads
    monkeypatch.setattr(server, "own_accounts", lambda: [])
    assert server.own_displays({}, [SID])[SID]["size"] == (1280, 960)
    assert server.player_look({}, SID, "fixture", lookup=lambda **k: pytest.fail("online"))["state"] == "own"
    assert not reads
    headers = {"X-Povforge-Token": session_token(request)}
    status, response = request("/api/auto-mm", "POST", headers, json.dumps({"refresh": True}))
    assert status == 200 and not json.loads(response)["auto"]["accounts"] and not reads
    status, response = request("/api/own-displays", "POST", headers, json.dumps({"players": [SID]}))
    assert status == 200 and json.loads(response)[SID]["size"] == [1280, 960]
    assert not reads


@pytest.mark.parametrize("change", ["switch", "restart"])
def test_matchmaking_drops_stale_work_while_reading(tmp_path, change):
    from test_auto_mm import make, info
    def inspect(path):
        if change == "restart":
            watcher.configure({"enabled": False})
            watcher.configure({"enabled": True})
        else:
            watcher.configure({"steamid": SID})
        return info(path)
    watcher, replays, queue, *_ = make(tmp_path, inspect=inspect)
    watcher.configure({"enabled": True})
    watcher.process(replays, replays / "match.dem")
    assert not queue.reels and not queue.matches


def test_picture_and_link_edits_do_not_authorize_nickname_search(http_app, tmp_path, monkeypatch):
    from povforge import pro_settings
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path))
    monkeypatch.setattr(server, "own_accounts", lambda: [])
    monkeypatch.setattr(hlae, "_steam_dir", lambda: None)
    monkeypatch.setattr(pro_settings, "lookup", lambda **kw: pytest.fail("unexpected ProSettings query"))
    app, _, _, request = http_app
    headers = {"X-Povforge-Token": session_token(request)}
    for supplied in ({"url":""}, {"url":"auto"}, {"picture":"4:3-pad"}):
        body = {"steamid":SID, "name":"mock", "refresh":True, **supplied}
        status, raw = request("/api/player-look", "POST", headers, json.dumps(body))
        assert status == 200 and json.loads(raw)["look"]["state"] == "local"
    assert app.prefs["player_pictures"][SID] == "4:3-pad"


def test_no_automatic_lookup_by_private_nickname(tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path))
    monkeypatch.setattr(server, "own_accounts", lambda: [])
    monkeypatch.setattr(hlae, "_steam_dir", lambda: None)
    calls = []
    def lookup(url):
        calls.append(url)
        return {"resolution": "1280x960"}
    assert server.player_look({}, SID, "Private Nick", lookup=lookup)["state"] == "local"
    assert calls == []
    server.player_look({}, SID, "Private Nick", lookup=lookup, refresh=True)
    assert calls == ["https://prosettings.net/players/private-nick/"]


def test_no_delta_without_external_manifest_digest(monkeypatch):
    up = updater.Updater("1.0", lambda: False, lambda: None)
    up.info = {"zip": "https://example.invalid/archive.zip"}
    seen = []
    monkeypatch.setattr(updater, "can_self_update", lambda: True)
    monkeypatch.setattr(up, "_delta", lambda x: seen.append("delta"))
    monkeypatch.setattr(up, "_full", lambda x: seen.append("full"))
    up._work()
    assert seen == ["full"]


def test_file_conflict_never_falls_back_to_overwriting_it(monkeypatch):
    up = updater.Updater("1.0", lambda: False, lambda: None)
    up.info = {"zip": "https://example.invalid/archive.zip", "manifest_sha256": "a"*64}
    monkeypatch.setattr(updater, "can_self_update", lambda: True)
    def collision(info):
        raise selfupdate.LocalConflict("user file")
    monkeypatch.setattr(up, "_delta", collision)
    monkeypatch.setattr(up, "_full", lambda x: pytest.fail("must not overwrite local data"))
    up._work()
    assert up.state == "error" and up.error == "user file"


def test_release_pipeline_requires_installer_migration_and_checksum_verification():
    script = Path(".github/workflows/windows-app.yml").read_text(encoding="utf-8")
    assert selfupdate.ARCHIVE_MANIFEST == updater.MANIFEST_ASSET
    assert "Assert-ReleaseDownload" in script
    assert script.count("Assert-ReleaseDownload ") == 3
    assert "legacy-sentinel.txt" in script
    assert "gh release create" in script and updater.MANIFEST_ASSET in script.split("gh release create")[-1]
    assert "PovForge-privacy-v2.txt" in Path("packaging/povforge.iss").read_text(encoding="utf-8")
    for lang in ("zh-CN", "en"):
        assert "127.0.0.1" in Path(f"packaging/privacy.{lang}.txt").read_text(encoding="utf-8")


def test_only_tracked_intact_files_may_be_removed(tmp_path):
    app = tmp_path / "app"
    app.mkdir()
    (app / "PovForge.exe").write_bytes(b"old")
    (app / "user.txt").write_bytes(b"keep")
    (app / "retired.dll").write_bytes(b"retired")
    (app / "edited.txt").write_bytes(b"changed")
    new = {"version": "2", "files": {"PovForge.exe": {"size": 3, "sha256": hashlib.sha256(b"new").hexdigest()}}}
    archive = tmp_path / "fixture.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("PovForge/manifest.json", json.dumps(new))
        z.writestr("PovForge/PovForge.exe", b"new")
    plan = selfupdate.prepare(app, archive, "1", tmp_path / "a")
    assert not plan["removed"]
    old = selfupdate.make_manifest(app, "1")
    del old["files"]["user.txt"]
    old["files"]["edited.txt"]["sha256"] = hashlib.sha256(b"original").hexdigest()
    (app / "manifest.json").write_text(json.dumps(old))
    plan = selfupdate.prepare(app, archive, "1", tmp_path / "b")
    assert plan["removed"] == ["retired.dll"]


def test_no_recursive_uninstall_or_overinstall_of_user_files():
    inno = Path("packaging/povforge.iss").read_text(encoding="utf-8").casefold()
    assert "filesandordirs" not in inno
    assert "uninstalllogmode=overwrite" in inno


@pytest.mark.parametrize("immutable, digest, tag, accepted", [
    (True, "sha256:" + "a" * 64, "v1.2.0", True),
    (False, "sha256:" + "a" * 64, "v1.2.0", False),
    (True, "sha256:" + "a" * 64, "v1.1.0", False),
    (True, "sha256:invalid", "v1.2.0", False),
])
def test_delta_metadata_must_be_an_independent_asset_for_the_same_locked_release(monkeypatch, immutable, digest, tag, accepted):
    import io
    import urllib.request
    release = {"tag_name": "v1.2.0", "immutable": immutable, "assets": [
        {"name": updater.MANIFEST_ASSET, "digest": digest,
         "browser_download_url": updater.DOWNLOADS + tag + "/" + updater.MANIFEST_ASSET}]}
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: io.BytesIO(json.dumps(release).encode()))
    info = updater.latest_release()
    assert info.get("manifest_sha256") == ("a" * 64 if accepted else None)
