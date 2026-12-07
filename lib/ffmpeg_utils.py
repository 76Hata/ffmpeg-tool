"""
ffmpeg / ffprobe のパスを解決する。

優先順:
1. インストール先（または開発ツリー）の bin/
2. システム PATH
"""
from __future__ import annotations

import platform
import re
import shutil
import subprocess
from typing import Optional

from .paths import get_bin_dir

_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+)\.(\d+)")


def _bin_name(name: str) -> str:
    if platform.system() == "Windows":
        return f"{name}.exe"
    return name


def _candidate(name: str) -> Optional[str]:
    local = get_bin_dir() / _bin_name(name)
    if local.exists():
        return str(local)
    return shutil.which(name)


def _run_capture(cmd: list[str], timeout: float = 60.0) -> subprocess.CompletedProcess:
    flags = 0
    if platform.system() == "Windows":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(
        cmd,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=timeout,
        creationflags=flags,
    )


def _decode_output(data: bytes | None) -> str:
    if not data:
        return ""
    return data.decode("utf-8", errors="replace")


def get_ffmpeg_path() -> str:
    path = _candidate("ffmpeg")
    if path:
        return path
    raise RuntimeError(
        "ffmpeg が見つかりません。インストーラーで再実行するか、"
        "開発時は python tools/fetch_ffmpeg.py を実行してください。"
    )


def get_ffprobe_path() -> Optional[str]:
    return _candidate("ffprobe")


def _duration_via_ffmpeg(input_path: str) -> float:
    """ffmpeg -i のstderrから Duration: HH:MM:SS.ff を抽出する。"""
    cmd = [get_ffmpeg_path(), "-hide_banner", "-nostdin", "-i", input_path]
    result = _run_capture(cmd)
    text = _decode_output(result.stderr) + "\n" + _decode_output(result.stdout)
    m = _DURATION_RE.search(text)
    if not m:
        return 0.0
    h, mn, s, frac = m.group(1), m.group(2), m.group(3), m.group(4)
    return int(h) * 3600 + int(mn) * 60 + int(s) + float(f"0.{frac}")


def has_audio_stream(input_path: str) -> bool:
    """入力に音声ストリームが1本以上あるか。"""
    info = probe_video(input_path)
    streams = info.get("streams") or []
    return any(isinstance(s, dict) and s.get("codec_type") == "audio" for s in streams)


def probe_video(input_path: str) -> dict:
    """動画の基本情報を取得する。

    ffprobe があればJSONで詳細を取得し、無ければffmpeg -iのstderrからduration
    のみ抽出した最小情報を返す。
    """
    ffprobe = get_ffprobe_path()
    if ffprobe:
        import json

        cmd = [
            ffprobe,
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_streams",
            "-show_format",
            input_path,
        ]
        result = _run_capture(cmd)
        raw = _decode_output(result.stdout).strip()
        if result.returncode == 0 and raw:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                pass

    duration = _duration_via_ffmpeg(input_path)
    return {"format": {"duration": str(duration)}, "streams": []}
