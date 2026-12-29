"""The music requests of the page and the two switches that allow them. Nothing here
reaches the network or runs FFmpeg: both are replaced by stand-ins."""
import http.client as client
import json
import re
import subprocess
import threading
from http.server import ThreadingHTTPServer
from types import SimpleNamespace

import numpy as np
import pytest

from povforge import music_finder, music_sync, tools
from povforge.gui import music, prefs as saved_prefs, server

ID = "387f7aed-000a-411b-922d-4fbecd39afbd"


@pytest.fixture
def prefs(tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path / "state"))
    loaded = server.load_prefs()
    loaded["output"] = str(tmp_path / "videos")
    return loaded


def click_track(seconds=60, every=0.5) -> music_sync.Track:
    samples = np.zeros(8000 * seconds, dtype=np.float32)
    for t in np.arange(0.5, seconds - 0.2, every):
        samples[int(t * 8000):int(t * 8000) + 80] = np.hanning(80)
    return music_sync.analyze_samples(samples, 8000)


def test_recommending_is_on_and_searching_is_off_until_the_user_turns_it_on(prefs):
    assert prefs["music_recommend"] is True and prefs["music_online"] is False
    server.save_prefs(prefs)
    (server.app_dir() / "app.json").write_text(json.dumps({"music_online": "yes", "music_recommend": 0}))
    loaded = server.load_prefs()
    assert loaded["music_recommend"] is True and loaded["music_online"] is False


def test_the_music_list_keeps_a_credit_and_drops_what_it_does_not_know():
    kept = saved_prefs.music_entries([
        {"path": "C:/m/a.mp3", "name": "A" * 200, "credit": "c" * 900, "license": "CC BY 3.0",
         "link": "https://www.jamendo.com/track/1", "anything": "else"},
        {"path": "C:/m/b.mp3", "link": "http://plain.example.org/", "credit": 7, "license": ""},
        {"name": "no path"}, "junk", None])
    assert kept == [{"path": "C:/m/a.mp3", "name": "A" * 80, "credit": "c" * 400, "license": "CC BY 3.0",
                     "link": "https://www.jamendo.com/track/1"},
                    {"path": "C:/m/b.mp3", "name": ""}]
    assert len(saved_prefs.music_entries([{"path": f"C:/m/{i}.mp3"} for i in range(80)])) == saved_prefs.MUSIC_LIBRARY_MAX
    assert saved_prefs.music_entries("not a list") == []


def test_a_track_of_the_list_is_scored_and_others_are_refused(prefs, tmp_path, monkeypatch):
    song = tmp_path / "song.mp3"
    song.write_bytes(b"pretend")
    decoded = []
    monkeypatch.setattr(tools, "find_ffmpeg", lambda *a: "ffmpeg")
    monkeypatch.setattr(music_sync, "analyze", lambda path, ffmpeg: decoded.append(path) or click_track())
    prefs["music_library"] = [{"path": str(song), "name": "Song"}]
    body = {"path": str(song), "kills": [2.0, 4.0, 6.0], "total": 10}

    answer, status = music.score(prefs, body)
    assert status == 200 and answer["matched"] == 3 and answer["kills"] == 3 and answer["score"] == 1.0
    assert 0 <= answer["energy"] <= 1 and answer["bpm"] and not answer["repeats"]
    # Asked again, the kept analysis answers: the file is not decoded a second time.
    assert music.score(prefs, body)[1] == 200 and len(decoded) == 1

    assert music.score(prefs, {**body, "path": str(tmp_path / "other.mp3")}) == ({"error": "unknown"}, 404)
    assert music.score(prefs, {**body, "path": ["x"]}) == ({"error": "unknown"}, 404)
    relative = {**prefs, "music_library": [{"path": "song.mp3", "name": "Relative"}]}
    assert music.score(relative, {**body, "path": "song.mp3"}) == ({"error": "missing"}, 404)
    assert music.score(prefs, {**body, "kills": "soon"}) == ({"error": "invalid"}, 400)
    assert music.score(prefs, {**body, "total": -1}) == ({"error": "invalid"}, 400)
    song.unlink()
    assert music.score(prefs, body) == ({"error": "missing"}, 404)
    assert music.score({**prefs, "music_recommend": False}, body) == ({"error": "off"}, 403)


