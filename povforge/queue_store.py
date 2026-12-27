"""Bounded, atomic task snapshots. Reading never starts a task."""
import json
from pathlib import Path

from .key_bindings import keyboard_options

SETTINGS = ('output','record_res','record_fps',
            'intro','upload','by_player','player_folders','check_video','player_look','player_look_urls','player_pictures','own_fit')
MAX_BYTES = 8*1024*1024
MAX_ITEMS = 2000


def settings(prefs):
    options = {k: prefs[k] for k in SETTINGS if k in prefs}
    options.update(keyboard_options(prefs))
    return json.loads(json.dumps(options, allow_nan=False))


def load(path):
    if not path or not Path(path).exists():
        return [], ''
    try:
        if Path(path).stat().st_size > MAX_BYTES:
            raise ValueError('Task snapshot is too large.')
        data=json.loads(Path(path).read_text(encoding='utf-8'))
        if data.get('version') != 1 or not isinstance(data.get('items'),list) or len(data['items'])>MAX_ITEMS:
            raise ValueError('Unsupported task snapshot.')
        from .model import ReelItem
        ids=set(); items=[]
        for item in data['items']:
            if not isinstance(item,dict) or type(item.get('id')) is not int or item['id']<1 or item['id'] in ids:
                raise ValueError('Invalid task identity.')
            ids.add(item['id'])
            if item.get('kind') not in ('match','reel') or item.get('state') not in ('queued','running','done','error','cancelled'):
                raise ValueError('Invalid task type or state.')
            if 'trial' in item and type(item['trial']) is not bool:
                raise ValueError('Invalid trial flag.')
            if 'continuous_match' in item and type(item['continuous_match']) is not bool:
                raise ValueError('Invalid match capture flag.')
            for key in ('name','path','steamid','map','result','error'):
                if not isinstance(item.get(key,''),str) or len(item.get(key,''))>8192:
                    raise ValueError('Invalid task text.')
            if not isinstance(item.get('rounds'),list) or any(type(r) is not int or not 1<=r<=1000 for r in item['rounds']):
                raise ValueError('Invalid rounds.')
            if item['kind']=='match' and (not item.get('path') or not item.get('steamid')):
                raise ValueError('Missing Demo or player.')
            if item['kind']=='reel':
                rows=item.get('reel')
                if not isinstance(rows,list) or not rows or len(rows)>10000:
                    raise ValueError('Invalid reel.')
                for row in rows:
                    ReelItem(**{k:v for k,v in row.items() if k not in ('name', 'teammate_name')})
            if not isinstance(item.get('settings',{}),dict):
                raise ValueError('Invalid recording settings.')
            item['settings']=settings(item.get('settings',{}))
            if item['state']=='running':
                item['state']='queued'
                item['error']=''
            items.append(item)
        return items,''
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        return [],'Saved tasks could not be read. The original snapshot was kept.'


def save(path,items):
    if path is None:
        return ''
    from .fsutil import atomic_write_text
    try:
        body=json.dumps({'version':1,'items':items},ensure_ascii=False,allow_nan=False)
        if len(body.encode('utf-8'))>MAX_BYTES or len(items)>MAX_ITEMS:
            raise ValueError('Task snapshot is too large.')
        atomic_write_text(path,body,sync=True)
        return ''
    except (OSError,ValueError,TypeError):
        return 'Tasks could not be saved. Keep the app open and check free disk space.'
