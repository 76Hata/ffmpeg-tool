"""UI 言語（日本語 / 英語）と作者情報。"""
from __future__ import annotations

AUTHOR_NAME = "76Hata"
AUTHOR_LINKS = (
    ("GitHub", "https://github.com/76Hata"),
    ("Zenn", "https://zenn.dev/76hata"),
    ("Qiita", "https://qiita.com/76Hata"),
)

LANG_JA = "ja"
LANG_EN = "en"
UI_LANGS = (LANG_JA, LANG_EN)

MODE_RESIZE = "resize"
MODE_EXTRACT = "extract"
MODE_TRANSCRIBE = "transcribe"
MODE_SLIDES = "slides"
MODES = (MODE_RESIZE, MODE_EXTRACT, MODE_TRANSCRIBE, MODE_SLIDES)

PRESET_CUSTOM = "custom"
PRESET_1080 = "1920x1080"
PRESET_720 = "1280x720"
PRESET_480 = "854x480"
PRESET_360 = "640x360"
PRESET_KEYS = (PRESET_CUSTOM, PRESET_1080, PRESET_720, PRESET_480, PRESET_360)
PRESET_SIZES = {
    PRESET_CUSTOM: None,
    PRESET_1080: (1920, 1080),
    PRESET_720: (1280, 720),
    PRESET_480: (854, 480),
    PRESET_360: (640, 360),
}

STATUS_PENDING = "pending"
STATUS_PROCESSING = "processing"
STATUS_DONE = "done"
STATUS_ERROR = "error"
STATUS_CANCELLED = "cancelled"

_LEGACY_MODE = {
    "リサイズ": MODE_RESIZE,
    "音声抽出": MODE_EXTRACT,
    "文字起こし": MODE_TRANSCRIBE,
}
_LEGACY_PRESET = {
    "カスタム": PRESET_CUSTOM,
    "1920x1080 (Full HD)": PRESET_1080,
    "1280x720 (HD)": PRESET_720,
    "854x480 (480p)": PRESET_480,
    "640x360 (360p)": PRESET_360,
}
_LEGACY_STATUS = {
    "待機中": STATUS_PENDING,
    "処理中": STATUS_PROCESSING,
    "完了": STATUS_DONE,
    "エラー": STATUS_ERROR,
    "中断": STATUS_CANCELLED,
}

