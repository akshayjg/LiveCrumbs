"""The web server in app.py: what the page asks for, and what it must refuse. No network, no ffmpeg."""
import json
import sys
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cf import captions, jobs, settings as cfg

HOME = "http://127.0.0.1:7860"


@pytest.fixture(autouse=True)
def no_update_check(monkeypatch):
    import app
    monkeypatch.setattr(app.updates, "newer", lambda: "")


@pytest.fixture()
def web(tmp_path, monkeypatch):
    monkeypatch.setattr(cfg, "SETTINGS_FILE", tmp_path / "settings.json")
    cfg.save({"storage_dir": str(tmp_path / "store")})
    import app
    store = jobs.Store(cfg.storage() / "app.db")
    client = TestClient(app.create(store, jobs.Worker(store)), base_url=HOME)
    client.store = store
    return client


@pytest.fixture()
def done_job(web):
    """A finished job with one clip; the video is a stand-in file."""
    root = cfg.storage()
    vdir, jdir = root / "videos" / "v", root / "jobs" / "0001_0"
    vdir.mkdir(parents=True)
    jdir.mkdir(parents=True)
    (vdir / "info.json").write_text(json.dumps({"id": "v", "duration": 100}))
    (vdir / "hype.lag8.json").write_text(json.dumps({"bin_s": 10, "scores": [1, 1, 4, 1, 1, 1, 1, 1, 1, 1, 1]}))
    clip = {"id": "clip_01", "start": 20, "end": 30, "title": "T", "reason": "r", "score": 90, "picker": "offline"}
    (jdir / "picks.json").write_text(json.dumps([clip]))
    (jdir / "clip_01.mp4").write_bytes(b"0123456789")
    (jdir / "clip_01.jpg").write_bytes(b"jpg")
    (jdir / "clip_01.ass").write_text(captions.build_ass([("hello", 0, 2)], 10, "Noto Sans Malayalam"), encoding="utf-8")
    jid = web.store.add("https://youtu.be/v", "ml", {"layout": "blur"})
    web.store.update(jid, status="done", title="Stream", video_dir=str(vdir), job_dir=str(jdir))
    return jid


def test_page_and_its_files_are_served(web):
    assert "LiveCrumbs" in web.get("/").text
    for f in ("app.js", "app.css"):
        assert web.get(f"/web/{f}").status_code == 200


def test_add_job(web):
    r = web.post("/api/jobs", json={"url": " https://youtu.be/x ", "lang": "ml", "count": 3, "layout": "crop"})
    job = web.store.get(r.json()["id"])
    assert job["url"] == "https://youtu.be/x" and job["options"]["clip_count"] == 3 and job["options"]["layout"] == "crop"
    assert web.get("/api/state").json()["jobs"][0]["status"] == "queued"


@pytest.mark.parametrize("bad", [{"url": " "}, {"lang": "xx"}, {"count": 0}, {"count": 99}, {"layout": "wide"}])
def test_bad_jobs_are_refused(web, bad):
    r = web.post("/api/jobs", json={"url": "https://youtu.be/x", "lang": "ml", "count": 3, "layout": "blur", **bad})
    assert r.status_code == 422 and web.store.list() == []


def test_job_page_has_clips_captions_and_timeline(web, done_job):
    d = web.get(f"/api/jobs/{done_job}").json()
    assert d["duration"] == 100 and max(d["wave"]) == 1.0 and d["wave"].index(1.0) / len(d["wave"]) == pytest.approx(.2, abs=.03)
    c = d["clips"][0]
    assert c["rows"] == [[0.0, 2.0, "hello"]] and "file" not in c               # no paths from this PC in the page
    assert web.get(c["video"]).content == b"0123456789"
    part = web.get(c["video"], headers={"Range": "bytes=2-4"})                  # needed to jump around in the video
    assert part.status_code == 206 and part.content == b"234"


def test_media_serves_only_clips(web, done_job):
    for path in (f"/media/{done_job}/picks.json", f"/media/{done_job}/..%2F..%2Fapp.db", f"/media/{done_job}/clip_01.ass", "/media/99/clip_01.mp4"):
        assert web.get(path).status_code == 404


def test_save_captions(web, done_job, monkeypatch):
    import app
    got = []
    monkeypatch.setattr(app.edit, "save", lambda job, clip, rows, title, settings: got.append((job["id"], clip, rows, title)))
    url = f"/api/jobs/{done_job}/clips/clip_01/captions"
    assert web.put(url, json={"title": "New", "rows": [[0, 2, "hi"]]}).json()["id"] == "clip_01"
    assert got == [(done_job, "clip_01", [[0, 2, "hi"]], "New")]
    assert web.put(url.replace("clip_01", "clip_09"), json={"title": "", "rows": []}).status_code == 404


