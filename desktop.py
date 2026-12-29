"""The LiveCrumbs app: the same server and page as app.py, in a window of its own (Microsoft Edge's app mode).
build.bat packs it into dist/LiveCrumbs. Settings, clips and log.txt live in %LOCALAPPDATA%/LiveCrumbs."""
import ctypes
import faulthandler
import os
import subprocess
import sys
import threading
import time
import urllib.request
import winreg
from pathlib import Path

HOME = Path(os.environ["LOCALAPPDATA"]) / "LiveCrumbs"
PORT = 7861                                     # not the web app's 7860, so both can be open
URL = f"http://127.0.0.1:{PORT}"


def hide_consoles():
    """A program without a console would otherwise flash a black window for every ffmpeg or deno it starts."""
    start = subprocess.Popen.__init__

    def quiet(self, *args, **kwargs):
        kwargs["creationflags"] = kwargs.get("creationflags", 0) | subprocess.CREATE_NO_WINDOW
        start(self, *args, **kwargs)
    subprocess.Popen.__init__ = quiet


def edge():
    key = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe"
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            return winreg.QueryValue(root, key)
        except OSError:
            pass
    raise RuntimeError("LiveCrumbs needs Microsoft Edge to show its window. Install Edge, then try again.")


def main():
    HOME.mkdir(parents=True, exist_ok=True)
    import app
    sock = app.listen(PORT)
    if not sock:                                # already running: ask that copy to show its window
        urllib.request.urlopen(urllib.request.Request(URL + "/api/window", method="POST"), timeout=10).close()
        return
    sys.stdout = sys.stderr = open(HOME / "log.txt", "w", encoding="utf-8", buffering=1)
    faulthandler.enable(sys.stderr)             # a crash in the speech library leaves a trace in log.txt
    os.environ["PATH"] = str(app.cfg.ROOT / "bin") + os.pathsep + os.environ["PATH"]    # the packed ffmpeg and deno
    hide_consoles()
    opened = 0.0

    def open_window():
        nonlocal opened
        opened = time.time()                    # extra arguments go to Edge (tests)
        subprocess.Popen([edge(), f"--app={URL}", f"--user-data-dir={HOME / 'window'}", "--no-first-run",
                          "--disable-background-mode", "--window-size=1280,860", *sys.argv[1:]])

    def window_open():
        # Edge holds this file while a window with our profile is open. Its process can't be waited for: it may hand over
        # to another one. The first seconds count as open, because Edge needs a moment to start.
        return (HOME / "window" / "lockfile").exists() or time.time() - opened < 20
    server, store = app.serve(sock, PORT, open_window)
    threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True).start()
    open_window()
    # closing the window during a job lets the job finish first
    while window_open() or any(j["status"] in ("queued", "running") for j in store.list()):
        time.sleep(1)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        ctypes.windll.user32.MessageBoxW(None, str(e), "LiveCrumbs couldn't start", 0x10)
        raise
