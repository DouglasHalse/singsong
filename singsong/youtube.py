from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any, Callable

import httpx
from yt_dlp import YoutubeDL
from urllib.parse import parse_qs, urlsplit

from .models import SearchResult

logger = logging.getLogger(__name__)
MIN_SUNG_CAPTION_WORDS = 15
MAX_DESCRIPTION_CHARS = 200
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
    "youtu.be",
    "www.youtu.be",
}
# Same name as `singsong.resources.ENV_JS_RUNTIME_PATH`; this module is also staged
# standalone into the vocal remover project, which does not ship `resources.py`.
ENV_JS_RUNTIME_PATH = "SINGSONG_JS_RUNTIME_PATH"
AUDIO_DOWNLOAD_ATTEMPTS = 2
AUDIO_RETRY_DELAY_SEC = 1.5


def configured_js_runtimes() -> dict[str, dict[str, str]]:
    """yt-dlp JS runtimes: the app-bundled QuickJS first, then system Deno/Node."""
    runtimes: dict[str, dict[str, str]] = {}
    bundled = os.environ.get(ENV_JS_RUNTIME_PATH, "").strip()
    if bundled:
        runtimes["quickjs"] = {"path": bundled}
    runtimes["deno"] = {}
    runtimes["node"] = {}
    return runtimes


class YouTubeError(RuntimeError):
    pass


def extract_video_id(value: str) -> str | None:
    """Return the 11-character video id from a YouTube link or a bare id."""

    text = (value or "").strip()
    if not text or any(ch.isspace() for ch in text):
        return None
    if VIDEO_ID_RE.fullmatch(text):
        return text
    candidate = text if "://" in text else f"https://{text}"
    try:
        parsed = urlsplit(candidate)
    except ValueError:
        return None
    if parsed.hostname is None or parsed.hostname.lower() not in YOUTUBE_HOSTS:
        return None
    host = parsed.hostname.lower()
    path = parsed.path
    if host == "youtu.be":
        video_id = path.strip("/").split("/")[0] if path.strip("/") else ""
    elif path == "/watch":
        video_id = parse_qs(parsed.query).get("v", [""])[0]
    elif path.startswith(("/shorts/", "/live/", "/embed/", "/v/")):
        parts = path.strip("/").split("/")
        video_id = parts[1] if len(parts) > 1 else ""
    else:
        video_id = ""
    return video_id if VIDEO_ID_RE.fullmatch(video_id) else None


class _SilentLogger:
    def debug(self, msg: str) -> None:
        pass

    def warning(self, msg: str) -> None:
        pass

    def error(self, msg: str) -> None:
        pass


def _entry_to_result(entry: dict[str, Any]) -> SearchResult | None:
    video_id = str(entry.get("id") or "")
    title = entry.get("title")
    if not title or not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        return None
    if entry.get("live_status") in ("is_live", "is_upcoming"):
        return None
    try:
        duration = int(round(float(entry.get("duration"))))
    except (TypeError, ValueError):
        return None
    if duration < 30:
        return None
    channel = str(entry.get("channel") or entry.get("uploader") or "")
    try:
        view_count = max(0, int(entry.get("view_count") or 0))
    except (TypeError, ValueError):
        view_count = 0
    return SearchResult(
        video_id=video_id,
        title=str(title),
        channel=channel,
        duration_sec=duration,
        thumbnail_url=f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg",
        view_count=view_count,
        channel_id=str(entry.get("channel_id") or ""),
        channel_is_verified=bool(entry.get("channel_is_verified")),
        description=str(entry.get("description") or "")[:MAX_DESCRIPTION_CHARS],
    )


def caption_word_count(payload: str, ext: str = "json3") -> int:
    if ext == "json3":
        try:
            data = json.loads(payload)
        except ValueError:
            return 0
        parts = [
            str(seg.get("utf8") or "")
            for event in data.get("events") or []
            for seg in event.get("segs") or []
        ]
        text = " ".join(parts)
    else:
        lines = []
        for line in payload.splitlines():
            if line.startswith(("WEBVTT", "Kind:", "Language:")) or "-->" in line:
                continue
            if line.strip().isdigit():
                continue
            lines.append(re.sub(r"<[^>]+>", "", line))
        text = "\n".join(lines)
    text = re.sub(r"\[[^\]]*\]", " ", text).replace(">>", " ")
    return len(re.findall(r"[^\W\d_]+", text, flags=re.UNICODE))


def _caption_format(entries: list[dict[str, Any]]) -> dict[str, Any] | None:
    for wanted in ("json3", "vtt"):
        for entry in entries:
            if entry.get("ext") == wanted and entry.get("url"):
                return entry
    return None


