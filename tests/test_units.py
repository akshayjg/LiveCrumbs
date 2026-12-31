"""Fast tests: no ffmpeg, no network, no models."""
import json
import re
import subprocess
import sys
import unicodedata
import wave
import zlib
from pathlib import Path

import numpy as np
import pytest

from conftest import chat_line, make_transcript
from cf import asr, captions, chat, edit, langs, picker, source


DAMAGED = b"\0" * 300      # what a power cut can leave of a file that was just written


# --- source: the "finished live streams only" gate ------------------------------------------------------
@pytest.mark.parametrize("status,ok", [("was_live", True), ("local", True), ("is_live", False),
                                       ("is_upcoming", False), ("post_live", False), ("not_live", False),
                                       (None, False)])
def test_gate(status, ok):
    msg = source.gate_check({"live_status": status})
    assert (msg is None) == ok
    if not ok:
        assert msg  # every rejection explains itself


def test_local_files_off_by_default(tmp_path):
    f = tmp_path / "v.mp4"
    f.write_bytes(b"x")
    with pytest.raises(source.GateError):
        source.probe(str(f), {"allow_local_files": False})


def test_is_local():
    assert not source.is_local("https://www.youtube.com/watch?v=abc")
    assert source.is_local(r"D:\videos\a.mp4")


@pytest.mark.parametrize("link", ["youtu.be/abc", "www.youtube.com/watch?v=abc", "https://youtu.be/abc"])
def test_youtube_link_works_without_https(link, monkeypatch):
    import yt_dlp
    opened = []

    class FakeYDL:
        def __init__(self, opts): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass

        def extract_info(self, url, download):
            opened.append(url)
            return {"id": "abc", "live_status": "was_live"}
    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    assert source.probe(link, {})["id"] == "abc"
    assert opened == ["https://" + link.removeprefix("https://")]


def test_cancel_stops_the_audio_download(tmp_path):
    """Uses the real yt-dlp on a small local web server: it must pass the cancel through, not wrap or retry it."""
    import http.server
    import threading

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "audio/mpeg")
            self.send_header("Content-Length", "3000000")
            self.end_headers()
            if self.command == "GET":
                try:
                    self.wfile.write(b"x" * 3000000)
                except OSError:
                    pass                                        # the client hung up: that is the point
        do_HEAD = do_GET

        def log_message(self, *a): pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    ticks = []

    def hook(d):
        ticks.append(d)
        raise InterruptedError("cancelled")
    try:
        with pytest.raises(InterruptedError):
            source.download_audio({"webpage_url": f"http://127.0.0.1:{srv.server_port}/a.mp3"}, tmp_path, hook=hook)
    finally:
        srv.shutdown()
        srv.server_close()
    assert len(ticks) == 1


def test_interrupted_audio_conversion_is_not_reused(tmp_path, monkeypatch):
    def dies_halfway(cmd, **kw):
        with open(cmd[-1], "wb") as f:
            f.write(b"half a file")
        raise subprocess.CalledProcessError(1, cmd)
    monkeypatch.setattr(source.subprocess, "run", dies_halfway)
    with pytest.raises(subprocess.CalledProcessError):
        source.download_audio({"local_path": "in.mp4"}, tmp_path)
    assert not (tmp_path / "audio.16k.wav").exists()            # a retry must convert again


@pytest.mark.parametrize("youtube_says, user_reads", [
    ("Sign in to confirm you\u2019re not a bot. Use --cookies-from-browser or --cookies for the authentication.", "blocking this connection"),
    ("Sign in to confirm your age. This video may be inappropriate for some users. Use --cookies", "asks for a login"),
    ("Private video. Sign in if you've been granted access to this video. Use --cookies", "is private"),
    ("Join this channel to get access to members-only content like this video", "channel's members"),
    ("Unable to download API page: Failed to resolve 'www.youtube.com' ([Errno 11001] getaddrinfo failed)", "internet connection"),
    ("This video is unavailable", "This video is unavailable"),
    ("Something new; please report this issue on  https://github.com/yt-dlp/yt-dlp/issues?q= , filling out", "Something new"),
])
def test_youtube_errors_are_plain(youtube_says, user_reads, monkeypatch):
    import yt_dlp

    class FakeYDL:
        def __init__(self, opts): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def extract_info(self, url, download): self.download([url])
        def download(self, urls): raise yt_dlp.utils.DownloadError("ERROR: [youtube] a-b_c1: " + youtube_says)
    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    with pytest.raises(source.GateError) as e:
        source.probe("https://youtu.be/a-b_c1", {})
    said = str(e.value)
    assert user_reads in said and not any(x in said for x in ("--cookies", "ERROR", "a-b_c1", "github", "Errno")), said


def test_download_errors_have_no_colour_codes(tmp_path, monkeypatch):
    """The real yt-dlp, made to believe it writes to a colour console, against a port where nothing listens."""
    import socket
    import yt_dlp                                               # noqa: F401 (loads the module patched below)
    monkeypatch.setattr(sys.modules["yt_dlp.YoutubeDL"], "supports_terminal_sequences", lambda stream: True)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        link = {"webpage_url": f"http://127.0.0.1:{s.getsockname()[1]}/a.mp3"}
        for download in (lambda: source.download_audio(link, tmp_path), lambda: source.fetch_section(link, tmp_path, 0, 5, {}),
                         lambda: source.probe(link["webpage_url"], {})):
            with pytest.raises(Exception) as e:
                download()
            assert "\x1b" not in str(e.value) and "internet connection" in str(e.value)


