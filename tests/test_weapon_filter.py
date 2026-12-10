import json
from types import SimpleNamespace

import pytest

from povforge.model import Death,Player,Round
from povforge.reel import ReelItem,load_spec
from povforge.reel_events import select_views


def demo():
    return SimpleNamespace(tickrate=10,players=[Player('a','A'),Player('b','B')],
        rounds=[Round(1,0,500)],deaths=[Death(100,'b','a','ak47'),Death(150,'c','a','awp'),
        Death(350,'d','a','ak47')])


@pytest.mark.parametrize('mode',['kill_events','kills_deaths'])
def test_weapon_match_keeps_whole_mixed_multikill_but_not_unrelated_window(mode):
    item=ReelItem('x.dem','a',1,mode,weapons=['weapon_awp'])
    result=select_views([item],{'x.dem':(demo(),{})},5,3)
    # The one shot left by the filter opens with the round (10 s before its first kill); a
    # kill-POV video's last shot stays 8 s, kills and deaths ends by the pace.
    assert [(v.start_tick,v.end_tick,v.kill_ticks) for v in result]==[(0,230,(100,150)) if mode=='kill_events' else (0,180,(100,150))]


def test_weapon_filter_roundtrip_duel_and_no_matches(tmp_path):
    path=tmp_path/'spec.json'
    path.write_text(json.dumps({'items':[{'demo':'x.dem','steamid':'a','round':1,'weapons':['AWP','awp']}]}))
    assert load_spec(path)[1][0].weapons==('awp',)
    sides={1:{'a':2,'b':3}}
    data=demo(); data.deaths=[Death(100,'b','a','awp')]
    views=select_views([ReelItem('x.dem','a',1,'duel','b',weapons=['awp'])],{'x.dem':(data,sides)},5,3)
    assert [v.steamid for v in views]==['a','b']
    assert select_views([ReelItem('x.dem','a',1,'kill_events',weapons=['deagle'])],{'x.dem':(data,{})},5,3)==[]


@pytest.mark.parametrize('bad',[['awp;command'], 'awp', ['a'*100], [None]])
def test_filter_rejects_invalid_weapon_values(bad):
    with pytest.raises(ValueError):
        ReelItem('x.dem','a',1,weapons=bad)


def test_queue_and_recovery_preserve_weapon_filter(tmp_path):
    from povforge.gui.server import Queue
    from test_gui import FakeJob
    queue=Queue(FakeJob(),{},store=tmp_path/'queue.json')
    queue.add_reel('AWP',[{'demo':'x.dem','steamid':'a','round':1,'weapons':['awp']}])
    restored=Queue(FakeJob(),{},store=tmp_path/'queue.json')
    assert restored.snapshot()['items'][0]['reel'][0]['weapons']==['awp']


def test_grenade_impacts_and_effects_use_the_lethal_hit_and_thrower_clock():
    import pandas as pd
    from povforge.demo import _read_deaths
    from povforge.recording_details import build

    hits = [(100,'hegrenade'), (200,'hegrenade'), (300,'flashbang'), (400,'inferno'),
            (500,'decoy'), (600,'decoy'), (700,'smokegrenade'), (800,'molotov'),
            (900,'incgrenade'), (1000,'ak47'), (1100,'planted_c4'), (1200,'hegrenade')]
    deaths = pd.DataFrame([dict(tick=t, attacker_steamid='a', user_steamid='b', weapon=w)
                           for t,w in hits])
    def events(rows, **extra):
        return pd.DataFrame([dict(tick=t, user_steamid=sid, **extra) for t,sid in rows])

    class Parser:
        def parse_event(self, name):
            assert name == 'player_death'
            return deaths
        def parse_events(self, names):
            # At tick 100 another player's HE explodes while ours hits the victim.
            return [('hegrenade_detonate',events([(100,'c'),(150,'a'),(200,'a')])),
                    ('decoy_detonate',events([(540,'a'),(600,'a')])),
                    ('grenade_thrown',pd.concat([events([(80,'a'),(170,'a')],weapon='hegrenade'),
                                                  events([(470,'a'),(560,'a')],weapon='decoy')])),
                    ('player_hurt',deaths.assign(health=0,dmg_health=1))]

    data = demo()
    data.deaths = _read_deaths(Parser())
    data.rounds = [Round(1,0,1300)]
    data.last_tick = 1300
    expected = {'utility_impact': [100,300,500,700,800,900], 'utility_damage': [200,400,600]}
    inspected = build(data)['events']
    for group,ticks in expected.items():
        assert [e['tick'] for e in inspected if e.get('weapon_filter') == group] == ticks
        for mode in ('kill_events','kills_deaths','duel'):
            item = ReelItem('x.dem','a',1,mode,'b',weapons=[group])
            views = select_views([item],{'x.dem':(data,{1:{'a':2,'b':3}})},1,.5)
            assert sorted({t for v in views for t in v.event_ticks}) == ticks
    assert inspected[-1]['weapon_filter'] is None  # no telemetry for the final ambiguous HE
    assert data.deaths[0].matches_weapons(('hegrenade',))  # previously saved exact weapon filter
    assert data.deaths[1].matches_weapons(('hegrenade',))
