import json
from pathlib import Path

import pytest

from lib.lecture.models import LectureOptions
from lib.lecture.use_case import run_lecture_job


def test_capture_manifest_and_existing_collision(tmp_path, monkeypatch):
    src = tmp_path / 'lecture.mp4'
    src.write_bytes(b'video')
    monkeypatch.setattr('lib.lecture.use_case.probe_video', lambda _: {'format': {'duration': '10'}, 'streams': [{'codec_type': 'video', 'start_time': '0'}]})
    def capture(source, directory, **kwargs):
        (directory / 'images').mkdir()
        (directory / 'images' / 'c000001.png').write_bytes(b'image')
        return [{'id': 'c000001', 'start_time': 0., 'capture_time': 0., 'file': 'images/c000001.png'}]
    monkeypatch.setattr('lib.lecture.use_case.capture_slides', capture)
    result = run_lecture_job(src, tmp_path, LectureOptions(False, True))
    doc = json.loads(result.images_json.read_text(encoding='utf-8'))
    assert doc['selected'] == [{'candidate_id': 'c000001', 'start_time': 0.0}]
    assert doc['candidates'][0]['capture_time'] == 0.0
    with pytest.raises(Exception):
        run_lecture_job(src, tmp_path, LectureOptions(False, True))


def test_failure_does_not_publish(tmp_path, monkeypatch):
    src = tmp_path / 'x.mp4'
    src.write_bytes(b'video')
    monkeypatch.setattr('lib.lecture.use_case.probe_video', lambda _: {'format': {'duration': '10'}, 'streams': [{'codec_type': 'video', 'start_time': '0'}]})
    monkeypatch.setattr('lib.lecture.use_case.capture_slides', lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError('failed')))
    with pytest.raises(RuntimeError):
        run_lecture_job(src, tmp_path, LectureOptions(False, True))
    assert not (tmp_path / 'x_lecture').exists()
    assert not list(tmp_path.glob('.x_lecture-*'))


def test_timestamp_json_is_created_from_single_transcription(tmp_path, monkeypatch):
    src = tmp_path / 'audio.wav'
    src.write_bytes(b'audio')
    monkeypatch.setattr('lib.lecture.use_case.probe_video', lambda _: {'format': {'duration': '10'}, 'streams': [{'codec_type': 'audio', 'start_time': '0'}]})
    def fake_transcribe(source, output, *, segment_cb, **kwargs):
        Path(output).write_text('hello', encoding='utf-8')
        segment_cb({'start_time': 1.0, 'end_time': 2.0, 'text': 'hello'})
        return 'hello'
    monkeypatch.setattr('lib.lecture.use_case.transcribe', fake_transcribe)
    result = run_lecture_job(src, tmp_path, LectureOptions(True, False, output_txt=tmp_path/'audio.txt'))
    doc = json.loads(result.transcript_json.read_text(encoding='utf-8'))
    assert doc['time_origin'] == 'audio_start'
    assert doc['segments'][0]['start_time'] == 1.0
    assert (tmp_path/'audio.txt').read_text() == 'hello'


def test_transcription_json_stays_in_output_directory(tmp_path, monkeypatch):
    src = tmp_path / 'audio.wav'
    src.write_bytes(b'audio')
    monkeypatch.setattr('lib.lecture.use_case.probe_video', lambda _: {'format': {'duration': '10'}, 'streams': [{'codec_type': 'audio'}]})
    def transcribe(source, output, *, segment_cb, **kwargs):
        Path(output).write_text('hello', encoding='utf-8')
        segment_cb({'start_time': 1, 'end_time': 2, 'text': 'hello'})
    monkeypatch.setattr('lib.lecture.use_case.transcribe', transcribe)
    # A previously created lecture folder must not block ordinary transcription.
    (tmp_path / 'audio_lecture').mkdir()
    result = run_lecture_job(src, tmp_path, LectureOptions(True, False, output_txt=tmp_path / 'audio.txt'))
    assert result.output_dir == tmp_path
    assert result.transcript_json == tmp_path / 'audio.transcript.json'
    assert json.loads(result.transcript_json.read_text(encoding='utf-8'))['segments'][0]['text'] == 'hello'
    assert (tmp_path / 'audio.txt').read_text(encoding='utf-8') == 'hello'
    assert not list((tmp_path / 'audio_lecture').iterdir())


