import hashlib
import io
import zipfile
from unittest.mock import patch

import pytest

from tools import fetch_ffmpeg, netutil


def archive_bytes():
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w') as zf:
        zf.writestr('ffmpeg-release/bin/ffmpeg.exe', b'MZ ffmpeg')
        zf.writestr('ffmpeg-release/bin/ffprobe.exe', b'MZ ffprobe')
    return data.getvalue()


class Response(io.BytesIO):
    headers = {}


def test_windows_fetch_verifies_and_extracts_both_executables(tmp_path):
    payload = archive_bytes()
    spec = {'windows-amd64': {'version': 'test', 'source': 'test', 'archives': [{
        'url': 'https://example.test/ffmpeg.zip',
        'sha256': hashlib.sha256(payload).hexdigest(),
        'binaries': ['ffmpeg.exe', 'ffprobe.exe'],
    }]}}
    with patch.object(fetch_ffmpeg, 'load_pins', return_value=spec), \
         patch.object(fetch_ffmpeg, 'detect_pin_key', return_value='windows-amd64'), \
         patch.object(fetch_ffmpeg.platform, 'system', return_value='Windows'), \
         patch.object(netutil.urllib.request, 'urlopen', return_value=Response(payload)):
        result = fetch_ffmpeg.fetch_ffmpeg(tmp_path)
    assert (result / 'ffmpeg.exe').read_bytes() == b'MZ ffmpeg'
    assert (result / 'ffprobe.exe').read_bytes() == b'MZ ffprobe'


def test_invalid_checksum_does_not_install_files(tmp_path):
    spec = {'windows-amd64': {'version': 'test', 'source': 'test', 'archives': [{
        'url': 'https://example.test/ffmpeg.zip', 'sha256': '0' * 64,
        'binaries': ['ffmpeg.exe', 'ffprobe.exe'],
    }]}}
    with patch.object(fetch_ffmpeg, 'load_pins', return_value=spec), \
         patch.object(fetch_ffmpeg, 'detect_pin_key', return_value='windows-amd64'), \
         patch.object(netutil.urllib.request, 'urlopen', return_value=Response(archive_bytes())):
        with pytest.raises(RuntimeError, match='SHA256'):
            fetch_ffmpeg.fetch_ffmpeg(tmp_path)
    assert not list((tmp_path / 'bin').iterdir())
