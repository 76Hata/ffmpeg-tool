import json
from pathlib import Path

import pytest

from lib.cancel import CancelToken, CancelledError, JobError
from lib.lecture.models import LectureOptions
from lib.lecture.use_case import run_lecture_job
from lib.lecture.workspace import partial_dir_for

VIDEO = {'format': {'duration': '10'}, 'streams': [{'codec_type': 'video', 'start_time': '0'}]}
VIDEO_AUDIO = {'format': {'duration': '10'}, 'streams': [{'codec_type': 'video'}, {'codec_type': 'audio'}]}


def candidate(index, start):
    name = f'c{index:06d}'
    return {'id': name, 'file': f'images/{name}.png', 'start_time': start, 'capture_time': start,
            'status': 'selected', 'reason': None, 'merged_into': None}


def make_capture(times=(0.0, 3.0), fail_at=None, calls=None):
    """capture_slides の代役。チェックポイントを使って1枚ずつ保存・記録する。"""
    def capture(source, directory, progress_cb=None, cancel=None, *, checkpoint=None, **kwargs):
        if calls is not None:
            calls.append(dict(kwargs, checkpoint=checkpoint))
        (directory / 'images').mkdir(exist_ok=True)
        done = checkpoint.load_candidates() if checkpoint else {}
        if checkpoint and checkpoint.load_detection() is None:
            checkpoint.save_detection(list(times))
        result = []
        for index, start in enumerate(times, 1):
            record = candidate(index, start)
            if record['id'] in done:
                result.append(done[record['id']])
                continue
            if fail_at == index:
                raise RuntimeError('failed')
            (directory / record['file']).write_bytes(b'image')
            if checkpoint:
                checkpoint.record_candidate(record)
            result.append(record)
        return result
    return capture


def patch_probe(monkeypatch, info):
    monkeypatch.setattr('lib.lecture.use_case.probe_video', lambda _: info)


def video(tmp_path, name='video.mp4'):
    src = tmp_path / name
    src.write_bytes(b'video')
    return src


def test_capture_manifest_and_existing_collision(tmp_path, monkeypatch):
    src = video(tmp_path, 'lecture.mp4')
    patch_probe(monkeypatch, VIDEO)
    monkeypatch.setattr('lib.lecture.use_case.capture_slides', make_capture(times=(0.0,)))
    result = run_lecture_job(src, tmp_path, LectureOptions(False, True))
    doc = json.loads(result.images_json.read_text(encoding='utf-8'))
    assert doc['selected'] == [{'candidate_id': 'c000001', 'start_time': 0.0}]
    assert doc['candidates'][0]['capture_time'] == 0.0
    with pytest.raises(JobError) as error:
        run_lecture_job(src, tmp_path, LectureOptions(False, True))
    assert error.value.key == 'output_exists'


def test_published_folder_has_no_bookkeeping_and_no_partial_left(tmp_path, monkeypatch):
    src = video(tmp_path)
    patch_probe(monkeypatch, VIDEO)
    monkeypatch.setattr('lib.lecture.use_case.capture_slides', make_capture())
    result = run_lecture_job(src, tmp_path, LectureOptions(False, True))
    assert {p.name for p in result.output_dir.iterdir()} == {'images', 'images.json'}
    assert not partial_dir_for(tmp_path, 'video').exists()
    assert {p.name for p in tmp_path.iterdir()} == {'video.mp4', 'video_lecture'}


def test_failure_keeps_finished_images_in_partial_and_does_not_publish(tmp_path, monkeypatch):
    src = video(tmp_path, 'x.mp4')
    patch_probe(monkeypatch, VIDEO)
    monkeypatch.setattr('lib.lecture.use_case.capture_slides', make_capture(times=(0.0, 3.0, 6.0), fail_at=3))
    with pytest.raises(RuntimeError):
        run_lecture_job(src, tmp_path, LectureOptions(False, True))
    assert not (tmp_path / 'x_lecture').exists()
    assert not list(tmp_path.glob('.x_lecture-*'))
    partial = partial_dir_for(tmp_path, 'x')
    assert sorted(p.name for p in (partial / 'images').iterdir()) == ['c000001.png', 'c000002.png']


