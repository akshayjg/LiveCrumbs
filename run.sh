#!/bin/sh
# Starts LiveCrumbs on http://127.0.0.1:7860 (this computer only) and opens the browser.
cd "$(dirname "$0")" && exec .venv/bin/python app.py "$@"
