"""文字起こしと動画からの静止画抽出を調整する。"""
from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from lib.cancel import JobError
from lib.ffmpeg_utils import probe_video
from lib.transcriber import transcribe
from .capture import capture_slides, frame_interval
from .models import LectureOptions, LectureResult
from .workspace import LectureWorkspace, partial_dir_for


@dataclass(frozen=True)
class _Plan:
    input_path: Path
    output_dir: Path
    options: LectureOptions
    duration: float
    offset: float
    has_video: bool
    want_transcript: bool
    interval: float | None
    progress_cb: object
    cancel: object


def _plan(input_path: Path, output_dir: Path, options: LectureOptions, progress_cb, cancel) -> _Plan:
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
    if want_transcript and options.output_txt is None:
        raise JobError('invalid_input')
    return _Plan(input_path, output_dir, options, duration, offset, video is not None, want_transcript,
                 frame_interval(video) if video else None, progress_cb, cancel)


def _sha256(path: Path, cancel) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            if cancel:
                cancel.raise_if_cancelled()
            digest.update(chunk)
    return digest.hexdigest()


def _transcribe(plan: _Plan, txt_path: Path) -> list[dict]:
    """文字起こしを1回実行し、TXT を txt_path に書いて、時刻つきセグメントを返す。"""
    segments: list[dict] = []

    def collect(segment):
        start, end = float(segment['start_time']) + plan.offset, float(segment['end_time']) + plan.offset
        if not (math.isfinite(start) and math.isfinite(end) and 0 <= start <= end <= plan.duration + 0.1):
            raise JobError('invalid_timestamps')
        segments.append({'id': f't{len(segments)+1:06}', 'start_time': start,
                         'end_time': end, 'text': segment['text']})

    options = plan.options
    transcribe(str(plan.input_path), str(txt_path), model_size=options.model_size,
               language=options.language, progress_cb=plan.progress_cb, cancel=plan.cancel,
               segment_cb=collect)
    return segments


def _write_transcript_json(plan: _Plan, source: dict, segments: list[dict], directory: Path) -> None:
    transcript = {'schema_version': '1.0', 'source': source, 'time_unit': 'seconds',
                  'time_origin': 'video_start' if plan.has_video else 'audio_start', 'segments': segments}
    (directory / 'transcript.json').write_text(json.dumps(transcript, ensure_ascii=False, indent=2), encoding='utf-8')


def _run_slide_job(plan: _Plan, source: dict) -> LectureResult:
    """画像を作業フォルダへ1枚ずつ保存し、全工程が終わってから公開名へ改名する。

    途中で止まっても作業フォルダ（<動画名>_lecture.partial）は残り、再実行で続きから処理する。
    """
    options = plan.options
    target = plan.output_dir / (plan.input_path.stem + '_lecture')
    workspace = LectureWorkspace(partial_dir_for(plan.output_dir, plan.input_path.stem))
    workspace.open(source['sha256'], {'scene_threshold': options.scene_threshold,
                                      'output_resolution': options.output_resolution})
    partial = workspace.directory
    candidates = capture_slides(plan.input_path, partial, progress_cb=plan.progress_cb, cancel=plan.cancel,
                                threshold=options.scene_threshold,
                                output_resolution=options.output_resolution,
                                duration=plan.duration, frame_interval=plan.interval,
                                checkpoint=workspace)
    write_json = bool(options.write_transcript_json and plan.want_transcript)
    if plan.want_transcript:
        signature = {'model_size': options.model_size, 'language': options.language, 'json': write_json}
        txt_path = partial / options.output_txt.name
        finished = (workspace.transcript_done(signature) and txt_path.is_file()
                    and (not write_json or (partial / 'transcript.json').is_file()))
        if not finished:
            segments = _transcribe(plan, txt_path)
            if write_json:
                _write_transcript_json(plan, source, segments, partial)
            workspace.mark_transcript_done(signature)
    manifest = {'schema_version': '1.0', 'source': dict(source, duration=plan.duration),
                'time_unit': 'seconds', 'time_origin': 'video_start',
                'detector': {'name': 'ffmpeg', 'parameters': {'threshold': options.scene_threshold}},
                'output_resolution': options.output_resolution,
                'candidates': candidates,
                'selected': [{'candidate_id': c['id'], 'start_time': c['start_time']} for c in candidates]}
    (partial / 'images.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    if plan.cancel:
        plan.cancel.raise_if_cancelled()
    if target.exists():
        raise JobError('output_exists')
    os.rename(partial, target)
    LectureWorkspace.discard_bookkeeping(target)
    return LectureResult(target, target / 'transcript.json' if write_json else None, target / 'images.json')


def _run_transcript_job(plan: _Plan, source: dict) -> LectureResult:
    """文字起こしのみ。TXT は指定先へ、タイムスタンプ JSON は完成後に出力先へ置く。"""
    temporary = Path(tempfile.mkdtemp(prefix='.' + plan.input_path.stem + '_lecture-', dir=plan.output_dir))
    try:
        segments = _transcribe(plan, plan.options.output_txt)
        _write_transcript_json(plan, source, segments, temporary)
        if plan.cancel:
            plan.cancel.raise_if_cancelled()
        transcript_path = plan.output_dir / (plan.input_path.stem + '.transcript.json')
        os.replace(temporary / 'transcript.json', transcript_path)
        return LectureResult(plan.output_dir, transcript_path, None)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)


def run_lecture_job(input_path: Path, output_dir: Path, options: LectureOptions,
                    progress_cb=None, cancel=None) -> LectureResult:
    input_path, output_dir = Path(input_path), Path(output_dir)
    plan = _plan(input_path, output_dir, options, progress_cb, cancel)
    if options.capture_slides and (output_dir / (input_path.stem + '_lecture')).exists():
        raise JobError('output_exists')
    source = {'file_name': input_path.name, 'sha256': _sha256(input_path, cancel)}
    if options.capture_slides:
        return _run_slide_job(plan, source)
    return _run_transcript_job(plan, source)
