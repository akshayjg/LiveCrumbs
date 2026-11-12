# Clipping Frenzy

Paste a **finished YouTube live stream** link → get captioned 9:16 clips. Malayalam first; Hindi and Tamil pre-configured.

## Run
Double-click `run.bat` (or `.venv\Scripts\python app.py`). It opens http://127.0.0.1:7860, which is reachable only from this computer.

- **Gemini:** set the Windows environment variable `GOOGLE_API_KEY`, then restart the app. Without it, an offline picker (chat spikes + dense speech) chooses the clips.
- **Speech models** download on first use into `<storage>/models/`. The Malayalam model (`smcproject/vegam-whisper-medium-ml-int8`, 785 MB) is already there.

## How a job runs
check link (only `was_live` is accepted) → download audio → chat replay → hype curve → transcribe → pick moments → download only those video sections → render 9:16 + captions.

Each stage saves a file. **Retry / resume** after a crash or cancel skips finished stages.

| Folder (inside the storage folder) | Contents |
|---|---|
| `videos/<id>/` | info, 16 kHz audio, chat replay, hype, transcripts, downloaded sections (shared by every job on that video) |
| `jobs/<n>_<time>/` | `picks.json`, `clip_XX.mp4`, `.jpg`, `.ass` captions |
| `app.db` | queue + history |

## Layout
`app.py` is the UI. The pipeline lives in `cf/`:
- `source.py`: YouTube or local file
- `asr.py`
- `chat.py`
- `picker.py`: Gemini or offline
- `captions.py`: ASS
- `render.py`: ffmpeg
- `pipeline.py`
- `jobs.py`

Languages live in `config/languages.yaml`, using the indic-video-toolkit schema plus an `app:` block. Skill scripts can target it with `--config config/languages.yaml`.

## Licences
- Fonts: Noto, OFL.
- Speech models: see `languages.yaml`.
- No SupoClip (AGPL) code is used.
