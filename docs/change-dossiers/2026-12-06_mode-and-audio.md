# 処理モードと音声デコードの変更説明

## 意図と構造

- 仕様判断: スライドキャプチャを独立モードにし、必要な場合のみ文字起こしを同時実行する。文字起こしモードは時刻 JSON のみを選択する。既存の3モードを維持する。
- ロジック: 失敗を含むバッチは失敗として表示する。
- 依存: PyAV 19 が `metadata_errors` を受け付けないため `av>=11,<19` を指定する。配布物で解決されたバージョンは av 18.1.1 と faster-whisper 1.2.1。

## 証拠

- `python -m pytest -q --ignore=tests/test_e2e_app.py`: 20 passed、1 skipped（音声依存未導入のLinux環境）。
- `ruff check app.py lib/i18n.py tests/test_audio_dependency_compatibility.py`: 成功。
- GitHub Actions run 47643328295: 配布インストーラーを Windows に導入し、GUI から7ケースと成果物を確認。

## 想定反論と制約

- 実際の講義動画でも精度と時間を保証できるか: 合成動画で機能を確認したが、講義動画・利用者PCでの性能や検出精度は未検証。
- 依存の将来更新に耐えられるか: PyAV 19未満に制限し、実配布物による音声テストを追加した。将来の faster-whisper の互換性変更時は再評価が必要。
