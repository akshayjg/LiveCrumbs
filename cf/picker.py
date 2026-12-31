"""Pick clip moments. Gemini (google-genai) when there is a key, else an offline heuristic.
Every result is validated and snapped to transcript segment boundaries."""
import hashlib
import json
import time

from . import chat
from .asr import fmt
from .settings import gemini_key, read_json, write_json

# when Google retires the chosen model: also free, no end date known (checked 2026-12-31)
SPARE_MODELS = ("gemini-3.6-flash", "gemini-3.5-flash-lite")
GEMINI_TIMEOUT_MS = 300_000     # the library's own default is to wait forever
EDGE_PAD_S = 0.25    # silence kept around a clip, so words aren't cut off abruptly

SCHEMA = {
    "type": "object",
    "properties": {"clips": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "start": {"type": "number", "description": "start, seconds"},
            "end": {"type": "number", "description": "end, seconds"},
            "title": {"type": "string", "description": "short hook title"},
            "reason": {"type": "string", "description": "why this works as a clip, one sentence, English"},
            "score": {"type": "integer", "description": "0-100 expected engagement"},
        },
        "required": ["start", "end", "title", "reason", "score"]}}},
    "required": ["clips"],
}


class ModelGone(RuntimeError):
    pass


def build_prompt(transcript, hype, lang, n, min_s, max_s, extra=""):
    lines = [f"[{s['start']:.0f}-{s['end']:.0f}] {s['text']}" for s in transcript["segments"]]
    peaks = ", ".join(f"{fmt(p['t'])} (x{p['score']:.1f})" for p in (hype or {}).get("peaks", [])[:15])
    return "\n".join([
        f"You pick short-form clips (Reels/Shorts) from a finished {lang['name']} live stream transcript.",
        lang.get("clip_instructions", "").strip(),
        f"Return up to {n} non-overlapping clips, each {min_s}-{max_s} seconds long, that make sense on their own "
        "(clear start, payoff at the end). Use the [start-end] second marks; start and end must fall on them. "
        "Put the hook title in the `title` field.",
        "Live-chat activity spikes (time, x normal rate; viewers react a few seconds late): " + (peaks or "none"),
        extra.strip(),
        "TRANSCRIPT:",
        *lines,
    ])


def check_gemini(key, model):
    """Ask Google about the model: free, and it shows whether the key and the model name work.
    Raises ValueError for the user when the key can't be used -> a warning when only the model name is wrong."""
    from google import genai
    from google.genai import errors, types
    try:
        # keep the client in a variable: a temporary one closes before it is used
        client = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=20_000))
        client.models.get(model=model)
    except errors.APIError as e:
        if e.code == 404:
            return f"The key works, but Google has no model called {model}. LiveCrumbs will use another free one; you can choose it under Technical."
        if e.code in (400, 401, 403):
            raise ValueError("Google didn't accept this key. Copy it again and check that nothing is missing.")
        raise ValueError(f"Google couldn't check the key just now (error {e.code}). Try again in a minute.")
    except Exception:                           # no internet, or characters a key can't have
        raise ValueError("The key couldn't be checked. Look at your internet connection and the key, then try again.")
    return ""


def _gemini(prompt, model, cache_dir, usable=bool):
    """Only replies that pass `usable` are cached, so a retry can ask again."""
    key = hashlib.sha256((model + "\n" + prompt).encode("utf-8")).hexdigest()[:24]
    cache = cache_dir / f"llm_{key}.json"
    data = read_json(cache)
    if data and usable(data):
        return data
    from google import genai
    from google.genai import errors, types
    client = genai.Client(api_key=gemini_key(), http_options=types.HttpOptions(timeout=GEMINI_TIMEOUT_MS))
    cfg = types.GenerateContentConfig(response_mime_type="application/json", response_json_schema=SCHEMA)
    for attempt in range(4):
        try:
            resp = client.models.generate_content(model=model, contents=prompt, config=cfg)
            if not resp.text:                       # blocked by safety filters or empty reply
                raise ValueError("empty reply")
            data = json.loads(resp.text)
            if not isinstance(data, dict):
                raise ValueError("reply is not a JSON object")
            break
        except errors.APIError as e:
            if getattr(e, "code", None) in (429, 500, 503) and attempt < 3:
                time.sleep(10 * (attempt + 1) ** 2)   # 10, 40, 90 s
                continue
            why = ("Gemini's free limit is reached. Try again later" if e.code == 429
                   else f"Gemini has a problem just now (error {e.code}). Try again later" if e.code >= 500
                   else f"Gemini refused (error {e.code}). Check the Gemini key and model in Settings")
            raise (ModelGone if e.code == 404 else RuntimeError)(why + ", or choose This computer only in Settings. The transcript is kept.") from e
        except ValueError as e:
            if attempt < 3:
                continue
            raise RuntimeError(f"Gemini gave no usable answer after 4 tries ({e})")
        except Exception as e:                  # no connection, or no answer in time
            raise RuntimeError("Gemini didn't answer. Check the internet connection, then try again; "
                               "the transcript is kept.") from e
    if usable(data):
        write_json(cache, data)
    return data


