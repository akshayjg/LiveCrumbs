"""App settings: settings.json next to app.py. The Gemini key is kept apart, encrypted for this Windows account."""
import ctypes
import json
import os
import sys
import threading
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# the packed app (desktop.py) is replaced on every update, so its settings and clips live elsewhere
HOME = Path(os.environ["LOCALAPPDATA"]) / "LiveCrumbs" if getattr(sys, "frozen", False) else ROOT
SETTINGS_FILE = HOME / "settings.json"
FONTS_DIR = ROOT / "assets" / "fonts"
LANG_FILE = Path(os.environ.get("CF_LANG_FILE") or ROOT / "config" / "languages.yaml")  # env override: tests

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
        tmp = SETTINGS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, SETTINGS_FILE)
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
        return _dpapi("CryptUnprotectData", _key_file().read_bytes()).decode()
    except OSError:                             # no key, or a file copied from another PC or account
        return ""


def save_gemini_key(key):
    """An empty key removes the saved one."""
    if key:
        _key_file().write_bytes(_dpapi("CryptProtectData", key.encode()))
    else:
        _key_file().unlink(missing_ok=True)


def gemini_key():
    return saved_gemini_key() or os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY") or ""
