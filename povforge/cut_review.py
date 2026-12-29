"""Review and revise shot boundaries on the finished video's clock."""
from __future__ import annotations

import bisect
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from fractions import Fraction
from itertools import accumulate
from pathlib import Path

from . import video_index
from .compose import AUDIO_RATE, concat_line
from .fsutil import publish_new
from .media import LOCAL_INPUT, ffprobe_for, probe


def _number(value):
    return type(value) in (int, float) and -1e10 <= value <= 1e10


def joins(durations, markers=(), crossings=()):
    """The visual midpoint of each transition, using the lengths the encoder actually emitted."""
    cuts = []
    end = 0.0
    for i, duration in enumerate(durations):
        overlap = crossings[i - 1] if i and crossings else 0.0
        end -= overlap
        if i:
            cut = {'at': end + overlap / 2, 'kind': 'transition' if overlap else 'cut'}
            if i < len(markers):
                for event in markers[i]:
                    if event.get('kind') in ('round', 'replay') and event.get('at') == 0:
                        cut.update({k: event[k] for k in ('round', 'map', 'player') if k in event})
                        if event['kind'] == 'replay' and not overlap:
                            cut['kind'] = 'replay'
                        break
            cuts.append(cut)
        end += duration
    return cuts


def _source_info(clip, root, ffmpeg):
    path = Path(clip).resolve()
    if path.suffix.lower() not in ('.mp4', '.mkv', '.mov') or not path.is_relative_to(root):
        return None
    try:
        info = probe(path, ffmpeg, local_only=True)
        key = video_index.file_key(path, path.stat())
    except (OSError, ValueError, IndexError, KeyError, subprocess.SubprocessError):
        return None
    duration = info.frames / info.fps if info.frames and info.fps else info.duration
    return {'file': path.relative_to(root).as_posix(), 'key': key, 'limit': duration}


def reel_cuts(order, durations, markers, work, ffmpeg, *, counters=None, counter_positions=None,
              fade=False, source_events=None):
    """Save original edit handles only for raw pictures compatible with the outgoing shot."""
    cuts = joins(durations, markers)
    if not cuts:
        return cuts
    root = Path(work).resolve()
    starts = {}
    for clip, start, _, _ in order:
        starts.setdefault(clip, []).append(start)
    for times in starts.values():
        times.sort()
    sources = {}
    event_times = source_events if source_events is not None else getattr(order, 'source_events', {})
    for i, (cut, (clip, start, stop, _)) in enumerate(zip(cuts, order)):
        if clip not in sources:
            sources[clip] = _source_info(clip, root, ffmpeg)
        if not sources[clip]:
            continue
        tail = sources[clip].copy()
        times = starts[clip]
        next_i = bisect.bisect_left(times, stop - 1e-8)
        if next_i < len(times):
            tail['limit'] = min(tail['limit'], times[next_i])
        times = event_times.get(str(clip), [])
        next_i = bisect.bisect_left(times, stop - 1e-8)
        if next_i < len(times):
            # Extending into another frag/death would also require its markers and K overlay.
            tail['limit'] = min(tail['limit'], times[next_i])
        if tail['limit'] <= stop:
            continue
        tail['end'] = stop
        if fade:
            from .extras import FADE
            tail['fade'] = min(FADE, (stop - start) / 4)
        if counters is not None:
            tail['counter'] = counters[i]
            if counters[i] and counter_positions is not None and counter_positions[i] is not None:
                tail['counter_position'] = counter_positions[i]
        cut['tail'] = tail
    return cuts


def _tail(row, work, identities):
    tail = row.get('tail')
    if not isinstance(tail, dict):
        return None
    name, end, limit = tail.get('file'), tail.get('end'), tail.get('limit')
    if not isinstance(name, str) or not _number(end) or not _number(limit) or not 0 <= end <= limit:
        return None
    root = Path(work).resolve()
    try:
        relative = Path(name)
        if relative.anchor or '..' in relative.parts or relative.suffix.lower() not in ('.mp4', '.mkv', '.mov'):
            return None
        path = (root / relative).resolve()
        if not path.is_relative_to(root):
            return None
        if path not in identities:
            identities[path] = video_index.file_key(path, path.stat())
        if identities[path] != tail.get('key'):
            return None
    except (OSError, ValueError, RuntimeError):
        return None
    return path