def offline(transcript, hype, n, min_s, max_s):
    """No-AI picker: windows of whole segments scored by chat hype + speech density + ! / ?."""
    segs = transcript["segments"]
    target = (min_s + max_s) / 2
    cands = []
    for i in range(len(segs)):
        j, text = i, []
        while j < len(segs) and segs[j]["end"] - segs[i]["start"] < target:
            text.append(segs[j]["text"])
            j += 1
        if j < len(segs):
            text.append(segs[j]["text"])
        else:
            j = len(segs) - 1
        s, e = segs[i]["start"], segs[j]["end"]
        if e - s < min_s:
            continue
        joined = " ".join(text)
        density = len(joined.split()) / max(1.0, e - s)
        punch = joined.count("!") + joined.count("?")
        score = 2.0 * chat.score_at(hype, s, e) + density + 0.3 * punch
        cands.append({"start": s, "end": e, "score_raw": score,
                      "title": " ".join(joined.split()[:8]), "reason": "offline picker: chat spikes + dense speech"})
    cands.sort(key=lambda c: c["score_raw"], reverse=True)
    top = max((c["score_raw"] for c in cands), default=1.0) or 1.0
    for c in cands:
        c["score"] = int(round(100 * c.pop("score_raw") / top))
    return {"clips": cands}


def snap(raw, transcript, n, min_s, max_s):
    """Validate LLM/heuristic output: clamp to segment boundaries, enforce length, drop overlaps."""
    segs = transcript["segments"]
    if not segs:
        return []
    starts, ends = [s["start"] for s in segs], [s["end"] for s in segs]
    out = []
    for c in raw.get("clips") or []:
        try:
            s, e = float(c["start"]), float(c["end"])
        except (KeyError, TypeError, ValueError):
            continue
        si = min(range(len(starts)), key=lambda k: abs(starts[k] - s))
        ei = min(range(len(ends)), key=lambda k: abs(ends[k] - e))
        ei = max(ei, si)
        while ei + 1 < len(segs) and ends[ei] - starts[si] < min_s:
            ei += 1
        while ei > si and ends[ei] - starts[si] > max_s:
            ei -= 1
        s, e = starts[si], ends[ei]
        if e - s > max_s:
            e = s + max_s
        if e - s < 0.75 * min_s:          # could not reach a sensible length (e.g. end of stream)
            continue
        if any(min(e, o["end"]) - max(s, o["start"]) > 1.0 for o in out):   # clips must not repeat content
            continue
        pad = min(EDGE_PAD_S, (max_s - (e - s)) / 2)        # only into silence, and never past max_s
        s = min(s, max(s - pad, ends[si - 1] if si else 0.0))
        e = max(e, min(e + pad, starts[ei + 1] if ei + 1 < len(segs) else transcript.get("duration", e)))
        out.append({"start": round(s, 2), "end": round(e, 2), "title": str(c.get("title", "")).strip()[:120],
                    "reason": str(c.get("reason", "")).strip()[:300], "score": int(c.get("score", 0) or 0)})
        if len(out) >= n:
            break
    out.sort(key=lambda c: c["start"])
    for i, c in enumerate(out, 1):
        c["id"] = f"clip_{i:02d}"
    return out


def pick(transcript, hype, lang, settings, cache_dir, n=None, extra=""):
    n = int(n or settings.get("clip_count", 6))
    min_s, max_s = int(settings.get("clip_min_s", 20)), int(settings.get("clip_max_s", 75))
    mode = settings.get("llm", "auto")
    use_gemini = mode == "gemini" or (mode == "auto" and gemini_key())
    if mode == "gemini" and not gemini_key():
        raise RuntimeError("Gemini is selected but there is no key. Add one in Settings, then try again.")
    raw = gone = None
    for model in dict.fromkeys((settings["gemini_model"], *SPARE_MODELS)) if use_gemini else ():
        try:
            raw = _gemini(build_prompt(transcript, hype, lang, n, min_s, max_s, extra), model, cache_dir,
                          usable=lambda d: snap(d, transcript, n, min_s, max_s))
            picker = f"gemini:{model}"
            break
        except ModelGone as e:
            print(f"Google has no model called {model} any more")
            gone = gone or e
    if gone and raw is None and mode == "gemini":
        raise gone
    if raw is None:
        raw, picker = offline(transcript, hype, n, min_s, max_s), "offline"
    clips = snap(raw, transcript, n, min_s, max_s)
    for c in clips:
        c["picker"] = picker
    return clips
