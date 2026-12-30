from __future__ import annotations

import argparse
import asyncio
import io
import json
import mimetypes
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import uuid
import webbrowser
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import uvicorn
import yt_dlp
from curl_cffi import requests as cffi_requests
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from PIL import ExifTags, Image
from pydantic import BaseModel
from pypdf import PdfReader, PdfWriter
from yt_dlp.networking.impersonate import ImpersonateTarget

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
DOWNLOADS_DIR = BASE_DIR / "downloads"
DATA_DIR = BASE_DIR / "data"
CLEANED_DIR = DATA_DIR / "cleaned"
COOKIES_DIR = DATA_DIR / "tmp_cookies"
HISTORY_FILE = DATA_DIR / "history.json"

for _dir in (STATIC_DIR, DOWNLOADS_DIR, DATA_DIR, CLEANED_DIR, COOKIES_DIR):
    _dir.mkdir(parents=True, exist_ok=True)

ONLINE_MODE = (
    os.environ.get("SAVEGENIE_MODE", "").lower() in ("web", "online", "prod", "production")
    or os.environ.get("RENDER", "").lower() == "true"
    or bool(os.environ.get("RAILWAY_ENVIRONMENT"))
    or bool(os.environ.get("FLY_APP_NAME"))
)
FILE_TTL_MINUTES = int(os.environ.get("FILE_TTL_MINUTES", "45"))

HISTORY_LOCK = threading.Lock()
JOBS_LOCK = threading.Lock()
JOBS: dict[str, dict[str, Any]] = {}


def find_ffmpeg() -> str | None:
    path = shutil.which("ffmpeg")
    if path:
        return path
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        winget_root = Path(local_app) / "Microsoft" / "WinGet" / "Packages"
        if winget_root.exists():
            for match in winget_root.glob("**/ffmpeg.exe"):
                return str(match)
    return None


FFMPEG_PATH = find_ffmpeg()
FFMPEG_DIR = str(Path(FFMPEG_PATH).parent) if FFMPEG_PATH else None


def load_history() -> list[dict[str, Any]]:
    if ONLINE_MODE:
        return []
    with HISTORY_LOCK:
        if not HISTORY_FILE.exists():
            return []
        try:
            data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
            if isinstance(data, list):
                for item in data:
                    fname = item.get("filename")
                    item["file_exists"] = bool(fname and (DOWNLOADS_DIR / Path(fname).name).exists())
                return data
        except Exception:
            return []
        return []


def save_history(items: list[dict[str, Any]]) -> None:
    if ONLINE_MODE:
        return
    with HISTORY_LOCK:
        HISTORY_FILE.write_text(json.dumps(items[:60], indent=2), encoding="utf-8")


def append_history(entry: dict[str, Any]) -> None:
    if ONLINE_MODE:
        return
    items = load_history()
    items.insert(0, entry)
    save_history(items)


def validate_url(raw_url: str) -> str:
    url = raw_url.strip()
    if not url:
        raise HTTPException(status_code=400, detail="Please paste a video link first.")
    if not re.match(r"^https?://", url, re.IGNORECASE):
        url = "https://" + url
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc or "." not in parsed.netloc:
        raise HTTPException(status_code=400, detail="That does not look like a valid web URL.")
    return url


def sanitize_filename(name: str, max_len: int = 90) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "", name).strip(" .")
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned:
        cleaned = "video"
    return cleaned[:max_len].strip(" .") or "video"


def format_duration(seconds: Any) -> str:
    if seconds is None:
        return ""
    try:
        total = int(float(seconds))
    except (TypeError, ValueError):
        return ""
    if total < 0:
        return ""
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def format_bytes(num: Any) -> str | None:
    if not num:
        return None
    try:
        val = float(num)
    except (TypeError, ValueError):
        return None
    for unit in ("B", "KB", "MB", "GB"):
        if val < 1024 or unit == "GB":
            return f"{val:.1f} {unit}" if unit != "B" else f"{int(val)} B"
        val /= 1024
    return None


def cleanup_temp_files() -> None:
    now = time.time()
    # Always purge expired cleaned files & temporary cookie files
    for directory, max_age in ((CLEANED_DIR, 3600), (COOKIES_DIR, 1800)):
        if not directory.exists():
            continue
        for child in directory.iterdir():
            try:
                if now - child.stat().st_mtime > max_age:
                    if child.is_dir():
                        shutil.rmtree(child, ignore_errors=True)
                    else:
                        child.unlink(missing_ok=True)
            except Exception:
                pass
    # In online web-server mode, auto-clean old downloaded files so server disk never fills up
    if ONLINE_MODE and DOWNLOADS_DIR.exists():
        ttl = max(300, FILE_TTL_MINUTES * 60)
        for child in DOWNLOADS_DIR.iterdir():
            try:
                if child.is_file() and (now - child.stat().st_mtime > ttl):
                    child.unlink(missing_ok=True)
            except Exception:
                pass


def _resolve_cookie_file(cookie_token: str | None) -> str | None:
    if not cookie_token:
        return None
    safe_tok = re.sub(r"[^a-f0-9]", "", cookie_token)
    if not safe_tok:
        return None
    p = (COOKIES_DIR / f"{safe_tok}.txt").resolve()
    if p.parent == COOKIES_DIR.resolve() and p.exists():
        return str(p)
    return None


