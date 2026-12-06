import re
from pathlib import Path

import pytest

from lib.cancel import CancelToken, CancelledError, JobError
from lib.lecture import capture
from lib.lecture.capture import capture_slides, detect_scene_times, frame_interval

FPS30 = 1 / 30


def _showinfo(*times):
    return ''.join(f'[Parsed_showinfo_0] n: {i} pts: {i} pts_time:{t}\n' for i, t in enumerate(times))


def _vf(cmd):
    return cmd[cmd.index('-vf') + 1]


def _is_detect(cmd):
    return 'scene' in _vf(cmd)


def _is_probe(cmd):
    return '-f' in cmd and cmd[cmd.index('-f') + 1] == 'null' and not _is_detect(cmd)


def _is_fast(cmd):
    return '-ss' in cmd


def _is_capture(cmd):
    return not _is_detect(cmd) and not _is_probe(cmd)


class FakeFfmpeg:
    """_run の差し替え。検出・先頭フレーム調査・静止画保存の各コマンドに応じた出力を返す。"""

    def __init__(self, scene_times, first=0.0, fast_offset=0.0, fast_error=False):
        self.scene_times = scene_times
        self.first = first
        self.fast_offset = fast_offset
        self.fast_error = fast_error
        self.commands = []

    def __call__(self, cmd, cancel):
        self.commands.append(cmd)
        if _is_detect(cmd):
            return _showinfo(*self.scene_times)
        if _is_probe(cmd):
            return _showinfo(self.first)
        threshold = float(re.search(r'gte\(t\\,([-\d.]+)\)', _vf(cmd)).group(1))
        if _is_fast(cmd):
            if self.fast_error:
                raise JobError('capture_ffmpeg_failed', detail='seek failed')
            Path(cmd[-1]).write_bytes(b'png')
            return _showinfo(threshold + self.fast_offset)
        Path(cmd[-1]).write_bytes(b'png')
        return _showinfo(threshold)

    @property
    def captures(self):
        return [c for c in self.commands if _is_capture(c)]


class MemoryCheckpoint:
    def __init__(self, detection=None, candidates=None):
        self.detection = detection
        self.candidates = dict(candidates or {})
        self.saved_detection = []
        self.recorded = []

    def load_detection(self):
        return self.detection

    def save_detection(self, times):
        self.saved_detection.append(list(times))

    def load_candidates(self):
        return dict(self.candidates)

    def record_candidate(self, record):
        self.recorded.append(record)


@pytest.fixture
def fake(monkeypatch):
    def install(**kwargs):
        runner = FakeFfmpeg(**kwargs)
        monkeypatch.setattr(capture, 'get_ffmpeg_path', lambda: 'ffmpeg')
        monkeypatch.setattr(capture, '_run', runner)
        return runner
    return install


def test_detect_scene_times_sorted_unique_and_finite(fake):
    runner = fake(scene_times=[3.2, 0, 3.2, -1, 1.5])
    assert detect_scene_times(Path('movie.mp4'), threshold=0.05, cancel=None) == [0.0, 1.5, 3.2]
    assert 'gt(scene\\,0.05)' in _vf(runner.commands[0])


def test_detect_scene_times_without_frames_is_error(fake):
    fake(scene_times=[])
    with pytest.raises(JobError) as error:
        detect_scene_times(Path('movie.mp4'), threshold=0.05, cancel=None)
    assert error.value.key == 'capture_no_frames'


def test_fast_capture_seeks_before_input_and_reports_frame_time(fake, tmp_path):
    runner = fake(scene_times=[0, 3.2, 8.0])
    result = capture_slides(Path('movie.mp4'), tmp_path, frame_interval=FPS30)
    assert [r['capture_time'] for r in result] == pytest.approx([0.0, 3.2, 8.0])
    assert [r['file'] for r in result] == ['images/c000001.png', 'images/c000002.png', 'images/c000003.png']
    assert all((tmp_path / r['file']).is_file() for r in result)
    assert len(runner.captures) == 3
    for cmd in runner.captures:
        assert cmd.index('-ss') < cmd.index('-i')
        assert 'setpts=PTS-STARTPTS' not in _vf(cmd)
        assert cmd[cmd.index('-frames:v') + 1] == '1'
    assert float(runner.captures[2][runner.captures[2].index('-ss') + 1]) == pytest.approx(7.0)