# --- chat: replay parsing and hype curve ----------------------------------------------------------------
def test_chat_parse_and_hype(tmp_path):
    lines = [chat_line(t * 1000, "hi") for t in range(0, 300, 5)]
    lines += [chat_line(150000 + k * 200, "😂 lol") for k in range(30)]
    lines.append("not json")                                    # junk lines are skipped
    f = tmp_path / "c.live_chat.json"
    f.write_text("\n".join(lines), encoding="utf-8")
    msgs = chat.parse(f)
    assert len(msgs) == 60 + 30
    h = chat.hype(msgs, 300, lag_s=8, hype_words=["lol"])
    assert h["peaks"], "the burst should be a peak"
    top = h["peaks"][0]["t"]
    assert 140 <= top <= 150                                    # 150 s burst minus 8 s reaction lag
    assert chat.score_at(h, 140, 160) >= 2
    assert chat.score_at(h, 0, 60) < 2
    assert chat.score_at({}, 0, 10) == 0.0


def test_hype_words_match_whole_words():
    def weight(text, word):
        return chat.hype([(20.0, text)], 60, 8, hype_words=[word])["scores"][1]
    assert weight("what is new now", "w") == 1.0                # no bonus for a letter inside other words
    assert weight("huge W", "w") == weight("WWWW", "w") == 1.5
    assert weight("wowww!", "wow") == weight("clip it now", "clip it") == 1.5
    assert weight("so good😂😂", "😂") == weight("yes!!!!", "!!!") == 1.5


def test_chat_emoji_runs(tmp_path):
    obj = {"replayChatItemAction": {"videoOffsetTimeMsec": "1000", "actions": [{"addChatItemAction": {"item": {
        "liveChatTextMessageRenderer": {"message": {"runs": [
            {"text": "wow "}, {"emoji": {"emojiId": "😂"}},
            {"emoji": {"emojiId": "UCxyz/very-long-custom-id", "shortcuts": [":yt:"]}}]}}}}}]}}
    f = tmp_path / "c.json"
    f.write_text(json.dumps(obj), encoding="utf-8")
    assert chat.parse(f) == [(1.0, "wow 😂:yt:")]


# --- picker: validation of whatever the LLM / heuristic returns ------------------------------------------
TR = make_transcript(300, seg_s=5)


def test_snap_rules():
    raw = {"clips": [
        {"start": 11, "end": 39, "title": "a", "reason": "r", "score": 90},     # snaps to 10-40
        {"start": 20, "end": 50, "title": "overlap", "reason": "r", "score": 80},  # overlaps the first: dropped
        {"start": 100, "end": 300, "title": "too long", "reason": "r", "score": 70},  # trimmed to <= max
        {"start": 290, "end": 300, "title": "too short at end", "reason": "r", "score": 60},
        {"start": "bad", "end": 5},                                              # malformed: skipped
    ]}
    out = picker.snap(raw, TR, n=10, min_s=20, max_s=60)
    assert [c["title"] for c in out] == ["a", "too long"]
    assert (out[0]["start"], out[0]["end"]) == (10.0, 40.0)
    assert out[1]["end"] - out[1]["start"] <= 60
    assert [c["id"] for c in out] == ["clip_01", "clip_02"]


def test_snap_respects_count_and_sorts():
    raw = {"clips": [{"start": s, "end": s + 30, "title": str(s), "reason": "", "score": 1} for s in (200, 0, 100)]}
    out = picker.snap(raw, TR, n=2, min_s=20, max_s=60)
    assert [c["title"] for c in out] == ["0", "200"]           # first two by LLM rank, then sorted by time


def test_snap_pads_edges_into_silence_only():
    def seg(s, e):
        return {"start": s, "end": e, "text": "x", "words": []}
    tr = {"duration": 100, "segments": [seg(0, 9.9), seg(10, 40), seg(45, 70), seg(70, 100)]}

    def cut(s, e, max_s=60):
        c = picker.snap({"clips": [{"start": s, "end": e}]}, tr, 1, 20, max_s)[0]
        return c["start"], c["end"]
    assert cut(10, 40) == (9.9, 40.25)                          # stops at the previous speech; 0.25 s after
    assert cut(45, 70) == (44.75, 70)                           # speech follows at once: no room after
    assert cut(70, 100) == (70, 100)                            # never past the end of the stream
    assert cut(10, 40, max_s=30) == (10, 40)                    # never longer than the maximum


def test_offline_picker_prefers_hype():
    h = {"bin_s": 10, "scores": [1.0] * 31, "peaks": []}
    h["scores"][20] = 6.0                                       # 200-210 s
    clips = picker.pick(TR, h, langs.get("ml"), {"llm": "offline", "clip_min_s": 20, "clip_max_s": 40}, None, n=1)
    assert len(clips) == 1 and clips[0]["picker"] == "offline"
    assert clips[0]["start"] <= 200 <= clips[0]["end"]


def test_build_prompt_has_marks_and_peaks():
    p = picker.build_prompt(TR, {"peaks": [{"t": 200, "score": 4.0}]}, langs.get("ml"), 3, 20, 60, "skip intro")
    assert "[0-5]" in p and "3:20 (x4.0)" in p and "skip intro" in p and "`title`" in p