def _clock(video, ffmpeg):
    info = probe(video, ffmpeg, local_only=True)
    fps = info.fps
    if not _number(fps) or not 0 < fps <= 1000 or not info.frames:
        raise ValueError('无法读取视频帧率或时长。 Could not read the movie frame rate or duration.')
    return info


def _points(data, info):
    rows = data.get('cuts')
    source = 'recorded'
    if not isinstance(rows, list):
        rows = [e for e in video_index.clean(data.get('events')) if e['kind'] in ('round', 'replay')]
        source = 'events'
    cuts = {}
    for row in rows[:10000]:
        if not isinstance(row, dict) or not _number(row.get('at')):
            continue
        frame = round(row['at'] * info.fps)
        if not 0 < frame < info.frames:
            continue
        kind = row.get('kind')
        cut = {'at': frame / info.fps, 'kind': kind if kind in
               ('cut', 'round', 'replay', 'transition', 'intro', 'manual', 'scene') else 'cut'}
        if type(row.get('round')) is int:
            cut['round'] = row['round']
        for k in ('map', 'player'):
            if isinstance(row.get(k), str):
                cut[k] = row[k][:256]
        if isinstance(row.get('tail'), dict):
            tail = row['tail'].copy()
            position = tail.pop('counter_position', None)
            if (isinstance(position, (list, tuple)) and len(position) == 3
                    and all(_number(n) for n in position)
                    and 0 <= position[0] < info.width and 0 <= position[1] < info.height
                    and 0 < position[2] <= info.height):
                tail['counter_position'] = tuple(position)
            cut['tail'] = tail
        cuts[frame] = cut
    return cuts, source if cuts or source == 'recorded' else 'manual'


def _public(cuts, info, work):
    result, identities = [], {}
    before = 0
    for frame, row in sorted(cuts.items()):
        cut = {k: v for k, v in row.items() if k != 'tail'}
        room = 0
        if _tail(row, work, identities):
            room = math.floor((row['tail']['limit'] - row['tail']['end']) * info.fps + 1e-6)
        cut.update(min_delta=-(frame - before - 1) / info.fps, max_delta=room / info.fps)
        result.append(cut)
        before = frame
    return result


def describe(video: Path, work: Path, ffmpeg: str):
    info = _clock(video, ffmpeg)
    cuts, source = _points(video_index.read_data(video, work), info)
    return {'duration': info.frames / info.fps, 'fps': info.fps, 'cuts': _public(cuts, info, work), 'source': source}


def shifted_cuts(video, work, seconds, ffmpeg):
    """After remixing, keep the visual cuts and move them onto the new movie's clock."""
    if not _number(seconds) or seconds < 0:
        raise ValueError('Invalid intro duration.')
    info = _clock(video, ffmpeg)
    cuts, _ = _points(video_index.read_data(video, work), info)
    result = [{'at': seconds, 'kind': 'intro'}] if seconds > 0 else []
    for frame, row in sorted(cuts.items()):
        result.append({**{k: v for k, v in row.items() if k != 'tail'}, 'at': seconds + frame / info.fps})
    return result


def detect(video, work, ffmpeg):
    """Opt-in suggestions for unindexed movies. A visual change can also be an in-game flash."""
    info = _clock(video, ffmpeg)
    scan = subprocess.run([ffmpeg, '-nostdin', '-hide_banner', '-loglevel', 'info', *LOCAL_INPUT, '-i', str(video),
                           '-map', '0:V:0', '-an', '-filter_threads', '1',
                           '-vf', r"scale=176:-2,select=gt(scene\,0.30),showinfo",
                           '-fps_mode', 'vfr', '-frames:v', '2000', '-f', 'null', '-'],
                          stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True,
                          text=True, encoding='utf-8', errors='replace')
    cuts = {}
    for stamp in re.findall(r'showinfo[^\n]*?\bpts_time:([\d.eE+\-]+)', scan.stderr):
        frame = round(float(stamp) * info.fps)
        if 0 < frame < info.frames:
            cuts[frame] = {'at': frame / info.fps, 'kind': 'scene'}
    return _public(cuts, info, work)


