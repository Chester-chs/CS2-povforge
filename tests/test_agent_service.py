"""The app's side of AI assistants (povforge.agent.service, bridge and client) through the
real request handler: the switch and token, short answers, rounds picked like the reel
page, added work that waits for an explicit start, and the checks before recording.
Demos are stand-ins; nothing is parsed, recorded or launched."""
import http.client
import json
import threading
from http.server import ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from povforge.agent import service
from povforge.agent.bridge import Bridge, http_token, read
from povforge.agent.client import OFF, AppClient, AppError
from povforge.gui import server
from test_gui import FakeJob

NIKO, M0NESY, ZYWOO, APEX = "76561198041683378", "76561198074762801", "76561198113666193", "76561197989430253"


def player(steamid, name, rounds, kills=0, deaths=0, **per_round):
    arrays = {f"rounds_{key}": [per_round.get(key, {}).get(r, 0 if key != "died" and key != "won" else False)
                                for r in range(1, rounds + 1)]
              for key in ("k", "hs", "clutch", "died", "won")}
    arrays["rounds_event_k"] = arrays["rounds_k"]
    return {"steamid": steamid, "name": name, "k": kills, "d": deaths, "a": 2, "adr": 90, "hs": 50, **arrays}


def kill(rnd, attacker, victim, weapon="ak47", headshot=False, traits=()):
    return {"round": rnd, "time": rnd * 100.0, "attacker": attacker, "victim": victim, "weapon": weapon,
            "weapon_filter": weapon, "headshot": headshot, "traits": list(traits)}


MIRAGE = {"map": "de_mirage", "map_pretty": "Mirage", "date": "2026-12-08 20:00", "rounds": 24, "minutes": 48,
          "teams": [{"name": "Falcons", "score": 13, "players": [
                        player(NIKO, "NiKo", 24, 24, 15, k={3: 3, 7: 1, 16: 4}, hs={3: 2, 16: 1}, clutch={20: 1},
                               won={3: True, 16: True, 20: True}, died={7: True}),
                        player(M0NESY, "m0NESY", 24, 20, 14)]},
                    {"name": "Vitality", "score": 11, "players": [player(ZYWOO, "ZywOo", 24, 22, 18),
                                                                  player(APEX, "apEX", 24, 9, 19)]}],
          "duels": [{"round": 2, "attacker": ZYWOO, "victim": NIKO}, {"round": 7, "attacker": NIKO, "victim": ZYWOO},
                    {"round": 7, "attacker": APEX, "victim": NIKO}],
          "recording_details": {"events": [kill(3, NIKO, ZYWOO, headshot=True), kill(3, NIKO, APEX, headshot=True),
                                           kill(3, NIKO, "x", "awp", traits=["noscope"]), kill(7, NIKO, ZYWOO, "deagle"),
                                           *[kill(16, NIKO, v) for v in (ZYWOO, APEX, "y", "z")],
                                           kill(7, APEX, NIKO)]}}
NUKE = {"map": "de_nuke", "map_pretty": "Nuke", "date": "2026-12-07 18:00", "rounds": 20, "minutes": 40,
        "teams": [{"name": "Falcons", "score": 13, "players": [player(NIKO, "NiKo", 20, 18, 9, k={5: 3, 9: 5},
                                                                      hs={9: 3})]},
                  {"name": "G2", "score": 7, "players": [player(ZYWOO, "huNter-", 20, 12, 16)]}],
        "duels": [], "recording_details": {"events": []}}


class Job(FakeJob):
    @property
    def busy(self):
        return self.state == "running"

    def cancel(self):
        self.finish("cancelled")


