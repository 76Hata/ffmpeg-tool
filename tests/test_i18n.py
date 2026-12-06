"""i18n のキー整合と format のユニットテスト。"""
from __future__ import annotations

import unittest

from lib.i18n import (
    LANG_EN,
    LANG_JA,
    MODE_EXTRACT,
    MODE_RESIZE,
    MODE_TRANSCRIBE,
    PRESET_KEYS,
    STATUS_CANCELLED,
    STATUS_DONE,
    STATUS_ERROR,
    STATUS_PENDING,
    STATUS_PROCESSING,
    STRINGS,
    mode_label,
    normalize_ui_lang,
    preset_label,
    status_label,
    t,
)


class I18nTests(unittest.TestCase):
    def test_key_sets_match(self) -> None:
        self.assertEqual(set(STRINGS[LANG_JA]), set(STRINGS[LANG_EN]))

    def test_partial_result_messages_name_the_folder(self) -> None:
        for lang in (LANG_JA, LANG_EN):
            for key in ("partial_mismatch", "partial_kept"):
                self.assertIn("X:/out/a_lecture.partial", t(lang, key, path="X:/out/a_lecture.partial"))

    def test_default_lang_is_english(self) -> None:
        self.assertEqual(normalize_ui_lang(None), LANG_EN)
        self.assertEqual(normalize_ui_lang("unknown"), LANG_EN)

    def test_progress_messages_both_languages(self) -> None:
        cases = {
            "extracting_audio": {},
            "loading_model": {"model": "base", "elapsed": 3},
            "transcribing": {"elapsed": 2},
            "still_working": {"elapsed": 4},
            "progress_time": {"current": "1.5", "total": "10.0"},
            "progress_done": {},
            "progress_status": {"name": "a.mp4", "msg": "Processing…"},
            "finished": {},
            "all_done": {},
            "cancelled": {},
            "ffmpeg_failed": {"code": 1},
        }
        for key, kwargs in cases.items():
            en = t(LANG_EN, key, **kwargs)
            ja = t(LANG_JA, key, **kwargs)
            self.assertTrue(en, key)
            self.assertTrue(ja, key)
            self.assertNotIn("{", en)
            self.assertNotIn("{", ja)

    def test_extra_kwargs_do_not_raise(self) -> None:
        text = t(LANG_EN, "processing", unused="x")
        self.assertEqual(text, STRINGS[LANG_EN]["processing"])

    def test_missing_format_key_does_not_raise(self) -> None:
        text = t(LANG_EN, "loading_model")
        self.assertIn("{model}", text)

    def test_mode_and_status_labels(self) -> None:
        for lang in (LANG_EN, LANG_JA):
            for mode in (MODE_RESIZE, MODE_EXTRACT, MODE_TRANSCRIBE):
                self.assertTrue(mode_label(lang, mode))
            for preset in PRESET_KEYS:
                self.assertTrue(preset_label(lang, preset))
            for status in (
                STATUS_PENDING,
                STATUS_PROCESSING,
                STATUS_DONE,
                STATUS_ERROR,
                STATUS_CANCELLED,
            ):
                self.assertTrue(status_label(lang, status))


if __name__ == "__main__":
    unittest.main()