class _Resp:
    def __init__(self, text):
        self.text = text


def _fake_client(replies, calls):
    class Models:
        def generate_content(self, model, contents, config):
            calls.append(model)
            r = replies.pop(0)
            if isinstance(r, Exception):
                raise r
            return _Resp(r)

    class Client:
        def __init__(self, **options):
            self.models = Models()
    return Client


def test_gemini_retries_then_caches(monkeypatch, tmp_path):
    from google import genai
    from google.genai import errors
    calls, sleeps = [], []
    good = json.dumps({"clips": [{"start": 0, "end": 30, "title": "t", "reason": "r", "score": 50}]})
    replies = [errors.APIError(429, {"error": {"message": "slow down"}}), _Resp(None).text, good]
    monkeypatch.setattr(genai, "Client", _fake_client(replies, calls))
    monkeypatch.setattr(picker.time, "sleep", sleeps.append)
    monkeypatch.setenv("GOOGLE_API_KEY", "test-not-a-key")
    data = picker._gemini("prompt", "m", tmp_path)
    assert data["clips"][0]["title"] == "t"
    assert len(calls) == 3 and sleeps == [10]                   # one back-off, the empty reply retried at once
    assert picker._gemini("prompt", "m", tmp_path) == data      # second call: from cache
    assert len(calls) == 3


@pytest.mark.parametrize("code, says", [(429, "free limit"), (403, "key"), (404, "model"), (503, "later")])
def test_gemini_errors_are_plain(code, says, monkeypatch, tmp_path):
    from google import genai
    from google.genai import errors
    error = errors.APIError(code, {"error": {"code": code, "status": "RESOURCE_EXHAUSTED", "message": "quota metric x"}})
    monkeypatch.setattr(genai, "Client", _fake_client([error] * 4, []))
    monkeypatch.setattr(picker.time, "sleep", lambda s: None)
    monkeypatch.setenv("GOOGLE_API_KEY", "test-not-a-key")
    with pytest.raises(RuntimeError) as e:
        picker._gemini("prompt", "m", tmp_path)
    said = str(e.value)
    assert says in said and "This computer only" in said and "quota metric" not in said and "{" not in said


def test_damaged_gemini_cache_is_asked_again(monkeypatch, tmp_path):
    from google import genai
    good = json.dumps({"clips": [{"start": 0, "end": 30, "title": "t", "reason": "r", "score": 50}]})
    monkeypatch.setattr(genai, "Client", _fake_client([good, good], []))
    monkeypatch.setenv("GOOGLE_API_KEY", "test-not-a-key")
    data = picker._gemini("prompt", "m", tmp_path)
    next(tmp_path.glob("llm_*.json")).write_bytes(DAMAGED)
    assert picker._gemini("prompt", "m", tmp_path) == data


def test_gemini_gives_up_on_garbage(monkeypatch, tmp_path):
    from google import genai
    calls = []
    monkeypatch.setattr(genai, "Client", _fake_client(["[]", "", "not json", "[1]"], calls))
    monkeypatch.setenv("GOOGLE_API_KEY", "test-not-a-key")
    with pytest.raises((RuntimeError, ValueError)):
        picker._gemini("prompt2", "m", tmp_path)
    assert not list(tmp_path.glob("llm_*.json"))                # failures are not cached


def test_gemini_reply_without_usable_clips_is_asked_again(monkeypatch, tmp_path):
    from google import genai
    calls = []
    good = json.dumps({"clips": [{"start": 0, "end": 30, "title": "t", "reason": "r", "score": 50}]})
    monkeypatch.setattr(genai, "Client", _fake_client(['{"clips": []}', good], calls))
    monkeypatch.setenv("GOOGLE_API_KEY", "test-not-a-key")
    s = {"llm": "gemini", "gemini_model": "m"}
    assert picker.pick(TR, {}, langs.get("ml"), s, tmp_path) == []
    assert [c["title"] for c in picker.pick(TR, {}, langs.get("ml"), s, tmp_path)] == ["t"]


@pytest.mark.parametrize("mode, retired, picker_used", [
    ("auto", 1, "gemini:" + picker.SPARE_MODELS[0]), ("gemini", 2, "gemini:" + picker.SPARE_MODELS[1]), ("auto", 3, "offline"), ("gemini", 3, None)])
def test_a_retired_gemini_model_does_not_stop_the_job(mode, retired, picker_used, monkeypatch, tmp_path):
    from google import genai
    from google.genai import errors
    gone = errors.APIError(404, {"error": {"message": "not found"}})
    good = json.dumps({"clips": [{"start": 0, "end": 30, "title": "t", "reason": "r", "score": 50}]})
    monkeypatch.setattr(genai, "Client", _fake_client([gone] * retired + [good], []))
    monkeypatch.setenv("GOOGLE_API_KEY", "test-not-a-key")
    s = {"llm": mode, "gemini_model": "gemini-3.8-flash"}
    if picker_used:
        assert {c["picker"] for c in picker.pick(TR, {}, langs.get("ml"), s, tmp_path)} == {picker_used}
    else:
        with pytest.raises(RuntimeError, match="error 404"):
            picker.pick(TR, {}, langs.get("ml"), s, tmp_path)


