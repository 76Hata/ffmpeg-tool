@echo off
chcp 65001 > nul
cd /d "%~dp0"
set "VIDEOTOOL_HOME=%~dp0"
if "%VIDEOTOOL_HOME:~-1%"=="\" set "VIDEOTOOL_HOME=%VIDEOTOOL_HOME:~0,-1%"

python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python が見つかりません。Python 3.10 以降をインストールしてください。
    pause
    exit /b 1
)

python -c "import streamlit, faster_whisper" >nul 2>&1
if errorlevel 1 (
    echo パッケージをインストールしています（初回のみ・数分かかります）...
    python -m pip install --upgrade pip
    python -m pip install -r requirements.txt
    if errorlevel 1 (
        echo.
        echo [ERROR] パッケージのインストールに失敗しました。
        pause
        exit /b 1
    )
)

python -c "from lib.ffmpeg_utils import get_ffmpeg_path; get_ffmpeg_path()" >nul 2>&1
if errorlevel 1 (
    echo ffmpeg をダウンロードしています（初回のみ）...
    python tools\fetch_ffmpeg.py --dest "%VIDEOTOOL_HOME%"
    if errorlevel 1 (
        echo.
        echo [ERROR] ffmpeg の取得に失敗しました。
        pause
        exit /b 1
    )
)

echo.
echo 動画処理ツールを起動します: http://localhost:8501
echo （終了する場合はこのウィンドウを閉じるか Ctrl+C を押してください）
echo.
python -m streamlit run app.py --server.address localhost --server.port 8501
pause
