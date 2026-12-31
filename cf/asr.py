"""Speech-to-text with faster-whisper (CTranslate2). Word timestamps when the model supports them.
Long audio is done in ~10-minute chunks cut at quiet moments; progress is saved after every chunk,
so a cancelled or crashed transcription resumes at the last finished chunk."""
import gc
import os
import re
import threading
import time
import wave

import numpy as np

from . import langs
from .settings import read_json, storage, write_json

SR = 16000
# Whisper redoes text that compresses too well, as if it were stuck in a loop. Its own limit, 2.4, fits English;
# correct Tamil and Malayalam reach 2.4-3.2, real loops start around 3.5.
LOOP_RATIO = 3.3
# For our models that come without a tokenizer.json (Malayalam). faster-whisper would fetch the newest one of the same repo itself.
TOKENIZER = {"repo_id": "openai/whisper-tiny", "filename": "tokenizer.json", "revision": "169d4a4341b33bc18d8881c4b69c2e104e1cc0af"}


def model_for(lang, settings):
    return (settings.get("asr_model_override") or "").strip() or lang["app"].get("asr_model") or "small"


def revision_for(lang, settings):
    """The exact version we chose for this language's model. None, so the newest, for a model the user typed in."""
    return lang["app"].get("asr_revision") if model_for(lang, settings) == lang["app"].get("asr_model") else None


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


def download_model(model_id, folder, report, revision=None):
    """Get the speech model into `folder`, unless it is there. report(part done 0-1, message) is called twice a second;
    it may raise InterruptedError to stop. A stopped download starts from the beginning the next time."""
    if os.path.isdir(model_id):
        return
    from faster_whisper.utils import _MODELS
    from huggingface_hub import constants, hf_hub_download, snapshot_download
    from huggingface_hub.errors import DryRunError, RepositoryNotFoundError, RevisionNotFoundError
    from tqdm import tqdm
    constants.DOWNLOAD_CHUNK_SIZE = 1 << 20     # 1 MB; its own 10 MB is over a minute without news on a slow line
    constants.HF_HUB_DISABLE_XET = True         # its other way to download can't be stopped halfway
    sizes, bars, stop, failed = [], [], threading.Event(), []

    class Bar(tqdm):
        """Counts, but prints nothing. The library makes one bar for the files and two for the bytes."""
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **{**kwargs, "disable": True})
            if kwargs.get("unit") == "B":
                bars.append(self)

        def update(self, n=1):
            if stop.is_set():
                raise InterruptedError("cancelled")
            self.n += n or 0

    def work():
        def get(**options):
            return snapshot_download(_MODELS.get(model_id, model_id), revision=revision, cache_dir=str(folder), tqdm_class=Bar, allow_patterns=[
                "config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"], **options)
        try:
            try:                                # the bars learn a file's size only when it starts, so ask for all of them first
                sizes.extend(f.file_size or 0 for f in get(dry_run=True) if f.will_download)
            except DryRunError:                 # Hugging Face can't be reached; that is fine if the model is already here
                pass
            path = get()
            if revision and not os.path.isfile(os.path.join(path, "tokenizer.json")):
                hf_hub_download(**TOKENIZER, local_dir=path, tqdm_class=Bar)
        except Exception as e:
            failed.append(e)
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    try:
        while thread.is_alive():
            thread.join(.5)
            done, total = max((b.n for b in bars), default=0), sum(sizes)
            if total:
                report(min(1.0, done / total), f"{done / 1e6:.0f} of {total / 1e6:.0f} MB. This is needed only once.")
            else:
                report(0, "")
    finally:
        stop.set()                              # after a cancel, the thread ends at its next piece
    if failed and isinstance(failed[0], (RepositoryNotFoundError, RevisionNotFoundError)):
        raise RuntimeError(f"The speech model {model_id} is no longer on Hugging Face, or its name is wrong. Look for a newer version of "
                           "LiveCrumbs, or check Settings > Technical > Speech model.") from failed[0]
    if failed:
        raise RuntimeError("The speech model couldn't be downloaded. Check your internet connection and the free space on "
                           "your disk, then try again.") from failed[0]


def transcribe(wav, lang, settings, out_path, progress=None, should_stop=None, chunk_s=600.0):
    done = read_json(out_path)
    if done:
        return done
    from faster_whisper import WhisperModel
    model_id = model_for(lang, settings)
    part_path = out_path.with_suffix(".partial.json")
    part = read_json(part_path) or {"next": 0.0, "segments": []}
    model = WhisperModel(model_id, revision=revision_for(lang, settings), device="cpu", compute_type="int8",
                         cpu_threads=int(settings.get("cpu_threads", 4)),
                         download_root=str(storage(settings) / "models"))   # models live with the data, not on C:
    t_start, done_at_start = time.time(), part["next"]
    try:
        with wave.open(str(wav), "rb") as wf:
            total = wf.getnframes() / SR
            while part["next"] < total - 0.5:
                start = part["next"]
                end = _quiet_cut(wf, start + chunk_s, total)
                segments, _ = model.transcribe(_read(wf, start, end), language=lang.get("whisper_code"),
                                               word_timestamps=True, vad_filter=True,
                                               compression_ratio_threshold=LOOP_RATIO,
                                               condition_on_previous_text=False,       # so one bad passage can't spoil the next
                                               chunk_length=lang["app"].get("asr_window_s"))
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
                write_json(part_path, part, indent=None)    # checkpoint after each chunk
    finally:
        del model
        gc.collect()
    data = {"lang": lang["code"], "model": model_id, "duration": total, "segments": part["segments"]}
    write_json(out_path, data, indent=None)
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
