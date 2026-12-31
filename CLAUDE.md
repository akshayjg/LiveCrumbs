# LiveCrumbs: notes for Claude

A local web app: a small FastAPI server and a plain HTML/CSS/JS page, with no build step. The user pastes a **finished YouTube live stream** link and gets captioned 9:16 clips. It is for Indian languages in general, not mainly Malayalam: Bengali, Gujarati, Hindi, Kannada, Malayalam, Marathi, Tamil and Telugu, plus English. Only the Malayalam and Tamil/English speech models have been run. It runs on Windows, Mac (Apple chip) and Linux; the user works on Windows and has no Mac or Linux PC here. See README.md for setup, how a job runs and the folder layout.

## Commands
- On Mac and Linux: `setup.sh`, `run.sh`, `build.sh`. GitHub tests, packs and tries the app on all three systems (`.github/workflows/build.yml`).
- Run the app: `run.bat` (opens http://127.0.0.1:7860).
- Build the standalone app: `build.bat` (makes `dist/LiveCrumbs`; its data lives in `%LOCALAPPDATA%/LiveCrumbs`).
- Set up: `setup.bat` (needs Python 3.11 or 3.12 and ffmpeg with libass).
- Test: `.venv\Scripts\python -m pytest tests`. About 1.5 minutes; no network, no speech model.
- Run the tests after every change. Add a test for each new pipeline stage or bug fix.

## The user's decisions (keep to them)
- **LLM:** Google Gemini only.
  - The user adds the key in Settings (their decision, 2026-12-29). It is stored in `gemini.key`, encrypted with Windows DPAPI (on Mac and Linux: a file only that account can read). Without one, the `GOOGLE_API_KEY` env var is used. Never print it, log it or send it to the page.
  - Don't add Ollama or other local LLMs.
  - Without a key, the offline picker runs.
- **Input:** only finished live streams (`live_status == was_live`). Local files are a testing aid behind a setting.
- **Server:** bind to 127.0.0.1 only. No `share=True`, no public URLs.
- **Free tools by default.** Don't make a paid service the default.
- **Large downloads (>500 MB):** ask first. Models live in `<storage>/models/`.
- **Git:** commit or push only when asked. Never add a Claude co-author line (their decision, 2026-12-31). Remote: github.com/akshayjg/LiveCrumbs, branch `main`. It is **public** (their decision, 2026-12-29), so never commit keys or personal details.
- **Licence:** GPL v3, with the author's credit in `NOTICE` and at the bottom of Settings (their decision, 2026-12-29). Free, no plan to earn money with it. New libraries must be compatible with GPL v3.
- **Honesty:**
  - Don't invent model ids, flags or API signatures. Check them in the installed package or on the Hub, and mark anything unchecked as `[unverified]`.
  - Report what was really tested and what wasn't.
- **Writing for the user:** plain, short language. They aren't a developer by trade.

## Code map (`cf/`)
- `../app.py`: the web server (JSON under `/api`, clips under `/media`). It refuses requests from other websites, because they can reach 127.0.0.1 too.
- `../desktop.py`: the standalone app: the same server on port 7861, shown in an Edge app window on Windows, a pywebview window on Mac and the browser on Linux. The user wants both ways kept: the app, and the web app run from the code for people who don't trust an `.exe`.
- `../assets/web/`: the page. Look: modern and minimalist, as the user asked: black, white and one orange accent, hairlines instead of boxes, Anek typeface, follows the Windows light or dark setting. Not Apple-looking. Before adding anything to a screen, ask whether it can be left out. No outside fonts or files; use `textContent`, never `innerHTML`, for titles and captions.
- `source.py`: yt-dlp gate, audio, chat replay, section-only video downloads. `explain()` turns yt-dlp errors into plain messages.
- `asr.py`: faster-whisper on CPU int8. ~10-min chunks cut at quiet points, with a checkpoint after each chunk. `download_model()` fetches the model first, with progress and cancel. Each model is pinned to one commit (`asr_revision` in `languages.yaml`; `TOKENIZER` in `asr.py` for Malayalam, whose model has no tokenizer). To move a pin, measure the new version first. A model typed into Settings is not pinned. The loop limit and Malayalam's 15 s windows (`asr_window_s`) were measured on FLEURS speech (2026-12-29): with Whisper's defaults Tamil took about 5x longer, and both languages lost about half their text.
- `downloader.py`: the packed app gets the newest yt-dlp from PyPI at the first link after each start, checks its checksum and falls back to the packed one. The user won't release for months at a time (2026-12-31), so the app must keep working without a new version.
- `chat.py`: hype curve from the chat replay. Message rate is shifted back by the reaction lag and divided by a rolling median.
- `picker.py`: Gemini (JSON schema, retry, response cache) or the offline heuristic. When Google retires the model, it tries `SPARE_MODELS`, then the offline picker. `snap()` validates every clip and pads its edges into silence.
- `captions.py`: ASS subtitles (libass + HarfBuzz shape Indic conjuncts).
- `render.py`: ffmpeg runs with cwd = the job folder and relative paths, so Windows paths never enter the filtergraph.
- `pipeline.py`: each stage writes a file and is skipped if it exists, which is how resume works.
  - `read_json` (in `settings.py`) treats a damaged file as missing, so that stage runs again.
  - Video files are shared in `videos/<id>/`.
  - Job files are in `jobs/<id>_<created>/`.
- `edit.py`: caption editing. Reads and rewrites the clip's own `.ass`, then renders `clip_XX_edit<n>.*` (a new name, so the browser can't show a cached video). The original files stay as they are.
- `jobs.py`: SQLite queue plus one worker thread, which keeps the computer awake during a job. `Store.delete()` removes a stream's files, only inside the storage folder; `videos/<id>/` stays while another job uses it. Running jobs go back to queued when the worker starts (after the storage folder is claimed, so a second copy can't disturb them).
- `updates.py`: `VERSION`, and the check for a newer one among this repo's GitHub releases. Release steps are in README.md.
- Languages: `config/languages.yaml` (indic-video-toolkit schema plus an `app:` block per language).

