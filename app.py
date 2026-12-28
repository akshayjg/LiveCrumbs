"""LiveCrumbs - finished YouTube live streams -> captioned vertical clips (Indian languages).
Run:  .venv\\Scripts\\python app.py      (opens on http://127.0.0.1:7860, this computer only)"""
import socket
import sys
import textwrap
import time
import traceback
import webbrowser
from datetime import datetime
from pathlib import Path

import gradio as gr

from cf import captions, edit, jobs, langs, look, pipeline, settings as cfg
from cf.asr import fmt

sys.stdout.reconfigure(encoding="utf-8")
SETTINGS = cfg.load()
STORE_DIR = cfg.storage(SETTINGS)
gr.set_static_paths([str(STORE_DIR), str(cfg.FONTS_DIR)])     # serve clips in place; no copies into Gradio's cache
store = jobs.Store(STORE_DIR / "app.db")
worker = jobs.Worker(store)
LOOK = {"theme": look.THEME, "css": look.FONTS_CSS, "css_paths": [look.CSS_FILE],
        "js": "() => document.body.classList.add('dark')"}
STATUS = {"queued": "Waiting", "done": "Done", "error": "Failed", "rejected": "Not accepted", "cancelled": "Cancelled"}
STAGES = {"check": "Checking the link", "audio": "Downloading audio", "chat": "Reading the chat",
          "transcribe": "Transcribing", "pick": "Choosing moments", "video": "Downloading clips", "render": "Making clips"}


def picker_note():
    s = cfg.load()
    if s["llm"] == "offline" or (s["llm"] == "auto" and not cfg.gemini_key_present()):
        return "Clip picker: **offline** (no AI). Set `GOOGLE_API_KEY` and restart to use Gemini."
    return f"Clip picker: **Gemini** (`{s['gemini_model']}`)."


def add_job(url, lang, count, layout, instructions):
    if not (url or "").strip():
        gr.Warning("Paste a link first.")
        return [gr.skip()] * 4
    opts = {"clip_count": int(count), "layout": layout, "instructions": (instructions or "").strip()[:500]}
    jid = store.add(url, lang, opts)
    worker.wake.set()
    gr.Info(f"Added job #{jid}.")
    return "", gr.Tabs(selected="queue"), *tick()


def job_choices():
    """The job list: title on the first line, state and date on the second."""
    out = []
    for j in store.list():
        state = STATUS.get(j["status"]) or f"{STAGES.get(j['stage'], 'Starting')} {int(j['progress'] * 100)}%"
        day = datetime.fromtimestamp(j["created"]).strftime("%d %b, %H:%M")
        title = " ".join((j["title"] or j["url"]).split()).removeprefix("https://").removeprefix("www.")
        limit = 32 if title.isascii() else 24           # Indian scripts are wider; cut between words, not inside one
        title = textwrap.shorten(title, limit, placeholder="…") if " " in title else title[:limit]
        out.append((f"{title}\n{state} · #{j['id']} · {day}", j["id"]))
    return out


def now_running():
    j = store.get(worker.current) if worker.current else None
    if j:
        return look.progress(j["title"], STAGES.get(j["stage"], "Starting"), j["progress"], j["message"])
    rows = store.list()
    waiting = sum(1 for j in rows if j["status"] == "queued")
    text = f"{waiting} waiting to start" if waiting else "Nothing is running" if rows else \
        "No jobs yet. Paste a link in Make clips to start one."
    return f'<p class="lc-quiet">{text}</p>'


def tick():
    # update choices only: setting value here could undo a pick the user made between polls
    return now_running(), gr.Radio(choices=job_choices())


def open_clip(job_id, c):
    """-> player, clip details, and the caption editor's contents (which clip, title, lines)."""
    if not c:
        return None, "", None, "", []
    hype = f" · chat hype x{c['hype']:.1f}" if c.get("hype") else ""
    md = (f"### {c['title']}\n{fmt(c['start'])} – {fmt(c['end'])} ({c['end'] - c['start']:.0f}s) · score {c['score']}"
          f"{hype} · picked by `{c.get('picker', '?')}`\n\n{c['reason']}\n\nFile: `{c['file']}`")
    rows, title = captions.read_ass(Path(c["ass"]).read_text(encoding="utf-8"))
    return c["file"], md, {"job": int(job_id), "clip": c["id"]}, title, rows


def show_job(job_id):
    if job_id is None:
        return [], [], "Pick a job to see its clips.", gr.Column(visible=False), *open_clip(None, None)
    j = store.get(int(job_id))
    clips = pipeline.job_clips(j and j["job_dir"])
    gallery = [(c["thumb"] or c["file"], f"{n} · {fmt(c['start'])}") for n, c in enumerate(clips, 1)]
    state = STATUS.get(j["status"], "Running")
    info = f"### {j['title']}\n" + (j["message"] if j["status"] == "done" else f"{state}. {j['message']}")
    return gallery, clips, info, gr.Column(visible=bool(clips)), *open_clip(job_id, clips[0] if clips else None)


