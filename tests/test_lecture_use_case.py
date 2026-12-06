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
