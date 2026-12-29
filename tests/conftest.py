"""Shared fixtures. Media is generated with ffmpeg at test time (nothing large is stored in the repo) and the
speech model is never loaded: tests use a pre-written transcript, which pipeline/asr pick up as already done."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
needs_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe not on PATH")

# Malayalam lines with conjuncts and chillu letters: the cases that break without HarfBuzz shaping.
ML_LINES = ["ഇന്ന് നമ്മൾ ഒരു പുതിയ കാര്യം നോക്കാം", "ഇത് ശരിക്കും അത്ഭുതം ആണ്", "എല്ലാവരും കമന്റ് ചെയ്യൂ",
            "അടുത്ത ഭാഗം വളരെ രസകരമാണ്", "ക്ഷമിക്കണം ഒരു നിമിഷം", "ഇതാ ഫലം വന്നു"]


def ffmpeg(*args, cwd=None):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], check=True, cwd=cwd)


def probe_streams(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,pix_fmt:format=duration",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def make_transcript(duration, seg_s=5.0, lang="ml"):
    """Segments every `seg_s` seconds with word timings, in the shape asr.transcribe writes."""
    segs, t, i = [], 0.0, 0
    while t + seg_s <= duration:
        text = ML_LINES[i % len(ML_LINES)]
        words, toks = [], text.split()
        step = seg_s / len(toks)
        for k, w in enumerate(toks):
            words.append([w, round(t + k * step, 3), round(t + (k + 1) * step - 0.05, 3), 0.9])
        segs.append({"start": t, "end": t + seg_s, "text": text, "words": words})
        t += seg_s
        i += 1
    return {"lang": lang, "model": "test", "duration": duration, "segments": segs}


def chat_line(t_ms, text):
    return json.dumps({"replayChatItemAction": {"videoOffsetTimeMsec": str(t_ms), "actions": [
        {"addChatItemAction": {"item": {"liveChatTextMessageRenderer": {"message": {"runs": [{"text": text}]}}}}}]}})


@pytest.fixture(scope="session")
def stream(tmp_path_factory):
    """60 s 320x240 test video with a tone, plus a chat replay sidecar with a burst around 38-40 s."""
    if not HAS_FFMPEG:
        pytest.skip("ffmpeg/ffprobe not on PATH")
    d = tmp_path_factory.mktemp("stream")
    mp4 = d / "stream.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=320x240:rate=25:duration=60",
           "-f", "lavfi", "-i", "sine=frequency=440:duration=60",
           "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(mp4))
    lines = [chat_line(t * 1000, "hi") for t in range(0, 60, 6)]               # background chatter
    lines += [chat_line(38000 + k * 100, "😂😂 lol") for k in range(25)]       # the hype moment
    (d / "stream.live_chat.json").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return mp4


@pytest.fixture()
def settings(tmp_path):
    from cf import settings as cfg
    s = dict(cfg.DEFAULTS)
    s.update(storage_dir=str(tmp_path / "store"), llm="offline", allow_local_files=True, asr_model_override="test",
             clip_count=2, clip_min_s=15, clip_max_s=25, cpu_threads=2)
    return s