def test_gemini_mode_without_key(monkeypatch, tmp_path):
    from cf import settings
    monkeypatch.setattr(settings, "SETTINGS_FILE", tmp_path / "settings.json")      # not the key saved on this PC
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="no key"):
        picker.pick(TR, {}, langs.get("ml"), {"llm": "gemini", "gemini_model": "m"}, None)


def test_gemini_that_never_answers_gives_up(monkeypatch, tmp_path):
    """The real client against a server that accepts the connection and stays silent."""
    import socket
    with socket.create_server(("127.0.0.1", 0)) as silent:
        monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", f"http://127.0.0.1:{silent.getsockname()[1]}")
        monkeypatch.setenv("GOOGLE_API_KEY", "test-not-a-key")
        monkeypatch.setattr(picker, "GEMINI_TIMEOUT_MS", 300)
        with pytest.raises(RuntimeError, match="didn't answer"):
            picker._gemini("prompt3", "m", tmp_path)


# --- captions ---------------------------------------------------------------------------------------------
def test_ass_time_and_escape():
    assert captions.ass_time(3725.456) == "1:02:05.46"
    assert captions.ass_time(-1) == "0:00:00.00"
    assert captions.esc("a{\\b}c\nd") == "a(⧵b)c d"             # no ASS override injection from transcripts


def test_group_lines_limits():
    words = [(f"w{i:02d}", i * 0.3, i * 0.3 + 0.25) for i in range(20)]
    lines = captions.group_lines(words, max_chars=12)
    assert all(len(" ".join(w[0] for w in ln)) <= 12 for ln in lines)
    assert sum(len(ln) for ln in lines) == 20
    gap = captions.group_lines([("a", 0, 0.2), ("b", 2.0, 2.2)])
    assert len(gap) == 2                                        # a pause starts a new line


def test_clip_words_relative_and_fallback():
    w = captions.clip_words(TR, 10, 20)
    assert w[0][1] == 0.0 and all(0 <= s < e <= 10 for _, s, e in w)
    no_words = {"segments": [{"start": 0, "end": 4, "text": "ab cd", "words": []}]}
    fw = captions.clip_words(no_words, 0, 4)
    assert [x[0] for x in fw] == ["ab", "cd"] and fw[-1][2] == pytest.approx(4)


def test_build_ass():
    ass = captions.build_ass(captions.clip_words(TR, 0, 10), 10, "Noto Sans Malayalam", title="ഹലോ {x}")
    assert "PlayResX: 1080" in ass and "PlayResY: 1920" in ass
    assert "Style: Cap,Noto Sans Malayalam,76" in ass
    assert "Title,,0,0,0,,ഹലോ (x)" in ass
    assert ass.count("Dialogue: 0,") >= 2


def test_captions_can_be_read_back_and_replaced():
    ass = captions.build_ass(captions.clip_words(TR, 0, 10), 10, "Noto Sans Malayalam", size=60, title="ഹലോ, all")
    rows, title = captions.read_ass(ass)
    assert title == "ഹലോ, all" and rows[0][0] == 0.0 and rows[0][2].startswith("ഇന്ന്")
    assert captions.replace_lines(ass, rows, 10, title) == ass  # nothing edited: nothing changes
    new = captions.replace_lines(ass, [[1.5, 3, "one, two {x}"]], 10, "")
    assert captions.read_ass(new) == ([[1.5, 3.0, "one, two (x)"]], "")
    assert "Style: Cap,Noto Sans Malayalam,60" in new           # the look is kept


def test_edited_rows_are_cleaned():
    rows = [["4", 6, " b\r\n b "], [0, 5, "a"], [None, None, ""], [7, 99, "c"], [8, 9, None]]
    # sorted, blank lines dropped, one caption at a time, nothing past the end of the clip
    assert edit.clean_rows(rows, 10) == [[0, 4, "a"], [4, 6, "b b"], [7, 10, "c"]]


@pytest.mark.parametrize("row", [["x", 2, "a"], [None, 2, "a"], [3, 2, "a"], [-1, 2, "a"], [float("nan"), 2, "a"], [11, 12, "a"]])
def test_bad_times_name_the_line(row):
    with pytest.raises(ValueError, match="Line 2"):
        edit.clean_rows([[0, 1, "ok"], row], 10)


def test_deleted_column_is_explained():                        # the table's own menu offers this
    with pytest.raises(ValueError, match="start, end and text"):
        edit.clean_rows([[0, 1]], 10)


def test_two_lines_cannot_start_together():
    with pytest.raises(ValueError, match="same time"):
        edit.clean_rows([[1, 2, "a"], [1, 3, "b"]], 10)


# --- langs ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("code", ["ml", "hi", "ta", "en", "te", "kn", "bn", "mr", "gu"])
def test_language_config(code):
    lang = langs.get(code)
    assert lang["app"]["asr_model"] and lang["whisper_code"]
    assert langs.font_file(lang).exists()
    assert any(c == code for _, c in langs.choices())
    assert re.fullmatch("[0-9a-f]{40}", lang["app"]["asr_revision"])     # one exact version; a name like "main" can move


def test_one_speech_model_has_one_version():                    # two languages with different ones would download it twice
    apps = [lang["app"] for lang in langs.load_all()["languages"].values()]
    assert len({(a["asr_model"], a["asr_revision"]) for a in apps}) == len({a["asr_model"] for a in apps})


