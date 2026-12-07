# 変更説明書: 講義動画の出力先

## 意図と仕様

| 要求 | 対応 | 判断 |
|---|---|---|
| 通常文字起こしの出力を直下に置く | TXT は従来どおり、時刻 JSON は `<動画名>.transcript.json` | JSON の名前を入力ごとに分け、同一フォルダで区別できるようにする |
| スライドの成果物をまとめる | 画像、管理 JSON、同時実行の TXT・時刻 JSON を `<動画名>_lecture` 内に置く | 一時領域からフォルダごと公開し、途中失敗時の残骸を防ぐ |
| 既存機能と配布の確認 | 単体テストと Windows インストーラーの GUI E2E に出力先の検証を追加 | 別モードの既存検証も維持する |

## 構造とリスク

- 🟡 ロジック: `lib/lecture/use_case.py` は `app.py` の `run_lecture_job` 呼び出しから利用される。スライドのときだけ専用フォルダに出力する。隣接する通常文字起こしの TXT の出力先は維持する。
- 🔴 仕様判断: 通常時刻 JSON は出力先直下で入力名を含む名前にする。固定名 `transcript.json` は複数動画で衝突するため採用しない。既存の同名 JSON は置換される。
- 🟢 機械的: 設計書と単体・Windows E2E の期待値を仕様に合わせる。

## 検証

- `python -m pytest -q --ignore=tests/test_e2e_app.py`: 23 passed、1 skipped。
- `python -m compileall -q app.py lib tests && ruff check app.py lib tests`: 成功。
- `python -m pytest -q`: この Linux 環境では tkinter 不在で収集不可。Windows インストーラー E2E で GUI を検証する。
- Windows E2E: GitHub Actions run 47646844763、コミット 5c2e0df のインストーラーで成功。通常・スライド単独・同時実行の出力配置と成果物、および既存モードを確認。
- 76hata マシンでの実講義動画、ブラウザからの artifact 取得は未検証。

## 想定反論

- Q: 同時実行が途中で失敗すると TXT だけ外に残らないか。 A: スライドモードの TXT は一時領域内に保存し、失敗時には一時領域を削除する。単体テストで検証する。
- Q: 通常文字起こしが既存の講義フォルダでブロックされないか。 A: 既存フォルダ検査をスライドモードに限定し、単体テストで検証する。