def pick_clip(job_id, clips, evt: gr.SelectData):
    return open_clip(job_id, clips[evt.index])


def save_captions(editing, title, rows):
    try:
        if not editing:
            raise ValueError("Pick a clip first.")
        edit.save(store.get(editing["job"]), editing["clip"], rows, title, cfg.load())
    except Exception as e:          # not gr.Error: that covers the table, and the user needs it to fix the line
        traceback.print_exc()
        gr.Warning(f"Not saved. {e}")
        return [gr.skip()] * 9
    gallery, clips, info, detail, *_ = show_job(editing["job"])
    gr.Info("Saved. The clip now has your captions.")
    return gallery, clips, info, detail, *open_clip(editing["job"], next(c for c in clips if c["id"] == editing["clip"]))


def cancel(job_id):
    if job_id is not None:
        worker.cancel(int(job_id))
    return tick()


def retry(job_id):
    if job_id is not None:
        store.update(int(job_id), status="queued", message="re-queued (finished stages are reused)")
        worker.wake.set()
    return tick()


SETTING_FIELDS = ["storage_dir", "llm", "gemini_model", "cpu_threads", "asr_model_override", "clip_count", "clip_min_s",
                  "clip_max_s", "section_pad_s", "video_max_height", "layout", "caption_size", "caption_max_chars",
                  "show_title", "chat_reaction_lag_s", "allow_local_files", "delete_audio_after"]


def save_settings(*vals):
    data = dict(zip(SETTING_FIELDS, vals))
    for k in ("cpu_threads", "clip_count", "clip_min_s", "clip_max_s", "video_max_height", "caption_size",
              "caption_max_chars"):
        data[k] = int(data[k])
    for k in ("section_pad_s", "chat_reaction_lag_s"):
        data[k] = float(data[k])
    if data["clip_min_s"] >= data["clip_max_s"]:
        return "Min clip length must be below max.", picker_note()
    old = cfg.load()["storage_dir"]
    cfg.save(data)
    note = (" Storage folder changed: restart the app to use it. "
            "Existing clips and history stay in the old folder.") if data["storage_dir"] != old else ""
    return f"Saved at {time.strftime('%H:%M:%S')}.{note} New settings apply to the next job.", picker_note()


