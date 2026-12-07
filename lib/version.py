"""アプリのバージョン。正本はインストール先（開発時はリポジトリ直下）の VERSION ファイル。"""
from __future__ import annotations

import logging
import re
from pathlib import Path

from .paths import get_install_home

APP_NAME = "VideoTool"

_VERSION_RE = re.compile(r"\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.\-]+)?")

_log = logging.getLogger(__name__)


def read_version(home: Path | None = None) -> str:
    """`home`（省略時はインストール先）の VERSION を読む。読めない・形式が不正なら例外を投げる。"""
    path = (home if home is not None else get_install_home()) / "VERSION"
    text = path.read_text(encoding="utf-8-sig").strip()
    if not _VERSION_RE.fullmatch(text):
        raise ValueError(f"invalid version in {path}: {text!r}")
    return text


def app_version() -> str:
    """画面表示用。読めないときはエラーを記録して空文字を返し、アプリの起動は妨げない。"""
    try:
        return read_version()
    except (OSError, ValueError):
        _log.error("VERSION file could not be read", exc_info=True)
        return ""


def app_title(version: str) -> str:
    """ウィンドウのタイトル。版数があれば `VideoTool v<版数>` の形式にする。"""
    return f"{APP_NAME} v{version}" if version else APP_NAME
