import sys
import types
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lib.transcriber import transcribe


class TranscriptTimestampTests(unittest.TestCase):
    def test_segments_are_reported_during_single_inference_and_txt_is_unchanged(self):
        calls = []
        class Model:
            def __init__(self, *args, **kwargs):
                pass
            def transcribe(self, path, **kwargs):
                calls.append(path)
                return iter([
                    types.SimpleNamespace(start=0.2, end=1.5, text=' first '),
                    types.SimpleNamespace(start=2.0, end=3.4, text=' second '),
                ]), types.SimpleNamespace(duration=4.0)
        collected = []
        with TemporaryDirectory() as directory, patch.dict(sys.modules, {'faster_whisper': types.SimpleNamespace(WhisperModel=Model)}):
            output = Path(directory) / 'out.txt'
            result = transcribe('audio.wav', str(output), segment_cb=collected.append)
            self.assertEqual(result, 'first\nsecond')
            self.assertEqual(output.read_text(encoding='utf-8'), result)
        self.assertEqual(len(calls), 1)
        self.assertEqual(collected, [
            {'start_time': 0.2, 'end_time': 1.5, 'text': 'first'},
            {'start_time': 2.0, 'end_time': 3.4, 'text': 'second'},
        ])

    def test_existing_call_does_not_require_callback(self):
        class Model:
            def __init__(self, *args, **kwargs):
                pass
            def transcribe(self, path, **kwargs):
                return iter([]), types.SimpleNamespace(duration=0)
        with TemporaryDirectory() as directory, patch.dict(sys.modules, {'faster_whisper': types.SimpleNamespace(WhisperModel=Model)}):
            self.assertEqual(transcribe('audio.wav', str(Path(directory) / 'out.txt')), '')
