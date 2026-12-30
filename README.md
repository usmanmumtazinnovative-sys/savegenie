# SaveGenie Local

A sleek, self-hosted **SaveGenie** localhost web application for downloading HD & 4K videos, audio, and GIFs from 1,000+ platforms — plus a built-in **100% local Metadata Remover** for images and PDFs.

No ads, no popups, no signup, and nothing leaves your machine.

## Quick Start (1 Click)

Double-click **`start.bat`** inside this folder!

It automatically:
1. Installs dependencies on first run (using `uv`, or falling back to `python` / `py`).
2. Starts the local server at **http://127.0.0.1:8000**.
3. Opens **SaveGenie** automatically in your browser.

Or run from PowerShell:
```powershell
uv run app.py --open
```

## Features

- **Multi-Format HD & 4K Video Downloader (`yt-dlp` + `FFmpeg`)**:
  - **Video (MP4)**: `4K (2160p)`, `2K (1440p)`, `Full HD (1080p)`, `HD (720p)`, `480p`, `360p` with automatic FFmpeg video + audio merging.
  - **Audio**: `MP3 (320 kbps)`, `MP3 (192 kbps)`, and native `M4A`.
  - **GIF Clip**: One-click animated GIF creation via FFmpeg.
  - **Live Progress Bar**: Displays download percentage, speed, ETA, and FFmpeg merge status.
- **Local Download Folder & History**: All downloaded files save directly into `./downloads/` (click **Downloads** in the top bar to open in Windows Explorer) and are tracked in the History drawer.
- **Built-in Metadata Remover**: Drag & drop any `JPG`, `PNG`, `WebP`, `TIFF`, `BMP`, or `PDF` to inspect and strip hidden EXIF camera, GPS, and author metadata 100% locally.

## Updating the Video Engine

Double-click **`update-engine.bat`** anytime to pull the newest `yt-dlp` platform extractors.