def build_format_options(info: dict[str, Any]) -> tuple[dict[str, list[dict[str, Any]]], str]:
    formats = info.get("formats") or []
    duration = info.get("duration") or 0
    extractor = str(info.get("extractor_key") or info.get("extractor") or "").lower()
    is_tiktok = "tiktok" in extractor

    best_audio_size = 0
    has_any_audio = False
    for f in formats:
        vcodec = f.get("vcodec")
        acodec = f.get("acodec")
        if vcodec == "none" and acodec != "none":
            has_any_audio = True
            sz = f.get("filesize") or f.get("filesize_approx") or 0
            if not sz and duration and f.get("abr"):
                sz = int(f["abr"] * 1000 / 8 * duration)
            best_audio_size = max(best_audio_size, sz)
        elif acodec not in (None, "none"):
            has_any_audio = True

    by_short_side: dict[int, dict[str, Any]] = {}
    has_any_video_stream = False
    for f in formats:
        vcodec = f.get("vcodec")
        acodec = f.get("acodec")
        ext = str(f.get("ext") or "").lower()
        note = str(f.get("format_note") or "").lower()
        fid = str(f.get("format_id") or "")

        # Skip storyboards / mhtml / pure audio / TikTok watermarked duplicates
        if ext in ("mhtml", "vtt", "srt", "jpg", "jpeg", "png", "webp"):
            continue
        if vcodec == "none":
            continue
        if is_tiktok and "watermark" in note:
            continue

        height = f.get("height")
        width = f.get("width")
        if not height:
            # Some sites (e.g. Pinterest/Tumblr/Facebook) omit height on a single direct mp4
            if vcodec not in (None, "none") or ext in ("mp4", "webm", "mov", "mkv"):
                has_any_video_stream = True
            continue

        has_any_video_stream = True
        height = int(height)
        width = int(width) if width else height
        short_side = min(width, height)
        if short_side < 144:
            continue

        is_mp4 = ext == "mp4"
        has_audio = acodec not in (None, "none")
        sz = f.get("filesize") or f.get("filesize_approx") or 0
        if not sz and duration and f.get("tbr"):
            sz = int(f["tbr"] * 1000 / 8 * duration)
        est_total = sz if has_audio else (sz + best_audio_size if sz else 0)
        fps = f.get("fps") or 0

        score = (1 if is_mp4 else 0, 1 if has_audio else 0, fps, f.get("tbr") or 0)
        existing = by_short_side.get(short_side)
        if not existing or score > existing["_score"]:
            by_short_side[short_side] = {
                "format_id": fid,
                "height": height,
                "short_side": short_side,
                "fps": int(round(fps)) if fps else None,
                "size_bytes": est_total or None,
                "size_label": format_bytes(est_total) if est_total else "Auto",
                "needs_merge": (not has_audio) and has_any_audio,
                "_score": score,
            }

    quality_labels = {
        2160: ("4K Ultra HD", "2160p"),
        1440: ("2K Quad HD", "1440p"),
        1080: ("Full HD", "1080p"),
        720: ("HD", "720p"),
        540: ("Clean SD", "540p"),
        480: ("SD", "480p"),
        360: ("Data Saver", "360p"),
        240: ("Low", "240p"),
    }

    video_options: list[dict[str, Any]] = []
    sorted_sides = sorted(by_short_side.keys(), reverse=True)
    seen_buckets: set[int] = set()
    for s in sorted_sides:
        bucket = s
        for std in (2160, 1440, 1080, 720, 540, 480, 360, 240):
            if abs(s - std) <= 36:
                bucket = std
                break
        if bucket in seen_buckets:
            continue
        seen_buckets.add(bucket)
        entry = by_short_side[s]
        if entry["needs_merge"] and not FFMPEG_PATH:
            continue
        tag, badge = quality_labels.get(bucket, ("HD" if bucket >= 720 else "Standard", f"{s}p"))
        video_options.append({
            "id": f"video-{entry['height']}",
            "mode": "video",
            "quality": str(entry["height"]),
            "format_id": entry["format_id"],
            "needs_merge": entry["needs_merge"],
            "label": f"{badge} MP4",
            "badge": tag,
            "fps": entry["fps"],
            "size": entry["size_label"],
            "ext": "MP4",
            "recommended": bucket == 1080 or (1080 not in sorted_sides and len(video_options) == 0),
        })
        if len(video_options) >= 6:
            break

    is_audio_only_site = (extractor in ("soundcloud", "bandcamp", "mixcloud", "audiomack")) or (
        not has_any_video_stream and has_any_audio
    )

    if not video_options and not is_audio_only_site:
        video_options.append({
            "id": "video-best",
            "mode": "video",
            "quality": "best",
            "format_id": "",
            "needs_merge": False,
            "label": "Best Quality MP4",
            "badge": "Best Available",
            "fps": None,
            "size": "Auto",
            "ext": "MP4",
            "recommended": True,
        })
    elif video_options and not any(opt["recommended"] for opt in video_options):
        video_options[0]["recommended"] = True

    audio_options: list[dict[str, Any]] = []
    if FFMPEG_PATH:
        est_320 = format_bytes(int(320 * 1000 / 8 * duration)) if duration else "Auto"
        est_192 = format_bytes(int(192 * 1000 / 8 * duration)) if duration else "Auto"
        audio_options.append({
            "id": "audio-mp3-320",
            "mode": "audio",
            "quality": "mp3-320",
            "format_id": "",
            "needs_merge": False,
            "label": "MP3 · 320 kbps",
            "badge": "Studio Audio",
            "size": est_320 or "Auto",
            "ext": "MP3",
            "recommended": True,
        })
        audio_options.append({
            "id": "audio-mp3-192",
            "mode": "audio",
            "quality": "mp3-192",
            "format_id": "",
            "needs_merge": False,
            "label": "MP3 · 192 kbps",
            "badge": "Balanced",
            "size": est_192 or "Auto",
            "ext": "MP3",
            "recommended": False,
        })
    audio_options.append({
        "id": "audio-m4a",
        "mode": "audio",
        "quality": "m4a",
        "format_id": "",
        "needs_merge": False,
        "label": "M4A · Original",
        "badge": "Fast Extract",
        "size": format_bytes(best_audio_size) if best_audio_size else "Auto",
        "ext": "M4A",
        "recommended": not FFMPEG_PATH,
    })

    extra_options: list[dict[str, Any]] = []
    if FFMPEG_PATH and not is_audio_only_site:
        extra_options.append({
            "id": "gif-clip",
            "mode": "gif",
            "quality": "gif",
            "format_id": "",
            "needs_merge": False,
            "label": "Animated GIF",
            "badge": "First 10s · 480p",
            "size": "Auto",
            "ext": "GIF",
            "recommended": False,
        })

    default_tab = "audio" if is_audio_only_site or not video_options else "video"
    return (
        {
            "video": video_options,
            "audio": audio_options,
            "extra": extra_options,
        },
        default_tab,
    )


