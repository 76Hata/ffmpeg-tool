"""
faster-whisper による文字起こしライブラリ。
モデルは初回実行時にダウンロードされ ~/.cache/huggingface に保存される。
"""
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Callable, Iterator, Optional

from .ffmpeg_utils import get_ffmpeg_path

MODEL_SIZES = ["tiny", "base", "small", "medium", "large-v2", "large-v3"]
DEFAULT_MODEL = "base"


def _extract_audio_for_whisper(video_path: str) -> str:
    """動画から16kHz mono WAVに変換して一時ファイルに保存する。音声データはファイルへ直接書き、Python には載せない。"""
    tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    tmp.close()
    cmd = [
        get_ffmpeg_path(), "-y", "-nostdin", "-i", video_path,
        "-vn", "-ar", "16000", "-ac", "1",
        "-c:a", "pcm_s16le",
        tmp.name,
    ]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    process = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=flags,
    )
    assert process.stderr is not None
    err_tail: list[str] = []
    for line in process.stderr:
        line = line.rstrip()
        if line:
            err_tail.append(line)
            if len(err_tail) > 20:
                err_tail.pop(0)
    process.wait()
    if process.returncode != 0:
        raise RuntimeError("音声変換失敗: " + "\n".join(err_tail[-8:]))
    return tmp.name


def transcribe(
    input_path: str,
    output_txt: str,
    model_size: str = DEFAULT_MODEL,
    language: Optional[str] = None,
    device: str = "auto",
    progress_cb: Optional[Callable[[float, str], None]] = None,
) -> str:
    """
    動画 / 音声ファイルを文字起こしして output_txt に保存する。
    戻り値: 全テキスト文字列
    """
    from faster_whisper import WhisperModel

    Path(output_txt).parent.mkdir(parents=True, exist_ok=True)

    # 動画の場合は音声抽出してから渡す
    suffix = Path(input_path).suffix.lower()
    video_exts = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".flv", ".wmv", ".m4v", ".ts"}
    if suffix in video_exts:
        if progress_cb:
            progress_cb(0.05, "音声抽出中...")
        audio_path = _extract_audio_for_whisper(input_path)
        cleanup = True
    else:
        audio_path = input_path
        cleanup = False

    if progress_cb:
        progress_cb(0.1, f"モデル読み込み中（{model_size}）...")

    compute_type = "int8"
    if device == "auto":
        try:
            import torch
            device = "cuda" if torch.cuda.is_available() else "cpu"
        except ImportError:
            device = "cpu"

    model = WhisperModel(model_size, device=device, compute_type=compute_type)

    if progress_cb:
        progress_cb(0.2, "文字起こし中...")

    kwargs: dict = {"beam_size": 5}
    if language:
        kwargs["language"] = language

    segments, info = model.transcribe(audio_path, **kwargs)
    total_duration = info.duration or 1.0

    lines: list[str] = []
    for segment in segments:
        lines.append(segment.text.strip())
        if progress_cb:
            ratio = 0.2 + (segment.end / total_duration) * 0.8
            progress_cb(min(ratio, 0.99), f"{segment.end:.1f}s / {total_duration:.1f}s")

    full_text = "\n".join(lines)

    with open(output_txt, "w", encoding="utf-8") as f:
        f.write(full_text)

    if cleanup:
        os.unlink(audio_path)

    if progress_cb:
        progress_cb(1.0, "完了")

    return full_text
