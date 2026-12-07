"""VideoTool — デスクトップ UI。サーバもブラウザも使わない。"""
from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser
from dataclasses import dataclass, field
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from lib.cancel import CancelToken, CancelledError, JobError
from lib.ffmpeg_utils import get_ffmpeg_path, has_audio_stream
from lib.i18n import (
    AUTHOR_LINKS,
    LANG_EN,
    LANG_JA,
    MODE_EXTRACT,
    MODE_RESIZE,
    MODE_TRANSCRIBE,
    MODE_SLIDES,
    MODES,
    PRESET_KEYS,
    PRESET_SIZES,
    STATUS_CANCELLED,
    STATUS_DONE,
    STATUS_ERROR,
    STATUS_PENDING,
    STATUS_PROCESSING,
    mode_label,
    normalize_mode,
    normalize_preset,
    normalize_status,
    normalize_ui_lang,
    preset_from_label,
    preset_label,
    status_label,
    t,
)
from lib.lecture.workspace import partial_dir_for
from lib.paths import get_settings_path
from lib.transcriber import DEFAULT_MODEL, MODEL_SIZES, transcribe
from lib.version import app_title, app_version
from lib.video_processor import AUDIO_FORMATS, SUPPORTED_VIDEO_EXTS, extract_audio, resize_video


@dataclass
class FileItem:
    path: str
    name: str
    size_mb: float
    status: str = STATUS_PENDING
    message: str = ""
    message_key: str = ""
    message_kwargs: dict = field(default_factory=dict)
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


SLIDE_THRESHOLDS = ("0.30", "0.15", "0.10", "0.05", "0.02", "0.01")
SLIDE_THRESHOLD_DEFAULT = "0.05"
OUTPUT_RESOLUTIONS = ("original", "1920x1080", "1280x720", "960x540", "640x360")
SLIDE_SENSITIVITY = {
    LANG_JA: ("低い", "現行の暫定設定", "やや高い", "高い", "非常に高い", "微小な変化も検出対象"),
    LANG_EN: ("Low", "Previous provisional setting", "Moderately high", "High", "Very high", "Detect subtle changes"),
}


def _threshold_value(value: object) -> str:
    try:
        formatted = f"{float(value):.2f}"
        if float(value) == float(formatted) and formatted in SLIDE_THRESHOLDS:
            return formatted
    except (TypeError, ValueError, OverflowError):
        pass
    return SLIDE_THRESHOLD_DEFAULT


class VideoToolApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.version = app_version()
        self.root.title(app_title(self.version))
        self.root.geometry("980x780")
        self.root.minsize(820, 640)
        if sys.platform == "win32":
            self.root.option_add("*Font", ("Yu Gothic UI", 10))

        self.files: list[FileItem] = []
        self.busy = False
        self._closed = False
        self._job_id = 0
        self._cancel_token: CancelToken | None = None
        self._ui_queue: queue.Queue = queue.Queue()
        self._pending_progress = None
        self._poll_job: str | None = None
        self._updating_ui = False
        self._loading = True
        self._save_job: str | None = None
        self.ui_lang = LANG_EN
        self.preset_key = "1280x720"
        self.last_files_dir = str(Path.home())
        self.last_folder_dir = str(Path.home())
        self.output_var = tk.StringVar(value=str(Path.home() / "ffmpeg-output"))
        self.mode_var = tk.StringVar(value=MODE_RESIZE)
        self.preset_display = tk.StringVar()
        self.ui_lang_display = tk.StringVar()
        self.width_var = tk.IntVar(value=1280)
        self.height_var = tk.IntVar(value=720)
        self.change_fps_var = tk.BooleanVar(value=False)
        self.fps_var = tk.IntVar(value=30)
        self.crf_var = tk.IntVar(value=23)
        self.audio_fmt_var = tk.StringVar(value=AUDIO_FORMATS[0])
        self.bitrate_var = tk.StringVar(value="192k")
        self.model_var = tk.StringVar(value=DEFAULT_MODEL)
        self.lang_var = tk.StringVar(value="ja")
        self.timestamp_json_var = tk.BooleanVar(value=False)
        self.capture_slides_var = tk.BooleanVar(value=False)
        self.also_transcribe_var = tk.BooleanVar(value=True)
        self.output_resolution_var = tk.StringVar(value="original")
        self.output_resolution_display = tk.StringVar()
        self.scene_threshold_var = tk.StringVar(value=SLIDE_THRESHOLD_DEFAULT)
        self.scene_threshold_display = tk.StringVar()
        self.progress_var = tk.DoubleVar(value=0.0)
        self.status_var = tk.StringVar()
        self.count_var = tk.StringVar()
        saved = _read_settings()
        self._apply_settings(saved)

        self._build()
        self._apply_ui_text()
        self._on_mode_change()
        if saved.get("geometry"):
            try:
                self.root.geometry(str(saved["geometry"]))
            except tk.TclError:
                pass
        self._fit_to_screen()
        self._check_ffmpeg()
        self._loading = False
        self._bind_setting_traces()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._poll_ui()

    def _(self, key: str, **kwargs) -> str:
        return t(self.ui_lang, key, **kwargs)

    def _work_area(self) -> tuple[int, int, int, int]:
        """タスクバーを除いた作業領域 (left, top, width, height)。"""
        if sys.platform == "win32":
            try:
                from ctypes import byref, windll, wintypes

                rect = wintypes.RECT()
                if windll.user32.SystemParametersInfoW(0x0030, 0, byref(rect), 0):
                    return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top
            except Exception:
                pass
        return 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()

    def _fit_to_screen(self) -> None:
        self.root.update_idletasks()
        left, top, work_w, work_h = self._work_area()
        title = max(0, self.root.winfo_rooty() - self.root.winfo_y())
        border = max(0, self.root.winfo_rootx() - self.root.winfo_x())
        extra_w = max(border * 2, 16)
        extra_h = max(title + border, 48)
        max_w = max(640, work_w - extra_w)
        max_h = max(480, work_h - extra_h)
        req_w = min(max(self.root.winfo_reqwidth(), 820), max_w)
        req_h = min(max(self.root.winfo_reqheight(), 560), max_h)
        cur_w = self.root.winfo_width()
        cur_h = self.root.winfo_height()
        if cur_w <= 1:
            cur_w = req_w
        if cur_h <= 1:
            cur_h = req_h
        w = min(max(cur_w, req_w), max_w)
        h = min(max(cur_h, req_h), max_h)
        x = self.root.winfo_x()
        y = self.root.winfo_y()
        if x < left:
            x = left
        if y < top:
            y = top
        if x + w + extra_w > left + work_w:
            x = left + work_w - w - extra_w
        if y + h + extra_h > top + work_h:
            y = top + work_h - h - extra_h
        x = max(left, x)
        y = max(top, y)
        self.root.minsize(min(820, max_w), min(520, max_h))
        self.root.geometry(f"{w}x{h}+{x}+{y}")

    def _build(self) -> None:
        pad = {"padx": 10, "pady": 6}

        menubar = tk.Menu(self.root)
        self.menu_app = tk.Menu(menubar, tearoff=0)
        # Windows の menubar cascade は entryconfigure(..., label=) を受け付けない
        self.menu_app.add_command(label="About", command=self._show_author)
        menubar.add_cascade(label="VideoTool", menu=self.menu_app)
        self.root.config(menu=menubar)

        footer = ttk.Frame(self.root)
        footer.pack(side="bottom", fill="x")
        run = ttk.Frame(footer)
        run.pack(fill="x", **pad)
        self.start_btn = ttk.Button(run, command=self._start)
        self.start_btn.pack(side="left")
        self.cancel_btn = ttk.Button(run, command=self._cancel, state="disabled")
        self.cancel_btn.pack(side="left", padx=8)
        self.btn_open_out_main = ttk.Button(run, command=self._open_output)
        self.btn_open_out_main.pack(side="left", padx=8)
        self.progressbar = ttk.Progressbar(
            run, variable=self.progress_var, maximum=100, mode="determinate"
        )
        self.progressbar.pack(side="left", fill="x", expand=True, padx=8)
        ttk.Label(footer, textvariable=self.status_var).pack(anchor="w", padx=12)
        self.log = tk.Text(footer, height=5, wrap="word")
        self.log.pack(fill="x", padx=10, pady=(0, 10))
        self.log.configure(state="disabled")

        chrome = ttk.Frame(self.root)
        chrome.pack(fill="x", **pad)
        self.lbl_ui_lang = ttk.Label(chrome)
        self.lbl_ui_lang.pack(side="right")
        self.ui_lang_box = ttk.Combobox(
            chrome,
            textvariable=self.ui_lang_display,
            state="readonly",
            width=10,
        )
        self.ui_lang_box.pack(side="right", padx=(0, 8))
        self.ui_lang_box.bind("<<ComboboxSelected>>", self._on_ui_lang_change)
        self.btn_author = ttk.Button(chrome, command=self._show_author)
        self.btn_author.pack(side="right", padx=8)

        top = ttk.Frame(self.root)
        top.pack(fill="x", **pad)
        self.lbl_mode = ttk.Label(top)
        self.lbl_mode.pack(side="left")
        self.mode_buttons: dict[str, ttk.Radiobutton] = {}
        for mode in MODES:
            btn = ttk.Radiobutton(
                top,
                value=mode,
                variable=self.mode_var,
                command=self._on_mode_change,
            )
            btn.pack(side="left", padx=8)
            self.mode_buttons[mode] = btn

        self.settings = ttk.LabelFrame(self.root)
        self.settings.pack(fill="x", **pad)
        self.resize_frame = ttk.Frame(self.settings)
        self.audio_frame = ttk.Frame(self.settings)
        self.transcribe_frame = ttk.Frame(self.settings)

        row = ttk.Frame(self.resize_frame)
        row.pack(fill="x", padx=8, pady=4)
        self.lbl_preset = ttk.Label(row)
        self.lbl_preset.pack(side="left")
        self.preset_box = ttk.Combobox(
            row,
            textvariable=self.preset_display,
            state="readonly",
            width=22,
        )
        self.preset_box.pack(side="left", padx=8)
        self.preset_box.bind("<<ComboboxSelected>>", lambda _e: self._apply_preset())
        self.lbl_width = ttk.Label(row)
        self.lbl_width.pack(side="left")
        ttk.Spinbox(row, from_=2, to=7680, increment=2, textvariable=self.width_var, width=8).pack(
            side="left", padx=4
        )
        self.lbl_height = ttk.Label(row)
        self.lbl_height.pack(side="left")
        ttk.Spinbox(row, from_=2, to=4320, increment=2, textvariable=self.height_var, width=8).pack(
            side="left", padx=4
        )
        row2 = ttk.Frame(self.resize_frame)
        row2.pack(fill="x", padx=8, pady=4)
        self.chk_fps = ttk.Checkbutton(row2, variable=self.change_fps_var)
        self.chk_fps.pack(side="left")
        ttk.Spinbox(row2, from_=1, to=120, textvariable=self.fps_var, width=6).pack(side="left", padx=8)
        self.lbl_crf = ttk.Label(row2)
        self.lbl_crf.pack(side="left")
        ttk.Spinbox(row2, from_=0, to=51, textvariable=self.crf_var, width=5).pack(side="left", padx=8)

        arow = ttk.Frame(self.audio_frame)
        arow.pack(fill="x", padx=8, pady=6)
        self.lbl_format = ttk.Label(arow)
        self.lbl_format.pack(side="left")
        ttk.Combobox(
            arow, textvariable=self.audio_fmt_var, values=AUDIO_FORMATS, state="readonly", width=8
        ).pack(side="left", padx=8)
        self.lbl_bitrate = ttk.Label(arow)
        self.lbl_bitrate.pack(side="left")
        ttk.Combobox(
            arow,
            textvariable=self.bitrate_var,
            values=["96k", "128k", "192k", "256k", "320k"],
            state="readonly",
            width=8,
        ).pack(side="left", padx=8)

        trow = ttk.Frame(self.transcribe_frame)
        trow.pack(fill="x", padx=8, pady=6)
        self.lbl_model = ttk.Label(trow)
        self.lbl_model.pack(side="left")
        self.model_box = ttk.Combobox(
            trow, textvariable=self.model_var, values=MODEL_SIZES, state="readonly", width=12
        )
        self.model_box.pack(side="left", padx=8)
        self.lbl_whisper_lang = ttk.Label(trow)
        self.lbl_whisper_lang.pack(side="left")
        self.language_entry = ttk.Entry(trow, textvariable=self.lang_var, width=8)
        self.language_entry.pack(side="left", padx=8)

        extra = ttk.Frame(self.transcribe_frame)
        extra.pack(fill="x", padx=8, pady=4)
        self.chk_timestamp_json = ttk.Checkbutton(extra, variable=self.timestamp_json_var)
        self.chk_timestamp_json.pack(side="left", padx=(0, 12))
        self.chk_also_transcribe = ttk.Checkbutton(
            extra, variable=self.also_transcribe_var, command=self._update_transcribe_controls
        )

        self.threshold_row = ttk.Frame(self.transcribe_frame)
        self.lbl_scene_threshold = ttk.Label(self.threshold_row)
        self.lbl_scene_threshold.pack(side="left")
        self.scene_threshold_box = ttk.Combobox(
            self.threshold_row, textvariable=self.scene_threshold_display,
            state="readonly", width=32,
        )
        self.scene_threshold_box.pack(side="left", padx=8)
        self.scene_threshold_box.bind("<<ComboboxSelected>>", self._on_threshold_selected)

        self.output_resolution_row = ttk.Frame(self.transcribe_frame)
        self.lbl_output_resolution = ttk.Label(self.output_resolution_row)
        self.lbl_output_resolution.pack(side="left")
        self.output_resolution_box = ttk.Combobox(
            self.output_resolution_row, textvariable=self.output_resolution_display,
            state="readonly", width=20,
        )
        self.output_resolution_box.pack(side="left", padx=8)
        self.output_resolution_box.bind("<<ComboboxSelected>>", self._on_output_resolution_selected)

        self.out_frame = ttk.LabelFrame(self.root)
        self.out_frame.pack(fill="x", **pad)
        ttk.Entry(self.out_frame, textvariable=self.output_var).pack(
            side="left", fill="x", expand=True, padx=8, pady=6
        )
        self.btn_pick_out = ttk.Button(self.out_frame, command=self._pick_output)
        self.btn_pick_out.pack(side="left", padx=4)
        self.btn_open_out = ttk.Button(self.out_frame, command=self._open_output)
        self.btn_open_out.pack(side="left", padx=4)

        actions = ttk.Frame(self.root)
        actions.pack(fill="x", **pad)
        self.btn_add_files = ttk.Button(actions, command=self._add_files)
        self.btn_add_files.pack(side="left")
        self.btn_add_folder = ttk.Button(actions, command=self._add_folder)
        self.btn_add_folder.pack(side="left", padx=6)
        self.btn_remove_files = ttk.Button(actions, command=self._remove_selected_files)
        self.btn_remove_files.pack(side="left", padx=(0, 6))
        self.btn_clear = ttk.Button(actions, command=self._clear_files)
        self.btn_clear.pack(side="left")
        ttk.Label(actions, textvariable=self.count_var).pack(side="right")

        columns = ("no", "name", "size", "status", "message", "elapsed")
        self.tree = ttk.Treeview(self.root, columns=columns, show="headings", height=8)
        self.tree_widths = {
            "no": 50,
            "name": 320,
            "size": 80,
            "status": 80,
            "message": 260,
            "elapsed": 80,
        }
        for key, width in self.tree_widths.items():
            self.tree.column(key, width=width, anchor="w")
        self.tree.pack(fill="both", expand=True, padx=10, pady=4)

    def _apply_ui_text(self) -> None:
        self._updating_ui = True
        try:
            self._apply_ui_text_body()
        finally:
            self._updating_ui = False

    def _apply_ui_text_body(self) -> None:
        lang = self.ui_lang
        self.menu_app.entryconfigure(0, label=self._("author"))
        self.btn_author.configure(text=self._("author"))
        self.lbl_ui_lang.configure(text=self._("ui_language"))
        self.ui_lang_box.configure(values=(self._("ui_ja"), self._("ui_en")))
        self.ui_lang_display.set(self._("ui_ja") if lang == LANG_JA else self._("ui_en"))
        self.lbl_mode.configure(text=self._("process_mode"))
        for mode, btn in self.mode_buttons.items():
            btn.configure(text=mode_label(lang, mode))
        self.settings.configure(text=self._("settings"))
        self.lbl_preset.configure(text=self._("preset"))
        self.preset_box.configure(values=[preset_label(lang, key) for key in PRESET_KEYS])
        self.preset_display.set(preset_label(lang, self.preset_key))
        self.lbl_width.configure(text=self._("width"))
        self.lbl_height.configure(text=self._("height"))
        self.chk_fps.configure(text=self._("change_fps"))
        self.lbl_crf.configure(text=self._("crf"))
        self.lbl_format.configure(text=self._("format"))
        self.lbl_bitrate.configure(text=self._("bitrate"))
        self.lbl_model.configure(text=self._("model"))
        self.lbl_whisper_lang.configure(text=self._("whisper_lang"))
        self.chk_timestamp_json.configure(text=self._("timestamp_json"))
        self.chk_also_transcribe.configure(text=self._("also_transcribe"))
        self.lbl_scene_threshold.configure(text="検出閾値" if lang == LANG_JA else "Detection threshold")
        self._update_threshold_labels()
        self.lbl_output_resolution.configure(text="出力画像の解像度" if lang == LANG_JA else "Output image resolution")
        self._update_output_resolution_labels()
        self.out_frame.configure(text=self._("output_folder"))
        self.btn_pick_out.configure(text=self._("pick_folder"))
        self.btn_open_out.configure(text=self._("open_folder"))
        self.btn_add_files.configure(text=self._("add_files"))
        self.btn_add_folder.configure(text=self._("add_folder"))
        self.btn_clear.configure(text=self._("clear_list"))
        self.btn_remove_files.configure(text="ファイルを削除" if lang == LANG_JA else "Remove files")
        headings = {
            "no": "col_no",
            "name": "col_name",
            "size": "col_size",
            "status": "col_status",
            "message": "col_message",
            "elapsed": "col_elapsed",
        }
        for key, text_key in headings.items():
            self.tree.heading(key, text=self._(text_key))
        self.start_btn.configure(text=self._("start"))
        self.cancel_btn.configure(text=self._("cancel"))
        self.btn_open_out_main.configure(text=self._("open_output"))
        if self.busy and self._cancel_token and self._cancel_token.is_cancelled():
            self.status_var.set(self._("cancelling"))
        elif self.busy:
            current = next(
                (f for f in self.files if normalize_status(f.status) == STATUS_PROCESSING),
                None,
            )
            if current:
                self.status_var.set(
                    self._("progress_status", name=current.name, msg=self._item_message(current))
                )
        elif not self.files and self.status_var.get() in ("", t(LANG_JA, "need_files"), t(LANG_EN, "need_files")):
            self.status_var.set(self._("need_files"))
        self.count_var.set(self._("count", n=len(self.files)))
        self._refresh_table()

    def _on_ui_lang_change(self, _event=None) -> None:
        if self._updating_ui:
            return
        selected = self.ui_lang_display.get()
        self.ui_lang = LANG_EN if selected == t(LANG_EN, "ui_en") or selected == "English" else LANG_JA
        self._apply_ui_text()
        self._save_settings()

    def _show_author(self) -> None:
        win = tk.Toplevel(self.root)
        win.title(self._("author_title"))
        win.resizable(False, False)
        win.transient(self.root)
        frame = ttk.Frame(win, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=self._("author_title"), font=("", 12, "bold")).pack(anchor="w")
        if self.version:
            ttk.Label(frame, text=self._("version", version=self.version)).pack(anchor="w", pady=(8, 0))
        ttk.Label(frame, text=self._("created_by")).pack(anchor="w", pady=(8, 12))
        ttk.Label(frame, text=self._("github")).pack(anchor="w")
        for label, url in AUTHOR_LINKS:
            link = ttk.Label(frame, text=f"{label}  {url}", foreground="#0b57d0", cursor="hand2")
            link.pack(anchor="w", pady=2)
            link.bind("<Button-1>", lambda _e, target=url: webbrowser.open(target))
        ttk.Label(frame, text=self._("license")).pack(anchor="w", pady=(12, 0))
        ttk.Button(frame, text=self._("close"), command=win.destroy).pack(anchor="e", pady=(16, 0))
        win.grab_set()

    def _check_ffmpeg(self) -> None:
        try:
            get_ffmpeg_path()
        except RuntimeError as exc:
            messagebox.showerror("VideoTool", str(exc))
            self.status_var.set(str(exc))

    @staticmethod
    def _try_set_int(var: tk.IntVar, value: object, present: bool) -> None:
        if not present:
            return
        try:
            var.set(int(value))
        except (TypeError, ValueError, tk.TclError):
            pass

    def _apply_settings(self, data: dict) -> None:
        self.ui_lang = normalize_ui_lang(str(data.get("ui_lang") or LANG_EN))
        output = str(data.get("output_dir") or "").strip()
        if output:
            self.output_var.set(output)
        self.mode_var.set(normalize_mode(str(data.get("mode") or "")))
        self.preset_key = normalize_preset(str(data.get("preset") or ""))
        self._try_set_int(self.width_var, data.get("width"), "width" in data)
        self._try_set_int(self.height_var, data.get("height"), "height" in data)
        if "change_fps" in data:
            self.change_fps_var.set(bool(data["change_fps"]))
        self._try_set_int(self.fps_var, data.get("fps"), "fps" in data)
        self._try_set_int(self.crf_var, data.get("crf"), "crf" in data)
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
        self.timestamp_json_var.set(bool(data.get("timestamp_json", False)))
        self.capture_slides_var.set(bool(data.get("capture_slides", False)))
        self.scene_threshold_var.set(_threshold_value(data.get("scene_threshold")))
        resolution = data.get("output_resolution", "original")
        self.output_resolution_var.set(resolution if resolution in OUTPUT_RESOLUTIONS else "original")
        files_dir = str(data.get("last_files_dir") or "").strip()
        if files_dir and Path(files_dir).is_dir():
            self.last_files_dir = files_dir
        folder_dir = str(data.get("last_folder_dir") or "").strip()
        if folder_dir and Path(folder_dir).is_dir():
            self.last_folder_dir = folder_dir

    def _collect_settings(self) -> dict:
        return {
            "ui_lang": self.ui_lang,
            "output_dir": self.output_var.get().strip(),
            "mode": normalize_mode(self.mode_var.get()),
            "preset": self.preset_key,
            "width": int(self.width_var.get()),
            "height": int(self.height_var.get()),
            "change_fps": bool(self.change_fps_var.get()),
            "fps": int(self.fps_var.get()),
            "crf": int(self.crf_var.get()),
            "audio_fmt": self.audio_fmt_var.get(),
            "bitrate": self.bitrate_var.get(),
            "model": self.model_var.get(),
            "language": self.lang_var.get(),
            "timestamp_json": bool(self.timestamp_json_var.get()),
            "capture_slides": bool(self.capture_slides_var.get()),
            "scene_threshold": float(_threshold_value(self.scene_threshold_var.get())),
            "output_resolution": self.output_resolution_var.get(),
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
            self.width_var,
            self.height_var,
            self.change_fps_var,
            self.fps_var,
            self.crf_var,
            self.audio_fmt_var,
            self.bitrate_var,
            self.model_var,
            self.lang_var,
            self.timestamp_json_var,
            self.capture_slides_var,
            self.scene_threshold_var,
            self.output_resolution_var,
        ):
            var.trace_add("write", self._schedule_save)

    def _on_close(self) -> None:
        self._closed = True
        if self._cancel_token:
            self._cancel_token.cancel()
        if self._save_job is not None:
            self.root.after_cancel(self._save_job)
            self._save_job = None
        if self._poll_job is not None:
            try:
                self.root.after_cancel(self._poll_job)
            except tk.TclError:
                pass
            self._poll_job = None
        self._save_settings()
        self.root.destroy()

    def _dispatch_ui(self, fn, *, progress: bool = False) -> None:
        if self._closed:
            return
        if progress:
            self._pending_progress = fn
            return
        self._ui_queue.put(fn)

    def _run_ui_fn(self, fn) -> None:
        try:
            fn()
        except Exception:
            try:
                import traceback

                home = Path(os.environ.get("VIDEOTOOL_HOME", Path(__file__).resolve().parent))
                with (home / "videotool.log").open("a", encoding="utf-8") as fh:
                    fh.write(traceback.format_exc() + "\n")
            except Exception:
                pass

    def _poll_ui(self) -> None:
        if self._closed:
            return
        prog = self._pending_progress
        self._pending_progress = None
        if prog is not None:
            self._run_ui_fn(prog)
        try:
            while True:
                fn = self._ui_queue.get_nowait()
                self._run_ui_fn(fn)
        except queue.Empty:
            pass
        try:
            self._poll_job = self.root.after(50, self._poll_ui)
        except tk.TclError:
            self._poll_job = None

    def _item_message(self, item: FileItem) -> str:
        if item.message_key:
            return self._(item.message_key, **item.message_kwargs)
        return item.message

    def _on_mode_change(self) -> None:
        for frame in (self.resize_frame, self.audio_frame, self.transcribe_frame):
            frame.pack_forget()
        mode = normalize_mode(self.mode_var.get())
        if mode == MODE_RESIZE:
            self.resize_frame.pack(fill="x")
        elif mode == MODE_EXTRACT:
            self.audio_frame.pack(fill="x")
        else:
            self.transcribe_frame.pack(fill="x")
            self.chk_timestamp_json.pack_forget()
            self.chk_also_transcribe.pack_forget()
            self.threshold_row.pack_forget()
            self.output_resolution_row.pack_forget()
            if mode == MODE_SLIDES:
                self.chk_also_transcribe.pack(side="left")
                self.threshold_row.pack(fill="x", padx=8, pady=4)
                self.output_resolution_row.pack(fill="x", padx=8, pady=4)
            else:
                self.chk_timestamp_json.pack(side="left", padx=(0, 12))
            self._update_transcribe_controls()

    def _update_threshold_labels(self) -> None:
        labels = tuple(
            f"{value} - {description}"
            for value, description in zip(SLIDE_THRESHOLDS, SLIDE_SENSITIVITY[self.ui_lang])
        )
        self.scene_threshold_box.configure(values=labels)
        index = SLIDE_THRESHOLDS.index(_threshold_value(self.scene_threshold_var.get()))
        self.scene_threshold_box.current(index)

    def _on_threshold_selected(self, _event=None) -> None:
        index = self.scene_threshold_box.current()
        if 0 <= index < len(SLIDE_THRESHOLDS):
            self.scene_threshold_var.set(SLIDE_THRESHOLDS[index])

    def _update_output_resolution_labels(self) -> None:
        labels = (("オリジナル" if self.ui_lang == LANG_JA else "Original"),
                  "1920 × 1080", "1280 × 720", "960 × 540", "640 × 360")
        self.output_resolution_box.configure(values=labels)
        value = self.output_resolution_var.get()
        self.output_resolution_box.current(OUTPUT_RESOLUTIONS.index(value) if value in OUTPUT_RESOLUTIONS else 0)

    def _on_output_resolution_selected(self, _event=None) -> None:
        index = self.output_resolution_box.current()
        if 0 <= index < len(OUTPUT_RESOLUTIONS):
            self.output_resolution_var.set(OUTPUT_RESOLUTIONS[index])

    def _update_transcribe_controls(self) -> None:
        enabled = normalize_mode(self.mode_var.get()) != MODE_SLIDES or self.also_transcribe_var.get()
        self.model_box.configure(state="readonly" if enabled else "disabled")
        self.language_entry.configure(state="normal" if enabled else "disabled")

    def _apply_preset(self) -> None:
        if self._updating_ui:
            return
        self.preset_key = preset_from_label(self.ui_lang, self.preset_display.get())
        size = PRESET_SIZES.get(self.preset_key)
        if size:
            self.width_var.set(size[0])
            self.height_var.set(size[1])
        self._save_settings()

    def _pick_output(self) -> None:
        current = self.output_var.get().strip()
        initial = current if current and Path(current).is_dir() else str(Path.home())
        picked = filedialog.askdirectory(initialdir=initial, title=self._("pick_output_title"))
        if picked:
            self.output_var.set(picked)
            self._save_settings()

    def _open_output(self) -> None:
        path = self.output_var.get().strip()
        if not path:
            messagebox.showwarning("VideoTool", self._("need_output"))
            return
        try:
            open_in_file_manager(path)
        except OSError as exc:
            messagebox.showerror("VideoTool", self._("open_failed", err=exc))

    def _add_files(self) -> None:
        patterns = " ".join(f"*{ext}" for ext in sorted(SUPPORTED_VIDEO_EXTS))
        paths = filedialog.askopenfilenames(
            title=self._("add_files_title"),
            initialdir=self.last_files_dir,
            filetypes=[(self._("videos"), patterns), (self._("all_files"), "*.*")],
        )
        if paths:
            self.last_files_dir = str(Path(paths[0]).parent)
            self._save_settings()
        self._append_paths(paths)

    def _add_folder(self) -> None:
        folder = filedialog.askdirectory(
            title=self._("add_folder_title"),
            initialdir=self.last_folder_dir,
        )
        if not folder:
            return
        self.last_folder_dir = folder
        self._save_settings()
        self._append_items(_scan_folder(folder), empty_key="no_folder_videos")

    def _append_paths(self, paths: tuple[str, ...] | list[str]) -> None:
        items: list[FileItem] = []
        for raw in paths:
            p = Path(raw)
            if not p.is_file() or p.suffix.lower() not in SUPPORTED_VIDEO_EXTS:
                continue
            items.append(FileItem(path=str(p), name=p.name, size_mb=p.stat().st_size / 1024 / 1024))
        self._append_items(items, empty_key="no_videos")

    def _append_items(self, items: list[FileItem], empty_key: str) -> None:
        existing = {f.path for f in self.files}
        added = 0
        for item in items:
            if item.path in existing:
                continue
            self.files.append(item)
            added += 1
        self._refresh_table()
        if added:
            self._log(self._("added", n=added))
            self.status_var.set(self._("added", n=added))
        else:
            self.status_var.set(self._(empty_key))

    def _remove_selected_files(self) -> None:
        if self.busy:
            return
        selected = {int(iid) for iid in self.tree.selection()}
        if selected:
            self.files = [item for index, item in enumerate(self.files) if index not in selected]
            self._refresh_table()

    def _clear_files(self) -> None:
        if self.busy:
            return
        self.files.clear()
        self._refresh_table()
        self.status_var.set(self._("cleared"))

    def _row_values(self, index: int, item: FileItem) -> tuple:
        return (
            index + 1,
            item.name,
            _format_size(item.size_mb),
            status_label(self.ui_lang, item.status),
            self._item_message(item)[:80],
            _format_elapsed(item.elapsed),
        )

    def _refresh_table(self) -> None:
        for row in self.tree.get_children():
            self.tree.delete(row)
        for i, item in enumerate(self.files):
            self.tree.insert("", "end", iid=str(i), values=self._row_values(i, item))
        self.count_var.set(self._("count", n=len(self.files)))

    def _refresh_row(self, item: FileItem) -> None:
        try:
            index = self.files.index(item)
        except ValueError:
            return
        iid = str(index)
        values = self._row_values(index, item)
        if self.tree.exists(iid):
            self.tree.item(iid, values=values)
        else:
            self._refresh_table()

    def _log(self, msg: str) -> None:
        ts = time.strftime("%H:%M:%S")
        self.log.configure(state="normal")
        self.log.insert("end", f"{ts}  {msg}\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _params(self) -> dict:
        mode = normalize_mode(self.mode_var.get())
        if mode == MODE_RESIZE:
            return {
                "width": int(self.width_var.get()),
                "height": int(self.height_var.get()),
                "fps": int(self.fps_var.get()) if self.change_fps_var.get() else None,
                "crf": int(self.crf_var.get()),
            }
        if mode == MODE_EXTRACT:
            return {"format": self.audio_fmt_var.get(), "bitrate": self.bitrate_var.get()}
        return {"model": self.model_var.get(), "language": self.lang_var.get().strip(),
                "timestamp_json": bool(self.timestamp_json_var.get()) if mode == MODE_TRANSCRIBE else bool(self.also_transcribe_var.get()),
                "capture_slides": mode == MODE_SLIDES,
                "scene_threshold": float(_threshold_value(self.scene_threshold_var.get())),
                "transcribe_enabled": mode == MODE_TRANSCRIBE or bool(self.also_transcribe_var.get()),
                "output_resolution": (tuple(map(int, self.output_resolution_var.get().split("x")))
                                      if self.output_resolution_var.get() in OUTPUT_RESOLUTIONS[1:] else None)}

    def _set_item_message(self, item: FileItem, key: str = "", **kwargs) -> None:
        item.message_key = key
        item.message_kwargs = kwargs
        item.message = self._(key, **kwargs) if key else ""

    def _reset_progress(self) -> None:
        self.progress_var.set(0)
        try:
            self.progressbar.stop()
            self.progressbar.configure(mode="indeterminate")
            self.progressbar.stop()
            self.progressbar.configure(mode="determinate", maximum=100, value=0)
        except tk.TclError:
            pass

    def _cancel(self) -> None:
        if not self.busy or not self._cancel_token:
            return
        self._cancel_token.cancel()
        self.cancel_btn.configure(state="disabled")
        self._reset_progress()
        self.status_var.set(self._("cancelling"))

    def _start(self) -> None:
        if self.busy:
            return
        retry = 0
        for item in self.files:
            if normalize_status(item.status) in (STATUS_ERROR, STATUS_CANCELLED):
                item.status = STATUS_PENDING
                self._set_item_message(item)
                item.elapsed = 0.0
                retry += 1
        pending = [f for f in self.files if normalize_status(f.status) == STATUS_PENDING]
        if not pending:
            messagebox.showinfo("VideoTool", self._("no_pending"))
            return
        if retry:
            self._refresh_table()
            self._log(self._("retrying", n=retry))
        output_dir = self.output_var.get().strip()
        if not output_dir:
            messagebox.showwarning("VideoTool", self._("need_output"))
            return
        try:
            get_ffmpeg_path()
        except RuntimeError as exc:
            messagebox.showerror("VideoTool", str(exc))
            return
        self.busy = True
        self._job_id += 1
        job_id = self._job_id
        self._cancel_token = CancelToken()
        self.start_btn.configure(state="disabled")
        self.cancel_btn.configure(state="normal")
        self._reset_progress()
        self.status_var.set(self._("starting"))
        self._save_settings()
        mode = normalize_mode(self.mode_var.get())
        params = self._params()
        threading.Thread(
            target=self._run_batch,
            args=(mode, output_dir, params, pending, job_id),
            daemon=True,
        ).start()

    def _run_batch(
        self,
        mode: str,
        output_dir: str,
        params: dict,
        pending: list[FileItem],
        job_id: int,
    ) -> None:
        Path(output_dir).mkdir(parents=True, exist_ok=True)
        total = len(pending)
        cancelled = False

        def ui(fn, *, progress: bool = False) -> None:
            if self._closed or self._job_id != job_id:
                return
            self._dispatch_ui(fn, progress=progress)

        try:
            for idx, item in enumerate(pending):
                if self._cancel_token and self._cancel_token.is_cancelled():
                    cancelled = True
                    break
                item.status = STATUS_PROCESSING
                self._set_item_message(item, "processing")
                ui(self._refresh_table)
                start = time.time()

                def note_partial_results(file_item=item) -> None:
                    """スライド取得が止まったとき、残った途中結果の場所を知らせる。"""
                    if mode != MODE_SLIDES:
                        return
                    partial = partial_dir_for(Path(output_dir), Path(file_item.path).stem)
                    if partial.is_dir():
                        ui(lambda p=str(partial): self._log(self._("partial_kept", path=p)))

                def progress_cb(
                    ratio: float,
                    key: str,
                    file_item=item,
                    file_idx=idx,
                    **kwargs,
                ) -> None:
                    overall = (file_idx + ratio) / total * 100
                    ui(
                        lambda r=ratio, k=key, kw=dict(kwargs), o=overall, fi=file_item: self._on_progress(
                            fi, r, k, kw, o, job_id
                        ),
                        progress=True,
                    )

                try:
                    stem = Path(item.path).stem
                    file_name = Path(item.path).name
                    needs_audio = mode in (MODE_EXTRACT, MODE_TRANSCRIBE)
                    slides_want_transcript = mode == MODE_SLIDES and bool(
                        params.get("transcribe_enabled")
                    )
                    missing_audio = False
                    if needs_audio or slides_want_transcript:
                        missing_audio = not has_audio_stream(item.path)
                    if needs_audio and missing_audio:
                        item.status = STATUS_DONE
                        item.elapsed = time.time() - start
                        self._set_item_message(item, "skipped_no_audio")
                        ui(lambda n=file_name: self._log(self._("no_audio_file", name=n)))
                        ui(self._refresh_table)
                        continue
                    if slides_want_transcript and missing_audio:
                        ui(lambda n=file_name: self._log(self._("no_audio_file", name=n)))
                    if mode == MODE_RESIZE:
                        out = str(Path(output_dir) / f"{stem}_resized.mp4")
                        resize_video(
                            item.path,
                            out,
                            width=params["width"],
                            height=params["height"],
                            fps=params.get("fps"),
                            crf=params.get("crf", 23),
                            progress_cb=progress_cb,
                            cancel=self._cancel_token,
                        )
                        self._set_item_message(item)
                        item.message = Path(out).name
                    elif mode == MODE_EXTRACT:
                        fmt = params["format"]
                        out = str(Path(output_dir) / f"{stem}.{fmt}")
                        extract_audio(
                            item.path,
                            out,
                            format=fmt,
                            bitrate=params.get("bitrate", "192k"),
                            progress_cb=progress_cb,
                            cancel=self._cancel_token,
                        )
                        self._set_item_message(item)
                        item.message = Path(out).name
                    else:
                        out = str(Path(output_dir) / f"{stem}.txt")
                        write_json = bool(params.get("timestamp_json"))
                        capture = bool(params.get("capture_slides"))
                        do_transcribe = bool(params.get("transcribe_enabled"))
                        if slides_want_transcript and missing_audio:
                            write_json = False
                            do_transcribe = False
                        if write_json or capture:
                            from lib.lecture.models import LectureOptions
                            from lib.lecture.use_case import run_lecture_job

                            run_lecture_job(
                                Path(item.path), Path(output_dir),
                                LectureOptions(
                                    write_transcript_json=write_json,
                                    capture_slides=capture,
                                    scene_threshold=params["scene_threshold"],
                                    output_resolution=params["output_resolution"],
                                    model_size=params["model"],
                                    language=params.get("language") or None,
                                    transcribe_enabled=do_transcribe,
                                    output_txt=Path(out),
                                ),
                                progress_cb=progress_cb, cancel=self._cancel_token,
                            )
                        else:
                            transcribe(
                                item.path, out, model_size=params["model"],
                                language=params.get("language") or None,
                                progress_cb=progress_cb, cancel=self._cancel_token,
                            )
                        self._set_item_message(item)
                        item.message = (f"{stem}_lecture" if mode == MODE_SLIDES else Path(out).name)
                    item.status = STATUS_DONE
                    item.elapsed = time.time() - start
                    ui(lambda n=item.name, m=item.message, e=item.elapsed: self._log(
                        self._("done_item", name=n, out=m, elapsed=_format_elapsed(e))
                    ))
                except CancelledError:
                    cancelled = True
                    item.status = STATUS_CANCELLED
                    item.elapsed = time.time() - start
                    self._set_item_message(item, "cancelled_item")
                    ui(lambda n=item.name: self._log(self._("error_item", name=n, err=self._("cancelled_item"))))
                    note_partial_results()
                    ui(self._refresh_table)
                    break
                except JobError as exc:
                    item.elapsed = time.time() - start
                    if exc.key == "no_audio":
                        item.status = STATUS_DONE
                        self._set_item_message(item, "skipped_no_audio")
                        ui(lambda n=Path(item.path).name: self._log(
                            self._("no_audio_file", name=n)
                        ))
                    else:
                        item.status = STATUS_ERROR
                        self._set_item_message(item, exc.key, **exc.kwargs)
                        ui(lambda n=item.name, e=exc: self._log(
                            self._("error_item", name=n, err=self._(e.key, **e.kwargs))
                        ))
                        note_partial_results()
                except Exception as exc:
                    item.status = STATUS_ERROR
                    item.elapsed = time.time() - start
                    self._set_item_message(item)
                    item.message = str(exc)[:80]
                    ui(lambda n=item.name, e=exc: self._log(self._("error_item", name=n, err=e)))
                    note_partial_results()
                ui(self._refresh_table)
        finally:
            ui(lambda: self._finish_batch(job_id, cancelled, any(i.status == STATUS_ERROR for i in pending)))

    def _finish_batch(self, job_id: int, cancelled: bool, failed: bool = False) -> None:
        if self._job_id != job_id:
            return
        self._pending_progress = None
        self.busy = False
        self.start_btn.configure(state="normal")
        self.cancel_btn.configure(state="disabled")
        if cancelled:
            self._reset_progress()
            self.status_var.set(self._("cancelled"))
            self._log(self._("all_cancelled"))
        elif failed:
            self._reset_progress()
            self.status_var.set(self._("batch_failed"))
            self._log(self._("batch_failed"))
        else:
            self.progress_var.set(100)
            try:
                self.progressbar.configure(value=100)
            except tk.TclError:
                pass
            self.status_var.set(self._("finished"))
            self._log(self._("all_done"))
        self._refresh_table()

    def _on_progress(
        self,
        item: FileItem,
        ratio: float,
        key: str,
        kwargs: dict,
        overall: float,
        job_id: int,
    ) -> None:
        if self._closed or self._job_id != job_id:
            return
        if self._cancel_token and self._cancel_token.is_cancelled():
            return
        self._set_item_message(item, key, **kwargs)
        self.progress_var.set(overall)
        try:
            self.progressbar.configure(value=overall)
        except tk.TclError:
            pass
        self.status_var.set(self._("progress_status", name=item.name, msg=self._item_message(item)))
        self._refresh_row(item)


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
