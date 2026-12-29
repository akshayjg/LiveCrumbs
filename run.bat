@echo off
rem Starts LiveCrumbs on http://127.0.0.1:7860 (this computer only) and opens the browser.
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
".venv\Scripts\python.exe" app.py %*
rem Keep the window open when it could not start, so the reason can be read.
if errorlevel 1 pause
