"""Add a still intro and a timed soundtrack to a finished, local movie."""
from __future__ import annotations

import json
import math
import os
import subprocess
import tempfile
import warnings
from contextlib import contextmanager
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from PIL import Image, ImageOps

from . import lyrics
from .compose import AUDIO_RATE, ComposeSettings, encode_args
from .media import LOCAL_INPUT, bounded_size, ffprobe_for


GAME_AUDIO_HANDLER = 'PovForge Original Game Audio'


def _number(value, name: str, *, maximum=math.inf) -> float:
    if isinstance(value, bool):
        raise ValueError(f'Invalid {name}.')
    try:
        number = float(value)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError(f'Invalid {name}.') from exc
    if not math.isfinite(number) or not 0 <= number <= maximum:
        raise ValueError(f'Invalid {name}.')
    return number


def intro_length(seconds: float, fps: float) -> float:
    """Actual encoded duration of a still, rounded to a complete frame."""
    seconds = _number(seconds, 'intro duration')
    rate = min(240.0, _number(fps, 'frame rate'))
    if not rate:
        raise ValueError('Invalid frame rate.')
    return max(1, math.floor(seconds * rate + .5)) / rate if seconds else 0.0


def _streams(path: Path, ffmpeg: str) -> tuple[list[dict], dict]:
    if not path.is_file():
        raise ValueError(f'Media file is missing: {path.name}')
    cmd = [ffprobe_for(ffmpeg), '-v', 'error', *LOCAL_INPUT, '-show_entries',
           'format=duration:stream=index,codec_type,codec_name,width,height,duration,avg_frame_rate,'
           'r_frame_rate,sample_aspect_ratio:stream_disposition=attached_pic,default:stream_tags=handler_name:stream_side_data=rotation',
           '-of', 'json', str(path.resolve())]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode:
        raise ValueError(f'Cannot read local media: {path.name}')
    data = json.loads(r.stdout)
    return data.get('streams', []), data.get('format', {})


def _duration(stream: dict, container: dict) -> float:
    for value in (stream.get('duration'), container.get('duration')):
        try:
            seconds = _number(value, 'media duration')
        except ValueError:
            continue
        if seconds > 0:
            return seconds
    raise ValueError('Could not determine media duration.')


def _audio_streams(streams: list[dict]) -> tuple[dict | None, dict | None]:
    audio = [s for s in streams if s.get('codec_type') == 'audio']
    default = next((s for s in audio if s.get('disposition', {}).get('default')), audio[0] if audio else None)
    stem = next((s for s in audio if s.get('tags', {}).get('handler_name') == GAME_AUDIO_HANDLER), None)
    return default, stem


def _audio_source(path: Path, ffmpeg: str, *, prefer_stem: bool) -> tuple[int, float]:
    streams, container = _streams(path, ffmpeg)
    primary, stem = _audio_streams(streams)
    audio = (stem or primary) if prefer_stem else primary
    if not audio:
        raise ValueError(f'No audio track in {Path(path).name}.')
    return audio['index'], _duration(audio, container)


def audio_duration(path: Path, ffmpeg: str) -> float:
    return _audio_source(Path(path), ffmpeg, prefer_stem=False)[1]


def has_game_stem(path: Path, ffmpeg: str) -> bool:
    streams, _ = _streams(Path(path), ffmpeg)
    return _audio_streams(streams)[1] is not None


def _ratio(value: str, default: Fraction) -> Fraction:
    try:
        rate = Fraction(value.replace(':', '/'))
        if rate > 0:
            return rate
    except (AttributeError, ValueError, ZeroDivisionError):
        pass
    return default


@dataclass
class _Movie:
    path: Path
    duration: float
    rate: Fraction
    size: tuple[int, int]
    video: int
    audio: int | None
    stem: int | None
    video_codec: str
    audio_codec: str

    @classmethod
    def open(cls, path: Path, ffmpeg: str):
        streams, container = _streams(path, ffmpeg)
        video = next((s for s in streams if s.get('codec_type') == 'video'
                      and not s.get('disposition', {}).get('attached_pic')), None)
        if video is None:
            raise ValueError(f'No movie picture in {path.name}.')
        primary, stem = _audio_streams(streams)
        rate = _ratio(video.get('avg_frame_rate'), _ratio(video.get('r_frame_rate'), Fraction(30)))
        sar = _ratio(video.get('sample_aspect_ratio'), Fraction(1))
        width, height = round(video['width'] * sar), video['height']
        if any(abs(s.get('rotation', 0)) % 180 == 90 for s in video.get('side_data_list', [])):
            width, height = height, width
        return cls(path, _duration(video, container), min(rate, Fraction(240)), bounded_size(width, height),
                   video['index'], primary['index'] if primary else None, stem['index'] if stem else None,
                   video.get('codec_name', ''), primary.get('codec_name', '') if primary else '')


