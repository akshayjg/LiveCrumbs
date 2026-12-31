#!/bin/sh
# Packs LiveCrumbs into dist/: LiveCrumbs-Mac.dmg on a Mac, LiveCrumbs-Linux.AppImage on Linux. Run setup.sh first.
# Uses its own .venv-build, so nothing extra from .venv ends up in the app. On Linux, appimagetool must be on PATH.
set -e
cd "$(dirname "$0")"
[ -x .venv-build/bin/python ] || .venv/bin/python -m venv .venv-build
PY=.venv-build/bin/python
MAC=; [ "$(uname)" = Darwin ] && MAC=1
# -U: without it pip keeps an old yt-dlp, and YouTube downloads break sooner or later.
"$PY" -m pip install -q -U -r requirements.txt pyinstaller pillow ${MAC:+pywebview}
PATH="/opt/homebrew/opt/ffmpeg-full/bin:$PATH"     # Homebrew on a Mac keeps this one off PATH
FF=$(command -v ffmpeg); FP=$(command -v ffprobe)
rm -rf build dist
mkdir build
echo "FFmpeg 9.1 (https://ffmpeg.org), GPL v3: see LICENSE. Built by https://ffmpeg.martin-riedl.de, which links to the code." > build/ffmpeg-README.txt
# Only what is listed here goes into the app: code, assets, config and the three programs.
"$PY" -m PyInstaller desktop.py --name LiveCrumbs --windowed --noconfirm --log-level WARN --specpath build \
  --icon "$PWD/assets/icon.ico" --add-data "$PWD/assets:assets" --add-data "$PWD/config:config" --add-data "$PWD/LICENSE:." --add-data "$PWD/NOTICE:." \
  --collect-data faster_whisper --collect-all yt_dlp_ejs --copy-metadata yt-dlp \
  --add-data "$PWD/build/ffmpeg-README.txt:bin" --add-binary "$FF:bin" --add-binary "$FP:bin" --add-binary "$PWD/.venv-build/bin/deno:bin" ${MAC:+--osx-bundle-identifier io.github.akshayjg.livecrumbs}
if [ "$MAC" ]; then
  mkdir build/dmg
  mv dist/LiveCrumbs.app build/dmg/
  ln -s /Applications build/dmg/Applications
  hdiutil create -quiet -volname LiveCrumbs -srcfolder build/dmg -format UDZO dist/LiveCrumbs-Mac.dmg
else
  mv dist/LiveCrumbs build/AppDir
  ln -s LiveCrumbs build/AppDir/AppRun
  "$PY" -c "from PIL import Image; Image.open('assets/icon.ico').save('build/AppDir/livecrumbs.png')"
  printf '[Desktop Entry]\nType=Application\nName=LiveCrumbs\nExec=LiveCrumbs\nIcon=livecrumbs\nCategories=AudioVideo;\n' > build/AppDir/livecrumbs.desktop
  ARCH=x86_64 appimagetool build/AppDir dist/LiveCrumbs-Linux.AppImage
fi
rm -rf dist/LiveCrumbs
ls -lh dist
