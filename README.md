<p align="center"><img src=".github/banner.svg" alt="LiveCrumbs: Finished live streams in, captioned 9:16 clips out" width="100%"></p>

# LiveCrumbs

Paste a **finished YouTube live stream** link → get captioned 9:16 clips. Made for Indian languages: Bengali, Gujarati, Hindi, Kannada, Malayalam, Marathi, Tamil and Telugu. English works too.

It works without any key. With a [free Gemini key](#get-a-free-gemini-key), Google's Gemini reads the transcript and picks the moments.

## Two ways to use it
Both are the same LiveCrumbs, and both do all the work on your own computer.

| | **App** | **Web app** |
|---|---|---|
| What it is | A program for Windows, Mac or Linux | This code, run by you, in your browser |
| To install first | Nothing | Python and ffmpeg |
| Choose it if | You want to open it and start | You'd rather read the code and run exactly that |

### Install the app
You need 15-20 GB of free disk space. On a mid-range laptop, one hour of video can take about three hours.

**[Download the newest version](https://github.com/akshayjg/LiveCrumbs/releases/latest)**: under "Assets", choose the file for your computer. Only download LiveCrumbs from this page.

| | Works on | File |
|---|---|---|
| **Windows** | 64-bit Windows 10 or 11 with Microsoft Edge | `LiveCrumbs-Windows.zip` |
| **Mac** | macOS 14 or later with an Apple chip (M1 or newer; not Intel) | `LiveCrumbs-Mac.dmg` |
| **Linux** | 64-bit Intel or AMD, Ubuntu 22.04 or about as new | `LiveCrumbs-Linux.AppImage` |

The Mac and Linux versions are new: they pass automatic tests, but few people have used them yet.

The app has no paid signing certificate, so Windows and Mac warn you the first time. If you'd rather not trust it, use the web app.

**Windows**
1. Right-click the zip and choose **Extract All**.
2. Open the `LiveCrumbs` folder and start `LiveCrumbs.exe`. Keep the whole folder together; the `.exe` doesn't work on its own.
3. If Windows says **"Windows protected your PC"**, click **More info**, then **Run anyway**. Some PCs block unsigned apps completely.

**Mac**
1. Open the `.dmg` and drag LiveCrumbs to **Applications**.
2. Open LiveCrumbs. macOS says it can't check the app; click **Done**.
3. Go to **System Settings > Privacy & Security**, scroll down and click **Open Anyway** next to LiveCrumbs. You need to do this once for each version.

**Linux**
1. Right-click the file, choose **Properties** and allow it to run as a program. Or in a terminal: `chmod +x LiveCrumbs-Linux.AppImage`
2. Open it. LiveCrumbs opens in your browser. It stops by itself about half an hour after you close its tab, once no stream is being worked on.

**Update:** the app tells you when a newer version is out. Close LiveCrumbs, download the new file and replace the old folder or app. If YouTube links suddenly stop working, close LiveCrumbs and start it again: with the first link it gets the newest version of [yt-dlp](https://github.com/yt-dlp/yt-dlp), the program that downloads from YouTube. If that doesn't help, look for a new version of LiveCrumbs.

Settings, clips and `log.txt` are kept in a folder of their own, so an update doesn't touch them:
- Windows: `%LOCALAPPDATA%\LiveCrumbs`
- Mac: `~/Library/Application Support/LiveCrumbs`
- Linux: `~/.local/share/LiveCrumbs`

If you close the window during a job, the job finishes first. On Windows and Linux the app then stops; on a Mac the window waits in the Dock. To remove LiveCrumbs, delete the app and this folder.

### Before you post a clip
- Read the captions. They are made by speech recognition and can be badly wrong; you can correct them in LiveCrumbs.
- Make clips only from streams you own or have permission to use, and follow [YouTube's terms](https://www.youtube.com/t/terms).

### Your privacy
LiveCrumbs has no account and no tracking. It goes online to reach YouTube, to download a speech model from Hugging Face the first time you use a language, to look on GitHub at each start whether there is a newer version (it sends nothing about you or your streams), in the app to get the newest yt-dlp from [PyPI](https://pypi.org/project/yt-dlp/), where it is published, and, only if you set a Gemini key, to send the transcript to Google.

## Set up the web app (once)
Needs **Python 3.11 or 3.12** and **ffmpeg with libass**. Then run the setup script in this folder:

| | Install first | Set up |
|---|---|---|
| **Windows** | `winget install Python.Python.3.11`<br>`winget install Gyan.FFmpeg` | `setup.bat` |
| **Mac** ([Homebrew](https://brew.sh)) | `brew install python@3.12 ffmpeg-full` | `./setup.sh` |
| **Ubuntu, Debian** | `sudo apt install python3-venv ffmpeg` | `./setup.sh` |

It creates `.venv`, installs `requirements.txt` and checks that ffmpeg can burn in captions. Run it again to update LiveCrumbs' packages: if YouTube downloads stop working, do this first.
Don't move or rename this folder after the first use. The settings and the list of streams store its full path, so your history would seem to be gone.
Leave 15-20 GB free on the storage drive: a 1 h stream needs about 115 MB of audio, plus the speech model and the clips.

## Run the web app
Double-click `run.bat` on Windows, or run `./run.sh` on Mac and Linux. It opens http://127.0.0.1:7860, which is reachable only from this computer.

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

LiveCrumbs saves the key on your computer and never shows it again. On Windows it is encrypted for your account. On Mac and Linux it isn't encrypted, but only your account can read the file. **Remove** deletes it from LiveCrumbs, not from Google. The app and the web app keep separate keys, so add it to each one you use. The environment variable `GOOGLE_API_KEY` works too.

**Before you use it**
- **Privacy:** on the free tier, Google may use what you send to improve its products, and human reviewers may read it. LiveCrumbs sends the transcript, the times when chat was busy and anything you type in "What to look for". It does not send the video, the audio or the chat messages. If you don't want that, set **Settings > Moments chosen by** to **This computer only**.
- **Cost:** the free tier needs no billing. If you turn on billing for the key's Google project, its use is charged.
- **Keep it secret:** treat the key like a password. If it leaks, delete it in Google AI Studio and make a new one.

| If you see | Do this |
|---|---|
| "Google didn't accept this key" | A new key can take a minute to start working. Wait, then paste it again. Check that you copied all of it. |
| "The key works, but Google has no model called ..." | The key is saved, and LiveCrumbs uses another free model instead. To choose it yourself, change **Settings > Technical > Gemini model** to a model from [Google's list](https://aistudio.google.com/docs/pricing). |
| Google asks you to verify the project or your phone | Follow its steps; some accounts need this for the free tier. |
| "Gemini's free limit is reached" | Daily limits reset at midnight Pacific time (12:30 or 13:30 in India); [see yours here](https://aistudio.google.com/rate-limit). Click **Try again** later, or choose **This computer only** first to finish without Gemini. |

## Fixing captions
Open a stream and pick a clip, from the pictures or from the marked parts of the timeline. Its captions are beside the video: change the text or times, then click **Update video**. Unsaved changes are kept while you look at other clips, but not when you close or reload the page. The original clip is kept in the job folder; the edited one is `clip_XX_edit<n>.mp4`, and only the latest edit is kept.

## How a job runs
check link (only `was_live` is accepted) → download audio → chat replay → hype curve → transcribe → pick moments → download only those video sections → render 9:16 + captions.

Each stage saves a file. **Try again** after a crash or cancel skips finished stages. A damaged file counts as missing, so its stage runs again; clips made before that are kept in the job folder as `old_clip_XX.*`.

**Delete** on a stream's page removes its clips, audio, transcript and downloaded video from this computer. If another stream in the list was made from the same video, the shared files in `videos/<id>/` stay until that one is deleted too. Speech models stay. A running job must be cancelled first.

If the storage folder can't be used at the start (an unplugged drive), LiveCrumbs opens with its normal folder and says so on the first screen.

| Folder (inside the storage folder) | Contents |
|---|---|
| `videos/<id>/` | info, 16 kHz audio, chat replay, hype, transcripts, downloaded sections (shared by every job on that video) |
| `jobs/<n>_<time>/` | `picks.json`, `clip_XX.mp4`, `.jpg`, `.ass` captions |
| `app.db` | queue + history |

## Layout
`app.py` is the web server and `assets/web/` is the page. The pipeline lives in `cf/`:
- `source.py`: YouTube or local file
- `downloader.py`: the newest yt-dlp for the app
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
GitHub builds the app for all three systems after every push to `main`, and makes a clip with each one (`.github/workflows/build.yml`). To build it yourself for the system you are on:
- **Windows:** `setup.bat` once, then `build.bat`. The result is the folder `dist\LiveCrumbs`: share all of it, not just the `.exe`.
- **Mac, Linux:** `./setup.sh` once, then `./build.sh`. The result is one file in `dist/`. Linux also needs [appimagetool](https://github.com/AppImage/appimagetool).

`desktop.py` is the only code the app adds. The app keeps its yt-dlp up to date by itself (`cf/downloader.py`).

### Release a new version
The app looks at the [newest release](https://github.com/akshayjg/LiveCrumbs/releases/latest) at each start and shows a link when the version there is higher than its own.
1. Raise `VERSION` in `cf/updates.py`, for example to `1.1.2`, and push it to `main`.
2. Push a tag with the same number and a `v`: `git tag v1.1.2`, then `git push origin v1.1.2`. GitHub builds the three downloads and puts them in a draft release.
3. Download them from the draft, try them, write what's new and publish it. Everyone with an older version sees the link at their next start.

## Tests
```
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest tests
```
On Mac and Linux, write `.venv/bin/python` instead.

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
- `tests/test_downloader.py`: how the app updates yt-dlp, and what happens when that fails (no network)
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
- The app includes [FFmpeg](https://ffmpeg.org) (GPL v3, from [gyan.dev](https://www.gyan.dev/ffmpeg/builds/) for Windows and [Martin Riedl](https://ffmpeg.martin-riedl.de) for Mac and Linux). Its licence and the link to its code are in the app, next to it.
- No SupoClip (AGPL) code is used.

## Problems
[Open an issue](https://github.com/akshayjg/LiveCrumbs/issues) and attach `log.txt`. Issues are public and the log can contain links and folder names, so read it first.
