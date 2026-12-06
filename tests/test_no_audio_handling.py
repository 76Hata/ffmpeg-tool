from unittest.mock import patch

import pytest

from lib.cancel import JobError
from lib.ffmpeg_utils import has_audio_stream
from lib.lecture.models import LectureOptions
from lib.lecture.use_case import run_lecture_job
from lib.video_processor import extract_audio


def test_has_audio_stream_detects_audio_and_video_only():
    with patch(
        'lib.ffmpeg_utils.probe_video',
        return_value={'streams': [{'codec_type': 'video'}, {'codec_type': 'audio'}]},
    ):
        assert has_audio_stream('with-audio.mp4') is True
    with patch(
        'lib.ffmpeg_utils.probe_video',
        return_value={'streams': [{'codec_type': 'video'}]},
    ):
        assert has_audio_stream('silent.mp4') is False


def test_extract_audio_raises_no_audio_not_convert_failed(tmp_path, monkeypatch):
    src = tmp_path / 'silent.mp4'
    src.write_bytes(b'video')
    monkeypatch.setattr(
        'lib.video_processor.probe_video',
        lambda _: {'format': {'duration': '1'}, 'streams': [{'codec_type': 'video'}]},
    )

    def fail_run(*args, **kwargs):
        raise AssertionError('ffmpeg must not run for audio-less input')

    monkeypatch.setattr('lib.video_processor._run_ffmpeg', fail_run)
    with pytest.raises(JobError) as exc:
        extract_audio(str(src), str(tmp_path / 'out.mp3'))
    assert exc.value.key == 'no_audio'


def test_slide_capture_continues_when_transcript_skipped_for_no_audio(tmp_path, monkeypatch):
    src = tmp_path / 'silent.mp4'
    src.write_bytes(b'video')
    monkeypatch.setattr(
        'lib.lecture.use_case.probe_video',
        lambda _: {'format': {'duration': '10'}, 'streams': [{'codec_type': 'video', 'start_time': '0'}]},
    )

    def fail_transcribe(*args, **kwargs):
        raise AssertionError('transcription must be skipped without audio')

    def capture(source, directory, **kwargs):
        (directory / 'images').mkdir()
        (directory / 'images' / 'c000001.png').write_bytes(b'image')
        return [{'id': 'c000001', 'start_time': 0.0, 'capture_time': 0.0, 'file': 'images/c000001.png'}]

    monkeypatch.setattr('lib.lecture.use_case.transcribe', fail_transcribe)
    monkeypatch.setattr('lib.lecture.use_case.capture_slides', capture)
    result = run_lecture_job(
        src,
        tmp_path,
        LectureOptions(
            True,
            True,
            transcribe_enabled=True,
            output_txt=tmp_path / 'silent.txt',
        ),
    )
    assert result.output_dir == tmp_path / 'silent_lecture'
    assert result.images_json.is_file()
    assert result.transcript_json is None
    assert not (result.output_dir / 'silent.txt').exists()
    assert not (result.output_dir / 'transcript.json').exists()


def test_transcript_only_rejects_no_audio(tmp_path, monkeypatch):
    src = tmp_path / 'silent.mp4'
    src.write_bytes(b'video')
    monkeypatch.setattr(
        'lib.lecture.use_case.probe_video',
        lambda _: {'format': {'duration': '10'}, 'streams': [{'codec_type': 'video'}]},
    )
    monkeypatch.setattr(
        'lib.lecture.use_case.transcribe',
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError('should not transcribe')),
    )
    with pytest.raises(JobError) as exc:
        run_lecture_job(
            src,
            tmp_path,
            LectureOptions(True, False, output_txt=tmp_path / 'silent.txt'),
        )
    assert exc.value.key == 'no_audio'
