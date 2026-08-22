#!/bin/bash
# Linux / macOS 用開発起動。サーバもブラウザも使わない。
set -e
cd "$(dirname "$0")"
export VIDEOTOOL_HOME="$(pwd)"
export PATH="$VIDEOTOOL_HOME/bin:$PATH"

if ! python3 -c "import faster_whisper" 2>/dev/null; then
    echo "パッケージをインストールしています..."
    pip3 install -r requirements.txt
fi

if ! python3 -c "from lib.ffmpeg_utils import get_ffmpeg_path; get_ffmpeg_path()" 2>/dev/null; then
    echo "ffmpeg を取得しています..."
    python3 tools/fetch_ffmpeg.py --dest "$VIDEOTOOL_HOME"
fi

exec python3 tools/launcher.py