def test_caption_mistakes_are_explained(web, done_job):
    r = web.put(f"/api/jobs/{done_job}/clips/clip_01/captions", json={"title": "", "rows": [[3, 1, "a"]]})
    assert r.status_code == 422 and "Line 1" in r.json()["detail"]


def test_settings_round_trip_and_checks(web):
    s = web.get("/api/settings").json()["values"]
    assert web.put("/api/settings", json={**s, "clip_max_s": 40}).status_code == 200 and cfg.load()["clip_max_s"] == 40
    for bad in ({"clip_min_s": 50}, {"caption_size": "big"}, {"layout": "wide"}, {"storage_dir": " "}, {"cpu_threads": 0}):
        r = web.put("/api/settings", json={**s, "clip_max_s": 40, **bad})
        assert r.status_code == 422 and isinstance(r.json()["detail"], str), bad
    assert cfg.load()["clip_min_s"] == 20


def test_one_damaged_stream_does_not_hide_the_others(web, done_job):
    bad = web.store.add("https://youtu.be/b", "ml", {})
    root = cfg.storage()
    vdir, jdir = root / "videos" / "b", root / "jobs" / "0002_0"
    for folder, names in ((vdir, ("info.json", "hype.lag8.json", "transcript.ml.test.json")), (jdir, ("picks.json",))):
        folder.mkdir(parents=True)
        for name in names:
            (folder / name).write_bytes(b"\0" * 300)
    web.store.update(bad, status="done", video_dir=str(vdir), job_dir=str(jdir))
    assert {j["id"]: j["clips"] for j in web.get("/api/state").json()["jobs"]} == {bad: 0, done_job: 1}
    assert web.get(f"/api/jobs/{bad}").json()["clips"] == []


def test_a_folder_that_cannot_be_written_is_refused(web, tmp_path):
    s = web.get("/api/settings").json()["values"]
    locked = tmp_path / "locked"
    (locked / "in-use.lock").mkdir(parents=True)                # the folder exists, but this file can't be opened
    r = web.put("/api/settings", json={**s, "storage_dir": str(locked)})
    assert r.status_code == 422 and "can't be used" in r.json()["detail"]
    assert cfg.load()["storage_dir"] == s["storage_dir"]
    assert web.put("/api/settings", json={**s, "storage_dir": str(tmp_path / "fine")}).json() == {"restart": True}


def test_cancel_and_retry(web):
    jid = web.store.add("u", "ml")
    web.post(f"/api/jobs/{jid}/cancel")
    assert web.store.get(jid)["status"] == "cancelled"
    web.post(f"/api/jobs/{jid}/retry")
    assert web.store.get(jid)["status"] == "queued"
    web.store.update(jid, status="running")
    web.post(f"/api/jobs/{jid}/retry")
    assert web.store.get(jid)["status"] == "running"                            # it is already being worked on


def folders(web, jid):
    job = web.store.get(jid)
    return Path(job["job_dir"]), Path(job["video_dir"])


def test_delete_removes_a_stream_and_its_files(web, done_job):
    jdir, vdir = folders(web, done_job)
    other = cfg.storage() / "videos" / "other"
    other.mkdir()
    assert web.delete(f"/api/jobs/{done_job}", headers={"Origin": "https://evil.example"}).status_code == 403 and jdir.exists()
    assert web.delete(f"/api/jobs/{done_job}").status_code == 200
    assert not jdir.exists() and not vdir.exists() and other.exists() and (cfg.storage() / "app.db").exists()
    assert web.get("/api/state").json()["jobs"] == []
    assert web.get(f"/api/jobs/{done_job}").status_code == web.delete(f"/api/jobs/{done_job}").status_code == 404


def test_delete_keeps_the_download_while_another_stream_uses_it(web, done_job):
    jdir, vdir = folders(web, done_job)
    second = web.store.add("https://youtu.be/v", "ta", {})
    web.store.update(second, status="error", video_dir=str(vdir))
    web.delete(f"/api/jobs/{done_job}")
    assert not jdir.exists() and (vdir / "info.json").exists() and [j["id"] for j in web.store.list()] == [second]
    web.delete(f"/api/jobs/{second}")
    assert not vdir.exists() and web.store.list() == []


def test_a_running_stream_cannot_be_deleted(web, done_job):
    jdir, vdir = folders(web, done_job)
    web.store.update(done_job, status="running")
    r = web.delete(f"/api/jobs/{done_job}")
    assert r.status_code == 422 and "Cancel" in r.json()["detail"]
    assert (jdir / "clip_01.mp4").exists() and vdir.exists() and web.store.get(done_job)


