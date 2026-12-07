"""
faster-whisper による文字起こしライブラリ。
モデルは初回実行時にダウンロードされ ~/.cache/huggingface に保存される。
"""
from __future__ import annotations

import os
import json
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Callable, Optional, TypedDict

from .cancel import CancelToken, CancelledError, JobError
from .ffmpeg_utils import get_ffmpeg_path
from .paths import get_settings_path

ProgressCb = Optional[Callable[..., None]]


class TranscriptSegment(TypedDict):
    start_time: float
    end_time: float
    text: str

MODEL_SIZES = ["tiny", "base", "small", "medium", "large-v2", "large-v3"]
DEFAULT_MODEL = "base"


def _extract_audio_for_whisper(
    video_path: str,
    cancel: Optional[CancelToken] = None,
) -> str:
    """動画から16kHz mono WAVに変換して一時ファイルに保存する。音声データはファイルへ直接書き、Python には載せない。"""
    if cancel:
        cancel.raise_if_cancelled()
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
                if len(err_tail) > 20:
                    err_tail.pop(0)
        process.wait()
        if cancel and cancel.is_cancelled():
            Path(tmp.name).unlink(missing_ok=True)
            raise CancelledError()
        if process.returncode != 0:
            Path(tmp.name).unlink(missing_ok=True)
            try:
                log_path = get_settings_path().parent / "videotool.log"
                log_path.parent.mkdir(parents=True, exist_ok=True)
                with log_path.open("a", encoding="utf-8") as log:
                    log.write(f"audio conversion failed: command={json.dumps(cmd, ensure_ascii=False)}\n"
                              f"returncode={process.returncode}\nstderr:\n"
                              + "\n".join(err_tail) + "\n")
            except OSError:
                pass
            raise JobError("audio_convert_failed")
        return tmp.name
    finally:
        if cancel:
            cancel.detach()


class _Heartbeat:
    """モデル読み込みや最初の推論のように、長い無通信区間で UI を更新する。"""

    def __init__(
        self,
        progress_cb: ProgressCb,
        key: str,
        ratio: float,
        cancel: Optional[CancelToken],
        **kwargs: object,
    ) -> None:
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=self._run,
            args=(progress_cb, key, ratio, cancel, kwargs),
            daemon=True,
        )

    def _run(self, progress_cb, key, ratio, cancel, kwargs) -> None:
        elapsed = 0
        if progress_cb:
            progress_cb(ratio, key, elapsed=elapsed, **kwargs)
        while not self._stop.wait(1.0):
            if cancel and cancel.is_cancelled():
                return
            elapsed += 1
            if progress_cb:
                progress_cb(ratio, key, elapsed=elapsed, **kwargs)

    def __enter__(self) -> "_Heartbeat":
        self._thread.start()
        return self

    def __exit__(self, *_exc) -> None:
        self._stop.set()
        self._thread.join(timeout=2)


def transcribe(
    input_path: str,
    output_txt: str,
    model_size: str = DEFAULT_MODEL,
    language: Optional[str] = None,
    device: str = "cpu",
    progress_cb: ProgressCb = None,
    cancel: Optional[CancelToken] = None,
    segment_cb: Optional[Callable[[TranscriptSegment], None]] = None,
) -> str:
    """
    動画 / 音声ファイルを文字起こしして output_txt に保存する。
    戻り値: 全テキスト文字列
    """
    from faster_whisper import WhisperModel

    Path(output_txt).parent.mkdir(parents=True, exist_ok=True)

    suffix = Path(input_path).suffix.lower()
    video_exts = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".flv", ".wmv", ".m4v", ".ts"}
    audio_path = input_path
    cleanup = False
    if suffix in video_exts:
        if progress_cb:
            progress_cb(0.05, "extracting_audio", elapsed=0)
        audio_path = _extract_audio_for_whisper(input_path, cancel)
        cleanup = True

    try:
        if cancel:
            cancel.raise_if_cancelled()

        device = os.environ.get("VIDEOTOOL_DEVICE", device or "cpu")
        with _Heartbeat(progress_cb, "loading_model", 0.1, cancel, model=model_size):
            model = WhisperModel(model_size, device=device, compute_type="int8")

        if cancel:
            cancel.raise_if_cancelled()

        kwargs: dict = {
            "beam_size": 1,
            "vad_filter": True,
            "condition_on_previous_text": False,
        }
        if language:
            kwargs["language"] = language

        segments, info = model.transcribe(audio_path, **kwargs)
        total_duration = info.duration or 1.0
        lines: list[str] = []
        waiting = _Heartbeat(progress_cb, "transcribing", 0.2, cancel)
        waiting.__enter__()
        first = True
        # 認識できた分から順に書く。完了するまで output_txt には触れず、途中で止まっても
        # ここまでの文字は <output_txt>.partial に残る。
        partial_txt = output_txt + ".partial"
        try:
            with open(partial_txt, "w", encoding="utf-8") as sink:
                for segment in segments:
                    if first:
                        waiting.__exit__(None, None, None)
                        first = False
                    if cancel:
                        cancel.raise_if_cancelled()
                    text = segment.text.strip()
                    sink.write(("\n" if lines else "") + text)
                    sink.flush()
                    lines.append(text)
                    if segment_cb:
                        segment_cb({
                            "start_time": float(segment.start),
                            "end_time": float(segment.end),
                            "text": text,
                        })
                    if progress_cb:
                        ratio = 0.2 + (segment.end / total_duration) * 0.8
                        progress_cb(
                            min(ratio, 0.99),
                            "progress_time",
                            current=f"{segment.end:.1f}",
                            total=f"{total_duration:.1f}",
                        )
        finally:
            if first:
                waiting.__exit__(None, None, None)

        os.replace(partial_txt, output_txt)
        full_text = "\n".join(lines)
        if progress_cb:
            progress_cb(1.0, "progress_done")
        return full_text
    finally:
        if cleanup:
            Path(audio_path).unlink(missing_ok=True)
