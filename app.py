"""
ffmpeg 動画処理ツール — Streamlit UI
"""
import os
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import streamlit as st

from lib.ffmpeg_utils import get_ffmpeg_path
from lib.video_processor import (
    AUDIO_FORMATS,
    SUPPORTED_VIDEO_EXTS,
    extract_audio,
    resize_video,
)
from lib.transcriber import MODEL_SIZES, DEFAULT_MODEL, transcribe

# ─────────────────────────────────────────────
# データ構造
# ─────────────────────────────────────────────

STATUS_PENDING = "⏳ 待機中"
STATUS_PROCESSING = "🔄 処理中"
STATUS_DONE = "✅ 完了"
STATUS_ERROR = "❌ エラー"

ICON = {"⏳ 待機中": "⏳", "🔄 処理中": "🔄", "✅ 完了": "✅", "❌ エラー": "❌"}


@dataclass
class FileItem:
    path: str
    name: str
    size_mb: float
    status: str = STATUS_PENDING
    message: str = ""
    elapsed: float = 0.0
    temp: bool = False  # Streamlit upload 由来の一時ファイル


def _scan_folder(folder: str) -> list[FileItem]:
    items: list[FileItem] = []
    for p in sorted(Path(folder).iterdir()):
        if p.suffix.lower() in SUPPORTED_VIDEO_EXTS:
            items.append(
                FileItem(
                    path=str(p),
                    name=p.name,
                    size_mb=p.stat().st_size / 1024 / 1024,
                )
            )
    return items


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


def _pick_directory(initial: str) -> str:
    """ネイティブのフォルダ選択ダイアログを出す。キャンセル時は空文字。"""
    start = initial if initial and Path(initial).is_dir() else str(Path.home())
    script = (
        "import sys\n"
        "import tkinter as tk\n"
        "from tkinter import filedialog\n"
        "root = tk.Tk()\n"
        "root.withdraw()\n"
        "root.attributes('-topmost', True)\n"
        "path = filedialog.askdirectory(initialdir=sys.argv[1])\n"
        "print(path, end='')\n"
    )
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    completed = subprocess.run(
        [sys.executable, "-c", script, start],
        capture_output=True,
        text=True,
        timeout=600,
        creationflags=flags,
    )
    if completed.returncode != 0:
        err = (completed.stderr or completed.stdout or "フォルダ選択ダイアログを開けませんでした").strip()
        raise RuntimeError(err)
    return completed.stdout.strip()


def _open_in_file_manager(path: str) -> None:
    folder = Path(path).expanduser()
    folder.mkdir(parents=True, exist_ok=True)
    target = str(folder.resolve())
    if sys.platform == "win32":
        os.startfile(target)
    elif sys.platform == "darwin":
        subprocess.run(["open", target], check=False)
    else:
        subprocess.run(["xdg-open", target], check=False)


# ─────────────────────────────────────────────
# セッション初期化
# ─────────────────────────────────────────────

def _init_state() -> None:
    if "file_list" not in st.session_state:
        st.session_state.file_list = []
    if "logs" not in st.session_state:
        st.session_state.logs = []
    if "processing" not in st.session_state:
        st.session_state.processing = False
    if "log_seq" not in st.session_state:
        st.session_state.log_seq = 0
    if "output_dir_pick" in st.session_state:
        st.session_state.output_dir = st.session_state.pop("output_dir_pick")
    if "output_dir" not in st.session_state:
        st.session_state.output_dir = str(Path.home() / "ffmpeg-output")


# ─────────────────────────────────────────────
# ファイルリスト表示
# ─────────────────────────────────────────────

def _render_file_table(status_placeholders: dict) -> None:
    """ファイルリストをテーブル形式で表示する。"""
    if not st.session_state.file_list:
        return

    header_cols = st.columns([0.4, 3.5, 1.2, 1.8, 1.5, 1.2])
    for col, label in zip(header_cols, ["No.", "ファイル名", "サイズ", "ステータス", "メッセージ", "処理時間"]):
        col.markdown(f"**{label}**")
    st.divider()

    for i, item in enumerate(st.session_state.file_list):
        key = f"row_{i}"
        if key not in status_placeholders:
            status_placeholders[key] = st.empty()
        with status_placeholders[key].container():
            cols = st.columns([0.4, 3.5, 1.2, 1.8, 1.5, 1.2])
            cols[0].write(str(i + 1))
            cols[1].write(item.name)
            cols[2].write(_format_size(item.size_mb))
            cols[3].write(item.status)
            cols[4].write(item.message[:30] if item.message else "")
            cols[5].write(_format_elapsed(item.elapsed))