@pytest.fixture
def agent(tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path))
    (tmp_path / "povforge").mkdir()
    demos = tmp_path / "demos"
    demos.mkdir()
    mirage, nuke = demos / "falcons-vs-vitality-m1-mirage.dem", demos / "falcons-vs-g2-m2-nuke.dem"
    mirage.write_bytes(b"demo")
    nuke.write_bytes(b"demo")
    track = tmp_path / "Turnin.flac"
    track.write_bytes(b"music")
    output = tmp_path / "output"
    output.mkdir()
    infos = {str(mirage): {**MIRAGE, "path": str(mirage)}, str(nuke): {**NUKE, "path": str(nuke)}}
    monkeypatch.setattr(server, "inspect_isolated", lambda path, work, details=False, **kw: infos[str(path)])
    prefs = {"output": str(output), "demo_folders": [str(demos)], "agent_access": True, "auto_mm": False, "lang": "zh",
             "music_library": [{"path": str(track), "name": "Turnin' 时来运转"}],
             "reel_fx": {"intro": "title", "outro": "card", "kill_slowmo": True}}
    setup = {"windows": True, "cs2": True, "hlae": True, "ffmpeg": True, "steam_running": True, "anticheat": False,
             "cs2_running": False, "settings_pending": False, "installing": False, "problems": {}}
    job = Job()
    app = SimpleNamespace(prefs=prefs, job=job, queue=server.Queue(job, prefs, store=tmp_path / "queue.json"),
                          setup=SimpleNamespace(status=lambda: setup), last_seen=0, bye_at=0, inspecting=0,
                          auto=SimpleNamespace(folder=lambda: None))
    app.agent = Bridge(prefs, tmp_path / "povforge")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app))
    worker = threading.Thread(target=httpd.serve_forever, daemon=True)
    worker.start()
    app.agent.start(f"http://127.0.0.1:{httpd.server_port}/")

    def post(name, body=None, *, token=None, headers=None, path=None, empty=False):
        conn = http.client.HTTPConnection("127.0.0.1", httpd.server_port, timeout=10)
        try:
            data = "" if empty else json.dumps(body or {})
            sent = {"Content-Type": "application/json", "Content-Length": str(len(data.encode()))}
            sent["Authorization"] = "Bearer " + (app.agent.token if token is None else token)
            sent.update(headers or {})
            conn.request("POST", path or f"/agent/v1/{name}", body=data.encode(), headers=sent)
            response = conn.getresponse()
            return response.status, json.loads(response.read() or b"{}")
        finally:
            conn.close()

    def ok(name, body=None):
        status, answer = post(name, body)
        assert status == 200, answer
        return answer

    yield SimpleNamespace(app=app, post=post, ok=ok, setup=setup, mirage=str(mirage), nuke=str(nuke), track=str(track),
                          state=tmp_path / "povforge", port=httpd.server_port)
    app.agent.close()
    httpd.shutdown()
    httpd.server_close()
    worker.join(3)


def test_assistants_need_the_switch_and_their_own_token(agent):
    assert agent.post("status")[0] == 200
    assert agent.post("status", token="wrong")[0] == 403
    assert agent.post("status", token="")[0] == 403
    status, answer = agent.post("status", headers={"Origin": f"http://127.0.0.1:{agent.port}"})
    assert status == 403 and "Allow AI assistants" in answer["error"], 'a browser page never gets in'
    # The agent token opens nothing of the page's API.
    # (empty: the page's refusal does not read a body, and Windows resets a socket left with one)
    assert agent.post("", path="/api/queue/resume", headers={"X-Povforge-Token": agent.app.agent.token},
                      empty=True)[0] == 403
    assert read(agent.state)["token"] == agent.app.agent.token
    agent.app.prefs["agent_access"] = False
    agent.app.agent.sync()
    assert read(agent.state) == {} and agent.post("status")[0] == 403, 'off: no token on disk, no answers'


def test_reading_gives_short_answers(agent):
    status = agent.ok("status")
    assert status["recording"] is False and status["ready"] == {"cs2": True, "hlae": True, "ffmpeg": True,
                                                                "steam_running": True}
    assert status["blockers"] == [] and "list_demos" in status["hint"]
    listed = agent.ok("demos", {"query": "mirage"})
    assert [d["path"] for d in listed["demos"]] == [agent.mirage] and listed["total"] == 2
    match = agent.ok("inspect", {"path": agent.mirage})
    assert match["map"] == "Mirage" and [t["score"] for t in match["teams"]] == [13, 11]
    assert match["teams"][0]["players"][0] == {"name": "NiKo", "steamid": NIKO, "kills": 24, "deaths": 15, "assists": 2,
                                               "adr": 90, "headshot_percent": 50}
    best = agent.ok("highlights", {"demos": [agent.mirage, agent.nuke], "player": "niko"})
    assert [r["round"] for r in best["demos"][0]["rounds"]] == [3, 16, 20]
    assert best["demos"][0]["rounds"][2]["clutch"] == "1v1"
    assert [(r["demo"], r["round"]) for r in best["best"][:2]] == [(2, 9), (1, 16)]
    awp = agent.ok("highlights", {"demos": [agent.mirage], "player": NIKO, "min_kills": 1, "weapons": ["weapon_AWP"]})
    assert [(r["round"], r["kills"]) for r in awp["demos"][0]["rounds"]] == [(3, 1)]
    noscope = agent.ok("highlights", {"demos": [agent.mirage], "player": "NiKo", "min_kills": 1,
                                      "kill_types": ["noscope"]})
    assert [r["round"] for r in noscope["demos"][0]["rounds"]] == [3, 20]


