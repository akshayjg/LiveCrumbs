"""Read config/languages.yaml (same schema as the indic-video-toolkit skill, plus an `app:` block)."""
import unicodedata
from functools import lru_cache
from pathlib import Path

from ruamel.yaml import YAML

from .settings import FONTS_DIR, LANG_FILE


@lru_cache                      # the page asks every second or two; a change needs a restart
def load_all():
    with open(LANG_FILE, encoding="utf-8") as f:
        return YAML(typ="safe").load(f)


def get(code):
    cfg = load_all()
    lang = (cfg.get("languages") or {}).get(code)
    if not lang:
        raise ValueError(f"language '{code}' is not in {LANG_FILE.name}")
    lang = dict(lang)
    lang["code"] = code
    lang.setdefault("app", {})
    lang["_app_defaults"] = cfg.get("app_defaults") or {}
    return lang


def choices():
    langs = (load_all().get("languages") or {})
    return [(f"{v.get('name', k)} ({v.get('native_name', '')})", k) for k, v in langs.items()]


def font_file(lang):
    """Find the caption font in assets/fonts by family name, e.g. 'Noto Sans Malayalam' -> NotoSansMalayalam*.ttf."""
    family = lang["caption_font"]["family"]
    stem = family.replace(" ", "")
    hits = sorted(Path(FONTS_DIR).glob(stem + "*.[ot]tf"))
    if not hits:
        raise FileNotFoundError(f"font for '{family}' not found in {FONTS_DIR}; download it (OFL) and drop it there")
    return hits[0]


def normalize(text, lang):
    form = (lang.get("normalization") or {}).get("unicode_form", "NFC")
    text = unicodedata.normalize(form, text)
    for m in (lang.get("normalization") or {}).get("char_map") or []:
        src = "".join(chr(int(h, 16)) for h in m["from"].split())
        dst = "".join(chr(int(h, 16)) for h in m["to"].split())
        text = text.replace(src, dst)
    return text
