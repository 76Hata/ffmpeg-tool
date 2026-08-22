# ffmpeg-tool

ローカルで動く動画処理ツールです。リサイズ、音声抽出、文字起こし（faster-whisper）ができます。UI は Streamlit です。

ffmpeg は配布物に含めません。Windows インストーラーの最後、または開発時の `start.bat` で取得します。

## Windows インストーラー

GitHub Releases の `VideoTool-Setup-x64.exe` を実行してください。インストール先は `%LocalAppData%\VideoTool` です。インストール中にネットワークが必要です。

自分で作る場合:

```powershell
powershell -ExecutionPolicy Bypass -File installer\windows\build.ps1
```

Inno Setup 6 が必要です。成果物は `dist\VideoTool-Setup-x64.exe` です。

## 開発起動

Python 3.10 以降が必要です。

```bat
start.bat
```

初回は依存パッケージと ffmpeg を取得します。

## リポジトリ運用

GitHub（公開・`main`）と GitLab（非公開・`private`）を切り替えます。詳細は [docs/git-dual-remote.md](docs/git-dual-remote.md) を参照してください。

macOS 向けインストーラーはスクリプトだけ用意しています。ビルドは未実施です。