def test_rerun_resumes_from_partial_and_publishes(tmp_path, monkeypatch):
    src = video(tmp_path, 'x.mp4')
    patch_probe(monkeypatch, VIDEO)
    monkeypatch.setattr('lib.lecture.use_case.capture_slides', make_capture(times=(0.0, 3.0, 6.0), fail_at=3))
    with pytest.raises(RuntimeError):
        run_lecture_job(src, tmp_path, LectureOptions(False, True))
    created = []
    resumed = make_capture(times=(0.0, 3.0, 6.0))

    def spy(source, directory, **kwargs):
        before = set(kwargs['checkpoint'].load_candidates())
        created.append(before)
        return resumed(source, directory, **kwargs)

    monkeypatch.setattr('lib.lecture.use_case.capture_slides', spy)
    result = run_lecture_job(src, tmp_path, LectureOptions(False, True))
    assert created == [{'c000001', 'c000002'}]
    doc = json.loads(result.images_json.read_text(encoding='utf-8'))
    assert [c['id'] for c in doc['candidates']] == ['c000001', 'c000002', 'c000003']
    assert sorted(p.name for p in (result.output_dir / 'images').iterdir()) == ['c000001.png', 'c000002.png', 'c000003.png']
    assert not partial_dir_for(tmp_path, 'x').exists()
    assert {p.name for p in result.output_dir.iterdir()} == {'images', 'images.json'}


def test_rerun_with_other_threshold_is_rejected_and_keeps_partial(tmp_path, monkeypatch):
    src = video(tmp_path, 'x.mp4')
    patch_probe(monkeypatch, VIDEO)
    monkeypatch.setattr('lib.lecture.use_case.capture_slides', make_capture(fail_at=2))
    with pytest.raises(RuntimeError):
        run_lecture_job(src, tmp_path, LectureOptions(False, True, scene_threshold=0.05))
    monkeypatch.setattr('lib.lecture.use_case.capture_slides', lambda *a, **k: pytest.fail('capture must not run'))
    with pytest.raises(JobError) as error:
        run_lecture_job(src, tmp_path, LectureOptions(False, True, scene_threshold=0.02))
    assert error.value.key == 'partial_mismatch'
    assert (partial_dir_for(tmp_path, 'x') / 'images' / 'c000001.png').is_file()


def test_rerun_with_other_source_is_rejected(tmp_path, monkeypatch):
    src = video(tmp_path, 'x.mp4')
    patch_probe(monkeypatch, VIDEO)
    monkeypatch.setattr('lib.lecture.use_case.capture_slides', make_capture(fail_at=2))
    with pytest.raises(RuntimeError):
        run_lecture_job(src, tmp_path, LectureOptions(False, True))
    src.write_bytes(b'different video')
    with pytest.raises(JobError) as error:
        run_lecture_job(src, tmp_path, LectureOptions(False, True))
    assert error.value.key == 'partial_mismatch'


def test_cancel_during_capture_keeps_partial(tmp_path, monkeypatch):
    src = video(tmp_path, 'x.mp4')
    patch_probe(monkeypatch, VIDEO)

    def cancelling(source, directory, **kwargs):
        make_capture(times=(0.0,))(source, directory, **kwargs)
        raise CancelledError()

    monkeypatch.setattr('lib.lecture.use_case.capture_slides', cancelling)
    with pytest.raises(CancelledError):
        run_lecture_job(src, tmp_path, LectureOptions(False, True))
    assert (partial_dir_for(tmp_path, 'x') / 'images' / 'c000001.png').is_file()
    assert not (tmp_path / 'x_lecture').exists()


def test_cancel_while_hashing_creates_no_folder(tmp_path, monkeypatch):
    src = video(tmp_path, 'x.mp4')
    patch_probe(monkeypatch, VIDEO)
    token = CancelToken()
    token.cancel()
    with pytest.raises(CancelledError):
        run_lecture_job(src, tmp_path, LectureOptions(False, True), cancel=token)
    assert {p.name for p in tmp_path.iterdir()} == {'x.mp4'}