def test_a_track_that_cannot_be_decoded_and_a_missing_ffmpeg_are_reported(prefs, tmp_path, monkeypatch):
    song = tmp_path / "broken.mp3"
    song.write_bytes(b"not music")
    prefs["music_library"] = [{"path": str(song), "name": "Broken"}]
    body = {"path": str(song), "kills": [1.0], "total": 5}
    monkeypatch.setattr(tools, "find_ffmpeg", lambda *a: None)
    assert music.score(prefs, body) == ({"error": "no_ffmpeg"}, 409)
    monkeypatch.setattr(tools, "find_ffmpeg", lambda *a: "ffmpeg")

    def fails(path, ffmpeg):
        raise subprocess.CalledProcessError(1, "ffprobe")
    monkeypatch.setattr(music_sync, "analyze", fails)
    assert music.score(prefs, body) == ({"error": "unreadable"}, 422)


def test_nothing_is_searched_or_downloaded_while_the_switch_is_off(prefs, monkeypatch):
    def reached(*a, **k):
        raise AssertionError("the network part was reached with the switch off")
    for name in ("search", "fetch", "_open"):
        monkeypatch.setattr(music_finder, name, reached)
    assert music.search(prefs, {"query": "fast"}) == ({"error": "off"}, 403)
    assert music.add(prefs, {"id": ID}) == ({"error": "off"}, 403)
    # Only the real True opens it: a page cannot send something that merely looks true.
    assert music.search({**prefs, "music_online": 1}, {"query": "fast"})[1] == 403


@pytest.mark.parametrize("change", ["full", "off"])
def test_a_waiting_addition_rechecks_the_music_list_and_online_switch(prefs, monkeypatch, change):
    from contextlib import contextmanager
    prefs["music_online"] = True

    @contextmanager
    def turn():
        if change == "off":
            prefs["music_online"] = False
        else:
            prefs["music_library"] = [{"path": f"music-{i}.mp3"} for i in range(saved_prefs.MUSIC_LIBRARY_MAX)]
        yield

    monkeypatch.setattr(music, "_DOWNLOAD", turn())
    monkeypatch.setattr(music_finder, "fetch", lambda *a: pytest.fail("no longer allowed"))
    assert music.add(prefs, {"id": ID}) == ({"error": change}, 403 if change == "off" else 409)


def test_search_passes_the_answer_on_and_names_what_went_wrong(prefs, monkeypatch):
    prefs["music_online"] = True
    asked = []
    monkeypatch.setattr(music_finder, "search",
                        lambda *a: asked.append(a) or {"results": [], "page": 1, "pages": 1})
    assert music.search(prefs, {"query": "fast", "length": "medium", "page": 2}) == ({"results": [], "page": 1, "pages": 1}, 200)
    assert music.search(prefs, {"query": "fast", "page": 2, "wide": True})[1] == 200
    assert asked == [("fast", "medium", 2, False), ("fast", None, 2, True)]
    monkeypatch.undo()
    assert music.search(prefs, {"query": "   "}) == ({"error": "empty"}, 400)
    for code in ("offline", "busy", "unavailable"):
        def fails(url, timeout, code=code):
            raise music_finder.Unavailable(code)
        monkeypatch.setattr(music_finder, "_open", fails)
        assert music.search(prefs, {"query": "fast"}) == ({"error": code}, 502)


def test_a_downloaded_track_joins_the_list_with_its_credit(prefs, tmp_path, monkeypatch):
    prefs["music_online"] = True
    folders = []

    def fetched(track_id, folder):
        folders.append(folder)
        return {"path": str(folder / "Night Drive.mp3"), "name": "Night Drive", "credit": "Night Drive by Some Artist",
                "license": "CC BY 3.0", "link": "https://www.jamendo.com/track/1"}
    monkeypatch.setattr(music_finder, "fetch", fetched)
    prefs["music_library"] = [{"path": "C:/m/own.mp3", "name": "Own"}]
    answer, status = music.add(prefs, {"id": ID})
    assert status == 200 and folders == [tmp_path / "videos" / saved_prefs.MUSIC_DIR_NAME]
    assert answer["path"].endswith("Night Drive.mp3")
    assert answer["prefs"]["music_library"] == [
        {"path": "C:/m/own.mp3", "name": "Own"},
        {"path": answer["path"], "name": "Night Drive", "credit": "Night Drive by Some Artist",
         "license": "CC BY 3.0", "link": "https://www.jamendo.com/track/1"}]
    assert server.load_prefs()["music_library"] == answer["prefs"]["music_library"], "the list is saved, not only returned"
    # Adding the same track again replaces its entry instead of listing it twice.
    assert len(music.add(prefs, {"id": ID})[0]["prefs"]["music_library"]) == 2

    def refuses(track_id, folder):
        raise music_finder.Unavailable("too_large")
    monkeypatch.setattr(music_finder, "fetch", refuses)
    assert music.add(prefs, {"id": ID}) == ({"error": "too_large"}, 502)
    monkeypatch.undo()
    assert music.add(prefs, {"id": "../../somewhere"}) == ({"error": "invalid"}, 400)
    prefs["music_library"] = [{"path": f"C:/m/{i}.mp3", "name": str(i)} for i in range(saved_prefs.MUSIC_LIBRARY_MAX)]
    assert music.add(prefs, {"id": ID}) == ({"error": "full"}, 409)


