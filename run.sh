#!/bin/sh
# Starts LiveCrumbs on http://127.0.0.1:7860 (this computer only) and opens the browser.
PATH="/opt/homebrew/opt/ffmpeg-full/bin:$PATH"     # Homebrew on a Mac keeps this one off PATH
cd "$(dirname "$0")" && exec .venv/bin/python app.py "$@"
