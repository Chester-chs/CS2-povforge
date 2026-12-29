"""Ranking the user's own tracks for a video, and music from Openverse. No test
here reaches the network: every request goes to a stand-in."""
import email.message
import io
import json

import numpy as np
import pytest

from povforge import music_finder, music_sync

RATE = 8000
ID = "387f7aed-000a-411b-922d-4fbecd39afbd"


def clicks(seconds: float, every: float, first: float = 0.5) -> music_sync.Track:
    samples = np.zeros(int(RATE * seconds), dtype=np.float32)
    for t in np.arange(first, seconds - 0.2, every):
        i = int(t * RATE)
        samples[i:i + 80] = np.hanning(80)
    return music_sync.analyze_samples(samples, RATE)


def test_tempo_is_read_from_the_spacing_of_the_beats():
    assert abs(music_finder.tempo(clicks(30, 0.5)) - 120) <= 2
    assert abs(music_finder.tempo(clicks(30, 60 / 96)) - 96) <= 2
    assert music_finder.tempo(music_sync.analyze_samples(np.zeros(RATE * 5), RATE)) is None


def test_a_track_whose_beats_meet_the_kills_ranks_above_one_that_cannot():
    kills = [2.0, 4.0, 6.0, 8.0]
    on_beat = music_finder.fit(clicks(60, 0.5), kills, 10)
    assert on_beat["matched"] == on_beat["kills"] == 4 and on_beat["score"] == 1.0 and not on_beat["repeats"]
    # Beats 1.7 s apart cannot meet kills 2 s apart, wherever the track starts.
    off_beat = music_finder.fit(clicks(60, 1.7), kills, 10)
    assert off_beat["matched"] < 4 and off_beat["score"] < on_beat["score"]
    assert on_beat["bpm"] and on_beat["seconds"] == 60.0


def test_a_track_shorter_than_the_video_is_judged_as_it_repeats_and_ranked_lower():
    short = music_finder.fit(clicks(6, 0.5), [2.0, 8.0, 14.0], 20)
    assert short["repeats"] and short["start"] == 0.0
    assert short["matched"] == 3 and short["score"] == 0.8
    # Kills between the beats do not count, before the first beat and after the last one included.
    off = music_finder.fit(clicks(6, 0.5), [0.2, 2.25, 8.0, 11.9], 20)
    assert off["kills"] == 4 and off["matched"] == 1


def test_without_kills_or_beats_a_track_still_gets_an_answer_and_bad_input_is_refused():
    assert music_finder.fit(clicks(30, 0.5), [], 10)["score"] == 0.0
    silent = music_sync.analyze_samples(np.zeros(RATE * 30), RATE)
    assert music_finder.fit(silent, [1.0, 2.0], 10)["matched"] == 0
    # Times outside the video, text and NaN are left out instead of trusted.
    assert music_finder.fit(clicks(30, 0.5), [1.0, "2", -3, 99, float("nan")], 10)["kills"] == 1
    for kills, total in (("no", 10), ([1] * 2001, 10), ([1.0], 0), ([1.0], "10"), ([1.0], 10 ** 9)):
        with pytest.raises(ValueError):
            music_finder.fit(clicks(30, 0.5), kills, total)


def test_analysis_is_kept_until_the_file_changes(tmp_path, monkeypatch):
    song = tmp_path / "song.mp3"
    song.write_bytes(b"one")
    calls = []
    monkeypatch.setattr(music_sync, "analyze", lambda path, ffmpeg: calls.append(path) or clicks(20, 0.5))
    first = music_finder.analysed(song, "ffmpeg", tmp_path / "kept")
    again = music_finder.analysed(song, "ffmpeg", tmp_path / "kept")
    assert len(calls) == 1 and np.array_equal(first.beats, again.beats) and again.duration == first.duration
    song.write_bytes(b"another file now")
    music_finder.analysed(song, "ffmpeg", tmp_path / "kept")
    assert len(calls) == 2
    # A damaged kept file is analysed again instead of stopping the list.
    for kept in (tmp_path / "kept").glob("*.npz"):
        kept.write_bytes(b"not an archive")
    music_finder.analysed(song, "ffmpeg", tmp_path / "kept")
    assert len(calls) == 3 and not list((tmp_path / "kept").glob("*.writing.npz"))


