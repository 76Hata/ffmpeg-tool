from unittest.mock import patch

import pytest

from lib.cancel import JobError
from lib.transcriber import _extract_audio_for_whisper


def test_failed_audio_conversion_records_ffmpeg_diagnostics(tmp_path):
    class FailedProcess:
        stderr = iter(['Output file does not contain any stream\n'])
        returncode = -22

        def wait(self):
            return self.returncode

    with patch('lib.transcriber.get_ffmpeg_path', return_value='ffmpeg'), \
         patch('lib.transcriber.subprocess.Popen', return_value=FailedProcess()), \
         patch('lib.transcriber.get_settings_path', return_value=tmp_path / 'settings.json'):
        with pytest.raises(JobError) as exc:
            _extract_audio_for_whisper('silent.mp4')
    assert exc.value.key == 'audio_convert_failed'
    log = (tmp_path / 'videotool.log').read_text(encoding='utf-8')
    assert 'silent.mp4' in log and 'ffmpeg' in log and 'returncode=-22' in log
    assert 'does not contain any stream' in log
