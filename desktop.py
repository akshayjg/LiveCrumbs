"""The LiveCrumbs app: the same server and page as app.py, without a terminal. The page opens in a window of Microsoft Edge on Windows,
in a window of its own on a Mac, and in the browser on Linux. build.bat and build.sh pack it into dist/. Settings, clips and log.txt live in
the folder of cf.settings.app_folder()."""
import ctypes
import faulthandler
import os
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser

PORT = 7861                                     # not the web app's 7860, so both can be open
URL = f"http://127.0.0.1:{PORT}"
SIZE = 1280, 860


def hide_consoles():
    """A Windows program without a console would otherwise flash a black window for every ffmpeg or deno it starts."""
    start = subprocess.Popen.__init__

    def quiet(self, *args, **kwargs):
        kwargs["creationflags"] = kwargs.get("creationflags", 0) | subprocess.CREATE_NO_WINDOW
        start(self, *args, **kwargs)
    subprocess.Popen.__init__ = quiet


def edge():
    import winreg
    key = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe"
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            return winreg.QueryValue(root, key)
        except OSError:
            pass
    raise RuntimeError("LiveCrumbs needs Microsoft Edge to show its window. Install Edge, then try again.")


def busy(jobs):
    return any(j["status"] in ("queued", "running") for j in jobs)


def keep_running(profile, opened, jobs):
    """While the window is open, or a job isn't finished: closing the window lets the job finish first.
    Edge holds the lockfile while a window with our profile is open. Its process can't be waited for: it may hand over to
    another one. The first seconds count as open, because Edge needs a moment to start."""
    return (profile / "lockfile").exists() or time.time() - opened < 20 or busy(jobs)


def wait_for_browser(page, jobs):
    """Linux: a browser doesn't tell us when its tab is closed, but an open page asks for news at least once a minute.
    Stop half an hour after the last request, or after the last job: the browser may have put the page to sleep."""
    while time.monotonic() - page.seen < 1800:
        if busy(jobs()):
            page.seen = time.monotonic()
        time.sleep(1)


def run_windows(start, profile):
    opened = 0.0

    def open_window():
        nonlocal opened
        opened = time.time()
        subprocess.Popen([edge(), f"--app={URL}", f"--user-data-dir={profile}", "--no-first-run",
                          "--disable-background-mode", f"--window-size={SIZE[0]},{SIZE[1]}"])
    hide_consoles()
    _, store = start(open_window)
    open_window()
    while keep_running(profile, opened, store.list()):
        time.sleep(1)


def run_mac(start):
    import webview                              # only build.sh installs it
    window = webview.create_window("LiveCrumbs", URL, width=SIZE[0], height=SIZE[1])
    _, store = start(window.restore)

    def closing():                              # a job isn't finished: go to the Dock instead, and let it finish
        if busy(store.list()):
            window.minimize()
            return False
    window.events.closing += closing
    webview.start()                             # until the window is closed


def run_linux(start):
    server, store = start(lambda: webbrowser.open(URL))
    webbrowser.open(URL)
    wait_for_browser(server.config.app.state, store.list)


def complain(text):
    title = "LiveCrumbs couldn't start"
    if sys.platform == "win32":
        ctypes.windll.user32.MessageBoxW(None, text, title, 0x10)
    elif sys.platform == "darwin":              # the text goes in as an argument, so nothing in it can run
        subprocess.run(["osascript", "-e", "on run a", "-e", "display alert (item 1 of a) message (item 2 of a)", "-e", "end run", title, text])
    else:
        try:
            subprocess.run(["notify-send", title, text])
        except OSError:
            pass


def main():
    import certifi
    import app
    home = app.cfg.HOME
    home.mkdir(parents=True, exist_ok=True)
    sock = app.listen(PORT)
    if not sock:                                # already running: ask that copy to show its window
        urllib.request.urlopen(urllib.request.Request(URL + "/api/window", method="POST"), timeout=10).close()
        return
    log = home / "log.txt"
    if log.exists():                            # after a crash, people open the app again before they look here
        log.replace(home / "log.old.txt")
    sys.stdout = sys.stderr = open(log, "w", encoding="utf-8", buffering=1)
    faulthandler.enable(sys.stderr)             # a crash in the speech library leaves a trace in log.txt
    os.environ["PATH"] = str(app.cfg.ROOT / "bin") + os.pathsep + os.environ["PATH"]    # the packed ffmpeg and deno
    if not app.cfg.WINDOWS:                     # the packed Python doesn't know where this system keeps its certificates
        os.environ.setdefault("SSL_CERT_FILE", certifi.where())
    if sys.platform == "linux" and getattr(sys, "frozen", False):   # the browser must not load the libraries packed for us
        before = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
        os.environ.pop("LD_LIBRARY_PATH", None)
        if before:
            os.environ["LD_LIBRARY_PATH"] = before

    def start(open_window):
        server, store = app.serve(sock, PORT, open_window)
        threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True).start()
        return server, store
    if app.cfg.WINDOWS:
        run_windows(start, home / "window")
    elif sys.platform == "darwin":
        run_mac(start)
    else:
        run_linux(start)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        complain(str(e))
        raise
