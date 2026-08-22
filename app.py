"""VideoTool — デスクトップ UI。サーバもブラウザも使わない。"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from lib.ffmpeg_utils import get_ffmpeg_path
from lib.paths import get_settings_path
from lib.transcriber import DEFAULT_MODEL, MODEL_SIZES, transcribe
from lib.video_processor import AUDIO_FORMATS, SUPPORTED_VIDEO_EXTS, extract_audio, resize_video

STATUS_PENDING = "待機中"
STATUS_PROCESSING = "処理中"
STATUS_DONE = "完了"
STATUS_ERROR = "エラー"

PRESETS = {
    "カスタム": None,
    "1920x1080 (Full HD)": (1920, 1080),
    "1280x720 (HD)": (1280, 720),
    "854x480 (480p)": (854, 480),
    "640x360 (360p)": (640, 360),
}


@dataclass
class FileItem:
    path: str
    name: str
    size_mb: float
    status: str = STATUS_PENDING
    message: str = ""
    elapsed: float = 0.0


def _ensure_home() -> Path:
    home = Path(__file__).resolve().parent
    os.environ.setdefault("VIDEOTOOL_HOME", str(home))
    bin_dir = str(home / "bin")
    os.environ["PATH"] = bin_dir + os.pathsep + os.environ.get("PATH", "")
    os.chdir(home)
    return home


def _format_size(mb: float) -> str:
    if mb >= 1024:
        return f"{mb / 1024:.1f} GB"
    return f"{mb:.1f} MB"


def _format_elapsed(sec: float) -> str:
    if sec <= 0:
        return "-"
    if sec < 60:
        return f"{sec:.1f}s"
    return f"{int(sec // 60)}m {sec % 60:.0f}s"


def open_in_file_manager(path: str) -> None:
    folder = Path(path).expanduser()
    folder.mkdir(parents=True, exist_ok=True)
    target = str(folder.resolve())
    if sys.platform == "win32":
        subprocess.Popen(["explorer", target], close_fds=True)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", target])
    else:
        subprocess.Popen(["xdg-open", target])


def _scan_folder(folder: str) -> list[FileItem]:
    items: list[FileItem] = []
    for p in sorted(Path(folder).iterdir()):
        if p.suffix.lower() in SUPPORTED_VIDEO_EXTS:
            items.append(
                FileItem(path=str(p), name=p.name, size_mb=p.stat().st_size / 1024 / 1024)
            )
    return items


def _read_settings() -> dict:
    path = get_settings_path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_settings(data: dict) -> None:
    path = get_settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


class VideoToolApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("VideoTool")
        self.root.geometry("980x720")
        self.root.minsize(820, 600)
        if sys.platform == "win32":
            self.root.option_add("*Font", ("Yu Gothic UI", 10))

        self.files: list[FileItem] = []
        self.busy = False
        self._loading = True
        self._save_job: str | None = None
        self.last_files_dir = str(Path.home())
        self.last_folder_dir = str(Path.home())
        self.output_var = tk.StringVar(value=str(Path.home() / "ffmpeg-output"))
        self.mode_var = tk.StringVar(value="リサイズ")
        self.preset_var = tk.StringVar(value="1280x720 (HD)")
        self.width_var = tk.IntVar(value=1280)
        self.height_var = tk.IntVar(value=720)
        self.change_fps_var = tk.BooleanVar(value=False)
        self.fps_var = tk.IntVar(value=30)
        self.crf_var = tk.IntVar(value=23)
        self.audio_fmt_var = tk.StringVar(value=AUDIO_FORMATS[0])
        self.bitrate_var = tk.StringVar(value="192k")
        self.model_var = tk.StringVar(value=DEFAULT_MODEL)
        self.lang_var = tk.StringVar(value="ja")
        self.progress_var = tk.DoubleVar(value=0.0)
        self.status_var = tk.StringVar(value="ファイルを追加してください")
        saved = _read_settings()
        self._apply_settings(saved)

        self._build()
        self._on_mode_change()
        if saved.get("geometry"):
            try:
                self.root.geometry(str(saved["geometry"]))
            except tk.TclError:
                pass
        self._check_ffmpeg()
        self._loading = False
        self._bind_setting_traces()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build(self) -> None:
        pad = {"padx": 10, "pady": 6}

        top = ttk.Frame(self.root)
        top.pack(fill="x", **pad)
        ttk.Label(top, text="処理モード").pack(side="left")
        for label in ("リサイズ", "音声抽出", "文字起こし"):
            ttk.Radiobutton(
                top,
                text=label,
                value=label,
                variable=self.mode_var,
                command=self._on_mode_change,
            ).pack(side="left", padx=8)

        self.settings = ttk.LabelFrame(self.root, text="設定")
        self.settings.pack(fill="x", **pad)
        self.resize_frame = ttk.Frame(self.settings)
        self.audio_frame = ttk.Frame(self.settings)
        self.transcribe_frame = ttk.Frame(self.settings)

        row = ttk.Frame(self.resize_frame)
        row.pack(fill="x", padx=8, pady=4)
        ttk.Label(row, text="プリセット").pack(side="left")
        preset_box = ttk.Combobox(
            row,
            textvariable=self.preset_var,
            values=list(PRESETS.keys()),
            state="readonly",
            width=22,
        )
        preset_box.pack(side="left", padx=8)
        preset_box.bind("<<ComboboxSelected>>", lambda _e: self._apply_preset())
        ttk.Label(row, text="幅").pack(side="left")
        ttk.Spinbox(row, from_=2, to=7680, increment=2, textvariable=self.width_var, width=8).pack(
            side="left", padx=4
        )
        ttk.Label(row, text="高さ").pack(side="left")
        ttk.Spinbox(row, from_=2, to=4320, increment=2, textvariable=self.height_var, width=8).pack(
            side="left", padx=4
        )
        row2 = ttk.Frame(self.resize_frame)
        row2.pack(fill="x", padx=8, pady=4)
        ttk.Checkbutton(row2, text="フレームレート変更", variable=self.change_fps_var).pack(side="left")
        ttk.Spinbox(row2, from_=1, to=120, textvariable=self.fps_var, width=6).pack(side="left", padx=8)
        ttk.Label(row2, text="CRF（低いほど高品質）").pack(side="left")
        ttk.Spinbox(row2, from_=0, to=51, textvariable=self.crf_var, width=5).pack(side="left", padx=8)

        arow = ttk.Frame(self.audio_frame)
        arow.pack(fill="x", padx=8, pady=6)
        ttk.Label(arow, text="形式").pack(side="left")
        ttk.Combobox(
            arow, textvariable=self.audio_fmt_var, values=AUDIO_FORMATS, state="readonly", width=8
        ).pack(side="left", padx=8)
        ttk.Label(arow, text="ビットレート").pack(side="left")
        ttk.Combobox(
            arow,
            textvariable=self.bitrate_var,
            values=["96k", "128k", "192k", "256k", "320k"],
            state="readonly",
            width=8,
        ).pack(side="left", padx=8)

        trow = ttk.Frame(self.transcribe_frame)
        trow.pack(fill="x", padx=8, pady=6)
        ttk.Label(trow, text="モデル").pack(side="left")
        ttk.Combobox(
            trow, textvariable=self.model_var, values=MODEL_SIZES, state="readonly", width=12
        ).pack(side="left", padx=8)
        ttk.Label(trow, text="言語（空欄で自動）").pack(side="left")
        ttk.Entry(trow, textvariable=self.lang_var, width=8).pack(side="left", padx=8)

        out = ttk.LabelFrame(self.root, text="出力先フォルダ")
        out.pack(fill="x", **pad)
        ttk.Entry(out, textvariable=self.output_var).pack(
            side="left", fill="x", expand=True, padx=8, pady=6
        )
        ttk.Button(out, text="フォルダを選択", command=self._pick_output).pack(side="left", padx=4)
        ttk.Button(out, text="フォルダを開く", command=self._open_output).pack(side="left", padx=4)

        actions = ttk.Frame(self.root)
        actions.pack(fill="x", **pad)
        ttk.Button(actions, text="ファイルを追加", command=self._add_files).pack(side="left")
        ttk.Button(actions, text="フォルダから追加", command=self._add_folder).pack(side="left", padx=6)
        ttk.Button(actions, text="リストをクリア", command=self._clear_files).pack(side="left")
        self.count_var = tk.StringVar(value="0 件")
        ttk.Label(actions, textvariable=self.count_var).pack(side="right")

        columns = ("no", "name", "size", "status", "message", "elapsed")
        self.tree = ttk.Treeview(self.root, columns=columns, show="headings", height=12)
        headings = {
            "no": ("No.", 50),
            "name": ("ファイル名", 320),
            "size": ("サイズ", 80),
            "status": ("状態", 80),
            "message": ("メッセージ", 260),
            "elapsed": ("処理時間", 80),
        }
        for key, (title, width) in headings.items():
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, anchor="w")
        self.tree.pack(fill="both", expand=True, padx=10, pady=4)

        run = ttk.Frame(self.root)
        run.pack(fill="x", **pad)
        self.start_btn = ttk.Button(run, text="処理開始", command=self._start)
        self.start_btn.pack(side="left")
        ttk.Button(run, text="出力先を開く", command=self._open_output).pack(side="left", padx=8)
        ttk.Progressbar(run, variable=self.progress_var, maximum=100).pack(
            side="left", fill="x", expand=True, padx=8
        )

        ttk.Label(self.root, textvariable=self.status_var).pack(anchor="w", padx=12)
        self.log = tk.Text(self.root, height=8, wrap="word")
        self.log.pack(fill="both", expand=False, padx=10, pady=(0, 10))
        self.log.configure(state="disabled")

    def _check_ffmpeg(self) -> None:
        try:
            get_ffmpeg_path()
        except RuntimeError as exc:
            messagebox.showerror("VideoTool", str(exc))
            self.status_var.set(str(exc))

    def _apply_settings(self, data: dict) -> None:
        output = str(data.get("output_dir") or "").strip()
        if output:
            self.output_var.set(output)
        mode = str(data.get("mode") or "")
        if mode in ("リサイズ", "音声抽出", "文字起こし"):
            self.mode_var.set(mode)
        preset = str(data.get("preset") or "")
        if preset in PRESETS:
            self.preset_var.set(preset)
        if "width" in data:
            self.width_var.set(int(data["width"]))
        if "height" in data:
            self.height_var.set(int(data["height"]))
        if "change_fps" in data:
            self.change_fps_var.set(bool(data["change_fps"]))
        if "fps" in data:
            self.fps_var.set(int(data["fps"]))
        if "crf" in data:
            self.crf_var.set(int(data["crf"]))
        audio_fmt = str(data.get("audio_fmt") or "")
        if audio_fmt in AUDIO_FORMATS:
            self.audio_fmt_var.set(audio_fmt)
        bitrate = str(data.get("bitrate") or "")
        if bitrate:
            self.bitrate_var.set(bitrate)
        model = str(data.get("model") or "")
        if model in MODEL_SIZES:
            self.model_var.set(model)
        if "language" in data:
            self.lang_var.set(str(data.get("language") or ""))
        files_dir = str(data.get("last_files_dir") or "").strip()
        if files_dir and Path(files_dir).is_dir():
            self.last_files_dir = files_dir
        folder_dir = str(data.get("last_folder_dir") or "").strip()
        if folder_dir and Path(folder_dir).is_dir():
            self.last_folder_dir = folder_dir

    def _collect_settings(self) -> dict:
        return {
            "output_dir": self.output_var.get().strip(),
            "mode": self.mode_var.get(),
            "preset": self.preset_var.get(),
            "width": int(self.width_var.get()),
            "height": int(self.height_var.get()),
            "change_fps": bool(self.change_fps_var.get()),
            "fps": int(self.fps_var.get()),
            "crf": int(self.crf_var.get()),
            "audio_fmt": self.audio_fmt_var.get(),
            "bitrate": self.bitrate_var.get(),
            "model": self.model_var.get(),
            "language": self.lang_var.get(),
            "last_files_dir": self.last_files_dir,
            "last_folder_dir": self.last_folder_dir,
            "geometry": self.root.geometry(),
        }

    def _save_settings(self) -> None:
        if self._loading:
            return
        try:
            _write_settings(self._collect_settings())
        except (OSError, tk.TclError, ValueError):
            pass

    def _schedule_save(self, *_args) -> None:
        if self._loading:
            return
        if self._save_job is not None:
            self.root.after_cancel(self._save_job)
        self._save_job = self.root.after(250, self._save_settings)

    def _bind_setting_traces(self) -> None:
        for var in (
            self.output_var,
            self.mode_var,
            self.preset_var,
            self.width_var,
            self.height_var,
            self.change_fps_var,
            self.fps_var,
            self.crf_var,
            self.audio_fmt_var,
            self.bitrate_var,
            self.model_var,
            self.lang_var,
        ):
            var.trace_add("write", self._schedule_save)

    def _on_close(self) -> None:
        if self._save_job is not None:
            self.root.after_cancel(self._save_job)
            self._save_job = None
        self._save_settings()
        self.root.destroy()

    def _on_mode_change(self) -> None:
        for frame in (self.resize_frame, self.audio_frame, self.transcribe_frame):
            frame.pack_forget()
        mode = self.mode_var.get()
        if mode == "リサイズ":
            self.resize_frame.pack(fill="x")
        elif mode == "音声抽出":
            self.audio_frame.pack(fill="x")
        else:
            self.transcribe_frame.pack(fill="x")

    def _apply_preset(self) -> None:
        size = PRESETS.get(self.preset_var.get())
        if size:
            self.width_var.set(size[0])
            self.height_var.set(size[1])

    def _pick_output(self) -> None:
        current = self.output_var.get().strip()
        initial = current if current and Path(current).is_dir() else str(Path.home())
        picked = filedialog.askdirectory(initialdir=initial, title="出力先フォルダ")
        if picked:
            self.output_var.set(picked)
            self._save_settings()

    def _open_output(self) -> None:
        path = self.output_var.get().strip()
        if not path:
            messagebox.showwarning("VideoTool", "出力先フォルダを指定してください")
            return
        try:
            open_in_file_manager(path)
        except OSError as exc:
            messagebox.showerror("VideoTool", f"フォルダを開けませんでした:\n{exc}")

    def _add_files(self) -> None:
        patterns = " ".join(f"*{ext}" for ext in sorted(SUPPORTED_VIDEO_EXTS))
        paths = filedialog.askopenfilenames(
            title="動画ファイルを追加",
            initialdir=self.last_files_dir,
            filetypes=[("動画", patterns), ("すべてのファイル", "*.*")],
        )
        if paths:
            self.last_files_dir = str(Path(paths[0]).parent)
            self._save_settings()
        self._append_paths(paths)

    def _add_folder(self) -> None:
        folder = filedialog.askdirectory(
            title="フォルダから動画を追加",
            initialdir=self.last_folder_dir,
        )
        if not folder:
            return
        self.last_folder_dir = folder
        self._save_settings()
        self._append_items(_scan_folder(folder), empty_msg="このフォルダに対応動画がありません")

    def _append_paths(self, paths: tuple[str, ...] | list[str]) -> None:
        items: list[FileItem] = []
        for raw in paths:
            p = Path(raw)
            if not p.is_file() or p.suffix.lower() not in SUPPORTED_VIDEO_EXTS:
                continue
            items.append(FileItem(path=str(p), name=p.name, size_mb=p.stat().st_size / 1024 / 1024))
        self._append_items(items, empty_msg="追加できる動画がありません")

    def _append_items(self, items: list[FileItem], empty_msg: str) -> None:
        existing = {f.path for f in self.files}
        added = 0
        for item in items:
            if item.path in existing:
                continue
            self.files.append(item)
            added += 1
        self._refresh_table()
        if added:
            self._log(f"{added} 件追加しました")
            self.status_var.set(f"{added} 件追加しました")
        else:
            self.status_var.set(empty_msg)

    def _clear_files(self) -> None:
        if self.busy:
            return
        self.files.clear()
        self._refresh_table()
        self.status_var.set("リストをクリアしました")

    def _refresh_table(self) -> None:
        for row in self.tree.get_children():
            self.tree.delete(row)
        for i, item in enumerate(self.files, start=1):
            self.tree.insert(
                "",
                "end",
                iid=str(i - 1),
                values=(
                    i,
                    item.name,
                    _format_size(item.size_mb),
                    item.status,
                    item.message[:80],
                    _format_elapsed(item.elapsed),
                ),
            )
        self.count_var.set(f"{len(self.files)} 件")

    def _log(self, msg: str) -> None:
        ts = time.strftime("%H:%M:%S")
        self.log.configure(state="normal")
        self.log.insert("end", f"{ts}  {msg}\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _params(self) -> dict:
        mode = self.mode_var.get()
        if mode == "リサイズ":
            return {
                "width": int(self.width_var.get()),
                "height": int(self.height_var.get()),
                "fps": int(self.fps_var.get()) if self.change_fps_var.get() else None,
                "crf": int(self.crf_var.get()),
            }
        if mode == "音声抽出":
            return {"format": self.audio_fmt_var.get(), "bitrate": self.bitrate_var.get()}
        return {"model": self.model_var.get(), "language": self.lang_var.get().strip()}

    def _start(self) -> None:
        if self.busy:
            return
        retry = 0
        for item in self.files:
            if item.status == STATUS_ERROR:
                item.status = STATUS_PENDING
                item.message = ""
                item.elapsed = 0.0
                retry += 1
        pending = [f for f in self.files if f.status == STATUS_PENDING]
        if not pending:
            messagebox.showinfo("VideoTool", "処理待ちのファイルがありません")
            return
        if retry:
            self._refresh_table()
            self._log(f"失敗した {retry} 件を再実行します")
        output_dir = self.output_var.get().strip()
        if not output_dir:
            messagebox.showwarning("VideoTool", "出力先フォルダを指定してください")
            return
        try:
            get_ffmpeg_path()
        except RuntimeError as exc:
            messagebox.showerror("VideoTool", str(exc))
            return
        self.busy = True
        self.start_btn.configure(state="disabled")
        self.progress_var.set(0)
        self.status_var.set("処理を開始します")
        self._save_settings()
        mode = self.mode_var.get()
        params = self._params()
        threading.Thread(
            target=self._run_batch,
            args=(mode, output_dir, params, pending),
            daemon=True,
        ).start()

    def _run_batch(
        self,
        mode: str,
        output_dir: str,
        params: dict,
        pending: list[FileItem],
    ) -> None:
        Path(output_dir).mkdir(parents=True, exist_ok=True)
        total = len(pending)

        def ui(fn) -> None:
            self.root.after(0, fn)

        for idx, item in enumerate(pending):
            item.status = STATUS_PROCESSING
            item.message = "処理中..."
            ui(self._refresh_table)
            start = time.time()

            def progress_cb(ratio: float, msg: str, current=item) -> None:
                overall = (idx + ratio) / total * 100
                ui(lambda r=ratio, m=msg, o=overall, c=current: self._on_progress(c, r, m, o))

            try:
                stem = Path(item.path).stem
                if mode == "リサイズ":
                    out = str(Path(output_dir) / f"{stem}_resized.mp4")
                    resize_video(
                        item.path,
                        out,
                        width=params["width"],
                        height=params["height"],
                        fps=params.get("fps"),
                        crf=params.get("crf", 23),
                        progress_cb=progress_cb,
                    )
                    item.message = Path(out).name
                elif mode == "音声抽出":
                    fmt = params["format"]
                    out = str(Path(output_dir) / f"{stem}.{fmt}")
                    extract_audio(
                        item.path,
                        out,
                        format=fmt,
                        bitrate=params.get("bitrate", "192k"),
                        progress_cb=progress_cb,
                    )
                    item.message = Path(out).name
                else:
                    out = str(Path(output_dir) / f"{stem}.txt")
                    transcribe(
                        item.path,
                        out,
                        model_size=params["model"],
                        language=params.get("language") or None,
                        progress_cb=progress_cb,
                    )
                    item.message = Path(out).name
                item.status = STATUS_DONE
                item.elapsed = time.time() - start
                ui(lambda n=item.name, m=item.message, e=item.elapsed: self._log(
                    f"[完了] {n} → {m} ({_format_elapsed(e)})"
                ))
            except Exception as exc:
                item.status = STATUS_ERROR
                item.elapsed = time.time() - start
                item.message = str(exc)[:80]
                ui(lambda n=item.name, e=exc: self._log(f"[エラー] {n}: {e}"))
            ui(self._refresh_table)

        def done() -> None:
            self.busy = False
            self.start_btn.configure(state="normal")
            self.progress_var.set(100)
            self.status_var.set("処理が完了しました")
            self._log("全ファイルの処理が完了しました")

        ui(done)

    def _on_progress(self, item: FileItem, ratio: float, msg: str, overall: float) -> None:
        item.message = msg
        self.progress_var.set(overall)
        self.status_var.set(f"{item.name}: {msg}")
        self._refresh_table()


def main() -> None:
    _ensure_home()
    if sys.platform == "win32":
        try:
            from ctypes import windll

            windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    root.lift()
    root.attributes("-topmost", True)
    root.after(400, lambda: root.attributes("-topmost", False))
    VideoToolApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