STRINGS: dict[str, dict[str, str]] = {
    LANG_JA: {
        "ui_ja": "日本語",
        "ui_en": "English",
        "process_mode": "処理モード",
        "mode_resize": "リサイズ",
        "mode_extract": "音声抽出",
        "mode_transcribe": "文字起こし",
        "mode_slides": "スライドキャプチャ",
        "also_transcribe": "文字起こしも同時に行う",
        "batch_failed": "一部または全ての処理が失敗しました",
        "settings": "設定",
        "preset": "プリセット",
        "preset_custom": "カスタム",
        "preset_1080": "1920x1080 (Full HD)",
        "preset_720": "1280x720 (HD)",
        "preset_480": "854x480 (480p)",
        "preset_360": "640x360 (360p)",
        "width": "幅",
        "height": "高さ",
        "change_fps": "フレームレート変更",
        "crf": "CRF（低いほど高品質）",
        "format": "形式",
        "bitrate": "ビットレート",
        "model": "モデル",
        "whisper_lang": "言語（空欄で自動）",
        "timestamp_json": "時刻付きJSONを出力",
        "capture_slides": "画面変化を画像に保存",
        "invalid_input": "入力ファイルまたは出力先が不正です",
        "unsupported_audio_offset": "音声と映像の開始時刻のずれに対応していません",
        "output_exists": "出力先が既に存在します",
        "partial_mismatch": "前回の途中結果（{path}）と動画または設定が異なるため続行できません。フォルダを移動または削除してから再実行してください",
        "partial_kept": "途中結果を残しました: {path}（同じ動画・同じ設定で再実行すると続きから処理します）",
        "invalid_timestamps": "時刻情報が不正です",
        "capture_progress": "画像を保存中 {current}/{total}",
        "capture_ffmpeg_failed": "画面検出処理に失敗しました",
        "capture_no_frames": "動画フレームを検出できませんでした",
        "capture_no_frame": "画像を取得できませんでした",
        "output_folder": "出力先フォルダ",
        "pick_folder": "フォルダを選択",
        "open_folder": "フォルダを開く",
        "add_files": "ファイルを追加",
        "add_folder": "フォルダから追加",
        "clear_list": "リストをクリア",
        "col_no": "No.",
        "col_name": "ファイル名",
        "col_size": "サイズ",
        "col_status": "状態",
        "col_message": "メッセージ",
        "col_elapsed": "処理時間",
        "start": "処理開始",
        "cancel": "中断",
        "open_output": "出力先を開く",
        "author": "作者情報",
        "ui_language": "表示言語",
        "status_pending": "待機中",
        "status_processing": "処理中",
        "status_done": "完了",
        "status_error": "エラー",
        "status_cancelled": "中断",
        "need_files": "ファイルを追加してください",
        "count": "{n} 件",
        "added": "{n} 件追加しました",
        "no_videos": "追加できる動画がありません",
        "no_folder_videos": "このフォルダに対応動画がありません",
        "cleared": "リストをクリアしました",
        "pick_output_title": "出力先フォルダ",
        "need_output": "出力先フォルダを指定してください",
        "open_failed": "フォルダを開けませんでした:\n{err}",
        "add_files_title": "動画ファイルを追加",
        "videos": "動画",
        "all_files": "すべてのファイル",
        "add_folder_title": "フォルダから動画を追加",
        "no_pending": "処理待ちのファイルがありません",
        "retrying": "失敗した {n} 件を再実行します",
        "starting": "処理を開始します",
        "processing": "処理中...",
        "cancelling": "中断しています...",
        "cancelled": "処理を中断しました",
        "cancelled_item": "中断されました",
        "all_cancelled": "処理を中断しました",
        "progress_status": "{name}: {msg}",
        "progress_time": "{current}s / {total}s",
        "progress_done": "完了",
        "extracting_audio": "音声を抽出しています...",
        "loading_model": "モデルを読み込んでいます（{model}）... {elapsed}s",
        "transcribing": "文字起こし中... {elapsed}s",
        "still_working": "処理中... {elapsed}s",
        "ffmpeg_failed": "ffmpeg が終了コード {code} で失敗しました",
        "audio_convert_failed": "音声変換に失敗しました",
        "no_audio": "音声ストリームがありません",
        "no_audio_file": "{name} この動画ファイルは音声なしです。",
        "skipped_no_audio": "スキップ（音声なし）",
        "done_item": "[完了] {name} → {out} ({elapsed})",
        "error_item": "[エラー] {name}: {err}",
        "all_done": "全ファイルの処理が完了しました",
        "finished": "処理が完了しました",
        "author_title": "作者情報",
        "version": "バージョン v{version}",
        "created_by": "Created by 76Hata",
        "github": "GitHubプロフィール",
        "close": "閉じる",
        "license": "MIT License",
    },
    LANG_EN: {
        "ui_ja": "日本語",
        "ui_en": "English",
        "process_mode": "Mode",
        "mode_resize": "Resize",
        "mode_extract": "Extract audio",
        "mode_transcribe": "Transcribe",
        "mode_slides": "Slide capture",
        "also_transcribe": "Also transcribe",
        "batch_failed": "Some or all files failed",
        "settings": "Settings",
        "preset": "Preset",
        "preset_custom": "Custom",
        "preset_1080": "1920x1080 (Full HD)",
        "preset_720": "1280x720 (HD)",
        "preset_480": "854x480 (480p)",
        "preset_360": "640x360 (360p)",
        "width": "Width",
        "height": "Height",
        "change_fps": "Change frame rate",
        "crf": "CRF (lower = higher quality)",
        "format": "Format",
        "bitrate": "Bitrate",
        "model": "Model",
        "whisper_lang": "Language (blank = auto)",
        "timestamp_json": "Save timestamped JSON",
        "capture_slides": "Capture screen changes",
        "invalid_input": "Invalid input file or output folder",
        "unsupported_audio_offset": "Unsupported audio and video start offset",
        "output_exists": "The output already exists",
        "partial_mismatch": "The earlier partial result ({path}) was made from a different video or settings. Move or delete that folder, then run again",
        "partial_kept": "Partial results were kept in: {path} (run again with the same video and settings to continue)",
        "invalid_timestamps": "Invalid timestamp data",
        "capture_progress": "Saving images {current}/{total}",
        "capture_ffmpeg_failed": "Screen detection failed",
        "capture_no_frames": "No video frames detected",
        "capture_no_frame": "Could not capture image",
        "output_folder": "Output folder",
        "pick_folder": "Browse",
        "open_folder": "Open folder",
        "add_files": "Add files",
        "add_folder": "Add from folder",
        "clear_list": "Clear list",
        "col_no": "No.",
        "col_name": "File name",
        "col_size": "Size",
        "col_status": "Status",
        "col_message": "Message",
        "col_elapsed": "Time",
        "start": "Start",
        "cancel": "Cancel",
        "open_output": "Open output",
        "author": "About",
        "ui_language": "Language",
        "status_pending": "Pending",
        "status_processing": "Processing",
        "status_done": "Done",
        "status_error": "Error",
        "status_cancelled": "Cancelled",
        "need_files": "Add files to begin",
        "count": "{n} file(s)",
        "added": "Added {n} file(s)",
        "no_videos": "No videos to add",
        "no_folder_videos": "No supported videos in this folder",
        "cleared": "List cleared",
        "pick_output_title": "Output folder",
        "need_output": "Choose an output folder",
        "open_failed": "Could not open the folder:\n{err}",
        "add_files_title": "Add video files",
        "videos": "Videos",
        "all_files": "All files",
        "add_folder_title": "Add videos from folder",
        "no_pending": "No files waiting to process",
        "retrying": "Retrying {n} failed file(s)",
        "starting": "Starting…",
        "processing": "Processing…",
        "cancelling": "Cancelling…",
        "cancelled": "Cancelled",
        "cancelled_item": "Cancelled",
        "all_cancelled": "Processing cancelled",
        "progress_status": "{name}: {msg}",
        "progress_time": "{current}s / {total}s",
        "progress_done": "Done",
        "extracting_audio": "Extracting audio…",
        "loading_model": "Loading model ({model})… {elapsed}s",
        "transcribing": "Transcribing… {elapsed}s",
        "still_working": "Working… {elapsed}s",
        "ffmpeg_failed": "ffmpeg failed with exit code {code}",
        "audio_convert_failed": "Audio conversion failed",
        "no_audio": "No audio stream",
        "no_audio_file": "{name} この動画ファイルは音声なしです。",
        "skipped_no_audio": "Skipped (no audio)",
        "done_item": "[Done] {name} → {out} ({elapsed})",
        "error_item": "[Error] {name}: {err}",
        "all_done": "All files finished",
        "finished": "Finished",
        "author_title": "Author",
        "version": "Version v{version}",
        "created_by": "Created by 76Hata",
        "github": "GitHub profile",
        "close": "Close",
        "license": "MIT License",
    },
}

