"""Small reusable event and timing index for recording selection, not capture."""
from .demo import event_round_end, next_buy_end
from .planner import PlanOptions, match_round_starts, plan_segments, pov_stop, round_picture_stop
from .reel_events import first_person_kills

VERSION = 8      # Round entry, result, and adjacent clocks for the commentary editor.


def build(demo):
    events = []
    rounds = []
    starts = match_round_starts(demo)
    pov_seconds = {p.steamid: [] for p in demo.players}
    for r, entry in zip(demo.rounds, starts):
        stop = event_round_end(demo, r)
        deaths = sorted((d for d in demo.deaths if r.freeze_end_tick <= d.tick < stop), key=lambda d: d.tick)
        fallen = {}
        for death in deaths:
            fallen.setdefault(death.victim_steamid, death.tick)
        picture = round_picture_stop(r, stop, deaths, demo.tickrate, final=r == demo.rounds[-1])
        for sid, lengths in pov_seconds.items():
            end = pov_stop(picture, fallen.get(sid), demo.tickrate)
            lengths.append(max(0, end - r.freeze_end_tick) / demo.tickrate)
        supported = set(first_person_kills(deaths))
        # For a no-frag POV the default clip ends after the round result, but a
        # manual endpoint may extend up to the next round while the player is alive.
        normal = min(stop, r.end_tick + round(PlanOptions.post_round_seconds * demo.tickrate))
        live = next_buy_end(demo, r, stop)
        rounds.append({'number': r.number, 'start': 0, 'end': (stop-r.freeze_end_tick)/demo.tickrate,
                       'offset': (r.freeze_end_tick-starts[0])/demo.tickrate,
                       'buy_before': (r.freeze_end_tick-entry)/demo.tickrate,
                       'result': (r.end_tick-r.freeze_end_tick)/demo.tickrate,
                       'buy_seconds': (live-stop)/demo.tickrate if live is not None else 0.,
                       'highlight_end': (normal-r.freeze_end_tick)/demo.tickrate})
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
    continuous = max(0, demo.last_tick - starts[0]) / demo.tickrate if starts else 0.0
    return {'version': VERSION, 'rounds': rounds, 'events': events, 'seconds': seconds, 'pov_seconds': pov_seconds,
            'continuous_seconds': continuous}
