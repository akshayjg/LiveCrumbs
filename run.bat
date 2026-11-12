@echo off
rem Starts Clipping Frenzy on http://127.0.0.1:7860 (this computer only) and opens the browser.
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
".venv\Scripts\python.exe" app.py %*