ALLOWED_COOKIE_BROWSERS = {"chrome", "edge", "firefox", "brave", "opera", "vivaldi"}


def _is_tiktok_url(url: str) -> bool:
    host = urllib.parse.urlparse(url).netloc.lower()
    return any(h in host for h in ("tiktok.com", "tiktokv.com"))


def _fetch_tiktok_via_tikwm(url: str) -> dict[str, Any]:
    api_url = "https://www.tikwm.com/api/?" + urllib.parse.urlencode({"url": url, "hd": "1"})
    resp = cffi_requests.get(api_url, impersonate="chrome", timeout=18)
    resp.raise_for_status()
    payload = resp.json()
    if payload.get("code") != 0 or not payload.get("data"):
        raise ValueError(payload.get("msg") or "TikTok provider could not resolve this link.")
    d = payload["data"]

    def _abs(u: str | None) -> str | None:
        if not u:
            return None
        if u.startswith("//"):
            return "https:" + u
        if u.startswith("/"):
            return "https://www.tikwm.com" + u
        return u

    hd_url = _abs(d.get("hdplay"))
    sd_url = _abs(d.get("play"))
    wm_url = _abs(d.get("wmplay"))
    music_url = _abs(d.get("music"))
    cover = _abs(d.get("cover") or d.get("origin_cover"))
    author = d.get("author") or {}
    uploader = author.get("nickname") or author.get("unique_id") or "TikTok"
    title = (d.get("title") or "").strip() or f"TikTok Video by {uploader}"
    duration = d.get("duration")

    video_options: list[dict[str, Any]] = []
    if hd_url:
        video_options.append({
            "id": "tiktok-hd",
            "mode": "video",
            "quality": "tikwm-hd",
            "format_id": "",
            "needs_merge": False,
            "label": "HD MP4 (No Watermark)",
            "badge": "Best HD",
            "fps": None,
            "size": format_bytes(d.get("hd_size")) or "Auto",
            "ext": "MP4",
            "recommended": True,
            "direct_url": hd_url,
        })
    if sd_url:
        video_options.append({
            "id": "tiktok-sd",
            "mode": "video",
            "quality": "tikwm-sd",
            "format_id": "",
            "needs_merge": False,
            "label": "Standard H.264 MP4",
            "badge": "No Watermark · Universal",
            "fps": None,
            "size": format_bytes(d.get("size")) or "Auto",
            "ext": "MP4",
            "recommended": not hd_url,
            "direct_url": sd_url,
        })
    if not video_options and wm_url:
        video_options.append({
            "id": "tiktok-wm",
            "mode": "video",
            "quality": "tikwm-wm",
            "format_id": "",
            "needs_merge": False,
            "label": "MP4 Video",
            "badge": "Standard",
            "fps": None,
            "size": format_bytes(d.get("wm_size")) or "Auto",
            "ext": "MP4",
            "recommended": True,
            "direct_url": wm_url,
        })

    audio_options: list[dict[str, Any]] = []
    if music_url:
        audio_options.append({
            "id": "tiktok-mp3",
            "mode": "audio",
            "quality": "tikwm-music",
            "format_id": "",
            "needs_merge": False,
            "label": "MP3 · Original Sound",
            "badge": "Direct Audio",
            "size": "Auto",
            "ext": "MP3",
            "recommended": True,
            "direct_url": music_url,
        })
    elif FFMPEG_PATH and (hd_url or sd_url):
        audio_options.append({
            "id": "tiktok-mp3-extract",
            "mode": "audio",
            "quality": "tikwm-mp3-extract",
            "format_id": "",
            "needs_merge": False,
            "label": "MP3 · 192 kbps",
            "badge": "FFmpeg Extract",
            "size": "Auto",
            "ext": "MP3",
            "recommended": True,
            "direct_url": hd_url or sd_url,
        })

    extra_options: list[dict[str, Any]] = []
    if FFMPEG_PATH and (sd_url or hd_url):
        extra_options.append({
            "id": "tiktok-gif",
            "mode": "gif",
            "quality": "tikwm-gif",
            "format_id": "",
            "needs_merge": False,
            "label": "Animated GIF",
            "badge": "First 10s · 480p",
            "size": "Auto",
            "ext": "GIF",
            "recommended": False,
            "direct_url": sd_url or hd_url,
        })

    return {
        "url": url,
        "title": title,
        "thumbnail": cover,
        "uploader": uploader,
        "platform": "TikTok",
        "duration": duration,
        "duration_string": format_duration(duration),
        "view_count": d.get("play_count"),
        "is_live": False,
        "default_tab": "video",
        "options": {
            "video": video_options,
            "audio": audio_options,
            "extra": extra_options,
        },
        "_tikwm": {
            "hd": hd_url,
            "sd": sd_url,
            "wm": wm_url,
            "music": music_url,
        },
    }


