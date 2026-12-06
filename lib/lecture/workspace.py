"""スライド取得ジョブの作業フォルダ。

作業中の成果物は ``<動画名>_lecture.partial`` に置く。完了するまで ``<動画名>_lecture`` は作らない。
検出結果・保存済み候補・文字起こしの完了状態は、このフォルダ内の ``.work`` に記録する。
失敗・キャンセル・強制終了のあとも内容を残し、同じ動画・同じ条件での再実行で続きから処理する。
"""
from __future__ import annotations

import json
import logging
import math
import os
import shutil
from pathlib import Path

from lib.cancel import JobError

logger = logging.getLogger(__name__)

WORK_DIR_NAME = '.work'
SCHEMA_VERSION = '1.0'


def partial_dir_for(output_dir: Path, stem: str) -> Path:
    return Path(output_dir) / f'{stem}_lecture.partial'


def _normalised(value):
    """JSON に書いて読み戻したときと同じ形（タプル→リスト）にそろえる。"""
    return json.loads(json.dumps(value))


def _write_json_atomic(path: Path, data) -> None:
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    os.replace(temporary, path)


class LectureWorkspace:
    def __init__(self, directory: Path) -> None:
        self.directory = Path(directory)
        self._work = self.directory / WORK_DIR_NAME

    # --- 作業フォルダの開始・再開 ---

    def open(self, source_sha256: str, options: dict) -> None:
        """新規に作るか、同じ動画・同じ条件の途中結果を再利用する。条件が違えば何も変更せず拒否する。"""
        wanted = {'schema_version': SCHEMA_VERSION, 'source_sha256': source_sha256,
                  'options': _normalised(options)}
        if self.directory.exists():
            state = self._read_state()
            if state is None and self._is_empty():
                self._write_state(dict(wanted, transcript=None))
                return
            if state is None or any(state.get(key) != value for key, value in wanted.items()):
                raise JobError('partial_mismatch', path=str(self.directory))
            return
        self._work.mkdir(parents=True)
        self._write_state(dict(wanted, transcript=None))

    def _is_empty(self) -> bool:
        """作業記録の初期化前に止まっただけで、再利用すべき内容が何も無いか。"""
        if any(entry.name != WORK_DIR_NAME for entry in self.directory.iterdir()):
            return False
        return not self._work.exists() or all(entry.name.endswith('.tmp') for entry in self._work.iterdir())

    def _read_state(self) -> dict | None:
        try:
            state = json.loads((self._work / 'state.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return None
        return state if isinstance(state, dict) else None

    def _write_state(self, state: dict) -> None:
        self._work.mkdir(parents=True, exist_ok=True)
        _write_json_atomic(self._work / 'state.json', state)

    # --- 検出結果 ---

    def load_detection(self) -> list[float] | None:
        path = self._work / 'detection.json'
        try:
            times = json.loads(path.read_text(encoding='utf-8'))['times']
            valid = (isinstance(times, list) and times
                     and all(type(t) in (int, float) and math.isfinite(t) and t >= 0 for t in times)
                     and all(a < b for a, b in zip(times, times[1:])))
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError, TypeError):
            valid = False
        if not valid:
            logger.warning('detection cache is unusable and will be recomputed: %s', path)
            return None
        return [float(t) for t in times]

    def save_detection(self, times: list[float]) -> None:
        _write_json_atomic(self._work / 'detection.json', {'schema_version': SCHEMA_VERSION, 'times': list(times)})

    # --- 保存済み候補（追記専用） ---

    def load_candidates(self) -> dict[str, dict]:
        path = self._work / 'candidates.jsonl'
        records: dict[str, dict] = {}
        try:
            lines = path.read_text(encoding='utf-8').splitlines()
        except FileNotFoundError:
            return records
        for number, line in enumerate(lines, 1):
            try:
                record = json.loads(line)
                records[record['id']] = record
            except (ValueError, KeyError, TypeError):
                logger.warning('ignored unreadable candidate record %s:%d', path, number)
        return records

    def record_candidate(self, record: dict) -> None:
        with (self._work / 'candidates.jsonl').open('a', encoding='utf-8') as f:
            f.write(json.dumps(record, ensure_ascii=False) + '\n')
            f.flush()
            os.fsync(f.fileno())

    # --- 文字起こしの完了状態 ---

    def transcript_done(self, signature: dict) -> bool:
        state = self._read_state()
        return bool(state) and state.get('transcript') == _normalised(signature)

    def mark_transcript_done(self, signature: dict) -> None:
        state = self._read_state()
        if state is None:
            raise JobError('partial_mismatch', path=str(self.directory))
        state['transcript'] = _normalised(signature)
        self._write_state(state)

    # --- 完了後の後始末 ---

    @staticmethod
    def discard_bookkeeping(directory: Path) -> None:
        """公開済みフォルダから作業記録を取り除く。失敗しても公開結果は有効なので記録だけ残す。"""
        try:
            shutil.rmtree(Path(directory) / WORK_DIR_NAME)
        except FileNotFoundError:
            return
        except OSError:
            logger.warning('could not remove bookkeeping folder in %s', directory, exc_info=True)
