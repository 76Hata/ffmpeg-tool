"""VERSION を版数の正本として読み、タイトルと作者情報に出すことを確認する。"""
from __future__ import annotations

import plistlib
import re
from pathlib import Path

import pytest

from lib import version as version_mod
from lib.i18n import LANG_EN, LANG_JA, t
from lib.version import app_title, read_version

ROOT = Path(__file__).resolve().parent.parent


def _write(tmp_path: Path, text: str) -> Path:
    (tmp_path / "VERSION").write_text(text, encoding="utf-8")
    return tmp_path


def test_read_version_strips_whitespace_and_bom(tmp_path):
    (tmp_path / "VERSION").write_bytes(b"\xef\xbb\xbf2.0.3\r\n")
    assert read_version(tmp_path) == "2.0.3"


def test_read_version_accepts_prerelease_suffix(tmp_path):
    assert read_version(_write(tmp_path, "2.1.0-rc.1\n")) == "2.1.0-rc.1"


def test_read_version_missing_file_raises_oserror(tmp_path):
    with pytest.raises(OSError):
        read_version(tmp_path)


@pytest.mark.parametrize("text", ["", "\n", "two.zero.three", "2.0", "2.0.3\n2.0.4\n", "v2.0.3", "2.0.3 beta"])
def test_read_version_rejects_malformed_content(tmp_path, text):
    with pytest.raises(ValueError):
        read_version(_write(tmp_path, text))


def test_read_version_defaults_to_install_home(tmp_path, monkeypatch):
    _write(tmp_path, "9.8.7\n")
    monkeypatch.setenv("VIDEOTOOL_HOME", str(tmp_path))
    assert read_version() == "9.8.7"


def test_app_title_has_v_prefix():
    assert app_title("2.0.3") == "VideoTool v2.0.3"


def test_app_title_without_version_is_the_plain_name():
    assert app_title("") == "VideoTool"


def test_app_version_returns_empty_and_logs_when_unreadable(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("VIDEOTOOL_HOME", str(tmp_path))
    with caplog.at_level("ERROR", logger=version_mod.__name__):
        assert version_mod.app_version() == ""
    assert any("VERSION" in r.getMessage() for r in caplog.records)
    assert any(r.exc_info for r in caplog.records)


def test_app_version_reads_the_repository_version_file(monkeypatch):
    monkeypatch.setenv("VIDEOTOOL_HOME", str(ROOT))
    assert version_mod.app_version() == (ROOT / "VERSION").read_text(encoding="utf-8").strip()


def test_repository_version_file_is_valid():
    assert re.fullmatch(r"\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.\-]+)?", read_version(ROOT))


@pytest.mark.parametrize("lang", [LANG_JA, LANG_EN])
def test_version_label_shows_v_prefixed_version(lang):
    text = t(lang, "version", version="2.0.3")
    assert "v2.0.3" in text
    assert "{" not in text


# --- 版数の正本は VERSION だけ（個別にハードコードしない） -----------------------

_SOURCE_SUFFIXES = {".py", ".ps1", ".iss", ".cs", ".yml", ".yaml", ".sh", ".plist", ".bat", ".toml", ".json", ".txt", ".cmd"}
_SOURCE_PATHS = ("app.py", "lib", "installer", "tools", ".github", "scripts", "start.sh", "start.bat",
                 ".gitlab-ci.yml", "requirements.txt")


def _source_files():
    for name in _SOURCE_PATHS:
        base = ROOT / name
        if base.is_file():
            yield base
        elif base.is_dir():
            for path in base.rglob("*"):
                if path.is_file() and path.suffix in _SOURCE_SUFFIXES and "payload" not in path.parts:
                    yield path


def test_no_source_file_copies_the_current_version_literal():
    current = read_version(ROOT)
    pattern = re.compile(r"(?<![\d.])" + re.escape(current) + r"(?![\d.])")
    offenders = [str(p.relative_to(ROOT)) for p in _source_files()
                 if pattern.search(p.read_text(encoding="utf-8", errors="ignore"))]
    assert offenders == []


def test_windows_installer_has_no_default_version():
    iss = (ROOT / "installer" / "windows" / "setup.iss").read_text(encoding="utf-8")
    assert not re.search(r'#define\s+MyAppVersion\s+"', iss)
    assert re.search(r"#ifndef\s+MyAppVersion\s*\r?\n\s*#error", iss)
    assert "AppVersion={#MyAppVersion}" in iss


def test_windows_build_passes_version_file_to_the_installer():
    script = (ROOT / "installer" / "windows" / "build.ps1").read_text(encoding="utf-8-sig")
    assert 'Join-Path $Root "VERSION"' in script
    assert "/DMyAppVersion=$Version" in script


def test_macos_plist_uses_a_placeholder_replaced_from_version_file():
    plist = (ROOT / "installer" / "macos" / "Info.plist").read_text(encoding="utf-8")
    script = (ROOT / "installer" / "macos" / "build_pkg.sh").read_text(encoding="utf-8")
    assert plist.count("@VERSION@") == 2
    assert not re.search(r"<string>\d+\.\d+\.\d+</string>", plist)
    assert "s/@VERSION@/${VERSION}/g" in script
    assert 'VERSION="$(tr -d \'[:space:]\' < "$ROOT/VERSION")"' in script
    info = plistlib.loads(plist.replace("@VERSION@", read_version(ROOT)).encode("utf-8"))
    assert info["CFBundleShortVersionString"] == read_version(ROOT)
    assert info["CFBundleVersion"] == read_version(ROOT)


def test_release_workflow_requires_tag_to_match_version_file():
    workflow = (ROOT / ".github" / "workflows" / "release-installers.yml").read_text(encoding="utf-8")
    assert workflow.count("Verify tag matches VERSION") == 2
    assert 'v${version}' in workflow
