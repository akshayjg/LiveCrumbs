"""ffmpeg render: 9:16 frame + burned-in ASS captions. ffmpeg runs with cwd = the job folder and relative
names for the .ass file and fonts dir, so Windows paths (spaces, drive colons) never enter the filtergraph."""
import shutil
import subprocess
from pathlib import Path

W, H = 1080, 1920


def video_filter(layout, ass_name):
    sub = f"subtitles={ass_name}:fontsdir=fonts"
    if layout == "crop":
        return f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,{sub}[v]"
    # blurred at a quarter of the size, then enlarged: looks the same and is much faster
    return (f"[0:v]split[a][b];[a]scale={W // 4}:{H // 4}:force_original_aspect_ratio=increase,crop={W // 4}:{H // 4},"
            f"boxblur=5:2,scale={W}:{H}[bg];[b]scale={W}:-2[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,{sub}[v]")


def ensure_font(job_dir, font_path):
    fonts = job_dir / "fonts"
    fonts.mkdir(exist_ok=True)
    dst = fonts / Path(font_path).name
    if not dst.exists():
        shutil.copy2(font_path, dst)


def render_clip(src, src_offset, start, end, job_dir, clip_id, layout="blur", threads=4):
    """Writes <clip_id>.mp4 and <clip_id>.jpg in job_dir (expects <clip_id>.ass + fonts/ there)."""
    out, thumb = f"{clip_id}.mp4", f"{clip_id}.jpg"
    tmp = f"{clip_id}.tmp.mp4"
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
           "-ss", f"{max(0.0, start - src_offset):.3f}", "-i", str(Path(src).resolve()), "-t", f"{end - start:.3f}",
           "-filter_complex", video_filter(layout, f"{clip_id}.ass"), "-map", "[v]", "-map", "0:a?",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-threads", str(threads),
           "-pix_fmt", "yuv420p",               # a 10-bit (HDR) stream would give a clip that many phones can't play
           "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", tmp]
    r = subprocess.run(cmd, cwd=job_dir, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg failed for {clip_id}: {r.stderr.strip()[-600:]}")
    (job_dir / tmp).replace(job_dir / out)
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{min(1.0, (end - start) / 2):.2f}",
                    "-i", out, "-frames:v", "1", "-vf", "scale=360:-2", thumb], cwd=job_dir, check=True)
    return job_dir / out, job_dir / thumb
