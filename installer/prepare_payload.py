"""
配布用ペイロードを組み立てる。ffmpeg は含めない。
埋め込み Python を取得し、依存を入れてアプリ一式をコピーする。
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.netutil import download_file  # noqa: E402

COPY_ITEMS = ("app.py", "lib", "tools", "VERSION", "requirements.txt", "VideoTool.exe", "LICENSE")


def load_runtime_pins() -> dict:
    with (ROOT / "tools" / "runtime_pins.json").open(encoding="utf-8") as fh:
        return json.load(fh)


def extract_python(archive: Path, runtime_dir: Path) -> None:
    if runtime_dir.exists():
        shutil.rmtree(runtime_dir)
    runtime_dir.mkdir(parents=True)
    with tarfile.open(archive, "r:gz") as tf:
        tf.extractall(runtime_dir)
    nested = runtime_dir / "python"
    if nested.is_dir() and not (runtime_dir / "python.exe").exists() and not (
        runtime_dir / "bin" / "python3"
    ).exists():
        for child in nested.iterdir():
            shutil.move(str(child), str(runtime_dir / child.name))
        shutil.rmtree(nested)


def find_python(runtime_dir: Path) -> Path:
    for cand in (
        runtime_dir / "python.exe",
        runtime_dir / "bin" / "python3",
        runtime_dir / "bin" / "python",
    ):
        if cand.exists():
            return cand
    raise RuntimeError(f"埋め込み Python が見つかりません: {runtime_dir}")


def install_deps(python: Path) -> None:
    subprocess.check_call([str(python), "-m", "ensurepip", "--upgrade"])
    subprocess.check_call([str(python), "-m", "pip", "install", "--upgrade", "pip"])
    subprocess.check_call(
        [str(python), "-m", "pip", "install", "-r", str(ROOT / "requirements.txt")]
    )


def copy_app(payload: Path) -> None:
    for name in COPY_ITEMS:
        src = ROOT / name
        dest = payload / name
        if not src.exists():
            raise FileNotFoundError(src)
        if dest.exists():
            if dest.is_dir():
                shutil.rmtree(dest)
            else:
                dest.unlink()
        if src.is_dir():
            shutil.copytree(src, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        else:
            shutil.copy2(src, dest)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--target",
        required=True,
        choices=["windows-amd64", "windows-arm64", "darwin-arm64", "darwin-x86_64"],
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=ROOT / "installer" / "payload",
    )
    args = parser.parse_args()

    pins = load_runtime_pins()
    spec = pins[args.target]
    out = args.out.resolve()
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    with tempfile.TemporaryDirectory(prefix="videotool-py-") as tmp:
        archive = Path(tmp) / spec["url"].rstrip("/").split("/")[-1]
        download_file(spec["url"], archive, spec.get("sha256"))
        extract_python(archive, out / "runtime")

    python = find_python(out / "runtime")
    print(f"埋め込み Python: {python}", flush=True)
    install_deps(python)
    copy_app(out)
    print(f"ペイロード: {out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
