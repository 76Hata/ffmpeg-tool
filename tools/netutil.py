"""ダウンロードと SHA256 検証。標準ライブラリのみ。"""
from __future__ import annotations

import hashlib
import sys
import urllib.request
from pathlib import Path

USER_AGENT = "VideoTool-installer/1.0"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_file(url: str, dest: Path, expected_sha256: str | None = None) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    print(f"ダウンロード中: {url}", flush=True)
    with urllib.request.urlopen(req, timeout=120) as resp, dest.open("wb") as out:
        total = int(resp.headers.get("Content-Length") or 0)
        read = 0
        while True:
            chunk = resp.read(1024 * 256)
            if not chunk:
                break
            out.write(chunk)
            read += len(chunk)
            if total:
                pct = read * 100 // total
                print(f"\r  {pct:3d}%  ({read // 1024} / {total // 1024} KB)", end="", flush=True)
    if total:
        print(flush=True)

    if expected_sha256:
        actual = sha256_file(dest)
        if actual.lower() != expected_sha256.lower():
            dest.unlink(missing_ok=True)
            raise RuntimeError(
                f"SHA256 が一致しません。\n  期待: {expected_sha256}\n  実際: {actual}\n  URL: {url}"
            )
        print("SHA256 検証 OK", flush=True)
    return dest
