# Deploying SaveGenie Online (Web Server Guide)

SaveGenie is pre-configured to run **both** on your local PC (`start.bat`) and as a live **online website** on any cloud host or VPS.

When deployed online (`SAVEGENIE_MODE=web`), SaveGenie automatically:
- Binds to `0.0.0.0:$PORT`
- Auto-downloads finished videos directly to each visitor's browser
- Stores download history privately per visitor in their own browser (`localStorage`)
- Auto-deletes temporary server files after 45 minutes so your server disk never fills up
- Allows visitors to upload their own `cookies.txt` file for authorized private Facebook/Instagram videos

---

## Option 1: Free / 2-Minute Cloud Deploy on Render.com (Easiest)

1. Create a free GitHub repository and upload the files from this ZIP.
2. Go to [render.com](https://render.com) → **New +** → **Web Service** → connect your GitHub repo.
3. Choose **Runtime: Docker** (Render automatically detects the included `Dockerfile` & `render.yaml`, and pre-installs **FFmpeg** + **yt-dlp** + **curl-cffi**!).
4. Click **Create Web Service**. In ~2 minutes your live SaveGenie URL (`https://your-app.onrender.com`) is online!

---

## Option 2: Railway.app / Fly.io / DigitalOcean App Platform

1. Upload this folder to GitHub (or deploy via CLI).
2. The included **`Dockerfile`** installs Python 3.12, `ffmpeg`, and all dependencies automatically and listens on `${PORT:-8000}`.
3. Set environment variable `SAVEGENIE_MODE=web` (already baked into `Dockerfile`).

---

## Option 3: Any Linux VPS (Ubuntu / Debian / DigitalOcean / Contabo)

### With Docker (1 command — recommended):
```bash
docker compose up -d --build
```
Your site is live on `http://YOUR_SERVER_IP:8000` (put Nginx or Caddy in front for free HTTPS on your domain!).

### Without Docker:
```bash
sudo apt update && sudo apt install -y python3 python3-venv ffmpeg
chmod +x start.sh
./start.sh
```

---

## Option 4: Local Windows PC

Double-click **`start.bat`** — opens automatically at `http://127.0.0.1:8000`.

---

## Downloading Authorized Private Facebook / Instagram Videos

To download a private video that **your own account has permission to view**:
- **On Local PC:** Select `Chrome`, `Edge`, `Firefox`, or `Brave` in the **Session Cookies** dropdown under the URL bar.
- **On an Online Web Server:** Export your own `cookies.txt` (Netscape format) from your browser and click **`+ cookies.txt`** under the URL bar. Your cookie file is stored in a random temporary token and automatically deleted after 30 minutes (or immediately when you click `×`).
