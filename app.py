"""LiveCrumbs - finished YouTube live streams -> captioned vertical clips (Indian languages).
Run:  .venv\\Scripts\\python app.py      (opens on http://127.0.0.1:7860, this computer only)
This file is the web server; the page itself is in assets/web. desktop.py shows the same thing in its own window."""
import socket
import sys
import threading
import time
import traceback
import webbrowser
from functools import lru_cache
from pathlib import Path

import uvicorn
from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from cf import captions, edit, jobs, langs, picker, pipeline, settings as cfg, updates

if cfg.WINDOWS:
    import msvcrt
else:
    import fcntl

PORT = 7860
LAYOUTS = ("blur", "crop")
WAVE_BARS = 120
LOCK = "in-use.lock"
# settings the page may change: (type, lowest, highest) or the allowed values
NUMBERS = {"cpu_threads": (int, 1, 64), "clip_count": (int, 1, 15), "clip_min_s": (int, 5, 600), "clip_max_s": (int, 5, 600),
           "section_pad_s": (float, 0, 60), "caption_size": (int, 20, 200), "caption_max_chars": (int, 8, 80),
           "chat_reaction_lag_s": (float, 0, 120)}
CHOICES = {"llm": ("auto", "gemini", "offline"), "layout": LAYOUTS, "video_max_height": (480, 720, 1080)}
SWITCHES = ("show_title", "allow_local_files", "delete_audio_after")
TEXTS = ("storage_dir", "gemini_model", "asr_model_override")


def check_settings(values):
    """-> the settings to save. Raises ValueError with a message for the user."""
    out = {}
    for k, (kind, lo, hi) in NUMBERS.items():
        try:
            out[k] = kind(values[k])
        except (KeyError, TypeError, ValueError, OverflowError):
            raise ValueError(f"{k.replace('_', ' ')} must be a number.")
        if not lo <= out[k] <= hi:
            raise ValueError(f"{k.replace('_', ' ')} must be between {lo} and {hi}.")
    for k, allowed in CHOICES.items():
        if values.get(k) not in allowed:
            raise ValueError(f"{k.replace('_', ' ')} must be one of: {', '.join(map(str, allowed))}.")
        out[k] = values[k]
    for k in SWITCHES:
        out[k] = bool(values.get(k))
    for k in TEXTS:
        out[k] = str(values.get(k) or "").strip()
    if out["clip_min_s"] >= out["clip_max_s"]:
        raise ValueError("The shortest clip must be shorter than the longest.")
    if not out["storage_dir"] or not out["gemini_model"]:
        raise ValueError("The storage folder and the Gemini model can't be blank.")
    try:
        open(cfg.storage(out) / LOCK, "a").close()                      # what the next start needs
    except OSError as e:
        raise ValueError(f"That storage folder can't be used: {e}")
    return out


def picker_is_gemini():
    llm = cfg.load()["llm"]
    return llm == "gemini" or (llm == "auto" and bool(cfg.gemini_key()))


@lru_cache(maxsize=512)
def _clips(job_dir, _changed):
    return pipeline.job_clips(job_dir)


def clips_of(job):
    """Finished clips; read again only when the job folder changes (the page asks every few seconds)."""
    d = job and job["job_dir"]
    return _clips(d, Path(d).stat().st_mtime_ns) if d and Path(d).is_dir() else []


def media_url(job, path):
    return f"/media/{job['id']}/{Path(path).name}" if path else None


