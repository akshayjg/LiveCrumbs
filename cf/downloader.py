"""Keep the packed app's yt-dlp up to date. YouTube changes often, and an old yt-dlp then stops working. So before the first link after
each start, the app gets the newest yt-dlp from PyPI, where it is published, and uses it instead of the packed one. If anything goes wrong,
the packed one is used. LiveCrumbs run from its code doesn't do this: there, setup.bat or setup.sh updates yt-dlp."""
import hashlib
import importlib
import importlib.metadata
import io
import json
import re
import shutil
import sys
import threading
import traceback
import urllib.request
import zipfile

from . import settings as cfg

_lock = threading.Lock()
_done = False


def _get(url):
    with urllib.request.urlopen(url, timeout=15) as r:
        return r.read()


def _number(version):
    return tuple(int(n) for n in re.findall(r"\d+", version))


def _unpack(release, folder):
    """The package from PyPI's description of it. Its checksum must be right."""
    wheel = next(f for f in release["urls"] if f["filename"].endswith("-py3-none-any.whl") and not f["yanked"])
    data = _get(wheel["url"])
    if hashlib.sha256(data).hexdigest() != wheel["digests"]["sha256"]:
        raise ValueError(f"{wheel['filename']} is damaged")
    zipfile.ZipFile(io.BytesIO(data)).extractall(folder)


def _fetch(have, home):
    """Put the newest yt-dlp in home/<version>, unless `have` is it or this Python is too old for it."""
    release = json.loads(_get("https://pypi.org/pypi/yt-dlp/json"))
    info = release["info"]
    python = re.search(r">=\s*([\d.]+)", info["requires_python"] or "")
    if _number(info["version"]) <= _number(have) or (python and _number(python[1]) > sys.version_info[:3]):
        return
    solver = next(m[1] for r in info["requires_dist"] if (m := re.match(r"yt-dlp-ejs==([\d.]+)", r)))  # belongs to exactly this yt-dlp
    new = home / "new"
    shutil.rmtree(new, ignore_errors=True)
    _unpack(release, new)
    _unpack(json.loads(_get(f"https://pypi.org/pypi/yt-dlp-ejs/{solver}/json")), new)
    new.rename(home / info["version"])          # only a complete one gets its number


def _load(folder):
    """Import yt-dlp from this folder; -> False, with nothing left of it, when that fails."""
    sys.path.insert(0, str(folder))
    importlib.invalidate_caches()
    try:
        importlib.import_module("yt_dlp_ejs")
        importlib.import_module("yt_dlp")
        return True
    except Exception:
        traceback.print_exc()
        sys.path.remove(str(folder))
        for name in [n for n in sys.modules if n.split(".")[0] in ("yt_dlp", "yt_dlp_ejs")]:
            del sys.modules[name]
        return False


def use_newest():
    """Call before importing yt-dlp. Does its work once; a newer version that comes out later is for the next start."""
    global _done
    with _lock:
        if _done or not getattr(sys, "frozen", False):
            return
        _done = True
        home, packed = cfg.HOME / "yt-dlp", importlib.metadata.version("yt-dlp")

        def ours():
            return sorted((d for d in home.glob("[0-9]*") if _number(d.name) > _number(packed)), key=lambda d: _number(d.name))
        try:
            home.mkdir(parents=True, exist_ok=True)
            _fetch(ours()[-1].name if ours() else packed, home)
        except Exception as e:                  # no internet, a full disk, or PyPI changed: go on with what is here
            print(f"Couldn't get the newest yt-dlp: {e!r}")
        found = ours()
        used = found[-1].name if found and _load(found[-1]) else packed
        print(f"yt-dlp {used} (packed: {packed})")
        for old in home.glob("*"):
            if not found or old != found[-1]:
                shutil.rmtree(old, ignore_errors=True)
