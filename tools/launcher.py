"""
インストール済みアプリの起動入口。
Streamlit を立ち上げてブラウザを開く。終了はブラウザ側かプロセス停止で行う。
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

HOME = Path(__file__).resolve().parent.parent
os.environ["VIDEOTOOL_HOME"] = str(HOME)
os.environ["PATH"] = str(HOME / "bin") + os.pathsep + os.environ.get("PATH", "")
if str(HOME) not in sys.path:
    sys.path.insert(0, str(HOME))

os.chdir(HOME)

APP = HOME / "app.py"
HOST = "127.0.0.1"
LOG = HOME / "videotool.log"


def _pick_port(start: int = 8501, end: int = 8510) -> int:
    for port in range(start, end + 1):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind((HOST, port))
            except OSError:
                continue
            return port
    raise RuntimeError(f"{start}-{end} に空きポートがありません")


def _wait_ready(port: int, timeout: float = 60.0) -> None:
    url = f"http://{HOST}:{port}/_stcore/health"
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1) as resp:
                if resp.status == 200:
                    return
        except (urllib.error.URLError, TimeoutError, OSError):
            time.sleep(0.3)
    raise RuntimeError("Streamlit の起動がタイムアウトしました")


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


def _find_running_port(start: int = 8501, end: int = 8510) -> int | None:
    for port in range(start, end + 1):
        try:
            with urllib.request.urlopen(f"http://{HOST}:{port}/_stcore/health", timeout=0.4) as resp:
                if resp.status == 200:
                    return port
        except (urllib.error.URLError, TimeoutError, OSError):
            continue
    return None


def _stop(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=8)
    except subprocess.TimeoutExpired:
        proc.kill()


def main() -> int:
    if not APP.exists():
        _notify_error(f"app.py が見つかりません: {APP}")
        return 1

    from lib.ffmpeg_utils import get_ffmpeg_path

    try:
        get_ffmpeg_path()
    except RuntimeError as exc:
        _notify_error(str(exc))
        return 1

    existing = _find_running_port()
    if existing is not None:
        webbrowser.open(f"http://{HOST}:{existing}")
        return 0

    try:
        port = _pick_port()
    except RuntimeError as exc:
        _notify_error(str(exc))
        return 1

    cmd = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(APP),
        "--server.address",
        HOST,
        "--server.port",
        str(port),
        "--server.headless",
        "true",
        "--browser.gatherUsageStats",
        "false",
        "--global.developmentMode",
        "false",
    ]
    log_fh = LOG.open("a", encoding="utf-8")
    proc = subprocess.Popen(cmd, cwd=str(HOME), stdout=log_fh, stderr=subprocess.STDOUT)
    try:
        _wait_ready(port)
    except Exception as exc:
        proc.terminate()
        _notify_error(str(exc))
        return 1

    url = f"http://{HOST}:{port}"
    webbrowser.open(url)
    try:
        proc.wait()
    except KeyboardInterrupt:
        _stop(proc)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
