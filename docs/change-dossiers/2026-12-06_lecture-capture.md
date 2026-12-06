# 変更説明書: 動画文字起こしと画面キャプチャ

## 意図
既存 TXT と従来の文字起こし呼び出しを維持し、同一推論から時刻を取得する。画面変化の候補を元解像度 PNG として保持し、画像管理 JSON を独立して生成する。検出候補の高度な選別は行わない。

## 構造とリスク
- 仕様判断: GUI の選択肢を既存文字起こしモードに追加し、従来オプションなしの場合は既存処理を使う。代替案の別画面は既存操作の重複を増やす。
- ロジック: `lib/transcriber.py` が任意コールバックで同一推論の区間時刻を通知する。隣接機能は従来 TXT とキャンセル。
- 仕様判断: `lib/lecture/capture.py` は FFmpeg scene 判定 0.15 を暫定採用し候補をすべて保存する。代替案の自動統合は重要画面の誤除外を評価できていないため採らない。
- ロジック: `lib/lecture/use_case.py` は一時ディレクトリで JSON と画像を構築し成功時に公開する。隣接機能はファイルの衝突、同期、途中失敗。

## 証拠
- `python -m pytest -q --ignore=tests/test_e2e_app.py` : 18 passed。
- `python -m compileall -q lib app.py` : 成功。
- `ruff check lib/lecture lib/transcriber.py app.py lib/i18n.py tests/test_lecture_use_case.py tests/test_lecture_capture.py tests/test_transcriber_timestamps.py` : 成功。
- GUI を含む全体テストは tkinter 不在により収集失敗。Windows GUI、実 FFmpeg、実動画の時間同期・処理性能は未検証。

## 想定反論と未解決事項
- 差分検出だけで文字追加を検出できるか: 未検証。元画像候補を保持し、実動画で評価する必要がある。
- 時刻同期が正確か: オフセットを基に補正するが、実 FFmpeg の変換や VFR での照合は未実施。音声が映像に先行する場合は拒否する。
- Windows 実機に配布できるか: 未検証。GUI・FFmpeg・インストーラーでの動作確認が必要。
