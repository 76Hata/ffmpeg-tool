"""
インストール済み / 開発時の起動入口。
デスクトップウィンドウを開く。HTTP サーバもブラウザも使わない。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

HOME = Path(__file__).resolve().parent.parent
os.environ["VIDEOTOOL_HOME"] = str(HOME)
os.environ["PATH"] = str(HOME / "bin") + os.pathsep + os.environ.get("PATH", "")
if str(HOME) not in sys.path:
    sys.path.insert(0, str(HOME))
os.chdir(HOME)

LOG = HOME / "videotool.log"


def _ensure_stdio() -> None:
    """pythonw では stdout/stderr が None になり、文字起こしが黙って止まる。"""
    log_handle = None
    if sys.stdout is None or sys.stderr is None:
        log_handle = open(LOG, "a", encoding="utf-8")
    if sys.stdout is None:
        sys.stdout = log_handle
    if sys.stderr is None:
        sys.stderr = log_handle


_ensure_stdio()


def _notify_error(message: str) -> None:
    LOG.write_text(message, encoding="utf-8")
    try:
        import tkinter
        from tkinter import messagebox

        root = tkinter.Tk()
        root.withdraw()
        messagebox.showerror("VideoTool", message)
        root.destroy()
    except Exception:
        print(message, file=sys.stderr)


def main() -> int:
    try:
        return _run()
    except Exception:
        import traceback

        _notify_error(traceback.format_exc())
        return 1


def _fetch_ffmpeg_with_ui() -> None:
    import tkinter

    splash = tkinter.Tk()
    splash.title("VideoTool")
    splash.geometry("360x90")
    splash.resizable(False, False)
    tkinter.Label(splash, text="Downloading ffmpeg...").pack(pady=28)
    splash.update()
    try:
        from tools.fetch_ffmpeg import fetch_ffmpeg

        fetch_ffmpeg(HOME)
    finally:
        splash.destroy()


def _run() -> int:
    app = HOME / "app.py"
    if not app.exists():
        _notify_error(f"app.py が見つかりません: {app}")
        return 1

    from lib.ffmpeg_utils import get_ffmpeg_path

    try:
        get_ffmpeg_path()
    except RuntimeError:
        _fetch_ffmpeg_with_ui()
        try:
            get_ffmpeg_path()
        except RuntimeError as exc:
            _notify_error(str(exc))
            return 1

    from app import main as run_app

    run_app()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