def _download_direct_stream(job_id: str, stream_url: str, dest_path: Path) -> None:
    start_ts = time.time()
    downloaded = 0
    resp = cffi_requests.get(
        stream_url,
        impersonate="chrome",
        headers={"Referer": "https://www.tiktok.com/"},
        stream=True,
        timeout=30,
    )
    resp.raise_for_status()
    total = int(resp.headers.get("Content-Length") or 0)
    with dest_path.open("wb") as fh:
        for chunk in resp.iter_content(chunk_size=128 * 1024):
            if not chunk:
                continue
            fh.write(chunk)
            downloaded += len(chunk)
            elapsed = max(0.05, time.time() - start_ts)
            speed = downloaded / elapsed
            pct = round((downloaded / total) * 100, 1) if total > 0 else 50.0
            eta = int((total - downloaded) / speed) if total > 0 and speed > 0 else None
            _update_job(
                job_id,
                status="downloading",
                percent=min(pct, 96.0),
                speed=f"{format_bytes(speed)}/s" if speed else "",
                eta=format_duration(eta) if eta is not None else "",
                message=f"Downloading… {pct:.0f}%" if total > 0 else f"Downloading… {format_bytes(downloaded)}",
            )


def _build_impersonate_plan(url: str) -> list[str | None]:
    lower = url.lower()
    if any(
        host in lower
        for host in (
            "tiktok.com",
            "tiktokv.com",
            "instagram.com",
            "facebook.com",
            "fb.watch",
            "dailymotion.com",
            "dai.ly",
            "vimeo.com",
            "pinterest.",
            "pin.it",
            "tumblr.com",
        )
    ):
        return ["chrome", "safari", None]
    return [None, "chrome"]


def _apply_common_ydl_opts(
    opts: dict[str, Any],
    target: str | None,
    cookies_browser: str | None,
    cookie_token: str | None = None,
) -> dict[str, Any]:
    out = dict(opts)
    if target:
        try:
            out["impersonate"] = ImpersonateTarget.from_str(target)
        except Exception:
            pass
    cookie_file = _resolve_cookie_file(cookie_token)
    if cookie_file:
        out["cookiefile"] = cookie_file
    elif not ONLINE_MODE and cookies_browser and cookies_browser.lower() in ALLOWED_COOKIE_BROWSERS:
        out["cookiesfrombrowser"] = (cookies_browser.lower(),)
    return out


def extract_media_info(
    url: str,
    cookies_browser: str | None = None,
    cookie_token: str | None = None,
) -> dict[str, Any]:
    cleanup_temp_files()
    base_opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "skip_download": True,
        "extract_flat": False,
        "socket_timeout": 25,
    }
    if FFMPEG_DIR:
        base_opts["ffmpeg_location"] = FFMPEG_DIR

    info = None
    last_exc: Exception | None = None
    plan = _build_impersonate_plan(url)
    for idx, target in enumerate(plan):
        ydl_opts = _apply_common_ydl_opts(base_opts, target, cookies_browser, cookie_token)
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=False)
                if info:
                    break
        except Exception as exc:
            last_exc = exc
            msg = str(exc)
            if idx < len(plan) - 1 and any(
                code in msg
                for code in ("403", "429", "Forbidden", "Unable to download webpage", "timed out", "HTTP Error")
            ):
                time.sleep(0.45)
                continue
            break

    if not info:
        if _is_tiktok_url(url):
            tik_res = _fetch_tiktok_via_tikwm(url)
            tik_res.pop("_tikwm", None)
            return tik_res
        if last_exc:
            raise last_exc
        raise ValueError("Could not extract media info from this link.")

    if info.get("_type") == "playlist" and info.get("entries"):
        info = next((e for e in info["entries"] if e), info)

    options, default_tab = build_format_options(info)
    platform = info.get("extractor_key") or info.get("extractor") or "Web"
    thumbnail = info.get("thumbnail")
    if not thumbnail and info.get("thumbnails"):
        thumbnail = info["thumbnails"][-1].get("url")

    return {
        "url": info.get("webpage_url") or url,
        "title": info.get("title") or "Untitled Media",
        "thumbnail": thumbnail,
        "uploader": info.get("uploader") or info.get("channel") or platform,
        "platform": platform,
        "duration": info.get("duration"),
        "duration_string": format_duration(info.get("duration")) or info.get("duration_string") or "",
        "view_count": info.get("view_count"),
        "is_live": bool(info.get("is_live")),
        "default_tab": default_tab,
        "options": options,
    }


def _update_job(job_id: str, **updates: Any) -> None:
    with JOBS_LOCK:
        if job_id in JOBS:
            JOBS[job_id].update(updates)


