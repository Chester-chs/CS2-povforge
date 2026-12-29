"""Explicit local exports with a whitelist and conservative log redaction."""
import json
from pathlib import Path
import re
import secrets
import time


# Recorder lines that name a player. Opponents in a clutch reel are in no list of the task.
_NAMED = re.compile(r"(?:Using |inputs for |settings for |Recording |verify |align )(.+)"
                    r"(?:'s own settings from | \.\.\.|; using \d| at \d+×\d+ \(|'s native capture |'s take to )")


def redact(value, names=()):
    text = str(value)[:2000]
    if re.search(r'''(?i)api.?key|authorization|bearer\s|password|secret|(?:token|cookie)["']?\s*[:=]|\bsk-[a-z]''', text):
        return '[sensitive line removed]'
    names = sorted({n for n in names if isinstance(n, str) and n}, key=len, reverse=True)
    for name in names:
        if re.search(r'[\\/]', name):              # before the rest of the name is taken for a path
            text = text.replace(name, '[player]')
    text = re.sub(r'https?://\S+', '[url]', text, flags=re.I)
    text = re.sub(r'(?<!\d)\d{17}(?!\d)', '[player id]', text)
    text = re.sub(r'(?i)(\b(?:Reel source \d+/\d+|Recording co-op):\s*)[^\r\n]+?\.dem(?:\.(?:bz2|gz|zst))?(?=$|,)',
                  r'\1[demo]', text)
    text = re.sub(r'(?i)(\b(?:Reading|Using the earlier reading of) )[^\r\n]+\.dem(?:\.(?:bz2|gz|zst))?'
                  r'(?= (?:\.\.\.|\(\d+ clips?\))$)', r'\1[demo]', text)
    text = re.sub(r'[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}', '[email]', text)
    text = re.sub(r'(?i)(?:[a-z]:[\\/]|\\\\|(?<!\w)/)[^\r\n]*', '[path]', text)
    for name in names:
        text = text.replace(name, '[player]')
    return text


def build(version, prefs, setup, job, own=None):
    names = [job.get('player', ''), *job.get('players', ())]
    names += [v.get('name', '') for v in prefs.get('player_folders', {}).values() if isinstance(v, dict)]
    names += [name for line in (job.get('error', ''), *job.get('lines', [])) for name in _NAMED.findall(str(line))]
    # A line with JSON writes quotes in a name differently.
    names += [json.dumps(name, ensure_ascii=False)[1:-1] for name in names if isinstance(name, str)]
    frame = job.get('frame')
    def allowed(key, values, default):
        return job.get(key) if job.get(key) in values else default
    return {'format': 1, 'app_version': version, 'created_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
            'components': {k: bool(setup.get(k)) for k in ('windows', 'cs2', 'hlae', 'ffmpeg',
                            'steam_running', 'cs2_running', 'settings_pending')},
            'anticheat_running': bool(setup.get('anticheat')),
            'recording': {'fps': prefs.get('record_fps', 60),
                          'resolution': '{}x{}'.format(*frame) if frame else None,       # of this task's video
                          # The user's own play: their CS2 resolution, window, video size and scaling.
                          'own_display': {k: own[k] for k in ('size', 'window', 'frame', 'fit')} if own else None},
            'job': {'state': allowed('state', ('idle','running','done','error','cancelled'), 'unknown'),
                    'kind': allowed('kind', ('match','reel'), 'unknown'),
                    'stage': allowed('stage', ('read','record','overlays','intro','compose','extras','cut','done'), ''),
                    'error': redact(job.get('error', ''), names),
                    'recent_log': [redact(line, names) for line in job.get('lines', [])[-60:]]}}


def write(folder, report):
    folder = Path(folder)
    path = folder / ('PovForge-diagnostics-' + time.strftime('%Y%m%d-%H%M%S') + '-' + secrets.token_hex(4) + '.json')
    with path.open('x', encoding='utf-8') as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
    return path
