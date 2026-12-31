"""Try the packed app the way a user gets it: start it, make a clip from a short talk, look at the result. Needs internet and ffmpeg.
    python tests/packed_app.py <the packed program> <a folder for its files> [seconds]
Not part of pytest: the build on GitHub runs it on each system."""
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

URL = "http://127.0.0.1:7861"
# President Kennedy, 1961, public domain; the file faster-whisper tests with
TALK = "https://raw.githubusercontent.com/SYSTRAN/faster-whisper/v1.2.1/tests/data/jfk.flac"


def call(method, path, body=None):
    r = urllib.request.Request(URL + path, method=method, data=None if body is None else json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(r, timeout=20))


def main(program, folder, seconds=300):
    folder, end = Path(folder).resolve(), time.time() + float(seconds)
    folder.mkdir(parents=True)
    (folder / "talk.flac").write_bytes(urllib.request.urlopen(TALK, timeout=60).read())
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=55", "-stream_loop", "4", "-i", str(folder / "talk.flac"),
                    "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(folder / "talk.mp4")], check=True)
    env = {**os.environ, "HOME": str(folder), "LOCALAPPDATA": str(folder), "XDG_DATA_HOME": str(folder)}
    app = subprocess.Popen([str(Path(program).resolve())], env=env)
    try:
        while True:
            try:
                state = call("GET", "/api/state")
                break
            except OSError:
                assert app.poll() is None and time.time() < end, f"the app didn't start (exit code {app.poll()})"
                time.sleep(1)
        assert Path(state["log"]).is_relative_to(folder), f"not the test folder: {state['log']}"
        print("started; log in", state["log"], flush=True)
        values = call("GET", "/api/settings")["values"]
        call("PUT", "/api/settings", {**values, "allow_local_files": True, "llm": "offline", "clip_min_s": 5, "clip_max_s": 20, "asr_model_override": "tiny"})
        jid = call("POST", "/api/jobs", {"url": str(folder / "talk.mp4"), "lang": "en", "count": 1, "layout": "blur"})["id"]
        while (job := call("GET", f"/api/jobs/{jid}"))["status"] in ("queued", "running"):
            assert time.time() < end, f"not done in time: {job['stage']} {job['message']}"
            time.sleep(1)
        print(job["status"], "-", job["message"], flush=True)
        clip, = job["clips"]
        said = " ".join(text for *_, text in clip["rows"])
        print("captions:", said)
        assert "country" in said.lower()
        (folder / "clip.mp4").write_bytes(urllib.request.urlopen(URL + clip["video"], timeout=60).read())
        assert call("GET", "/api/settings")["values"]["llm"] == "offline"
        if sys.platform == "darwin":            # shows whether the window really opened
            subprocess.run(["screencapture", "-x", str(folder / "screen.png")])
    finally:
        for log in folder.rglob("log.txt"):
            print("--- log.txt\n" + log.read_text(encoding="utf-8", errors="replace")[-3000:])
        app.kill()


if __name__ == "__main__":
    main(*sys.argv[1:])
