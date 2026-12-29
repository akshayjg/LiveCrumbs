@echo off
rem One-time setup for LiveCrumbs on Windows: creates .venv, installs Python packages, checks ffmpeg.
rem Run it again to update: YouTube changes often, and an old yt-dlp stops working. Afterwards start the app with run.bat.
setlocal
cd /d "%~dp0"

rem --- Python 3.11 or 3.12 (tested with 3.11.9 and 3.12.10) -------------------------------------------------------------
set "PY="
py -3.11 -c "import sys" >nul 2>&1 && set "PY=py -3.11"
if not defined PY py -3.12 -c "import sys" >nul 2>&1 && set "PY=py -3.12"
if not defined PY (
  python -c "import sys; sys.exit(0 if sys.version_info[:2] in ((3, 11), (3, 12)) else 1)" >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo Python 3.11 or 3.12 was not found.
  echo Install it with:  winget install Python.Python.3.11
  echo then run setup.bat again.
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Creating .venv with %PY% ...
  %PY% -m venv .venv || exit /b 1
)

echo Installing Python packages (first run downloads ~300 MB) ...
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
".venv\Scripts\python.exe" -m pip install -U -r requirements.txt || exit /b 1

rem --- ffmpeg with libass (burns in captions) -------------------------------------------------------
where ffmpeg >nul 2>&1
if errorlevel 1 (
  echo.
  echo ffmpeg is not on PATH. Install it with:
  echo     winget install Gyan.FFmpeg
  echo then open a NEW terminal and run setup.bat again.
  exit /b 1
)
ffmpeg -hide_banner -filters 2>nul | findstr /C:" subtitles " >nul
if errorlevel 1 (
  echo.
  echo Your ffmpeg has no libass "subtitles" filter, so captions cannot be burned in.
  echo Install the full build with:  winget install Gyan.FFmpeg
  exit /b 1
)

echo.
echo Setup done.
echo   Start the app:  run.bat
echo   Gemini picker:  add a key in Settings (optional; offline picker otherwise)
echo   Speech models download on the first job into the storage folder (Malayalam: 785 MB).
endlocal
