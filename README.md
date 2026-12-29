# LiveCrumbs

LiveCrumbs is a free Windows app that turns a **finished YouTube live stream** into short vertical clips with captions. You paste a link; the app picks the moments, cuts the clips and writes the captions. All the video work happens on your own PC.

**[Download the newest version](https://github.com/akshayjg/LiveCrumbs-downloads/releases/latest)** (under "Assets", choose `LiveCrumbs.zip`, about 350 MB)

> **This is an early version.** The captions are made by speech recognition, and their accuracy has not been measured in any language yet. Read them before you post a clip; you can correct them in the app.

## What you need
- A 64-bit Windows 10 or 11 PC with Microsoft Edge. So far the app has only been tested on Windows 11.
- 15-20 GB of free disk space.
- Time: on a mid-range laptop, one hour of video can take about three hours.

## Install
1. Download `LiveCrumbs.zip`, right-click it and choose **Extract All**.
2. Open the `LiveCrumbs` folder and start `LiveCrumbs.exe`. Keep the whole folder together; the `.exe` doesn't work on its own.
3. Windows may say **"Windows protected your PC"**, because the app has no paid signing certificate. Click **More info**, then **Run anyway**, but only if you downloaded it from this page. On some PCs, Smart App Control or your organisation blocks unsigned apps completely.

The first job in a language also downloads its speech model (250 MB to 1.5 GB). The page stays at 0% while that happens.

## Update
The app tells you when a newer version is out. Close LiveCrumbs, download the new zip and replace the old `LiveCrumbs` folder. Your clips and settings are kept somewhere else (`%LOCALAPPDATA%\LiveCrumbs`), so they stay.

If YouTube links suddenly stop working, look here for a new version first: YouTube changes often break older ones.

## Languages
Malayalam, Hindi, Tamil, English, Telugu, Kannada, Bengali, Marathi and Gujarati.

## Your privacy
The app has no account and no tracking. It goes online only to:
- get the video and chat from YouTube
- download speech models from Hugging Face
- look on GitHub at each start whether there is a newer version
- send the transcript to Google's Gemini, **only if you add your own Gemini key**

## Please use it fairly
Make clips only from streams you own or have permission to use, and follow [YouTube's terms](https://www.youtube.com/t/terms).

## Licences
- LiveCrumbs: MIT licence, in `_internal\LICENSE`.
- The zip includes [FFmpeg](https://ffmpeg.org) (GPL v3, build from [gyan.dev](https://www.gyan.dev/ffmpeg/builds/)). Its licence and the link to its source code are in `_internal\bin`.
- The Hindi speech model is [faster-whisper-small-hindi](https://huggingface.co/collabora/faster-whisper-small-hindi) by Collabora, CC BY 4.0.

## Problems
[Open an issue](https://github.com/akshayjg/LiveCrumbs-downloads/issues) and attach `%LOCALAPPDATA%\LiveCrumbs\log.txt`. Issues are public and the log can contain links and folder names, so read it first.
