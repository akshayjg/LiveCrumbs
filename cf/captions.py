"""ASS subtitles for libass (HarfBuzz shaping -> correct Indic conjuncts). Times are relative to the clip."""


def ass_time(t):
    t = max(0.0, t)
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def esc(text):
    return text.replace("\\", "⧵").replace("{", "(").replace("}", ")").replace("\n", " ").strip()


def clip_words(transcript, start, end):
    """Words inside [start, end] as (text, s, e) in clip time. Falls back to segment-level timing
    (characters spread evenly across the segment) when the model gave no word timestamps."""
    out = []
    for seg in transcript["segments"]:
        if seg["end"] <= start or seg["start"] >= end:
            continue
        words = seg.get("words") or []
        if not words:
            toks = seg["text"].split()
            total = sum(len(w) for w in toks) or 1
            t, dur = seg["start"], seg["end"] - seg["start"]
            words = []
            for w in toks:
                d = dur * len(w) / total
                words.append([w, t, t + d])
                t += d
        for w in words:
            text, ws, we = w[0].strip(), float(w[1]), float(w[2])
            if text and we > start and ws < end:
                out.append((text, max(ws, start) - start, min(we, end) - start))
    return out


def group_lines(words, max_chars=24, max_gap=0.8, max_dur=3.2):
    lines, cur = [], []
    for w in words:
        if cur:
            length = sum(len(x[0]) + 1 for x in cur) + len(w[0])
            if length > max_chars or w[1] - cur[-1][2] > max_gap or w[2] - cur[0][1] > max_dur:
                lines.append(cur)
                cur = []
        cur.append(w)
    if cur:
        lines.append(cur)
    return lines


def _dialogue(rows, duration, title):
    ev = [f"Dialogue: 1,{ass_time(0)},{ass_time(duration)},Title,,0,0,0,,{esc(title)}"] if title else []
    return ev + [f"Dialogue: 0,{ass_time(s)},{ass_time(e)},Cap,,0,0,0,,{esc(text)}" for s, e, text in rows]


def read_ass(ass):
    """-> ([[start, end, text], ...], title) from a file made by build_ass."""
    def seconds(t):
        h, m, s = t.split(":")
        return round(int(h) * 3600 + int(m) * 60 + float(s), 2)
    rows, title = [], ""
    for line in ass.split("\n"):
        if line.startswith("Dialogue: "):
            _, s, e, style, _, _, _, _, _, text = line.split(",", 9)
            if style == "Title":
                title = text
            else:
                rows.append([seconds(s), seconds(e), text])
    return rows, title


def replace_lines(ass, rows, duration, title):
    """The same file with new caption lines and title; the styles stay as they are."""
    return ass.split("Dialogue: ", 1)[0] + "\n".join(_dialogue(rows, duration, title)) + "\n"


def build_ass(words, duration, font_family, size=76, max_chars=24, title=None):
    head = [
        "[Script Info]", "ScriptType: v4.00+", "PlayResX: 1080", "PlayResY: 1920", "WrapStyle: 0",
        "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding",
        f"Style: Cap,{font_family},{size},&H00FFFFFF,&H0000FFFF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,6,2,2,"
        "70,70,380,1",
        f"Style: Title,{font_family},{int(size * 0.8)},&H00FFFFFF,&H00FFFFFF,&H50000000,&H50000000,1,0,0,0,100,100,"
        "0,0,3,18,0,8,80,80,200,1",
        "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    rows = []
    lines = group_lines(words, max_chars)
    for i, line in enumerate(lines):
        s, e = line[0][1], line[-1][2]
        nxt = lines[i + 1][0][1] if i + 1 < len(lines) else duration
        if nxt - e < 0.35:          # close tiny gaps so captions don't flicker
            e = nxt
        rows.append([s, e, " ".join(w[0] for w in line)])
    return "\n".join(head + _dialogue(rows, duration, title)) + "\n"
