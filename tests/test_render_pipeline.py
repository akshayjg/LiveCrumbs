"""Slower tests that run ffmpeg (about a minute in total). Skipped when ffmpeg is not installed."""
import json
import subprocess
from pathlib import Path

import pytest

from conftest import ffmpeg, make_transcript, needs_ffmpeg, probe_streams
from cf import asr, captions, edit, langs, picker, pipeline, render, source

pytestmark = needs_ffmpeg


def _brightness(video, t, cwd):
    """Mean brightness (0-255) of the frame at time t, by scaling it to one grey pixel."""
    out = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", f"{t}", "-i", str(video),
                          "-frames:v", "1", "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                         capture_output=True, check=True, cwd=cwd).stdout
    return out[0]


@pytest.mark.parametrize("code", [c for _, c in langs.choices()])
def test_captions_use_the_configured_font(code, tmp_path):
    """libass quietly falls back to Arial when it can't match the font family."""
    lang = langs.get(code)
    font = langs.font_file(lang)
    render.ensure_font(tmp_path, font)
    (tmp_path / "c.ass").write_text(captions.build_ass([(lang["native_name"], 0, 1)], 1, lang["caption_font"]["family"]),
                                    encoding="utf-8")
    log = subprocess.run(["ffmpeg", "-hide_banner", "-f", "lavfi", "-i", "color=s=108x192:d=0.1", "-vf",
                          "subtitles=c.ass:fontsdir=fonts", "-f", "null", "-"], cwd=tmp_path, capture_output=True,
                         text=True, encoding="utf-8", errors="replace").stderr
    picked = [line.split("->")[1] for line in log.splitlines() if "fontselect:" in line]
    assert picked and all(font.stem in p for p in picked), log


def test_cut_is_frame_accurate(tmp_path):
    """Source is black for 10 s then white. A clip from 7.3 s (not a keyframe) must turn white at 2.7 s."""
    src = tmp_path / "bw.mp4"
    ffmpeg("-f", "lavfi", "-i", "color=black:s=320x240:r=25:d=10", "-f", "lavfi", "-i", "color=white:s=320x240:r=25:d=10",
           "-filter_complex", "[0][1]concat=n=2:v=1:a=0", "-c:v", "libx264", "-preset", "ultrafast", "-g", "250",
           str(src))
    job = tmp_path / "job"
    job.mkdir()
    render.ensure_font(job, langs.font_file(langs.get("ml")))
    (job / "c.ass").write_text(captions.build_ass([], 5, "Noto Sans Malayalam"), encoding="utf-8")
    mp4, jpg = render.render_clip(src, 0.0, 7.3, 12.3, job, "c", layout="crop", threads=2)
    assert jpg.exists()
    info = probe_streams(mp4)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    assert (v["width"], v["height"]) == (1080, 1920)
    assert float(info["format"]["duration"]) == pytest.approx(5.0, abs=0.1)
    assert _brightness(mp4, 2.5, job) < 60
    assert _brightness(mp4, 2.9, job) > 180


@pytest.mark.parametrize("layout", ["crop", "blur"])
def test_a_10_bit_stream_gives_a_clip_every_phone_can_play(layout, tmp_path):
    src = tmp_path / "hdr.mkv"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=320x240:rate=25:duration=2", "-pix_fmt", "yuv420p10le", "-c:v", "libx264",
           "-preset", "ultrafast", str(src))
    render.ensure_font(tmp_path, langs.font_file(langs.get("ml")))
    (tmp_path / "c.ass").write_text(captions.build_ass([], 1, "Noto Sans Malayalam"), encoding="utf-8")
    mp4, _ = render.render_clip(src, 0.0, 0, 1, tmp_path, "c", layout=layout, threads=2)
    assert [s["pix_fmt"] for s in probe_streams(src)["streams"]] == ["yuv420p10le"]
    assert [s["pix_fmt"] for s in probe_streams(mp4)["streams"]] == ["yuv420p"]


