"""Regression coverage for shared demo reads and library discovery."""

import pandas as pd
import pytest

from povforge import demo, demo_upgrade
from povforge.gui import demos
from povforge.model import Player
from test_part_demos import PartDemo


@pytest.mark.parametrize("mode", ["all", "missing", "unsupported"])
def test_round_events_share_a_pass_and_scoreboard_reuses_the_pre_restart_tick(monkeypatch, mode):
    class Parser(PartDemo):
        full_reads = 0
        batches = 0
        single = []

        def parse_ticks(self, fields, ticks=None):
            if ticks is None:
                self.full_reads += 1
            return super().parse_ticks(fields, ticks)

        def parse_events(self, names):
            self.batches += 1
            if mode == "unsupported":
                raise ValueError("older parser")
            return [(name, PartDemo.parse_event(self, name)) for name in names
                    if not (mode == "missing" and name == "begin_new_match")]

        def parse_event(self, name, player=None):
            self.single.append(name)
            return super().parse_event(name, player)

    parser = Parser()
    monkeypatch.setattr(demo, "_parser", lambda _: parser)
    match = demo.load_demo("part.dem")
    teams = demo.load_scoreboard(match.path, len(match.rounds), match.scoreboard_tick)
    assert parser.full_reads == parser.batches == 1
    assert parser.asked == [3499] and teams[0].score == 2
    assert match.winners == {1000: 2, 2500: 2}
    assert match.round_starts == [1, 1100, 2600, 3490]
    assert len(match.deaths) == 2
    assert parser.single.count("round_end") == (mode == "unsupported")
    assert parser.single.count("begin_new_match") == (mode != "all")
    assert demo.load_scoreboard(match.path, len(match.rounds)) == teams
    assert parser.full_reads == 2


def test_utility_events_are_batched_and_missing_entries_use_single_event_fallback(monkeypatch):
    class Parser:
        batches = 0
        single = []

        def parse_events(self, names):
            self.batches += 1
            frames = {name: pd.DataFrame() for name in names if name != "smokegrenade_expired"}
            frames["smokegrenade_detonate"] = pd.DataFrame([
                {"entityid": 1, "tick": 11, "user_steamid": "33", "x": 2, "y": 3}])
            return frames.items()

        def parse_event(self, name):
            self.single.append(name)
            return pd.DataFrame([{"entityid": 1, "tick": 42}])

    parser = Parser()
    monkeypatch.setattr(demo, "_parser", lambda _: parser)
    tables = demo.load_utility("match.dem")
    assert parser.batches == 1 and parser.single == ["smokegrenade_expired"]
    assert tables["smokes"].to_dict("records") == [
        {"start": 11, "end": 42, "x": 2.0, "y": 3.0, "steamid": "33"}]


def test_alive_players_keep_first_appearance_and_last_live_name_with_duplicate_indices():
    ticks = pd.DataFrame({"steamid": [22, 11, 22, 11, 99, 0],
                          "name": ["old", "first", "last", "dead", "coach", "bot"],
                          "is_alive": pd.array([True, True, True, False, None, True], dtype="boolean")},
                         index=[2, 1, 1, 1, 0, 0])
    assert demo._alive_players(ticks) == [Player("22", "last"), Player("11", "first")]


@pytest.mark.parametrize("ids", [
    pd.Series([], dtype="uint64"),
    pd.Series([2**63 + 1, 2**63 + 2, 0, 2**63 + 1], dtype="uint64", index=[3, 2, 1, 2]),
    pd.Series([123, pd.NA, 0, 456], dtype="UInt64"),
    pd.Series(["11.0", "0", None, "22", 3.0], dtype=object),
])
def test_per_player_id_conversion_preserves_missing_values_and_integer_precision(ids):
    pd.testing.assert_series_equal(demo._steamids(ids), ids.map(demo._sid))


def test_directory_scan_skips_nonexistent_siblings_but_an_explicit_file_checks_them(tmp_path, monkeypatch):
    monkeypatch.setenv("POVFORGE_STATE", str(tmp_path / "state"))
    raw = tmp_path / "match.dem"
    raw.touch()
    checked = []

    def verify(path, archive):
        checked.append(archive)
        return False

    monkeypatch.setattr(demo_upgrade, "is_unpacked_copy", verify)
    expected = demos.find_demos([str(tmp_path)])
    assert len(expected) == 1 and checked == []
    assert demos.find_demos([], files=[raw]) == expected
    assert [p.suffix for p in checked] == [".zst", ".gz", ".bz2"]
    checked.clear()
    (tmp_path / "match.dem.gz").touch()
    assert len(demos.find_demos([str(tmp_path)])) == 2
    assert raw.with_suffix(".dem.gz") in checked
