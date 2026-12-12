"""Multi-platform video URL normalization, metadata extraction, upload fallback, and speech-to-text."""

from __future__ import annotations

import base64
import hashlib
import ipaddress
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, urlparse

import requests
from bs4 import BeautifulSoup
import yt_dlp

from app.config import GEMINI_API_KEY, MAX_UPLOAD_MB, MAX_VIDEO_DURATION_SEC, UPLOAD_DIR

YOUTUBE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,20}$")

ALLOWED_UPLOAD_MIME = {
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".mov": "video/quicktime",
    ".mkv": "video/x-matroska",
    ".avi": "video/x-msvideo",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
    ".ogg": "audio/ogg",
    ".srt": "text/plain",
    ".vtt": "text/vtt",
    ".txt": "text/plain",
}


def _is_private_host(hostname: str) -> bool:
    """Reject localhost and private IP ranges to prevent SSRF."""
    lowered = hostname.lower()
    if lowered in {"localhost", "127.0.0.1", "0.0.0.0", "::1"} or lowered.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(lowered)
        return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
    except ValueError:
        return False


def normalize_video_url(raw_url: str) -> tuple[str, str, Optional[str]]:
    """Validate URL and return (normalized_url, platform_name, optional_video_id)."""
    cleaned = raw_url.strip()
    if not cleaned.startswith(("http://", "https://")):
        cleaned = "https://" + cleaned

    parsed = urlparse(cleaned)
    if not parsed.netloc:
        raise ValueError("Please enter a valid video URL (e.g., https://youtube.com/shorts/...).")

    hostname = (parsed.hostname or "").lower()
    if _is_private_host(hostname):
        raise ValueError("Local or private network URLs are not permitted.")

    if "youtu.be" in hostname:
        vid = parsed.path.strip("/").split("/")[0]
        if vid and YOUTUBE_ID_RE.match(vid):
            return f"https://www.youtube.com/watch?v={vid}", "YouTube", vid

    if "youtube.com" in hostname:
        if parsed.path.startswith(("/shorts/", "/live/")):
            parts = [p for p in parsed.path.split("/") if p]
            if len(parts) >= 2 and YOUTUBE_ID_RE.match(parts[1]):
                platform = "YouTube Shorts" if parsed.path.startswith("/shorts/") else "YouTube"
                return f"https://www.youtube.com/watch?v={parts[1]}", platform, parts[1]
        qs = parse_qs(parsed.query)
        if "v" in qs and YOUTUBE_ID_RE.match(qs["v"][0]):
            return f"https://www.youtube.com/watch?v={qs['v'][0]}", "YouTube", qs["v"][0]
        return f"https://www.youtube.com{parsed.path}", "YouTube", None

    if "instagram.com" in hostname:
        clean_path = parsed.path.rstrip("/")
        platform = "Instagram Reels" if "/reel" in clean_path else "Instagram"
        return f"https://www.instagram.com{clean_path}", platform, None

    if "tiktok.com" in hostname:
        return f"https://www.tiktok.com{parsed.path.rstrip('/')}", "TikTok", None

    if "x.com" in hostname or "twitter.com" in hostname:
        return f"https://x.com{parsed.path.rstrip('/')}", "X (Twitter)", None

    return f"{parsed.scheme}://{parsed.netloc}{parsed.path}".rstrip("/"), "Web Video", None


def _format_ts(seconds: float) -> str:
    sec = max(0, int(seconds))
    return f"{sec // 60}:{sec % 60:02d}"


def _fetch_youtube_transcript(video_id: str) -> str:
    """Attempt to retrieve timestamped captions for a YouTube video via youtube-transcript-api."""
    try:
        from youtube_transcript_api import YouTubeTranscriptApi

        if hasattr(YouTubeTranscriptApi, "get_transcript"):
            entries = YouTubeTranscriptApi.get_transcript(video_id, languages=["en", "en-IN", "hi"])
            lines = []
            for item in entries:
                txt = (item.get("text") or "").strip()
                if txt:
                    ts = _format_ts(float(item.get("start", 0)))
                    lines.append(f"[{ts}] {txt}")
            return " ".join(lines).strip()

        api = YouTubeTranscriptApi()
        try:
            fetched = api.fetch(video_id, languages=["en", "en-US", "en-GB", "en-IN", "hi"])
        except Exception:
            transcript_list = api.list(video_id)
            first_transcript = next(iter(transcript_list), None)
            if first_transcript is None:
                return ""
            fetched = first_transcript.fetch()
        parts = []
        for snippet in fetched:
            text = getattr(snippet, "text", None) or (snippet.get("text") if isinstance(snippet, dict) else "")
            start = getattr(snippet, "start", None) or (snippet.get("start", 0) if isinstance(snippet, dict) else 0)
            if text:
                parts.append(f"[{_format_ts(float(start))}] {text.strip()}")
        return " ".join(parts).strip()
    except Exception:
        return ""


