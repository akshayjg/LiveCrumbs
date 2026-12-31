"""Input sources. YouTube: only finished live streams (live_status == was_live).
A local file is accepted only when settings.allow_local_files is on (testing aid)."""
import contextlib
import hashlib
import json
import re
import subprocess
from pathlib import Path

from . import downloader

GATE_MESSAGES = {
    "is_live": "This stream is still live. Come back after it ends.",
    "is_upcoming": "This stream hasn't started yet.",
    "post_live": "The stream just ended and YouTube is still processing it. Try again in a while.",
    "not_live": "This is a normal upload, not a live stream. Only finished live streams are supported.",
    None: "YouTube didn't say whether this was a live stream, so it was rejected.",
}


WAV_NAME = "audio.16k.wav"


# what yt-dlp's error contains -> what the user reads
PROBLEMS = (
    (r"not a bot|captcha|rate-limited",
     "YouTube is blocking this connection for now. Wait an hour or use another internet connection, then try again."),
    (r"private video", "This video is private."),
    (r"members-only|join this channel", "This stream is only for the channel's members."),
    (r"sign in|age-restricted|--cookies",
     "YouTube asks for a login to show this stream (an age limit, for example), and LiveCrumbs can't log in."),
    (r"failed to resolve|failed to establish|unable to connect|timed out",
     "The site couldn't be reached. Check your internet connection, then try again."),
)


class GateError(Exception):
    pass


def explain(error):
    """yt-dlp's error without its advice for the command line. The full text is in the log."""
    text = str(error)
    for pattern, message in PROBLEMS:
        if re.search(pattern, text, re.I):
            return message
    text = re.sub(r"^ERROR: (\[[^\]]*\] ([\w-]+: )?)?", "", text)
    return re.split(r"[;.]? *(?:please report this issue|\(caused by)", text, flags=re.I)[0][:300]


@contextlib.contextmanager
def youtube(opts):
    """yt-dlp, with its errors explained."""
    downloader.use_newest()
    import yt_dlp
    try:
        with yt_dlp.YoutubeDL({"quiet": True, "color": "never", **opts}) as ydl:
            yield ydl
    except yt_dlp.utils.DownloadError as e:
        raise RuntimeError(explain(e)) from e


def is_local(src):
    return bool(src) and not re.match(r"^https?://", src.strip(), re.I)


def probe(src, settings):
    """Return a small info dict; raise GateError if the source is not allowed."""
    src = src.strip()
    if re.match(r"([\w-]+\.)?(youtube\.com|youtu\.be)/", src, re.I):
        src = "https://" + src
    if is_local(src):
        if not settings.get("allow_local_files"):
            raise GateError("Paste a YouTube link (local files are off; enable them in Settings for testing).")
        p = Path(src)
        if not p.is_file():
            raise GateError(f"File not found: {src}")
        return {"id": "local_" + hashlib.sha1(str(p.resolve()).encode()).hexdigest()[:10], "title": p.stem,
                "duration": ffprobe_duration(p), "live_status": "local", "local_path": str(p.resolve()),
                "webpage_url": str(p.resolve())}
    # extract_flat: a channel or playlist link is recognised at once, without opening its videos one by one
    opts = {"skip_download": True, "noplaylist": True, "extract_flat": "in_playlist", "playlist_items": "1"}
    try:
        with youtube(opts) as ydl:
            info = ydl.extract_info(src, download=False)
    except RuntimeError as e:
        raise GateError(f"Couldn't open this link. {e}")
    if info.get("_type") == "playlist":
        raise GateError("That's a playlist or channel link. Paste a single stream's link.")
    status = info.get("live_status")
    msg = gate_check({"live_status": status}) if status != "local" else GATE_MESSAGES[None]
    if msg:
        raise GateError(msg)
    subs = info.get("subtitles") or {}
    return {"id": info["id"], "title": info.get("title") or info["id"], "duration": info.get("duration"),
            "live_status": status, "webpage_url": info.get("webpage_url") or src,
            "has_chat_replay": "live_chat" in subs}