def test_a_waiting_stream_can_be_deleted_and_never_starts(web):
    jid = web.store.add("https://youtu.be/x", "ml")
    assert web.delete(f"/api/jobs/{jid}").status_code == 200
    assert web.store.claim_next() is None and web.store.list() == []


def test_delete_waits_for_a_video_that_was_just_playing(web, done_job):
    jdir, _ = folders(web, done_job)
    playing = open(jdir / "clip_01.mp4", "rb")                  # Windows can't delete an open file
    threading.Timer(.3, playing.close).start()
    assert web.delete(f"/api/jobs/{done_job}").status_code == 200 and not jdir.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows refuses to delete an open file")
def test_a_file_in_use_keeps_the_stream_so_delete_can_be_repeated(web, done_job, monkeypatch):
    monkeypatch.setattr(jobs.time, "sleep", lambda s: None)
    jdir, vdir = folders(web, done_job)
    with open(jdir / "clip_01.mp4", "rb"):
        r = web.delete(f"/api/jobs/{done_job}")
        assert r.status_code == 409 and "in use" in r.json()["detail"]
        assert web.get(f"/api/jobs/{done_job}").json()["clips"][0]["rows"]              # nothing is half deleted
    assert web.delete(f"/api/jobs/{done_job}").status_code == 200
    assert not jdir.exists() and not vdir.exists() and web.store.list() == []


def test_delete_never_touches_other_folders(web, tmp_path):
    """The list stores full paths; after the storage folder was moved or copied they can point anywhere."""
    mine = tmp_path / "Videos"
    mine.mkdir()
    for paths in ({"job_dir": str(mine), "video_dir": str(mine)}, {"job_dir": str(cfg.storage()), "video_dir": str(cfg.storage() / "videos")},
                  {"job_dir": str(cfg.storage() / "jobs" / ".."), "video_dir": str(cfg.storage() / "videos" / "..")}):
        jid = web.store.add("https://youtu.be/x", "ml")
        web.store.update(jid, status="done", **paths)
        assert web.delete(f"/api/jobs/{jid}").status_code == 200 and web.store.get(jid) is None
        assert mine.exists() and (cfg.storage() / "app.db").exists()


def test_other_websites_cannot_use_the_app(web):
    body = {"url": "https://youtu.be/x", "lang": "ml", "count": 3, "layout": "blur"}
    assert web.post("/api/jobs", json=body, headers={"Origin": "https://evil.example"}).status_code == 403
    assert web.get("/api/state", headers={"Host": "evil.example"}).status_code == 403      # DNS rebinding
    assert web.post("/api/jobs", json=body, headers={"Origin": HOME}).status_code == 200


@pytest.mark.skipif(sys.platform == "win32", reason="Mac and Linux only")
def test_only_this_account_can_read_the_gemini_key_file(web):
    cfg.save_gemini_key("first")
    cfg.save_gemini_key("second")
    assert cfg.saved_gemini_key() == "second" and cfg._key_file().stat().st_mode & 0o777 == 0o600


