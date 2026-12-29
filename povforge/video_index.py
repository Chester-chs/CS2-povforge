"""Event times in finished videos. Indexes are optional and bound to file identity."""
from __future__ import annotations

import hashlib
import json
import secrets
from pathlib import Path

MAX_BYTES=4*1024*1024
INDEX_DIR = '成片索引'


def sidecar(video):
    return Path(str(video)+'.povforge.json')


def _read_json(path,default):
    try:
        if Path(path).stat().st_size>MAX_BYTES: return default
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError,ValueError,RecursionError):
        return default


def clean(rows):
    result=[]
    for e in rows[:10000] if isinstance(rows,list) else []:
        if not isinstance(e,dict) or e.get('kind') not in ('round','kill','death','replay'): continue
        at=e.get('at')
        if type(at) not in (int,float) or not 0<=at<=1e7: continue
        row={'at':float(at),'kind':e['kind']}
        if type(e.get('round')) is int and 0<=e['round']<=1000: row['round']=e['round']
        for key in ('player','victim','weapon','map','source'):
            if isinstance(e.get(key),str): row[key]=e[key][:256]
        if type(e.get('headshot')) is bool: row['headshot']=e['headshot']
        result.append(row)
    return sorted(result,key=lambda e:e['at'])


def _store(path, data):
    temp = path.with_name(path.name + '.' + secrets.token_hex(8) + '.tmp')
    try:
        body = json.dumps(data, ensure_ascii=False, allow_nan=False)
        if len(body.encode('utf-8')) > MAX_BYTES:
            return False
        path.parent.mkdir(parents=True, exist_ok=True)
        temp.write_text(body, encoding='utf-8')
        temp.replace(path)
        return True
    except (OSError, ValueError, TypeError, RecursionError):
        return False
    finally:
        try: temp.unlink(missing_ok=True)
        except OSError: pass


def write(video, events, *, cuts=None):
    """Stage an index with its working video until the final MP4 is published."""
    try:
        st = Path(video).stat()
        key = file_key(video, st)
    except OSError:
        return False
    data = {'version': 1, 'size': st.st_size, 'mtime_ns': st.st_mtime_ns, 'key': key, 'events': clean(events)}
    if cuts is not None:
        data['cuts'] = cuts
    return _store(sidecar(video), data)


def _matches(data, st, key):
    # Older sidecars stored only size and time. New ones use the same
    # path-independent fingerprint as archived indexes.
    return (isinstance(data, dict) and data.get('version') == 1 and data.get('size') == st.st_size
            and data.get('mtime_ns') == st.st_mtime_ns and data.get('key', key) == key)


def file_key(video, st):
    # Independent from the title and folder. Sample the video to separate unrelated
    # exports with equal file size and timestamp without hashing gigabytes on open.
    digest = hashlib.sha256(f'{st.st_size}:{st.st_mtime_ns}:'.encode())
    with Path(video).open('rb') as stream:
        digest.update(stream.read(4096))
        stream.seek(max(0, st.st_size - 4096))
        digest.update(stream.read(4096))
    return digest.hexdigest() + '.json'


def relocate(old, new, work=None, *, copied=False):
    """Archive a staged or legacy sidecar, removing it only after the index is stored."""
    source = sidecar(old)
    data = _read_json(source, None)
    if not isinstance(data, dict):
        return False
    try:
        st = Path(new).stat()
        key = file_key(new, st)
        if not _matches(data, st, key):
            # A successful cross-volume copy may round the timestamp on the new filesystem.
            if not copied or data.get('size') != st.st_size:
                return False
            original = Path(old).stat()
            old_key = file_key(old, original)
            if not _matches(data, original, old_key) or file_key(new, original) != old_key:
                return False
        data = {**data, 'mtime_ns': st.st_mtime_ns, 'key': key}
        work = Path(work) if work is not None else Path(new).parent / '工作文件'
        target = work / INDEX_DIR / key
        if not _store(target, data):
            return False
        source.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def read_data(video, work=None):
    """Return only an index matching the current file, including its optional edit points."""
    video = Path(video)
    roots = [video.parent / '工作文件', video.parent.parent / '工作文件']
    if work is not None:
        roots.insert(0, Path(work))
    try:
        st = video.stat()
        working = work is not None and video.resolve().is_relative_to(Path(work).resolve())
        staged = _read_json(sidecar(video), None)
        name = file_key(video, st) if isinstance(staged, dict) else None
        if working and _matches(staged, st, name):
            return staged
        for root in dict.fromkeys(roots):
            directory = root / INDEX_DIR
            if directory.is_dir():
                name = name or file_key(video, st)
                data = _read_json(directory / name, None)
                if _matches(data, st, name):
                    return data
        if _matches(staged, st, name):
            if work is not None and not working:
                relocate(video, video, work)
            return staged
    except OSError:
        pass
    return {}


def read(video, work=None):
    return clean(read_data(video, work).get('events'))