def test_slide_and_transcript_outputs_are_published_together(tmp_path, monkeypatch):
    src = tmp_path / 'video.mp4'
    src.write_bytes(b'video')
    monkeypatch.setattr('lib.lecture.use_case.probe_video', lambda _: {'format': {'duration': '10'}, 'streams': [{'codec_type': 'video'}, {'codec_type': 'audio'}]})
    def transcribe(source, output, *, segment_cb, **kwargs):
        Path(output).write_text('hello', encoding='utf-8')
        segment_cb({'start_time': 1, 'end_time': 2, 'text': 'hello'})
    def capture(source, directory, **kwargs):
        (directory / 'images').mkdir()
        (directory / 'images' / 'c000001.png').write_bytes(b'image')
        return [{'id': 'c000001', 'start_time': 0., 'capture_time': 0., 'file': 'images/c000001.png'}]
    monkeypatch.setattr('lib.lecture.use_case.transcribe', transcribe)
    monkeypatch.setattr('lib.lecture.use_case.capture_slides', capture)
    result = run_lecture_job(src, tmp_path, LectureOptions(True, True, transcribe_enabled=True, output_txt=tmp_path / 'video.txt'))
    assert result.output_dir == tmp_path / 'video_lecture'
    assert (result.output_dir / 'video.txt').read_text(encoding='utf-8') == 'hello'
    assert result.transcript_json.is_file()
    assert result.images_json.is_file()
    assert (result.output_dir / 'images' / 'c000001.png').is_file()
    assert not (tmp_path / 'video.txt').exists()


def test_combined_failure_leaves_no_transcript_outside_lecture(tmp_path, monkeypatch):
    src = tmp_path / 'video.mp4'
    src.write_bytes(b'video')
    monkeypatch.setattr('lib.lecture.use_case.probe_video', lambda _: {'format': {'duration': '10'}, 'streams': [{'codec_type': 'video'}, {'codec_type': 'audio'}]})
    def transcribe(source, output, **kwargs):
        Path(output).write_text('hello', encoding='utf-8')
    monkeypatch.setattr('lib.lecture.use_case.transcribe', transcribe)
    monkeypatch.setattr('lib.lecture.use_case.capture_slides', lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError('failed')))
    with pytest.raises(RuntimeError):
        run_lecture_job(src, tmp_path, LectureOptions(True, True, transcribe_enabled=True, output_txt=tmp_path / 'video.txt'))
    assert not (tmp_path / 'video.txt').exists()
    assert not (tmp_path / 'video_lecture').exists()


@pytest.mark.parametrize('threshold', [0.30, 0.15, 0.10, 0.05, 0.02, 0.01])
def test_capture_threshold_passed_and_recorded(tmp_path, monkeypatch, threshold):
    src = tmp_path / 'video.mp4'
    src.write_bytes(b'video')
    monkeypatch.setattr('lib.lecture.use_case.probe_video', lambda _: {'format': {'duration': '10'}, 'streams': [{'codec_type': 'video'}]})
    passed = []
    def capture(source, directory, **kwargs):
        passed.append(kwargs['threshold'])
        return [{'id': 'c000001', 'start_time': 0., 'capture_time': 0., 'file': 'images/c000001.png'}]
    monkeypatch.setattr('lib.lecture.use_case.capture_slides', capture)
    result = run_lecture_job(src, tmp_path, LectureOptions(False, True, scene_threshold=threshold))
    doc = json.loads(result.images_json.read_text(encoding='utf-8'))
    assert passed == [threshold]
    assert doc['detector']['parameters']['threshold'] == threshold


def test_default_capture_threshold():
    assert LectureOptions(False, True).scene_threshold == 0.05