def _fetch_ytdlp_metadata(url: str) -> dict:
    """Use yt-dlp in metadata-only mode to fetch title, creator, thumbnail, and description."""
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "socket_timeout": 8,
        "extract_flat": False,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            if not isinstance(info, dict):
                return {}
            return {
                "title": info.get("title") or "",
                "creator": info.get("uploader") or info.get("channel") or "",
                "thumbnail_url": info.get("thumbnail"),
                "duration_sec": info.get("duration"),
                "description": info.get("description") or "",
            }
    except Exception:
        return {}


def _fetch_opengraph_metadata(url: str) -> dict:
    """Fallback HTML OpenGraph metadata parser when yt-dlp is blocked or offline."""
    try:
        resp = requests.get(
            url,
            timeout=6,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36"
                )
            },
        )
        if resp.status_code >= 400:
            return {}
        soup = BeautifulSoup(resp.text, "html.parser")

        def meta(prop: str) -> str:
            tag = soup.find("meta", property=prop) or soup.find("meta", attrs={"name": prop})
            return (tag.get("content") or "").strip() if tag else ""

        title = meta("og:title") or (soup.title.string.strip() if soup.title and soup.title.string else "")
        desc = meta("og:description") or meta("description")
        image = meta("og:image")
        return {
            "title": title,
            "creator": meta("author") or meta("og:site_name"),
            "thumbnail_url": image or None,
            "duration_sec": None,
            "description": desc,
        }
    except Exception:
        return {}


def extract_video_context(raw_url: str, manual_transcript: Optional[str] = None) -> dict:
    """Extract metadata, captions/transcript, and fallback user text for a video link."""
    normalized_url, platform, video_id = normalize_video_url(raw_url)

    meta = _fetch_ytdlp_metadata(normalized_url)
    if not meta.get("title"):
        og_meta = _fetch_opengraph_metadata(normalized_url)
        for key, val in og_meta.items():
            if val and not meta.get(key):
                meta[key] = val

    duration = meta.get("duration_sec")
    if isinstance(duration, (int, float)) and duration > MAX_VIDEO_DURATION_SEC:
        raise ValueError(
            f"Video duration ({int(duration)}s) exceeds the {MAX_VIDEO_DURATION_SEC}s limit for fast verification."
        )

    transcript = ""
    if video_id:
        transcript = _fetch_youtube_transcript(video_id)

    title = (meta.get("title") or "").strip()
    description = (meta.get("description") or "").strip()
    manual_text = (manual_transcript or "").strip()

    combined_parts = [p for p in [title, transcript, description, manual_text] if p]
    combined_text = "\n".join(combined_parts).strip()

    if not combined_text:
        raise ValueError(
            f"Could not extract spoken audio or text automatically from this {platform} link "
            "(it may be private, login-walled, or rate-limited). Use the Video Upload Fallback tab "
            "or paste the caption/spoken text in the 'Manual Transcript' box."
        )

    if not title:
        title = manual_text[:72] + ("..." if len(manual_text) > 72 else "") if manual_text else f"{platform} Video Fact-Check"

    return {
        "normalized_url": normalized_url,
        "original_url": raw_url.strip(),
        "platform": platform,
        "input_method": "url",
        "video_id": video_id,
        "title": title[:160],
        "creator": (meta.get("creator") or f"{platform} Creator")[:80],
        "thumbnail_url": meta.get("thumbnail_url")
        or (f"https://img.youtube.com/vi/{video_id}/hqdefault.jpg" if video_id else None),
        "duration_sec": int(duration) if isinstance(duration, (int, float)) else None,
        "transcript": transcript,
        "description": description,
        "manual_transcript": manual_text,
        "combined_text": combined_text[:8000],
    }


def _parse_caption_file(raw_bytes: bytes) -> str:
    """Extract clean text from .srt, .vtt, or .txt caption files."""
    text = raw_bytes.decode("utf-8", errors="ignore")
    lines: list[str] = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.upper() == "WEBVTT" or s.isdigit():
            continue
        if "-->" in s:
            start_ts = s.split("-->")[0].strip().split(".")[0].split(",")[0]
            parts = start_ts.split(":")
            if len(parts) == 3:
                ts_label = f"{int(parts[0]) * 60 + int(parts[1])}:{parts[2]}"
            elif len(parts) == 2:
                ts_label = f"{int(parts[0])}:{parts[1]}"
            else:
                ts_label = "0:00"
            lines.append(f"[{ts_label}]")
            continue
        lines.append(re.sub(r"<[^>]+>", "", s))
    return " ".join(lines).strip()