# ─────────────────────────────────────────────
# 処理実行
# ─────────────────────────────────────────────

def _process_all(
    mode: str,
    output_dir: str,
    params: dict,
    status_placeholders: dict,
    progress_area,
    log_area,
) -> None:
    """全ファイルをバッチ処理する。"""
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    total = len(st.session_state.file_list)
    overall_bar = progress_area.progress(0, text="処理開始中...")

    for idx, item in enumerate(st.session_state.file_list):
        if item.status in (STATUS_DONE, STATUS_ERROR):
            continue

        item.status = STATUS_PROCESSING
        item.message = "処理中..."
        start = time.time()

        # ファイル固有の進捗バー
        file_bar_container = progress_area.empty()
        file_bar = file_bar_container.progress(0, text=f"[{item.name}] 開始...")

        def progress_cb(ratio: float, msg: str) -> None:
            file_bar.progress(ratio, text=f"[{item.name}] {msg}")

        try:
            stem = Path(item.path).stem
            if mode == "リサイズ":
                out = str(Path(output_dir) / f"{stem}_resized.mp4")
                resize_video(
                    item.path, out,
                    width=params["width"], height=params["height"],
                    fps=params.get("fps"),
                    crf=params.get("crf", 23),
                    progress_cb=progress_cb,
                )
                item.message = Path(out).name

            elif mode == "音声抽出":
                fmt = params["format"]
                out = str(Path(output_dir) / f"{stem}.{fmt}")
                extract_audio(
                    item.path, out,
                    format=fmt,
                    bitrate=params.get("bitrate", "192k"),
                    progress_cb=progress_cb,
                )
                item.message = Path(out).name

            elif mode == "文字起こし":
                out = str(Path(output_dir) / f"{stem}.txt")
                transcribe(
                    item.path, out,
                    model_size=params["model"],
                    language=params.get("language") or None,
                    progress_cb=progress_cb,
                )
                item.message = Path(out).name

            item.status = STATUS_DONE
            item.elapsed = time.time() - start
            _log(f"[完了] {item.name}  →  {item.message}  ({_format_elapsed(item.elapsed)})", log_area)

        except Exception as e:
            item.status = STATUS_ERROR
            item.elapsed = time.time() - start
            item.message = str(e)[:60]
            _log(f"[エラー] {item.name}: {e}", log_area)

        finally:
            if item.temp and Path(item.path).exists():
                os.unlink(item.path)

        file_bar_container.empty()

        # 全体進捗更新
        done_count = sum(1 for x in st.session_state.file_list if x.status in (STATUS_DONE, STATUS_ERROR))
        overall_bar.progress(done_count / total, text=f"{done_count} / {total} 完了")

        # 行表示を更新
        key = f"row_{idx}"
        if key in status_placeholders:
            with status_placeholders[key].container():
                cols = st.columns([0.4, 3.5, 1.2, 1.8, 1.5, 1.2])
                cols[0].write(str(idx + 1))
                cols[1].write(item.name)
                cols[2].write(_format_size(item.size_mb))
                cols[3].write(item.status)
                cols[4].write(item.message[:30] if item.message else "")
                cols[5].write(_format_elapsed(item.elapsed))

    overall_bar.progress(1.0, text="全ファイル処理完了")
    st.session_state.processing = False


def _log(msg: str, log_area) -> None:
    ts = time.strftime("%H:%M:%S")
    st.session_state.logs.append(f"{ts}  {msg}")
    st.session_state.log_seq = st.session_state.get("log_seq", 0) + 1
    log_area.text_area(
        "処理ログ",
        value="\n".join(st.session_state.logs[-100:]),
        height=180,
        key=f"log_live_{st.session_state.log_seq}",
    )


# ─────────────────────────────────────────────
# サイドバー：設定
# ─────────────────────────────────────────────