@dataclass
class _Song:
    path: Path
    start: float
    offset: float
    volume: float
    length: float
    stream: int
    lyrics: str = ''


def _playlist(tracks, length: float, ffmpeg: str) -> list[_Song]:
    if not isinstance(tracks, (list, tuple)) or len(tracks) > 32:
        raise ValueError('Choose up to 32 music tracks.')
    songs = []
    for item in tracks:
        if not isinstance(item, dict) or not isinstance(item.get('path'), (str, Path)):
            raise ValueError('Select a local music file for each track.')
        path = Path(item['path']).resolve()
        at = _number(item.get('at', 0), 'music start time')
        offset = _number(item.get('offset', 0), 'music source offset')
        volume = _number(item.get('volume', 1), 'music volume', maximum=2)
        if at >= length or (songs and at <= songs[-1].start):
            raise ValueError('Track starts must increase and fall inside the movie.')
        stream, duration = _audio_source(path, ffmpeg, prefer_stem=False)
        available = duration - offset
        if available <= 0:
            raise ValueError(f'The source offset is past the end of {path.name}.')
        songs.append(_Song(path, at, offset, volume, available, stream, item.get('lyrics', '')))
    return songs


def _fit_image(source: Path, target: Path, size: tuple[int, int]) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter('error', Image.DecompressionBombWarning)
        with Image.open(source, formats=['PNG', 'JPEG', 'WEBP', 'BMP', 'TIFF', 'GIF']) as original:
            scaled = ImageOps.contain(ImageOps.exif_transpose(original).convert('RGBA'), size,
                                      Image.Resampling.LANCZOS)
            frame = Image.new('RGB', size, 'black')
            frame.paste(scaled, ((size[0] - scaled.width) // 2, (size[1] - scaled.height) // 2), scaled)
            frame.save(target)


def _time(seconds: float) -> str:
    return f'{seconds:.9f}'


@contextmanager
def _fresh_output(out: Path):
    if out.exists() or out.is_symlink():
        raise FileExistsError(f'The destination already exists: {out.name}')
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as stage:
        result = Path(stage) / 'movie.mp4'
        yield result
        # Keep an existing export safe even if another worker published it while encoding.
        if os.name == 'nt':
            result.rename(out)
        else:
            os.link(result, out)


def _run(command: list[str]) -> None:
    result = subprocess.run(command, capture_output=True, text=True, encoding='utf-8', errors='replace')
    if result.returncode:
        raise RuntimeError('FFmpeg could not render the movie: ' + '\n'.join(result.stderr.splitlines()[-5:]))


def attach_game_source(video: Path, replacement: Path, out: Path, ffmpeg: str) -> None:
    """Attach clean sound on the original clock so picture cuts can be applied to both tracks."""
    with _fresh_output(Path(out)) as result:
        movie = _Movie.open(Path(video).resolve(), ffmpeg)
        source = Path(replacement).resolve()
        stream, _ = _audio_source(source, ffmpeg, prefer_stem=True)
        duration = _time(movie.duration)
        cmd = [ffmpeg, '-nostdin', '-v', 'error', '-y', *LOCAL_INPUT, '-i', str(movie.path),
               *LOCAL_INPUT, '-t', duration, '-i', str(source)]
        filters = [f'[1:{stream}]aresample={AUDIO_RATE}:first_pts=0,aformat=channel_layouts=stereo,'
                   f'apad,atrim=duration={duration},asetpts=PTS-STARTPTS[sourceaudio]']
        default = f'0:{movie.audio}'
        if movie.audio is None:
            filters.append(f'anullsrc=r={AUDIO_RATE}:cl=stereo,atrim=duration={duration}[silent]')
            default = '[silent]'
        cmd.extend(['-filter_complex', ';'.join(filters), '-map', f'0:{movie.video}', '-map', default,
                    '-map', '[sourceaudio]'])
        if movie.video_codec in ('h264', 'hevc', 'av1', 'mpeg4', 'vp9'):
            cmd.extend(['-c:v', 'copy'])
        else:
            width, height = movie.size
            cmd.extend(['-c:v', 'libx264', '-crf', '18', '-preset', 'veryfast', '-pix_fmt', 'yuv420p',
                        '-vf', f'scale={width}:{height},setsar=1'])
        cmd.extend(['-c:a', 'aac', '-b:a', '192k'])
        if movie.audio_codec in ('aac', 'alac', 'mp3', 'ac3', 'eac3'):
            cmd.extend(['-c:a:0', 'copy'])
        _run([*cmd, '-map_metadata', '-1', '-map_chapters', '-1', '-disposition:a:0', 'default',
              '-disposition:a:1', '0', '-metadata:s:a:1', f'handler_name={GAME_AUDIO_HANDLER}',
              '-movflags', '+faststart', str(result)])


def _encode(movie: _Movie, image: Path | None, intro: float, songs: list[_Song], gain: float,
            start: float, end: float, preview: bool, scratch: Path, output: Path, ffmpeg: str,
            replacement: tuple[Path, int, float] | None, prefer_game_stem: bool, source_start: float,
            portrait: dict | None = None) -> None:
    duration = end - start
    command = [ffmpeg, '-nostdin', '-v', 'error', '-y']
    filters, pictures, sounds = [], [], ['[silence]']
    inputs = 0

    def add_media(path: Path, offset: float, seconds: float) -> int:
        nonlocal inputs
        ix = inputs
        inputs += 1
        command.extend([*LOCAL_INPUT, '-ss', _time(offset), '-t', _time(seconds), '-i', str(path)])
        return ix

    def timed_sound(label: str, seconds: float, delay: float, level: float) -> str:
        return (f'{label}aresample={AUDIO_RATE}:first_pts=0,aformat=sample_fmts=fltp:channel_layouts=stereo,'
                f'atrim=duration={_time(seconds)},asetpts=PTS-STARTPTS,volume={level},adelay={round(delay*AUDIO_RATE)}S:all=1')

    def add_sound(label: str, seconds: float, delay: float, level: float) -> None:
        out = f'[sound{len(sounds)}]'
        filters.append(timed_sound(label, seconds, delay, level) + out)
        sounds.append(out)

    lines = []
    for i, song in enumerate(songs):
        until = songs[i + 1].start if i + 1 < len(songs) else end
        a, b = max(start, song.start), min(end, until, song.start + song.length)
        if b > a and song.volume and song.lyrics:
            lines.extend(lyrics.timeline(song.lyrics, start=song.start - start, end=b - start, offset=song.offset))
    # A vertical frame draws the lyrics below the picture instead of over it.
    subtitle = '' if portrait is not None else lyrics.ass_filter(lines, scratch, movie.size)
    copy = movie.video_codec == 'h264' and not image and not preview and not subtitle and portrait is None
    card = min(end, intro) - start
    if card > 0 and image is not None:
        fitted = scratch / 'intro.png'
        _fit_image(image, fitted, movie.size)
        command.extend(['-protocol_whitelist', 'file', '-loop', '1', '-framerate', str(movie.rate),
                        '-t', _time(card), '-i', str(fitted)])
        filters.append('[0:v]format=yuv420p,setsar=1,setpts=PTS-STARTPTS[card]')
        pictures.append('[card]')
        inputs += 1

    keep_stem = not preview and bool(songs or gain != 1 or replacement or movie.stem is not None)
    stem_filter = ''
    game_start = max(intro, start)
    if end > game_start:
        length = end - game_start
        seek = game_start - intro - source_start
        tolerance = 1 / float(movie.rate) + .001
        if seek < -tolerance or seek + length > movie.duration + tolerance:
            raise ValueError('The gameplay file does not cover the requested time range.')
        game = add_media(movie.path, max(0, seek), length)
        game_video = f'{game}:{movie.video}'
        if not copy:
            width, height = movie.size
            filters.append(f'[{game_video}]fps={movie.rate},scale={width}:{height},setsar=1,'
                           f'format=yuv420p,setpts=PTS-STARTPTS[gamevideo]')
            pictures.append('[gamevideo]')
        mixed_input = f'[{game}:{movie.audio}]' if movie.audio is not None else None
        stem_input = f'[{game}:{movie.stem}]' if movie.stem is not None else mixed_input
        audio_length = length
        if replacement:
            path, audio_stream, sound_duration = replacement
            offset = game_start - intro
            audio_length = min(length, sound_duration - offset)
            if audio_length > 0:
                source = add_media(path, offset, audio_length)
                stem_input = f'[{source}:{audio_stream}]'
            else:
                stem_input = None
        if songs or replacement or prefer_game_stem:
            mixed_input = stem_input
        if mixed_input is not None and gain:
            add_sound(mixed_input, audio_length, game_start - start, gain)
        if keep_stem and stem_input is not None:
            stem_filter = timed_sound(stem_input, audio_length, game_start - start, 1)

    for i, song in enumerate(songs):
        until = songs[i + 1].start if i + 1 < len(songs) else end
        a, b = max(start, song.start), min(end, until, song.start + song.length)
        if b > a and song.volume:
            source = add_media(song.path, song.offset + a - song.start, b - a)
            add_sound(f'[{source}:{song.stream}]', b - a, a - start, song.volume)

    silence = f'anullsrc=r={AUDIO_RATE}:cl=stereo,atrim=duration={_time(duration)}'
    filters.append(silence + '[silence]')
    if keep_stem:
        source_bus = stem_filter + f',apad,atrim=duration={_time(duration)}' if stem_filter else silence
        filters.append(source_bus + '[sourceaudio]')
    audio = sounds[0]
    if len(sounds) > 1:
        filters.append(''.join(sounds) + f'amix=inputs={len(sounds)}:duration=first:normalize=0[audio]')
        audio = '[audio]'
    if len(pictures) > 1:
        filters.append(''.join(pictures) + 'concat=n=2:v=1:a=0[picture]')
        pictures = ['[picture]']
    picture = game_video if copy else pictures[0]
    if subtitle:
        filters.append(picture + subtitle + '[captioned]')
        picture = '[captioned]'
    if portrait is not None:
        from . import vertical
        layout = portrait.get('layout', 'full')
        radar = vertical.radar_of(movie.path, ffmpeg, movie.size, movie.duration) if layout == 'zoom' else None
        text = vertical.subtitles(scratch, movie.size, duration, title=portrait.get('title', ''),
                                  sub=portrait.get('sub', ''), lines=lines, layout=layout)
        filters.append(vertical.graph(movie.size, subtitle=text, inp=picture, out='[vertical]',
                                      layout=layout, radar=radar))
        picture = '[vertical]'
    command.extend(['-filter_complex', ';'.join(filters), '-map', picture, '-map', audio])
    if keep_stem:
        command.extend(['-map', '[sourceaudio]'])
    if copy:
        command.extend(['-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k'])
    else:
        command.extend(encode_args(ComposeSettings()))
    command.extend(['-map_metadata', '-1', '-map_chapters', '-1', '-disposition:a:0', 'default'])
    if keep_stem:
        command.extend(['-metadata:s:a:1', f'handler_name={GAME_AUDIO_HANDLER}', '-disposition:a:1', '0'])
    command.extend(['-t', _time(duration), '-movflags', '+faststart', str(output)])
    _run(command)


def render(video: Path, out: Path, work: Path, ffmpeg: str, *, image: Path | None = None,
           intro_seconds: float = 0, tracks=(), game_volume: float = 1, preview_at: float | None = None,
           game_source: Path | None = None, prefer_game_stem: bool = False,
           source_start: float = 0, source_duration: float | None = None, portrait: dict | None = None) -> None:
    """Write a fresh MP4. Songs and previews use the final clock (including the intro).

    ``portrait`` makes a vertical 9:16 video with that ``title`` and ``sub`` (vertical.py).
    A preview can take an already-cut excerpt of the gameplay. ``source_start`` locates
    that file within the edited gameplay, and ``source_duration`` is its full film length
    before adding the picture. A new game audio file is anchored to gameplay time zero.
    """
    video, out, work = Path(video).resolve(), Path(out), Path(work)
    if out.exists() or out.is_symlink():
        raise FileExistsError(f'The destination already exists: {out.name}')
    movie = _Movie.open(video, ffmpeg)
    intro = intro_length(intro_seconds, float(movie.rate))
    if image is not None:
        image = Path(image).resolve()
        if not intro or not image.is_file():
            raise ValueError('Choose an intro picture and a positive duration.')
    elif intro:
        raise ValueError('Choose a picture for the intro.')
    source_start = _number(source_start, 'gameplay slice start')
    game_duration = movie.duration if source_duration is None else _number(source_duration, 'gameplay duration')
    if game_duration <= 0:
        raise ValueError('Invalid gameplay duration.')
    total = game_duration + intro
    songs = _playlist(tracks, total, ffmpeg)
    gain = _number(game_volume, 'game volume', maximum=2)
    replacement = None
    if game_source is not None:
        sound = Path(game_source).resolve()
        replacement = (sound, *_audio_source(sound, ffmpeg, prefer_stem=True))
    start, end = 0.0, total
    if preview_at is not None:
        at = _number(preview_at, 'preview time', maximum=total)
        start, end = max(0.0, at - 2), min(total, at + 2)
    work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work) as scratch, _fresh_output(out) as result:
        _encode(movie, image, intro, songs, gain, start, end, preview_at is not None, Path(scratch), result, ffmpeg,
                replacement, prefer_game_stem, source_start, portrait)
