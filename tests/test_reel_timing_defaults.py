from types import SimpleNamespace

import pytest

from povforge.config import Config
from povforge.model import Death, Player, Plan, Round, Segment
from povforge.reel import ReelItem, _cut_points
from povforge.reel_events import select_views


# Kill POV cuts 2 s after the last kill of a shot and its last shot stays 8 s. Every mode opens
# a round 10 s before its first event (here: with the round); kills and deaths ends by the pace.
@pytest.mark.parametrize('mode,tail,last_tail', [('kill_events', 20, 80), ('kills_deaths', 30, 30)])
def test_tail_is_applied_to_each_group_even_in_a_three_kill_round(mode, tail, last_tail):
    h = Config().highlights
    data = SimpleNamespace(tickrate=10, players=[Player('a','A'),Player('b','B')],
        rounds=[Round(1,0,500), Round(2,550,1100)], deaths=[Death(100,'b','a','ak47'),
        Death(175,'c','a','ak47'), Death(300,'d','a','awp'), Death(750,'b','a','ak47'),
        Death(900,'c','a','ak47'), Death(1050,'d','a','awp')], last_tick=1200)
    items = [ReelItem('x.dem','a',n,mode) for n in (1,2)]
    views = select_views(items,{'x.dem':(data,{})},h.before,h.after)
    assert [(v.start_tick,v.end_tick,v.event_ticks) for v in views] == [
        (0, 175 + tail, (100,175)), (250, 300 + tail, (300,)),
        (650, 750 + tail, (750,)), (850, 900 + tail, (900,)), (1000, 1050 + last_tail, (1050,))]


@pytest.mark.parametrize('mode', ['kill_events', 'kills_deaths'])
@pytest.mark.parametrize('before,after,gap,joined', [(5, 3, 80, True), (5, 3, 81, False), (3, 1, 41, True),
                                                     (2, .8, 80, True), (6, 2.5, 81, False), (10, 5, 81, False)])
def test_eight_seconds_is_inclusive_regardless_of_padding(mode, before, after, gap, joined):
    data = SimpleNamespace(tickrate=10, players=[Player('a','A')], rounds=[Round(1,0,500)],
        deaths=[Death(150,'b','a','ak47'), Death(150+gap,'c','a','ak47')])
    views = select_views([ReelItem('x','a',1,mode)], {'x':(data,{})}, before, after)
    assert [v.kill_ticks for v in views] == ([(150,150+gap)] if joined else [(150,), (150+gap,)])
    if not joined:
        assert 150 < views[0].end_tick < views[1].start_tick <= 150+gap


@pytest.mark.parametrize('mode,expected', [
    ('kills', [(640, 1152, 1938)]),
    ('kill_events', [(640, 1152), (1938, 2450)]),  # close death anchors the last tail
    ('kills_deaths', [(640, 1152), (1938, 2450)]),
])
def test_same_round_different_modes(mode, expected):
    data = SimpleNamespace(tickrate=64, players=[Player('a','A')], rounds=[Round(1,0,3600)],
        deaths=[Death(640,'b','a','ak47'),Death(1152,'c','a','ak47'),
                Death(1938,'d','a','ak47'),Death(2450,'a','x','awp')])
    selected = select_views([ReelItem('x','a',1,mode)], {'x':(data,{})}, 5, 3)
    assert [v.event_ticks for v in selected] == expected


@pytest.mark.parametrize('mode', ['kill_events','kills_deaths'])
def test_chained_events_compare_to_previous_event_not_first(mode):
    data = SimpleNamespace(tickrate=64, players=[Player('a','A')], rounds=[Round(1,0,3600)],
        deaths=[Death(640,'b','a','ak47'),Death(1152,'c','a','ak47'),
                Death(1664,'d','a','ak47'),Death(2177,'a','x','awp')])
    views = select_views([ReelItem('x','a',1,mode)], {'x':(data,{})}, 2, .8)
    expected = [(640,1152,1664), (2177,)] if mode == 'kills_deaths' else [(640,1152,1664,2177)]
    assert [v.event_ticks for v in views] == expected
    assert views[0].kill_ticks == (640,1152,1664)


