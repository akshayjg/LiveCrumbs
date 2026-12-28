"""LiveCrumbs - finished YouTube live streams -> captioned vertical clips (Indian languages).
Run:  .venv\\Scripts\\python app.py      (opens on http://127.0.0.1:7860, this computer only)"""
import socket
import sys
import time
import traceback
import webbrowser
from datetime import datetime
from pathlib import Path

import gradio as gr

from cf import captions, edit, jobs, langs, pipeline, settings as cfg
from cf.asr import fmt

sys.stdout.reconfigure(encoding="utf-8")
SETTINGS = cfg.load()
STORE_DIR = cfg.storage(SETTINGS)
gr.set_static_paths([str(STORE_DIR)])     # serve clips in place; no copies into Gradio's cache
store = jobs.Store(STORE_DIR / "app.db")
worker = jobs.Worker(store)
STATUS_ICON = {"queued": "⏳", "running": "⚙️", "done": "✅", "error": "❌", "rejected": "🚫", "cancelled": "⏹"}


def picker_note():
    s = cfg.load()
    if s["llm"] == "offline" or (s["llm"] == "auto" and not cfg.gemini_key_present()):
        return "Clip picker: **offline** (no AI). Set `GOOGLE_API_KEY` and restart to use Gemini."
    return f"Clip picker: **Gemini** (`{s['gemini_model']}`)."


def add_job(url, lang, count, layout, instructions):
    if not (url or "").strip():
        return "Paste a link first."
    opts = {"clip_count": int(count), "layout": layout, "instructions": (instructions or "").strip()[:500]}
    jid = store.add(url, lang, opts)
    worker.wake.set()
    return f"Added job #{jid}. Watch it in **Queue & history**."


def job_rows():
    rows = []
    for j in store.list():
        pct = f"{int(j['progress'] * 100)}%" if j["status"] == "running" else ""
        rows.append([j["id"], datetime.fromtimestamp(j["created"]).strftime("%d %b %H:%M"),
                     (j["title"] or j["url"])[:70], j["lang"], f"{STATUS_ICON.get(j['status'], '')} {j['status']}",
                     f"{j['stage']} {pct}".strip(), (j["message"] or "")[:120]])
    return rows


def now_running():
    if worker.current is None:
        n = sum(1 for j in store.list() if j["status"] == "queued")
        return f"Idle. {n} queued." if n else "Idle."
    j = store.get(worker.current)
    return f"**#{j['id']}** {j['title'][:60]} — *{j['stage']}* {int(j['progress'] * 100)}% — {j['message']}"


def tick():
    # update choices only: setting value here could undo a pick the user made between polls
    return job_rows(), now_running(), gr.Dropdown(choices=[j["id"] for j in store.list()])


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
        return [], [], "Pick a job.", *open_clip(None, None)
    j = store.get(int(job_id))
    clips = pipeline.job_clips(j and j["job_dir"])
    gallery = [(c["thumb"] or c["file"], f"{c['id']} · {fmt(c['start'])}-{fmt(c['end'])} · {c['title'][:40]}")
               for c in clips]
    info = f"**{j['title']}** — {j['status']}. {len(clips)} clip(s)." + (f"\n\n{j['message']}" if j["message"] else "")
    return gallery, clips, info, *open_clip(job_id, clips[0] if clips else None)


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
        return [gr.skip()] * 8
    gallery, clips, info, *_ = show_job(editing["job"])
    gr.Info("Saved. The clip now has your captions.")
    return gallery, clips, info, *open_clip(editing["job"], next(c for c in clips if c["id"] == editing["clip"]))


def cancel(job_id):
    if job_id is not None:
        worker.cancel(int(job_id))
    return job_rows()