def test_capture_receives_checkpoint_duration_and_frame_interval(tmp_path, monkeypatch):
    src = video(tmp_path)
    info = {'format': {'duration': '10'},
            'streams': [{'codec_type': 'video', 'start_time': '0', 'avg_frame_rate': '25/1'}]}
    patch_probe(monkeypatch, info)
    calls = []
    monkeypatch.setattr('lib.lecture.use_case.capture_slides', make_capture(calls=calls))
    run_lecture_job(src, tmp_path, LectureOptions(False, True))
    assert calls[0]['duration'] == 10.0
    assert calls[0]['frame_interval'] == pytest.approx(0.04)
    assert calls[0]['checkpoint'] is not None


def test_unknown_frame_rate_disables_fast_capture(tmp_path, monkeypatch):
    src = video(tmp_path)
    patch_probe(monkeypatch, VIDEO)
    calls = []
    monkeypatch.setattr('lib.lecture.use_case.capture_slides', make_capture(calls=calls))
    run_lecture_job(src, tmp_path, LectureOptions(False, True))
    assert calls[0]['frame_interval'] is None


def test_timestamp_json_is_created_from_single_transcription(tmp_path, monkeypatch):
    src = tmp_path / 'audio.wav'
    src.write_bytes(b'audio')
    patch_probe(monkeypatch, {'format': {'duration': '10'}, 'streams': [{'codec_type': 'audio', 'start_time': '0'}]})

    def fake_transcribe(source, output, *, segment_cb, **kwargs):
        Path(output).write_text('hello', encoding='utf-8')
        segment_cb({'start_time': 1.0, 'end_time': 2.0, 'text': 'hello'})
        return 'hello'

    monkeypatch.setattr('lib.lecture.use_case.transcribe', fake_transcribe)
    result = run_lecture_job(src, tmp_path, LectureOptions(True, False, output_txt=tmp_path / 'audio.txt'))
    doc = json.loads(result.transcript_json.read_text(encoding='utf-8'))
    assert doc['time_origin'] == 'audio_start'
    assert doc['segments'][0]['start_time'] == 1.0
    assert (tmp_path / 'audio.txt').read_text() == 'hello'


def test_transcription_json_stays_in_output_directory(tmp_path, monkeypatch):
    src = tmp_path / 'audio.wav'
    src.write_bytes(b'audio')
    patch_probe(monkeypatch, {'format': {'duration': '10'}, 'streams': [{'codec_type': 'audio'}]})

    def transcribe(source, output, *, segment_cb, **kwargs):
        Path(output).write_text('hello', encoding='utf-8')
        segment_cb({'start_time': 1, 'end_time': 2, 'text': 'hello'})

    monkeypatch.setattr('lib.lecture.use_case.transcribe', transcribe)
    (tmp_path / 'audio_lecture').mkdir()
    result = run_lecture_job(src, tmp_path, LectureOptions(True, False, output_txt=tmp_path / 'audio.txt'))
    assert result.output_dir == tmp_path
    assert result.transcript_json == tmp_path / 'audio.transcript.json'
    assert json.loads(result.transcript_json.read_text(encoding='utf-8'))['segments'][0]['text'] == 'hello'
    assert (tmp_path / 'audio.txt').read_text(encoding='utf-8') == 'hello'
    assert not list((tmp_path / 'audio_lecture').iterdir())
    assert not list(tmp_path.glob('.audio_lecture-*'))


def test_transcription_only_failure_leaves_no_temporary_folder(tmp_path, monkeypatch):
    src = tmp_path / 'audio.wav'
    src.write_bytes(b'audio')
    patch_probe(monkeypatch, {'format': {'duration': '10'}, 'streams': [{'codec_type': 'audio'}]})

    def transcribe(source, output, *, segment_cb, **kwargs):
        raise RuntimeError('model failed')

    monkeypatch.setattr('lib.lecture.use_case.transcribe', transcribe)
    with pytest.raises(RuntimeError):
        run_lecture_job(src, tmp_path, LectureOptions(True, False, output_txt=tmp_path / 'audio.txt'))
    assert {p.name for p in tmp_path.iterdir()} == {'audio.wav'}


def fake_transcribe_factory(calls):
    def transcribe(source, output, *, segment_cb, **kwargs):
        calls.append(output)
        Path(output).write_text('hello', encoding='utf-8')
        segment_cb({'start_time': 1, 'end_time': 2, 'text': 'hello'})
    return transcribe


