# 変更説明書: スライド検出感度

## 意図

講義動画での検出漏れを比較するため、スライド検出の閾値を GUI から選択し保存する。画像選別や削減は変更しない。数値が低いほど小さな変化も検出対象となり、候補数と処理時間が増える可能性がある。

## 構造とリスク

- 🔴 仕様判断: デフォルトを 0.15 から 0.05 に変更。対象動画の精度は未測定のため利用者が 6 値を比較する。従来値 0.15 も選択可能。
- 🟡 GUI は選択値をアプリ設定に保存し、`LectureOptions.scene_threshold` を経由して FFmpeg と `images.json` に同じ値を渡す。呼び出し元は `app.py` の `run_lecture_job`、実処理は `lib/lecture/use_case.py` および `capture.py`。
- 🟢 設計書とテストを同じ仕様に更新。

## 検証と残課題

- `python -m pytest -q --ignore=tests/test_e2e_app.py`: 37 passed、1 skipped。
- `python -m compileall -q app.py lib tests && ruff check app.py lib tests`: 成功。
- Windows 配布物の E2E は Actions run 47648260744、コミット 4056092 で成功。実講義動画と 76hata マシンでの検出精度・処理時間は未検証。

## 想定反論

- 低い値で過剰検出しないか: 過剰検出の可能性があるため選択可能とし、候補削減は追加しない。
- JSON が実際の閾値と食い違わないか: 同じ options の値を FFmpeg と JSON に渡し、単体テストと配布物 E2E で検証する。