def test_damaged_arrays_are_reanalysed_and_only_app_owned_archives_are_pruned(tmp_path, monkeypatch):
    cache, song = tmp_path / "cache", tmp_path / "track.wav"
    cache.mkdir()
    song.write_bytes(b"test input")
    own = cache / "personal.npz"
    own.write_bytes(b"irreplaceable")
    monkeypatch.setattr(music_finder, "KEPT_ANALYSES", 1)
    monkeypatch.setattr(music_sync, "analyze", lambda *a: clicks(10, .5))
    music_finder.analysed(song, "ffmpeg", cache)
    kept, = [f for f in cache.glob("*.npz") if f != own]
    np.savez(kept, duration=10., beats=[1., 2.], strengths=[1.], times=[.1, .2], energy=[1.])
    track = music_finder.analysed(song, "ffmpeg", cache)
    assert len(track.beats) == len(track.strengths) > 2 and len(track.times) == len(track.energy)
    assert own.read_bytes() == b"irreplaceable"


def result(**changed) -> dict:
    return {"id": ID, "title": "Night  Drive", "creator": "Some Artist", "license": "by", "license_version": "3.0",
            "license_url": "https://creativecommons.org/licenses/by/3.0/",
            "foreign_landing_url": "https://www.jamendo.com/track/1", "url": "https://files.example.org/1.mp3",
            "duration": 185000, "attribution": '"Night Drive" by Some Artist is licensed under CC BY 3.0.',
            "source": "jamendo", "mature": False, **changed}


class Reply(io.BytesIO):
    def __init__(self, body: bytes, kind: str = "application/json", length=None):
        super().__init__(body)
        self.headers = email.message.Message()
        self.headers["Content-Type"] = kind
        if length is not None:
            self.headers["Content-Length"] = str(length)


def answers(monkeypatch, replies: dict) -> list:
    asked = []

    def fake_open(url, timeout):
        asked.append(url)
        for start, reply in replies.items():
            if url.startswith(start):
                return reply() if callable(reply) else reply
        raise music_finder.Unavailable("offline")
    monkeypatch.setattr(music_finder, "_open", fake_open)
    return asked


def test_search_asks_only_for_free_licences_and_keeps_only_what_can_be_offered(monkeypatch):
    found = [result(), result(id="not-an-id"), result(license="by-nc"), result(url="http://files.example.org/1.mp3"),
             result(mature=True), result(license="cc0", id=ID.replace("3", "4", 1), attribution=None, duration=None),
             "junk", result(url="https://user:secret@files.example.org/1.mp3"), result(url="https://files.example.org:8443/1.mp3")]
    asked = answers(monkeypatch, {music_finder.OPENVERSE: lambda: Reply(json.dumps({"results": found, "page_count": 40}).encode())})
    reply = music_finder.search("  fast   electronic ", "medium", 2)
    assert "q=fast+electronic" in asked[0] and "license=by%2Ccc0%2Cpdm" in asked[0]
    assert "category=music" in asked[0] and "length=medium" in asked[0] and "page=2" in asked[0]
    assert reply["pages"] == 10 and reply["page"] == 2 and reply["wide"] is False and len(asked) == 1
    first, second = reply["results"]
    assert first == {"id": ID, "title": "Night Drive", "creator": "Some Artist", "license": "CC BY 3.0",
                     "license_url": "https://creativecommons.org/licenses/by/3.0/", "page": "https://www.jamendo.com/track/1",
                     "preview": "https://files.example.org/1.mp3", "seconds": 185, "needs_credit": True, "source": "jamendo",
                     "credit": '"Night Drive" by Some Artist is licensed under CC BY 3.0.'}
    assert second["license"] == "CC0" and second["seconds"] is None and not second["needs_credit"]
    music_finder.search("x", "huge", 99)
    assert "length=" not in asked[-1] and "page=" in asked[-1]
    with pytest.raises(ValueError):
        music_finder.search("   ")


def test_words_with_no_track_filed_as_music_are_searched_among_all_audio(monkeypatch):
    def reply():
        found = [] if "category=music" in asked[-1] else [result()]
        return Reply(json.dumps({"results": found, "page_count": 3}).encode())
    asked = answers(monkeypatch, {music_finder.OPENVERSE: reply})
    first = music_finder.search("synthwave")
    assert ["category=music" in url for url in asked] == [True, False]
    assert first["wide"] is True and len(first["results"]) == 1 and first["pages"] == 3
    # The following pages go on where the first one found something.
    asked.clear()
    assert music_finder.search("synthwave", "", 2, True)["wide"] is True
    assert len(asked) == 1 and "category" not in asked[0] and "page=2" in asked[0]
    # A later page of music that is empty is the end of the list, not a reason to start another search.
    asked.clear()
    assert music_finder.search("synthwave", "", 2)["results"] == [] and len(asked) == 1