@pytest.mark.parametrize('threshold', [float('nan'), float('inf'), -0.1, 1.1, '0.05', True])
def test_capture_rejects_invalid_threshold_before_invoking_ffmpeg(tmp_path, monkeypatch, threshold):
    from lib.lecture.capture import capture_slides
    monkeypatch.setattr('lib.lecture.capture.get_ffmpeg_path', lambda: pytest.fail('invalid value invoked ffmpeg'))
    with pytest.raises(ValueError):
        capture_slides(tmp_path / 'video.mp4', tmp_path, threshold=threshold)


def test_capture_threshold_is_in_ffmpeg_filter(tmp_path, monkeypatch):
    from lib.lecture.capture import capture_slides
    commands = []
    monkeypatch.setattr('lib.lecture.capture.get_ffmpeg_path', lambda: 'ffmpeg')
    def run(cmd, cancel):
        commands.append(cmd)
        if str(cmd[-1]).endswith('.png'):
            Path(cmd[-1]).write_bytes(b'png')
        return 'n: 0 pts: 0 pts_time:0'
    monkeypatch.setattr('lib.lecture.capture._run', run)
    capture_slides(tmp_path / 'video.mp4', tmp_path, threshold=0.02)
    assert 'gt(scene\\,0.02)' in commands[0][commands[0].index('-vf') + 1]


@pytest.mark.parametrize('resolution', [None, (1920, 1080), (1280, 720), (960, 540), (640, 360)])
def test_capture_resolution_passed_and_recorded(tmp_path, monkeypatch, resolution):
    src = tmp_path / 'video.mp4'
    src.write_bytes(b'video')
    monkeypatch.setattr('lib.lecture.use_case.probe_video', lambda _: {'format': {'duration': '10'}, 'streams': [{'codec_type': 'video'}]})
    seen = []
    def capture(source, directory, **kwargs):
        seen.append(kwargs['output_resolution'])
        return [{'id': 'c000001', 'start_time': 0., 'capture_time': 0., 'file': 'images/c000001.png'}]
    monkeypatch.setattr('lib.lecture.use_case.capture_slides', capture)
    result = run_lecture_job(src, tmp_path, LectureOptions(False, True, output_resolution=resolution))
    doc = json.loads(result.images_json.read_text(encoding='utf-8'))
    assert seen == [resolution]
    assert doc['output_resolution'] == (list(resolution) if resolution else None)


def test_save_scale_does_not_change_detection_filter(tmp_path, monkeypatch):
    from lib.lecture.capture import capture_slides
    commands = []
    monkeypatch.setattr('lib.lecture.capture.get_ffmpeg_path', lambda: 'ffmpeg')
    def run(cmd, cancel):
        commands.append(cmd)
        if str(cmd[-1]).endswith('.png'):
            Path(cmd[-1]).write_bytes(b'png')
        return 'n: 0 pts: 0 pts_time:0'
    monkeypatch.setattr('lib.lecture.capture._run', run)
    capture_slides(tmp_path / 'video.mp4', tmp_path, output_resolution=(640, 360))
    detect = commands[0][commands[0].index('-vf') + 1]
    save = commands[1][commands[1].index('-vf') + 1]
    assert 'scale=320:-2' in detect
    assert '640' not in detect
    assert 'min(iw\\,640)' in save and 'min(ih\\,360)' in save
    assert 'force_original_aspect_ratio=decrease' in save


@pytest.mark.parametrize('resolution', [(0, 360), (-1, 360), (640, 0), (True, 360), (640,), '640x360'])
def test_invalid_resolution_rejected_before_ffmpeg(tmp_path, monkeypatch, resolution):
    from lib.lecture.capture import capture_slides
    monkeypatch.setattr('lib.lecture.capture.get_ffmpeg_path', lambda: pytest.fail('invalid value invoked ffmpeg'))
    with pytest.raises(ValueError):
        capture_slides(tmp_path / 'video.mp4', tmp_path, output_resolution=resolution)
