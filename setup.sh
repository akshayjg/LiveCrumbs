#!/bin/sh
# One-time setup for LiveCrumbs on Mac and Linux: creates .venv, installs Python packages, checks ffmpeg.
# Run it again to update: YouTube changes often, and an old yt-dlp stops working. Afterwards start the app with ./run.sh
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
  PY=
  for p in python3.12 python3.11 python3; do
    "$p" -c "import sys; sys.exit(sys.version_info[:2] not in ((3, 11), (3, 12)))" 2>/dev/null && PY=$p && break
  done
  if [ -z "$PY" ]; then
    echo "Python 3.11 or 3.12 was not found. Install it (on a Mac: brew install python@3.12), then run ./setup.sh again."
    exit 1
  fi
  "$PY" -m venv .venv || { rm -rf .venv; echo "On Ubuntu and Debian, first run: sudo apt install python3-venv"; exit 1; }
fi
echo "Installing Python packages (first run downloads ~300 MB) ..."
.venv/bin/python -m pip install -q --upgrade pip
.venv/bin/python -m pip install -q -U -r requirements.txt || exit 1
PATH="/opt/homebrew/opt/ffmpeg-full/bin:$PATH"     # Homebrew on a Mac keeps this one off PATH
if ! ffmpeg -hide_banner -filters 2>/dev/null | grep -q " subtitles "; then
  echo "ffmpeg is missing, or yours can't burn in captions (it needs libass)."
  echo "Install it, then run ./setup.sh again. Mac: brew install ffmpeg-full. Ubuntu and Debian: sudo apt install ffmpeg"
  exit 1
fi
echo "Setup done. Start LiveCrumbs with ./run.sh"