def gate_check(info):
    """Pure check used by probe() and tests."""
    status = info.get("live_status")
    if status in ("was_live", "local"):
        return None
    return GATE_MESSAGES.get(status, GATE_MESSAGES[None])


def ffprobe_duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return float(json.loads(out)["format"]["duration"])


def extract_wav(src, wav_path, threads=4):
    tmp = wav_path.with_suffix(".tmp.wav")      # renamed when complete, so a crash can't leave a half file behind
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-threads", str(threads), "-i", str(src),
                    "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(tmp)], check=True)
    tmp.replace(wav_path)


def download_audio(info, vdir, threads=4, hook=None):
    """-> 16 kHz mono wav in vdir. `hook` may raise InterruptedError to cancel the download."""
    wav = vdir / WAV_NAME
    if wav.exists():
        return wav
    if info.get("local_path"):
        extract_wav(info["local_path"], wav, threads)
        return wav
    downloader.use_newest()
    import yt_dlp

    def cancellable(d):
        try:
            hook(d)
        except InterruptedError as e:           # an OSError, which yt-dlp would report as a failed download
            raise yt_dlp.utils.DownloadCancelled(str(e))
    opts = {"noprogress": True, "format": "bestaudio/best",
            "outtmpl": str(vdir / "audio_src.%(ext)s"), "progress_hooks": [cancellable] if hook else []}
    try:
        with youtube(opts) as ydl:
            ydl.download([info["webpage_url"]])
    except yt_dlp.utils.DownloadCancelled as e:
        raise InterruptedError(str(e))
    srcs = [p for p in vdir.glob("audio_src.*") if p.suffix not in (".part", ".ytdl")]
    if not srcs:
        raise RuntimeError("audio download produced no file")
    extract_wav(srcs[0], wav, threads)
    srcs[0].unlink()
    return wav


def download_chat(info, vdir):
    """Chat replay as yt-dlp's live_chat JSON-lines file, or None if the stream has none."""
    out = vdir / "chat.live_chat.json"
    if out.exists():
        return out
    if info.get("local_path"):
        side = Path(info["local_path"]).with_suffix(".live_chat.json")  # test fixture convention
        return side if side.exists() else None
    if not info.get("has_chat_replay"):
        return None
    opts = {"skip_download": True, "writesubtitles": True, "subtitleslangs": ["live_chat"], "outtmpl": str(vdir / "chat")}
    with youtube(opts) as ydl:
        ydl.download([info["webpage_url"]])
    return out if out.exists() else None


def fetch_section(info, vdir, start, end, settings):
    """Video for [start, end] (+padding). Returns (file, offset) where offset = source time at file t=0."""
    if info.get("local_path"):
        return Path(info["local_path"]), 0.0
    pad = float(settings.get("section_pad_s", 4))
    s, e = max(0.0, start - pad), end + pad
    sec_dir = vdir / "sections"
    sec_dir.mkdir(exist_ok=True)
    stem = f"sec_{int(s * 1000)}_{int(e * 1000)}"
    done = [p for p in sec_dir.glob(stem + ".*") if p.suffix in (".mp4", ".mkv", ".webm")]
    if done:
        return done[0], s
    downloader.use_newest()
    from yt_dlp.utils import download_range_func
    h = int(settings.get("video_max_height", 720))
    opts = {"noprogress": True,
            "format": f"bv*[height<={h}]+ba/b[height<={h}]/b", "merge_output_format": "mp4",
            "download_ranges": download_range_func(None, [(s, e)]), "force_keyframes_at_cuts": True,
            "outtmpl": str(sec_dir / (stem + ".%(ext)s"))}
    with youtube(opts) as ydl:
        ydl.download([info["webpage_url"]])
    done = [p for p in sec_dir.glob(stem + ".*") if p.suffix in (".mp4", ".mkv", ".webm")]
    if not done:
        raise RuntimeError(f"section download {s:.0f}-{e:.0f}s produced no file")
    return done[0], s
