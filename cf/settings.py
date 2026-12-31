"""App settings: settings.json next to app.py. The Gemini key is kept apart, for this account only."""
import ctypes
import json
import os
import sys
import threading
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WINDOWS = sys.platform == "win32"


def app_folder():
    """The packed app (desktop.py) is replaced on every update, so its settings and clips live where each system keeps them."""
    if WINDOWS:
        base = os.environ["LOCALAPPDATA"]
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(base) / "LiveCrumbs"


HOME = app_folder() if getattr(sys, "frozen", False) else ROOT
SETTINGS_FILE = HOME / "settings.json"
FONTS_DIR = ROOT / "assets" / "fonts"
LANG_FILE = ROOT / "config" / "languages.yaml"

DEFAULTS = {
    "storage_dir": str(HOME / "data"),
    "llm": "auto",                  # auto (Gemini if key set, else offline) | gemini | offline
    "gemini_model": "gemini-3.8-flash",  # [unverified until a call with your key succeeds]
    "cpu_threads": 4,
    "asr_model_override": "",       # e.g. "tiny" for quick tests; blank = per-language model
    "clip_count": 6,
    "clip_min_s": 20,
    "clip_max_s": 75,
    "section_pad_s": 4,
    "video_max_height": 720,
    "layout": "blur",               # blur (whole frame + blurred fill) | crop (centre crop)
    "caption_size": 76,
    "caption_max_chars": 24,
    "show_title": True,
    "chat_reaction_lag_s": 8,       # chat reacts after the moment; a guess, tune on real streams
    "allow_local_files": False,     # testing aid: accept a local video path instead of a link
    "delete_audio_after": False,
}

_lock = threading.Lock()


def read_json(p, default=None):
    """A damaged file (a power cut can leave one) counts as missing, so the step that writes it runs again."""
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return default


def write_json(p, data, indent=1):
    tmp = Path(p).with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=indent))
        f.flush()
        os.fsync(f.fileno())                    # on the disk before it replaces the old file
    tmp.replace(p)


def load():
    data = dict(DEFAULTS)
    if SETTINGS_FILE.exists():
        try:
            data.update(json.loads(SETTINGS_FILE.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    return data


def save(values):
    with _lock:
        data = load()
        data.update({k: v for k, v in values.items() if k in DEFAULTS})
        write_json(SETTINGS_FILE, data, indent=2)
        return data


def storage(settings=None):
    p = Path((settings or load())["storage_dir"])
    p.mkdir(parents=True, exist_ok=True)
    return p


class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


def _dpapi(function, data):
    """Windows' own encryption: only this Windows account on this PC can read the result."""
    src, out = _Blob(len(data), ctypes.create_string_buffer(data, len(data))), _Blob()
    if not getattr(ctypes.windll.crypt32, function)(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(out)):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        ctypes.windll.kernel32.LocalFree(out.data)


def _key_file():
    return SETTINGS_FILE.with_name("gemini.key")


def saved_gemini_key():
    try:
        data = _key_file().read_bytes()
        return (_dpapi("CryptUnprotectData", data) if WINDOWS else data).decode()
    except (OSError, ValueError):               # no key, a damaged file, or one copied from another PC or account
        return ""


def save_gemini_key(key):
    """An empty key removes the saved one."""
    if key and WINDOWS:
        _key_file().write_bytes(_dpapi("CryptProtectData", key.encode()))
        return
    _key_file().unlink(missing_ok=True)
    if key:     # shortcut: not encrypted on Mac and Linux, only closed to other accounts; use the system's keychain if that isn't enough
        with open(_key_file(), "wb", opener=lambda path, flags: os.open(path, flags, 0o600)) as f:
            f.write(key.encode())


def gemini_key():
    return saved_gemini_key() or os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY") or ""
