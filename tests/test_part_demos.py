"""Demos that once showed no rounds at all: one with an empty player table (a match
split into parts, some FACEIT demos) and one that ends in a restart after its last
round. Both have rounds that can be recorded."""
import shutil
import subprocess
from pathlib import Path

import pandas as pd
import pytest

from povforge import demo
from povforge.model import Player, Round
from povforge.planner import build_rounds, match_start_tick


class PartDemo:
    """Two finished rounds, a third one cut short by a restart, and that restart at
    the very end. The player table is empty, as in the demos that showed nothing."""

    events = {"round_announce_match_start": [100], "begin_new_match": [3500],
              "round_freeze_end": [100, 1200, 3000], "round_end": [1000, 2500],
              "round_start": [1, 1100, 2600, 3490]}
    ticks = pd.DataFrame([
        {"tick": 50, "steamid": "22", "name": "Bravo", "is_alive": True},
        {"tick": 50, "steamid": "0", "name": "Bot", "is_alive": True},        # no steamid: left out
        {"tick": 50, "steamid": "99", "name": "Coach", "is_alive": False},    # never alive: left out
        {"tick": 50, "steamid": "11", "name": "alpha_old", "is_alive": False},
        {"tick": 150, "steamid": "11", "name": "alpha_old", "is_alive": True},
        {"tick": 3600, "steamid": "11", "name": "Alpha", "is_alive": True},
        {"tick": 3600, "steamid": "22", "name": "Bravo", "is_alive": True},
    ])

    def __init__(self):
        self.asked = []          # the ticks the scoreboard was read at

    def parse_header(self):
        return {"map_name": "de_mirage"}

    def parse_player_info(self):
        return pd.DataFrame(columns=["steamid", "name"])

    def parse_ticks(self, fields, ticks=None):
        if ticks is None:
            return self.ticks
        self.asked.append(ticks[0])
        after = ticks[0] >= 3500            # the restart set the scoreboard back to zero
        return pd.DataFrame([
            {"tick": ticks[0], "steamid": sid, "name": name, "team_num": team, "team_clan_name": clan,
             "team_rounds_total": 0 if after else score, "kills_total": 0 if after else kills,
             "deaths_total": 0 if after else 2 - kills, "assists_total": 0, "damage_total": 0,
             "headshot_kills_total": 0, "mvps": 0}
            for sid, name, team, clan, score, kills in (("11", "Alpha", 2, "Red", 2, 2), ("22", "Bravo", 3, "Blue", 0, 0))
        ])

    def parse_event(self, name, player=None):
        if name == "player_death":
            return pd.DataFrame([
                {"tick": t, "user_steamid": "22", "attacker_steamid": "11", "weapon": "ak47", "headshot": False,
                 "attacker_team_num": 2, "user_team_num": 3} for t in (500, 2000)])
        if name == "round_end":
            return pd.DataFrame([{"tick": t, "winner": "T"} for t in self.events["round_end"]])
        return pd.DataFrame({"tick": self.events.get(name, [])})


@pytest.fixture
def part_demo(monkeypatch):
    monkeypatch.setattr(demo, "_parser", lambda path: PartDemo())


def test_a_restart_after_the_last_round_keeps_the_rounds_before_it():
    # the shape of falcons-vs-gamerlegion-m2-mirage-p1: started at 1275, restarted at 33123
    freezes, ends = [1275, 7936, 14954, 24288, 32085], [1, 6336, 13354, 22688, 30485]
    assert match_start_tick([1275, 33123], freezes, ends) == 1275
    rounds = build_rounds(freezes, ends, 1275, 33135, restart_ticks=[1275, 33123])
    assert [r.freeze_end_tick for r in rounds] == [1275, 7936, 14954, 24288]   # the 5th was cut short


