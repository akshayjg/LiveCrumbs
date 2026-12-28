"""Live-chat hype from yt-dlp's live_chat replay (JSON lines). Computed locally; chat never goes to the LLM."""
import json
import re
import statistics


def _run_text(run):
    if "text" in run:
        return run["text"]
    emoji = run.get("emoji") or {}
    eid = emoji.get("emojiId", "")
    if eid and len(eid) <= 8:          # standard emoji: the id is the character itself
        return eid
    return (emoji.get("shortcuts") or [""])[0]


def parse(path):
    """-> list of (seconds, text)."""
    msgs = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            rep = obj.get("replayChatItemAction") or {}
            try:
                t = int(rep.get("videoOffsetTimeMsec", 0)) / 1000.0
            except (TypeError, ValueError):
                continue
            for act in rep.get("actions") or []:
                item = (act.get("addChatItemAction") or {}).get("item") or {}
                rend = item.get("liveChatTextMessageRenderer") or item.get("liveChatPaidMessageRenderer")
                if not rend:
                    continue
                runs = (rend.get("message") or {}).get("runs") or []
                msgs.append((t, "".join(_run_text(r) for r in runs)))
    return msgs


def _word_pattern(w):
    """Whole words for plain English (the last letter may repeat: "lolll"), so "w" doesn't match "now".
    Emoji, "!!!" and Indian-language words match anywhere."""
    w = w.lower()
    if w.isascii() and w[-1].isalnum():
        return re.compile(rf"(?<!\w){re.escape(w)}+(?!\w)")
    return re.compile(re.escape(w))


def hype(msgs, duration, lag_s=8.0, bin_s=10.0, hype_words=(), window_bins=30):
    """Messages per bin (hype words count extra), shifted back by the reaction lag, divided by a rolling
    median baseline so a growing audience doesn't make the whole second half look 'hype'."""
    n = max(1, int((duration or 0) // bin_s) + 1)
    counts = [0.0] * n
    patterns = [_word_pattern(w) for w in hype_words if w]
    for t, text in msgs:
        if t < lag_s:                  # can't be a reaction to anything in the stream (and would pile into bin 0)
            continue
        i = int((t - lag_s) // bin_s)
        if i < n:
            low = text.lower()
            counts[i] += 1.0 + 0.5 * sum(1 for p in patterns if p.search(low))
    scores = []
    for i in range(n):
        lo, hi = max(0, i - window_bins), min(n, i + window_bins + 1)
        base = statistics.median(counts[lo:hi]) or 1.0
        scores.append(round(counts[i] / max(base, 1.0), 3))
    order = sorted(range(n), key=lambda i: scores[i], reverse=True)
    peaks = [{"t": i * bin_s, "score": scores[i], "messages": counts[i]} for i in order[:20] if scores[i] >= 2.0]
    return {"bin_s": bin_s, "lag_s": lag_s, "messages": len(msgs), "scores": scores, "peaks": peaks}


def score_at(h, start, end):
    """Max hype score inside [start, end]; 0 if no chat."""
    if not h or not h.get("scores"):
        return 0.0
    b = h["bin_s"]
    vals = h["scores"][int(start // b): int(end // b) + 1]
    return max(vals) if vals else 0.0
