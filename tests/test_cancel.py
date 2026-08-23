"""中断トークンと進捗リセットのユニットテスト。"""
from __future__ import annotations

import unittest

from lib.cancel import CancelToken, CancelledError, JobError


class CancelTokenTests(unittest.TestCase):
    def test_cancel_sets_flag(self) -> None:
        token = CancelToken()
        self.assertFalse(token.is_cancelled())
        token.cancel()
        self.assertTrue(token.is_cancelled())
        with self.assertRaises(CancelledError):
            token.raise_if_cancelled()

    def test_new_token_is_independent(self) -> None:
        first = CancelToken()
        first.cancel()
        second = CancelToken()
        self.assertTrue(first.is_cancelled())
        self.assertFalse(second.is_cancelled())
        second.raise_if_cancelled()

    def test_job_error_keeps_i18n_key(self) -> None:
        err = JobError("ffmpeg_failed", code=2)
        self.assertEqual(err.key, "ffmpeg_failed")
        self.assertEqual(err.kwargs["code"], 2)

    def test_progress_time_kwargs_do_not_replace_file_item(self) -> None:
        item = object()
        captured: list[tuple[object, dict]] = []

        def progress_cb(ratio, key, file_item=item, file_idx=0, **kwargs):
            captured.append((file_item, kwargs))

        progress_cb(0.5, "progress_time", current="12.3", total="60.0")
        self.assertIs(captured[0][0], item)
        self.assertEqual(captured[0][1]["current"], "12.3")
        self.assertEqual(captured[0][1]["total"], "60.0")


if __name__ == "__main__":
    unittest.main()
