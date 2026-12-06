from pathlib import Path
from unittest.mock import patch

import pytest

from lib.cancel import CancelToken, CancelledError, JobError
from lib.lecture.capture import capture_slides


def test_candidates_keep_frame_pts_and_full_size_command(tmp_path):
    commands = []

    def run(cmd, cancel):
        commands.append(cmd)
        if '-f' in cmd:
            return '[Parsed_showinfo_0] n: 0 pts: 0 pts_time:0\n[Parsed_showinfo_0] n: 1 pts: 32 pts_time:3.2\n'
        Path(cmd[-1]).write_bytes(b'png')
        return '[Parsed_showinfo_0] n: 0 pts: 0 pts_time:3.24\n' if len(commands) == 3 else '[Parsed_showinfo_0] n: 0 pts: 0 pts_time:0\n'

    with patch('lib.lecture.capture.get_ffmpeg_path', return_value='ffmpeg'), patch('lib.lecture.capture._run', side_effect=run):
        result = capture_slides(Path('movie.mp4'), tmp_path)
    assert [x['capture_time'] for x in result] == [0, 3.24]
    assert result[1]['file'] == 'images/c000002.png'
    assert 'scale=' in ' '.join(commands[0])
    assert 'scale=' not in ' '.join(commands[1])


def test_cancelled_before_start(tmp_path):
    token = CancelToken()
    token.cancel()
    with pytest.raises(CancelledError):
        capture_slides(Path('movie.mp4'), tmp_path, cancel=token)


def test_no_frames_is_error(tmp_path):
    with patch('lib.lecture.capture.get_ffmpeg_path', return_value='ffmpeg'), patch('lib.lecture.capture._run', return_value=''):
        with pytest.raises(JobError):
            capture_slides(Path('movie.mp4'), tmp_path)
