"""SQLite job table + one background worker (one job at a time keeps the laptop usable)."""
import contextlib
import ctypes
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

from . import pipeline, settings as cfg
from .source import GateError

COLS = ["id", "url", "lang", "title", "status", "stage", "progress", "message", "options", "video_dir", "job_dir",
        "created", "updated"]


_awake = None


def keep_awake(on):
    """Stop the computer from going to sleep while a job runs (the screen may still turn off). On Windows it applies to this thread;
    Mac and Linux have a program for it, which also ends when LiveCrumbs does."""
    global _awake
    if sys.platform == "win32":
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if on else 0x80000000)
    elif on:
        pid = str(os.getpid())
        cmd = ["caffeinate", "-i", "-w", pid] if sys.platform == "darwin" else [
            "systemd-inhibit", "--what=idle:sleep", "--who=LiveCrumbs", "--why=Making clips", "tail", "-f", f"--pid={pid}", "/dev/null"]
        try:
            _awake = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:                         # a Linux without systemd: the job still runs
            pass
    elif _awake:
        try:
            os.killpg(_awake.pid, signal.SIGTERM)   # the program and what it started
        except ProcessLookupError:
            pass
        _awake.wait()
        _awake = None


def insist(write, *args, **fields):
    """Keep trying until the database takes it. With a full disk the worker would otherwise stop for good."""
    while True:
        try:
            return write(*args, **fields)
        except sqlite3.Error:
            time.sleep(5)


def remove_folder(folder):
    """All or nothing: Windows refuses to rename a folder while a file in it is open.
    A video that just played stays open for a moment, so try for two seconds."""
    old = folder.with_name(folder.name + ".deleted")
    for wait in (.1, .3, .6, 1, None):
        shutil.rmtree(old, ignore_errors=True)  # left by a crash in the middle of a delete
        try:
            folder.rename(old)
            break
        except FileNotFoundError:
            return
        except OSError:
            if wait is None:
                raise
        time.sleep(wait)
    shutil.rmtree(old)


class Store:
    def __init__(self, path):
        self.path = str(path)
        self.lock = threading.Lock()
        with self._conn() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS jobs (id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT, lang TEXT,
                title TEXT, status TEXT, stage TEXT, progress REAL, message TEXT, options TEXT, video_dir TEXT,
                job_dir TEXT, created REAL, updated REAL)""")

    def _conn(self):
        return sqlite3.connect(self.path, timeout=10)

    def requeue_interrupted(self):
        """Jobs interrupted by a crash/restart resume from their last finished stage."""
        with self.lock, self._conn() as c:
            c.execute("UPDATE jobs SET status='queued', message='resuming after restart' WHERE status='running'")

    def add(self, url, lang, options=None):
        now = time.time()
        with self.lock, self._conn() as c:
            cur = c.execute("INSERT INTO jobs (url, lang, title, status, stage, progress, message, options, created,"
                            " updated) VALUES (?,?,?,?,?,?,?,?,?,?)",
                            (url.strip(), lang, url.strip(), "queued", "", 0.0, "waiting",
                             json.dumps(options or {}), now, now))
            return cur.lastrowid

    def update(self, job_id, **fields):
        fields["updated"] = time.time()
        keys = [k for k in fields if k in COLS]
        with self.lock, self._conn() as c:
            c.execute(f"UPDATE jobs SET {', '.join(k + '=?' for k in keys)} WHERE id=?",
                      [fields[k] for k in keys] + [job_id])

    def get(self, job_id):
        with self._conn() as c:
            row = c.execute(f"SELECT {', '.join(COLS)} FROM jobs WHERE id=?", (job_id,)).fetchone()
        return self._dict(row) if row else None

    def list(self, limit=200):
        with self._conn() as c:
            rows = c.execute(f"SELECT {', '.join(COLS)} FROM jobs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [self._dict(r) for r in rows]

    def claim_next(self):
        with self.lock, self._conn() as c:
            row = c.execute(f"SELECT {', '.join(COLS)} FROM jobs WHERE status='queued' ORDER BY id LIMIT 1").fetchone()
            if not row:
                return None
            c.execute("UPDATE jobs SET status='running', updated=? WHERE id=?", (time.time(), row[0]))
        return self._dict(row)

    def cancel_queued(self, job_id):
        """-> True if it was still waiting. One step, so the worker can't take the job in between."""
        with self.lock, self._conn() as c:
            return c.execute("UPDATE jobs SET status='cancelled', message='cancelled before start', updated=? "
                             "WHERE id=? AND status='queued'", (time.time(), job_id)).rowcount > 0

    def delete(self, job):
        """Remove a stream and its files. The files go first: if one is in use, the stream stays listed and can be deleted again."""
        root = Path(self.path).parent
        with self._conn() as c:                 # the download is shared by every stream made from the same video
            shared = c.execute("SELECT 1 FROM jobs WHERE video_dir=? AND id<>?", (job["video_dir"], job["id"])).fetchone()
        for folder, home in ((job["job_dir"], "jobs"), (None if shared else job["video_dir"], "videos")):
            # the saved path can be wrong after the storage folder was moved: only ever delete inside this one
            if folder and Path(folder).resolve().parent == (root / home).resolve():
                remove_folder(Path(folder))
        with self.lock, self._conn() as c:
            c.execute("DELETE FROM jobs WHERE id=?", (job["id"],))

    @staticmethod
    def _dict(row):
        d = dict(zip(COLS, row))
        d["options"] = json.loads(d["options"] or "{}")
        return d


class Worker(threading.Thread):
    def __init__(self, store):
        super().__init__(daemon=True, name="clip-worker")
        self.store = store
        self.wake = threading.Event()
        self.cancel_ids = set()

    def cancel(self, job_id):
        if not self.store.cancel_queued(job_id) and self.store.get(job_id)["status"] == "running":
            self.cancel_ids.add(job_id)

    def run(self):
        insist(self.store.requeue_interrupted)
        while True:
            job = insist(self.store.claim_next)
            if not job:
                self.wake.wait(2)
                self.wake.clear()
                continue
            self.process(job)

    def process(self, job):
        jid = job["id"]

        def report(stage, frac, msg, **extra):
            self.store.update(jid, stage=stage, progress=round(float(frac), 3), message=msg, **extra)

        keep_awake(True)
        try:
            # a new storage folder applies after a restart, together with its own app.db
            settings = {**cfg.load(), "storage_dir": str(Path(self.store.path).parent)}
            pipeline.run(job, settings, report, lambda: jid in self.cancel_ids)
            self.store.update(jid, status="done", progress=1.0)
        except InterruptedError:
            insist(self.store.update, jid, status="cancelled", message="cancelled (finished stages are kept)")
        except GateError as e:
            insist(self.store.update, jid, status="rejected", message=str(e))
        except Exception as e:  # keep the worker alive; show the error in the queue
            with contextlib.suppress(OSError):  # the log may be on the full disk too
                traceback.print_exc()
            message = str(e) if type(e) is RuntimeError else f"{type(e).__name__}: {e}"    # RuntimeErrors are written for the user
            insist(self.store.update, jid, status="error", message=message[:500])
        finally:
            self.cancel_ids.discard(jid)
            keep_awake(False)