def test_warmup_and_knife_rounds_before_the_real_start_stay_out():
    # a knife round (100 to 400), the restart at 500, then the match
    assert match_start_tick([500], [100, 1000, 2000], [400, 1500, 2600]) == 500
    assert match_start_tick([], [100, 1000], [400, 1500]) == 0
    assert match_start_tick([5000], [100, 1000], [400, 1500]) == 0       # only a final restart


def test_a_round_cut_off_by_the_end_of_the_demo_is_still_kept():
    assert build_rounds([10, 500], [300], 0, 800, restart_ticks=[5]) == [Round(1, 10, 300), Round(2, 500, 800)]


def test_players_missing_from_the_player_table_come_from_the_ticks(part_demo):
    d = demo.load_demo("part.dem")
    assert d.players == [Player("22", "Bravo"), Player("11", "Alpha")]
    assert [(r.freeze_end_tick, r.end_tick) for r in d.rounds] == [(100, 1000), (1200, 2500)]


def test_the_scoreboard_is_read_from_before_a_final_restart(part_demo):
    teams = demo.load_scoreboard("part.dem", 2)
    assert [(t.name, t.score) for t in teams] == [("Red", 2), ("Blue", 0)]
    assert teams[0].players[0].kills == 2


class CutInItsFirstRound(PartDemo):
    """The match started at 100 and the demo stops during its first round: the only
    round end is the warmup's, at tick 1. The start is not a restart after the rounds."""
    events = {"round_announce_match_start": [100], "begin_new_match": [],
              "round_freeze_end": [100], "round_end": [1], "round_start": [1]}


def test_a_demo_cut_in_its_first_round_keeps_it_and_reads_the_scoreboard_at_the_end(monkeypatch):
    fake = CutInItsFirstRound()
    monkeypatch.setattr(demo, "_parser", lambda path: fake)
    assert [(r.freeze_end_tick, r.end_tick) for r in demo.load_demo("cut.dem").rounds] == [(100, 3600)]
    demo.load_scoreboard("cut.dem", 1)
    assert fake.asked[0] == 3600


def test_every_player_gets_numbers_for_every_round(part_demo, monkeypatch, tmp_path):
    from povforge.gui import server
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path))
    src = tmp_path / "part.dem"
    src.write_bytes(b"demo")
    info = server.inspect_demo(str(src), tmp_path)
    assert info["rounds"] == 2
    players = {p["name"]: p for t in info["teams"] for p in t["players"]}
    assert players["Alpha"]["rounds_event_k"] == [1, 1] and players["Bravo"]["rounds_died"] == [True, True]
    assert all(len(p["rounds_k"]) == len(p["rounds_event_k"]) == len(p["rounds_died"]) == 2 for p in players.values())


@pytest.mark.skipif(not shutil.which("node"), reason="Node required")
def test_the_page_reads_an_empty_event_list_as_unknown_not_as_no_kills():
    # what v0.33.1 and older saved for a demo with an empty player table
    script = r'''
const fs = require('fs'), path = require('path'), vm = require('vm'), assert = require('assert');
let factory;
vm.runInNewContext(['text.js','app.js'].map(f=>fs.readFileSync(path.join(path.dirname(process.argv[2]),f),'utf8')).join(';'), {
  document:{addEventListener:(_,fn)=>fn()}, Alpine:{data:(_,fn)=>factory=fn}, setTimeout, clearTimeout
});
const app=factory(); app.lang='zh'; app.toast=()=>{};
const niko={steamid:'n', name:'NiKo', rounds_k:[3,0,1], rounds_event_k:[], rounds_died:[]};
app.reel.sources=[{path:'nuke-p1.dem', info:{map_pretty:'Nuke', teams:[{players:[niko]}]}, steamid:'n'}];
app.reel.steamid='n';
app.setReelContent('kill_events');
assert.deepStrictEqual(Array.from(app.reel.items, x=>x.round), [1,3]);
'''
    app_js = Path(__file__).resolve().parents[1] / "povforge/gui/static/app.js"
    result = subprocess.run(["node", "-", str(app_js)], input=script, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
