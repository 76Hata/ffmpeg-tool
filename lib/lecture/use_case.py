"""文字起こしと動画からの静止画抽出を調整する。"""
from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import tempfile
from pathlib import Path

from lib.cancel import JobError
from lib.ffmpeg_utils import probe_video
from lib.transcriber import transcribe
from .capture import capture_slides
from .models import LectureOptions, LectureResult


def run_lecture_job(input_path: Path, output_dir: Path, options: LectureOptions,
                    progress_cb=None, cancel=None) -> LectureResult:
    input_path, output_dir = Path(input_path), Path(output_dir)
    if not input_path.is_file() or not output_dir.is_dir():
        raise JobError('invalid_input')
    if not (options.capture_slides or options.write_transcript_json):
        raise JobError('invalid_input')
    info = probe_video(str(input_path))
    streams = info.get('streams', [])
    video = next((s for s in streams if s.get('codec_type') == 'video'), None)
    audio = next((s for s in streams if s.get('codec_type') == 'audio'), None)
    if options.capture_slides and video is None:
        raise JobError('invalid_input')
    try:
        duration = float(info['format']['duration'])
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError
        video_start = float(video.get('start_time', 0)) if video else 0.0
        audio_start = float(audio.get('start_time', 0)) if audio else 0.0
        if not all(map(math.isfinite, (video_start, audio_start))):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise JobError('invalid_input') from None
    offset = audio_start - video_start if video and audio else 0.0
    if offset < 0:
        raise JobError('unsupported_audio_offset')
    want_transcript = bool(options.transcribe_enabled or options.write_transcript_json)
    if want_transcript and audio is None:
        if options.capture_slides:
            # スライド継続のため文字起こしだけ省略する。呼び出し側で利用者向け通知を出す。
            want_transcript = False
        else:
            raise JobError('no_audio')
    target = output_dir / (input_path.stem + '_lecture') if options.capture_slides else output_dir
    if options.capture_slides and target.exists():
        raise JobError('output_exists')
    temporary = Path(tempfile.mkdtemp(prefix='.' + input_path.stem + '_lecture-', dir=output_dir))
    try:
        digest = hashlib.sha256()
        with input_path.open('rb') as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b''):
                if cancel:
                    cancel.raise_if_cancelled()
                digest.update(chunk)
        source = {'file_name': input_path.name, 'sha256': digest.hexdigest()}
        segments = []
        write_transcript_json = bool(options.write_transcript_json and want_transcript)
        if want_transcript:
            if options.output_txt is None:
                raise JobError('invalid_input')
            def collect(segment):
                start, end = float(segment['start_time']) + offset, float(segment['end_time']) + offset
                if not (math.isfinite(start) and math.isfinite(end) and 0 <= start <= end <= duration + 0.1):
                    raise JobError('invalid_timestamps')
                segments.append({'id': f't{len(segments)+1:06}', 'start_time': start,
                                 'end_time': end, 'text': segment['text']})
            txt_path = temporary / options.output_txt.name if options.capture_slides else options.output_txt
            transcribe(str(input_path), str(txt_path), model_size=options.model_size,
                       language=options.language, progress_cb=progress_cb, cancel=cancel,
                       segment_cb=collect)
        if write_transcript_json:
            transcript = {'schema_version': '1.0', 'source': source, 'time_unit': 'seconds',
                          'time_origin': 'video_start' if video else 'audio_start', 'segments': segments}
            (temporary / 'transcript.json').write_text(json.dumps(transcript, ensure_ascii=False, indent=2), encoding='utf-8')
        if options.capture_slides:
            candidates = capture_slides(input_path, temporary, progress_cb=progress_cb, cancel=cancel,
                                        threshold=options.scene_threshold,
                                        output_resolution=options.output_resolution)
            starts = [float(c['start_time']) for c in candidates]
            if any(not math.isfinite(t) or t < 0 or t >= duration for t in starts) or starts != sorted(set(starts)):
                raise JobError('invalid_timestamps')
            manifest = {'schema_version': '1.0', 'source': dict(source, duration=duration),
                        'time_unit': 'seconds', 'time_origin': 'video_start',
                        'detector': {'name': 'ffmpeg', 'parameters': {'threshold': options.scene_threshold}},
                        'output_resolution': options.output_resolution,
                        'candidates': candidates,
                        'selected': [{'candidate_id': c['id'], 'start_time': c['start_time']} for c in candidates]}
            (temporary / 'images.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
        if cancel:
            cancel.raise_if_cancelled()
        if options.capture_slides:
            if target.exists():
                raise JobError('output_exists')
            os.rename(temporary, target)
            transcript_path = target / 'transcript.json' if write_transcript_json else None
        else:
            transcript_path = output_dir / (input_path.stem + '.transcript.json')
            os.replace(temporary / 'transcript.json', transcript_path)
        return LectureResult(target, transcript_path,
                             target / 'images.json' if options.capture_slides else None)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
