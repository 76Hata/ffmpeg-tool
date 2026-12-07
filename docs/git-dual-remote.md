# Git 公開 / 非公開の切り替え

このリポジトリは **2 つのリモート** を使い分けます。scan-web / markdown-viewer と同じ運用です。

| モード | ブランチ | リモート名 | ホスト | 機密情報 |
|--------|----------|------------|--------|----------|
| **public** | `main` | `github` | GitHub（公開） | **コミットしない** |
| **private** | `private` | `gitlab` | GitLab（非公開） | **コミット可** |

`private` の履歴を `main` に merge しないでください。秘密情報が GitHub の履歴に残ります。公開側への取り込みは必ず `.\scripts\git-sync-public.ps1` を使います。

再生成できる成果物（`dist/`、`installer/payload/`、`bin/` の ffmpeg）はどちらのブランチにも入れません。Windows インストーラーは GitHub Releases に載せます。

## コマンド

```powershell
.\scripts\git-mode.ps1 private   # 非公開モード（GitLab / private ブランチ）
.\scripts\git-mode.ps1 public    # 公開モード（GitHub / main ブランチ）
.\scripts\git-mode.ps1 status    # 現在のモード・ブランチ・remote
.\scripts\git-push.ps1           # 現在モードに対応する remote へ push
.\scripts\git-sync-public.ps1    # private → main へ機密除外でファイル同期
```

## 日常の流れ

1. 普段は `.\scripts\git-mode.ps1 private` → 作業 → `git add` / `git commit` → `.\scripts\git-push.ps1`
2. GitHub に反映するとき: `.\scripts\git-sync-public.ps1` → 内容確認 → `.\scripts\git-push.ps1`

## 初回セットアップ

```powershell
gh auth login
glab auth login
.\scripts\git-create-remotes.ps1
```

## GitLab のマージリクエストのチェック

`.gitlab-ci.yml` は、マージリクエストと `private`・`main` への push で、変更されたファイルの構文チェック（Python・Shell・JSON・TOML）と Ruff の静的解析を実行する。実行先は VPS の Runner `ka-vps-runner`（tag `ka-vps`）だけで、テストの実行とインストーラーのビルドは行わない。Windows 配布物の検証は GitHub Actions が受け持つ。

GitLab の `76Hata/ffmpeg-tool` では、`ka-vps-runner` をプロジェクトに有効化し、Settings > Merge requests の「Pipelines must succeed」を有効にしている。チェックが成功しないマージリクエストはマージできない。別のプロジェクトで同じチェックを使うときは、同じ 2 つを設定する。

マージリクエストのパイプラインは、マージ元ブランチの `.gitlab-ci.yml` を使う。このファイルを含むブランチから作成する。

`private` と `main` は履歴を共有しない（上記の運用）。GitHub 側の作業ブランチの変更を `private` へ取り込むときは、`main` から分かれたコミットを `private` から作ったブランチへ cherry-pick し、そのブランチから `private` へのマージリクエストを作る。

## リリースの版数

版数の正本は `VERSION` だけで、タグは `v<VERSION>`、GitHub Releases のタイトルは `VideoTool <VERSION>` にする。タグの push で動く `release-installers` ワークフローは、タグが `v<VERSION>` と違えばビルドせずに失敗する。画面・インストーラーへの反映は [version-display.md](version-display.md) に書く。
