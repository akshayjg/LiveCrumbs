@echo off
rem One-time setup for Clipping Frenzy on Windows: creates .venv, installs Python packages, checks ffmpeg.
rem Safe to run again (it only installs what is missing). Afterwards start the app with run.bat.
setlocal
cd /d "%~dp0"

rem --- Python 3.11 (tested with 3.11.9) -------------------------------------------------------------
set "PY="
py -3.11 -c "import sys" >nul 2>&1 && set "PY=py -3.11"
if not defined PY (
  python -c "import sys; sys.exit(0 if sys.version_info[:2] == (3, 11) else 1)" >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo Python 3.11 was not found.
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
".venv\Scripts\python.exe" -m pip install -r requirements.txt || exit /b 1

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
echo   Gemini picker:  set the GOOGLE_API_KEY environment variable (optional; offline picker otherwise)
echo   Speech models download on the first job into the storage folder (Malayalam: 785 MB).
endlocal
