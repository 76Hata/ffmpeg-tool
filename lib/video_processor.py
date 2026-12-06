"""
動画処理ライブラリ：リサイズ・音声抽出。
ffmpeg の標準エラーをパースして進捗コールバックを発火する。
"""
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable, Optional

from .cancel import CancelToken, CancelledError, JobError
from .ffmpeg_utils import get_ffmpeg_path, probe_video

ProgressCb = Optional[Callable[..., None]]


def _parse_duration(info: dict) -> float:
    """ffprobe の情報から総秒数を返す。"""
    fmt = info.get("format", {})
    if "duration" in fmt:
        return float(fmt["duration"])
    for stream in info.get("streams", []):
        if "duration" in stream:
            return float(stream["duration"])
    return 0.0


def _run_ffmpeg(
    cmd: list[str],
    total_seconds: float,
    progress_cb: ProgressCb = None,
    cancel: Optional[CancelToken] = None,
    output_path: str | None = None,
) -> None:
    """
    ffmpeg を実行し、-progress pipe:2 出力をパースして progress_cb を呼ぶ。
    progress_cb(ratio: 0.0-1.0, key: str, **kwargs)
    """
    if cancel:
        cancel.raise_if_cancelled()
    # out_time=HH:MM:SS.ffffff 形式（-progress pipe:2 の出力）
    time_pattern = re.compile(r"^out_time=(\d+):(\d+):(\d+)\.(\d+)")
    popen_kwargs: dict = {}
    if sys.platform == "win32":
        popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    process = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        **popen_kwargs,
    )
    if cancel:
        cancel.attach(process)
    assert process.stderr is not None
    err_tail: list[str] = []
    try:
        for line in process.stderr:
            if cancel and cancel.is_cancelled():
                break
            line = line.rstrip()
            if line:
                err_tail.append(line)
                if len(err_tail) > 40:
                    err_tail.pop(0)
            m = time_pattern.match(line)
            if m and total_seconds > 0 and progress_cb:
                h = int(m.group(1))
                mn = int(m.group(2))
                s = int(m.group(3))
                us = int(m.group(4))
                current = h * 3600 + mn * 60 + s + us / 1_000_000
                ratio = min(current / total_seconds, 0.99)
                progress_cb(
                    ratio,
                    "progress_time",
                    current=f"{current:.1f}",
                    total=f"{total_seconds:.1f}",
                )

        process.wait()
        if cancel and cancel.is_cancelled():
            raise CancelledError()
        if process.returncode != 0:
            raise JobError("ffmpeg_failed", code=process.returncode)
        if progress_cb:
            progress_cb(1.0, "progress_done")
    except CancelledError:
        if output_path:
            Path(output_path).unlink(missing_ok=True)
        raise
    finally:
        if cancel:
            cancel.detach()
        if process.stderr is not None:
            try:
                process.stderr.close()
            except OSError:
                pass


# ---------------------------------------------------------------------------
# 公開 API
# ---------------------------------------------------------------------------

SUPPORTED_VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".flv", ".wmv", ".m4v", ".ts"}
AUDIO_FORMATS = ["mp3", "aac", "wav", "flac", "m4a"]


def resize_video(
    input_path: str,
    output_path: str,
    width: int,
    height: int,
    fps: Optional[int] = None,
    crf: int = 23,
    progress_cb: ProgressCb = None,
    cancel: Optional[CancelToken] = None,
) -> None:
    """
    動画をリサイズする。
    width/height のいずれかを -1 にするとアスペクト比維持。
    """
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    info = probe_video(input_path)
    total = _parse_duration(info)

    vf = f"scale={width}:{height}"
    cmd = [
        get_ffmpeg_path(), "-y", "-nostdin", "-i", input_path,
        "-vf", vf,
        "-c:v", "libx264", "-crf", str(crf),
        "-c:a", "copy",
        "-preset", "medium",
    ]
    if fps:
        cmd += ["-r", str(fps)]
    cmd += ["-progress", "pipe:2", output_path]

    _run_ffmpeg(cmd, total, progress_cb, cancel, output_path)


def extract_audio(
    input_path: str,
    output_path: str,
    format: str = "mp3",
    bitrate: str = "192k",
    progress_cb: ProgressCb = None,
    cancel: Optional[CancelToken] = None,
) -> None:
    """動画から音声を抽出する。"""
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    info = probe_video(input_path)
    if not any(s.get("codec_type") == "audio" for s in info.get("streams") or []):
        raise JobError("no_audio")
    total = _parse_duration(info)

    cmd = [
        get_ffmpeg_path(), "-y", "-nostdin", "-i", input_path,
        "-vn",
        "-c:a", _audio_codec(format),
        "-b:a", bitrate,
        "-progress", "pipe:2",
        output_path,
    ]
    _run_ffmpeg(cmd, total, progress_cb, cancel, output_path)


def _audio_codec(fmt: str) -> str:
    mapping = {"mp3": "libmp3lame", "aac": "aac", "wav": "pcm_s16le", "flac": "flac", "m4a": "aac"}
    return mapping.get(fmt, "libmp3lame")
