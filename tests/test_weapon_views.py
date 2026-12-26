"""Check the actual half-open ranges as well as their markers and trial focus."""
from types import SimpleNamespace

import pytest

from povforge.model import Death, Player, Round
from povforge.reel import ReelItem
from povforge.reel_events import select_views
from povforge.trial import reel_views


def source(*deaths):
    sides = {'a': 2, 'm': 2, **{sid: 3 for sid in 'bcdef'}}
    data = SimpleNamespace(tickrate=10, last_tick=1000, players=[Player(s, s) for s in sides],
                           rounds=[Round(1, 0, 990)], deaths=list(deaths))
    return {'x': (data, {1: sides})}


def selection(mode='kill_events', weapons=('awp',), traits=()):
    return ReelItem('x', 'a', 1, mode, 'b' if mode == 'duel' else '', weapons, traits=traits)


def check_ranges(views, excluded):
    for v in views:
        assert all(v.start_tick <= t < v.end_tick for t in (*v.event_ticks, *v.kill_ticks))
        assert not any(v.start_tick <= t < v.end_tick for t in excluded)


@pytest.mark.parametrize('mode', ['kill_events', 'kills_deaths'])
@pytest.mark.parametrize('weapons,groups', [
    (['awp', 'awp', 'awp', 'ak47', 'ak47'], [(200, 210, 220)]),
    (['awp', 'ak47', 'awp', 'ak47', 'awp'], [(200,), (220,), (240,)]),
    (['ak47', 'ak47', 'awp', 'ak47', 'ak47'], [(220,)]),
])
def test_only_intervening_kills_split_consecutive_targets(mode, weapons, groups):
    deaths = [Death(200 + 10 * i, sid, 'a', w) for i, (sid, w) in enumerate(zip('bcdef', weapons))]
    blocked = [d.tick for d in deaths if d.weapon != 'awp']
    data = source(*reversed(deaths))
    items = [selection(mode)]
    views = select_views(items, data, 5, 3, motion=lambda *_: pytest.fail('unexpected motion lookup'))
    assert [v.kill_ticks for v in views] == [v.event_ticks for v in views] == groups
    check_ranges(views, blocked)
    preview, focus = reel_views(items, data)
    assert focus == groups[0][0] and preview[0].kill_ticks == groups[0]
    check_ranges(preview, blocked)


def test_predicates_are_unioned_without_crossing_their_weapons_and_traits():
    data = source(Death(200, 'b', 'a', 'awp', traits=('smoke',)),
                  Death(210, 'c', 'a', 'ak47', traits=('wallbang',)),
                  Death(220, 'd', 'a', 'awp', traits=('wallbang',)),
                  Death(230, 'e', 'a', 'ak47', traits=('smoke',)))
    awp = selection(traits=('smoke',))
    ak = selection(weapons=('ak47',), traits=('wallbang',))
    items = [ak, awp, ak, selection(weapons=(), traits=('noscope',))]
    views = select_views(items, data, 5, 3)
    assert [v.kill_ticks for v in views] == [(200, 210)]
    preview, focus = reel_views(items, data)
    assert focus == 200 and preview[0].kill_ticks == (200, 210)
    check_ranges(views + preview, [220, 230])
    for traits in [(), ('smoke',)]:
        whole, = select_views([awp, selection(weapons=(), traits=traits)], data, 5, 3)
        assert whole.kill_ticks == (200, 210, 220, 230)


@pytest.mark.parametrize('weapon,groups', [
    ('utility_impact', [(200,), (230,)]), ('utility_damage', [(210, 220)]),
    ('hegrenade', [(200, 210)]), ('inferno', [(220,)]), ('smokegrenade', [(230,)]),
])
def test_utility_category_and_exact_presets_inside_one_round(weapon, groups):
    data = source(Death(200, 'b', 'a', 'hegrenade', utility_kind='utility_impact'),
                  Death(210, 'c', 'a', 'hegrenade', utility_kind='utility_damage'),
                  Death(220, 'd', 'a', 'inferno'), Death(230, 'e', 'a', 'smokegrenade'))
    items = [selection(weapons=(weapon,))]
    views = select_views(items, data, 5, 3)
    assert [v.kill_ticks for v in views] == groups
    preview, _ = reel_views(items, data)
    assert preview[0].kill_ticks == groups[0]
    check_ranges(views + preview, {200, 210, 220, 230}.difference(*groups))


def test_death_after_an_excluded_frag_is_a_separate_shot_only_for_kills_and_deaths():
    data = source(Death(200, 'b', 'a', 'awp'), Death(201, 'c', 'a', 'ak47'),
                  Death(202, 'a', 'd', 'deagle'), Death(203, 'e', 'a', 'inferno'))
    for mode in ('kill_events', 'kills_deaths'):
        views = select_views([selection(mode)], data, 5, 3, skip_quiet=True)
        assert [(v.event_ticks, v.kill_ticks) for v in views] == [((200,), (200,))] + (
            [((202,), ())] if mode == 'kills_deaths' else [])
        check_ranges(views, [201, 203])
    assert select_views([selection('kills_deaths', ('deagle',))], data, 5, 3) == []


