"""Small reusable event and timing index for recording selection, not capture."""
from .demo import event_round_end
from .planner import match_round_starts, plan_segments
from .reel_events import first_person_kills

VERSION = 5      # v5 indexes the uncut match separately from each player's shortened rounds.


def build(demo):
    events = []
    rounds = []
    for r in demo.rounds:
        stop = event_round_end(demo, r)
        deaths = sorted((d for d in demo.deaths if r.freeze_end_tick <= d.tick < stop), key=lambda d: d.tick)
        supported = set(first_person_kills(deaths))
        rounds.append({'number': r.number, 'start': 0, 'end': (stop-r.freeze_end_tick)/demo.tickrate})
        for d in deaths:
            events.append({'round': r.number, 'tick': d.tick, 'time': (d.tick-r.freeze_end_tick)/demo.tickrate,
                'attacker': d.attacker_steamid, 'victim': d.victim_steamid,
                'weapon': d.weapon or '', 'weapon_filter': d.weapon_filter,
                'headshot': bool(d.headshot), 'teamkill': bool(d.teamkill), 'pov': d in supported,
                'traits': list(d.traits),
                'posthumous': d.is_frag() and d not in supported})
    seconds = {}
    for p in demo.players:
        segments = plan_segments(demo.rounds, demo.deaths, p.steamid, demo.tickrate, demo.last_tick)
        by_round = {s.round_number: s.duration_seconds(demo.tickrate) for s in segments}
        seconds[p.steamid] = [by_round.get(r.number, 0) for r in demo.rounds]
    starts = match_round_starts(demo)
    continuous = max(0, demo.last_tick - starts[0]) / demo.tickrate if starts else 0.0
    return {'version': VERSION, 'rounds': rounds, 'events': events, 'seconds': seconds,
            'continuous_seconds': continuous}
