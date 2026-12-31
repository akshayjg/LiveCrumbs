"""The packed app gets the newest yt-dlp by itself. No network: PyPI is a dictionary here."""
import hashlib
import importlib.metadata
import io
import json
import sys
import zipfile

import pytest

from cf import downloader


def wheel(files):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    return b.getvalue()


@pytest.fixture()
def pypi(tmp_path, monkeypatch):
    """A packed app with yt-dlp 2026.1.1, and PyPI with 2026.2.2."""
    web, before = {}, {n: m for n, m in sys.modules.items() if n.split(".")[0] in ("yt_dlp", "yt_dlp_ejs")}
    for n in before:
        del sys.modules[n]
    path = list(sys.path)

    def publish(name, version, files, page, **info):
        data = wheel(files)
        web[f"https://files/{name}-{version}"] = data
        web[page] = json.dumps({"info": {"version": version, "requires_python": ">=3.10", **info}, "urls": [
            {"filename": f"{name}-{version}.tar.gz", "url": "https://files/source", "yanked": False, "digests": {"sha256": ""}},
            {"filename": f"{name}-{version}-py3-none-any.whl", "url": f"https://files/{name}-{version}", "yanked": False,
             "digests": {"sha256": hashlib.sha256(data).hexdigest()}}]}).encode()
    web["publish"] = lambda version="2026.2.2", code="here = 'new'", **info: publish(
        "yt_dlp", version, {"yt_dlp/__init__.py": code}, "https://pypi.org/pypi/yt-dlp/json",
        **{"requires_dist": ['deno>=2; extra == "deno"', 'yt-dlp-ejs==0.9.0; extra == "default"'], **info})
    web["publish"]()
    publish("yt_dlp_ejs", "0.9.0", {"yt_dlp_ejs/__init__.py": ""}, "https://pypi.org/pypi/yt-dlp-ejs/0.9.0/json")

    def get(url):
        if url not in web:
            raise OSError("no internet")
        return web[url]
    monkeypatch.setattr(downloader, "_get", get)
    monkeypatch.setattr(downloader, "_done", False)
    monkeypatch.setattr(downloader.cfg, "HOME", tmp_path)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(importlib.metadata, "version", lambda name: "2026.1.1")
    yield web
    sys.path[:] = path
    for n in [n for n in sys.modules if n.split(".")[0] in ("yt_dlp", "yt_dlp_ejs")]:
        del sys.modules[n]
    sys.modules.update(before)


def in_use():
    import yt_dlp
    return getattr(yt_dlp, "here", "packed")


def versions(tmp_path):
    return [p.name for p in (tmp_path / "yt-dlp").glob("*")]


def restart(monkeypatch):
    monkeypatch.setattr(downloader, "_done", False)
    for n in [n for n in sys.modules if n.split(".")[0] in ("yt_dlp", "yt_dlp_ejs")]:
        del sys.modules[n]
    sys.path[:] = [p for p in sys.path if "yt-dlp" not in p]


def test_newest_downloader_is_used_and_kept_without_internet(pypi, tmp_path, monkeypatch):
    downloader.use_newest()
    assert in_use() == "new" and versions(tmp_path) == ["2026.2.2"]
    restart(monkeypatch)
    pypi.pop("https://pypi.org/pypi/yt-dlp/json")
    downloader.use_newest()
    assert in_use() == "new"


def test_an_even_newer_one_replaces_it(pypi, tmp_path, monkeypatch):
    downloader.use_newest()
    restart(monkeypatch)
    pypi["publish"]("2026.10.1", "here = 'newer'")              # .10 is newer than .2
    downloader.use_newest()
    assert in_use() == "newer" and versions(tmp_path) == ["2026.10.1"]


def test_packed_downloader_stays_when_there_is_nothing_better(pypi, tmp_path):
    pypi["publish"]("2026.1.1")
    downloader.use_newest()
    assert in_use() == "packed" and versions(tmp_path) == []


@pytest.mark.parametrize("problem", ["offline", "damaged", "broken", "needs a newer Python"])
def test_packed_downloader_is_used_when_the_new_one_fails(pypi, tmp_path, problem):
    if problem == "offline":
        pypi.pop("https://pypi.org/pypi/yt-dlp/json")
    elif problem == "damaged":
        pypi["https://files/yt_dlp-2026.2.2"] += b"x"
    elif problem == "broken":
        pypi["publish"](code="import a_module_nobody_has")
    else:
        pypi["publish"](requires_python=">=3.99")
    downloader.use_newest()
    assert in_use() == "packed" and not [p for p in sys.path if "yt-dlp" in p and str(tmp_path) in p]


def test_code_that_is_not_packed_downloads_nothing(pypi, tmp_path, monkeypatch):
    monkeypatch.delattr(sys, "frozen")
    downloader.use_newest()
    assert versions(tmp_path) == []