def test_wrong_input_gets_an_answer_that_says_what_to_do(agent):
    for name, body, words in [
            ("inspect", {"path": "C:/nowhere/a.dem"}, "list_demos"),
            ("inspect", {"path": 5}, "must be a string"),
            ("highlights", {"demos": [agent.mirage], "player": "nobody"}, "NiKo, m0NESY, ZywOo, apEX"),
            ("highlights", {"demos": [agent.mirage], "player": "NiKo", "kill_types": ["spray"]}, "noscope"),
            ("add_reel", {"demos": [agent.mirage], "player": "NiKo", "mode": "coop"}, "kill_events"),
            ("add_reel", {"demos": [agent.mirage, agent.nuke], "player": "NiKo", "rounds": ["16"]}, "2:16"),
            ("add_reel", {"demos": [agent.mirage], "player": "NiKo", "rounds": ["3:1"]}, "no demo 3"),
            ("add_reel", {"demos": [agent.mirage], "player": "NiKo", "mode": "duel"}, "opponent"),
            ("add_reel", {"demos": [agent.mirage], "player": "NiKo", "music": "Sandstorm"}, "Turnin"),
            ("add_match", {"demo": agent.mirage, "player": "NiKo", "rounds": [25]}, "24 rounds"),
            ("remove", {"id": 99}, "99")]:
        status, answer = agent.post(name, body)
        assert status == 400 and words in answer["error"], (name, body, answer)
    assert agent.post("delete_everything")[0] == 404
    assert agent.app.queue.snapshot()["items"] == []


def test_a_malformed_request_cannot_become_a_whole_match_or_queue_action(agent):
    for rounds in (False, 0, "", {}):
        assert agent.post("add_match", {"demo": agent.mirage, "player": "NiKo", "rounds": rounds})[0] == 400
    assert agent.post("pause", ["not an object"])[0] == 400
    assert agent.app.queue.snapshot()["items"] == []


def test_null_rounds_still_mean_the_whole_match(agent):
    # Callers that send every optional argument as null did this before 1.4.2.
    task = agent.ok("add_match", {"demo": agent.mirage, "player": "NiKo", "rounds": None})
    assert task["queued"]["rounds"] == "all"
    assert [i["rounds"] for i in agent.app.queue.snapshot()["items"]] == [[]]


def test_kill_type_alone_excludes_unrelated_duels_deaths_and_clutches(agent):
    spec = {"demos": [agent.mirage], "player": "NiKo", "kill_types": ["noscope"]}
    for mode in ("kills", "kill_events", "kills_deaths"):
        task = agent.ok("add_reel", {**spec, "mode": mode, "rounds": ["1:7", "1:3", "1:20"]})
        assert task["queued"]["rounds"] == ["1:3"]
    assert agent.post("add_reel", {**spec, "mode": "duel", "opponent": "zywoo"})[0] == 400
    automatic = agent.ok("add_reel", {**spec, "mode": "kills_deaths"})
    assert automatic["queued"]["rounds"] == ["1:3"]


def test_added_work_waits_for_start_and_start_runs_the_checks(agent):
    added = agent.ok("add_reel", {"demos": [agent.mirage], "player": "NiKo", "mode": "kill_events"})
    assert added["queued"]["rounds"] == ["1:3", "1:7", "1:16"] and added["queued"]["name"] == "NiKo Demo击杀视角"
    assert added["queue_paused"] is True and "start_queue" in added["next"]
    assert agent.app.job.started == [], 'adding alone never launches the game'
    agent.setup["cs2_running"] = True
    refused = agent.ok("start")
    assert refused["started"] is False and refused["problems"] == [service.BLOCKERS["cs2_running"]]
    assert agent.app.job.started == []
    agent.setup["cs2_running"] = False
    assert agent.ok("start")["started"] is True and agent.app.job.started == ["NiKo Demo击杀视角"]
    # Behind a running recording, new work takes its turn without another start.
    behind = agent.ok("add_match", {"demo": agent.nuke, "player": "NiKo", "rounds": [9, 5]})
    assert behind["queue_paused"] is False and behind["queued"]["rounds"] == [5, 9] and "after" in behind["next"]
    assert agent.ok("status")["recording"] is True
    assert agent.ok("pause")["paused"] is True
    agent.app.job.finish()
    assert agent.app.job.started == ["NiKo Demo击杀视角"], 'paused: nothing more starts'
    waiting = next(i for i in agent.app.queue.snapshot()["items"] if i["state"] == "queued")
    assert agent.ok("remove", {"id": waiting["id"]}) == {"removed": waiting["id"]}
    assert agent.ok("cancel") == {"cancelled": False, "reason": "Nothing is recording."}