def wave(job):
    """-> (stream length, bar heights 0-1): chat activity along the stream, or how much is said when there is no chat."""
    vdir = Path(job["video_dir"]) if job["video_dir"] else None
    if not vdir or not vdir.is_dir():
        return 0, [], ""
    duration = (pipeline.read_json(vdir / "info.json") or {}).get("duration") or 0

    def newest(pattern):
        files = [p for p in vdir.glob(pattern) if not p.name.endswith(".partial.json")]
        return pipeline.read_json(max(files, key=lambda p: p.stat().st_mtime)) if files else None
    kind, values = "chat", (newest("hype.lag*.json") or {}).get("scores") or []
    if not values:
        kind, transcript = "speech", newest("transcript.*.json") or {}
        duration = duration or transcript.get("duration") or 0
        values = [0] * WAVE_BARS if duration else []
        for s in transcript.get("segments") or [] if duration else []:
            values[min(WAVE_BARS - 1, int(s["start"] / duration * WAVE_BARS))] += len(s["text"].split())
    n, bars = len(values), []
    for i in range(WAVE_BARS if n else 0):
        if n >= WAVE_BARS:                      # long stream: keep each group's peak
            bars.append(max(values[i * n // WAVE_BARS:(i + 1) * n // WAVE_BARS]))
        else:                                   # short stream: draw a smooth line between the values
            x = min(max((i + .5) / WAVE_BARS * n - .5, 0), n - 1)
            a = int(x)
            bars.append(values[a] + (values[min(a + 1, n - 1)] - values[a]) * (x - a))
    top = max(bars, default=0) or 1
    return duration, [round(b / top, 3) for b in bars], kind


def job_summary(j):
    clips = clips_of(j)
    return {**{k: j[k] for k in ("id", "url", "title", "lang", "status", "stage", "progress", "message", "created")},
            "clips": len(clips), "thumbs": [media_url(j, c["thumb"]) for c in clips if c["thumb"]]}


def clip_details(j, c):
    rows, title = captions.read_ass(Path(c["ass"]).read_text(encoding="utf-8"))
    return {**{k: c.get(k) for k in ("id", "start", "end", "title", "reason", "score", "hype", "picker")},
            "rows": rows, "on_clip": title, "video": media_url(j, c["file"]), "thumb": media_url(j, c["thumb"])}


def create(store, worker, port=PORT, open_window=None, notice=""):
    """open_window: set by desktop.py, which shows the page in its own window. notice: a problem to show on the first screen."""
    app = FastAPI(title="LiveCrumbs", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.update = ""                       # serve() fills in the number of a newer version
    app.state.seen = time.monotonic()           # when an open page last asked for news; desktop.py stops without one
    own_hosts = (f"127.0.0.1:{port}", f"localhost:{port}")
    saving = threading.Lock()

    def job_or_404(jid):
        job = store.get(jid)
        if not job:
            raise HTTPException(404, "That job doesn't exist.")
        return job

    @app.middleware("http")
    async def only_this_page(request: Request, call_next):
        """Other websites open in the browser can reach 127.0.0.1 too, so refuse anything that isn't our own page."""
        origin = request.headers.get("origin")
        if request.headers.get("host") not in own_hosts or (origin and origin not in [f"http://{h}" for h in own_hosts]):
            return JSONResponse({"detail": "Not allowed."}, 403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-cache"
        response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
        return response

    @app.exception_handler(ValueError)
    async def explain(_, e):
        return JSONResponse({"detail": str(e)}, 422)

    @app.get("/")
    def page():
        return FileResponse(cfg.ROOT / "assets" / "web" / "index.html")

    @app.get("/api/state")
    def state():
        app.state.seen = time.monotonic()
        s = cfg.load()
        return {"own_window": bool(open_window), "log": str(cfg.HOME / "log.txt") if open_window else "", "notice": notice, "jobs": [job_summary(j) for j in store.list()], "gemini": picker_is_gemini(),
                "update": {"version": app.state.update, "url": updates.PAGE} if app.state.update else None,
                "langs": [{"code": c, "name": n} for n, c in langs.choices()],
                "defaults": {"count": s["clip_count"], "layout": s["layout"]}}

    if open_window:
        @app.post("/api/window")
        def window():                           # LiveCrumbs was started a second time
            open_window()
            return {}

    @app.post("/api/jobs")
    def add_job(b: dict = Body()):
        url, count = str(b.get("url") or "").strip(), b.get("count")
        if not url:
            raise ValueError("Paste a link first.")
        langs.get(b.get("lang"))                # raises ValueError for an unknown language
        if not isinstance(count, int) or not 1 <= count <= 15:
            raise ValueError("The number of clips must be between 1 and 15.")
        if b.get("layout") not in LAYOUTS:
            raise ValueError("Pick how the video fits the frame.")
        jid = store.add(url, b["lang"], {"clip_count": count, "layout": b["layout"],
                                         "instructions": str(b.get("instructions") or "").strip()[:500]})
        worker.wake.set()
        return {"id": jid}

    @app.get("/api/jobs/{jid}")
    def job_page(jid: int):
        job = job_or_404(jid)
        duration, bars, kind = wave(job)
        return {**job_summary(job), "duration": duration, "wave": bars, "wave_kind": kind,
                "clips": [clip_details(job, c) for c in clips_of(job)]}

    @app.post("/api/jobs/{jid}/cancel")
    def cancel(jid: int):
        job_or_404(jid)
        worker.cancel(jid)
        return {}

    @app.post("/api/jobs/{jid}/retry")
    def retry(jid: int):
        if job_or_404(jid)["status"] not in ("queued", "running"):
            store.update(jid, status="queued", message="waiting (finished stages are reused)")
            worker.wake.set()
        return {}

    @app.delete("/api/jobs/{jid}")
    def delete(jid: int):
        job_or_404(jid)
        store.cancel_queued(jid)                # so the worker can't start it now
        with saving:                            # a clip that is being made again belongs to this stream or its download
            job = job_or_404(jid)
            if job["status"] == "running":
                raise ValueError("LiveCrumbs is still working on this stream. Cancel it first, then delete it.")
            try:
                store.delete(job)
            except OSError:
                traceback.print_exc()
                raise HTTPException(409, "Some files of this stream are in use. Close any program that has them open, then delete it again.")
        return {}

    @app.put("/api/jobs/{jid}/clips/{cid}/captions")
    def save_captions(jid: int, cid: str, b: dict = Body()):
        job = job_or_404(jid)
        if cid not in [c["id"] for c in clips_of(job)]:
            raise HTTPException(404, "That clip doesn't exist.")
        try:
            with saving:
                edit.save(job, cid, b.get("rows") or [], str(b.get("title") or "")[:120], cfg.load())
        except ValueError:
            raise
        except Exception as e:                  # ffmpeg or a download: show the reason, keep the page working
            traceback.print_exc()
            raise HTTPException(500, f"The clip couldn't be made: {e}"[:500])
        return clip_details(job, next(c for c in clips_of(job) if c["id"] == cid))

    @app.get("/api/settings")
    def get_settings():
        return {"values": cfg.load(), "key_encrypted": cfg.WINDOWS, "gemini_key": "saved" if cfg.saved_gemini_key() else "windows" if cfg.gemini_key() else ""}   # never the key itself

    @app.put("/api/settings")
    def put_settings(b: dict = Body()):
        old = cfg.load()["storage_dir"]
        new = check_settings(b)
        cfg.save(new)
        return {"restart": new["storage_dir"] != old}

    @app.put("/api/gemini-key")
    def put_gemini_key(b: dict = Body()):
        key = str(b.get("key") or "").strip()
        warning = picker.check_gemini(key, cfg.load()["gemini_model"]) if key else ""
        cfg.save_gemini_key(key)
        return {"warning": warning}

    @app.get("/media/{jid}/{name}")
    def media(jid: int, name: str):
        for c in clips_of(job_or_404(jid)):
            for path in (c["file"], c["thumb"]):
                if path and Path(path).name == name:
                    return FileResponse(path)
        raise HTTPException(404, "No such clip.")

    app.mount("/web", StaticFiles(directory=cfg.ROOT / "assets" / "web"))
    app.mount("/fonts", StaticFiles(directory=cfg.FONTS_DIR))
    return app


def listen(port):
    """-> the listening socket, or None when a copy already has the port."""
    sock = socket.socket()
    if cfg.WINDOWS:                             # would otherwise let two copies share the port
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:                                       # would otherwise keep the port busy for a minute after LiveCrumbs is closed
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind(("127.0.0.1", port))
    except OSError:
        sock.close()
        return None
    sock.listen()       # the browser may ask for the page before the server is up; let it wait
    return sock


def claim(folder):
    """One copy per storage folder: a second one (app and web app) would restart the job the first is working on.
    -> the locked file; keep it open. The system frees it when the program ends, even after a crash."""
    f = open(folder / LOCK, "w")
    try:
        if cfg.WINDOWS:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        raise RuntimeError(f"This folder is in use by another LiveCrumbs: {folder}\nClose that one first.")
    return f


def serve(sock, port, open_window=None):
    """Start the worker -> (server, store). Call server.run(sockets=[sock]) next."""
    notice = ""
    try:
        folder = cfg.storage()
        claimed = claim(folder)
    except OSError:                             # an unplugged drive, for example. The setting is kept for when it is back
        folder = cfg.storage(cfg.DEFAULTS)
        claimed = claim(folder)
        notice = (f"Your folder {cfg.load()['storage_dir']} can't be used right now, so LiveCrumbs is using {folder}. "
                  "Your streams aren't deleted: connect the drive and restart LiveCrumbs, or choose another folder in Settings.")
    store = jobs.Store(folder / "app.db")
    store.claimed = claimed
    worker = jobs.Worker(store)
    worker.start()      # only after the port is ours: a second copy must not touch the running job
    page = create(store, worker, port, open_window, notice)
    threading.Thread(target=lambda: setattr(page.state, "update", updates.newer()), daemon=True).start()
    return uvicorn.Server(uvicorn.Config(page, log_level="warning")), store


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    url, show = f"http://127.0.0.1:{PORT}", "--no-browser" not in sys.argv
    sock = listen(PORT)
    if not sock:
        print(f"LiveCrumbs seems to be open already: {url}")
        if show:
            webbrowser.open(url)
        return
    try:
        server, _ = serve(sock, PORT)
    except RuntimeError as e:
        sys.exit(str(e))
    print(f"LiveCrumbs is running on {url}  (keep this window open)")
    if show:
        threading.Timer(1, webbrowser.open, [url]).start()
    server.run(sockets=[sock])


if __name__ == "__main__":
    main()
