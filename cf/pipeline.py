"""Link -> clips. Each stage writes a file and is skipped if that file exists, so a crashed or cancelled
job resumes where it stopped. Video-level files (audio, chat, transcript) are shared by all jobs for
the same video; job-level files (picks, renders) live in jobs/<job_id>/."""
import json
import re
import traceback
from pathlib import Path

from . import asr, captions, chat, langs, picker, render, source
from .settings import storage

STAGES = ["check", "audio", "chat", "transcribe", "pick", "video", "render"]


def read_json(p, default=None):
    p = Path(p)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def write_json(p, data):
    p = Path(p)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def run(job, settings, report, should_stop):
    """job: dict with id, url, lang, options(dict). report(stage, fraction 0-1, message)."""
    def step(stage, frac=0.0, msg=""):
        if should_stop():
            raise InterruptedError("cancelled")
        report(stage, frac, msg)

    root = storage(settings)
    opts = job.get("options") or {}
    lang = langs.get(job["lang"])
    threads = int(settings.get("cpu_threads", 4))

    step("check", 0, "checking link")
    info = source.probe(job["url"], settings)
    vdir = root / "videos" / info["id"]
    vdir.mkdir(parents=True, exist_ok=True)
    write_json(vdir / "info.json", info)
    jdir = root / "jobs" / f"{int(job['id']):04d}_{int(job.get('created') or 0)}"
    jdir.mkdir(parents=True, exist_ok=True)
    report("check", 1, info["title"], video_dir=str(vdir), job_dir=str(jdir), title=info["title"])

    model_id = asr.model_for(lang, settings)
    tpath = asr.transcript_path(vdir, lang["code"], model_id)
    wav = vdir / source.WAV_NAME
    if not (tpath.exists() and info.get("duration")):       # otherwise nothing below needs the audio
        step("audio", 0, "downloading audio")
        def dl_hook(d):
            if d.get("status") == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate")
                step("audio", min(1.0, d["downloaded_bytes"] / total) if total else 0, "downloading audio")
        wav = source.download_audio(info, vdir, threads, dl_hook)

    step("chat", 0, "fetching chat replay")
    hype_file = vdir / f"hype.lag{float(settings.get('chat_reaction_lag_s', 8)):g}.json"
    hype = read_json(hype_file)
    chat_note = ""
    if hype is None:
        try:
            chat_file = source.download_chat(info, vdir)
        except Exception:                       # chat only helps the picker; the job can go on without it
            traceback.print_exc()
            chat_file, chat_note = None, " (chat replay failed; picked without chat)"
        if chat_file:
            words = list(lang["_app_defaults"].get("hype_words") or []) + list(lang["app"].get("hype_words") or [])
            hype = chat.hype(chat.parse(chat_file), info.get("duration") or source.ffprobe_duration(wav),
                             float(settings.get("chat_reaction_lag_s", 8)), hype_words=words)
            write_json(hype_file, hype)
        else:                                   # not saved: the replay may appear on YouTube later
            hype = {"messages": 0, "scores": [], "peaks": [], "note": "no chat replay"}

    step("transcribe", 0, f"loading speech model {model_id} (first use downloads it)")
    transcript = asr.transcribe(wav, lang, settings, tpath, lambda f, m: step("transcribe", f, m), should_stop)

    step("pick", 0, "choosing moments")
    picks_file = jdir / "picks.json"
    clips = read_json(picks_file)
    if not clips:
        clips = picker.pick(transcript, hype, lang, settings, vdir, n=opts.get("clip_count"),
                            extra=opts.get("instructions", ""))
        for c in clips:
            c["hype"] = chat.score_at(hype, c["start"], c["end"])
        if not clips:                           # raised before saving, so a retry picks again
            raise RuntimeError("no usable moments found (transcript empty or too short)")
        write_json(picks_file, clips)

    font = langs.font_file(lang)
    render.ensure_font(jdir, font)
    layout = opts.get("layout") or settings.get("layout", "blur")
    for i, c in enumerate(clips):
        if (jdir / f"{c['id']}.mp4").exists():
            continue
        step("video", i / len(clips), f"getting video for {c['id']} ({asr.fmt(c['start'])}-{asr.fmt(c['end'])})")
        src, offset = source.fetch_section(info, vdir, c["start"], c["end"], settings)
        step("render", i / len(clips), f"rendering {c['id']}")
        words = captions.clip_words(transcript, c["start"], c["end"])
        # offline titles are just the clip's first words, which the captions already show
        title = c["title"] if settings.get("show_title", True) and c.get("picker") != "offline" else None
        ass = captions.build_ass(words, c["end"] - c["start"], lang["caption_font"]["family"],
                                 int(settings.get("caption_size", 76)), int(settings.get("caption_max_chars", 24)),
                                 title)
        (jdir / f"{c['id']}.ass").write_text(ass, encoding="utf-8")
        render.render_clip(src, offset, c["start"], c["end"], jdir, c["id"], layout, threads)
    if settings.get("delete_audio_after") and wav.exists():
        wav.unlink()
    report("done", 1, f"{len(clips)} clips ready{chat_note}")
    return clips


def edits(job_dir, clip_id):
    """Numbers of the caption edits rendered for this clip (see edit.py), oldest first."""
    names = (re.fullmatch(rf"{clip_id}_edit(\d+)\.mp4", p.name) for p in Path(job_dir).glob(f"{clip_id}_edit*.mp4"))
    return sorted(int(m[1]) for m in names if m)


def job_clips(job_dir):
    """Clips of a finished (or partly finished) job, with the file paths of the latest version."""
    if not job_dir:
        return []
    jdir = Path(job_dir)
    out = []
    for c in read_json(jdir / "picks.json", []) or []:
        if not (jdir / f"{c['id']}.mp4").exists():
            continue
        done = edits(jdir, c["id"])
        name = f"{c['id']}_edit{done[-1]}" if done else c["id"]
        jpg = jdir / f"{name}.jpg"
        out.append({**c, "file": str(jdir / f"{name}.mp4"), "ass": str(jdir / f"{name}.ass"),
                    "thumb": str(jpg) if jpg.exists() else None})
    return out