def test_pipeline_end_to_end_with_cancel_and_resume(stream, settings, monkeypatch):
    lang = langs.get("ml")
    info = source.probe(str(stream), settings)
    vdir = pipeline.storage(settings) / "videos" / info["id"]
    vdir.mkdir(parents=True)
    tr = make_transcript(60)
    (asr.transcript_path(vdir, "ml", "test")).write_text(json.dumps(tr, ensure_ascii=False), encoding="utf-8")
    job = {"id": 1, "created": 0, "url": str(stream), "lang": "ml", "options": {}}

    monkeypatch.setattr(asr, "download_model", lambda *a: pytest.fail("the transcript is there, so no model is needed"))

    # 1) cancel right after the clips are picked
    seen = []
    def report(stage, frac, msg, **kw):
        seen.append(stage)
    with pytest.raises(InterruptedError):
        pipeline.run(job, settings, report, lambda: "pick" in seen)
    jdir = pipeline.storage(settings) / "jobs" / "0001_0"
    assert (jdir / "picks.json").exists() and not list(jdir.glob("clip_*.mp4"))
    assert not (vdir / "audio.16k.wav").exists()                # the transcript is there, so audio isn't needed

    # 2) resume: finishes and renders
    seen.clear()
    clips = pipeline.run(job, settings, report, lambda: False)
    assert seen[-1] == "done" and len(clips) == 2
    hype = json.loads(next(vdir.glob("hype.lag*.json")).read_text(encoding="utf-8"))
    assert hype["messages"] == 35 and hype["peaks"]
    assert any(c["start"] <= 35 <= c["end"] for c in clips), "a clip should cover the chat burst"
    assert max(c["hype"] for c in clips) >= 2
    a, b = clips
    assert a["end"] <= b["start"] + 1.0                         # no repeated content
    for c in clips:
        assert 15 * 0.75 <= c["end"] - c["start"] <= 25
        mp4 = jdir / f"{c['id']}.mp4"
        info2 = probe_streams(mp4)
        kinds = {s["codec_type"] for s in info2["streams"]}
        v = next(s for s in info2["streams"] if s["codec_type"] == "video")
        assert kinds == {"video", "audio"} and (v["width"], v["height"]) == (1080, 1920)
        assert float(info2["format"]["duration"]) == pytest.approx(c["end"] - c["start"], abs=0.15)
        ass = (jdir / f"{c['id']}.ass").read_text(encoding="utf-8")
        first_word = captions.clip_words(tr, c["start"], c["end"])[0][0]
        assert first_word in ass and "Style: Cap,Noto Sans Malayalam" in ass
    assert len(pipeline.job_clips(jdir)) == 2

    # 3) running again redoes nothing
    mtimes = {p.name: p.stat().st_mtime_ns for p in jdir.glob("clip_*.mp4")}
    pipeline.run(job, settings, report, lambda: False)
    assert {p.name: p.stat().st_mtime_ns for p in jdir.glob("clip_*.mp4")} == mtimes


def _job_with_transcript(stream, settings):
    vdir = pipeline.storage(settings) / "videos" / source.probe(str(stream), settings)["id"]
    vdir.mkdir(parents=True)
    asr.transcript_path(vdir, "ml", "test").write_text(json.dumps(make_transcript(60)), encoding="utf-8")
    return {"id": 1, "created": 0, "url": str(stream), "lang": "ml", "options": {}}, vdir


def test_audio_is_converted_completely(stream, settings, tmp_path):
    wav = source.download_audio(source.probe(str(stream), settings), tmp_path)
    assert source.ffprobe_duration(wav) == pytest.approx(60, abs=0.2)
    assert [p.name for p in tmp_path.glob("*.wav")] == ["audio.16k.wav"]


def test_cancel_is_noticed_during_audio_download(stream, settings, monkeypatch):
    ticks = []

    def fake_download(info, vdir, threads, hook):
        for k in range(3):
            ticks.append(k)
            hook({"status": "downloading", "downloaded_bytes": k})      # total size unknown, as with some streams
    monkeypatch.setattr(source, "download_audio", fake_download)
    job = {"id": 1, "created": 0, "url": str(stream), "lang": "ml", "options": {}}
    with pytest.raises(InterruptedError):
        pipeline.run(job, settings, lambda *a, **k: None, lambda: bool(ticks))
    assert ticks == [0]


def test_edited_captions_are_rendered_and_the_original_is_kept(stream, settings):
    job, vdir = _job_with_transcript(stream, settings)
    clips = pipeline.run(job, settings, lambda *a, **k: None, lambda: False)
    jdir = pipeline.storage(settings) / "jobs" / "0001_0"
    job.update(job_dir=str(jdir), video_dir=str(vdir))
    original = (jdir / "clip_01.mp4").read_bytes()
    rows, _ = captions.read_ass((jdir / "clip_01.ass").read_text(encoding="utf-8"))
    rows[0][2] = "ശരിയായ വാക്ക്"

    edit.save(job, "clip_01", rows, "New title", settings)
    first = pipeline.job_clips(jdir)[0]
    edit.save(job, "clip_01", [[0, 2, "second edit"]], "", settings)
    now = pipeline.job_clips(jdir)[0]

    assert "ശരിയായ വാക്ക്" not in (jdir / "clip_01.ass").read_text(encoding="utf-8")
    assert (jdir / "clip_01.mp4").read_bytes() == original
    assert first["file"] != now["file"]                         # a new name, so the browser can't show the old video
    assert not Path(first["file"]).exists()                     # only the original and the latest edit are kept
    assert captions.read_ass(Path(now["ass"]).read_text(encoding="utf-8")) == ([[0.0, 2.0, "second edit"]], "")
    assert Path(now["thumb"]).exists()
    length = clips[0]["end"] - clips[0]["start"]
    assert float(probe_streams(now["file"])["format"]["duration"]) == pytest.approx(length, abs=0.15)
    assert pipeline.job_clips(jdir)[1]["file"].endswith("clip_02.mp4")      # the other clip is untouched