def _build_format_selector(req: "DownloadRequest") -> str:
    mode = req.mode
    quality = req.quality
    fid = (req.format_id or "").strip()
    is_tiktok = _is_tiktok_url(req.url)
    no_wm = "[format_note!?*='watermark']" if is_tiktok else ""

    if mode == "audio":
        if quality == "m4a":
            return "bestaudio[ext=m4a]/bestaudio/best"
        return "bestaudio/best"

    if mode == "gif":
        return "bestvideo[height<=480]+bestaudio/best[height<=480]/bestvideo*+bestaudio/best"

    # Video MP4: prefer exact inspected format_id first, with universal safe fallbacks
    parts: list[str] = []
    if fid:
        if req.needs_merge and FFMPEG_PATH:
            parts.append(f"{fid}+bestaudio/{fid}")
        else:
            parts.append(fid)

    if quality.isdigit():
        h = int(quality)
        if FFMPEG_PATH:
            parts.extend([
                f"bestvideo[height<={h}]{no_wm}[ext=mp4]+bestaudio[ext=m4a]",
                f"bestvideo[height<={h}]{no_wm}+bestaudio",
                f"best[height<={h}]{no_wm}[ext=mp4]",
                f"best[height<={h}]{no_wm}",
                f"bestvideo*[height<={h}]+bestaudio",
                f"best[height<={h}]",
            ])
        else:
            parts.extend([
                f"best[height<={h}]{no_wm}[ext=mp4]",
                f"best[height<={h}]",
            ])
    else:
        if FFMPEG_PATH:
            parts.extend([
                f"bestvideo{no_wm}[ext=mp4]+bestaudio[ext=m4a]",
                f"bestvideo{no_wm}+bestaudio",
                f"best{no_wm}[ext=mp4]",
            ])
        else:
            parts.append(f"best{no_wm}[ext=mp4]")

    # Universal last-resort fallbacks so "Requested format is not available" never occurs
    if FFMPEG_PATH:
        parts.append("bestvideo*+bestaudio/best")
    else:
        parts.append("best")

    return "/".join(parts)