def test_fast_capture_publishes_image_only_after_ffmpeg_finished(fake, tmp_path):
    runner = fake(scene_times=[0, 3.2])
    capture_slides(Path('movie.mp4'), tmp_path, frame_interval=FPS30)
    written = [Path(cmd[-1]) for cmd in runner.captures]
    assert all(p.name.startswith('.') and p.name.endswith('.tmp.png') for p in written)
    assert sorted(p.name for p in (tmp_path / 'images').iterdir()) == ['c000001.png', 'c000002.png']


def test_fast_capture_uses_first_frame_offset(fake, tmp_path):
    runner = fake(scene_times=[0, 3.4], first=1.5)
    result = capture_slides(Path('movie.mp4'), tmp_path, frame_interval=FPS30)
    cmd = runner.captures[1]
    seek = float(cmd[cmd.index('-ss') + 1])
    threshold = float(re.search(r'gte\(t\\,([-\d.]+)\)', _vf(cmd)).group(1))
    assert seek == pytest.approx(3.4 + 1.5 - capture.SEEK_MARGIN)
    assert seek + threshold == pytest.approx(3.4 + 1.5)
    assert result[1]['capture_time'] == pytest.approx(3.4)


def test_first_frame_is_probed_once(fake, tmp_path):
    runner = fake(scene_times=[0, 3.2, 8.0])
    capture_slides(Path('movie.mp4'), tmp_path, frame_interval=FPS30)
    assert len([c for c in runner.commands if _is_probe(c)]) == 1


def test_wrong_landing_falls_back_to_full_decode(fake, tmp_path):
    runner = fake(scene_times=[0, 3.2], fast_offset=3.4)
    result = capture_slides(Path('movie.mp4'), tmp_path, frame_interval=FPS30)
    assert [r['capture_time'] for r in result] == pytest.approx([0.0, 3.2])
    legacy = [c for c in runner.captures if not _is_fast(c)]
    assert len(legacy) == 2
    assert all('setpts=PTS-STARTPTS' in _vf(c) for c in legacy)
    assert [p.name for p in sorted((tmp_path / 'images').iterdir())] == ['c000001.png', 'c000002.png']


def test_ffmpeg_failure_on_seek_falls_back_to_full_decode(fake, tmp_path):
    runner = fake(scene_times=[0, 3.2], fast_error=True)
    result = capture_slides(Path('movie.mp4'), tmp_path, frame_interval=FPS30)
    assert [r['capture_time'] for r in result] == pytest.approx([0.0, 3.2])
    assert len([c for c in runner.captures if not _is_fast(c)]) == 2


def test_without_frame_interval_uses_full_decode_only(fake, tmp_path):
    runner = fake(scene_times=[0, 3.2])
    capture_slides(Path('movie.mp4'), tmp_path)
    assert runner.captures and not any(_is_fast(c) for c in runner.captures)
    assert not any(_is_probe(c) for c in runner.commands)


def test_save_scale_does_not_change_detection_filter(fake, tmp_path):
    runner = fake(scene_times=[0, 3.2])
    capture_slides(Path('movie.mp4'), tmp_path, output_resolution=(640, 360), frame_interval=FPS30)
    detect = _vf(runner.commands[0])
    save = _vf(runner.captures[0])
    assert 'scale=320:-2' in detect
    assert '640' not in detect
    assert 'min(iw\\,640)' in save and 'min(ih\\,360)' in save
    assert 'force_original_aspect_ratio=decrease' in save


def test_full_decode_fallback_keeps_scale(fake, tmp_path):
    runner = fake(scene_times=[0], fast_error=True)
    capture_slides(Path('movie.mp4'), tmp_path, output_resolution=(640, 360), frame_interval=FPS30)
    legacy = [c for c in runner.captures if not _is_fast(c)][0]
    assert 'min(iw\\,640)' in _vf(legacy)


