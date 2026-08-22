"""インストール先と開発ツリーのルートを解決する。"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def get_install_home() -> Path:
    """アプリのルートディレクトリを返す。

    優先順:
    1. ランチャー / インストーラーがセットする VIDEOTOOL_HOME
    2. 実行中の app.py があるディレクトリ
    3. このファイルから見たリポジトリルート（lib/ の親）
    """
    env = os.environ.get("VIDEOTOOL_HOME", "").strip()
    if env:
        return Path(env).expanduser().resolve()

    argv0 = Path(sys.argv[0]).resolve() if sys.argv else None
    if argv0 and argv0.name == "app.py" and argv0.parent.is_dir():
        return argv0.parent

    return Path(__file__).resolve().parent.parent


def get_bin_dir() -> Path:
    return get_install_home() / "bin"


def get_settings_path() -> Path:
    """ユーザー設定。インストール先ではなく AppData に置く。"""
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    return base / "VideoTool" / "settings.json"