def test_damaged_files_are_made_again(stream, settings, monkeypatch):
    job, vdir = _job_with_transcript(stream, settings)
    jdir = pipeline.storage(settings) / "jobs" / "0001_0"
    rendered = []

    def fake_render(src, offset, start, end, job_dir, clip_id, *a):
        rendered.append(clip_id)
        (job_dir / f"{clip_id}.mp4").write_bytes(b"video")
    monkeypatch.setattr(render, "render_clip", fake_render)
    first = pipeline.run(job, settings, lambda *a, **k: None, lambda: False)
    for f in (jdir / "picks.json", vdir / "info.json", *vdir.glob("hype.lag*.json")):
        f.write_bytes(b"\0" * 300)
    (jdir / "clip_01.mp4").write_bytes(b"old video")
    assert pipeline.run(job, settings, lambda *a, **k: None, lambda: False) == first
    assert rendered == ["clip_01", "clip_02"] * 2               # old clips may not match the new picks
    assert (jdir / "old_clip_01.mp4").read_bytes() == b"old video"      # but nobody's video is thrown away
    assert len(pipeline.job_clips(jdir)) == 2

    (vdir / "info.json").write_bytes(b"\0" * 300)               # caption editing needs this one too
    edit.save({**job, "job_dir": str(jdir), "video_dir": str(vdir)}, "clip_01", [[0, 2, "hi"]], "", settings)
    assert rendered[-1] == "clip_01_edit1"


def test_damaged_transcript_fetches_the_audio_again(stream, settings, monkeypatch):
    job, vdir = _job_with_transcript(stream, settings)
    app, settings = langs.get("ml")["app"], {**settings, "asr_model_override": ""}
    asr.transcript_path(vdir, "ml", app["asr_model"]).write_bytes(b"\0" * 300)
    monkeypatch.setattr(render, "render_clip", lambda *a, **k: None)
    got = []
    monkeypatch.setattr(asr, "download_model", lambda model, folder, report, revision: (got.append((model, revision)), report(.5, "2 of 4 MB")))
    monkeypatch.setattr(asr, "transcribe", lambda wav, *a: make_transcript(60) if wav.exists() else pytest.fail("no audio"))
    seen = []
    assert len(pipeline.run(job, settings, lambda *a, **k: seen.append(a), lambda: False)) == 2
    assert ("model", .5, "2 of 4 MB") in seen                   # the model download is a step of its own on the page
    assert got == [(app["asr_model"], app["asr_revision"])]


def test_cancel_is_noticed_during_the_model_download(stream, settings, monkeypatch):
    job, vdir = _job_with_transcript(stream, settings)
    asr.transcript_path(vdir, "ml", "test").unlink()
    asked = []

    def slow_download(model, folder, report, revision):
        asked.append(model)
        report(.5, "2 of 4 MB")
        pytest.fail("cancel was ignored")
    monkeypatch.setattr(asr, "download_model", slow_download)
    with pytest.raises(InterruptedError):
        pipeline.run(job, settings, lambda *a, **k: None, lambda: bool(asked))


def test_retry_picks_again_after_no_moments(stream, settings, monkeypatch):
    job, _ = _job_with_transcript(stream, settings)
    monkeypatch.setattr(render, "render_clip", lambda *a, **k: None)
    with monkeypatch.context() as m:
        m.setattr(picker, "pick", lambda *a, **k: [])
        with pytest.raises(RuntimeError, match="no usable moments"):
            pipeline.run(job, settings, lambda *a, **k: None, lambda: False)
    assert len(pipeline.run(job, settings, lambda *a, **k: None, lambda: False)) == 2


def test_chat_failure_does_not_stop_the_job(stream, settings, monkeypatch):
    job, vdir = _job_with_transcript(stream, settings)
    monkeypatch.setattr(render, "render_clip", lambda *a, **k: None)
    msgs = []

    def report(stage, frac, msg, **kw):
        msgs.append(msg)

    def broken(*a):
        raise RuntimeError("chat unavailable")
    with monkeypatch.context() as m:
        m.setattr(source, "download_chat", broken)
        assert len(pipeline.run(job, settings, report, lambda: False)) == 2
    assert "without chat" in msgs[-1]                           # the user is told
    pipeline.run({**job, "id": 2}, settings, report, lambda: False)
    hype = json.loads(next(vdir.glob("hype.lag*.json")).read_text(encoding="utf-8"))
    assert hype["messages"] == 35                               # the next job fetched the chat after all
