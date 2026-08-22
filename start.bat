@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "VIDEOTOOL_HOME=%~dp0"
if "%VIDEOTOOL_HOME:~-1%"=="\" set "VIDEOTOOL_HOME=%VIDEOTOOL_HOME:~0,-1%"

echo Starting VideoTool...
echo.

set "PYEXE="
where py >nul 2>&1
if not errorlevel 1 (
  for /f "delims=" %%I in ('py -3 -c "import sys; print(sys.executable)" 2^>nul') do set "PYEXE=%%I"
)
if not defined PYEXE (
  for /f "delims=" %%I in ('where python 2^>nul') do (
    echo %%I | findstr /i /c:"WindowsApps" >nul
    if errorlevel 1 if not defined PYEXE set "PYEXE=%%I"
  )
)
if not defined PYEXE (
  echo [ERROR] Python 3 was not found.
  echo Install Python 3.10+ and enable "py" launcher or add python.exe to PATH.
  echo.
  pause
  exit /b 1
)

echo Using: %PYEXE%
"%PYEXE%" --version
echo.

"%PYEXE%" -c "import faster_whisper" >nul 2>&1
if errorlevel 1 (
  echo Installing packages. First run may take a few minutes...
  "%PYEXE%" -m pip install --upgrade pip
  "%PYEXE%" -m pip install -r requirements.txt
  if errorlevel 1 (
    echo.
    echo [ERROR] pip install failed.
    pause
    exit /b 1
  )
)

"%PYEXE%" -c "from lib.ffmpeg_utils import get_ffmpeg_path; get_ffmpeg_path()" >nul 2>&1
if errorlevel 1 (
  echo Downloading ffmpeg. First run only...
  "%PYEXE%" tools\fetch_ffmpeg.py --dest "%VIDEOTOOL_HOME%"
  if errorlevel 1 (
    echo.
    echo [ERROR] ffmpeg download failed.
    pause
    exit /b 1
  )
)

echo Opening VideoTool window...
"%PYEXE%" tools\launcher.py
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
  echo.
  echo [ERROR] VideoTool exited with code %RC%
  echo See videotool.log in this folder.
  pause
)
exit /b %RC%
