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
import time
import wave
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, urlparse

import requests
from bs4 import BeautifulSoup
import yt_dlp

from app.config import (
    GEMINI_API_KEY,
    GEMINI_FALLBACK_MODELS,
    GEMINI_MODEL,
    MAX_UPLOAD_MB,
    MAX_VIDEO_DURATION_SEC,
    OPENAI_API_KEY,
    UPLOAD_DIR,
)
from app.database import log_api_usage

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
        "combined_text": combined_text[:24000],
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


def _find_ffmpeg() -> Optional[str]:
    """Locate ffmpeg binary from PATH or imageio-ffmpeg if installed."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin:
        return ffmpeg_bin
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def _extract_audio_file(file_path: Path, suffix: str = ".mp3") -> Optional[Path]:
    """Extract lightweight mono audio from a video/audio file using ffmpeg."""
    ffmpeg_bin = _find_ffmpeg()
    if not ffmpeg_bin:
        return None
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp_audio:
        audio_out = Path(tmp_audio.name)
    try:
        cmd = [ffmpeg_bin, "-y", "-i", str(file_path), "-vn", "-ac", "1", "-ar", "16000"]
        if suffix == ".mp3":
            cmd.extend(["-b:a", "64k"])
        cmd.append(str(audio_out))
        proc = subprocess.run(cmd, capture_output=True, timeout=120)
        if proc.returncode == 0 and audio_out.exists() and audio_out.stat().st_size > 0:
            return audio_out
    except Exception:
        pass
    audio_out.unlink(missing_ok=True)
    return None


def _transcribe_wav_bytes(wav_path: Path) -> str:
    """Transcribe a WAV audio file in 25-second chunks so 2+ minute videos are not truncated."""
    try:
        import speech_recognition as sr

        recognizer = sr.Recognizer()
        with wave.open(str(wav_path), "rb") as wf:
            frame_rate = wf.getframerate() or 16000
            n_frames = wf.getnframes()
            duration_sec = n_frames / float(frame_rate)

        chunk_sec = 25
        if duration_sec <= chunk_sec + 5:
            with sr.AudioFile(str(wav_path)) as source:
                audio_data = recognizer.record(source)
            text = recognizer.recognize_google(audio_data).strip()
            return f"[0:00] {text}" if text else ""

        parts: list[str] = []
        offset = 0.0
        while offset < duration_sec:
            with sr.AudioFile(str(wav_path)) as source:
                audio_data = recognizer.record(source, offset=offset, duration=chunk_sec)
            try:
                chunk_text = recognizer.recognize_google(audio_data).strip()
                if chunk_text:
                    parts.append(f"[{_format_ts(offset)}] {chunk_text}")
            except sr.UnknownValueError:
                pass
            offset += chunk_sec
        return "\n".join(parts).strip()
    except Exception:
        return ""


def _transcribe_with_openai(file_path: Path, raw_bytes: bytes, mime_type: str) -> str:
    """Use OpenAI Whisper API for full-length timestamped speech-to-text (supports 2+ min)."""
    if not OPENAI_API_KEY:
        return ""

    upload_path = file_path
    temp_audio: Optional[Path] = None
    upload_bytes = raw_bytes
    upload_mime = mime_type

    try:
        # Whisper API has a 25 MB limit; extract compact MP3 if file is large or video
        if len(raw_bytes) > 23 * 1024 * 1024:
            temp_audio = _extract_audio_file(file_path, ".mp3")
            if temp_audio:
                upload_path = temp_audio
                upload_bytes = temp_audio.read_bytes()
                upload_mime = "audio/mpeg"
            else:
                return ""

        resp = requests.post(
            "https://api.openai.com/v1/audio/transcriptions",
            headers={"Authorization": f"Bearer {OPENAI_API_KEY}"},
            data={
                "model": "whisper-1",
                "response_format": "verbose_json",
                "timestamp_granularities[]": "segment",
            },
            files={"file": (upload_path.name, upload_bytes, upload_mime)},
            timeout=120,
        )
        if resp.status_code != 200:
            return ""
        payload = resp.json()
        segments = payload.get("segments") or []
        if segments:
            lines: list[str] = []
            for seg in segments:
                txt = (seg.get("text") or "").strip()
                if txt:
                    ts = _format_ts(float(seg.get("start", 0)))
                    lines.append(f"[{ts}] {txt}")
            return "\n".join(lines).strip()
        full_text = (payload.get("text") or "").strip()
        return f"[0:00] {full_text}" if full_text else ""
    except Exception:
        return ""
    finally:
        if temp_audio and temp_audio.exists():
            temp_audio.unlink(missing_ok=True)


def _extract_gemini_text(payload: dict) -> str:
    """Extract non-thought text parts from a Gemini generateContent response."""
    parts = (payload.get("candidates") or [{}])[0].get("content", {}).get("parts") or []
    texts = [
        p.get("text", "")
        for p in parts
        if isinstance(p, dict) and not p.get("thought") and isinstance(p.get("text"), str)
    ]
    return "".join(texts).strip()


def _gemini_transcribe_parts(parts: list[dict]) -> str:
    """Run Gemini multimodal transcription across the working model fallback chain."""
    models_to_try = list(dict.fromkeys([*GEMINI_FALLBACK_MODELS, "gemini-3.5-transcribe"]))
    for model in models_to_try:
        t0 = time.perf_counter()
        try:
            gen_resp = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}",
                json={"contents": [{"parts": parts}]},
                timeout=120,
            )
            log_api_usage("llm:stt", f"gemini:{model}", gen_resp.status_code, int((time.perf_counter() - t0) * 1000))
            if gen_resp.status_code == 200:
                text = _extract_gemini_text(gen_resp.json())
                if text:
                    return text
            if gen_resp.status_code in {401, 403}:
                return ""
        except Exception:
            log_api_usage("llm:stt", f"gemini:{model}", 500, int((time.perf_counter() - t0) * 1000))
            continue
    return ""


def _transcribe_with_gemini_file_api(raw_bytes: bytes, mime_type: str, filename: str) -> str:
    """Upload larger media (>18 MB) via Gemini Files API and transcribe the full duration."""
    file_name = None
    try:
        init_resp = requests.post(
            f"https://generativelanguage.googleapis.com/upload/v1beta/files?key={GEMINI_API_KEY}",
            headers={
                "X-Goog-Upload-Protocol": "resumable",
                "X-Goog-Upload-Command": "start",
                "X-Goog-Upload-Header-Content-Length": str(len(raw_bytes)),
                "X-Goog-Upload-Header-Content-Type": mime_type,
                "Content-Type": "application/json",
            },
            json={"file": {"display_name": filename}},
            timeout=30,
        )
        upload_url = init_resp.headers.get("X-Goog-Upload-URL")
        if not upload_url:
            return ""

        up_resp = requests.post(
            upload_url,
            headers={
                "Content-Length": str(len(raw_bytes)),
                "X-Goog-Upload-Offset": "0",
                "X-Goog-Upload-Command": "upload, finalize",
            },
            data=raw_bytes,
            timeout=120,
        )
        if up_resp.status_code >= 400:
            return ""
        file_info = up_resp.json().get("file", {})
        file_uri = file_info.get("uri")
        file_name = file_info.get("name")
        if not file_uri:
            return ""

        for _ in range(20):
            if file_info.get("state") == "ACTIVE":
                break
            time.sleep(1.5)
            poll = requests.get(
                f"https://generativelanguage.googleapis.com/v1beta/{file_name}?key={GEMINI_API_KEY}",
                timeout=15,
            )
            if poll.status_code == 200:
                file_info = poll.json()

        return _gemini_transcribe_parts(
            [
                {
                    "text": (
                        "Transcribe ALL spoken dialogue and visible on-screen claim text across the ENTIRE "
                        "duration of this media from 0:00 to the very end without summarizing or truncating. "
                        "Organize into paragraphs with [M:SS] timestamps at the start of each paragraph."
                    )
                },
                {"file_data": {"mime_type": mime_type, "file_uri": file_uri}},
            ]
        )
    except Exception:
        return ""
    finally:
        if file_name:
            try:
                requests.delete(
                    f"https://generativelanguage.googleapis.com/v1beta/{file_name}?key={GEMINI_API_KEY}",
                    timeout=10,
                )
            except Exception:
                pass
    return ""


def _transcribe_with_gemini(file_path: Path, raw_bytes: bytes, mime_type: str) -> str:
    """Use Gemini multimodal API to transcribe uploaded video/audio (supports 2+ min)."""
    if not GEMINI_API_KEY:
        return ""

    temp_audio: Optional[Path] = None
    send_bytes = raw_bytes
    send_mime = mime_type

    try:
        if len(raw_bytes) > 18 * 1024 * 1024:
            temp_audio = _extract_audio_file(file_path, ".mp3")
            if temp_audio and temp_audio.stat().st_size <= 18 * 1024 * 1024:
                send_bytes = temp_audio.read_bytes()
                send_mime = "audio/mpeg"
            else:
                return _transcribe_with_gemini_file_api(raw_bytes, mime_type, file_path.name)

        b64 = base64.b64encode(send_bytes).decode("ascii")
        return _gemini_transcribe_parts(
            [
                {
                    "text": (
                        "Transcribe ALL spoken dialogue and any visible on-screen claim text across the ENTIRE "
                        "duration of this media from start (0:00) to finish without summarizing or stopping early. "
                        "Organize the transcript into clear paragraphs with [M:SS] timestamps at the start of each paragraph."
                    )
                },
                {"inline_data": {"mime_type": send_mime, "data": b64}},
            ]
        )
    except Exception:
        return ""
    finally:
        if temp_audio and temp_audio.exists():
            temp_audio.unlink(missing_ok=True)
    return ""


def _transcribe_media_file(file_path: Path, ext: str, raw_bytes: bytes) -> str:
    """Run available speech-to-text strategy on an uploaded audio/video file (supports 2+ min)."""
    if ext in {".srt", ".vtt", ".txt"}:
        return _parse_caption_file(raw_bytes)

    mime = ALLOWED_UPLOAD_MIME.get(ext, "video/mp4")

    # 1. Try Gemini multimodal / Files API first (fast & supports 2+ min)
    gemini_transcript = _transcribe_with_gemini(file_path, raw_bytes, mime)
    if gemini_transcript:
        return gemini_transcript

    # 2. Fallback to OpenAI Whisper when configured
    openai_transcript = _transcribe_with_openai(file_path, raw_bytes, mime)
    if openai_transcript:
        return openai_transcript

    # 3. Chunked local WAV transcription (25s chunks so 2+ min audio is never cut off at 30-40s)
    if ext == ".wav":
        wav_text = _transcribe_wav_bytes(file_path)
        if wav_text:
            return wav_text

    wav_out = _extract_audio_file(file_path, ".wav")
    if wav_out:
        try:
            text = _transcribe_wav_bytes(wav_out)
            if text:
                return text
        finally:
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
        "combined_text": combined_text[:24000],
    }
