"""実 FFmpeg を使った統合テスト。FFmpeg が無い環境ではスキップする。"""
import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from lib.cancel import CancelToken, CancelledError
from lib.ffmpeg_utils import get_ffmpeg_path, get_ffprobe_path
from lib.lecture import capture
from lib.lecture.capture import capture_slides
from lib.lecture.models import LectureOptions
from lib.lecture.use_case import run_lecture_job
from lib.lecture.workspace import partial_dir_for

try:
    FFMPEG = get_ffmpeg_path()
except RuntimeError:
    FFMPEG = None

pytestmark = pytest.mark.skipif(FFMPEG is None, reason='ffmpeg が見つからない')

SEGMENT_SECONDS = 3.37
COLOURS = ['red', 'blue', 'green', 'yellow', 'white', 'gray']
FPS = 30


def ffmpeg(*args):
    subprocess.run([FFMPEG, '-hide_banner', '-loglevel', 'error', '-y', *args], check=True,
                   stdin=subprocess.DEVNULL)


@pytest.fixture(scope='module')
def videos(tmp_path_factory):
    """色が小数秒で切り替わる動画と、開始時刻をずらした同内容の動画。"""
    root = tmp_path_factory.mktemp('videos')
    inputs = []
    for colour in COLOURS:
        inputs += ['-f', 'lavfi', '-i', f'color=c={colour}:s=320x180:r={FPS}:d={SEGMENT_SECONDS}']
    graph = ''.join(f'[{i}]' for i in range(len(COLOURS))) + f'concat=n={len(COLOURS)}:v=1:a=0[v]'
    base = root / 'base.mp4'
    ffmpeg(*inputs, '-filter_complex', graph, '-map', '[v]', '-c:v', 'libx264', '-g', '250',
           '-pix_fmt', 'yuv420p', str(base))
    ffmpeg('-i', str(base), '-c', 'copy', '-output_ts_offset', '2.5', str(root / 'offset.mp4'))
    ffmpeg('-i', str(base), '-c', 'copy', '-f', 'mpegts', str(root / 'offset.ts'))
    # 音声が先に始まり、映像が 1.2 秒遅れて始まる（先頭フレームの時刻が 0 でない）。
    ffmpeg('-itsoffset', '1.2', '-i', str(base), '-f', 'lavfi', '-i', f'sine=frequency=440:duration={SEGMENT_SECONDS * len(COLOURS) + 2}',
           '-map', '0:v', '-map', '1:a', '-c:v', 'copy', '-c:a', 'aac', str(root / 'late_video.mp4'))
    return root


def test_late_video_fixture_really_starts_late(videos):
    result = subprocess.run([get_ffprobe_path(), '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                             'stream=start_time', '-of', 'csv=p=0', str(videos / 'late_video.mp4')],
                            capture_output=True, text=True, check=True)
    assert abs(float(result.stdout.strip()) - 1.2) < 0.01


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run_capture(video, directory, **kwargs):
    directory.mkdir()
    return capture_slides(video, directory, **kwargs)


@pytest.mark.parametrize('name', ['base.mp4', 'offset.mp4', 'late_video.mp4', 'offset.ts'])
def test_seek_capture_returns_the_same_frames_as_full_decode(videos, tmp_path, name):
    reference = run_capture(videos / name, tmp_path / 'reference')
    fast = run_capture(videos / name, tmp_path / 'fast', frame_interval=1 / FPS)
    assert len(reference) == len(COLOURS)
    assert [r['start_time'] for r in fast] == [r['start_time'] for r in reference]
    for expected, actual in zip(reference, fast):
        assert digest(tmp_path / 'fast' / actual['file']) == digest(tmp_path / 'reference' / expected['file']), expected['id']
        assert abs(actual['capture_time'] - expected['capture_time']) < 0.01


@pytest.mark.parametrize('name', ['base.mp4', 'offset.mp4', 'late_video.mp4'])
def test_seek_capture_does_not_fall_back_for_seekable_containers(videos, tmp_path, monkeypatch, name):
    commands = []
    original = capture._run

    def spy(cmd, cancel):
        commands.append(cmd)
        return original(cmd, cancel)

    monkeypatch.setattr(capture, '_run', spy)
    run_capture(videos / name, tmp_path / 'out', frame_interval=1 / FPS)
    saves = [c for c in commands if '-frames:v' in c and '-y' in c]
    assert len(saves) == len(COLOURS)
    assert all('-ss' in c for c in saves)


def lecture_job(video, output, **kwargs):
    return run_lecture_job(video, output, LectureOptions(False, True), **kwargs)


def test_interrupted_job_keeps_images_and_rerun_finishes_only_the_rest(videos, tmp_path, monkeypatch):
    video = tmp_path / 'lecture.mp4'
    video.write_bytes((videos / 'offset.mp4').read_bytes())
    token = CancelToken()

    def stop_after_three(ratio, key, **kw):
        if key == 'capture_progress' and kw['current'] == 3:
            token.cancel()

    with pytest.raises(CancelledError):
        lecture_job(video, tmp_path, progress_cb=stop_after_three, cancel=token)
    partial = partial_dir_for(tmp_path, 'lecture')
    assert sorted(p.name for p in (partial / 'images').iterdir()) == ['c000001.png', 'c000002.png', 'c000003.png']
    assert not (tmp_path / 'lecture_lecture').exists()

    commands = []
    original = capture._run
    monkeypatch.setattr(capture, '_run', lambda cmd, cancel: (commands.append(cmd), original(cmd, cancel))[1])
    result = lecture_job(video, tmp_path)
    saves = [c for c in commands if '-frames:v' in c and '-y' in c]
    assert len(saves) == len(COLOURS) - 3
    assert not any('scene' in c[c.index('-vf') + 1] for c in commands if '-vf' in c)
    doc = json.loads(result.images_json.read_text(encoding='utf-8'))
    assert len(doc['candidates']) == len(COLOURS)
    assert {p.name for p in result.output_dir.iterdir()} == {'images', 'images.json'}
    assert sorted(p.name for p in (result.output_dir / 'images').iterdir()) == [f'c{i:06d}.png' for i in range(1, 7)]
    assert not partial.exists()