## Status (2026-12-31)
Slice 1 of 6 is built.
- **Tested on a real stream (2026-12-31):** a 21-minute finished Malayalam class, from link to 3 captioned clips.
  - Windows app 1.1.0 with the Malayalam model: 38 min on a Core Ultra 7 265 with 8 threads, while other tests ran. Captions are readable Malayalam with mistakes; their accuracy wasn't measured.
  - Windows app packed with an older yt-dlp: got the newest one by itself and finished, with the `tiny` model.
- **Measured:** letter error rate 0.40 for Malayalam and 0.27 for Tamil (`small`), on 4 min of read-aloud speech (FLEURS). Malayalam runs at 2.85x real time on a Ryzen 5 5500U.
- **Not tested:**
  - Gemini with a real key. The model names were checked on Google's pages on 2026-12-31.
  - A real YouTube stream on a Mac: YouTube blocks GitHub's Macs. Everything else is tried there on each build.
  - A stream with a chat replay from start to finish, and the other languages.
- **Next:** the user won't work on this for a few months from 2026-12-31. After that: problem reports, then slice 2.

## Plan
`STATUS.json` lists every feature with status `real|synthetic|built|running|todo`. A status pane on the user's laptop reads it, so update it when status changes.

1. **Slice 2, review:** caption editing (built); trim silence and filler words.
2. **Slice 3, outputs:**
   - post text and hashtags; thumbnail maker
   - formats and presets; SRT/VTT export
   - chapters and summary; highlight recap video; CSV/Excel report
   - also: credit line and source licence shown per clip; permission checkbox; music warning
3. **Slice 4, captions:**
   - style presets, karaoke style, brand kit
   - dual-language and romanised captions
   - keyword emphasis and emoji accents; bleeping or masking profanity
4. **Slice 5, search:** search inside a video (SigLIP2, 1.5 GB download, so ask first); visual re-rank.
5. **Slice 6, languages:** a tab for languages and quality tests.

## Known open issues
- "unsupported content type": seen by the user. Where it appeared is still unknown.
- Hugging Face prints an "unauthenticated requests" warning even when the model is already cached. Harmless.