def test_slide_and_transcript_outputs_are_published_together(tmp_path, monkeypatch):
    src = video(tmp_path)
    patch_probe(monkeypatch, VIDEO_AUDIO)
    monkeypatch.setattr('lib.lecture.use_case.transcribe', fake_transcribe_factory([]))
    monkeypatch.setattr('lib.lecture.use_case.capture_slides', make_capture(times=(0.0,)))
    result = run_lecture_job(src, tmp_path, LectureOptions(True, True, transcribe_enabled=True, output_txt=tmp_path / 'video.txt'))
    assert result.output_dir == tmp_path / 'video_lecture'
    assert (result.output_dir / 'video.txt').read_text(encoding='utf-8') == 'hello'
    assert result.transcript_json.is_file()
    assert result.images_json.is_file()
    assert (result.output_dir / 'images' / 'c000001.png').is_file()
    assert not (tmp_path / 'video.txt').exists()
    assert {p.name for p in result.output_dir.iterdir()} == {'images', 'images.json', 'video.txt', 'transcript.json'}


def test_capture_runs_before_transcription(tmp_path, monkeypatch):
    src = video(tmp_path)
    patch_probe(monkeypatch, VIDEO_AUDIO)
    order = []
    capture = make_capture(times=(0.0,))
    transcribe = fake_transcribe_factory([])
    monkeypatch.setattr('lib.lecture.use_case.capture_slides', lambda *a, **k: (order.append('capture'), capture(*a, **k))[1])
    monkeypatch.setattr('lib.lecture.use_case.transcribe', lambda *a, **k: (order.append('transcribe'), transcribe(*a, **k))[1])
    run_lecture_job(src, tmp_path, LectureOptions(True, True, transcribe_enabled=True, output_txt=tmp_path / 'video.txt'))
    assert order == ['capture', 'transcribe']


def test_combined_transcription_failure_keeps_captured_images_and_nothing_outside(tmp_path, monkeypatch):
    src = video(tmp_path)
    patch_probe(monkeypatch, VIDEO_AUDIO)

    def transcribe(source, output, **kwargs):
        raise RuntimeError('model failed')

    monkeypatch.setattr('lib.lecture.use_case.transcribe', transcribe)
    monkeypatch.setattr('lib.lecture.use_case.capture_slides', make_capture())
    with pytest.raises(RuntimeError):
        run_lecture_job(src, tmp_path, LectureOptions(True, True, transcribe_enabled=True, output_txt=tmp_path / 'video.txt'))
    assert not (tmp_path / 'video.txt').exists()
    assert not (tmp_path / 'video_lecture').exists()
    assert sorted(p.name for p in (partial_dir_for(tmp_path, 'video') / 'images').iterdir()) == ['c000001.png', 'c000002.png']


def test_rerun_after_transcription_failure_does_not_capture_again(tmp_path, monkeypatch):
    src = video(tmp_path)
    patch_probe(monkeypatch, VIDEO_AUDIO)
    captured = []
    base_capture = make_capture()

    def capture(source, directory, **kwargs):
        captured.append(set(kwargs['checkpoint'].load_candidates()))
        return base_capture(source, directory, **kwargs)

    monkeypatch.setattr('lib.lecture.use_case.capture_slides', capture)
    monkeypatch.setattr('lib.lecture.use_case.transcribe', lambda *a, **k: (_ for _ in ()).throw(RuntimeError('x')))
    options = LectureOptions(True, True, transcribe_enabled=True, output_txt=tmp_path / 'video.txt')
    with pytest.raises(RuntimeError):
        run_lecture_job(src, tmp_path, options)
    monkeypatch.setattr('lib.lecture.use_case.transcribe', fake_transcribe_factory([]))
    result = run_lecture_job(src, tmp_path, options)
    assert captured == [set(), {'c000001', 'c000002'}]
    assert (result.output_dir / 'video.txt').read_text(encoding='utf-8') == 'hello'