def test_reels_pick_rounds_like_the_reel_page(agent):
    reel = agent.ok("add_reel", {"demos": [agent.mirage, agent.nuke], "player": "NiKo", "title": "NiKo 2026"})
    # A highlight reel: 3+ kills or a clutch, each match's best clip last, with the saved effects.
    assert reel["queued"]["rounds"] == ["1:20", "1:3", "1:16", "2:5", "2:9"] and reel["queued"]["clips"] == 5
    item = agent.app.queue.snapshot()["items"][-1]
    assert item["name"] == "NiKo 2026" and item["map"] == "2 场比赛 · 5 段"
    assert item["effects"]["kill_slowmo"] is True and item["effects"]["intro_sub"] == "NiKo"
    assert item["effects"]["outro_text"] == "感谢观看"
    chosen = agent.ok("add_reel", {"demos": [agent.mirage, agent.nuke], "player": "NiKo", "rounds": ["2:9", "1:3"]})
    assert chosen["queued"]["rounds"] == ["2:9", "1:3"], 'chosen rounds keep their order'
    deaths = agent.ok("add_reel", {"demos": [agent.mirage], "player": "NiKo", "mode": "kills_deaths"})
    assert deaths["queued"]["rounds"] == ["1:3", "1:7", "1:16"]
    duel = agent.ok("add_reel", {"demos": [agent.mirage], "player": "NiKo", "mode": "duel", "opponent": "zywoo"})
    assert duel["queued"]["rounds"] == ["1:2", "1:7"]
    item = agent.app.queue.snapshot()["items"][-1]
    assert item["reel"][0]["name"] == "NiKo → ZywOo" and item["reel"][0]["opponent"] == ZYWOO
    assert item["effects"]["kill_counter"] is False and item["effects"]["camera"]["victim"] is False
    assert all(i["state"] == "queued" for i in agent.app.queue.snapshot()["items"])


def test_weapon_filtered_queue_omits_empty_rounds_even_with_death_or_clutch(agent):
    spec = {"demos": [agent.mirage], "player": "NiKo", "weapons": ["weapon_AWP"], "kill_types": ["noscope"]}
    for mode in ("kills", "kill_events", "kills_deaths"):
        task = agent.ok("add_reel", {**spec, "mode": mode, "rounds": ["1:7", "1:3", "1:20"]})
        assert task["queued"]["rounds"] == ["1:3"]
    duel = agent.ok("add_reel", {**spec, "weapons": ["deagle"], "kill_types": [],
                                 "mode": "duel", "opponent": "zywoo"})
    assert duel["queued"]["rounds"] == ["1:7"]


def test_music_comes_from_the_users_library(agent):
    agent.ok("add_reel", {"demos": [agent.mirage], "player": "NiKo", "music": "turnin"})
    fx = agent.app.queue.snapshot()["items"][-1]["effects"]
    assert fx["music"] == agent.track and fx["game_audio"] == "low"
    agent.ok("add_reel", {"demos": [agent.mirage], "player": "NiKo", "music": "none"})
    assert agent.app.queue.snapshot()["items"][-1]["effects"]["music"] == ""


def test_the_client_finds_the_app_through_agent_json(agent):
    client = AppClient(agent.state, launch=False)
    assert client.call("status")["version"]
    with pytest.raises(AppError, match="list_demos"):
        client.call("inspect", {"path": "C:/nowhere/a.dem"})
    agent.app.prefs["agent_access"] = False
    agent.app.agent.sync()
    with pytest.raises(AppError) as off:
        client.call("status")
    assert str(off.value) == OFF, 'switch off and nothing saved: say where the switch is'
    (agent.state / "app.json").write_text(json.dumps({"agent_access": True}), encoding="utf-8")
    with pytest.raises(AppError, match="not running"):
        client.call("status")