@pytest.mark.parametrize('mode', ['kill_events', 'kills_deaths'])
def test_team_and_posthumous_kills_do_not_create_events(mode):
    data = SimpleNamespace(tickrate=10, players=[Player('a','A')], rounds=[Round(1,0,1000)],
        deaths=[Death(150,'b','a','ak47'), Death(300,'c','a','ak47',teamkill=True),
                Death(450,'d','x','ak47'), Death(600,'e','a','ak47'),
                Death(800,'a','x','ak47'), Death(825,'f','a','inferno')])
    views = select_views([ReelItem('x','a',1,mode)], {'x':(data,{})}, 5, 3)
    assert [v.event_ticks for v in views] == [(150,), (600,)] + ([(800,)] if mode == 'kills_deaths' else [])


@pytest.mark.parametrize('death,expected', [(530, [(150,), (350,), (450,530)]), (531, [(150,), (350,), (450,), (531,)])])
def test_a_death_after_three_kills_uses_the_same_eight_second_rule(death, expected):
    data = SimpleNamespace(tickrate=10, players=[Player('a','A')], rounds=[Round(1,0,900)],
        deaths=[Death(150,'b','a','ak47'), Death(350,'c','a','ak47'), Death(450,'d','a','ak47'),
                Death(death,'a','x','awp')])
    views = select_views([ReelItem('x','a',1,'kills_deaths')], {'x':(data,{})}, 5, 3)
    assert [v.event_ticks for v in views] == expected


def test_simultaneous_victims_count_twice_but_do_not_bridge_long_gaps():
    data = SimpleNamespace(tickrate=10, players=[Player('a','A')], rounds=[Round(1,0,800)],
        deaths=[Death(150,'b','a','hegrenade'), Death(150,'c','a','hegrenade'), Death(500,'d','a','ak47')])
    first, last = select_views([ReelItem('x','a',1,'kill_events')], {'x':(data,{})}, 2, .8)
    assert first.kill_ticks == (150,150) and first.event_ticks == (150,)
    assert last.kill_ticks == (500,)


def test_highlight_round_preserves_all_time_between_kills(tmp_path, monkeypatch):
    from povforge import reel
    cfg = Config()
    clip = tmp_path/'clip.mp4'; clip.write_bytes(b'fixture')
    (tmp_path/'kills.json').write_text('[[100,false],[300,true]]')
    plan = Plan('x.dem','de_x',10,Player('a','A'),[Segment(1,0,500,'round_end')])
    monkeypatch.setattr(reel,'probe',lambda *a:SimpleNamespace(duration=50))
    monkeypatch.setattr(reel,'actual_starts',lambda _: {})
    # Opens 10 s before the first kill (the round's start here), ends 3 s after the last.
    assert _cut_points(cfg,tmp_path,{1},plan,[clip])[1] == [(clip,0.0,33.0,[10.0,30.0])]


def test_incomplete_cached_multikill_is_rejected(tmp_path, monkeypatch):
    from povforge import reel
    clip = tmp_path/'clips'/'clip_000.mp4'
    clip.parent.mkdir()
    clip.touch()
    (tmp_path/'kills.json').write_text('[[100,false],[300,true]]')
    (tmp_path/'event-index.json').write_text('[{"round":1,"tick":100,"kind":"kill"},{"round":1,"tick":300,"kind":"kill"}]')
    plan = Plan('x.dem','de_x',10,Player('a','A'),[Segment(1,0,200,'round_end')])
    monkeypatch.setattr(reel,'probe',lambda *a:SimpleNamespace(duration=20))
    assert _cut_points(Config(),tmp_path,{1},plan) == {}
    with pytest.raises(ValueError, match="does not cover all kills"):
        _cut_points(Config(),tmp_path,{1},plan,[clip])


