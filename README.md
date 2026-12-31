<p align="center"><img src=".github/banner.svg" alt="LiveCrumbs: Finished live streams in, captioned 9:16 clips out" width="100%"></p>

# LiveCrumbs

Paste a **finished YouTube live stream** link → get captioned 9:16 clips. Made for Indian languages: Bengali, Gujarati, Hindi, Kannada, Malayalam, Marathi, Tamil and Telugu. English works too.

It works without any key. With a [free Gemini key](#get-a-free-gemini-key), Google's Gemini reads the transcript and picks the moments.

## Two ways to use it
Both are the same LiveCrumbs, and both do all the work on your own computer.

| | **App** | **Web app** |
|---|---|---|
| What it is | `LiveCrumbs.exe`, with its own window | This code, run by you, in your browser |
| To install first | Nothing | Python and ffmpeg |
| Choose it if | You want to open it and start | You'd rather read the code and run exactly that |

### Install the app
You need a 64-bit Windows 10 or 11 PC with Microsoft Edge (so far tested only on Windows 11) and 15-20 GB of free disk space. On a mid-range laptop, one hour of video can take about three hours.

1. **[Download the newest version](https://github.com/akshayjg/LiveCrumbs/releases/latest)**: under "Assets", choose `LiveCrumbs.zip` (about 350 MB). Right-click it and choose **Extract All**.
2. Open the `LiveCrumbs` folder and start `LiveCrumbs.exe`. Keep the whole folder together; the `.exe` doesn't work on its own.
3. Windows may say **"Windows protected your PC"**, because the app has no paid signing certificate. Click **More info**, then **Run anyway**, but only if you downloaded it from this page. Some PCs block unsigned apps completely. If you'd rather not trust it, use the web app.

**Update:** the app tells you when a newer version is out. Close LiveCrumbs, download the new zip and replace the old `LiveCrumbs` folder. If YouTube links suddenly stop working, look for a new version first.

Settings, clips and `log.txt` are kept in `%LOCALAPPDATA%\LiveCrumbs`, so an update doesn't touch them. If you close the window during a job, the job finishes first and then the app stops. To remove LiveCrumbs, delete both folders.

### Before you post a clip
- Read the captions. They are made by speech recognition and can be badly wrong; you can correct them in LiveCrumbs.
- Make clips only from streams you own or have permission to use, and follow [YouTube's terms](https://www.youtube.com/t/terms).

### Your privacy
LiveCrumbs has no account and no tracking. It goes online to reach YouTube, to download a speech model from Hugging Face the first time you use a language, to look on GitHub at each start whether there is a newer version (it sends nothing about you or your streams), and, only if you set a Gemini key, to send the transcript to Google.

## Set up the web app (once)
Needs Windows, **Python 3.11 or 3.12** and **ffmpeg with libass** (the gyan.dev build has it):
```
winget install Python.Python.3.11
winget install Gyan.FFmpeg
setup.bat
```
`setup.bat` creates `.venv`, installs `requirements.txt` and checks that ffmpeg can burn in captions. Run it again to update LiveCrumbs' packages: if YouTube downloads stop working, do this first.
Don't move or rename this folder after the first use. The settings and the list of streams store its full path, so your history would seem to be gone.
Leave 15-20 GB free on the storage drive: a 1 h stream needs about 115 MB of audio, plus the speech model and the clips.

## Run the web app
Double-click `run.bat` (or `.venv\Scripts\python app.py`). It opens http://127.0.0.1:7860, which is reachable only from this computer.

- **Gemini (optional):** see [Get a free Gemini key](#get-a-free-gemini-key). Without a key, an offline picker (chat spikes + dense speech) chooses the clips.
- **Speech models** download on first use into `<storage>/models/`. Each one downloads with the first job in its language, never before; the page shows how far it is. If you cancel it, it starts from the beginning the next time. LiveCrumbs always uses the same version of these models (`asr_revision` in `config/languages.yaml`), so your captions change only when you update LiveCrumbs. A model you type into **Settings > Technical > Speech model** is always the newest one. In a 4-minute test of clear, read-aloud speech, about 40% of Malayalam letters and 27% of Tamil letters were wrong or missing, so check the captions. The other languages, and real streams, are untested.

  | Language | Speech model | Download |
  |---|---|---|
  | Malayalam | `smcproject/vegam-whisper-medium-ml-int8` | 785 MB |
  | Hindi | `collabora/faster-whisper-small-hindi` | 484 MB |
  | Tamil, English | `small` | 486 MB |
  | Telugu | `ukta-app/whisper-telugu-ct2` | 253 MB |
  | Kannada | `ukta-app/whisper-kannada-ct2` | 253 MB |
  | Bengali | `SayedShaun/bengali-whisper-medium-ct2` | 778 MB |
  | Marathi | `HundredKicks/faster-whisper-IndicWhisper-Medium-Marathi` | 1531 MB |
  | Gujarati | `ukta-app/whisper-gujarati-ct2` | 253 MB |

## Get a free Gemini key
The free tier covers the model LiveCrumbs uses (`gemini-3.8-flash`). You need a Google account, and Google requires you to be 18 or older.

1. Open [aistudio.google.com/apikey](https://aistudio.google.com/apikey) and sign in.
2. Accept the terms if asked. Google makes a project and a first key for new users. If there is no key in the list, click **Create API key**.
3. Copy the key.
4. In LiveCrumbs, open **Settings**, paste it under **Gemini key** and press Enter. "Key saved." means Google accepted it.

LiveCrumbs saves the key encrypted for your Windows account on this PC and never shows it again. **Remove** deletes it from LiveCrumbs, not from Google. The app and the web app keep separate keys, so add it to each one you use. The environment variable `GOOGLE_API_KEY` works too.

**Before you use it**
- **Privacy:** on the free tier, Google may use what you send to improve its products, and human reviewers may read it. LiveCrumbs sends the transcript, the times when chat was busy and anything you type in "What to look for". It does not send the video, the audio or the chat messages. If you don't want that, set **Settings > Moments chosen by** to **This PC only**.
- **Cost:** the free tier needs no billing. If you turn on billing for the key's Google project, its use is charged.
- **Keep it secret:** treat the key like a password. If it leaks, delete it in Google AI Studio and make a new one.

| If you see | Do this |
|---|---|
| "Google didn't accept this key" | A new key can take a minute to start working. Wait, then paste it again. Check that you copied all of it. |
| "The key works, but Google has no model called ..." | The key is saved. Change **Settings > Technical > Gemini model** to a model from [Google's list](https://aistudio.google.com/docs/pricing). |
| Google asks you to verify the project or your phone | Follow its steps; some accounts need this for the free tier. |
| "Gemini's free limit is reached" | Daily limits reset at midnight Pacific time (12:30 or 13:30 in India); [see yours here](https://aistudio.google.com/rate-limit). Click **Try again** later, or choose **This PC only** first to finish without Gemini. |

## Fixing captions
Open a stream and pick a clip, from the pictures or from the marked parts of the timeline. Its captions are beside the video: change the text or times, then click **Update video**. Unsaved changes are kept while you look at other clips, but not when you close or reload the page. The original clip is kept in the job folder; the edited one is `clip_XX_edit<n>.mp4`, and only the latest edit is kept.

## How a job runs
check link (only `was_live` is accepted) → download audio → chat replay → hype curve → transcribe → pick moments → download only those video sections → render 9:16 + captions.

Each stage saves a file. **Try again** after a crash or cancel skips finished stages. A damaged file counts as missing, so its stage runs again; clips made before that are kept in the job folder as `old_clip_XX.*`.

**Delete** on a stream's page removes its clips, audio, transcript and downloaded video from this PC. If another stream in the list was made from the same video, the shared files in `videos/<id>/` stay until that one is deleted too. Speech models stay. A running job must be cancelled first.

If the storage folder can't be used at the start (an unplugged drive), LiveCrumbs opens with its normal folder and says so on the first screen.

| Folder (inside the storage folder) | Contents |
|---|---|
| `videos/<id>/` | info, 16 kHz audio, chat replay, hype, transcripts, downloaded sections (shared by every job on that video) |
| `jobs/<n>_<time>/` | `picks.json`, `clip_XX.mp4`, `.jpg`, `.ass` captions |
| `app.db` | queue + history |

## Layout
`app.py` is the web server and `assets/web/` is the page. The pipeline lives in `cf/`:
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

## Build the app
Run `setup.bat` once, then `build.bat`. The result is the folder `dist\LiveCrumbs`: share all of it, not just the `.exe`. `desktop.py` is the only code the app adds. Build again after updating yt-dlp, because YouTube changes often break older versions.

### Release a new version
The app looks at the [newest release](https://github.com/akshayjg/LiveCrumbs/releases/latest) at each start and shows a link when the version there is higher than its own.
1. Raise `VERSION` in `cf/updates.py`, for example to `1.0.3`, run the tests, then `build.bat`.
2. Zip the folder `dist\LiveCrumbs` and try it on another PC.
3. On GitHub, make a release with the tag `v1.0.3` (the same number, with a `v`) and attach the zip as `LiveCrumbs.zip`. Everyone with an older version sees the link at their next start.

## Tests
```
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest tests
```
The tests take about a minute and a half and need no network and no speech model. Test videos are generated with ffmpeg, and a pre-written Malayalam transcript stands in for Whisper.
- `tests/test_units.py`:
  - live-stream gate and links
  - cancelling a download (local web server)
  - chat replay parsing and hype
  - clip validation
  - Gemini retry, cache and error messages (fake client)
  - YouTube error messages
  - damaged files
  - speech model download: progress, cancel and pinned versions (local web server)
  - the check for a newer version (local web server)
  - captions and caption edits
  - language config
  - quiet-point chunking
  - job queue
- `tests/test_app.py`: the web server, including refusing other websites, deleting streams and a storage folder that can't be used
- `tests/test_render_pipeline.py`:
  - frame-accurate cuts
  - a full pipeline run that is cancelled, resumed and re-run

These tests do **not** cover YouTube downloads, real Gemini calls, or Malayalam transcription accuracy. Those need a real stream.

## Licences
LiveCrumbs is made by **Akshay Jose George**. Copyright (C) 2026. It is free software under the [GNU GPL, version 3](LICENSE):
- You may use, copy and change it, also at work.
- If you share it, changed or not, keep the [credit](NOTICE) and share the code under the same licence.
- There is no warranty.

Other parts have their own licences:
- Fonts: Noto and Anek, OFL 1.1 ([assets/fonts/OFL.txt](assets/fonts/OFL.txt)).
- Speech models: see `languages.yaml`. The Hindi model is [faster-whisper-small-hindi](https://huggingface.co/collabora/faster-whisper-small-hindi) by Collabora, CC BY 4.0.
- The app's zip includes [FFmpeg](https://ffmpeg.org) (GPL v3, build from [gyan.dev](https://www.gyan.dev/ffmpeg/builds/)). Its licence and the link to its code are in `_internal\bin`.
- No SupoClip (AGPL) code is used.

## Problems
[Open an issue](https://github.com/akshayjg/LiveCrumbs/issues) and attach `log.txt`. Issues are public and the log can contain links and folder names, so read it first.