def test_threshold_is_in_detection_filter(fake, tmp_path):
    runner = fake(scene_times=[0])
    capture_slides(Path('movie.mp4'), tmp_path, threshold=0.02)
    assert 'gt(scene\\,0.02)' in _vf(runner.commands[0])


def test_progress_is_reported_for_each_candidate(fake, tmp_path):
    fake(scene_times=[0, 3.2])
    seen = []
    capture_slides(Path('movie.mp4'), tmp_path, progress_cb=lambda ratio, key, **kw: seen.append((ratio, key, kw)),
                   frame_interval=FPS30)
    assert seen == [(0.5, 'capture_progress', {'current': 1, 'total': 2}),
                    (1.0, 'capture_progress', {'current': 2, 'total': 2})]


def test_invalid_scene_times_fail_before_any_capture(fake, tmp_path):
    runner = fake(scene_times=[0, 3.2])
    with pytest.raises(JobError) as error:
        capture_slides(Path('movie.mp4'), tmp_path, duration=3.0, frame_interval=FPS30)
    assert error.value.key == 'invalid_timestamps'
    assert runner.captures == []


def test_checkpoint_receives_detection_and_each_candidate(fake, tmp_path):
    fake(scene_times=[0, 3.2])
    checkpoint = MemoryCheckpoint()
    capture_slides(Path('movie.mp4'), tmp_path, checkpoint=checkpoint, frame_interval=FPS30)
    assert checkpoint.saved_detection == [[0.0, 3.2]]
    assert [r['id'] for r in checkpoint.recorded] == ['c000001', 'c000002']


def test_each_candidate_is_recorded_while_its_image_exists(fake, tmp_path):
    fake(scene_times=[0, 3.2])
    seen = []

    class Checking(MemoryCheckpoint):
        def record_candidate(self, record):
            seen.append((tmp_path / record['file']).is_file())
            super().record_candidate(record)

    capture_slides(Path('movie.mp4'), tmp_path, checkpoint=Checking(), frame_interval=FPS30)
    assert seen == [True, True]


def test_resume_reuses_cached_detection_and_finished_candidates(fake, tmp_path):
    runner = fake(scene_times=[99])
    (tmp_path / 'images').mkdir()
    (tmp_path / 'images' / 'c000001.png').write_bytes(b'old')
    done = {'id': 'c000001', 'file': 'images/c000001.png', 'start_time': 0.0, 'capture_time': 0.0,
            'status': 'selected', 'reason': None, 'merged_into': None}
    checkpoint = MemoryCheckpoint(detection=[0.0, 3.2], candidates={'c000001': done})
    result = capture_slides(Path('movie.mp4'), tmp_path, checkpoint=checkpoint, frame_interval=FPS30)
    assert [r['id'] for r in result] == ['c000001', 'c000002']
    assert result[0] is done or result[0] == done
    assert (tmp_path / 'images' / 'c000001.png').read_bytes() == b'old'
    assert not any(_is_detect(c) for c in runner.commands)
    assert len(runner.captures) == 1
    assert [r['id'] for r in checkpoint.recorded] == ['c000002']
    assert checkpoint.saved_detection == []


def test_resume_recaptures_when_record_has_no_image_or_other_time(fake, tmp_path):
    runner = fake(scene_times=[99])
    (tmp_path / 'images').mkdir()
    (tmp_path / 'images' / 'c000002.png').write_bytes(b'')
    stale = {'c000001': {'id': 'c000001', 'file': 'images/c000001.png', 'start_time': 0.0, 'capture_time': 0.0},
             'c000002': {'id': 'c000002', 'file': 'images/c000002.png', 'start_time': 9.9, 'capture_time': 9.9}}
    checkpoint = MemoryCheckpoint(detection=[0.0, 3.2], candidates=stale)
    capture_slides(Path('movie.mp4'), tmp_path, checkpoint=checkpoint, frame_interval=FPS30)
    assert len(runner.captures) == 2
    assert (tmp_path / 'images' / 'c000002.png').read_bytes() == b'png'


