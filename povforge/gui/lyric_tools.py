"""Song lookup and translation. Network calls only follow explicit button presses."""
from __future__ import annotations

import html
import json
import math
import urllib.error
import urllib.request
from dataclasses import replace
from http.client import HTTPException
from urllib.parse import urlencode

from .. import __version__, lyrics

_SEARCH = 'https://lrclib.net/api/search'
_TRANSLATE = 'https://api.mymemory.translated.net/get'


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _get(endpoint, params):
    req = urllib.request.Request(endpoint + '?' + urlencode(params), headers={
        'User-Agent': f'PovForge/{__version__} (https://github.com/Chester-chs/CS2-povforge)',
        'Accept': 'application/json',
    })
    with urllib.request.build_opener(_NoRedirect).open(req, timeout=10) as response:
        data = response.read(2_000_001)
    if len(data) > 2_000_000:
        raise ValueError('Reply too large.')
    return json.loads(data)


def search(query):
    if not isinstance(query, str) or not 1 <= len(query.strip()) <= 200 or any(c in query for c in '\\\r\n'):
        raise ValueError('请输入歌名或歌手。 Enter the song title or artist.')
    artist, sep, title = query.strip().partition(' - ')
    params = {'artist_name': artist.strip(), 'track_name': title.strip()} if sep else {'q': query.strip()}
    try:
        records = _get(_SEARCH, params)
        if not isinstance(records, list):
            raise ValueError()
    except (OSError, HTTPException, ValueError, RecursionError):
        raise ValueError('无法连接 LRCLIB，请稍后重试或导入 LRC。 Lyrics search unavailable. Try importing an LRC.') from None
    seen, results = set(), []
    for record in records:
        if not isinstance(record, dict):
            continue
        text = record.get('syncedLyrics')
        if not isinstance(text, str) or text in seen or len(text) > lyrics.MAX_TEXT:
            continue
        try:
            duration = float(record.get('duration'))
            if not math.isfinite(duration) or duration <= 0:
                continue
            lyrics.parse(text, require_complete=False)
        except (ValueError, TypeError, OverflowError):
            continue
        seen.add(text)
        name = ' · '.join(str(record.get(k) or '')[:120] for k in ('trackName', 'artistName'))
        results.append({'name': name, 'seconds': round(duration), 'text': text})
        if len(results) == 6:
            break
    return {'results': results}


def _translate(line: str) -> str:
    if len(line.encode('utf-8')) > 500:
        raise ValueError('歌词单句过长，请拆成短句。 Split the long line before translating.')
    try:
        answer = _get(_TRANSLATE, {'langpair': 'en|zh-CN', 'q': line})
        if not isinstance(answer, dict) or str(answer.get('responseStatus')) != '200' or answer.get('quotaFinished'):
            raise ValueError()
        translated = answer['responseData']['translatedText']
        if not isinstance(translated, str):
            raise ValueError()
        result = ' '.join(html.unescape(translated).split())
        if not lyrics.has_chinese(result) or len(result) > 350:
            raise ValueError()
        return result
    except (OSError, HTTPException, ValueError, KeyError, TypeError, RecursionError):
        raise ValueError('暂时无法翻译，请稍后重试，或在英文后用 | 补上中文。 '
                         'Translation unavailable. Retry later or add Chinese after |.') from None


def prepare(text, *, translate=False):
    cues = lyrics.parse(text, require_complete=False)
    # Reuse a supplied translation for a repeated chorus. Never replace an existing one.
    known = {c.original: c.translation for c in cues if c.translation}
    pending = list(dict.fromkeys(c.original for c in cues if c.missing and c.original not in known))
    error = ''
    if translate:
        # Return small checkpoints so the user can cancel, retry or revise a partial translation.
        for line in pending[:4]:
            try:
                known[line] = _translate(line)
            except ValueError as exc:
                error = str(exc)
                break
    cues = [replace(c, translation=known[c.original]) if c.missing and c.original in known else c for c in cues]
    first = next(c for c in cues if c.original)
    return {'text': lyrics.serialize(cues), 'missing': sum(w not in known for w in pending),
            'count': sum(bool(c.original) for c in cues), 'first': first.ms / 1000,
            'original': first.original, 'translation': first.translation, 'error': error}


def handle(action, body):
    try:
        if not isinstance(body, dict):
            raise ValueError('Invalid request.')
        if action == 'search':
            return search(body.get('query')), 200
        if action in ('prepare', 'translate'):
            return prepare(body.get('text'), translate=action == 'translate'), 200
        return {'error': 'Unknown lyrics action.'}, 404
    except ValueError as exc:
        return {'error': str(exc)}, 400
