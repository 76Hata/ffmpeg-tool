"""FFmpeg による画面変化の検出と元解像度フレームの保存。"""
from __future__ import annotations

import math
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Protocol

from lib.cancel import CancelToken, JobError
from lib.ffmpeg_utils import get_ffmpeg_path

_PTS = re.compile(r'\bn:\s*\d+\s+pts:\s*[-\d]+\s+pts_time:([-+\d.eE]+)')
_HEAD = ['-hide_banner', '-nostdin', '-loglevel', 'info']

# 入力シーク位置を目標時刻より手前に置く量（秒）。目標フレームの選択は select フィルタが行う。
SEEK_MARGIN = 1.0


class CaptureCheckpoint(Protocol):
    """検出結果と保存済み候補を永続化し、中断後の再実行で続きから処理できるようにする。"""

    def load_detection(self) -> list[float] | None: ...

    def save_detection(self, times: list[float]) -> None: ...

    def load_candidates(self) -> dict[str, dict]: ...

    def record_candidate(self, record: dict) -> None: ...


def _run(cmd: list[str], cancel: CancelToken | None) -> str:
    if cancel:
        cancel.raise_if_cancelled()
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    # 一時ファイルへの出力はパイプの容量によるプロセス停止を避ける。
    with tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=err, creationflags=flags)
        if cancel:
            cancel.attach(proc)
        try:
            code = proc.wait()
        finally:
            if cancel:
                cancel.detach()
        if cancel:
            cancel.raise_if_cancelled()
        err.seek(0)
        output = err.read().decode('utf-8', errors='replace')
        if code:
            raise JobError('capture_ffmpeg_failed', detail=output[-2000:])
        return output


def _times(log: str) -> list[float]:
    values = []
    for item in _PTS.findall(log):
        value = float(item)
        if math.isfinite(value) and value >= 0:
            values.append(value)
    return values


def frame_interval(stream: dict) -> float | None:
    """ffprobe のビデオストリーム情報から1フレームの長さ（秒）を求める。求まらなければ None。"""
    for key in ('avg_frame_rate', 'r_frame_rate'):
        try:
            num, _, den = str(stream.get(key, '')).partition('/')
            rate = float(num) / float(den or 1)
        except (ValueError, ZeroDivisionError):
            continue
        if math.isfinite(rate) and rate > 0 and 1 / 1000 <= 1 / rate <= 10:
            return 1 / rate
    return None


def _validate_options(threshold, output_resolution) -> None:
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not math.isfinite(threshold) or not 0 <= threshold <= 1:
        raise ValueError('scene threshold must be a finite number between 0 and 1')
    if output_resolution is not None and (
        not isinstance(output_resolution, tuple) or len(output_resolution) != 2
        or any(type(value) is not int or value <= 0 for value in output_resolution)
    ):
        raise ValueError('output resolution must be a pair of positive integers')


def detect_scene_times(input_path: Path, *, threshold: float, cancel: CancelToken | None = None) -> list[float]:
    """画面が変化したフレームの時刻（先頭フレーム基準の秒）を昇順で返す。"""
    # 時刻は固定 FPS ではなくデコードされた動画フレームの PTS に基づく。
    detect_filter = f'setpts=PTS-STARTPTS,scale=320:-2,select=eq(n\\,0)+gt(scene\\,{threshold}),showinfo'
    log = _run([get_ffmpeg_path(), *_HEAD, '-i', str(input_path), '-an', '-vf', detect_filter,
                '-fps_mode', 'passthrough', '-f', 'null', '-'], cancel)
    times = sorted(set(_times(log)))
    if not times:
        raise JobError('capture_no_frames')
    return times


def validate_scene_times(times: list[float], duration: float | None) -> None:
    if any(not math.isfinite(t) or t < 0 or (duration is not None and t >= duration) for t in times):
        raise JobError('invalid_timestamps')