def test_failure_keeps_finished_images_and_removes_temporary_file(monkeypatch, tmp_path):
    calls = {'n': 0}
    runner = FakeFfmpeg(scene_times=[0, 3.2, 8.0])

    def flaky(cmd, cancel):
        if _is_capture(cmd):
            calls['n'] += 1
            if calls['n'] == 3:
                Path(cmd[-1]).write_bytes(b'half-written')
                raise JobError('capture_ffmpeg_failed', detail='boom')
        return runner(cmd, cancel)

    monkeypatch.setattr(capture, 'get_ffmpeg_path', lambda: 'ffmpeg')
    monkeypatch.setattr(capture, '_run', flaky)
    checkpoint = MemoryCheckpoint()
    with pytest.raises(JobError):
        capture_slides(Path('movie.mp4'), tmp_path, checkpoint=checkpoint)
    assert sorted(p.name for p in (tmp_path / 'images').iterdir()) == ['c000001.png', 'c000002.png']
    assert [r['id'] for r in checkpoint.recorded] == ['c000001', 'c000002']


def test_cancel_keeps_finished_images(monkeypatch, tmp_path):
    token = CancelToken()
    runner = FakeFfmpeg(scene_times=[0, 3.2, 8.0])
    monkeypatch.setattr(capture, 'get_ffmpeg_path', lambda: 'ffmpeg')
    monkeypatch.setattr(capture, '_run', runner)
    checkpoint = MemoryCheckpoint()

    def progress(ratio, key, **kw):
        if kw['current'] == 2:
            token.cancel()

    with pytest.raises(CancelledError):
        capture_slides(Path('movie.mp4'), tmp_path, progress_cb=progress, cancel=token, checkpoint=checkpoint)
    assert sorted(p.name for p in (tmp_path / 'images').iterdir()) == ['c000001.png', 'c000002.png']
    assert len(checkpoint.recorded) == 2


def test_cancelled_before_start(tmp_path):
    token = CancelToken()
    token.cancel()
    with pytest.raises(CancelledError):
        capture_slides(Path('movie.mp4'), tmp_path, cancel=token)


@pytest.mark.parametrize('threshold', [float('nan'), float('inf'), -0.1, 1.1, '0.05', True])
def test_invalid_threshold_rejected_before_ffmpeg(tmp_path, monkeypatch, threshold):
    monkeypatch.setattr(capture, 'get_ffmpeg_path', lambda: pytest.fail('invalid value invoked ffmpeg'))
    with pytest.raises(ValueError):
        capture_slides(tmp_path / 'video.mp4', tmp_path, threshold=threshold)


@pytest.mark.parametrize('resolution', [(0, 360), (-1, 360), (640, 0), (True, 360), (640,), '640x360'])
def test_invalid_resolution_rejected_before_ffmpeg(tmp_path, monkeypatch, resolution):
    monkeypatch.setattr(capture, 'get_ffmpeg_path', lambda: pytest.fail('invalid value invoked ffmpeg'))
    with pytest.raises(ValueError):
        capture_slides(tmp_path / 'video.mp4', tmp_path, output_resolution=resolution)


@pytest.mark.parametrize('stream,expected', [
    ({'avg_frame_rate': '30000/1001', 'r_frame_rate': '30000/1001'}, 1001 / 30000),
    ({'avg_frame_rate': '0/0', 'r_frame_rate': '25/1'}, 0.04),
    ({'avg_frame_rate': '2/1'}, 0.5),
    ({'avg_frame_rate': '0/0', 'r_frame_rate': '0/0'}, None),
    ({'avg_frame_rate': 'abc'}, None),
    ({'avg_frame_rate': '1/1000000'}, None),
    ({}, None),
])
def test_frame_interval_from_probe_stream(stream, expected):
    result = frame_interval(stream)
    if expected is None:
        assert result is None
    else:
        assert result == pytest.approx(expected)
