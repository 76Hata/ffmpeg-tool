"""
動画処理ライブラリ：リサイズ・音声抽出。
ffmpeg の標準エラーをパースして進捗コールバックを発火する。
"""
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable, Optional

from .ffmpeg_utils import get_ffmpeg_path, probe_video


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
    progress_cb: Optional[Callable[[float, str], None]] = None,
) -> None:
    """
    ffmpeg を実行し、-progress pipe:2 出力をパースして progress_cb を呼ぶ。
    progress_cb(ratio: 0.0-1.0, message: str)
    """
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
    assert process.stderr is not None
    err_tail: list[str] = []
    for line in process.stderr:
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
            progress_cb(ratio, f"{current:.1f}s / {total_seconds:.1f}s")

    process.wait()
    if process.returncode != 0:
        detail = "\n".join(err_tail[-8:])
        raise RuntimeError(
            f"ffmpeg が終了コード {process.returncode} で失敗しました"
            + (f"\n{detail}" if detail else "")
        )
    if progress_cb:
        progress_cb(1.0, "完了")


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
    progress_cb: Optional[Callable[[float, str], None]] = None,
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

    _run_ffmpeg(cmd, total, progress_cb)


def extract_audio(
    input_path: str,
    output_path: str,
    format: str = "mp3",
    bitrate: str = "192k",
    progress_cb: Optional[Callable[[float, str], None]] = None,
) -> None:
    """動画から音声を抽出する。"""
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    info = probe_video(input_path)
    total = _parse_duration(info)

    cmd = [
        get_ffmpeg_path(), "-y", "-nostdin", "-i", input_path,
        "-vn",
        "-c:a", _audio_codec(format),
        "-b:a", bitrate,
        "-progress", "pipe:2",
        output_path,
    ]
    _run_ffmpeg(cmd, total, progress_cb)


def _audio_codec(fmt: str) -> str:
    mapping = {"mp3": "libmp3lame", "aac": "aac", "wav": "pcm_s16le", "flac": "flac", "m4a": "aac"}
    return mapping.get(fmt, "libmp3lame")
