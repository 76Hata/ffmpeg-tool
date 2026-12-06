"""配布環境で faster-whisper の音声デコード互換性を検証する。"""
import importlib.util
import tempfile
import unittest
import wave
from pathlib import Path


@unittest.skipUnless(
    importlib.util.find_spec("faster_whisper") is not None,
    "faster-whisper がインストールされていません",
)
class AudioDependencyCompatibilityTest(unittest.TestCase):
    def test_decode_real_wave(self):
        from faster_whisper.audio import decode_audio

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "silence.wav"
            with wave.open(str(path), "wb") as audio:
                audio.setnchannels(1)
                audio.setsampwidth(2)
                audio.setframerate(16000)
                audio.writeframes(b"\x00\x00" * 1600)
            decoded = decode_audio(str(path), sampling_rate=16000)
            self.assertEqual(len(decoded), 1600)
