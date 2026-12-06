# Windows FFmpeg 取得障害の変更説明

## 意図
Windows x64 で使用していた BtbN autobuild の固定 URL が移動先で HTTP 404 となり、インストーラーと初回起動時の取得が失敗した。版固定の GyanD ビルドへ切り替え、実際の取得・SHA256 照合と ffmpeg/ffprobe 抽出を維持する。取得失敗時にアプリを起動できない問題の修正が対象である。

## 構造と判断
- 仕様判断: `tools/ffmpeg_pins.json` の Windows x64 の URL と SHA256 を同時に変更。既存 URL の維持は取得不能のため採らない。ARM64 と macOS は変更しない。
- 設定: インストーラーの取得元表示を更新する。
- 検証: Windows CI で隔離インストール、ffmpeg/ffprobe 実行、GUI 初期化、ランチャーからの起動を検証する。

## 証拠と未検証
- `python -m pytest -q --ignore=tests/test_e2e_app.py`: 20 passed。
- `ruff check tools/fetch_ffmpeg.py tests/test_fetch_ffmpeg.py`: 成功。
- GitHub Actions run 47639372962: Windows インストール、FFmpeg・ffprobe 9.1 実行、GUI とランチャー起動に成功。
- 76hata マシンでのインストール・動作確認は未実施。ARM64 の取得先は変更・検証していない。

## 想定反論
- 取得先が将来利用できなくならないか: 版固定とハッシュ検証により内容を固定するが、外部配布の永続性は保証できない。Windows CI で実際の取得失敗を検知する。
- インストーラーは既存アプリに影響しないか: 同じ AppId とインストール先を使う既存仕様であり、実機での上書き検証は行っていない。
