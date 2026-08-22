#!/bin/bash
# Linux / VPS 用開発起動。配布用インストーラーは Windows / macOS 向け。
set -e
cd "$(dirname "$0")"

if ! python3 -c "import streamlit" 2>/dev/null; then
    echo "パッケージをインストールしています..."
    pip3 install -r requirements.txt
fi

if ! python3 -c "from lib.ffmpeg_utils import get_ffmpeg_path; get_ffmpeg_path()" 2>/dev/null; then
    echo "[ERROR] ffmpeg が見つかりません。システムに ffmpeg を入れて PATH を通してください。"
    exit 1
fi

echo "動画処理ツールを起動します: http://localhost:8501"
python3 -m streamlit run app.py --server.address 0.0.0.0 --server.port 8501