@pytest.mark.parametrize("own_choice, pinned", [("", True), ("small", True), ("tiny", False), ("me/my-model", False)])
def test_only_the_models_we_chose_are_pinned(own_choice, pinned):
    ta = langs.get("ta")
    assert asr.revision_for(ta, {"asr_model_override": own_choice}) == (ta["app"]["asr_revision"] if pinned else None)


def test_playlist_link_is_refused_without_opening_its_videos(monkeypatch):
    import yt_dlp

    class FakeYDL:
        def __init__(self, opts):
            assert opts["extract_flat"] == "in_playlist" and opts["playlist_items"] == "1"

        def __enter__(self): return self
        def __exit__(self, *a): pass
        def extract_info(self, url, download): return {"_type": "playlist", "id": "p"}
    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    with pytest.raises(source.GateError, match="single stream"):
        source.probe("https://www.youtube.com/@x/streams", {})


def test_unknown_language():
    with pytest.raises(ValueError):
        langs.get("xx")


def test_normalize_nfc():
    decomposed = unicodedata.normalize("NFD", "കൊ")             # o-sign written as two parts
    assert langs.normalize(decomposed, langs.get("ml")) == unicodedata.normalize("NFC", "കൊ")


# --- asr helpers (the model itself is not loaded here) ----------------------------------------------------
def test_quiet_cut_finds_the_pause(tmp_path):
    rng = np.random.default_rng(0)
    a = (rng.standard_normal(asr.SR * 20) * 8000).astype(np.int16)
    a[int(6.0 * asr.SR):int(6.6 * asr.SR)] = 0                 # the only quiet spot before t=10
    wav = tmp_path / "a.wav"
    with wave.open(str(wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(asr.SR)
        wf.writeframes(a.tobytes())
    with wave.open(str(wav), "rb") as wf:
        cut = asr._quiet_cut(wf, 10.0, 20.0)
        assert 6.0 <= cut <= 6.6
        assert asr._quiet_cut(wf, 25.0, 20.0) == 20.0           # past the end: cut at the end


def test_transcript_path_and_fmt(tmp_path):
    p = asr.transcript_path(tmp_path, "ml", "smcproject/vegam-whisper-medium-ml-int8")
    assert p.name == "transcript.ml.smcproject_vegam-whisper-medium-ml-int8.json"
    assert asr.fmt(75) == "1:15" and asr.fmt(3725) == "1:02:05" and asr.fmt(None) == "0:00"


def test_transcribe_returns_existing_without_loading_model(tmp_path):
    p = tmp_path / "t.json"
    p.write_text(json.dumps(TR), encoding="utf-8")
    assert asr.transcribe(tmp_path / "missing.wav", langs.get("ml"), {}, p) == TR


# --- speech model download (the real huggingface_hub, against a small local copy of the site) ---------------
MB = 1024 * 1024
PINNED, GONE = "b" * 40, "c" * 40


def _hugging_face_is_at(address, monkeypatch):
    from huggingface_hub import constants
    monkeypatch.setattr(constants, "ENDPOINT", address)
    monkeypatch.setattr(constants, "HUGGINGFACE_CO_URL_TEMPLATE", address + "/{repo_id}/resolve/{revision}/{filename}")


@pytest.fixture()
def model_site(monkeypatch):
    """Serves one model, "o/m", whose model.bin is 4 MB and arrives 1 MB at a time.
    Its newest version is aaa..., every other version is there too, except GONE. Any other model has only a tokenizer."""
    import http.server
    import threading
    import time
    import types
    files = {"config.json": b"{}", "tokenizer.json": b"{}", "vocabulary.txt": b"a" * 9000, "model.bin": b"x" * (4 * MB), "notes.md": b"n"}
    site = types.SimpleNamespace(got=[], paths=[], files=files, cut_off=threading.Event())

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            name = self.path.split("?")[0].rsplit("/", 1)[-1]
            listing = self.path.startswith("/api/")
            site.paths.append(self.path)
            commit = (re.findall("[0-9a-f]{40}", self.path) or ["a" * 40])[0]
            if commit == GONE:
                self.send_response(404)
                self.send_header("X-Error-Code", "RevisionNotFound")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if "/tree/" in self.path:
                body = json.dumps([{"type": "file", "path": n, "size": len(b), "oid": f"{i:040x}"} for i, (n, b) in enumerate(files.items())]).encode()
            elif listing:
                body = json.dumps({"id": "o/m", "sha": commit, "siblings": [{"rfilename": n} for n in files]}).encode()
            else:
                body = files[name] if "/o/m/" in self.path else b"the shared one"
            if name == "model.bin":
                time.sleep(.7)                  # the biggest file is often the last to start
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Type", "application/json" if listing else "application/octet-stream")
            self.send_header("X-Repo-Commit", commit)
            self.send_header("ETag", f'"{list(files).index(name) if name in files else 99:040x}"')
            self.end_headers()
            if self.command == "HEAD":
                return
            site.got.append(name)
            try:
                for at in range(0, len(body), MB):
                    if at:
                        time.sleep(.6)
                    self.wfile.write(body[at:at + MB])
            except OSError:
                site.cut_off.set()              # the client hung up
        do_HEAD = do_GET

        def log_message(self, *a): pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    _hugging_face_is_at(f"http://127.0.0.1:{srv.server_port}", monkeypatch)
    yield site
    srv.shutdown()
    srv.server_close()


def test_speech_model_download_shows_its_progress(model_site, tmp_path, monkeypatch):
    from faster_whisper.utils import download_model
    seen = []
    asr.download_model("o/m", tmp_path, lambda part, text: seen.append((part, text)))
    parts = [p for p, text in seen]
    assert len(set(parts)) >= 3 and parts == sorted(parts) and parts[-1] <= 1, seen     # the bar never goes back
    assert {text.split(" of ")[1] for p, text in seen if text} == {"4 MB. This is needed only once."}
    folder = download_model("o/m", cache_dir=str(tmp_path), local_files_only=True)      # the speech library finds it there
    assert sorted(p.name for p in Path(folder).iterdir()) == ["config.json", "model.bin", "tokenizer.json", "vocabulary.txt"]
    model_site.got.clear()
    asr.download_model("o/m", tmp_path, lambda *a: None)
    assert "model.bin" not in model_site.got                    # only once
    _hugging_face_is_at("http://127.0.0.1:9", monkeypatch)
    asr.download_model("o/m", tmp_path, lambda *a: None)        # and then it works when Hugging Face is down


def test_cancel_stops_the_speech_model_download(model_site, tmp_path):
    import time
    pressed = []

    def cancel_once_it_runs(part, text):
        if part:
            pressed.append(time.time())
            raise InterruptedError("cancelled")
    with pytest.raises(InterruptedError):
        asr.download_model("o/m", tmp_path, cancel_once_it_runs)
    assert time.time() - pressed[0] < .3                        # at once, not at the end of the download
    assert model_site.cut_off.wait(5)                           # and it doesn't carry on in the background
    for _ in range(100):
        if not list(tmp_path.rglob("*.incomplete")):
            break
        time.sleep(.05)
    assert not list(tmp_path.rglob("*.incomplete")) and not list(tmp_path.rglob("model.bin"))


def test_speech_model_download_without_internet_is_explained(tmp_path, monkeypatch):
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))                                # nothing listens here
        _hugging_face_is_at(f"http://127.0.0.1:{s.getsockname()[1]}", monkeypatch)
        with pytest.raises(RuntimeError, match="speech model couldn't be downloaded.*internet connection"):
            asr.download_model("o/m", tmp_path, lambda *a: None)