def event_rows(demo, steamid, sides=None):
    """Read all source events independently of an existing recording's cached index."""
    from .demo import event_round_end
    names={p.steamid:p.name for p in demo.players}
    rows=[]
    for r in demo.rounds:
        stop = event_round_end(demo,r)
        for d in demo.deaths:
            if not r.freeze_end_tick<=d.tick<stop: continue
            if d.attacker_steamid==steamid and d.is_frag((sides or {}).get(r.number)): kind='kill'
            elif d.victim_steamid==steamid: kind='death'
            else: continue
            rows.append({'tick':d.tick,'round':r.number,'kind':kind,'player':names.get(steamid,steamid),
                         'victim':names.get(d.victim_steamid,d.victim_steamid or ''),
                         'weapon':d.weapon or '', 'headshot':bool(d.headshot)})
    return rows


def record_events(job,demo,steamid):
    rows = event_rows(demo, steamid)
    if not _store(Path(job)/'event-index.json', rows):
        raise OSError('Could not save the recording event index.')
    return rows


def source_markers(job,plan,round_number,rows=None):
    from .hlae import actual_starts,clip_id
    rounds = getattr(plan, 'continuous_rounds', None)
    seg=next((s for s in (rounds or plan.segments) if s.round_number==round_number),None)
    if seg is None: return []
    take = plan.segments[0] if rounds else seg
    start=actual_starts(job).get(clip_id(take),float(take.start_tick))
    if rows is None:
        rows=_read_json(Path(job)/'event-index.json',None)
    if not isinstance(rows,list):
        rows=[{'tick':r[0],'kind':'kill','round':seg.round_number} for r in _read_json(Path(job)/'kills.json',[])
              if isinstance(r,list) and r and type(r[0]) in (int,float) and seg.start_tick<=r[0]<seg.end_tick]
    result=[]
    for row in rows:
        if isinstance(row,dict) and row.get('round')==round_number and type(row.get('tick')) in (int,float):
            result.append({**row,'at':(row['tick']-start)/plan.tickrate,'player':plan.player.name,
                           'map':plan.map_name,'source':Path(plan.demo_path).name})
    return result


class IndexedOrder(list):
    pass


def index_order(order,windows,contexts,in_parts=False,*,demo_sources=None):
    """``in_parts``: a round can come in several parts (reel "skip_quiet"). Only the first starts the
    round in the finished video's events; the later ones just name it at their cut."""
    lookup={}; started=set()
    fresh = {}
    for source,spans in windows.items():
        if source not in contexts: continue
        job,plan=contexts[source]
        demo, sid, number = source
        if demo_sources is not None and (demo, sid) not in fresh:
            data, sides = demo_sources[demo]
            fresh[demo, sid] = event_rows(data, sid, sides)
        events = source_markers(job, plan, number, fresh.get((demo, sid)))
        for span in spans:
            lookup[str(span[0])]=(events, number, plan)
    result=IndexedOrder(order); result.markers=[]
    # A commentary cut can follow its speaker past the planned out-point.
    result.marker_sources = {clip: events for clip, (events, _, _) in lookup.items()}
    result.source_events = {clip: sorted(e['at'] for e in events if e.get('kind') in ('kill', 'death'))
                            for clip, (events, _, _) in lookup.items()}
    for clip,a,b,kills in order:
        if str(clip) not in lookup:
            result.markers.append([{'at':0,'kind':'replay'}]);continue
        events,round_number,plan=lookup[str(clip)]
        again={'again':True} if in_parts and str(clip) in started else {}
        started.add(str(clip))
        markers = [{'at':0,'kind':'round','round':round_number,'player':plan.player.name,
                    'map':plan.map_name,'source':Path(plan.demo_path).name,**again}]
        for event in events:
            at = event['at'] - a
            if demo_sources is not None and event['kind'] == 'kill':
                # The counter, replay and music follow these exact same offsets. In
                # particular, do not resurrect posthumous kills in a death hold.
                at = next((k for k in kills if abs(k - at) < 1e-7), None)
                if at is None:
                    continue
            elif not a <= event['at'] < b:
                continue
            markers.append({**event, 'at': at})
        result.markers.append(markers)
    return result


def flatten(markers,durations,offset=0):
    rows=[];cursor=offset
    for group,duration in zip(markers,durations):
        rows.extend({**e,'at':cursor+e['at']} for e in group if 0<=e['at']<duration and not e.get('again'))
        cursor+=duration
    return clean(rows)


def effect_events(moments,chosen,fx,sequence,durations,crossings):
    from .effects import mapped,time_map
    rows=[];cursor=0
    for i,((kind,value),duration) in enumerate(zip(sequence,durations)):
        if i: cursor-=crossings[i-1]
        if kind=='moment':
            m=moments[value]
            parts=time_map(m.length,chosen[value],fx['slowmo_speed'] if fx['kill_slowmo'] else None)
            rows.extend({**e,'at':cursor+mapped(e['at'],parts)} for e in m.events
                        if 0<=e['at']<m.length and not e.get('again'))
        cursor+=duration
    return clean(rows)