def test_search_reports_a_reply_it_cannot_read(monkeypatch):
    answers(monkeypatch, {music_finder.OPENVERSE: lambda: Reply(b"<html>down for maintenance</html>")})
    with pytest.raises(music_finder.Unavailable) as error:
        music_finder.search("anything")
    assert error.value.code == "unavailable"


def test_only_public_https_addresses_are_opened(monkeypatch):
    def resolves_to(address):
        monkeypatch.setattr(music_finder.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", (address, 443))])
    resolves_to("93.184.216.34")
    assert music_finder._public("https://files.example.org/a.mp3")
    for address in ("127.0.0.1", "10.0.0.5", "192.168.1.20", "169.254.169.254", "::1"):
        resolves_to(address)
        with pytest.raises(music_finder.Unavailable):
            music_finder._public("https://files.example.org/a.mp3")
    resolves_to("93.184.216.34")
    for url in ("http://files.example.org/a.mp3", "ftp://files.example.org/a", "https://files.example.org:8443/a",
                "https://name:word@files.example.org/a", "file:///C:/Windows/win.ini", "", None):
        with pytest.raises(music_finder.Unavailable):
            music_finder._public(url)
    # A redirect is checked the same way before it is followed.
    request = music_finder.urllib.request.Request("https://files.example.org/a.mp3")
    with pytest.raises(music_finder.Unavailable):
        music_finder._CheckedRedirects().redirect_request(request, None, 302, "Found", {}, "http://files.example.org/a.mp3")


def test_fetch_saves_the_track_with_its_credit(tmp_path, monkeypatch):
    asked = answers(monkeypatch, {
        f"{music_finder.OPENVERSE}{ID}/": lambda: Reply(json.dumps(result()).encode()),
        "https://files.example.org/1.mp3": lambda: Reply(b"ID3 pretend music", "audio/mpeg", 17)})
    entry = music_finder.fetch(ID, tmp_path / "music")
    saved = tmp_path / "music" / "Night Drive - Some Artist [387f7aed].mp3"
    assert entry == {"path": str(saved), "name": "Night Drive", "license": "CC BY 3.0", "link": "https://www.jamendo.com/track/1",
                     "credit": '"Night Drive" by Some Artist is licensed under CC BY 3.0.'}
    assert saved.read_bytes() == b"ID3 pretend music"
    credit = saved.with_name(saved.name + ".credit.txt").read_text(encoding="utf-8")
    assert "Night Drive" in credit and "https://www.jamendo.com/track/1" in credit and "licenses/by/3.0" in credit
    # The file's address is the one Openverse gives for this id, never one sent by the page.
    assert asked == [f"{music_finder.OPENVERSE}{ID}/", "https://files.example.org/1.mp3"]


@pytest.mark.parametrize("fault", ["wrong_id", "truncated"])
def test_no_download_is_published_for_a_mismatched_or_incomplete_reply(tmp_path, monkeypatch, fault):
    details = result(id=ID.replace("3", "4", 1)) if fault == "wrong_id" else result()
    asked = answers(monkeypatch, {
        f"{music_finder.OPENVERSE}{ID}/": lambda: Reply(json.dumps(details).encode()),
        "https://files.example.org/1.mp3": lambda: Reply(b"ID3", "audio/mpeg", 17)})
    with pytest.raises(music_finder.Unavailable):
        music_finder.fetch(ID, tmp_path)
    assert not list(tmp_path.iterdir())
    if fault == "wrong_id":
        assert len(asked) == 1


def test_malformed_search_metadata_does_not_hide_other_results(monkeypatch):
    items = [result(license=[]), result(duration=float("inf")), result(duration=10 ** 400), result()]
    answers(monkeypatch, {music_finder.OPENVERSE: lambda: Reply(json.dumps({"results":items}).encode())})
    assert music_finder.search("test")["results"][-1]["seconds"] == 185


def test_download_never_replaces_different_existing_work_or_its_credit(tmp_path, monkeypatch):
    answers(monkeypatch, {
        f"{music_finder.OPENVERSE}{ID}/": lambda: Reply(json.dumps(result()).encode()),
        "https://files.example.org/1.mp3": lambda: Reply(b"ID3 simulated", "audio/mpeg")})
    previous = tmp_path / "Night Drive - Some Artist [387f7aed].mp3"
    partial = previous.with_name(previous.name + ".part")
    credit = previous.with_name(previous.name + ".credit.txt")
    for path in (previous, partial, credit):
        path.write_bytes(b"previous work")
    entry = music_finder.fetch(ID, tmp_path)
    assert all(path.read_bytes() == b"previous work" for path in (previous, partial, credit))
    assert entry["path"] != str(previous)
    assert music_finder.fetch(ID, tmp_path)["path"] == entry["path"]


@pytest.mark.parametrize("first_has_credit", [True, False])
def test_concurrent_identical_tracks_keep_their_own_credits(tmp_path, monkeypatch, first_has_credit):
    target = tmp_path / "sample.mp3"
    first, second = tmp_path / "first.part", tmp_path / "second.part"
    first.write_bytes(b"same bytes")
    second.write_bytes(b"same bytes")
    publish = music_finder.publish_new
    competitor = []

    def race(source, dest):
        if source == first and dest == target:
            if not first_has_credit:
                publish(source, dest)
            competitor.append(music_finder._publish_track(second, target, "second credit\n"))
            if not first_has_credit:
                return
        publish(source, dest)

    monkeypatch.setattr(music_finder, "publish_new", race)
    ours = music_finder._publish_track(first, target, "first credit\n")
    theirs, = competitor
    assert ours != theirs
    for path, credit in ((ours, "first credit"), (theirs, "second credit")):
        assert path.read_bytes() == b"same bytes"
        assert path.with_name(path.name + ".credit.txt").read_text(encoding="utf-8").strip() == credit


def test_lost_track_name_never_attaches_credit_to_an_unrelated_file(tmp_path, monkeypatch):
    target, part = tmp_path / "song.mp3", tmp_path / "download.part"
    part.write_bytes(b"our download")
    publish = music_finder.publish_new

    def race(src, dest):
        if dest == target:
            dest.write_bytes(b"someone else's file")
        publish(src, dest)

    monkeypatch.setattr(music_finder, "publish_new", race)
    result = music_finder._publish_track(part, target, "our credit\n")
    assert target.read_bytes() == b"someone else's file"
    assert not target.with_name(target.name + ".credit.txt").exists()
    assert result.read_bytes() == b"our download"


@pytest.mark.parametrize("reply, code", [
    (lambda: Reply(b"<html>sign in</html>", "text/html"), "not_audio"),
    # Called music by the server, but a list of other files that FFmpeg would follow.
    (lambda: Reply(b"#EXTM3U\n#EXTINF:10,\nfile:///C:/Users/secret.mp3\n", "audio/mpeg"), "not_audio"),
    (lambda: Reply(b"\xef\xbb\xbf\r\nffconcat version 1.0\nfile 'C:/x.mp3'\n", "audio/mpeg"), "not_audio"),
    (lambda: Reply(b"x", "audio/mpeg", 201), "too_large"),
    (lambda: Reply(b"x" * 300, "audio/mpeg"), "too_large"),          # no length declared, then too much arrives
    (lambda: Reply(b"", "audio/mpeg"), "unavailable"),
])
def test_fetch_refuses_what_is_not_a_reasonable_music_file(tmp_path, monkeypatch, reply, code):
    monkeypatch.setattr(music_finder, "MAX_BYTES", 200)
    answers(monkeypatch, {f"{music_finder.OPENVERSE}{ID}/": lambda: Reply(json.dumps(result()).encode()),
                          "https://files.example.org/1.mp3": reply})
    with pytest.raises(music_finder.Unavailable) as error:
        music_finder.fetch(ID, tmp_path / "music")
    assert error.value.code == code
    assert not (tmp_path / "music").exists() or not list((tmp_path / "music").iterdir())


def test_fetch_refuses_an_id_it_does_not_know_and_a_track_under_another_licence(tmp_path, monkeypatch):
    asked = answers(monkeypatch, {f"{music_finder.OPENVERSE}{ID}/": lambda: Reply(json.dumps(result(license="by-nc-nd")).encode())})
    for bad in ("../../etc/passwd", "https://files.example.org/1.mp3", "", None, ID.upper()):
        with pytest.raises(ValueError):
            music_finder.fetch(bad, tmp_path)
    assert asked == []
    with pytest.raises(music_finder.Unavailable):
        music_finder.fetch(ID, tmp_path)
    assert not list(tmp_path.iterdir())


def test_file_names_cannot_leave_the_music_folder():
    name = music_finder._file_name({"title": "..\\..\\evil/../name: <a>|?*", "creator": "CON", "id": ID})
    assert not any(c in name for c in '\\/:<>|?*"') and name.endswith("[387f7aed]") and ".." not in name
    assert music_finder._file_name({"title": "///", "creator": "", "id": ID}) == "music [387f7aed]"
