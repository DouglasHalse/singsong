"""YouTube Music song rows and official-audio matching.

The YouTube Music Songs filter answers with the catalogue's audio-only track rows. Their
length is what LRCLIB and Better Lyrics time their lines against, while a plain YouTube
search ranks the music video first — and a video edit with an added intro shifts every
provider timestamp. SingSong therefore asks YouTube Music for songs next to the plain
YouTube search, lists those rows first, and resolves a picked video to the official song
track when both are the same recording.
"""

from __future__ import annotations

import re
from typing import Any, Sequence

import httpx

from .instrumental import (
    DURATION_SLACK_RATIO,
    DURATION_SLACK_SEC,
    _compact,
    _fold,
    _has_reject_term,
    _misspelling,
    _significant,
    _title_coverage,
    _tokens,
    artist_signals,
    candidate_identity,
    song_identity,
)
from .metadata import parse_video_song
from .models import SearchResult

SEARCH_URL = "https://music.youtube.com/youtubei/v1/search?prettyPrint=false"
# The "Songs" chip of the music.youtube.com search filter, as sent by ytmusicapi.
SONGS_FILTER = "EgWKAQIIAWoKEAkQBRAKEAMQBA%3D%3D"
CLIENT_CONTEXT = {
    "client": {
        "clientName": "WEB_REMIX",
        "clientVersion": "1.20241201.01.00",
        "hl": "en",
        "gl": "US",
    }
}
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
    "Origin": "https://music.youtube.com",
    "Referer": "https://music.youtube.com/",
}
TIMEOUT_SEC = 5.0
MAX_SONGS = 5
# Words guests add to a search that a matching song row does not have to contain.
QUERY_NOISE_WORDS = frozenset(
    {
        "official",
        "video",
        "music",
        "lyrics",
        "lyric",
        "audio",
        "visualizer",
        "visualiser",
        "mv",
        "hd",
        "hq",
        "4k",
        "remaster",
        "remastered",
    }
)
_DURATION_RE = re.compile(r"^\d+:\d{2}(?::\d{2})?$")
_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_PLAYS_RE = re.compile(r"^([\d.,]+)\s*([KMB]?)\s*(?:plays|views)?$", re.I)
_PLAY_UNITS = {"": 1, "K": 1_000, "M": 1_000_000, "B": 1_000_000_000}


class YouTubeMusicError(RuntimeError):
    pass


def parse_duration_text(text: str) -> int | None:
    parts = text.strip().split(":")
    if not 2 <= len(parts) <= 3 or not all(part.isdigit() for part in parts):
        return None
    seconds = 0
    for part in parts:
        seconds = seconds * 60 + int(part)
    return seconds


def parse_plays_text(text: str) -> int:
    match = _PLAYS_RE.match(str(text or "").strip())
    if not match:
        return 0
    try:
        value = float(match.group(1).replace(",", ""))
    except ValueError:
        return 0
    return int(value * _PLAY_UNITS[match.group(2).upper()])


def _flex_runs(renderer: dict[str, Any], index: int) -> list[dict[str, Any]]:
    try:
        runs = renderer["flexColumns"][index]["musicResponsiveListItemFlexColumnRenderer"][
            "text"
        ]["runs"]
    except (KeyError, IndexError, TypeError):
        return []
    return [run for run in runs if isinstance(run, dict)]


def _browse_id(run: dict[str, Any]) -> str:
    try:
        return str(run["navigationEndpoint"]["browseEndpoint"]["browseId"] or "")
    except (KeyError, TypeError):
        return ""


def _play_button_video_id(renderer: dict[str, Any]) -> tuple[bool, str]:
    """(play button present, its target id). A present button without a target is unplayable."""
    overlay = renderer.get("overlay")
    if not isinstance(overlay, dict):
        return False, ""
    content = overlay.get("musicItemThumbnailOverlayRenderer", {}).get("content", {})
    if not isinstance(content, dict) or "musicPlayButtonRenderer" not in content:
        return False, ""
    button = content.get("musicPlayButtonRenderer") or {}
    try:
        target = button["playNavigationEndpoint"]["watchEndpoint"]["videoId"]
    except (KeyError, TypeError):
        return True, ""
    return True, str(target or "")


def parse_song_renderer(renderer: dict[str, Any]) -> SearchResult | None:
    """One musicResponsiveListItemRenderer from a Songs-filter response."""
    video_id = str((renderer.get("playlistItemData") or {}).get("videoId") or "")
    if not _VIDEO_ID_RE.fullmatch(video_id):
        return None
    has_button, button_target = _play_button_video_id(renderer)
    if has_button and button_target != video_id:
        return None

    title = " ".join(
        str(run.get("text") or "") for run in _flex_runs(renderer, 0)
    ).strip()
    if not title:
        return None

    artist_parts: list[str] = []
    channel_id = ""
    duration: int | None = None
    for run in _flex_runs(renderer, 1):
        text = str(run.get("text") or "")
        if "•" in text:
            continue
        browse = _browse_id(run)
        if _DURATION_RE.match(text.strip()):
            duration = parse_duration_text(text)
        elif browse.startswith("MPREb_"):
            continue
        elif browse.startswith("UC"):
            artist_parts.append(text)
            if not channel_id:
                channel_id = browse
        elif text.strip():
            # Artist separators (" & ", ", ") between the credited artists.
            artist_parts.append(text)
    artist = "".join(artist_parts).strip()
    if not artist or duration is None or duration < 30:
        return None

    plays = " ".join(str(run.get("text") or "") for run in _flex_runs(renderer, 2))
    return SearchResult(
        video_id=video_id,
        title=title,
        channel=artist,
        duration_sec=duration,
        thumbnail_url=f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg",
        view_count=parse_plays_text(plays),
        channel_id=channel_id,
        kind="song",
    )