def retry(job_id):
    if job_id is not None:
        store.update(int(job_id), status="queued", message="re-queued (finished stages are reused)")
        worker.wake.set()
    return job_rows()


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
        gr.Markdown("# LiveCrumbs\nFinished YouTube live streams → captioned vertical clips.")
        note = gr.Markdown(picker_note())
        with gr.Tab("Make clips"):
            url = gr.Textbox(label="YouTube link (finished live stream)", placeholder="https://www.youtube.com/watch?v=...")
            with gr.Row():
                lang = gr.Dropdown(lang_choices, value=lang_choices[0][1], label="Spoken language")
                count = gr.Slider(1, 15, value=s["clip_count"], step=1, label="Number of clips")
                layout = gr.Radio([("Whole frame + blurred fill", "blur"), ("Centre crop", "crop")],
                                  value=s["layout"], label="9:16 layout")
            instr = gr.Textbox(label="Extra instructions for the AI picker (optional)", lines=2,
                               placeholder="e.g. focus on the cooking tips, skip the giveaway part")
            go = gr.Button("Make clips", variant="primary")
            added = gr.Markdown()
            go.click(add_job, [url, lang, count, layout, instr], added)
        with gr.Tab("Queue & history"):
            running = gr.Markdown(now_running())
            table = gr.Dataframe(job_rows(), headers=["#", "added", "title", "lang", "status", "stage", "message"],
                                 interactive=False, wrap=True, max_height=320)
            with gr.Row():
                job = gr.Dropdown([j["id"] for j in store.list()], value=None, label="Job", allow_custom_value=False)
                show = gr.Button("Show clips")
                cancel_b = gr.Button("Cancel")
                retry_b = gr.Button("Retry / resume")
            job_info = gr.Markdown()
            clips_state = gr.State([])
            with gr.Row():
                gallery = gr.Gallery(label="Clips", columns=4, height=420, allow_preview=False, object_fit="contain")
                with gr.Column():
                    player = gr.Video(label="Preview", height=420)
                    clip_md = gr.Markdown()
            gr.Markdown("### Edit captions\nDouble-click a cell to change it, then save. Times are seconds from the start of the "
                        "clip. Use a cell's ⋮ menu to add or delete a line. "
                        "Save before you open another clip.")
            editing = gr.State()
            title_box = gr.Textbox(label="Title on the clip (blank for none)", max_length=120)
            lines = gr.Dataframe(headers=["start", "end", "text"], datatype=["number", "number", "str"], type="array",
                                 column_count=3, column_widths=["12%", "12%", "76%"], interactive=True, wrap=True,
                                 label="Caption lines")
            save_b = gr.Button("Save & re-render clip", variant="primary")
            clip_view = [player, clip_md, editing, title_box, lines]
            show.click(show_job, job, [gallery, clips_state, job_info, *clip_view])
            job.change(show_job, job, [gallery, clips_state, job_info, *clip_view])
            gallery.select(pick_clip, [job, clips_state], clip_view)
            save_b.click(save_captions, [editing, title_box, lines], [gallery, clips_state, job_info, *clip_view])
            cancel_b.click(cancel, job, table)
            retry_b.click(retry, job, table)
            gr.Timer(2.0).tick(tick, None, [table, running, job])
        with gr.Tab("Settings"):
            gr.Markdown("Gemini key is read from the `GOOGLE_API_KEY` environment variable only. "
                        f"Key visible to this app: **{'yes' if cfg.gemini_key_present() else 'no'}**.")
            f = {}
            f["storage_dir"] = gr.Textbox(s["storage_dir"], label="Storage folder (needs free space; restart after change)")
            with gr.Row():
                f["llm"] = gr.Radio(["auto", "gemini", "offline"], value=s["llm"], label="Clip picker")
                f["gemini_model"] = gr.Textbox(s["gemini_model"], label="Gemini model id")
                f["cpu_threads"] = gr.Slider(1, 12, value=s["cpu_threads"], step=1, label="CPU threads")
            with gr.Row():
                f["asr_model_override"] = gr.Textbox(s["asr_model_override"], label="Speech model override (blank = per language)")
                f["clip_count"] = gr.Number(s["clip_count"], label="Default clip count", precision=0)
                f["clip_min_s"] = gr.Number(s["clip_min_s"], label="Min clip seconds", precision=0)
                f["clip_max_s"] = gr.Number(s["clip_max_s"], label="Max clip seconds", precision=0)
            with gr.Row():
                f["section_pad_s"] = gr.Number(s["section_pad_s"], label="Download padding (s)")
                f["video_max_height"] = gr.Dropdown([480, 720, 1080], value=s["video_max_height"], label="Max video height")
                f["layout"] = gr.Radio(["blur", "crop"], value=s["layout"], label="Default layout")
                f["caption_size"] = gr.Number(s["caption_size"], label="Caption size", precision=0)
                f["caption_max_chars"] = gr.Number(s["caption_max_chars"], label="Max characters per caption line", precision=0)
            with gr.Row():
                f["show_title"] = gr.Checkbox(s["show_title"], label="Show hook title on clip")
                f["chat_reaction_lag_s"] = gr.Number(s["chat_reaction_lag_s"], label="Chat reaction lag (s)")
                f["allow_local_files"] = gr.Checkbox(s["allow_local_files"], label="Allow local video files (testing)")
                f["delete_audio_after"] = gr.Checkbox(s["delete_audio_after"], label="Delete stream audio after a job")
            save = gr.Button("Save settings", variant="primary")
            saved = gr.Markdown()
            save.click(save_settings, [f[k] for k in SETTING_FIELDS], [saved, note])
    return demo


if __name__ == "__main__":
    show = "--no-browser" not in sys.argv
    demo = build()
    try:
        demo.launch(server_name="127.0.0.1", server_port=7860, share=False, inbrowser=show,
                    allowed_paths=[str(STORE_DIR)], footer_links=[], prevent_thread_lock=True)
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