def test_the_address_option_keeps_its_token_until_renewed(agent):
    first = http_token(agent.state)
    assert http_token(agent.state) == first and len(first) >= 32
    agent.app.agent.command = lambda *args: ["povforge-cli.exe", *args]
    agent.app.prefs.update(agent_http=False, agent_http_port=19876)
    info = agent.app.agent.info()
    assert info["enabled"] is True and info["command"] == "povforge-cli.exe" and info["args"] == ["mcp"]
    assert info["http"]["url"] == "http://127.0.0.1:19876/mcp" and "token" not in info["http"]
    agent.app.agent.command = None
    agent.app.prefs["agent_http"] = True
    assert agent.app.agent.info()["http"]["token"] == first
    agent.app.agent.renew_http_token()
    assert http_token(agent.state) != first


def test_new_installs_keep_assistants_out(tmp_path, monkeypatch):
    from povforge.gui.prefs import load_prefs
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path))
    prefs = load_prefs()
    assert (prefs["agent_access"], prefs["agent_http"], prefs["agent_http_port"]) == (False, False, 18765)
    (tmp_path / "povforge").mkdir()
    (tmp_path / "povforge" / "app.json").write_text(json.dumps(
        {"agent_access": "yes", "agent_http": 1, "agent_http_port": 80}), encoding="utf-8")
    prefs = load_prefs()
    assert (prefs["agent_access"], prefs["agent_http"], prefs["agent_http_port"]) == (False, False, 18765)


def test_the_address_option_serves_mcp_only_with_its_token(agent, tmp_path):
    import asyncio
    import os
    import socket
    import subprocess
    import sys
    import time
    import urllib.error
    import urllib.request
    from pathlib import Path

    pytest.importorskip("uvicorn")
    from mcp.client.session import ClientSession
    from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    url = f"http://127.0.0.1:{port}/mcp"
    env = {**os.environ, "POVFORGE_STATE": str(tmp_path), "PYTHONIOENCODING": "utf-8"}
    root = Path(__file__).resolve().parents[1]
    child = subprocess.Popen([sys.executable, "-m", "povforge.cli", "mcp", "--http", "--port", str(port)], env=env,
                             cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def without(token):
        request = urllib.request.Request(url, data=b"{}", method="POST",
                                         headers={"Content-Type": "application/json", **token})
        try:
            opener.open(request, timeout=3)
        except urllib.error.HTTPError as e:
            return e.code
        return 200

    try:
        deadline = time.monotonic() + 40
        while True:
            try:
                first = without({})
                break
            except OSError:
                assert child.poll() is None, child.stdout.read().decode("utf-8", "replace")
                assert time.monotonic() < deadline, "the address server did not start"
                time.sleep(0.3)
        assert first == 401 and without({"Authorization": "Bearer wrong"}) == 401
        token = http_token(agent.state)

        async def go():
            async with create_mcp_http_client(headers={"Authorization": f"Bearer {token}"}) as http:
                async with streamable_http_client(url, http_client=http) as (read, write):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        return await session.list_tools(), await session.call_tool("povforge_status", {})

        tools, status = asyncio.run(go())
        assert len(tools.tools) == 13 and not status.is_error
        assert json.loads(status.content[0].text)["ready"]["cs2"] is True
    finally:
        child.terminate()
        child.wait(10)
        child.stdout.close()


def test_an_assistant_cannot_flood_the_queue_or_repeat_a_clip(agent, monkeypatch):
    monkeypatch.setattr(service, "WAITING_MAX", 2)
    twice = agent.ok("add_reel", {"demos": [agent.mirage], "player": "NiKo", "rounds": ["3", "3", "16"]})
    assert twice["queued"]["rounds"] == ["1:3", "1:16"]
    agent.ok("add_match", {"demo": agent.mirage, "player": "NiKo"})
    status, answer = agent.post("add_match", {"demo": agent.mirage, "player": "NiKo"})
    assert status == 400 and "2 items already wait" in answer["error"]
    monkeypatch.setattr(service, "status", lambda app: 1 / 0)
    status, answer = agent.post("status")
    assert status == 500 and "PovForge failed" in answer["error"], 'an answer, not a dropped connection'