def build():
    s = cfg.load()
    lang_choices = langs.choices()
    with gr.Blocks(title="LiveCrumbs", analytics_enabled=False) as demo:
        gr.HTML(look.HEADER)
        with gr.Tabs() as tabs:
            with gr.Tab("Make clips", id="make"), gr.Column(elem_classes="lc-make"):
                url = gr.Textbox(label="Link to a finished YouTube live stream", elem_id="lc-url", max_lines=1,
                                 placeholder="https://www.youtube.com/watch?v=...")
                with gr.Row():
                    lang = gr.Dropdown(lang_choices, value=lang_choices[0][1], label="Spoken language")
                    count = gr.Slider(1, 15, value=s["clip_count"], step=1, label="Number of clips")
                layout = gr.Radio([("Whole frame, blurred edges", "blur"), ("Fill the screen, sides cut off", "crop")],
                                  value=s["layout"], label="How the video fits the tall frame")
                with gr.Accordion("Instructions for the AI picker", open=False):
                    instr = gr.Textbox(show_label=False, lines=2, container=False,
                                       placeholder="e.g. focus on the cooking tips, skip the giveaway part")
                go = gr.Button("Make clips", variant="primary")
                note = gr.Markdown(picker_note(), elem_classes="lc-quiet")
            with gr.Tab("Queue & history", id="queue"), gr.Row(elem_classes="lc-work"):
                with gr.Column(scale=1, min_width=300):
                    running = gr.HTML(now_running())
                    job = gr.Radio(job_choices(), value=None, label="Jobs", elem_id="lc-jobs")
                    with gr.Row():
                        cancel_b = gr.Button("Cancel", size="md", min_width=70)
                        retry_b = gr.Button("Retry", size="md", min_width=70)
                        show = gr.Button("Refresh", size="md", min_width=70)
                with gr.Column(scale=3, min_width=300):
                    job_info = gr.Markdown("Pick a job to see its clips.")
                    clips_state, editing = gr.State([]), gr.State()
                    with gr.Column(visible=False) as detail:
                        gallery = gr.Gallery(show_label=False, columns=6, height="auto", allow_preview=False,
                                             object_fit="cover", fit_columns=False, buttons=[], elem_id="lc-clips")
                        with gr.Row():
                            with gr.Column(scale=2, min_width=260):
                                player = gr.Video(show_label=False, height=520, elem_id="lc-player")
                            with gr.Column(scale=3, min_width=300):
                                title_box = gr.Textbox(label="Title on the clip (blank for none)", max_length=120)
                                lines = gr.Dataframe(headers=["start", "end", "text"], datatype=["number", "number", "str"],
                                                     type="array", column_count=3, column_widths=["16%", "16%", "68%"],
                                                     interactive=True, wrap=True, label="Captions", max_height=350, buttons=[])
                                gr.Markdown("Double-click to change a cell. Times are seconds into the clip. The ⋮ menu adds or "
                                            "deletes a line. Save before you open another clip.", elem_classes="lc-quiet")
                                save_b = gr.Button("Save & re-render clip", variant="primary")
                        with gr.Accordion("About this clip", open=False):
                            clip_md = gr.Markdown()
            with gr.Tab("Settings", id="settings"), gr.Column(elem_classes="lc-make"):
                f = {}
                gr.Markdown("### New clips")
                with gr.Row():
                    f["clip_count"] = gr.Number(s["clip_count"], label="How many", precision=0)
                    f["clip_min_s"] = gr.Number(s["clip_min_s"], label="Shortest (seconds)", precision=0)
                    f["clip_max_s"] = gr.Number(s["clip_max_s"], label="Longest (seconds)", precision=0)
                f["layout"] = gr.Radio([("Whole frame, blurred edges", "blur"), ("Fill the screen, sides cut off", "crop")],
                                       value=s["layout"], label="How the video fits the tall frame")
                gr.Markdown("### Captions")
                with gr.Row():
                    f["caption_size"] = gr.Number(s["caption_size"], label="Text size", precision=0)
                    f["caption_max_chars"] = gr.Number(s["caption_max_chars"], label="Most characters per line", precision=0)
                f["show_title"] = gr.Checkbox(s["show_title"], label="Show the title on the clip")
                gr.Markdown("### Choosing moments")
                f["llm"] = gr.Radio([("Gemini if a key is set", "auto"), ("Always Gemini", "gemini"), ("Offline", "offline")],
                                    value=s["llm"], label="Clip picker")
                gr.Markdown("The Gemini key is read only from the `GOOGLE_API_KEY` environment variable. "
                            f"Key found: **{'yes' if cfg.gemini_key_present() else 'no'}**.", elem_classes="lc-quiet")
                gr.Markdown("### Storage")
                f["storage_dir"] = gr.Textbox(s["storage_dir"], label="Folder for videos and clips (restart after changing it)",
                                               max_lines=1)
                f["delete_audio_after"] = gr.Checkbox(s["delete_audio_after"], label="Delete the stream's audio after a job")
                with gr.Accordion("Advanced", open=False):
                    with gr.Row():
                        f["gemini_model"] = gr.Textbox(s["gemini_model"], label="Gemini model id")
                        f["asr_model_override"] = gr.Textbox(s["asr_model_override"], label="Speech model (blank: per language)")
                    with gr.Row():
                        f["cpu_threads"] = gr.Slider(1, 12, value=s["cpu_threads"], step=1, label="CPU threads")
                        f["video_max_height"] = gr.Dropdown([480, 720, 1080], value=s["video_max_height"], label="Max video height")
                    with gr.Row():
                        f["section_pad_s"] = gr.Number(s["section_pad_s"], label="Download padding (s)")
                        f["chat_reaction_lag_s"] = gr.Number(s["chat_reaction_lag_s"], label="Chat reaction lag (s)")
                    f["allow_local_files"] = gr.Checkbox(s["allow_local_files"], label="Allow local video files (testing)")
                save = gr.Button("Save settings", variant="primary")
                saved = gr.Markdown()
        go.click(add_job, [url, lang, count, layout, instr], [url, tabs, running, job])
        job_view = [gallery, clips_state, job_info, detail, player, clip_md, editing, title_box, lines]
        show.click(show_job, job, job_view)
        job.change(show_job, job, job_view)
        gallery.select(pick_clip, [job, clips_state], [player, clip_md, editing, title_box, lines])
        save_b.click(save_captions, [editing, title_box, lines], job_view)
        cancel_b.click(cancel, job, [running, job])
        retry_b.click(retry, job, [running, job])
        gr.Timer(2.0).tick(tick, None, [running, job], show_progress="hidden")
        save.click(save_settings, [f[k] for k in SETTING_FIELDS], [saved, note])
    return demo


if __name__ == "__main__":
    show = "--no-browser" not in sys.argv
    demo = build()
    try:
        demo.launch(server_name="127.0.0.1", server_port=7860, share=False, inbrowser=show,
                    allowed_paths=[str(STORE_DIR)], footer_links=[], prevent_thread_lock=True, **LOOK)
    except OSError:
        try:
            socket.create_connection(("127.0.0.1", 7860), timeout=2).close()
        except OSError:
            pass
        else:
            print("LiveCrumbs seems to be open already: http://127.0.0.1:7860")
            if show:
                webbrowser.open("http://127.0.0.1:7860")
            sys.exit()
        raise
    worker.start()      # only after the port is ours: a second copy must not touch the running job
    demo.block_thread()