def test_pinned_speech_model_ignores_a_newer_version(model_site, tmp_path, monkeypatch):
    from faster_whisper.utils import download_model
    asr.download_model("o/m", tmp_path, lambda *a: None, PINNED)
    assert [p for p in model_site.paths if "model.bin" in p] and all(PINNED in p for p in model_site.paths), model_site.paths
    _hugging_face_is_at("http://127.0.0.1:9", monkeypatch)
    asr.download_model("o/m", tmp_path, lambda *a: None, PINNED)        # works when Hugging Face is down
    assert Path(download_model("o/m", cache_dir=str(tmp_path), local_files_only=True, revision=PINNED)).name == PINNED


def test_model_without_a_tokenizer_gets_a_pinned_one(model_site, tmp_path, monkeypatch):
    """The Malayalam model has none. The speech library would then fetch the newest one itself, at every start of a job."""
    del model_site.files["tokenizer.json"]
    asr.download_model("o/m", tmp_path, lambda *a: None, PINNED)
    tokenizer = tmp_path / "models--o--m" / "snapshots" / PINNED / "tokenizer.json"
    assert tokenizer.read_bytes() == b"the shared one"
    asked = [p for p in model_site.paths if "/o/m/" not in p]
    assert asked and all(p.startswith("/openai/whisper-tiny/") and re.search("/[0-9a-f]{40}/", p) for p in asked), asked
    _hugging_face_is_at("http://127.0.0.1:9", monkeypatch)
    asr.download_model("o/m", tmp_path, lambda *a: None, PINNED)        # and only once


def test_removed_speech_model_version_is_explained(model_site, tmp_path):
    with pytest.raises(RuntimeError, match="no longer on Hugging Face.*newer version of LiveCrumbs"):
        asr.download_model("o/m", tmp_path, lambda *a: None, GONE)


def test_own_speech_model_folder_is_not_downloaded(tmp_path):
    asr.download_model(str(tmp_path), tmp_path, lambda *a: pytest.fail("nothing to report"))


# --- updates ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("page, expected", [
    ("/releases/tag/v1.10.0", "1.10.0"),                        # newer than 1.9.2, though "1.10" sorts before "1.9" as text
    ("/releases/tag/v1.9.2", ""),
    ("/releases/tag/v1.9.1", ""),                               # an older one is never offered
    ("/releases", ""),                                          # nothing released yet
    ("/releases/tag/v2-test", ""),
    (None, ""),                                                 # no internet, or the page is gone
])
def test_newer_version_is_found(page, expected, monkeypatch):
    """A local web server that forwards the way GitHub's "latest release" page does."""
    import http.server
    import threading
    from cf import updates

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(404 if page is None else 302 if self.path == "/latest" else 200)
            self.send_header("Location", page or "")
            self.end_headers()

        def log_message(self, *a): pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(updates, "PAGE", f"http://127.0.0.1:{srv.server_port}/latest")
    monkeypatch.setattr(updates, "VERSION", "1.9.2")
    try:
        assert updates.newer() == expected
    finally:
        srv.shutdown()
        srv.server_close()


def test_no_update_check_without_internet(monkeypatch):
    import socket
    from cf import updates
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))                                # nothing listens here
        monkeypatch.setattr(updates, "PAGE", f"http://127.0.0.1:{s.getsockname()[1]}/latest")
        assert updates.newer() == ""