def test_posthumous_kill_blocks_even_a_matching_weapon_and_team_kill_does_not():
    data = source(Death(198, 'm', 'a', 'ak47'), Death(200, 'b', 'a', 'inferno'),
                  Death(201, 'a', 'd', 'ak47'), Death(202, 'c', 'a', 'inferno'))
    items = [selection('kills_deaths', ('utility_damage',))]
    view, = select_views(items, data, 5, 3)
    assert (view.start_tick, view.end_tick, view.event_ticks, view.kill_ticks) == (100, 202, (200, 201), (200,))
    preview, focus = reel_views(items, data)
    assert focus == 200
    check_ranges(preview, [202])


def test_skip_quiet_respects_weapon_cuts_and_paced_reopenings():
    data = source(Death(200, 'b', 'a', 'awp'), Death(400, 'c', 'a', 'awp'),
                  Death(402, 'd', 'a', 'ak47'), Death(600, 'e', 'a', 'awp'))
    views = select_views([selection()], data, 2, .8, skip_quiet=True)
    assert [(v.start_tick, v.end_tick, v.kill_ticks) for v in views] == [
        (100, 230, (200,)), (350, 401, (400,)), (580, 680, (600,))]


def test_weapon_opening_honours_a_longer_pace_without_crossing_the_previous_kill():
    items = [selection()]
    for previous, start in [(50, 134), (90, 174), (96, 180), (97, 107), (199, 200)]:
        data = source(Death(previous, 'c', 'a', 'ak47'), Death(200, 'b', 'a', 'awp'))
        view, = select_views(items, data, 12, 3)
        assert view.start_tick == start
        preview, _ = reel_views(items, data, seconds=15)
        assert preview[0].end_tick - preview[0].start_tick <= 100
    early = source(Death(10, 'c', 'a', 'ak47'), Death(250, 'b', 'a', 'awp'))
    assert select_views(items, early, 12, 3)[0].start_tick == 130


def test_native_notice_clears_before_reopening_for_the_last_ak():
    # 64-tick clip: the USP notice was still fading 8.23 s after the kill.
    from povforge import cut_rules
    left, _ = cut_rules.weapon_bounds(23993, 23993, [23325], 64)
    assert left == 23863 and 23993 - left >= 2 * 64
    # Never wait out the HUD at the expense of a tightly adjacent hit.
    assert cut_rules.weapon_bounds(23326, 23326, [23325, 23327], 64) == (23326, 23327)


def test_death_cannot_restore_a_blocked_tick_or_repeat_its_warning(capsys):
    data = source(Death(200, 'b', 'a', 'awp'), Death(210, 'c', 'a', 'ak47'),
                  Death(210, 'd', 'a', 'awp'), Death(210, 'a', 'e', 'deagle'))
    view, = select_views([selection('kills_deaths')], data, 5, 3)
    assert view.kill_ticks == view.event_ticks == (200,)
    check_ranges([view], [210])
    assert capsys.readouterr().out.count('simultaneous') == 1


def test_both_duel_povs_exclude_other_fights_by_either_player():
    data = source(Death(197, 'c', 'a', 'awp'), Death(199, 'm', 'b', 'ak47'),
                  Death(200, 'a', 'b', 'awp', traits=('smoke',)), Death(201, 'd', 'a', 'inferno'))
    items = [selection('duel'), selection('duel', traits=('smoke',))]
    views = select_views(items, data, 5, 3)
    preview, focus = reel_views(items, data)
    assert focus == 200
    for pair in (views, preview):
        assert [(v.steamid, v.event_ticks, v.kill_ticks) for v in pair] == [
            ('a', (200,), ()), ('b', (200,), (200,))]
        check_ranges(pair, [197, 199, 201])
    assert select_views([selection('duel', ('ak47',))], data, 5, 3) == []


@pytest.mark.parametrize('mode', ['kill_events', 'kills_deaths'])
def test_mixed_tick_is_omitted_but_matching_simultaneous_victims_count_twice(mode, capsys):
    data = source(Death(200, 'b', 'a', 'awp'), Death(200, 'c', 'a', 'inferno'),
                  Death(201, 'd', 'a', 'awp'), Death(201, 'e', 'a', 'awp'))
    items = [selection(mode)]
    views = select_views(items, data, 5, 3)
    assert capsys.readouterr().out.count('simultaneous') == 1
    preview, focus = reel_views(items, data, seconds=5)
    assert focus == 201
    check_ranges(views + preview, [200])
    assert [v.kill_ticks for v in views + preview] == [(201, 201), (201, 201)]
    assert preview[0].end_tick - preview[0].start_tick <= 50
    mixed_only = source(*data['x'][0].deaths[:2], Death(220, 'a', 'd', 'ak47'))
    assert select_views(items, mixed_only, 5, 3) == []
    with pytest.raises(ValueError, match='No matching event'):
        reel_views(items, mixed_only)
