import sys
import types
from pathlib import Path

import pytest

from lib.cancel import CancelToken, CancelledError
from lib.transcriber import transcribe


def install_model(monkeypatch, segments_factory):
    class Model:
        def __init__(self, *args, **kwargs):
            pass

        def transcribe(self, path, **kwargs):
            return segments_factory(), types.SimpleNamespace(duration=10.0)

    monkeypatch.setitem(sys.modules, 'faster_whisper', types.SimpleNamespace(WhisperModel=Model))


def segment(start, end, text):
    return types.SimpleNamespace(start=start, end=end, text=text)


def test_text_is_written_to_partial_file_while_transcribing(monkeypatch, tmp_path):
    output = tmp_path / 'out.txt'
    seen = []

    def segments():
        yield segment(0, 1, ' first ')
        seen.append((tmp_path / 'out.txt.partial').read_text(encoding='utf-8'))
        yield segment(1, 2, ' second ')
        seen.append((tmp_path / 'out.txt.partial').read_text(encoding='utf-8'))

    install_model(monkeypatch, segments)
    result = transcribe('audio.wav', str(output))
    assert seen == ['first', 'first\nsecond']
    assert result == 'first\nsecond'
    assert output.read_text(encoding='utf-8') == 'first\nsecond'
    assert not (tmp_path / 'out.txt.partial').exists()


def test_existing_output_is_untouched_until_transcription_finishes(monkeypatch, tmp_path):
    output = tmp_path / 'out.txt'
    output.write_text('previous result', encoding='utf-8')
    seen = []

    def segments():
        yield segment(0, 1, 'new')
        seen.append(output.read_text(encoding='utf-8'))
        yield segment(1, 2, 'text')

    install_model(monkeypatch, segments)
    transcribe('audio.wav', str(output))
    assert seen == ['previous result']
    assert output.read_text(encoding='utf-8') == 'new\ntext'


def test_failure_keeps_text_so_far_in_partial_file_and_leaves_output_alone(monkeypatch, tmp_path):
    output = tmp_path / 'out.txt'
    output.write_text('previous result', encoding='utf-8')

    def segments():
        yield segment(0, 1, 'first')
        yield segment(1, 2, 'second')
        raise RuntimeError('decoder crashed')

    install_model(monkeypatch, segments)
    with pytest.raises(RuntimeError):
        transcribe('audio.wav', str(output))
    assert (tmp_path / 'out.txt.partial').read_text(encoding='utf-8') == 'first\nsecond'
    assert output.read_text(encoding='utf-8') == 'previous result'


def test_cancel_keeps_text_so_far_in_partial_file(monkeypatch, tmp_path):
    token = CancelToken()
    output = tmp_path / 'out.txt'

    def segments():
        yield segment(0, 1, 'first')
        token.cancel()
        yield segment(1, 2, 'second')

    install_model(monkeypatch, segments)
    with pytest.raises(CancelledError):
        transcribe('audio.wav', str(output), cancel=token)
    assert (tmp_path / 'out.txt.partial').read_text(encoding='utf-8') == 'first'
    assert not output.exists()


def test_empty_transcription_creates_empty_output(monkeypatch, tmp_path):
    install_model(monkeypatch, lambda: iter([]))
    output = tmp_path / 'out.txt'
    assert transcribe('audio.wav', str(output)) == ''
    assert output.read_text(encoding='utf-8') == ''
    assert not Path(str(output) + '.partial').exists()


def test_rerun_overwrites_previous_partial_file(monkeypatch, tmp_path):
    output = tmp_path / 'out.txt'
    (tmp_path / 'out.txt.partial').write_text('stale text from the last attempt', encoding='utf-8')
    install_model(monkeypatch, lambda: iter([segment(0, 1, 'fresh')]))
    transcribe('audio.wav', str(output))
    assert output.read_text(encoding='utf-8') == 'fresh'