def _run_download_job(job_id: str, req: "DownloadRequest") -> None:
    cleanup_temp_files()
    _update_job(job_id, status="starting", message="Connecting to source…", percent=2)
    safe_base = sanitize_filename(req.title or "savegenie-video")
    short_tag = job_id[:6]
    job_stage = DATA_DIR / "tmp_jobs" / job_id
    job_stage.mkdir(parents=True, exist_ok=True)
    outtmpl = str(job_stage / f"{safe_base} [{short_tag}].%(ext)s")

    def progress_hook(d: dict[str, Any]) -> None:
        st = d.get("status")
        if st == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            downloaded = d.get("downloaded_bytes") or 0
            pct = round((downloaded / total) * 100, 1) if total > 0 else 0
            speed = d.get("speed")
            speed_str = f"{format_bytes(speed)}/s" if speed else ""
            eta = d.get("eta")
            eta_str = format_duration(eta) if eta is not None else ""
            _update_job(
                job_id,
                status="downloading",
                percent=min(pct, 96.0),
                speed=speed_str,
                eta=eta_str,
                message=f"Downloading… {pct:.0f}%" if total > 0 else "Downloading stream…",
            )
        elif st == "finished":
            _update_job(
                job_id,
                status="processing",
                percent=97.0,
                speed="",
                eta="",
                message="Finalizing & merging with FFmpeg…" if FFMPEG_PATH else "Finalizing file…",
            )

    def postprocessor_hook(d: dict[str, Any]) -> None:
        if d.get("status") == "started":
            _update_job(
                job_id,
                status="processing",
                percent=98.0,
                message="Merging streams & converting…",
            )

    ydl_opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "outtmpl": outtmpl,
        "progress_hooks": [progress_hook],
        "postprocessor_hooks": [postprocessor_hook],
        "retries": 3,
        "fragment_retries": 3,
        "socket_timeout": 25,
        "format": _build_format_selector(req),
    }
    if FFMPEG_DIR:
        ydl_opts["ffmpeg_location"] = FFMPEG_DIR

    mode = req.mode
    quality = req.quality

    if mode == "audio":
        if quality in ("mp3-320", "mp3-192") and FFMPEG_PATH:
            bitrate = "320" if quality == "mp3-320" else "192"
            ydl_opts["postprocessors"] = [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": bitrate,
                }
            ]
        elif FFMPEG_PATH:
            ydl_opts["postprocessors"] = [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "m4a",
                }
            ]
    elif FFMPEG_PATH:
        ydl_opts["merge_output_format"] = "mp4"

    try:
        resolved_title = req.title or "Downloaded Media"
        resolved_platform = req.platform or "Web"
        src_file: Path | None = None

        direct_stream = req.direct_url
        if not direct_stream and req.quality.startswith("tikwm-"):
            tik_data = _fetch_tiktok_via_tikwm(req.url)
            resolved_title = tik_data.get("title") or resolved_title
            resolved_platform = "TikTok"
            tmap = tik_data.get("_tikwm") or {}
            if req.quality == "tikwm-hd":
                direct_stream = tmap.get("hd") or tmap.get("sd")
            elif req.quality == "tikwm-sd":
                direct_stream = tmap.get("sd") or tmap.get("hd")
            elif req.quality == "tikwm-music":
                direct_stream = tmap.get("music")
            else:
                direct_stream = tmap.get("hd") or tmap.get("sd")

        if direct_stream:
            ext = ".mp3" if (mode == "audio" and req.quality == "tikwm-music") else ".mp4"
            raw_dest = job_stage / f"{safe_base} [{short_tag}]{ext}"
            _download_direct_stream(job_id, direct_stream, raw_dest)
            src_file = raw_dest
            if mode == "audio" and ext != ".mp3" and FFMPEG_PATH:
                _update_job(job_id, status="processing", percent=98.0, message="Extracting MP3 audio with FFmpeg…")
                mp3_out = job_stage / f"{safe_base} [{short_tag}].mp3"
                subprocess.run(
                    [FFMPEG_PATH, "-y", "-i", str(raw_dest), "-vn", "-b:a", "192k", str(mp3_out)],
                    capture_output=True,
                    check=True,
                    timeout=120,
                )
                src_file = mp3_out
        else:
            info = None
            plan = _build_impersonate_plan(req.url)
            last_exc: Exception | None = None
            for idx, target in enumerate(plan):
                attempt_opts = _apply_common_ydl_opts(ydl_opts, target, req.cookies_browser, req.cookie_token)
                try:
                    with yt_dlp.YoutubeDL(attempt_opts) as ydl:
                        info = ydl.extract_info(req.url, download=True)
                    last_exc = None
                    break
                except Exception as exc:
                    last_exc = exc
                    msg = str(exc)
                    # If specific format selector failed, immediately retry with universal best format
                    if "Requested format is not available" in msg:
                        _update_job(job_id, status="starting", message="Selecting best compatible stream…", percent=4)
                        fallback_opts = dict(attempt_opts)
                        fallback_opts["format"] = "bestaudio/best" if mode == "audio" else ("bestvideo*+bestaudio/best" if FFMPEG_PATH else "best")
                        try:
                            with yt_dlp.YoutubeDL(fallback_opts) as ydl:
                                info = ydl.extract_info(req.url, download=True)
                            last_exc = None
                            break
                        except Exception as exc2:
                            last_exc = exc2
                            msg = str(exc2)

                    if idx < len(plan) - 1 and any(
                        code in msg
                        for code in ("403", "429", "Forbidden", "Unable to download webpage", "timed out", "HTTP Error")
                    ):
                        _update_job(job_id, status="starting", message=f"Retrying connection ({idx + 2}/{len(plan)})…", percent=3)
                        time.sleep(0.5)
                        continue
                    break

            if last_exc:
                if _is_tiktok_url(req.url):
                    _update_job(job_id, status="starting", message="Switching to TikTok HD mirror…", percent=5)
                    tik_data = _fetch_tiktok_via_tikwm(req.url)
                    resolved_title = tik_data.get("title") or resolved_title
                    resolved_platform = "TikTok"
                    tmap = tik_data.get("_tikwm") or {}
                    fallback_url = tmap.get("music") if mode == "audio" else (tmap.get("hd") or tmap.get("sd") or tmap.get("wm"))
                    if not fallback_url:
                        raise last_exc
                    ext = ".mp3" if (mode == "audio" and tmap.get("music")) else ".mp4"
                    raw_dest = job_stage / f"{safe_base} [{short_tag}]{ext}"
                    _download_direct_stream(job_id, fallback_url, raw_dest)
                    src_file = raw_dest
                else:
                    raise last_exc
            else:
                resolved_title = (info.get("title") if isinstance(info, dict) else None) or resolved_title
                resolved_platform = (info.get("extractor_key") if isinstance(info, dict) else None) or resolved_platform
                produced = [p for p in job_stage.iterdir() if p.is_file() and not p.name.endswith(".part")]
                if not produced:
                    raise RuntimeError("Download finished but no output file was created.")
                src_file = max(produced, key=lambda p: p.stat().st_size)

        if not src_file or not src_file.exists():
            raise RuntimeError("Download finished but no output file was created.")

        if mode == "gif" and FFMPEG_PATH:
            _update_job(job_id, status="processing", percent=98.5, message="Encoding animated GIF with FFmpeg…")
            gif_out = job_stage / f"{safe_base} [{short_tag}].gif"
            cmd = [
                FFMPEG_PATH,
                "-y",
                "-t",
                "10",
                "-i",
                str(src_file),
                "-vf",
                "fps=12,scale=480:-1:flags=lanczos,split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse",
                "-loop",
                "0",
                str(gif_out),
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            if res.returncode != 0 or not gif_out.exists():
                raise RuntimeError("FFmpeg failed to create GIF.")
            src_file = gif_out

        final_name = src_file.name
        final_path = DOWNLOADS_DIR / final_name
        if final_path.exists():
            final_name = f"{src_file.stem}-{int(time.time())}{src_file.suffix}"
            final_path = DOWNLOADS_DIR / final_name
        shutil.move(str(src_file), str(final_path))
        file_size = final_path.stat().st_size

        download_url = f"/api/files/{urllib.parse.quote(final_name)}"
        history_item = {
            "id": job_id,
            "title": resolved_title,
            "platform": resolved_platform,
            "url": req.url,
            "thumbnail": req.thumbnail,
            "mode": mode,
            "quality": quality,
            "label": req.label or f"{mode.upper()} ({quality})",
            "filename": final_name,
            "filesize": file_size,
            "filesize_label": format_bytes(file_size) or "",
            "download_url": download_url,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "file_exists": True,
        }
        append_history(history_item)

        _update_job(
            job_id,
            status="completed",
            percent=100.0,
            speed="",
            eta="",
            message="Ready to save!",
            filename=final_name,
            filesize=file_size,
            filesize_label=format_bytes(file_size) or "",
            download_url=download_url,
            saved_path=str(final_path),
            history_item=history_item,
        )
    except Exception as exc:
        err_msg = re.sub(r"\x1b\[[0-9;]*m", "", str(exc)).strip()
        if "Private video" in err_msg or "Sign in" in err_msg or "login" in err_msg.lower() or "cookies" in err_msg.lower():
            err_msg = "This video requires an authorized account session. Select your logged-in browser (local) or upload your cookies.txt file."
        elif len(err_msg) > 260:
            err_msg = err_msg[:260] + "…"
        _update_job(
            job_id,
            status="error",
            message=err_msg or "Download failed.",
            error=err_msg or "Download failed.",
        )
    finally:
        shutil.rmtree(job_stage, ignore_errors=True)


class InspectRequest(BaseModel):
    url: str
    cookies_browser: str | None = None
    cookie_token: str | None = None


class DownloadRequest(BaseModel):
    url: str
    mode: str = "video"
    quality: str = "best"
    format_id: str = ""
    needs_merge: bool = False
    label: str = ""
    title: str = ""
    thumbnail: str | None = None
    platform: str = ""
    cookies_browser: str | None = None
    cookie_token: str | None = None
    direct_url: str | None = None


app = FastAPI(title="SaveGenie", version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", response_class=HTMLResponse)
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "online_mode": ONLINE_MODE,
        "ffmpeg": bool(FFMPEG_PATH),
        "yt_dlp_version": yt_dlp.version.__version__,
        "downloads_dir": None if ONLINE_MODE else str(DOWNLOADS_DIR),
    }


@app.post("/api/cookies/upload")
async def upload_cookies_file(file: UploadFile = File(...)) -> dict[str, Any]:
    cleanup_temp_files()
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Cookies file is empty.")
    if len(raw) > 2 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Cookies file is too large (max 2 MB).")
    text = raw.decode("utf-8", errors="ignore")
    if "\t" not in text and "Netscape" not in text:
        raise HTTPException(status_code=400, detail="Please upload a standard Netscape cookies.txt file.")
    token = uuid.uuid4().hex[:16]
    (COOKIES_DIR / f"{token}.txt").write_bytes(raw)
    return {"cookie_token": token, "filename": file.filename or "cookies.txt"}


@app.delete("/api/cookies/{token}")
async def delete_cookies_file(token: str) -> dict[str, Any]:
    p = _resolve_cookie_file(token)
    if p:
        Path(p).unlink(missing_ok=True)
    return {"ok": True}


@app.post("/api/inspect")
async def inspect_url(payload: InspectRequest) -> dict[str, Any]:
    url = validate_url(payload.url)
    try:
        result = await asyncio.to_thread(extract_media_info, url, payload.cookies_browser, payload.cookie_token)
        return result
    except HTTPException:
        raise
    except Exception as exc:
        msg = re.sub(r"\x1b\[[0-9;]*m", "", str(exc)).strip()
        if "Unsupported URL" in msg:
            msg = "This link isn't supported yet or doesn't contain a downloadable video."
        elif "Private video" in msg or "Sign in" in msg or "login" in msg.lower() or "registered users" in msg.lower():
            msg = "This video is private or requires login. To download a video your account has access to, select your browser (local) or upload your cookies.txt file."
        elif "403" in msg or "Forbidden" in msg:
            msg = "Source returned HTTP 403 Forbidden. Try again, or provide your own session cookies (browser or cookies.txt)."
        elif len(msg) > 240:
            msg = msg[:240] + "…"
        raise HTTPException(status_code=422, detail=msg or "Could not inspect this URL.")


@app.post("/api/download")
async def start_download(payload: DownloadRequest) -> dict[str, Any]:
    payload.url = validate_url(payload.url)
    job_id = uuid.uuid4().hex[:12]
    with JOBS_LOCK:
        JOBS[job_id] = {
            "job_id": job_id,
            "status": "queued",
            "percent": 0.0,
            "speed": "",
            "eta": "",
            "message": "Starting download…",
            "filename": None,
            "filesize": None,
            "filesize_label": None,
            "download_url": None,
            "error": None,
        }
    t = threading.Thread(target=_run_download_job, args=(job_id, payload), daemon=True)
    t.start()
    return {"job_id": job_id}


@app.get("/api/jobs/{job_id}")
async def get_job(job_id: str) -> dict[str, Any]:
    with JOBS_LOCK:
        job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Download job not found.")
    return job


@app.get("/api/files/{filename}")
async def serve_downloaded_file(filename: str) -> FileResponse:
    safe_name = Path(filename).name
    target = (DOWNLOADS_DIR / safe_name).resolve()
    if target.parent != DOWNLOADS_DIR.resolve() or not target.exists():
        raise HTTPException(status_code=404, detail="File expired or not found.")
    media_type, _ = mimetypes.guess_type(str(target))
    return FileResponse(
        path=target,
        filename=safe_name,
        media_type=media_type or "application/octet-stream",
    )


@app.get("/api/history")
async def get_history() -> dict[str, Any]:
    return {"items": load_history(), "online_mode": ONLINE_MODE}


@app.delete("/api/history")
async def clear_history() -> dict[str, Any]:
    save_history([])
    return {"ok": True}


@app.delete("/api/history/{item_id}")
async def delete_history_item(item_id: str) -> dict[str, Any]:
    items = [item for item in load_history() if item.get("id") != item_id]
    save_history(items)
    return {"ok": True}


@app.post("/api/open-downloads")
async def open_downloads_folder() -> dict[str, Any]:
    if ONLINE_MODE:
        raise HTTPException(status_code=400, detail="Not available in online web server mode.")
    try:
        DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            os.startfile(str(DOWNLOADS_DIR))  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(DOWNLOADS_DIR)])
        return {"ok": True, "path": str(DOWNLOADS_DIR)}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Could not open folder: {exc}")


