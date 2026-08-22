"""
インストール時 / 開発時に ffmpeg と ffprobe を取得する。

使い方:
  python tools/fetch_ffmpeg.py
  python tools/fetch_ffmpeg.py --dest <インストールルート>
"""
from __future__ import annotations

import argparse
import json
import platform
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TOOLS_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.netutil import download_file  # noqa: E402


def detect_pin_key() -> str:
    system = platform.system().lower()
    machine = platform.machine().lower()
    if system.startswith("windows"):
        if machine in ("amd64", "x86_64"):
            return "windows-amd64"
        if machine in ("arm64", "aarch64"):
            return "windows-arm64"
    if system == "darwin":
        if machine in ("arm64", "aarch64"):
            return "darwin-arm64"
        if machine in ("x86_64", "amd64"):
            return "darwin-x86_64"
    raise RuntimeError(f"未対応の環境です: {platform.system()} {platform.machine()}")


def load_pins() -> dict:
    path = TOOLS_DIR / "ffmpeg_pins.json"
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def _matches_wanted(filename: str, wanted: str) -> bool:
    lowered = filename.replace("\\", "/").lower()
    if "/__macosx/" in lowered or Path(filename).name.startswith("."):
        return False
    base = Path(filename).name.lower()
    stem = Path(wanted).stem.lower()
    if base in {wanted.lower(), stem}:
        return True
    others = {"ffmpeg", "ffprobe", "ffplay"} - {stem}
    return stem in base and not any(other in base for other in others)


def extract_binaries(archive: Path, dest_bin: Path, wanted: list[str]) -> list[Path]:
    dest_bin.mkdir(parents=True, exist_ok=True)
    found: list[Path] = []
    with zipfile.ZipFile(archive) as zf:
        for want in wanted:
            matches = [
                info for info in zf.infolist()
                if not info.is_dir() and _matches_wanted(info.filename, want)
            ]
            if not matches:
                raise RuntimeError(f"{archive.name} から {want} を取り出せませんでした")
            info = max(matches, key=lambda item: item.file_size)
            target = dest_bin / want
            with zf.open(info) as src, target.open("wb") as out:
                shutil.copyfileobj(src, out)
            found.append(target)
    return found


def _make_executable(path: Path) -> None:
    if path.suffix.lower() == ".exe":
        return
    mode = path.stat().st_mode
    path.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _clear_quarantine(path: Path) -> None:
    if platform.system() != "Darwin":
        return
    subprocess.run(
        ["xattr", "-dr", "com.apple.quarantine", str(path)],
        check=False,
        capture_output=True,
    )
    subprocess.run(
        ["codesign", "-s", "-", "--force", str(path)],
        check=False,
        capture_output=True,
    )


def fetch_ffmpeg(dest_home: Path) -> Path:
    pins = load_pins()
    key = detect_pin_key()
    spec = pins.get(key)
    if not spec:
        raise RuntimeError(f"ピン定義がありません: {key}")

    dest_bin = dest_home / "bin"
    dest_bin.mkdir(parents=True, exist_ok=True)
    print(f"対象: {key}  ffmpeg {spec['version']}  ({spec['source']})", flush=True)
    print(f"配置先: {dest_bin}", flush=True)

    with tempfile.TemporaryDirectory(prefix="videotool-ffmpeg-") as tmp:
        tmp_path = Path(tmp)
        for archive in spec["archives"]:
            filename = archive["url"].rstrip("/").split("/")[-1]
            local = tmp_path / filename
            download_file(archive["url"], local, archive["sha256"])
            extracted = extract_binaries(local, dest_bin, archive["binaries"])
            for binary in extracted:
                _make_executable(binary)
                _clear_quarantine(binary)
                print(f"配置: {binary}", flush=True)

    ffmpeg = dest_bin / ("ffmpeg.exe" if platform.system() == "Windows" else "ffmpeg")
    if not ffmpeg.exists():
        raise RuntimeError(f"ffmpeg が {dest_bin} にありません")
    return dest_bin


def main() -> int:
    parser = argparse.ArgumentParser(description="ffmpeg / ffprobe を取得する")
    parser.add_argument(
        "--dest",
        type=Path,
        default=None,
        help="インストールルート（省略時は VIDEOTOOL_HOME またはリポジトリルート）",
    )
    args = parser.parse_args()

    if args.dest:
        dest = args.dest.resolve()
    else:
        from lib.paths import get_install_home

        dest = get_install_home()

    try:
        bin_dir = fetch_ffmpeg(dest)
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1
    print(f"完了: {bin_dir}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