def parse_songs_payload(payload: dict[str, Any]) -> list[SearchResult]:
    renderers: list[dict[str, Any]] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if isinstance(node.get("musicResponsiveListItemRenderer"), dict):
                renderers.append(node["musicResponsiveListItemRenderer"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(payload)
    results: list[SearchResult] = []
    seen: set[str] = set()
    for renderer in renderers:
        result = parse_song_renderer(renderer)
        if result is not None and result.video_id not in seen:
            seen.add(result.video_id)
            results.append(result)
    return results


class YouTubeMusicGateway:
    """Anonymous music.youtube.com Songs-filter search (no cookies or API key)."""

    def __init__(self, *, timeout_sec: float = TIMEOUT_SEC) -> None:
        self._timeout_sec = timeout_sec

    def search_songs(self, query: str, limit: int = 8) -> list[SearchResult]:
        query = query.strip()
        if not query:
            return []
        payload = {"context": CLIENT_CONTEXT, "query": query, "params": SONGS_FILTER}
        try:
            response = httpx.post(
                SEARCH_URL, json=payload, headers=HEADERS, timeout=self._timeout_sec
            )
            response.raise_for_status()
            data = response.json()
        except Exception as exc:
            raise YouTubeMusicError(f"YouTube Music search failed: {exc}") from exc
        return parse_songs_payload(data)[: int(limit)]


def song_matches_query(row: SearchResult, query: str) -> bool:
    """True when a song row plausibly answers the guest's freeform search text.

    The Songs filter always answers with twenty rows, on-topic or not ("Aiden Grimshaw
    Curtains Up" returns other Aiden Grimshaw album tracks), so a row only stays when every
    significant query word is in its title or artist (one-letter misspellings allowed) and
    it does not add a version ("(Live)", "(slowed)") the query did not ask for.
    """
    reference = song_identity("", query)
    query_tokens = set(_tokens(query))
    significant = _significant(query_tokens - QUERY_NOISE_WORDS)
    row_tokens = set(_tokens(f"{row.title} {row.channel}"))
    if significant:
        for token in significant:
            if token in row_tokens:
                continue
            if any(_misspelling(token, candidate) for candidate in row_tokens):
                continue
            return False
    else:
        compact = _compact(query)
        if not compact or compact not in _compact(f"{row.title} {row.channel}"):
            return False
    candidate = candidate_identity(row)
    if candidate.version_keywords - query_tokens:
        return False
    if _has_reject_term(_fold(row.title), candidate, reference) is not None:
        return False
    return True


def match_official_audio(
    artist: str,
    title: str,
    duration_sec: int,
    candidates: Sequence[SearchResult],
) -> SearchResult | None:
    """First candidate that is the same recording as the requested song, if any."""
    song = song_identity(artist, title)
    if not song.artist_tokens or duration_sec <= 0:
        return None
    for candidate in candidates:
        if candidate.kind != "song" or candidate.duration_sec <= 0:
            continue
        candidate_id = candidate_identity(candidate)
        if _has_reject_term(_fold(candidate.title), candidate_id, song) is not None:
            continue
        if _title_coverage(song, candidate_id) < 1.0:
            continue
        if song.version_tokens - candidate_id.title_tokens:
            continue
        if candidate_id.version_keywords - song.version_keywords:
            continue
        signals = artist_signals(song, candidate_id)
        if signals.conflict is not None:
            continue
        if max(signals.channel_recall, signals.title_recall) < 0.5:
            continue
        delta = abs(candidate.duration_sec - duration_sec)
        if delta > DURATION_SLACK_SEC and delta > DURATION_SLACK_RATIO * duration_sec:
            continue
        return candidate
    return None


def merge_search_results(
    query: str,
    songs: Sequence[SearchResult],
    videos: Sequence[SearchResult],
    *,
    limit: int = 8,
    max_songs: int = MAX_SONGS,
) -> list[SearchResult]:
    """Relevant music.youtube.com songs first, then YouTube videos that are not that song.

    A video row that is the same recording as a song row collapses into the song row: the
    official audio edit is what the guest wants played, and its duration is the one the
    providers' lyric timestamps were written against.
    """
    relevant = [
        row for row in songs if row.kind == "song" and song_matches_query(row, query)
    ]
    merged: list[SearchResult] = []
    seen: set[str] = set()

    def add(row: SearchResult) -> bool:
        if row.video_id in seen or len(merged) >= limit:
            return False
        merged.append(row)
        seen.add(row.video_id)
        return True

    for row in relevant[:max_songs]:
        add(row)
    for video in videos:
        if len(merged) >= limit:
            break
        artist, title = parse_video_song(video.title, video.channel)
        matched = (
            match_official_audio(artist, title, video.duration_sec, relevant)
            if artist and title
            else None
        )
        if matched is not None:
            add(matched)
            continue
        add(video)
    return merged
