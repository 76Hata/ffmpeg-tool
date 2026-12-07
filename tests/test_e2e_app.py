"""VideoTool の E2E。ワーカー完了が言語切替なしで UI に反映されることを確認する。"""
from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import tkinter as tk

from app import FileItem, VideoToolApp
from lib.i18n import LANG_EN, LANG_JA, MODE_TRANSCRIBE, MODE_SLIDES, STATUS_DONE, STATUS_ERROR, t


def _pump(root: tk.Tk, app: VideoToolApp, timeout: float = 8.0) -> None:
    deadline = time.time() + timeout
    while app.busy and time.time() < deadline:
        root.update()
        time.sleep(0.05)
    root.update()


def _fake_transcribe(input_path: str, output_txt: str, **kwargs) -> str:
    cb = kwargs.get("progress_cb")
    cancel = kwargs.get("cancel")
    for i in range(120):
        if cancel:
            cancel.raise_if_cancelled()
        if cb:
            cb(
                min(0.2 + i / 150, 0.99),
                "progress_time",
                current=str(i),
                total="120",
            )
        time.sleep(0.002)
    Path(output_txt).write_text("hello from whisper", encoding="utf-8")
    if cb:
        cb(1.0, "progress_done")
    return "hello from whisper"


class TranscribeUIE2ETests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp.name)
        self.settings = self.tmp_path / "settings.json"
        self.patches = [
            patch("app._read_settings", return_value={}),
            patch("app._write_settings"),
            patch("app.get_ffmpeg_path", return_value="ffmpeg"),
            patch("app.transcribe", side_effect=_fake_transcribe),
        ]
        for p in self.patches:
            p.start()
        self.root = tk.Tk()
        self.app = VideoToolApp(self.root)
        self.app.output_var.set(str(self.tmp_path))
        self.app.files = [
            FileItem(path=str(self.tmp_path / "sample.mp4"), name="sample.mp4", size_mb=1.2)
        ]
        self.app.mode_var.set(MODE_TRANSCRIBE)
        self.app._on_mode_change()
        self.app._refresh_table()

    def tearDown(self) -> None:
        try:
            self.app._closed = True
            if self.app._poll_job:
                self.root.after_cancel(self.app._poll_job)
            self.root.destroy()
        except tk.TclError:
            pass
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def _start_and_wait(self) -> None:
        self.app._start()
        self.root.update()
        _pump(self.root, self.app)
        self.assertFalse(self.app.busy, "processing did not finish without extra UI events")

    def test_progress_time_updates_file_item_not_string(self) -> None:
        item = self.app.files[0]
        self.app._job_id = 1
        self.app._on_progress(
            item,
            0.5,
            "progress_time",
            {"current": "12.3", "total": "60.0"},
            40.0,
            1,
        )
        self.assertIs(self.app.files[0], item)
        self.assertEqual(item.message_key, "progress_time")
        self.assertAlmostEqual(self.app.progress_var.get(), 40.0)

    def test_english_transcribe_completes_without_language_change(self) -> None:
        self.app.ui_lang = LANG_EN
        self.app._apply_ui_text()
        self.root.update()
        self._start_and_wait()
        self.assertEqual(self.app.progress_var.get(), 100)
        self.assertEqual(self.app.status_var.get(), t(LANG_EN, "finished"))
        self.assertEqual(self.app.files[0].status, STATUS_DONE)
        self.assertEqual(str(self.app.start_btn.cget("state")), "normal")
        values = self.app.tree.item("0", "values")
        self.assertIn(t(LANG_EN, "status_done"), values)

    def test_japanese_transcribe_completes(self) -> None:
        self.app.ui_lang = LANG_JA
        self.app._apply_ui_text()
        self.root.update()
        self._start_and_wait()
        self.assertEqual(self.app.progress_var.get(), 100)
        self.assertEqual(self.app.status_var.get(), t(LANG_JA, "finished"))
        self.assertEqual(self.app.files[0].status, STATUS_DONE)

    def test_lecture_options_are_forwarded_to_core(self) -> None:
        self.app.mode_var.set(MODE_SLIDES)
        self.app.also_transcribe_var.set(True)
        self.app._on_mode_change()
        with patch("lib.lecture.use_case.run_lecture_job") as run:
            self._start_and_wait()
        self.assertEqual(self.app.files[0].status, STATUS_DONE)
        args, kwargs = run.call_args
        self.assertEqual(args[0], self.tmp_path / "sample.mp4")
        self.assertEqual(args[1], self.tmp_path)
        self.assertTrue(args[2].write_transcript_json)
        self.assertTrue(args[2].capture_slides)
        self.assertTrue(args[2].transcribe_enabled)
        self.assertEqual(args[2].output_txt, self.tmp_path / "sample.txt")
        self.assertIsNotNone(kwargs["cancel"])

    def test_threshold_selection_is_saved_restored_and_forwarded(self) -> None:
        self.assertEqual(self.app.scene_threshold_var.get(), "0.05")
        self.app.mode_var.set(MODE_SLIDES)
        self.app._on_mode_change()
        self.app.ui_lang = LANG_JA
        self.app._apply_ui_text()
        labels = self.app.scene_threshold_box.cget("values")
        self.assertEqual(len(labels), 6)
        self.assertIn("微小な変化も検出対象", labels[-1])
        self.app.scene_threshold_box.current(4)
        self.app._on_threshold_selected()
        self.assertEqual(self.app._collect_settings()["scene_threshold"], 0.02)
        with patch("lib.lecture.use_case.run_lecture_job") as run:
            self._start_and_wait()
        self.assertEqual(run.call_args.args[2].scene_threshold, 0.02)
        self.app._apply_settings({"scene_threshold": 0.10})
        self.app._apply_ui_text()
        self.assertEqual(self.app.scene_threshold_var.get(), "0.10")
        self.assertTrue(self.app.scene_threshold_display.get().startswith("0.10"))
        self.app._apply_settings({"scene_threshold": "invalid"})
        self.assertEqual(self.app.scene_threshold_var.get(), "0.05")

    def test_resolution_defaults_restores_and_forwards(self) -> None:
        self.assertFalse(self.app.timestamp_json_var.get())
        self.assertTrue(self.app.also_transcribe_var.get())
        self.assertEqual(self.app.output_resolution_var.get(), "original")
        self.app.mode_var.set(MODE_SLIDES)
        self.app._on_mode_change()
        self.assertEqual(len(self.app.output_resolution_box.cget("values")), 5)
        self.app.output_resolution_box.current(2)
        self.app._on_output_resolution_selected()
        self.assertEqual(self.app._collect_settings()["output_resolution"], "1280x720")
        with patch("lib.lecture.use_case.run_lecture_job") as run:
            self._start_and_wait()
        self.assertEqual(run.call_args.args[2].output_resolution, (1280, 720))
        self.app._apply_settings({"output_resolution": "640x360", "timestamp_json": True})
        self.app._apply_ui_text()
        self.assertEqual(self.app.output_resolution_var.get(), "640x360")
        self.assertTrue(self.app.timestamp_json_var.get())
        self.app._apply_settings({"output_resolution": "invalid"})
        self.assertEqual(self.app.output_resolution_var.get(), "original")

    def test_remove_selected_files_does_not_delete_disk_and_blocks_while_busy(self) -> None:
        source = self.tmp_path / "sample.mp4"
        source.write_bytes(b"source")
        self.app.tree.selection_set("0")
        self.app.busy = True
        self.app.btn_remove_files.invoke()
        self.assertEqual(len(self.app.files), 1)
        self.app.busy = False
        self.app.btn_remove_files.invoke()
        self.assertEqual(self.app.files, [])
        self.assertEqual(source.read_bytes(), b"source")

    def test_slide_only_disables_transcription_controls(self) -> None:
        self.app.also_transcribe_var.set(False)
        self.app.mode_var.set(MODE_SLIDES)
        self.app._on_mode_change()
        self.assertEqual(str(self.app.model_box.cget("state")), "disabled")
        self.assertEqual(str(self.app.language_entry.cget("state")), "disabled")
        with patch("lib.lecture.use_case.run_lecture_job") as run:
            self._start_and_wait()
        options = run.call_args.args[2]
        self.assertTrue(options.capture_slides)
        self.assertFalse(options.transcribe_enabled)
        self.assertFalse(options.write_transcript_json)

    def test_failed_batch_does_not_report_success(self) -> None:
        with patch("app.transcribe", side_effect=RuntimeError("failure")):
            self._start_and_wait()
        self.assertEqual(self.app.files[0].status, STATUS_ERROR)
        self.assertEqual(self.app.status_var.get(), t(self.app.ui_lang, "batch_failed"))

    def test_language_switch_during_run_does_not_block_completion(self) -> None:
        self.app.ui_lang = LANG_EN
        self.app._apply_ui_text()
        self.app._start()
        self.root.update()
        time.sleep(0.05)
        self.root.update()
        self.app.ui_lang_display.set(t(LANG_JA, "ui_ja"))
        self.app._on_ui_lang_change()
        _pump(self.root, self.app)
        self.assertFalse(self.app.busy)
        self.assertEqual(self.app.progress_var.get(), 100)
        self.assertEqual(self.app.files[0].status, STATUS_DONE)

    def test_cancel_resets_progress_and_retry_reaches_end(self) -> None:
        self.app.ui_lang = LANG_EN
        self.app._apply_ui_text()
        self.app._start()
        self.root.update()
        time.sleep(0.05)
        self.app._cancel()
        _pump(self.root, self.app)
        self.assertFalse(self.app.busy)
        self.assertEqual(self.app.progress_var.get(), 0)
        self.app._start()
        _pump(self.root, self.app)
        self.assertFalse(self.app.busy)
        self.assertEqual(self.app.progress_var.get(), 100)
        self.assertEqual(self.app.files[0].status, STATUS_DONE)


if __name__ == "__main__":
    unittest.main()