_MODE_LABEL = {
    MODE_RESIZE: "mode_resize",
    MODE_EXTRACT: "mode_extract",
    MODE_TRANSCRIBE: "mode_transcribe",
    MODE_SLIDES: "mode_slides",
}
_PRESET_LABEL = {
    PRESET_CUSTOM: "preset_custom",
    PRESET_1080: "preset_1080",
    PRESET_720: "preset_720",
    PRESET_480: "preset_480",
    PRESET_360: "preset_360",
}
_STATUS_LABEL = {
    STATUS_PENDING: "status_pending",
    STATUS_PROCESSING: "status_processing",
    STATUS_DONE: "status_done",
    STATUS_ERROR: "status_error",
    STATUS_CANCELLED: "status_cancelled",
}


def normalize_ui_lang(value: str | None) -> str:
    if value in UI_LANGS:
        return value
    return LANG_EN


def normalize_mode(value: str | None) -> str:
    if value in MODES:
        return value
    return _LEGACY_MODE.get(value or "", MODE_RESIZE)


def normalize_preset(value: str | None) -> str:
    if value in PRESET_KEYS:
        return value
    return _LEGACY_PRESET.get(value or "", PRESET_720)


def normalize_status(value: str | None) -> str:
    if value in _STATUS_LABEL:
        return value
    return _LEGACY_STATUS.get(value or "", STATUS_PENDING)


def t(lang: str, key: str, **kwargs) -> str:
    table = STRINGS.get(normalize_ui_lang(lang), STRINGS[LANG_EN])
    text = table.get(key) or STRINGS[LANG_EN].get(key, key)
    if not kwargs:
        return text
    try:
        return text.format_map(kwargs)
    except (KeyError, IndexError, ValueError):
        return text


def mode_label(lang: str, mode: str) -> str:
    return t(lang, _MODE_LABEL[normalize_mode(mode)])


def preset_label(lang: str, preset: str) -> str:
    return t(lang, _PRESET_LABEL[normalize_preset(preset)])


def status_label(lang: str, status: str) -> str:
    return t(lang, _STATUS_LABEL[normalize_status(status)])


def mode_from_label(lang: str, label: str) -> str:
    for mode in MODES:
        if mode_label(lang, mode) == label:
            return mode
    return normalize_mode(label)


def preset_from_label(lang: str, label: str) -> str:
    for preset in PRESET_KEYS:
        if preset_label(lang, preset) == label:
            return preset
    return normalize_preset(label)
