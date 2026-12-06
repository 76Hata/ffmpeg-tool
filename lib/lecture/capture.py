"""FFmpeg による画面変化の検出と元解像度フレームの保存。"""
from __future__ import annotations

import math
import re
import subprocess
import tempfile
from pathlib import Path

from lib.cancel import CancelToken, JobError
from lib.ffmpeg_utils import get_ffmpeg_path

_PTS = re.compile(r'\bn:\s*\d+\s+pts:\s*[-\d]+\s+pts_time:([-+\d.eE]+)')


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


def capture_slides(input_path: Path, output_dir: Path, progress_cb=None,
                   cancel: CancelToken | None = None, *, threshold: float = 0.05,
                   output_resolution: tuple[int, int] | None = None) -> list[dict]:
    """全検出候補を保存し、実際に取得したフレームの時刻を返す。"""
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not math.isfinite(threshold) or not 0 <= threshold <= 1:
        raise ValueError('scene threshold must be a finite number between 0 and 1')
    if output_resolution is not None and (
        not isinstance(output_resolution, tuple) or len(output_resolution) != 2
        or any(type(value) is not int or value <= 0 for value in output_resolution)
    ):
        raise ValueError('output resolution must be a pair of positive integers')
    if cancel:
        cancel.raise_if_cancelled()
    ffmpeg = get_ffmpeg_path()
    base = [ffmpeg, '-hide_banner', '-nostdin', '-loglevel', 'info', '-i', str(input_path)]
    # 時刻は固定 FPS ではなくデコードされた動画フレームの PTS に基づく。
    detect_filter = f'setpts=PTS-STARTPTS,scale=320:-2,select=eq(n\\,0)+gt(scene\\,{threshold}),showinfo'
    log = _run(base + ['-an', '-vf', detect_filter, '-fps_mode', 'passthrough', '-f', 'null', '-'], cancel)
    times = sorted(set(_times(log)))
    if not times:
        raise JobError('capture_no_frames')
    images = output_dir / 'images'
    images.mkdir(parents=True, exist_ok=True)
    results = []
    for index, timestamp in enumerate(times, 1):
        if cancel:
            cancel.raise_if_cancelled()
        name = f'c{index:06d}'
        image = images / f'{name}.png'
        filt = f'setpts=PTS-STARTPTS,select=gte(t\\,{timestamp:.9f}),showinfo'
        if output_resolution is not None:
            width, height = output_resolution
            filt += (f',scale=w=min(iw\\,{width}):h=min(ih\\,{height})'
                     ':force_original_aspect_ratio=decrease')
        out = _run(base + ['-an', '-vf', filt, '-frames:v', '1', '-y', str(image)], cancel)
        actual = _times(out)
        if not actual or not image.is_file():
            raise JobError('capture_no_frame', time=timestamp)
        results.append({'id': name, 'file': f'images/{name}.png',
                        'start_time': timestamp, 'capture_time': actual[0],
                        'status': 'selected', 'reason': None, 'merged_into': None})
        if progress_cb:
            progress_cb(index / len(times), 'capture_progress', current=index, total=len(times))
    return results