def test_the_page_reaches_the_music_requests_and_saves_the_switches(prefs, monkeypatch):
    app = SimpleNamespace(prefs=prefs, last_seen=0, window=None)
    http = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app))
    worker = threading.Thread(target=http.serve_forever, daemon=True)
    worker.start()
    connection = client.HTTPConnection("127.0.0.1", http.server_port, timeout=3)
    try:
        connection.request("GET", "/")
        token = re.search(rb'name="povforge-token" content="([^"]+)"', connection.getresponse().read())[1].decode()

        def post(path, data, sent=token):
            connection.request("POST", path, json.dumps(data), {"Content-Type": "application/json", "X-Povforge-Token": sent})
            response = connection.getresponse()
            return response.status, json.loads(response.read())

        assert post("/api/music/search", {"query": "fast"}) == (403, {"error": "off"})
        assert post("/api/music/add", {"id": ID}) == (403, {"error": "off"})
        assert post("/api/music/score", {"path": "C:/nowhere.mp3", "kills": [], "total": 5}) == (404, {"error": "unknown"})
        assert post("/api/music/search", ["not", "an", "object"]) == (403, {"error": "off"})

        for refused in ("true", 1, None):
            assert post("/api/prefs", {"music_online": refused})[1]["music_online"] is False, refused
        status, data = post("/api/prefs", {"music_online": True, "music_recommend": False})
        assert status == 200 and data["music_online"] is True and data["music_recommend"] is False
        assert server.load_prefs()["music_online"] is True

        monkeypatch.setattr(music_finder, "search", lambda *a: {"results": [], "page": 1, "pages": 1})
        assert post("/api/music/search", {"query": "fast"}) == (200, {"results": [], "page": 1, "pages": 1})
        assert post("/api/music/score", {"path": "x", "kills": [], "total": 5}) == (403, {"error": "off"})
        # Like every other request that changes or fetches something, these need the page's token.
        assert post("/api/music/search", {"query": "fast"}, sent="wrong")[0] == 403
    finally:
        connection.close()
        http.shutdown()
        http.server_close()
        worker.join(3)


def test_the_file_window_opens_where_the_music_is_and_takes_several_tracks(prefs, tmp_path, monkeypatch):
    folder = tmp_path / "配乐"
    folder.mkdir()
    prefs["music_library"] = [{"path": str(folder / "old.m4a"), "name": "old"}]
    asked = []

    def pick(initial, kind="demo", *, multiple=False):
        asked.append((initial, kind, multiple))
        return [str(folder / "a.m4a"), str(folder / "b.m4a")] if multiple else str(folder / "a.m4a")

    monkeypatch.setattr(server, "pick_file", pick)
    app = SimpleNamespace(prefs=prefs, last_seen=0, window=None)
    http = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app))
    worker = threading.Thread(target=http.serve_forever, daemon=True)
    worker.start()
    connection = client.HTTPConnection("127.0.0.1", http.server_port, timeout=3)
    try:
        connection.request("GET", "/")
        token = re.search(rb'name="povforge-token" content="([^"]+)"', connection.getresponse().read())[1].decode()

        def post(data):
            connection.request("POST", "/api/pick", json.dumps(data), {"Content-Type": "application/json", "X-Povforge-Token": token})
            response = connection.getresponse()
            return response.status, json.loads(response.read())

        assert post({"kind": "audio", "multiple": True}) == (200, {"paths": [str(folder / "a.m4a"), str(folder / "b.m4a")]})
        assert post({"kind": "audio"}) == (200, {"path": str(folder / "a.m4a")})
        assert post({"kind": "video", "multiple": True}) == (200, {"path": str(folder / "a.m4a")})   # several: music only
        assert asked[:2] == [(str(folder), "audio", True), (str(folder), "audio", False)]
        assert asked[2][1:] == ("video", False)
    finally:
        connection.close()
        http.shutdown()
        http.server_close()
        worker.join(3)