def test_gemini_key_is_checked_encrypted_and_never_shown(web, monkeypatch):
    import app
    for name in ("GOOGLE_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    key, file = "test-not-a-real-key", cfg.SETTINGS_FILE.with_name("gemini.key")

    def refuse(key, model):
        raise ValueError("Google didn't accept this key.")
    monkeypatch.setattr(app.picker, "check_gemini", refuse)
    assert web.put("/api/gemini-key", json={"key": key}).status_code == 422 and not file.exists()
    monkeypatch.setattr(app.picker, "check_gemini", lambda key, model: "")
    assert web.put("/api/gemini-key", json={"key": f" {key} "}).json() == {"warning": ""}
    assert cfg.gemini_key() == key and (key.encode() not in file.read_bytes()) is cfg.WINDOWS      # encrypted only on Windows
    page = web.get("/api/settings")
    assert page.json()["gemini_key"] == "saved" and key not in page.text and web.get("/api/state").json()["gemini"]
    file.write_bytes(b"\xff from another PC")
    assert cfg.gemini_key() == ""
    web.put("/api/gemini-key", json={"key": ""})
    assert not file.exists() and web.get("/api/settings").json()["gemini_key"] == ""


# --- the standalone app (desktop.py) ----------------------------------------------------------------------
def test_only_the_app_can_be_asked_for_its_window(web):
    import app
    assert web.post("/api/window").status_code == 404 and not web.get("/api/state").json()["own_window"]
    opened = []
    desk = TestClient(app.create(web.store, jobs.Worker(web.store), 7861, lambda: opened.append(1)),
                      base_url="http://127.0.0.1:7861")
    assert desk.get("/api/state").json()["own_window"]
    assert desk.post("/api/window", headers={"Origin": "https://evil.example"}).status_code == 403 and not opened
    assert desk.post("/api/window").status_code == 200 and opened == [1]


def test_page_hears_about_a_newer_version(web, tmp_path, monkeypatch):
    import app
    assert web.get("/api/state").json()["update"] is None
    monkeypatch.setattr(jobs.Worker, "start", lambda self: None)
    monkeypatch.setattr(app.updates, "newer", lambda: "9.0.0")
    server, store = app.serve(None, 7860)
    try:
        page = TestClient(server.config.app, base_url=HOME)
        for _ in range(100):                    # the check runs beside the start, so it can't delay it
            if update := page.get("/api/state").json()["update"]:
                break
            time.sleep(.02)
        assert update == {"version": "9.0.0", "url": app.updates.PAGE}
    finally:
        store.claimed.close()


def test_a_second_copy_cannot_use_the_same_folder(tmp_path, monkeypatch):
    """The app and the web app have different ports; sharing a folder would run the same job twice."""
    import app
    monkeypatch.setattr(cfg, "SETTINGS_FILE", tmp_path / "settings.json")
    cfg.save({"storage_dir": str(tmp_path / "store")})
    started = []
    monkeypatch.setattr(jobs.Worker, "start", lambda self: started.append(1))
    _, store = app.serve(None, 7860)
    with pytest.raises(RuntimeError, match="in use by another"):
        app.serve(None, 7861)
    assert started == [1]
    store.claimed.close()                       # the first copy ends
    app.serve(None, 7861)[1].claimed.close()
    assert started == [1, 1]


def test_starts_with_the_normal_folder_when_the_saved_one_is_gone(tmp_path, monkeypatch):
    import app
    monkeypatch.setattr(cfg, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setitem(cfg.DEFAULTS, "storage_dir", str(tmp_path / "normal"))
    monkeypatch.setattr(jobs.Worker, "start", lambda self: None)
    (tmp_path / "a file").touch()
    gone = str(tmp_path / "a file" / "clips")                   # can't be made, like a folder on an unplugged drive
    cfg.save({"storage_dir": gone})
    server, store = app.serve(None, 7860)
    try:
        state = TestClient(server.config.app, base_url=HOME).get("/api/state").json()
        assert gone in state["notice"] and store.path == str(tmp_path / "normal" / "app.db")
        assert cfg.load()["storage_dir"] == gone                # kept: it works again once the drive is back
    finally:
        store.claimed.close()
    cfg.save({"storage_dir": str(tmp_path / "normal")})
    server, store = app.serve(None, 7860)
    store.claimed.close()
    assert TestClient(server.config.app, base_url=HOME).get("/api/state").json()["notice"] == ""


@pytest.mark.parametrize("window, seconds_open, status, expected", [
    (True, 60, None, True),                     # window open
    (False, 60, "running", True),               # window closed, job still going
    (False, 60, "queued", True),
    (False, 60, "done", False),                 # nothing left to do
    (False, 1, None, True),                     # Edge is still starting
])
def test_when_the_app_keeps_running(tmp_path, window, seconds_open, status, expected):
    import desktop
    if window:
        (tmp_path / "lockfile").touch()
    assert desktop.keep_running(tmp_path, time.time() - seconds_open, [{"status": status}]) is expected


@pytest.mark.parametrize("job_ends_after, stops_after", [(0, 1800), (5000, 6800)])
def test_linux_app_stops_half_an_hour_after_the_last_sign_of_life(job_ends_after, stops_after, monkeypatch):
    import desktop
    from types import SimpleNamespace
    now = [0]
    monkeypatch.setattr(desktop, "time", SimpleNamespace(monotonic=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s)))
    desktop.wait_for_browser(SimpleNamespace(seen=0), lambda: [{"status": "running" if now[0] < job_ends_after else "done"}])
    assert abs(now[0] - stops_after) <= 1


@pytest.mark.parametrize("path", ["/api/state", "/api/settings", "/"])
def test_an_open_page_keeps_the_linux_app_running(web, path):
    web.app.state.seen = 0
    web.get(path)
    assert time.monotonic() - web.app.state.seen < 5


def test_another_website_does_not_keep_the_linux_app_running(web):
    web.app.state.seen = 0
    web.get("/api/state", headers={"Origin": "https://evil.example"})
    assert web.app.state.seen == 0


def test_a_second_copy_does_not_get_the_port():
    import app
    first = app.listen(0)
    try:
        assert app.listen(first.getsockname()[1]) is None
    finally:
        first.close()