def _extract_and_strip_metadata(raw_bytes: bytes, orig_filename: str) -> dict[str, Any]:
    cleanup_temp_files()
    ext = Path(orig_filename).suffix.lower()
    stem = sanitize_filename(Path(orig_filename).stem, max_len=70)
    before_tags: list[dict[str, str]] = []
    out_bytes: bytes
    cleaned_ext = ext or ".bin"

    if ext in (".jpg", ".jpeg", ".png", ".webp", ".tiff", ".tif", ".bmp"):
        with Image.open(io.BytesIO(raw_bytes)) as img:
            exif = img.getexif()
            if exif:
                for tag_id, value in exif.items():
                    tag_name = str(ExifTags.TAGS.get(tag_id, f"EXIF_{tag_id}"))
                    val_str = str(value)
                    if len(val_str) > 90:
                        val_str = val_str[:87] + "…"
                    before_tags.append({"key": tag_name, "value": val_str})
                try:
                    gps_ifd = exif.get_ifd(0x8825)
                    if gps_ifd:
                        before_tags.append({"key": "GPS Coordinates", "value": f"{len(gps_ifd)} location tags present"})
                except Exception:
                    pass

            for k, v in (img.info or {}).items():
                if k in ("exif",):
                    continue
                if k == "icc_profile":
                    before_tags.append({"key": "ICC Profile", "value": f"{len(v)} bytes"})
                elif isinstance(v, (str, int, float)):
                    s = str(v)
                    before_tags.append({"key": str(k), "value": s[:87] + ("…" if len(s) > 87 else "")})
                elif isinstance(v, bytes):
                    before_tags.append({"key": str(k), "value": f"{len(v)} bytes binary block"})

            fmt = (img.format or "").upper()
            if ext in (".jpg", ".jpeg") or fmt == "JPEG":
                clean_img = img.convert("RGB")
                buf = io.BytesIO()
                clean_img.save(buf, format="JPEG", quality=94, optimize=True)
                out_bytes = buf.getvalue()
                cleaned_ext = ".jpg"
            elif ext == ".png" or fmt == "PNG":
                clean_img = img.copy()
                buf = io.BytesIO()
                clean_img.save(buf, format="PNG", optimize=True)
                out_bytes = buf.getvalue()
                cleaned_ext = ".png"
            elif ext == ".webp" or fmt == "WEBP":
                clean_img = img.copy()
                buf = io.BytesIO()
                clean_img.save(buf, format="WEBP", quality=92)
                out_bytes = buf.getvalue()
                cleaned_ext = ".webp"
            else:
                clean_img = img.convert("RGB")
                buf = io.BytesIO()
                clean_img.save(buf, format="PNG")
                out_bytes = buf.getvalue()
                cleaned_ext = ".png"

    elif ext == ".pdf":
        reader = PdfReader(io.BytesIO(raw_bytes))
        meta = reader.metadata or {}
        for k, v in meta.items():
            key_clean = str(k).lstrip("/")
            val_str = str(v)
            if val_str:
                before_tags.append({"key": key_clean, "value": val_str[:90]})
        writer = PdfWriter()
        for page in reader.pages:
            writer.add_page(page)
        writer.add_metadata({})
        buf = io.BytesIO()
        writer.write(buf)
        out_bytes = buf.getvalue()
        cleaned_ext = ".pdf"
    else:
        raise HTTPException(
            status_code=400,
            detail="Unsupported file type. Upload a JPG, PNG, WebP, TIFF, BMP, or PDF file.",
        )

    token = uuid.uuid4().hex[:12]
    out_dir = CLEANED_DIR / token
    out_dir.mkdir(parents=True, exist_ok=True)
    cleaned_name = f"{stem}_clean{cleaned_ext}"
    (out_dir / cleaned_name).write_bytes(out_bytes)

    orig_size = len(raw_bytes)
    new_size = len(out_bytes)

    return {
        "original_name": orig_filename,
        "cleaned_name": cleaned_name,
        "original_size": orig_size,
        "original_size_label": format_bytes(orig_size),
        "cleaned_size": new_size,
        "cleaned_size_label": format_bytes(new_size),
        "saved_bytes": max(0, orig_size - new_size),
        "saved_label": format_bytes(max(0, orig_size - new_size)) if orig_size > new_size else "0 B",
        "removed_count": len(before_tags),
        "before_tags": before_tags[:16],
        "download_url": f"/api/cleaned/{token}/{urllib.parse.quote(cleaned_name)}",
    }