class YouTubeGateway:
    """All direct YouTube access lives here.

    Playback never uses this class: only search metadata and audio files for
    offset analysis (or ffprobe durations) come through yt-dlp.
    """

    def __init__(
        self,
        audio_cache_dir: Path,
        *,
        cookies_from_browser: str | None = None,
        ydl_factory: Callable[[dict[str, Any]], Any] | None = None,
    ) -> None:
        self.audio_cache_dir = Path(audio_cache_dir)
        self._cookies_from_browser = cookies_from_browser
        self._ydl_factory = ydl_factory or YoutubeDL

    def _base_opts(self) -> dict[str, Any]:
        opts: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "logger": _SilentLogger(),
            "noplaylist": True,
            # yt-dlp 2026+ solves YouTube's JS player challenges through a runtime
            # (QuickJS ships in the app's sidecar; Deno/Node are system fallbacks);
            # without one, media downloads 403 without cookies.
            "js_runtimes": configured_js_runtimes(),
            "remote_components": ["ejs:github"],
        }
        if self._cookies_from_browser:
            opts["cookiesfrombrowser"] = (self._cookies_from_browser,)
        return opts

    def search(self, query: str, limit: int = 8) -> list[SearchResult]:
        query = query.strip()
        if not query:
            return []
        opts = {**self._base_opts(), "skip_download": True, "extract_flat": "in_playlist"}
        try:
            with self._ydl_factory(opts) as ydl:
                info = ydl.extract_info(f"ytsearch{int(limit)}:{query}", download=False)
        except Exception as exc:
            raise YouTubeError(f"YouTube search failed: {exc}") from exc
        results: list[SearchResult] = []
        for entry in (info or {}).get("entries") or []:
            result = _entry_to_result(entry)
            if result is not None:
                results.append(result)
        return results

    def lookup(self, video_id: str) -> SearchResult:
        if not VIDEO_ID_RE.fullmatch(video_id):
            raise YouTubeError("Not a YouTube video link.")
        opts = {**self._base_opts(), "skip_download": True}
        try:
            with self._ydl_factory(opts) as ydl:
                info = ydl.extract_info(
                    f"https://www.youtube.com/watch?v={video_id}", download=False
                )
        except Exception as exc:
            raise YouTubeError(f"YouTube lookup failed: {exc}") from exc
        result = _entry_to_result(info or {})
        if result is None:
            raise YouTubeError("That YouTube video is not available.")
        return result

    def _cached_audio(self, video_id: str) -> Path | None:
        if not self.audio_cache_dir.exists():
            return None
        candidates = [
            path
            for path in self.audio_cache_dir.glob(f"{video_id}.*")
            if path.is_file() and path.suffix not in {".part", ".ytdl", ".tmp"}
        ]
        return max(candidates, key=lambda path: path.stat().st_mtime) if candidates else None

    def fetch_audio(self, video_id: str) -> Path:
        cached = self._cached_audio(video_id)
        if cached is not None:
            return cached
        self.audio_cache_dir.mkdir(parents=True, exist_ok=True)
        opts = {
            **self._base_opts(),
            "format": "bestaudio/best",
            "outtmpl": str(self.audio_cache_dir / f"{video_id}.%(ext)s"),
            "retries": 2,
            "fragment_retries": 2,
        }
        url = f"https://www.youtube.com/watch?v={video_id}"
        last_error: Exception | None = None
        for attempt in range(AUDIO_DOWNLOAD_ATTEMPTS):
            try:
                with self._ydl_factory(opts) as ydl:
                    ydl.extract_info(url, download=True)
            except Exception as exc:
                last_error = exc
                if attempt + 1 < AUDIO_DOWNLOAD_ATTEMPTS:
                    # YouTube answers transient 403s for single attempts; one retry recovers.
                    time.sleep(AUDIO_RETRY_DELAY_SEC)
                continue
            last_error = None
            break
        if last_error is not None:
            raise YouTubeError(f"Audio download failed for {video_id}: {last_error}") from last_error
        found = self._cached_audio(video_id)
        if found is None:
            raise YouTubeError(f"Audio download produced no file for {video_id}")
        return found

    def has_sung_vocals(self, video_id: str) -> bool:
        """Caption ASR transcribes sung lyrics for vocal uploads; clean instrumentals have none."""
        opts = {**self._base_opts(), "skip_download": True}
        try:
            with self._ydl_factory(opts) as ydl:
                info = ydl.extract_info(
                    f"https://www.youtube.com/watch?v={video_id}",
                    download=False,
                )
        except Exception as exc:
            logger.info("caption probe failed for %s: %s", video_id, exc)
            return False
        tracks = (info or {}).get("automatic_captions") or {}
        if not tracks:
            return False
        entries = None
        for lang in ("en", "en-US", "en-GB", "en-orig"):
            if tracks.get(lang):
                entries = tracks[lang]
                break
        if entries is None:
            for candidate_entries in tracks.values():
                if candidate_entries:
                    entries = candidate_entries
                    break
        chosen = _caption_format(entries or [])
        if chosen is None:
            return False
        try:
            response = httpx.get(
                chosen["url"],
                timeout=15.0,
                follow_redirects=True,
                headers={"User-Agent": "Mozilla/5.0"},
            )
            response.raise_for_status()
        except Exception as exc:
            logger.info("caption fetch failed for %s: %s", video_id, exc)
            return False
        return caption_word_count(response.text, str(chosen.get("ext") or "json3")) >= MIN_SUNG_CAPTION_WORDS

    def audio_duration_sec(self, path: Path) -> float:
        try:
            completed = subprocess.run(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration",
                    "-of",
                    "default=noprint_wrappers=1:nokey=1",
                    str(path),
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=30,
            )
            return float(completed.stdout.strip())
        except (subprocess.SubprocessError, ValueError) as exc:
            raise YouTubeError(f"Could not read audio duration for {Path(path).name}: {exc}") from exc
