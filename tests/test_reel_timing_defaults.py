from types import SimpleNamespace

import pytest

from povforge.config import Config
from povforge.model import Death, Player, Plan, Round, Segment
from povforge.reel import ReelItem, _cut_points
from povforge.reel_events import select_views


# A round is one shot. Kill POV cuts 2 s after its last kill, and the video's last shot stays 8 s.
# Every mode opens a round 10 s before its first event (here: with the round); kills and deaths
# ends by the pace.
@pytest.mark.parametrize('mode,tail,last_tail', [('kill_events', 20, 80), ('kills_deaths', 30, 30)])
def test_each_round_is_one_shot_with_one_tail(mode, tail, last_tail):
    h = Config().highlights
    data = SimpleNamespace(tickrate=10, players=[Player('a','A'),Player('b','B')],
        rounds=[Round(1,0,500), Round(2,550,1100)], deaths=[Death(100,'b','a','ak47'),
        Death(175,'c','a','ak47'), Death(300,'d','a','awp'), Death(750,'b','a','ak47'),
        Death(900,'c','a','ak47'), Death(1050,'d','a','awp')], last_tick=1200)
    items = [ReelItem('x.dem','a',n,mode) for n in (1,2)]
    views = select_views(items,{'x.dem':(data,{})},h.before,h.after)
    assert [(v.start_tick,v.end_tick,v.event_ticks) for v in views] == [
        (0, 300 + tail, (100,175,300)), (650, 1050 + last_tail, (750,900,1050))]


@pytest.mark.parametrize('before,after', [(5, 3), (2, .8), (6, 2.5), (10, 5)])
@pytest.mark.parametrize('gap', [80, 81, 700])     # there was a cut above 8 s until 1.0.4
@pytest.mark.parametrize('mode,second', [('kill_events', 'kill'), ('kills_deaths', 'kill'), ('kills_deaths', 'death')])
def test_nothing_between_two_events_of_a_round_is_cut(mode, second, gap, before, after):
    later = Death(150+gap,'c','a','ak47') if second == 'kill' else Death(150+gap,'a','x','awp')
    data = SimpleNamespace(tickrate=10, players=[Player('a','A')], rounds=[Round(1,0,1000)],
        deaths=[Death(150,'b','a','ak47'), later])
    view, = select_views([ReelItem('x','a',1,mode)], {'x':(data,{})}, before, after)
    assert view.event_ticks == (150,150+gap)
    assert view.kill_ticks == ((150,150+gap) if second == 'kill' else (150,))
    assert view.start_tick < 150 and view.end_tick > 150+gap


@pytest.mark.parametrize('mode,expected', [
    ('kills', (640, 1152, 1938)),
    ('kill_events', (640, 1152, 1938, 2450)),  # close death anchors the last tail
    ('kills_deaths', (640, 1152, 1938, 2450)),
])
def test_same_round_different_modes(mode, expected):
    data = SimpleNamespace(tickrate=64, players=[Player('a','A')], rounds=[Round(1,0,3600)],
        deaths=[Death(640,'b','a','ak47'),Death(1152,'c','a','ak47'),
                Death(1938,'d','a','ak47'),Death(2450,'a','x','awp')])
    view, = select_views([ReelItem('x','a',1,mode)], {'x':(data,{})}, 5, 3)
    assert view.event_ticks == expected
    assert view.kill_ticks == (640, 1152, 1938)


@pytest.mark.parametrize('mode', ['kill_events', 'kills_deaths'])
def test_team_and_posthumous_kills_do_not_create_events(mode):
    data = SimpleNamespace(tickrate=10, players=[Player('a','A')], rounds=[Round(1,0,1000)],
        deaths=[Death(100,'g','a','ak47',teamkill=True), Death(150,'b','a','ak47'),
                Death(300,'c','a','ak47',teamkill=True), Death(450,'d','x','ak47'), Death(600,'e','a','ak47'),
                Death(800,'a','x','ak47'), Death(825,'f','a','inferno')])
    view, = select_views([ReelItem('x','a',1,mode)], {'x':(data,{})}, 5, 3)
    assert view.event_ticks == ((150, 600, 800) if mode == 'kills_deaths' else (150, 600))
    assert view.kill_ticks == (150, 600)


def test_simultaneous_victims_count_twice_in_one_shot_with_a_much_later_kill():
    data = SimpleNamespace(tickrate=10, players=[Player('a','A')], rounds=[Round(1,0,800)],
        deaths=[Death(150,'b','a','hegrenade'), Death(150,'c','a','hegrenade'), Death(500,'d','a','ak47')])
    view, = select_views([ReelItem('x','a',1,'kill_events')], {'x':(data,{})}, 2, .8)
    assert view.kill_ticks == (150,150,500) and view.event_ticks == (150,500)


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
    assert [(v.start_tick,v.end_tick) for v in views] == [(20,201)]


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
    assert last - 100 < view.start_tick <= last
    assert view.kill_ticks == (last,)
    expected = tuple(sorted({last,last+gap})) if show_death else view.kill_ticks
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