# --- job queue -------------------------------------------------------------------------------------------
def test_worker_maps_errors_to_statuses(tmp_path, monkeypatch):
    from cf import jobs
    store = jobs.Store(tmp_path / "app.db")
    w = jobs.Worker(store)
    outcomes = {"gate": source.GateError("not a stream"), "boom": RuntimeError("bad"), "stop": InterruptedError()}

    def fake_run(job, settings, report, should_stop):
        report("check", 0.5, "working")
        raise outcomes[job["url"]]
    monkeypatch.setattr(jobs.pipeline, "run", fake_run)
    ids = {k: store.add(k, "ml") for k in outcomes}
    for _ in outcomes:
        w.process(store.claim_next())
    assert store.get(ids["gate"])["status"] == "rejected"
    assert store.get(ids["boom"])["status"] == "error" and "bad" in store.get(ids["boom"])["message"]
    assert store.get(ids["stop"])["status"] == "cancelled"


def test_messages_for_the_user_have_no_python_names(tmp_path, monkeypatch):
    from cf import jobs
    store = jobs.Store(tmp_path / "app.db")

    def fake_run(job, *a):
        raise (RuntimeError if job["url"] == "ours" else KeyError)("text")
    monkeypatch.setattr(jobs.pipeline, "run", fake_run)
    ours, unexpected = store.add("ours", "ml"), store.add("other", "ml")
    for _ in range(2):
        jobs.Worker(store).process(store.claim_next())
    assert store.get(ours)["message"] == "text" and store.get(unexpected)["message"] == "KeyError: 'text'"


def test_cancel_just_as_the_job_starts(tmp_path, monkeypatch):
    """The worker takes the job right after cancel has looked at it: either it never starts, or the worker is told."""
    from cf import jobs
    store = jobs.Store(tmp_path / "app.db")
    w, jid, look, taken = jobs.Worker(store), store.add("u", "ml"), store.get, []

    def look_then_start(job_id):
        job = look(job_id)
        taken.append(store.claim_next())
        return job
    monkeypatch.setattr(store, "get", look_then_start)
    w.cancel(jid)
    taken.append(store.claim_next())
    started = any(taken)
    assert (jid in w.cancel_ids) == started and look(jid)["status"] == ("running" if started else "cancelled")


def test_cancel_reaches_a_running_job_only(tmp_path):
    from cf import jobs
    store = jobs.Store(tmp_path / "app.db")
    w, jid = jobs.Worker(store), store.add("u", "ml")
    store.claim_next()
    w.cancel(jid)
    assert w.cancel_ids == {jid} and store.get(jid)["status"] == "running"
    w.cancel_ids.clear()
    store.update(jid, status="done")
    w.cancel(jid)                                               # a leftover id would stop the next "Try again"
    assert not w.cancel_ids and store.get(jid)["status"] == "done"


def test_restart_requeues_running_jobs(tmp_path):
    from cf import jobs
    s = jobs.Store(tmp_path / "app.db")
    jid = s.add("u", "ml")
    assert s.claim_next()["id"] == jid and s.get(jid)["status"] == "running"
    s2 = jobs.Store(tmp_path / "app.db")
    assert s2.get(jid)["status"] == "running"                   # a second copy that only opens the queue changes nothing
    s2.requeue_interrupted()                                    # the worker of a restarted app does this first
    assert s2.get(jid)["status"] == "queued"


def test_new_storage_folder_waits_for_restart(tmp_path, monkeypatch):
    from cf import jobs
    monkeypatch.setattr(jobs.cfg, "load", lambda: {"storage_dir": str(tmp_path / "new"), "clip_count": 3})
    seen = {}
    monkeypatch.setattr(jobs.pipeline, "run", lambda job, settings, *a: seen.update(settings))
    store = jobs.Store(tmp_path / "app.db")
    store.add("u", "ml")
    jobs.Worker(store).process(store.claim_next())
    assert seen == {"storage_dir": str(tmp_path), "clip_count": 3}


@pytest.mark.parametrize("platform, folder", [("win32", "local/LiveCrumbs"), ("darwin", "home/Library/Application Support/LiveCrumbs"),
                                              ("linux", "home/.local/share/LiveCrumbs")])
def test_the_app_keeps_its_files_where_each_system_wants_them(tmp_path, monkeypatch, platform, folder):
    from cf import settings
    monkeypatch.setattr(settings, "WINDOWS", platform == "win32")
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setattr(settings.Path, "home", lambda: tmp_path / "home")
    assert settings.app_folder() == tmp_path / folder


@pytest.mark.skipif(sys.platform == "win32", reason="Mac and Linux only")
def test_the_program_that_keeps_the_computer_awake_ends_with_the_job(monkeypatch):
    from cf import jobs
    real, started = subprocess.Popen, []
    monkeypatch.setattr(jobs.subprocess, "Popen", lambda cmd, **kw: started.append((cmd, real(["sleep", "60"], **kw))) or started[-1][1])
    jobs.keep_awake(True)
    assert started[0][0][0] in ("caffeinate", "systemd-inhibit") and started[0][1].poll() is None
    jobs.keep_awake(False)
    assert started[0][1].poll() is not None


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_pc_stays_awake_only_during_a_job(tmp_path, monkeypatch):
    import ctypes
    from cf import jobs

    def awake():                                                # setting a state returns the previous one
        k = ctypes.windll.kernel32
        prev = k.SetThreadExecutionState(0x80000000)
        k.SetThreadExecutionState(prev)
        return bool(prev & 1)
    during = []

    def fake_run(*a):
        during.append(awake())
        raise RuntimeError("bad")
    monkeypatch.setattr(jobs.pipeline, "run", fake_run)
    store = jobs.Store(tmp_path / "app.db")
    store.add("u", "ml")
    jobs.Worker(store).process(store.claim_next())
    assert during == [True] and not awake()