def _sidebar() -> tuple[str, str, dict]:
    with st.sidebar:
        st.header("設定")

        mode = st.radio(
            "処理モード",
            ["リサイズ", "音声抽出", "文字起こし"],
            index=0,
        )

        st.divider()
        params: dict = {}

        if mode == "リサイズ":
            st.subheader("リサイズ設定")
            preset = st.selectbox(
                "プリセット",
                ["カスタム", "1920x1080 (Full HD)", "1280x720 (HD)", "854x480 (480p)", "640x360 (360p)"],
            )
            preset_map = {
                "1920x1080 (Full HD)": (1920, 1080),
                "1280x720 (HD)": (1280, 720),
                "854x480 (480p)": (854, 480),
                "640x360 (360p)": (640, 360),
            }
            if preset == "カスタム":
                col1, col2 = st.columns(2)
                params["width"] = col1.number_input("幅 (px)", value=1280, step=2, min_value=2)
                params["height"] = col2.number_input("高さ (px)", value=720, step=2, min_value=2)
                st.caption("アスペクト比を維持する場合、幅か高さに -1 を指定してください")
            else:
                params["width"], params["height"] = preset_map[preset]
                st.write(f"→ {params['width']} × {params['height']}")

            change_fps = st.checkbox("フレームレート変更")
            params["fps"] = st.number_input("FPS", value=30, min_value=1) if change_fps else None
            params["crf"] = st.slider("品質 CRF (低=高品質)", 0, 51, 23)

        elif mode == "音声抽出":
            st.subheader("音声抽出設定")
            params["format"] = st.selectbox("出力形式", AUDIO_FORMATS, index=0)
            params["bitrate"] = st.selectbox("ビットレート", ["96k", "128k", "192k", "256k", "320k"], index=2)

        elif mode == "文字起こし":
            st.subheader("文字起こし設定")
            params["model"] = st.selectbox("Whisper モデル", MODEL_SIZES, index=MODEL_SIZES.index(DEFAULT_MODEL))
            st.caption(
                "tiny=最速/低精度　base=バランス　small/medium=高精度　large=最高精度（要GPU推奨）"
            )
            params["language"] = st.text_input("言語コード（空白=自動）", value="ja", max_chars=10)

        st.divider()
        st.text_input(
            "出力先フォルダ",
            key="output_dir",
            help="処理済みファイルを保存するフォルダ。選択ボタンでダイアログから指定できます",
        )
        col_pick, col_open = st.columns(2)
        if col_pick.button("フォルダを選択", key="btn_pick_output", use_container_width=True):
            try:
                picked = _pick_directory(st.session_state.output_dir)
            except RuntimeError as exc:
                st.error(f"フォルダを選択できませんでした: {exc}")
            else:
                if picked:
                    st.session_state.output_dir_pick = picked
                    st.rerun()
        if col_open.button("フォルダを開く", key="btn_open_output", use_container_width=True):
            try:
                _open_in_file_manager(st.session_state.output_dir)
            except OSError as exc:
                st.error(f"フォルダを開けませんでした: {exc}")
        output_dir = st.session_state.output_dir
        st.caption(f"📁 {output_dir}")

    return mode, output_dir, params


# ─────────────────────────────────────────────
# メイン
# ─────────────────────────────────────────────