@dataclass
class Span:
    path: Path
    start: float
    frames: int
    # When an outgoing plain shot is extended, restore its last faded frames from the source.
    fade_end: float = 0
    counter: int = 0
    counter_position: tuple[float, float, float] | None = None


class _EditClock:
    """Map old frame positions after all edits; points inside a discarded tail disappear."""

    def __init__(self, deltas):
        self.edges = sorted(deltas)
        self.changes = [deltas[e] for e in self.edges]
        self.offsets = list(accumulate(self.changes, initial=0))

    def map(self, frame):
        return frame + self.offsets[bisect.bisect_right(self.edges, frame)]

    def trimming_edge(self, frame):
        i = bisect.bisect_right(self.edges, frame)
        if i < len(self.edges) and self.edges[i] + self.changes[i] <= frame < self.edges[i]:
            return self.edges[i]
        return None


def _edits(cuts, info, work, adjustments):
    if not isinstance(adjustments, list) or len(adjustments) > 10000:
        raise ValueError('无效的切点列表。 Invalid cut list.')
    deltas = {}
    for item in adjustments:
        if not isinstance(item, dict) or not _number(item.get('at')) or not _number(item.get('delta')):
            raise ValueError('切点与调整量必须是有限秒数。 Invalid cut or duration.')
        frame = round(item['at'] * info.fps)
        if not 0 < frame < info.frames or frame in deltas:
            raise ValueError('切点必须在影片内且互不重复。 Invalid or duplicate cut.')
        cuts.setdefault(frame, {'at': frame / info.fps, 'kind': 'manual'})
        deltas[frame] = round(item['delta'] * info.fps)
    limits = _public(cuts, info, work)
    for frame, rule in zip(sorted(cuts), limits):
        delta = deltas.get(frame, 0)
        if not round(rule['min_delta'] * info.fps) <= delta <= round(rule['max_delta'] * info.fps):
            raise ValueError('调整超出可用画面范围。 Adjustment exceeds the available footage.')
    return deltas


def _layout(video, work, info, cuts, deltas, ffmpeg):
    spans, identities = [], {}
    source_durations = {}
    pos, previous_edge = 0, 0
    for edge, row in sorted(cuts.items()):
        delta = deltas.get(edge, 0)
        if delta < 0:
            spans.append(Span(video, pos / info.fps, edge + delta - pos))
            pos = edge
        elif delta > 0:
            path = _tail(row, work, identities)
            if path is None:
                raise ValueError('原录像已更改或移走。 The source recording is unavailable.')
            tail = row['tail']
            if path not in source_durations:
                raw = _clock(path, ffmpeg)
                source_durations[path] = raw.frames / raw.fps
            if tail['end'] + delta / info.fps > source_durations[path] + 1e-7:
                raise ValueError('原录像没有足够的后续画面。 The source recording ends before that cut.')
            fade = tail.get('fade', 0)
            faded = min(edge - max(pos, previous_edge), round(fade * info.fps)) if _number(fade) and 0 < fade <= .5 else 0
            if edge - faded > pos:
                spans.append(Span(video, pos / info.fps, edge - faded - pos))
            counter = tail.get('counter')
            spans.append(Span(path, max(0.0, tail['end'] - faded / info.fps), faded + delta,
                              faded / info.fps, counter if type(counter) is int and 0 <= counter <= 10000 else 0,
                              tail.get('counter_position')))
            pos = edge
        previous_edge = edge
    if pos < info.frames:
        spans.append(Span(video, pos / info.fps, info.frames - pos))
    return [s for s in spans if s.frames > 0]