@app.post("/api/strip-metadata")
async def strip_metadata(file: UploadFile = File(...)) -> dict[str, Any]:
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(raw) > 50 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File exceeds 50 MB limit.")
    return await asyncio.to_thread(_extract_and_strip_metadata, raw, file.filename or "file")


@app.get("/api/cleaned/{token}/{filename}")
async def download_cleaned(token: str, filename: str) -> FileResponse:
    safe_token = re.sub(r"[^a-f0-9]", "", token)
    safe_name = Path(filename).name
    target = (CLEANED_DIR / safe_token / safe_name).resolve()
    if CLEANED_DIR.resolve() not in target.parents or not target.exists():
        raise HTTPException(status_code=404, detail="Cleaned file expired or not found.")
    media_type, _ = mimetypes.guess_type(str(target))
    return FileResponse(
        path=target,
        filename=safe_name,
        media_type=media_type or "application/octet-stream",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="SaveGenie Server")
    parser.add_argument("--host", default=os.environ.get("HOST", "0.0.0.0" if ONLINE_MODE else "127.0.0.1"), help="Host interface to bind")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")), help="Port to listen on")
    parser.add_argument("--open", action="store_true", help="Automatically open SaveGenie in your default browser")
    args = parser.parse_args()

    mode_label = "ONLINE WEB SERVER" if ONLINE_MODE else "LOCALHOST"
    url = f"http://{'127.0.0.1' if args.host == '0.0.0.0' else args.host}:{args.port}"
    print("\n  ==============================================")
    print(f"   SaveGenie ({mode_label}) is starting...")
    print(f"   URL       : {url}")
    print(f"   FFmpeg    : {'Detected' if FFMPEG_PATH else 'Not found (basic MP4/M4A only)'}")
    print("  ==============================================\n")

    if args.open and not ONLINE_MODE:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()

    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
