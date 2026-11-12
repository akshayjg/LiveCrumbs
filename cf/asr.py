"""Speech-to-text with faster-whisper (CTranslate2). Word timestamps when the model supports them.
Long audio is done in ~10-minute chunks cut at quiet moments; progress is saved after every chunk,
so a cancelled or crashed transcription resumes at the last finished chunk."""
import gc
import json
import re
import time
import wave

import numpy as np

from . import langs

SR = 16000


def model_for(lang, settings):
    return (settings.get("asr_model_override") or "").strip() or lang["app"].get("asr_model") or "small"


def transcript_path(vdir, lang_code, model_id):
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", model_id)
    return vdir / f"transcript.{lang_code}.{slug}.json"


def _read(wf, start_s, end_s):
    wf.setpos(int(start_s * SR))
    raw = wf.readframes(int((end_s - start_s) * SR))
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0


def _quiet_cut(wf, target, total, search=15.0, win=0.4):
    """Cut point near `target`: the quietest `win` seconds in the `search` seconds before it."""
    if target >= total:
        return total
    lo = max(0.0, target - search)
    a = _read(wf, lo, target)
    n = int(win * SR)
    if len(a) < n * 2:
        return target
    e = np.convolve(a * a, np.ones(n, np.float32), "valid")[::160]   # 10 ms hops
    return round(lo + (int(np.argmin(e)) * 160 + n / 2) / SR, 2)


def _save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def transcribe(wav, lang, settings, out_path, progress=None, should_stop=None, chunk_s=600.0):
    if out_path.exists():
        return json.loads(out_path.read_text(encoding="utf-8"))
    from faster_whisper import WhisperModel

    from .settings import storage
    model_id = model_for(lang, settings)
    part_path = out_path.with_suffix(".partial.json")
    part = json.loads(part_path.read_text(encoding="utf-8")) if part_path.exists() else {"next": 0.0, "segments": []}
    model = WhisperModel(model_id, device="cpu", compute_type="int8", cpu_threads=int(settings.get("cpu_threads", 4)),
                         download_root=str(storage(settings) / "models"))   # models live with the data, not on C:
    t_start, done_at_start = time.time(), part["next"]
    try:
        with wave.open(str(wav), "rb") as wf:
            total = wf.getnframes() / SR
            while part["next"] < total - 0.5:
                start = part["next"]
                end = _quiet_cut(wf, start + chunk_s, total)
                segments, _ = model.transcribe(_read(wf, start, end), language=lang.get("whisper_code"),
                                               word_timestamps=True, vad_filter=True)
                for s in segments:
                    if should_stop and should_stop():
                        raise InterruptedError("cancelled")
                    words = [[langs.normalize(w.word, lang), round(start + w.start, 3), round(start + w.end, 3),
                              round(w.probability, 3)] for w in (s.words or [])]
                    text = langs.normalize(s.text.strip(), lang)
                    if text:
                        part["segments"].append({"start": round(start + s.start, 3), "end": round(start + s.end, 3),
                                                 "text": text, "words": words})
                    if progress:
                        progress(min(1.0, (start + s.end) / total), _eta(start + s.end, total, t_start, done_at_start))
                part["next"] = end
                _save(part_path, part)                      # checkpoint after each chunk
    finally:
        del model
        gc.collect()
    data = {"lang": lang["code"], "model": model_id, "duration": total, "segments": part["segments"]}
    _save(out_path, data)
    part_path.unlink(missing_ok=True)
    return data


def _eta(pos, total, t_start, done_at_start):
    spent, covered = time.time() - t_start, pos - done_at_start
    msg = f"transcribed {fmt(pos)} / {fmt(total)}"
    if covered > 30 and spent > 20:
        msg += f" · about {fmt((total - pos) * spent / covered)} left"
    return msg


def fmt(t):
    t = int(t or 0)
    return f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"