class _FrameWriter:
    """指定時刻のフレームを1枚の PNG に保存する。

    既定は入力シーク（目標の手前から読み始める）で、動画の長さに依らず一定時間で終わる。
    取得したフレームの時刻が目標から外れた場合や FFmpeg が失敗した場合は、
    先頭からデコードして選ぶ方法で取り直す。
    """

    def __init__(self, input_path: Path, output_resolution: tuple[int, int] | None,
                 interval: float | None, cancel: CancelToken | None) -> None:
        self._input = str(input_path)
        self._scale = ''
        if output_resolution is not None:
            width, height = output_resolution
            self._scale = (f',scale=w=min(iw\\,{width}):h=min(ih\\,{height})'
                           ':force_original_aspect_ratio=decrease')
        self._interval = interval
        self._cancel = cancel
        self._ffmpeg = get_ffmpeg_path()
        self._first: float | None = None
        self._fast = interval is not None

    def _first_frame_time(self) -> float | None:
        if self._first is None:
            log = _run([self._ffmpeg, *_HEAD, '-i', self._input, '-an', '-vf', 'showinfo',
                        '-frames:v', '1', '-f', 'null', '-'], self._cancel)
            found = _times(log)
            if not found:
                self._fast = False
                return None
            self._first = found[0]
        return self._first

    def _tolerance(self, timestamp: float) -> tuple[float, float]:
        # showinfo の時刻表示は有効数字6桁。その丸めと、丸めで次のフレームが選ばれる場合を許容する。
        rounding = 1e-5 * max(abs(timestamp), 1.0) + 1e-3
        return rounding, rounding + 1.5 * (self._interval or 0.0)

    def save(self, image: Path, timestamp: float) -> float:
        if self._fast:
            actual = self._save_by_seek(image, timestamp)
            if actual is not None:
                return actual
        return self._save_by_full_decode(image, timestamp)

    def _save_by_seek(self, image: Path, timestamp: float) -> float | None:
        first = self._first_frame_time()
        if first is None:
            return None
        target = timestamp + first
        seek = round(max(0.0, target - SEEK_MARGIN), 6)
        filt = f'select=gte(t\\,{target - seek:.9f}),showinfo{self._scale}'
        try:
            out = _run([self._ffmpeg, *_HEAD, '-ss', f'{seek:.6f}', '-i', self._input, '-an', '-vf', filt,
                        '-fps_mode', 'passthrough', '-frames:v', '1', '-y', str(image)], self._cancel)
        except JobError as error:
            if error.key != 'capture_ffmpeg_failed':
                raise
            return None
        found = _times(out)
        if not found or not image.is_file():
            return None
        actual = seek + found[0] - first
        early, late = self._tolerance(timestamp)
        if -early <= actual - timestamp <= late:
            return actual
        return None

    def _save_by_full_decode(self, image: Path, timestamp: float) -> float:
        filt = f'setpts=PTS-STARTPTS,select=gte(t\\,{timestamp:.9f}),showinfo{self._scale}'
        out = _run([self._ffmpeg, *_HEAD, '-i', self._input, '-an', '-vf', filt,
                    '-frames:v', '1', '-y', str(image)], self._cancel)
        found = _times(out)
        if not found or not image.is_file():
            raise JobError('capture_no_frame', time=timestamp)
        return found[0]


def capture_slides(input_path: Path, output_dir: Path, progress_cb=None,
                   cancel: CancelToken | None = None, *, threshold: float = 0.05,
                   output_resolution: tuple[int, int] | None = None,
                   duration: float | None = None, frame_interval: float | None = None,
                   checkpoint: CaptureCheckpoint | None = None) -> list[dict]:
    """全検出候補を保存し、実際に取得したフレームの時刻を返す。

    checkpoint を渡すと、検出結果と保存済みの候補を再利用して続きから処理する。
    各画像は保存が完了してから公開し、その直後に候補を記録するため、
    失敗・キャンセル・強制終了のどれでも保存済みの画像は残る。
    """
    _validate_options(threshold, output_resolution)
    if cancel:
        cancel.raise_if_cancelled()
    times = checkpoint.load_detection() if checkpoint else None
    if times is None:
        times = detect_scene_times(input_path, threshold=threshold, cancel=cancel)
        validate_scene_times(times, duration)
        if checkpoint:
            checkpoint.save_detection(times)
    else:
        validate_scene_times(times, duration)
    images = output_dir / 'images'
    images.mkdir(parents=True, exist_ok=True)
    finished = checkpoint.load_candidates() if checkpoint else {}
    writer = _FrameWriter(input_path, output_resolution, frame_interval, cancel)
    results = []
    for index, timestamp in enumerate(times, 1):
        if cancel:
            cancel.raise_if_cancelled()
        name = f'c{index:06d}'
        image = images / f'{name}.png'
        record = finished.get(name)
        if record and abs(float(record.get('start_time', -1)) - timestamp) < 1e-9 \
                and image.is_file() and image.stat().st_size > 0:
            results.append(record)
        else:
            temporary = images / f'.{name}.tmp.png'
            try:
                actual = writer.save(temporary, timestamp)
                os.replace(temporary, image)
            finally:
                temporary.unlink(missing_ok=True)
            record = {'id': name, 'file': f'images/{name}.png',
                      'start_time': timestamp, 'capture_time': actual,
                      'status': 'selected', 'reason': None, 'merged_into': None}
            if checkpoint:
                checkpoint.record_candidate(record)
            results.append(record)
        if progress_cb:
            progress_cb(index / len(times), 'capture_progress', current=index, total=len(times))
    return results