def _window(spans, start, end):
    kept = []
    cursor = 0
    for span in spans:
        left, right = max(0, start - cursor), min(span.frames, end - cursor)
        if left < right:
            kept.append((span, left, right))
        cursor += span.frames
    return kept


def _tracks(path, ffmpeg):
    result = subprocess.run([ffprobe_for(ffmpeg), '-v', 'error', *LOCAL_INPUT, '-select_streams', 'a',
                             '-show_entries', 'stream=index:stream_tags=title,handler_name,language:stream_disposition=default',
                             '-of', 'json', str(path)], capture_output=True, check=True)
    return [{**r.get('tags', {}), 'default': bool(r.get('disposition', {}).get('default'))}
            for r in json.loads(result.stdout)['streams']]


def _audio_map(tracks, source_tracks, raw):
    """A verified game capture's primary stream is also its clean game stem."""
    stem_names = {'povforge original game audio', 'povforge game audio'}
    mapping = []
    for i, track in enumerate(tracks):
        if raw and track.get('handler_name', '').casefold() in stem_names:
            index = next((j for j, t in enumerate(source_tracks)
                          if t.get('handler_name', '').casefold() in stem_names), 0 if source_tracks else None)
        else:
            index = i if i < len(source_tracks) else None
        mapping.append(index)
    return mapping


def _encode_piece(span, left, right, out, info, mapping, ffmpeg, sample_count):
    from .effects import _counter_filters
    frames, fps = right - left, info.fps
    rate = Fraction(fps).limit_denominator(1001)
    # Keep portrait and wide source geometry; chroma-subsampled H.264 requires even dimensions.
    w, h = info.width + info.width % 2, info.height + info.height % 2
    cmd = [ffmpeg, '-nostdin', '-y', '-v', 'error', *LOCAL_INPUT, '-ss', f'{span.start + left / fps:.9f}',
           '-t', f'{(frames + 2) / fps:.9f}', '-i', str(span.path)]
    if None in mapping:
        cmd += ['-f', 'lavfi', '-i', f'anullsrc=r={AUDIO_RATE}:cl=stereo']
    video = [f'scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2',
             f'pad={w}:{h}:(ow-iw)/2:(oh-ih)/2', 'setsar=1', f'fps={rate}',
             'tpad=stop_mode=clone:stop=1', f'trim=end_frame={frames}', 'setpts=PTS-STARTPTS']
    if span.counter:
        video.extend(_counter_filters(span.counter, [], fps, h, span.counter_position))
    if span.fade_end:
        # Preview may start inside the fade. Offset the PTS so fade has the same clock as the export.
        video += [f'setpts=PTS+{left / fps:.9f}/TB',
                  f'fade=t=out:st={(span.frames / fps - span.fade_end):.9f}:d={span.fade_end:.9f}',
                  'setpts=PTS-STARTPTS']
    cmd += ['-map', '0:V:0', '-vf', ','.join(video), '-c:v', 'libx264', '-preset', 'veryfast',
            '-crf', '18', '-pix_fmt', 'yuv420p']
    for index in mapping:
        cmd += ['-map', f'0:a:{index}' if index is not None else '1:a:0']
    if mapping:
        audio = f'aresample={AUDIO_RATE},apad,atrim=end_sample={sample_count},asetpts=PTS-STARTPTS'
        if span.fade_end:
            audio += (f',asetpts=PTS+{left / fps:.9f}/TB,'
                      f'afade=t=out:st={(span.frames / fps - span.fade_end):.9f}:d={span.fade_end:.9f},asetpts=PTS-STARTPTS')
        cmd += ['-af', audio,
                '-ar', str(AUDIO_RATE), '-ac', '2', '-c:a', 'pcm_s16le']
    subprocess.run(cmd + ['-map_chapters', '-1', '-video_track_timescale', str(rate.numerator), str(out)],
                   check=True, capture_output=True)


