# ffmpeg-tool

ローカルで動く動画処理ツールです。リサイズ、音声抽出、文字起こし（faster-whisper）ができます。画面は Windows のデスクトップウィンドウです。ブラウザもポートも黒いコンソールも使いません。表示言語は英語が既定で、日本語にも切り替えられます。

Created by 76Hata  
[GitHub](https://github.com/76Hata) · [Zenn](https://zenn.dev/76hata) · [Qiita](https://qiita.com/76Hata)

ライセンスは [MIT](LICENSE) です。

ffmpeg は配布物に含めません。初回起動時、または Windows インストーラーの最後に取得します。

## 起動（インストーラー不要）

`C:\01_Develop\project\ffmpeg-tool\VideoTool.exe` をダブルクリックしてください。

修正の確認も同じです。ソースを直したら、もう一度 exe をダブルクリックするだけです。アンインストールも GitHub も不要です。Python 3.10 以降が必要です。

## Windows インストーラー

GitHub Releases の `VideoTool-Setup-x64.exe` は、同じ画面をスタートメニューから開くためのものです。確認のたびに入れる必要はありません。

自分で作る場合:

```powershell
powershell -ExecutionPolicy Bypass -File installer\windows\build.ps1
```

Inno Setup 6 が必要です。成果物は `dist\VideoTool-Setup-x64.exe` です。

## リポジトリ運用

GitHub（公開・`main`）と GitLab（非公開・`private`）を切り替えます。詳細は [docs/git-dual-remote.md](docs/git-dual-remote.md) を参照してください。

macOS 向けインストーラーはスクリプトだけ用意しています。ビルドは未実施です。
