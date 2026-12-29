"""Bounded, atomic task snapshots. Reading never starts a task."""
import json
from collections import Counter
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


def _check_text(row, keys):
    for key in keys:
        value = row.get(key, '')
        if not isinstance(value, str) or len(value) > 8192 or '\0' in value:
            raise ValueError('Invalid task text.')
        value.encode('utf-8')  # JSON escapes can represent a lone surrogate that cannot be saved.


def _valid_round(value):
    return type(value) is int and 1 <= value <= 1000


def validate_selection(row: dict) -> None:
    """Apply the same rules before allocating an ID and when recovering a saved task."""
    if not isinstance(row, dict) or row.get('kind') not in ('match', 'reel'):
        raise ValueError('Invalid task type.')
    for flag in ('trial', 'continuous_match'):
        if flag in row and type(row[flag]) is not bool:
            raise ValueError('Invalid recording flag.')
    _check_text(row, ('name', 'path', 'steamid', 'map', 'result', 'error'))
    if not isinstance(row.get('rounds'), list) or not all(map(_valid_round, row['rounds'])):
        raise ValueError('Invalid rounds.')
    if row['kind'] == 'match':
        if not row.get('path', '').strip() or not row.get('steamid', '').strip():
            raise ValueError('Missing Demo or player.')
        return

    from .model import ReelItem
    clips = row.get('reel')
    if not isinstance(clips, list) or not 1 <= len(clips) <= 10000:
        raise ValueError('Invalid reel.')
    for clip in clips:
        if not isinstance(clip, dict) or not _valid_round(clip.get('round')):
            raise ValueError('Invalid reel round.')
        _check_text(clip, ('demo', 'steamid', 'name', 'teammate', 'teammate_name', 'opponent'))
        if not clip.get('demo', '').strip() or not clip.get('steamid', '').strip():
            raise ValueError('Missing Demo or player.')
        try:
            ReelItem(**{k: v for k, v in clip.items() if k not in ('name', 'teammate_name')})
        except (TypeError, KeyError, AttributeError, OverflowError) as exc:
            raise ValueError('Invalid reel selection.') from exc


def load_with_next_id(path):
    """Recover independent rows. Keep ambiguous IDs out of circulation and preserve the original."""
    if not path or not Path(path).exists():
        return [], '', 1
    try:
        if Path(path).stat().st_size > MAX_BYTES:
            raise ValueError('Task snapshot is too large.')
        data = json.loads(Path(path).read_text(encoding='utf-8'))
        if (not isinstance(data, dict) or type(data.get('version')) is not int or data['version'] != 1
                or not isinstance(data.get('items'), list) or len(data['items']) > MAX_ITEMS):
            raise ValueError('Unsupported task snapshot.')
    except (OSError, ValueError, RecursionError):
        return [], 'Saved tasks could not be read. The original snapshot was kept.', 1

    # IDs travel through JavaScript numbers. Never restore ambiguous identities.
    ids = Counter(item['id'] for item in data['items'] if isinstance(item, dict)
                  and type(item.get('id')) is int and 1 <= item['id'] < 2**53)
    items = []
    for item in data['items']:
        if not isinstance(item, dict) or type(item.get('id')) is not int or ids[item['id']] != 1:
            continue
        try:
            if item.get('state') not in ('queued', 'running', 'done', 'error', 'cancelled'):
                raise ValueError('Invalid task state.')
            validate_selection(item)
            if not isinstance(item.get('settings', {}), dict):
                raise ValueError('Invalid recording settings.')
            item['settings'] = settings(item.get('settings', {}))
            item.setdefault('name', '')
            # Extra fields from older versions also have to survive the next UTF-8 save.
            json.dumps(item, ensure_ascii=False, allow_nan=False).encode('utf-8')
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
            continue
        if item['state'] == 'running':
            item['state'] = 'queued'
            item['error'] = ''
        items.append(item)
    skipped = len(data['items']) - len(items)
    warning = f'Skipped {skipped} invalid saved tasks. The original snapshot was kept.' if skipped else ''
    return items, warning, max(ids, default=0) + 1


def load(path):
    items, warning, _ = load_with_next_id(path)
    return items, warning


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
    except (OSError,ValueError,TypeError,RecursionError,OverflowError):
        return 'Tasks could not be saved. Keep the app open and check free disk space.'