def _remap(data, cuts, clock, deltas, info, start, end):
    fps = info.fps
    events = []
    discarded = {}
    for e in video_index.clean(data.get('events')):
        frame = e['at'] * fps
        # A boundary stored as seconds can return a few ulps below its
        # integer frame. Keep true sub-frame timestamps intact.
        if abs(frame - round(frame)) < 1e-7:
            frame = round(frame)
        edge = clock.trimming_edge(frame)
        if edge is not None:
            if e['kind'] in ('kill', 'death'):
                discarded.setdefault(edge, []).append((frame, e['kind']))
            continue
        edited = clock.map(frame)
        if start <= edited < end:
            events.append({**e, 'at': (edited - start) / fps})
    mapped_cuts = []
    for frame, row in sorted(cuts.items()):
        new = clock.map(frame)
        if start < new < end:
            cut = {**row, 'at': (new - start) / fps}
            delta = deltas.get(frame, 0) / fps
            if 'tail' in cut and delta:
                tail = cut['tail']
                if _number(tail.get('end')):
                    revised = {**tail, 'end': tail['end'] + delta}
                    if delta < 0 and _number(tail.get('fade')):
                        revised['fade'] = max(0, tail['fade'] + delta)
                    # A later edit may extend the shot only up to the first event this trim removed.
                    lost = discarded.get(frame)
                    if lost and _number(tail.get('limit')):
                        revised['limit'] = min(tail['limit'], tail['end'] + (lost[0][0] - frame) / fps)
                        if type(tail.get('counter')) is int:
                            revised['counter'] = max(0, tail['counter'] - sum(kind == 'kill' for _, kind in lost))
                    cut['tail'] = revised
            mapped_cuts.append(cut)
    return events, mapped_cuts


def _edit_inputs(video, work, ffmpeg, adjustments):
    info = _clock(video, ffmpeg)
    data = video_index.read_data(video, work)
    cuts, _ = _points(data, info)
    deltas = _edits(cuts, info, work, adjustments)
    return info, data, cuts, deltas


def edited_frames(video, work, ffmpeg, adjustments):
    """Validate the complete edit even for a preview wholly inside the intro."""
    info, _, _, deltas = _edit_inputs(video, work, ffmpeg, adjustments)
    return info.frames + sum(deltas.values())


