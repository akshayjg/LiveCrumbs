<p align="center"><img src=".github/banner.svg" alt="LiveCrumbs: Finished live streams in, captioned 9:16 clips out" width="100%"></p>

# LiveCrumbs

Paste a **finished YouTube live stream** link → get captioned 9:16 clips. Malayalam first; Hindi and Tamil pre-configured.

## Setup (once)
Needs Windows, **Python 3.11 or 3.12** and **ffmpeg with libass** (the gyan.dev build has it):
```
winget install Python.Python.3.11
winget install Gyan.FFmpeg
setup.bat
```
`setup.bat` creates `.venv`, installs `requirements.txt` and checks that ffmpeg can burn in captions. It is safe to run again.
Leave 15-20 GB free on the storage drive: a 1 h stream needs about 115 MB of audio, plus the speech model and the clips.

## Run
Double-click `run.bat` (or `.venv\Scripts\python app.py`). It opens http://127.0.0.1:7860, which is reachable only from this computer.

- **Gemini:** set the Windows environment variable `GOOGLE_API_KEY`, then restart the app. Without it, an offline picker (chat spikes + dense speech) chooses the clips.
- **Speech models** download on first use into `<storage>/models/`. The Malayalam model (`smcproject/vegam-whisper-medium-ml-int8`, 785 MB) downloads with the first Malayalam job.

## Fixing captions
In **Queue & history**, pick a job and click a clip. Its caption lines and title appear in a table beside the video. Change the text or times, then click **Save & re-render clip**. The original clip is kept in the job folder; the edited one is `clip_XX_edit<n>.mp4`, and only the latest edit is kept.

## How a job runs
check link (only `was_live` is accepted) → download audio → chat replay → hype curve → transcribe → pick moments → download only those video sections → render 9:16 + captions.

Each stage saves a file. **Retry** after a crash or cancel skips finished stages.

| Folder (inside the storage folder) | Contents |
|---|---|
| `videos/<id>/` | info, 16 kHz audio, chat replay, hype, transcripts, downloaded sections (shared by every job on that video) |
| `jobs/<n>_<time>/` | `picks.json`, `clip_XX.mp4`, `.jpg`, `.ass` captions |
| `app.db` | queue + history |

## Layout
`app.py` is the UI; its look is in `cf/look.py` (colours) and `assets/app.css` (layout). The pipeline lives in `cf/`:
- `source.py`: YouTube or local file
- `asr.py`
- `chat.py`
- `picker.py`: Gemini or offline
- `captions.py`: ASS
- `render.py`: ffmpeg
- `pipeline.py`
- `edit.py`: caption editing
- `jobs.py`

Languages live in `config/languages.yaml`, using the indic-video-toolkit schema plus an `app:` block. Skill scripts can target it with `--config config/languages.yaml`.

## Tests
```
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest tests
```
The tests take about 30 s and need no network and no speech model. Test videos are generated with ffmpeg, and a pre-written Malayalam transcript stands in for Whisper.
- `tests/test_units.py`:
  - live-stream gate and links
  - cancelling a download (local web server)
  - chat replay parsing and hype
  - clip validation
  - Gemini retry and cache (fake client)
  - captions and caption edits
  - language config
  - quiet-point chunking
  - job queue
- `tests/test_render_pipeline.py`:
  - frame-accurate cuts
  - a full pipeline run that is cancelled, resumed and re-run

These tests do **not** cover YouTube downloads, real Gemini calls, or Malayalam transcription accuracy. Those need a real stream.

## Licences
- Code: MIT ([LICENSE](LICENSE)).
- Fonts: Noto, OFL 1.1 ([assets/fonts/OFL.txt](assets/fonts/OFL.txt)).
- Speech models: see `languages.yaml`.
- No SupoClip (AGPL) code is used.
