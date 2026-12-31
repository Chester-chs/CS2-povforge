"""Local editing sessions. Inputs come from the library, a native dialog or an image drop."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
import io
import math
from pathlib import Path
import secrets
import tempfile
import threading
import time

from .. import recordings, video_index
from ..compose import free_name, safe_filename
from ..fsutil import publish_new


IMAGE_LIMIT = 24 * 1024 * 1024
SESSION_LIFETIME = 2 * 60 * 60
AUDIO_TYPES = {'.wav', '.mp3', '.m4a', '.aac', '.flac', '.ogg', '.opus', '.mp4', '.mov', '.mkv', '.webm'}


def number(value, name, low, high):
    if type(value) not in (float, int) or not low <= value <= high:
        raise ValueError(f'{name} must be between {low:g} and {high:g}.')
    return float(value)


@dataclass
class MediaFile:
    path: Path
    kind: str
    fingerprint: tuple

    @classmethod
    def register(cls, path, kind):
        path = Path(path).resolve(strict=True)
        if not path.is_file():
            raise ValueError('Media file unavailable.')
        st = path.stat()
        return cls(path, kind, (st.st_size, st.st_mtime_ns, st.st_ino))

    def current(self):
        try:
            st = self.path.stat()
            if (st.st_size, st.st_mtime_ns, st.st_ino) == self.fingerprint:
                return self.path
        except OSError:
            pass
        raise ValueError(f'File changed or moved. Open it again: {self.path.name}')


@dataclass
class EditSession:
    video: MediaFile
    row: dict
    work: Path
    ffmpeg: str
    info: dict
    temp: tempfile.TemporaryDirectory
    files: dict = field(default_factory=dict)
    busy: bool = False
    closed: bool = False
    last_used: float = field(default_factory=time.monotonic)
    cut_options: list | None = None
    cut_movie: Path | None = None
    cut_source: Path | None = None
    external_audio: tuple | None = None
    prepared_movie: Path | None = None
    previews: list = field(default_factory=list)
    readers: int = 0

    @property
    def scratch(self):
        return Path(self.temp.name)


class MovieEditor:
    def __init__(self):
        self.lock = threading.RLock()
        self.sessions = {}

    def _expire(self):
        now = time.monotonic()
        for key, session in list(self.sessions.items()):
            if not session.busy and not session.readers and now - session.last_used >= SESSION_LIFETIME:
                self.close(key)

    def open(self, video, row, work, ffmpeg):
        from .. import cut_review
        source = MediaFile.register(video, 'video')
        if source.path.suffix.lower() not in recordings.EXTENSIONS:
            raise ValueError('Choose an MP4, MOV or MKV video.')
        work = Path(work)
        info = cut_review.describe(source.path, work, ffmpeg)
        root = work / '成片编辑'
        root.mkdir(parents=True, exist_ok=True)
        session_id = secrets.token_urlsafe(24)
        with self.lock:
            self._expire()
            if len(self.sessions) >= 12:
                raise ValueError('Close an open movie before opening another.')
            session = EditSession(source, dict(row), work, ffmpeg, info,
                                  tempfile.TemporaryDirectory(dir=root, prefix='edit-', ignore_cleanup_errors=True))
            self.sessions[session_id] = session
            src = self._register(session, source)['src']
        return {**info, 'id':session_id, 'name':source.path.name, 'src':src}

    def close(self, sid):
        with self.lock:
            session = self.sessions.get(sid)
            if session is not None:
                session.closed = True
                if not session.busy and not session.readers:
                    self.sessions.pop(sid)
                    session.temp.cleanup()

    @contextmanager
    def _operation(self, sid):
        with self.lock:
            self._expire()
            session = self.sessions.get(sid)
            if session is None or session.closed:
                raise KeyError('Editing session expired.')
            if session.busy:
                raise RuntimeError('Another edit is running.')
            session.busy = True
        try:
            session.video.current()
            yield session
        finally:
            with self.lock:
                session.last_used = time.monotonic()
                session.busy = False
                if session.closed:
                    self.close(sid)

    def _register(self, session, media):
        key = secrets.token_urlsafe(24)
        with self.lock:
            session.files[key] = media
        result = {'id':key, 'name':media.path.name}
        if media.kind in ('video', 'image'):
            result['src'] = '/api/editor/media?id=' + key
        return result

    def media(self, key):
        with self.read_media(key) as info:
            return info

    @contextmanager
    def read_media(self, key):
        """Keep scratch files alive until the last preview response closes."""
        with self.lock:
            self._expire()
            for sid, s in self.sessions.items():
                media = s.files.get(key)
                if not s.closed and media and media.kind in ('image', 'video'):
                    info = media.current(), media.kind
                    s.readers += 1
                    s.last_used = time.monotonic()
                    break
            else:
                raise KeyError('Preview unavailable.')
        try:
            yield info
        finally:
            with self.lock:
                s.readers -= 1
                s.last_used = time.monotonic()
                if s.closed:
                    self.close(sid)

    def _image(self, session, stream):
        from PIL import Image, ImageOps

        target = session.scratch / (secrets.token_hex(10) + '.png')
        try:
            with Image.open(stream) as src:
                if src.format not in ('JPEG', 'PNG', 'WEBP', 'BMP') or src.width * src.height > 32_000_000:
                    raise ValueError('Choose a PNG, JPEG, WebP or BMP image up to 32 megapixels.')
                # Keep one full-size decoded image. The source is private to
                # this conversion and even an unrotated input can be 32 MP.
                ImageOps.exif_transpose(src, in_place=True)
                src.thumbnail((4096, 4096))
                if src.mode == 'RGBA':
                    src.save(target, 'PNG')
                else:
                    with src.convert('RGBA') as rgba:
                        rgba.save(target, 'PNG')
        except (OSError, Image.DecompressionBombError) as exc:
            raise ValueError('Unable to read the intro image.') from exc
        return self._register(session, MediaFile.register(target, 'image'))

    def add_image(self, sid, body):
        if not 0 < len(body) <= IMAGE_LIMIT:
            raise ValueError('Image exceeds the 24 MB limit.')
        with self._operation(sid) as s:
            result = self._image(s, io.BytesIO(body))
            result['name'] = ''
            return result

    def add_file(self, sid, kind, path):
        from .. import movie_edit
        with self._operation(sid) as s:
            media = MediaFile.register(path, kind)
            if kind == 'image':
                if media.fingerprint[0] > IMAGE_LIMIT:
                    raise ValueError('Image exceeds the 24 MB limit.')
                with media.path.open('rb') as stream:
                    result = self._image(s, stream)
                result['name'] = media.path.name
                return result
            if kind not in ('audio', 'game') or media.path.suffix.lower() not in AUDIO_TYPES:
                raise ValueError('Choose a local audio file.')
            duration = movie_edit.audio_duration(media.path, s.ffmpeg)
            return {**self._register(s, media), 'duration':duration}

    def detect(self, sid):
        from .. import cut_review
        with self._operation(sid) as s:
            return {'cuts':cut_review.detect(s.video.path, s.work, s.ffmpeg)}

    def has_session(self, sid=None):
        with self.lock:
            self._expire()
            if sid is None:
                return bool(self.sessions)  # A closing render still owns its scratch files.
            return sid in self.sessions and not self.sessions[sid].closed

    def audio_path(self, sid, key) -> Path:
        """The file of a song in an open edit, for the lyrics sheet's recognition."""
        with self.lock:
            self._expire()
            session = self.sessions.get(sid)
            if session is None or session.closed:
                raise ValueError('The edit is closed.')
            session.last_used = time.monotonic()
            return Path(self._asset(session, key, 'audio'))

    @staticmethod
    def _asset(session, key, kind):
        asset = session.files.get(key) if isinstance(key, str) else None
        if not asset or asset.kind != kind:
            raise ValueError('Select the media file again.')
        return asset.current()

    def _sound(self, s, options):
        tracks = options.get('tracks', [])
        if not isinstance(tracks, list) or len(tracks) > 24:
            raise ValueError('A playlist can contain up to 24 tracks.')
        result = []
        for track in tracks:
            if not isinstance(track, dict):
                raise ValueError('Invalid music track.')
            start = number(track.get('at'), 'Song start', 0, 1e7)
            if result and start <= result[-1]['at']:
                raise ValueError('Song start times must be in increasing order.')
            result.append({'path':self._asset(s, track.get('id'), 'audio'), 'at':start,
                           'lyrics':track.get('lyrics', ''),
                           'offset':number(track.get('offset', 0), 'Song offset', 0, 1e7),
                           'volume':number(track.get('volume', .65), 'Music volume', 0, 2)})
        image = self._asset(s, options['image'], 'image') if options.get('image') else None
        game = self._asset(s, options['game_source'], 'game') if options.get('game_source') else None
        return {'image':image, 'intro_seconds':number(options.get('intro_seconds', 3), 'Intro duration', .1, 60) if image else 0,
                'tracks':result, 'game_volume':number(options.get('game_volume', 1), 'Game volume', 0, 2),
                'game_source':game}

    def _remember_preview(self, s, path):
        result = self._register(s, MediaFile.register(path, 'video'))
        with self.lock:
            s.previews.append(result['id'])
            while len(s.previews) > 3:
                old = s.files.pop(s.previews.pop(0))
                try:
                    old.path.unlink(missing_ok=True)
                    video_index.sidecar(old.path).unlink(missing_ok=True)
                except OSError:
                    pass  # A player can still have the older preview open on Windows.
        return result

    @staticmethod
    def _cut_movie(s, source, changes):
        from .. import cut_review
        if not changes:
            return source
        if source == s.cut_source and changes == s.cut_options and s.cut_movie and s.cut_movie.is_file():
            return s.cut_movie
        new_movie = s.scratch / (secrets.token_hex(10) + '.mp4')
        cut_review.render(source, new_movie, s.work, s.ffmpeg, changes)
        old = s.cut_movie
        s.cut_options, s.cut_movie, s.cut_source = changes, new_movie, source
        if old is not None:
            old.unlink(missing_ok=True)
            video_index.sidecar(old).unlink(missing_ok=True)
        return new_movie

    @staticmethod
    def _source_for_mix(s, changes, sound):
        """An external clean track uses the original gameplay clock, so trim it with the picture."""
        from .. import movie_edit
        replacement = sound['game_source']
        if not changes or not replacement:
            return s.video.path
        identity = (replacement, MediaFile.register(replacement, 'game').fingerprint)
        if s.external_audio != identity or not s.prepared_movie or not s.prepared_movie.is_file():
            prepared = s.scratch / (secrets.token_hex(10) + '.mp4')
            movie_edit.attach_game_source(s.video.path, replacement, prepared, s.ffmpeg)
            index = video_index.read_data(s.video.path, s.work)
            if not video_index.write(prepared, index.get('events', []), cuts=index.get('cuts')):
                raise OSError('Could not save edit points for the replacement game audio.')
            if s.prepared_movie:
                s.prepared_movie.unlink(missing_ok=True)
                video_index.sidecar(s.prepared_movie).unlink(missing_ok=True)
            s.prepared_movie, s.external_audio = prepared, identity
        sound.update(game_source=None, prefer_game_stem=True)
        return s.prepared_movie

    def _sound_preview(self, s, target, changes, sound, at):
        from .. import cut_review, movie_edit
        source = self._source_for_mix(s, changes, sound)
        if not changes:
            movie_edit.render(source, target, s.scratch, s.ffmpeg, **sound, preview_at=at)
            return
        fps = s.info['fps']
        frames = cut_review.edited_frames(source, s.work, s.ffmpeg, changes)
        intro = movie_edit.intro_length(sound['intro_seconds'], fps)
        first = max(0, math.floor((at - 2 - intro) * fps))
        last = min(frames, math.ceil((at + 2 - intro) * fps))
        params = {**sound, 'preview_at':at, 'source_duration':frames / fps}
        if last <= first:  # The preview is entirely on the intro card.
            movie_edit.render(source, target, s.scratch, s.ffmpeg, **params)
            return
        with tempfile.TemporaryDirectory(dir=s.scratch) as folder:
            excerpt = Path(folder) / 'gameplay.mp4'
            cut_review.render(source, excerpt, s.work, s.ffmpeg, changes, output_range=(first/fps, last/fps))
            movie_edit.render(excerpt, target, s.scratch, s.ffmpeg, **params, source_start=first/fps)

    def render(self, sid, action, options, catalog_root, lang):
        from .. import cut_review, movie_edit
        if not isinstance(options, dict) or action not in ('cut-preview', 'sound-preview', 'export'):
            raise ValueError('Invalid movie edit.')
        with self._operation(sid) as s:
            changes = options.get('adjustments', [])
            if not isinstance(changes, list) or len(changes) > 10000:
                raise ValueError('Invalid edit points.')
            if action != 'export':
                at = number(options.get('at'), 'Preview time', 0, 1e7)
                preview = s.scratch / (secrets.token_hex(10) + '.mp4')
                if action == 'cut-preview':
                    cut_review.render(s.video.path, preview, s.work, s.ffmpeg, changes, preview_at=at)
                else:
                    self._sound_preview(s, preview, changes, self._sound(s, options), at)
                    self._sound(s, options)
                s.video.current()
                return self._remember_preview(s, preview)
            sound = self._sound(s, options)
            mix = bool(sound['image'] or sound['tracks'] or sound['game_source'] or sound['game_volume'] != 1)
            if not mix and not changes:
                raise ValueError('Choose an edit before exporting.')
            with tempfile.TemporaryDirectory(dir=s.video.path.parent, prefix='.povforge-edit-') as staging:
                staged = Path(staging) / 'edited.mp4'
                if mix:
                    source = self._cut_movie(s, self._source_for_mix(s, changes, sound), changes)
                    movie_edit.render(source, staged, s.scratch, s.ffmpeg, **sound)
                    shift = movie_edit.intro_length(sound['intro_seconds'], s.info['fps'])
                    rows = [{**row, 'at':row['at'] + shift} for row in video_index.read(source, s.work)]
                    cuts = cut_review.shifted_cuts(source, s.work, shift, s.ffmpeg)
                    if not video_index.write(staged, rows, cuts=cuts):
                        raise OSError('Could not save the edited movie index.')
                else:
                    cut_review.render(s.video.path, staged, s.work, s.ffmpeg, changes)
                # The user may edit or replace a file in another program during encoding.
                s.video.current()
                if mix:
                    self._sound(s, options)
                # The file key survives same-volume rename/link. Store the navigation
                # before making the new movie visible, so a failed index save is retryable.
                if not video_index.relocate(staged, staged, s.work):
                    raise OSError('Could not store the edited movie index in the work folder.')
                label = '（剪辑版）' if lang == 'zh' else ' (edited)'
                stem = safe_filename(s.video.path.stem + label)
                while True:
                    dest = free_name(s.video.path.parent, stem)
                    try:
                        publish_new(staged, dest)
                        break
                    except FileExistsError:
                        continue
            result = {'path':str(dest), 'name':dest.stem}
            try:
                recordings.remember_edit(catalog_root, dest, s.row, s.work)
            except OSError:
                result['catalog_saved'] = False
            return result