def render(video: Path, out: Path, work: Path, ffmpeg: str, adjustments: list, *, preview_at=None, output_range=None):
    """Edits and preview_at use source time; output_range is a window on the edited output clock."""
    video, out, work = Path(video), Path(out), Path(work)
    if out.resolve() == video.resolve() or (out.exists() and out.samefile(video)):
        raise ValueError('请另存编辑副本。 Choose a separate output file.')
    index = video_index.sidecar(out)
    if any(path.exists() or path.is_symlink() for path in (out, index)):
        raise FileExistsError('The destination movie or its index already exists.')
    original = video.stat()
    info, data, cuts, deltas = _edit_inputs(video, work, ffmpeg, adjustments)
    clock = _EditClock(deltas)
    spans = _layout(video, work, info, cuts, deltas, ffmpeg)
    start, end = 0, sum(s.frames for s in spans)
    if preview_at is not None:
        if output_range is not None or not _number(preview_at) or not 0 < preview_at < info.frames / info.fps:
            raise ValueError('无效的预览时间。 Invalid preview time.')
        center = clock.map(round(preview_at * info.fps))
        width = round(2 * info.fps)
        start, end = max(0, center - width), min(end, center + width)
    elif output_range is not None:
        if (not isinstance(output_range, (tuple, list)) or len(output_range) != 2
                or not all(_number(v) for v in output_range)
                or not 0 <= output_range[0] < output_range[1]):
            raise ValueError('无效的预览范围。 Invalid preview window.')
        start, end = round(output_range[0] * info.fps), min(end, round(output_range[1] * info.fps))
        if end <= start:
            raise ValueError('预览范围没有画面。 Preview window contains no frames.')
    events, result_cuts = _remap(data, cuts, clock, deltas, info, start, end)
    out.parent.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    # Stage the finished movie on its destination's volume, so a failed export keeps any prior output intact.
    with tempfile.TemporaryDirectory(prefix='.cut-export-', dir=out.parent) as dest:
        ready = Path(dest) / 'movie.mp4'
        if preview_at is None and output_range is None and not any(deltas.values()) and video.suffix.lower() == '.mp4':
            # A manually annotated copy has its own index even if its picture is byte-for-byte identical.
            shutil.copyfile(video, ready)
            stamp = ready.stat()
            if stamp.st_mtime_ns == original.st_mtime_ns:
                os.utime(ready, ns=(stamp.st_atime_ns, original.st_mtime_ns + 2_000_000_000))
        else:
            _encode_spans(video, ready, work, spans, start, end, info, ffmpeg)
            identities = {}
            if any(delta > 0 and _tail(cuts[edge], work, identities) is None for edge, delta in deltas.items()):
                raise ValueError('原录像在导出期间已更改。 The source recording changed during export.')
            if _clock(ready, ffmpeg).frames != end - start:
                raise ValueError('导出帧数与剪辑计划不符。 Incomplete movie edit.')
        latest = video.stat()
        if (latest.st_size, latest.st_mtime_ns, latest.st_ino) != (original.st_size, original.st_mtime_ns, original.st_ino):
            raise ValueError('源视频在导出期间已更改。 The source movie changed during export.')
        if not video_index.write(ready, events, cuts=result_cuts):
            raise OSError('无法保存成片索引。 Could not save the edited movie index.')
        # Publish the navigation first. Never overwrite another export
        # that won the same name while FFmpeg was still running.
        pending = video_index.sidecar(ready)
        stamp = pending.stat()
        publish_new(pending, index)
        try:
            publish_new(ready, out)
        except OSError:
            try:
                if os.path.samestat(stamp, index.lstat()):
                    index.unlink()
            except OSError:
                pass
            raise
    return events


def _encode_spans(video, out, work, spans, start, end, info, ffmpeg):
    tracks = _tracks(video, ffmpeg)
    known_tracks = {video: tracks}
    with tempfile.TemporaryDirectory(prefix='cut-review-', dir=work) as scratch:
        folder = Path(scratch)
        lines, passed = [], 0
        for i, (span, left, right) in enumerate(_window(spans, start, end)):
            if span.path not in known_tracks:
                known_tracks[span.path] = _tracks(span.path, ffmpeg)
            duration = right - left
            samples = round((passed + duration) * AUDIO_RATE / info.fps) - round(passed * AUDIO_RATE / info.fps)
            # MOV preserves the exact frame time base alongside PCM; Matroska rounds to milliseconds.
            part = folder / f'part-{i}.mov'
            mapping = _audio_map(tracks, known_tracks[span.path], raw=span.path != video)
            _encode_piece(span, left, right, part, info, mapping, ffmpeg, samples)
            microseconds = round((passed + duration) * 1e6 / info.fps) - round(passed * 1e6 / info.fps)
            lines.append(concat_line(part) + f'duration {microseconds / 1e6:.6f}\n')
            passed += duration
        listing = folder / 'parts.txt'
        listing.write_text(''.join(lines), encoding='utf-8')
        cmd = [ffmpeg, '-nostdin', '-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', str(listing),
               '-map', '0:v:0', '-map', '0:a?', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k']
        for i, tags in enumerate(tracks):
            cmd.extend([f'-disposition:a:{i}', 'default' if tags.get('default') else '0'])
            for key in ('handler_name', 'language', 'title'):
                if isinstance(tags.get(key), str):
                    cmd.extend([f'-metadata:s:a:{i}', f'{key}={tags[key]}'])
        rate = Fraction(info.fps).limit_denominator(1001)
        subprocess.run(cmd + ['-video_track_timescale', str(rate.numerator), '-movflags', '+faststart', str(out)],
                       check=True, capture_output=True)
