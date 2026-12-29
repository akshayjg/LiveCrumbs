"""Caption editing for a finished clip. The clip's own .ass file is what gets edited, so the look stays the same.
The original clip_XX.* files are never changed: an edit is rendered as clip_XX_edit<n>.*, and only the latest is kept."""
from pathlib import Path

from . import captions, pipeline, render, source


def clean_rows(rows, duration):
    """Check the edited [start, end, text] rows. Raises ValueError with a message for the user."""
    if any(len(r) != 3 for r in rows):
        raise ValueError("The table must have only the columns start, end and text. Click the clip again to reset it.")
    out = []
    for i, (s, e, text) in enumerate(rows, 1):
        text = " ".join(str(text or "").split())
        if not text:                            # clearing the text removes the line
            continue
        try:
            s, e = float(s), float(e)
        except (TypeError, ValueError):
            raise ValueError(f"Line {i}: start and end must be seconds, for example 3.5.")
        if not 0 <= s < e:
            raise ValueError(f"Line {i}: the end must be later than the start, and the start can't be below 0.")
        if s >= duration:
            raise ValueError(f"Line {i} starts after the clip ends ({duration:.1f} s).")
        out.append([s, min(e, duration), text])
    out.sort(key=lambda r: r[0])
    for a, b in zip(out, out[1:]):
        if a[0] == b[0]:
            raise ValueError(f"Two lines start at the same time ({a[0]:g} s).")
        a[1] = min(a[1], b[0])                  # one caption on screen at a time
    return out


def save(job, clip_id, rows, title, settings):
    """Render the clip again with these captions."""
    jdir, vdir = Path(job["job_dir"]), Path(job["video_dir"])
    clip = next(c for c in pipeline.job_clips(jdir) if c["id"] == clip_id)
    start, end = clip["start"], clip["end"]
    rows = clean_rows(rows, end - start)
    old = pipeline.edits(jdir, clip_id)
    name = f"{clip_id}_edit{old[-1] + 1 if old else 1}"
    ass = Path(clip["ass"]).read_text(encoding="utf-8")
    (jdir / f"{name}.ass").write_text(captions.replace_lines(ass, rows, end - start, " ".join((title or "").split())),
                                      encoding="utf-8")
    info = pipeline.read_json(vdir / "info.json") or source.probe(job["url"], settings)
    src, offset = source.fetch_section(info, vdir, start, end, settings)
    layout = (job.get("options") or {}).get("layout") or settings.get("layout", "blur")
    render.render_clip(src, offset, start, end, jdir, name, layout, int(settings.get("cpu_threads", 4)))
    for n in old:
        for ext in ("mp4", "jpg", "ass"):
            try:
                (jdir / f"{clip_id}_edit{n}.{ext}").unlink(missing_ok=True)
            except PermissionError:             # still being played; harmless to leave
                pass