def _transcribe_wav_bytes(wav_path: Path) -> str:
    """Transcribe a WAV audio file using SpeechRecognition if available."""
    try:
        import speech_recognition as sr

        recognizer = sr.Recognizer()
        with sr.AudioFile(str(wav_path)) as source:
            audio_data = recognizer.record(source)
        return recognizer.recognize_google(audio_data).strip()
    except Exception:
        return ""


def _transcribe_with_gemini(raw_bytes: bytes, mime_type: str) -> str:
    """Use Gemini multimodal API to transcribe uploaded video/audio if GEMINI_API_KEY is configured."""
    if not GEMINI_API_KEY or len(raw_bytes) > 18 * 1024 * 1024:
        return ""
    try:
        b64 = base64.b64encode(raw_bytes).decode("ascii")
        resp = requests.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={GEMINI_API_KEY}",
            json={
                "contents": [
                    {
                        "parts": [
                            {
                                "text": (
                                    "Transcribe all spoken dialogue and any visible on-screen claim text in this media. "
                                    "Include approximate timestamps like [0:08] before sentences when possible."
                                )
                            },
                            {"inline_data": {"mime_type": mime_type, "data": b64}},
                        ]
                    }
                ]
            },
            timeout=45,
        )
        if resp.status_code == 200:
            return resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
    except Exception:
        return ""
    return ""


def _transcribe_media_file(file_path: Path, ext: str, raw_bytes: bytes) -> str:
    """Run available speech-to-text strategy on an uploaded audio/video file."""
    if ext in {".srt", ".vtt", ".txt"}:
        return _parse_caption_file(raw_bytes)

    mime = ALLOWED_UPLOAD_MIME.get(ext, "video/mp4")
    gemini_transcript = _transcribe_with_gemini(raw_bytes, mime)
    if gemini_transcript:
        return gemini_transcript

    if ext == ".wav":
        wav_text = _transcribe_wav_bytes(file_path)
        if wav_text:
            return wav_text

    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp_wav:
            wav_out = Path(tmp_wav.name)
        try:
            proc = subprocess.run(
                [ffmpeg_bin, "-y", "-i", str(file_path), "-vn", "-ac", "1", "-ar", "16000", str(wav_out)],
                capture_output=True,
                timeout=30,
            )
            if proc.returncode == 0 and wav_out.exists():
                text = _transcribe_wav_bytes(wav_out)
                if text:
                    return text
        except Exception:
            pass
        finally:
            if wav_out.exists():
                wav_out.unlink(missing_ok=True)
    return ""


def extract_uploaded_video_context(
    filename: str,
    raw_bytes: bytes,
    manual_transcript: Optional[str] = None,
    title_hint: Optional[str] = None,
) -> dict:
    """Process an uploaded video/audio/caption file into a verification context."""
    clean_name = Path(filename or "uploaded_video.mp4").name
    ext = Path(clean_name).suffix.lower()
    if ext not in ALLOWED_UPLOAD_MIME:
        raise ValueError(
            f"Unsupported file type '{ext or 'unknown'}'. Supported formats: MP4, WEBM, MOV, MP3, WAV, M4A, SRT, VTT, TXT."
        )

    max_bytes = MAX_UPLOAD_MB * 1024 * 1024
    if not raw_bytes:
        raise ValueError("Uploaded file is empty.")
    if len(raw_bytes) > max_bytes:
        raise ValueError(f"Uploaded file exceeds the {MAX_UPLOAD_MB} MB limit.")

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(raw_bytes).hexdigest()[:16]
    safe_stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", clean_name)
    saved_path = UPLOAD_DIR / f"{digest}_{safe_stem}"
    saved_path.write_bytes(raw_bytes)

    transcript = _transcribe_media_file(saved_path, ext, raw_bytes)
    manual_text = (manual_transcript or "").strip()
    title = (title_hint or "").strip() or Path(clean_name).stem.replace("_", " ").replace("-", " ").strip()

    combined_parts = [p for p in [transcript, manual_text] if p]
    combined_text = "\n".join(combined_parts).strip()

    if not combined_text:
        raise ValueError(
            f"Uploaded '{clean_name}' ({len(raw_bytes) // 1024} KB), but automatic speech-to-text could not extract dialogue "
            "(no GEMINI_API_KEY or ffmpeg ASR found for compressed video). Add spoken text or captions in the "
            "optional transcript field alongside your upload and re-submit."
        )

    normalized_url = f"upload://{digest}/{safe_stem}"
    return {
        "normalized_url": normalized_url,
        "original_url": f"Uploaded file: {clean_name}",
        "platform": "Uploaded Media",
        "input_method": "upload",
        "video_id": None,
        "title": (title or f"Uploaded Check: {clean_name}")[:160],
        "creator": "Direct Video Upload",
        "thumbnail_url": None,
        "duration_sec": None,
        "transcript": transcript,
        "description": "",
        "manual_transcript": manual_text,
        "combined_text": combined_text[:8000],
    }