def test_rerun_after_publish_failure_skips_finished_transcription(tmp_path, monkeypatch):
    src = video(tmp_path)
    patch_probe(monkeypatch, VIDEO_AUDIO)
    monkeypatch.setattr('lib.lecture.use_case.capture_slides', make_capture())
    calls = []
    monkeypatch.setattr('lib.lecture.use_case.transcribe', fake_transcribe_factory(calls))
    options = LectureOptions(True, True, transcribe_enabled=True, output_txt=tmp_path / 'video.txt')
    real_rename = __import__('os').rename

    def failing_rename(source, target):
        raise OSError('folder is in use')

    monkeypatch.setattr('lib.lecture.use_case.os.rename', failing_rename)
    with pytest.raises(OSError):
        run_lecture_job(src, tmp_path, options)
    monkeypatch.setattr('lib.lecture.use_case.os.rename', real_rename)
    result = run_lecture_job(src, tmp_path, options)
    assert len(calls) == 1
    assert (result.output_dir / 'video.txt').read_text(encoding='utf-8') == 'hello'
    assert json.loads(result.transcript_json.read_text(encoding='utf-8'))['segments'][0]['text'] == 'hello'


def test_rerun_with_other_model_transcribes_again(tmp_path, monkeypatch):
    src = video(tmp_path)
    patch_probe(monkeypatch, VIDEO_AUDIO)
    monkeypatch.setattr('lib.lecture.use_case.capture_slides', make_capture())
    calls = []
    monkeypatch.setattr('lib.lecture.use_case.transcribe', fake_transcribe_factory(calls))
    real_rename = __import__('os').rename
    monkeypatch.setattr('lib.lecture.use_case.os.rename', lambda *a: (_ for _ in ()).throw(OSError('busy')))
    with pytest.raises(OSError):
        run_lecture_job(src, tmp_path, LectureOptions(True, True, transcribe_enabled=True, model_size='base', output_txt=tmp_path / 'video.txt'))
    monkeypatch.setattr('lib.lecture.use_case.os.rename', real_rename)
    run_lecture_job(src, tmp_path, LectureOptions(True, True, transcribe_enabled=True, model_size='medium', output_txt=tmp_path / 'video.txt'))
    assert len(calls) == 2


def test_no_audio_with_slides_skips_only_transcription(tmp_path, monkeypatch):
    src = video(tmp_path)
    patch_probe(monkeypatch, VIDEO)
    monkeypatch.setattr('lib.lecture.use_case.transcribe', lambda *a, **k: pytest.fail('must not transcribe'))
    monkeypatch.setattr('lib.lecture.use_case.capture_slides', make_capture(times=(0.0,)))
    result = run_lecture_job(src, tmp_path, LectureOptions(True, True, transcribe_enabled=True, output_txt=tmp_path / 'video.txt'))
    assert {p.name for p in result.output_dir.iterdir()} == {'images', 'images.json'}


@pytest.mark.parametrize('threshold', [0.30, 0.15, 0.10, 0.05, 0.02, 0.01])
def test_capture_threshold_passed_and_recorded(tmp_path, monkeypatch, threshold):
    src = video(tmp_path)
    patch_probe(monkeypatch, VIDEO)
    calls = []
    monkeypatch.setattr('lib.lecture.use_case.capture_slides', make_capture(calls=calls))
    result = run_lecture_job(src, tmp_path, LectureOptions(False, True, scene_threshold=threshold))
    doc = json.loads(result.images_json.read_text(encoding='utf-8'))
    assert [c['threshold'] for c in calls] == [threshold]
    assert doc['detector']['parameters']['threshold'] == threshold


def test_default_capture_threshold():
    assert LectureOptions(False, True).scene_threshold == 0.05


@pytest.mark.parametrize('resolution', [None, (1920, 1080), (1280, 720), (960, 540), (640, 360)])
def test_capture_resolution_passed_and_recorded(tmp_path, monkeypatch, resolution):
    src = video(tmp_path)
    patch_probe(monkeypatch, VIDEO)
    calls = []
    monkeypatch.setattr('lib.lecture.use_case.capture_slides', make_capture(calls=calls))
    result = run_lecture_job(src, tmp_path, LectureOptions(False, True, output_resolution=resolution))
    doc = json.loads(result.images_json.read_text(encoding='utf-8'))
    assert [c['output_resolution'] for c in calls] == [resolution]
    assert doc['output_resolution'] == (list(resolution) if resolution else None)