def main() -> None:
    st.set_page_config(page_title="動画処理ツール", page_icon="🎬", layout="wide")
    _init_state()

    # ffmpeg 確認
    try:
        ffmpeg_path = get_ffmpeg_path()
        ffmpeg_ok = True
    except RuntimeError as e:
        ffmpeg_ok = False
        ffmpeg_err = str(e)

    st.title("🎬 動画処理ツール")
    if not ffmpeg_ok:
        st.error(f"ffmpeg が見つかりません: {ffmpeg_err}")
        st.info("インストーラーから再インストールするか、開発時は `python tools/fetch_ffmpeg.py` を実行してください。")
        st.stop()

    mode, output_dir, params = _sidebar()

    # ────────────────────────────────
    # ファイル追加エリア
    # ────────────────────────────────
    st.subheader("ファイル追加")
    tab_dd, tab_path, tab_folder = st.tabs(["ドラッグ＆ドロップ", "パス入力", "フォルダスキャン"])

    with tab_dd:
        st.caption("ファイルをここにドラッグ＆ドロップ（複数可）")
        uploaded = st.file_uploader(
            "動画ファイル",
            type=list(ext.lstrip(".") for ext in SUPPORTED_VIDEO_EXTS),
            accept_multiple_files=True,
            label_visibility="collapsed",
        )
        if uploaded and st.button("アップロードファイルをリストに追加", key="btn_add_upload"):
            added = 0
            existing_paths = {f.path for f in st.session_state.file_list}
            for uf in uploaded:
                tmp = tempfile.NamedTemporaryFile(
                    suffix=Path(uf.name).suffix, delete=False
                )
                tmp.write(uf.read())
                tmp.close()
                if tmp.name not in existing_paths:
                    st.session_state.file_list.append(
                        FileItem(
                            path=tmp.name,
                            name=uf.name,
                            size_mb=uf.size / 1024 / 1024,
                            temp=True,
                        )
                    )
                    added += 1
            if added:
                st.success(f"{added} 件追加しました")
                st.rerun()

    with tab_path:
        st.caption("ファイルパスを1行ずつ入力（複数可）")
        path_input = st.text_area(
            "ファイルパス",
            placeholder="/home/user/videos/movie.mp4\n/home/user/videos/lecture.mkv",
            height=120,
            label_visibility="collapsed",
        )
        if st.button("パスをリストに追加", key="btn_add_path"):
            added = 0
            existing_paths = {f.path for f in st.session_state.file_list}
            for line in path_input.splitlines():
                p = line.strip()
                if not p:
                    continue
                fp = Path(p)
                if not fp.exists():
                    st.warning(f"見つかりません: {p}")
                    continue
                if fp.suffix.lower() not in SUPPORTED_VIDEO_EXTS:
                    st.warning(f"非対応形式: {p}")
                    continue
                if p not in existing_paths:
                    st.session_state.file_list.append(
                        FileItem(
                            path=p,
                            name=fp.name,
                            size_mb=fp.stat().st_size / 1024 / 1024,
                        )
                    )
                    added += 1
            if added:
                st.success(f"{added} 件追加しました")
                st.rerun()

    with tab_folder:
        st.caption("フォルダを指定すると対応動画を全件スキャンします")
        folder_input = st.text_input(
            "フォルダパス",
            placeholder="/home/user/videos",
            label_visibility="collapsed",
        )
        if st.button("フォルダをスキャン", key="btn_scan"):
            if not folder_input or not Path(folder_input).is_dir():
                st.error("有効なフォルダパスを入力してください")
            else:
                scanned = _scan_folder(folder_input)
                existing_paths = {f.path for f in st.session_state.file_list}
                added = 0
                for item in scanned:
                    if item.path not in existing_paths:
                        st.session_state.file_list.append(item)
                        added += 1
                if added:
                    st.success(f"{added} 件追加しました")
                    st.rerun()
                else:
                    st.info("追加する動画ファイルが見つかりませんでした")

    # ────────────────────────────────
    # ファイルリスト
    # ────────────────────────────────
    st.divider()
    col_hdr, col_clear = st.columns([4, 1])
    col_hdr.subheader(f"処理ファイルリスト　({len(st.session_state.file_list)} 件)")
    if col_clear.button("リストクリア", type="secondary"):
        for item in st.session_state.file_list:
            if item.temp and Path(item.path).exists():
                os.unlink(item.path)
        st.session_state.file_list.clear()
        st.session_state.logs.clear()
        st.rerun()

    status_placeholders: dict = {}
    if st.session_state.file_list:
        _render_file_table(status_placeholders)
    else:
        st.info("ファイルが追加されていません。上のエリアから追加してください。")

    # ────────────────────────────────
    # 処理実行ボタン
    # ────────────────────────────────
    st.divider()
    pending_count = sum(
        1 for f in st.session_state.file_list if f.status == STATUS_PENDING
    )
    col_btn, col_open_out, col_info = st.columns([2, 1.4, 4])
    start_btn = col_btn.button(
        f"▶ 処理開始　({pending_count} 件)",
        type="primary",
        disabled=(pending_count == 0 or st.session_state.processing),
    )
    if col_open_out.button("出力先を開く", key="btn_open_output_main", use_container_width=True):
        try:
            _open_in_file_manager(output_dir)
        except OSError as exc:
            st.error(f"フォルダを開けませんでした: {exc}")
    col_info.caption(f"モード: **{mode}**　出力先: `{output_dir}`")

    progress_area = st.empty()
    log_area = st.empty()

    if st.session_state.logs:
        log_area.text_area(
            "処理ログ",
            value="\n".join(st.session_state.logs[-100:]),
            height=180,
            key="log_static",
        )

    if start_btn and not st.session_state.processing:
        st.session_state.processing = True
        _process_all(mode, output_dir, params, status_placeholders, progress_area, log_area)


if __name__ == "__main__":
    main()
