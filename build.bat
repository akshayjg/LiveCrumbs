@echo off
rem Packs LiveCrumbs into dist\LiveCrumbs (open LiveCrumbs.exe inside it). Run setup.bat first.
rem Uses its own .venv-build, so nothing extra from .venv ends up in the app.
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" echo Run setup.bat first.& exit /b 1
if not exist ".venv-build\Scripts\python.exe" ".venv\Scripts\python.exe" -m venv .venv-build || exit /b 1
rem -U: without it pip keeps an old yt-dlp, and YouTube downloads break sooner or later.
set "PY=.venv-build\Scripts\python.exe"
"%PY%" -m pip install -q -U -r requirements.txt pyinstaller || exit /b 1
for %%f in (ffmpeg.exe ffprobe.exe) do if "%%~$PATH:f"=="" echo %%f is not on PATH. Run setup.bat.& exit /b 1
for %%f in (ffmpeg.exe) do set "FF=%%~dp$PATH:f"
rem PyInstaller takes DLLs from PATH: an old msvcp140.dll from Java once made the speech model crash.
set "PATH=%SystemRoot%\System32;%SystemRoot%"
rem Only what is listed here goes into the app: code, assets, config and the three programs.
"%PY%" -m PyInstaller desktop.py --name LiveCrumbs --windowed --noconfirm --log-level WARN --specpath build ^
  --icon "%CD%\assets\icon.ico" --add-data "%CD%\assets;assets" --add-data "%CD%\config;config" --add-data "%CD%\LICENSE;." --add-data "%CD%\NOTICE;." ^
  --collect-data faster_whisper --collect-all yt_dlp_ejs --copy-metadata yt-dlp ^
  --add-binary "%FF%ffmpeg.exe;bin" --add-binary "%FF%ffprobe.exe;bin" --add-binary "%CD%\.venv-build\Scripts\deno.exe;bin" || exit /b 1
rem ffmpeg is GPL: its licence travels with it.
if exist "%FF%..\LICENSE" copy /y "%FF%..\LICENSE" "dist\LiveCrumbs\_internal\bin\ffmpeg-LICENSE.txt" >nul
if exist "%FF%..\README.txt" copy /y "%FF%..\README.txt" "dist\LiveCrumbs\_internal\bin\ffmpeg-README.txt" >nul
echo Done: dist\LiveCrumbs\LiveCrumbs.exe
endlocal
