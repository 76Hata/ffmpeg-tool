"""処理の中断。ワーカースレッドと ffmpeg プロセスを止める。"""
from __future__ import annotations

import subprocess
import sys
import threading


class CancelledError(RuntimeError):
    """ユーザーが処理を中断した。"""


class JobError(RuntimeError):
    """UI で翻訳する処理エラー。"""

    def __init__(self, key: str, **kwargs: object) -> None:
        self.key = key
        self.kwargs = kwargs
        super().__init__(key)


class CancelToken:
    def __init__(self) -> None:
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None

    def is_cancelled(self) -> bool:
        return self._event.is_set()

    def raise_if_cancelled(self) -> None:
        if self._event.is_set():
            raise CancelledError()

    def attach(self, proc: subprocess.Popen) -> None:
        with self._lock:
            self._proc = proc
            if self._event.is_set():
                _terminate(proc)

    def detach(self) -> None:
        with self._lock:
            self._proc = None

    def cancel(self) -> None:
        self._event.set()
        with self._lock:
            if self._proc is not None:
                _terminate(self._proc)


def _terminate(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
        )
    else:
        proc.terminate()
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        proc.kill()