def test_worker_survives_a_full_disk(tmp_path, monkeypatch):
    import sqlite3
    import time
    from cf import jobs
    store = jobs.Store(tmp_path / "app.db")
    first, second = store.add("a", "ml"), store.add("b", "ml")
    save, failures = store.update, [1, 1]

    def full_at_first(job_id, **fields):
        if fields.get("status") == "error" and failures:
            failures.pop()
            raise sqlite3.OperationalError("database or disk is full")
        save(job_id, **fields)

    def run(job, *a):
        if job["id"] == first:
            raise RuntimeError("no space")
    monkeypatch.setattr(store, "update", full_at_first)
    monkeypatch.setattr(jobs.pipeline, "run", run)
    real_sleep = time.sleep
    monkeypatch.setattr(jobs.time, "sleep", lambda s: real_sleep(.01))
    jobs.Worker(store).start()
    for _ in range(300):
        if store.get(second)["status"] == "done":
            break
        real_sleep(.02)
    assert (store.get(first)["status"], store.get(second)["status"]) == ("error", "done") and not failures


def test_transcription_resumes_with_the_right_times(tmp_path, monkeypatch):
    """Fake speech model: one word 1-2 s into every piece. Stopped in the second piece, then resumed."""
    import types
    import faster_whisper
    pieces = []

    class Model:
        def __init__(self, *a, **k): pass

        def transcribe(self, audio, **k):
            pieces.append(len(audio) / asr.SR)
            word = types.SimpleNamespace(word="hi", start=1.0, end=2.0, probability=.9)
            return iter([types.SimpleNamespace(start=1.0, end=2.0, text=" hi", words=[word])]), None
    monkeypatch.setattr(faster_whisper, "WhisperModel", Model)
    wav, out = tmp_path / "a.wav", tmp_path / "t.json"
    with wave.open(str(wav), "wb") as f:
        f.setnchannels(1), f.setsampwidth(2), f.setframerate(asr.SR)
        f.writeframes(np.random.default_rng(0).integers(-3000, 3000, 90 * asr.SR, np.int16).tobytes())
    args = (wav, langs.get("ml"), {"storage_dir": str(tmp_path)}, out)
    with pytest.raises(InterruptedError):
        asr.transcribe(*args, should_stop=lambda: len(pieces) == 2, chunk_s=40)
    assert not out.exists()
    first = pieces[0]
    segs = asr.transcribe(*args, chunk_s=40)["segments"]
    out.write_bytes(DAMAGED)                                    # a damaged transcript or checkpoint is made again
    out.with_suffix(".partial.json").write_bytes(DAMAGED)
    assert asr.transcribe(*args, chunk_s=40)["segments"] == segs
    del pieces[4:]
    begins = [0, first, first + pieces[2]]                      # pieces[1] was cut short, so pieces[2] repeats it
    assert len(pieces) == 4 and pieces[1] == pieces[2] and sum(pieces) - pieces[1] == pytest.approx(90)
    assert [s["start"] for s in segs] == pytest.approx([b + 1 for b in begins], abs=.01)
    assert [s["words"][0][2] for s in segs] == pytest.approx([b + 2 for b in begins], abs=.01)


@pytest.mark.parametrize("code, window", [("ml", 15), ("ta", None)])
def test_speech_options_fit_indian_scripts(tmp_path, monkeypatch, code, window):
    """Whisper's own loop check calls correct Tamil a loop, and 30 s of Malayalam is more than it can write at once."""
    import faster_whisper
    seen, loaded = {}, {}

    class Model:
        def __init__(self, *a, **k): loaded.update(k)

        def transcribe(self, audio, **k):
            seen.update(k)
            return iter([]), None
    monkeypatch.setattr(faster_whisper, "WhisperModel", Model)
    wav = tmp_path / "a.wav"
    with wave.open(str(wav), "wb") as f:
        f.setnchannels(1), f.setsampwidth(2), f.setframerate(asr.SR)
        f.writeframes(b"\0\0" * asr.SR)
    asr.transcribe(wav, langs.get(code), {"storage_dir": str(tmp_path)}, tmp_path / "t.json")
    ratio = lambda t: len(t.encode()) / len(zlib.compress(t.encode()))
    correct = "வணிகம் சம்பந்தமான சுற்றுலா பயணங்களுக்கு முன்பே திட்டமிட்டு விடுதிகளில் அறைகளை பதிவு செய்து கொள்ள வேண்டும்"
    assert ratio(correct) < seen["compression_ratio_threshold"] < ratio("எனக்கு தெரியும் " * 20)
    assert seen["condition_on_previous_text"] is False and seen["chunk_length"] == window
    assert loaded["revision"] == langs.get(code)["app"]["asr_revision"]         # the version that was downloaded