def test_extra_highlights_join_only_within_the_same_round(tmp_path):
    from povforge.extras import highlight_windows
    from povforge.model import MatchRound
    rounds = [MatchRound(1,0,10,340),MatchRound(2,400,422,700)]
    plan = Plan('x.dem','de_x',10,Player('a','A'),[Segment(1,0,800,'continuous')], rounds)
    kills = [(t,False) for t in [100,330,450,600]]
    assert highlight_windows(tmp_path,plan,{},kills,[80],5,3) == [(0,1.,36.),(0,42.2,63.)]


def test_event_padding_clips_at_round_boundaries():
    h = Config().highlights
    data = SimpleNamespace(tickrate=10,players=[Player('a','A'),Player('b','B')],
        rounds=[Round(1,20,200)],deaths=[Death(30,'b','a','ak47'),Death(195,'c','a','awp')])
    views = select_views([ReelItem('x.dem','a',1,'kill_events')],{'x.dem':(data,{})},h.before,h.after)
    assert [(v.start_tick,v.end_tick) for v in views] == [(20,50),(145,201)]


# The only shot of a video is also its last: it stays 8 s (512 ticks) after the last kill,
# or until half a second after the player has fallen when they die up to 2 s past that.
@pytest.mark.parametrize('gap,tail,show_death', [
    (0, 32, True), (227, 259, True), (640, 672, True),
    (641, 512, False), (None, 512, False),
])
def test_last_kill_pov_shot_stays_eight_seconds_or_until_the_player_has_fallen(gap, tail, show_death):
    last = 106295  # Mirage 3–8: death at 106522, over half a second past the old cut.
    deaths = [Death(last-100, 'c', 'a', 'ak47'), Death(last, 'b', 'a', 'awp')]
    if gap is not None:
        deaths.append(Death(last+gap, 'a', None, 'world'))
    data = SimpleNamespace(tickrate=64, players=[Player('a','A')], rounds=[Round(12,105000,107000)], deaths=deaths)
    view, = select_views([ReelItem('x','a',12,'kill_events',weapons=['awp'])], {'x':(data,{})}, 5, 3)
    assert view.end_tick == last + tail
    assert view.kill_ticks == (last-100,last)
    expected = tuple(sorted({last-100,last,last+gap})) if show_death else view.kill_ticks
    assert view.event_ticks == expected
    if show_death and gap:
        from povforge.reel_events import cut_view
        plan = Plan('x','de_mirage',64,data.players[0],[Segment(12,105000,107000,'death')])
        with pytest.raises(ValueError,match='event'):
            cut_view(view,plan,None,105000,(last+gap-105000)/64)


def test_nearby_death_stops_at_round_boundary_and_next_round_cannot_extend_a_kill():
    data = SimpleNamespace(tickrate=10,players=[Player('a','A')],last_tick=300,
        rounds=[Round(1,10,190),Round(2,230,280)],round_starts=[0,200],
        deaths=[Death(180,'b','a','awp'),Death(199,'a','c','ak47')])
    item = ReelItem('x','a',1,'kill_events')
    view, = select_views([item],{'x':(data,{})},5,3)
    assert (view.end_tick,view.event_ticks) == (200,(180,199))
    data.deaths[-1] = Death(235,'a','c','ak47')
    view, = select_views([item],{'x':(data,{})},5,3)
    assert (view.end_tick,view.event_ticks) == (200,(180,))


def test_simultaneous_victims_are_two_kills_for_the_counter():
    data = SimpleNamespace(tickrate=64,players=[Player('a','A')],rounds=[Round(1,0,640)],
        deaths=[Death(200,'b','a','hegrenade'),Death(200,'c','a','hegrenade')])
    view, = select_views([ReelItem('x','a',1,'kill_events')],{'x':(data,{})},5,3)
    assert view.kill_ticks == (200,200)
