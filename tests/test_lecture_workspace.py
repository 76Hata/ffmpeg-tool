import json
import logging

import pytest

from lib.cancel import JobError
from lib.lecture.workspace import LectureWorkspace, partial_dir_for

OPTIONS = {'scene_threshold': 0.05, 'output_resolution': None}


def make(tmp_path, sha='a' * 64, options=None):
    workspace = LectureWorkspace(partial_dir_for(tmp_path, 'movie'))
    workspace.open(sha, options or OPTIONS)
    return workspace


def test_partial_directory_name_is_next_to_final_output(tmp_path):
    assert partial_dir_for(tmp_path, 'movie') == tmp_path / 'movie_lecture.partial'


def test_open_creates_directory_with_bookkeeping_inside(tmp_path):
    workspace = make(tmp_path)
    assert workspace.directory.is_dir()
    assert (workspace.directory / '.work' / 'state.json').is_file()


def test_reopen_with_same_source_and_options_succeeds(tmp_path):
    make(tmp_path)
    make(tmp_path)


def test_reopen_accepts_tuple_resolution_as_same_options(tmp_path):
    make(tmp_path, options={'scene_threshold': 0.05, 'output_resolution': (1280, 720)})
    make(tmp_path, options={'scene_threshold': 0.05, 'output_resolution': [1280, 720]})


@pytest.mark.parametrize('sha,options', [
    ('b' * 64, OPTIONS),
    ('a' * 64, {'scene_threshold': 0.02, 'output_resolution': None}),
    ('a' * 64, {'scene_threshold': 0.05, 'output_resolution': (640, 360)}),
])
def test_reopen_with_different_source_or_options_is_rejected_without_touching_files(tmp_path, sha, options):
    workspace = make(tmp_path)
    (workspace.directory / 'images').mkdir()
    (workspace.directory / 'images' / 'c000001.png').write_bytes(b'png')
    with pytest.raises(JobError) as error:
        make(tmp_path, sha=sha, options=options)
    assert error.value.key == 'partial_mismatch'
    assert error.value.kwargs['path'] == str(workspace.directory)
    assert (workspace.directory / 'images' / 'c000001.png').read_bytes() == b'png'


def test_existing_directory_without_state_is_rejected(tmp_path):
    directory = partial_dir_for(tmp_path, 'movie')
    directory.mkdir()
    (directory / 'user-file.txt').write_text('keep', encoding='utf-8')
    with pytest.raises(JobError) as error:
        LectureWorkspace(directory).open('a' * 64, OPTIONS)
    assert error.value.key == 'partial_mismatch'
    assert (directory / 'user-file.txt').read_text(encoding='utf-8') == 'keep'


def test_empty_leftover_directory_is_initialised(tmp_path):
    directory = partial_dir_for(tmp_path, 'movie')
    (directory / '.work').mkdir(parents=True)
    LectureWorkspace(directory).open('a' * 64, OPTIONS)
    assert (directory / '.work' / 'state.json').is_file()


def test_corrupt_state_is_rejected(tmp_path):
    workspace = make(tmp_path)
    (workspace.directory / '.work' / 'state.json').write_text('{broken', encoding='utf-8')
    with pytest.raises(JobError) as error:
        make(tmp_path)
    assert error.value.key == 'partial_mismatch'


def test_detection_round_trip_and_missing(tmp_path):
    workspace = make(tmp_path)
    assert workspace.load_detection() is None
    workspace.save_detection([0.0, 1.5, 3.25])
    assert workspace.load_detection() == [0.0, 1.5, 3.25]


@pytest.mark.parametrize('content', ['{broken', '{"times": "x"}', '{"times": [1, "a"]}', '{"times": [2, 1]}',
                                     '{"times": [NaN]}', '{"times": []}'])
def test_unusable_detection_cache_is_ignored(tmp_path, content, caplog):
    workspace = make(tmp_path)
    (workspace.directory / '.work' / 'detection.json').write_text(content, encoding='utf-8')
    with caplog.at_level(logging.WARNING):
        assert workspace.load_detection() is None


def test_candidates_round_trip_and_last_record_wins(tmp_path):
    workspace = make(tmp_path)
    assert workspace.load_candidates() == {}
    workspace.record_candidate({'id': 'c000001', 'start_time': 0.0})
    workspace.record_candidate({'id': 'c000002', 'start_time': 3.2})
    workspace.record_candidate({'id': 'c000002', 'start_time': 3.3})
    assert workspace.load_candidates() == {'c000001': {'id': 'c000001', 'start_time': 0.0},
                                           'c000002': {'id': 'c000002', 'start_time': 3.3}}


def test_truncated_last_candidate_line_is_ignored(tmp_path, caplog):
    workspace = make(tmp_path)
    workspace.record_candidate({'id': 'c000001', 'start_time': 0.0})
    with (workspace.directory / '.work' / 'candidates.jsonl').open('a', encoding='utf-8') as f:
        f.write('{"id": "c000002", "star')
    with caplog.at_level(logging.WARNING):
        assert list(workspace.load_candidates()) == ['c000001']
    assert caplog.records


def test_transcript_completion_is_matched_by_signature(tmp_path):
    workspace = make(tmp_path)
    signature = {'model_size': 'medium', 'language': 'ja', 'json': True}
    assert not workspace.transcript_done(signature)
    workspace.mark_transcript_done(signature)
    reopened = make(tmp_path)
    assert reopened.transcript_done(signature)
    assert not reopened.transcript_done({'model_size': 'base', 'language': 'ja', 'json': True})
    assert not reopened.transcript_done({'model_size': 'medium', 'language': 'ja', 'json': False})


def test_discard_bookkeeping_removes_only_work_directory(tmp_path):
    workspace = make(tmp_path)
    (workspace.directory / 'images.json').write_text('{}', encoding='utf-8')
    LectureWorkspace.discard_bookkeeping(workspace.directory)
    assert not (workspace.directory / '.work').exists()
    assert (workspace.directory / 'images.json').is_file()


def test_discard_bookkeeping_logs_instead_of_raising(tmp_path, monkeypatch, caplog):
    workspace = make(tmp_path)

    def broken(*args, **kwargs):
        raise PermissionError('locked')

    monkeypatch.setattr('lib.lecture.workspace.shutil.rmtree', broken)
    with caplog.at_level(logging.WARNING):
        LectureWorkspace.discard_bookkeeping(workspace.directory)
    assert any('locked' in (r.exc_text or '') or r.exc_info for r in caplog.records)


def test_state_file_is_valid_json(tmp_path):
    workspace = make(tmp_path)
    state = json.loads((workspace.directory / '.work' / 'state.json').read_text(encoding='utf-8'))
    assert state['source_sha256'] == 'a' * 64
    assert state['options'] == {'scene_threshold': 0.05, 'output_resolution': None}
