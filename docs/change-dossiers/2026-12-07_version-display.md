# 変更説明書: タイトルバー・作者情報のバージョン表示 2.0.3

- 日付: 2026-12-07
- リポジトリ / ブランチ: ffmpeg-tool / feature/version-display
- 対象コミット: 8465d44..b9b8670（および本説明書のコミット）
- 依頼の要約: 画面上にバージョンが見えないため、タイトルバーと作者情報に `VERSION` 正本の版数を表示し、アプリ・インストーラー・GitHub Releases で統一する。版数は 2.0.3。
- 完了定義: Windows 配布物のインストール検証で、登録版数・タイトルバー・作者情報がいずれも `2.0.3` / `VideoTool v2.0.3` を示し、GitLab MR のパイプライン成功後に GitHub Release `v2.0.3` が公開されている。

## サマリー（レビュワーはここから）

| リスク | 件数 | 精読の要否 |
|---|---|---|
| 🔴 仕様判断 | 2件 | **精読必須** → [2-1](#2-1)・[2-2](#2-2) |
| 🟡 ロジック | 2件 | 説明＋証拠の確認 |
| 🟢 機械的 | 3件 | 一覧確認のみ |

検証: 6件実施 / 1件未検証（未検証一覧は[証拠の層](#3-証拠の層--検証)末尾）

## 1. 意図の層 — 要求→変更トレース

| # | 要求（何のため） | 対応する変更 | 変更しないと起きる問題 |
|---|---|---|---|
| R1 | タイトルバーに `VideoTool v2.0.3` を出す | 2-1（`app_title`）・2-3（起動時の `root.title`） | 起動中の版数が画面から分からない |
| R2 | 作者情報にも版数を出す | 2-1・2-3（About）・i18n 文言 | 作者画面でも版数が確認できない |
| R3 | `VERSION` だけを正本にし、個別ハードコードしない | 2-1・2-2・インストーラー／CI の版数読取 | アプリ・Setup・Release の版数がずれる |
| R4 | Windows 配布物で表示を確認する | 2-4（E2E・workflow のタイトル／About／登録版数検査） | ソース上は正しくても配布物で欠ける可能性がある |
| R5 | GitLab MR チェック後に GitHub Release する | 運用手順（本依頼の完了条件）。コード変更は版数と表示に限定 | チェック無しのまま公開する |

## 2. 構造の層 — 変更点の注釈

<a id="2-1"></a>
### 2-1. 🔴 `lib/version.py`（新規） — VERSION 読取とタイトル組み立て

- **何をした**: インストール先の `VERSION` を読み、`app_version()` / `app_title()` を提供する。読めないときはログにスタックトレースを残し、`app_version()` は空文字、タイトルは `VideoTool` にする。
- **なぜこの場所か**: 版数の解釈を GUI・インストーラー検証の両方から呼ぶ共通入口にする。
- **どこから使われるか**: `app.py`（起動時タイトル・About）。`grep -n "app_title\|app_version\|read_version" app.py lib tests` で確認。
- **壊しうる隣接機能**: `VERSION` 欠落時にタイトルから版数が消える（ダイアログ中断はしない）。
- **採らなかった代替案と理由**:
  - `app.py` 内で直接読む: About・E2E・将来の CLI 表示で重複するため不採用。
  - パッケージメタデータに埋め込む: 配布物の正本が `VERSION` である要求とずれるため不採用。

<a id="2-2"></a>
### 2-2. 🔴 インストーラー／CI — 版数の単一ソース化

- **何をした**: Windows Inno Setup の既定版数をやめ、ビルド時の `VERSION` 必須にした。macOS の Info.plist はプレースホルダ＋ビルドスクリプト置換。タグ push 時は `v${VERSION}` 一致を検査し、インストール後の `VERSION`・Uninstall の `DisplayVersion`・タイトルバーを照合する。Uninstall 登録名は `VideoTool*` の前方一致（Inno が `VideoTool version <ver>` と登録するため）。
- **なぜこの場所か**: 配布物の版数表示と CI 検証がここでしか揃わない。
- **どこから使われるか**: `.github/workflows/release-installers.yml`、`installer/windows/setup.iss`、`installer/macos/build_pkg.sh`。
- **壊しうる隣接機能**: `VERSION` 無しのローカルビルドは失敗する（意図どおり）。
- **採らなかった代替案と理由**:
  - Setup スクリプトへ版数を直書き: 依頼の「個別ハードコード禁止」に反する。
  - DisplayName 完全一致: Inno の実登録名と不一致で検証が常に失敗するため前方一致へ変更。

<a id="2-3"></a>
### 2-3. 🟡 `app.py`・`lib/i18n.py` — 画面反映

- **何をした**: 起動時に `app_title(self.version)` を設定。作者情報ウィンドウに `version` 文言（日英）を出す。停止スクリプトのウィンドウ名も新タイトルに合わせる。
- **なぜこの場所か**: タイトルと About の UI 入口はここだけ。
- **どこから使われるか**: メニューの About、起動時の `VideoToolApp.__init__`。
- **壊しうる隣接機能**: 外部ツールが旧タイトル `VideoTool` 固定でプロセスを探す場合は見つからなくなる（停止スクリプトは同期済み）。

<a id="2-4"></a>
### 2-4. 🟡 `tests/test_version.py`・`tests/windows_installed_e2e.py` — 表示契約の固定

- **何をした**: `VERSION` 読取・タイトル・ハードコード検出の単体テストを追加。インストール済み GUI E2E でタイトルと About に `v{VERSION}` が含まれることを断言する。
- **壊しうる隣接機能**: なし（検証専用）。

<a id="2-5"></a>
### 2-5. 🟢 `VERSION`・ドキュメント

- **何をした**: `VERSION` を `2.0.3` に更新。`docs/version-display.md` と `docs/git-dual-remote.md` の版数運用を追記。

## 3. 証拠の層 — 検証

| 主張 | 再実行コマンド（コピペ可） | 結果 |
|---|---|---|
| 版数読取とタイトル組み立て | `cd /home/76hata/workspaces/ffmpeg-tool && python3 -m pytest tests/test_version.py -q` | 23 passed |
| ローカルのタイトル文字列 | `cd /home/76hata/workspaces/ffmpeg-tool && python3 -c 'from pathlib import Path; from lib.version import app_title, read_version; print(read_version(Path(".")), app_title(read_version(Path("."))))'` | `2.0.3 VideoTool v2.0.3` |
| インストール登録版数 | GitHub Actions run `47838109493` windows ジョブ | `Installer version verified: VideoTool version 2.0.3 / DisplayVersion 2.0.3` |
| タイトルバーと作者情報 | 同上（`tests/windows_installed_e2e.py`） | `Title bar and About dialog show v2.0.3 from the installed VERSION` |
| 起動ウィンドウタイトル | 同上（launcher の `MainWindowTitle`） | 例外なく通過（不一致なら throw） |
| 既存 GUI E2E | 同上 | `Installed GUI real-media E2E passed` |

**未検証事項**:
- macOS ジョブ（run `47838109493`）は hosted runner の取得失敗で未実施。今回の配布物は Windows `VideoTool-Setup-x64.exe` のみ（2.0.2 と同じ）。タグ push 時に macos を再試行する。

## 4. 想定反論（デビルズアドボケイト）

- **Q1**: タイトルだけ変えれば足りるのに、インストーラーと CI まで触りすぎでは？
  **A1**: 依頼が「アプリ・インストーラー・GitHub Releases で統一し、個別ハードコードしない」であるため、正本読取と照合を同じ変更に含めている。機能ロジックは変更していない。
- **Q2**: workflow 全体が failure（macos）なのに Windows 成功だけで進めてよいか？
  **A2**: 失敗理由はコードではなく macos arm64 runner の capacity。Windows ジョブは成功し、ユーザー要求の表示確認もログで確認済み。Release 添付は Windows のみとする。

## 5. レビュワーへの依頼

- 精読してほしい箇所: [2-1](#2-1)・[2-2](#2-2)
- 判断を仰ぎたい点: なし（完了定義どおり Windows 表示確認まで実施済み）
