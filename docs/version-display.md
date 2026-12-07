# バージョン表示の設計とテスト仕様

## 目的

利用者が画面上で VideoTool の版数を確認できるようにする。版数の正本はリポジトリ直下の `VERSION` ファイル 1 つだけとし、アプリ・インストーラー・GitHub Releases は同じ値を使う。

## 版数の流れ

| 出力先 | 値の取得方法 |
|---|---|
| ウィンドウのタイトルバー（`VideoTool v<版数>`） | 実行時にインストール先（開発時はリポジトリ直下）の `VERSION` を読む（`lib/version.py`） |
| 作者情報ダイアログ（`バージョン v<版数>` / `Version v<版数>`） | 同上 |
| Windows インストーラー（アプリの追加と削除に出る版数） | `installer/windows/build.ps1` が `VERSION` を読み、Inno Setup に `/DMyAppVersion` で渡す。`setup.iss` は既定値を持たず、渡されなければコンパイルを止める |
| macOS パッケージ | `installer/macos/build_pkg.sh` が `VERSION` を読み、`Info.plist` の `@VERSION@` を置換する。置換後に `@VERSION@` が残っていれば失敗する |
| インストール先の `VERSION` | `installer/prepare_payload.py` が `VERSION` をペイロードへコピーする |
| GitHub Releases | タグ名は `v<VERSION>`、リリース名は `VideoTool <VERSION>`。タグの push で動くワークフローが、タグ名と `v<VERSION>` の一致を最初に検証し、違えばビルドしない |

## 読み込みの規則

- 読む場所: `VIDEOTOOL_HOME`（インストール先）、なければ `app.py` のあるディレクトリ、なければリポジトリ直下。`lib/paths.py` の既存の解決順に従う。
- 形式: `数字.数字.数字` に、任意で `-` または `+` に続く英数字・`.`・`-` を許す。BOM と前後の空白は無視する。空・複数行・先頭が `v`・空白を含む値は不正として拒否する。
- 読めない、または不正なとき: `app_version()` がスタックトレース付きでエラーを記録して空文字を返す。アプリは起動を続け、タイトルは `VideoTool` だけになり、作者情報にはバージョン行を出さない。配布物ではインストーラーが `VERSION` を必ず同梱し、E2E がタイトルの版数を検査するため、この状態は配布前に検出される。

## ウィンドウタイトルに依存する処理

タイトルは `VideoTool` から `VideoTool v<版数>` に変わる。タイトルで起動中のアプリを探す次の 2 か所は、新しい形式に合わせた。

- `installer/windows/stop-videotool.ps1`: 正規表現 `^VideoTool( v\d.*)?$`。旧版（タイトルが `VideoTool`）と新版の両方を終了できる。
- `.github/workflows/release-installers.yml` の起動確認: `VERSION` から組み立てたタイトルと一致するウィンドウを待つ。

## テスト仕様

| ID | 内容 | 期待結果 | 実行場所 |
|---|---|---|---|
| V-01 | `VERSION` の読み取り（BOM・改行・接尾辞付き） | 空白と BOM を除いた値を返す | `tests/test_version.py` |
| V-02 | ファイルなし・空・不正形式（8 種） | 例外を投げる（ファイルなしは `OSError`、不正形式は `ValueError`） | 同上 |
| V-03 | `app_version()` が読めないとき | 空文字を返し、スタックトレース付きでエラーを記録する | 同上 |
| V-04 | タイトルの組み立て | 版数あり: `VideoTool v<版数>`、なし: `VideoTool` | 同上 |
| V-05 | 作者情報の文言（日本語・英語） | `v<版数>` を含み、未置換の `{` が残らない | 同上 |
| V-06 | ソースに現在の版数の文字列が複製されていない | 対象ファイルに現在の版数の文字列が 0 件 | 同上 |
| V-07 | Windows インストーラーが既定の版数を持たない | `#define MyAppVersion "…"` が無く、`#error` がある | 同上 |
| V-08 | macOS の `Info.plist` | プレースホルダが 2 か所、置換後に plist として読め版数が一致する | 同上 |
| V-09 | リリースワークフローがタグと `VERSION` の一致を検証する | 検証ステップが 2 ジョブにある | 同上 |
| V-10 | インストール先の `VERSION`、アプリの追加と削除の版数、リポジトリの `VERSION` が一致する | 3 つが同じ値 | GitHub Actions の Windows ジョブ |
| V-11 | インストール版 GUI のタイトルバー | `VideoTool v<VERSION>` | `tests/windows_installed_e2e.py`（Actions） |
| V-12 | インストール版の作者情報 | `v<VERSION>` を含むラベルがある | 同上 |
| V-13 | インストーラー経由で起動したアプリのウィンドウ | タイトルが `VideoTool v<VERSION>` | Actions の Windows ジョブ（起動確認） |
