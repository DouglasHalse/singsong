from __future__ import annotations

import logging
import re
from xml.etree import ElementTree as ET

import httpx

from .models import LyricLine, LyricsDoc

logger = logging.getLogger(__name__)

BETTER_LYRICS_URL = "https://api.betterlyrics.org/getLyrics"
LRCLIB_GET_URL = "https://lrclib.net/api/get"
LRCLIB_SEARCH_URL = "https://lrclib.net/api/search"
USER_AGENT = "singsong/0.1 (private karaoke party app)"

_TIMESTAMP_RE = re.compile(r"\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]")
_ENHANCED_RE = re.compile(r"<\d{1,3}:\d{2}(?:[.:]\d{1,3})?>")


def _fraction_to_seconds(frac: str | None) -> float:
    if not frac:
        return 0.0
    return int(frac.ljust(3, "0")) / 1000.0


def parse_lrc(text: str) -> list[LyricLine]:
    lines: list[LyricLine] = []
    for raw in text.splitlines():
        stamps = list(_TIMESTAMP_RE.finditer(raw))
        if not stamps:
            continue
        line_text = _ENHANCED_RE.sub("", _TIMESTAMP_RE.sub("", raw)).strip()
        if not line_text:
            continue
        for match in stamps:
            start = int(match.group(1)) * 60 + int(match.group(2)) + _fraction_to_seconds(match.group(3))
            lines.append(LyricLine(start_sec=start, text=line_text))
    return sorted(lines, key=lambda line: line.start_sec)


def _time_to_sec(raw: str) -> float:
    parts = raw.strip().split(":")
    if len(parts) == 1:
        return float(parts[0])
    if len(parts) == 2:
        return int(parts[0]) * 60 + float(parts[1])
    if len(parts) == 3:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    raise ValueError(f"Invalid TTML time: {raw!r}")


def parse_ttml(ttml: str) -> list[LyricLine]:
    root = ET.fromstring(ttml)
    lines: list[LyricLine] = []
    for elem in root.iter():
        if elem.tag.rsplit("}", 1)[-1] != "p":
            continue
        begin = elem.attrib.get("begin")
        if not begin:
            continue
        text = re.sub(r"\s+", " ", "".join(elem.itertext())).strip()
        if not text:
            continue
        end = elem.attrib.get("end")
        lines.append(
            LyricLine(
                start_sec=_time_to_sec(begin),
                end_sec=_time_to_sec(end) if end else None,
                text=text,
            )
        )
    return sorted(lines, key=lambda line: line.start_sec)


def best_lrclib_record(records: list[dict], duration_sec: int) -> dict | None:
    best = None
    best_key = None
    for record in records:
        if not isinstance(record, dict) or record.get("instrumental"):
            continue
        synced = bool(record.get("syncedLyrics"))
        if not synced and not record.get("plainLyrics"):
            continue
        duration = record.get("duration")
        try:
            delta = abs(float(duration) - float(duration_sec))
        except (TypeError, ValueError):
            delta = 9999.0
        key = (0 if synced else 1, delta)
        if best_key is None or key < best_key:
            best_key, best = key, record
    return best


class LyricsService:
    def __init__(self, client: httpx.Client | None = None, *, timeout: float = 8.0) -> None:
        self._owns_client = client is None
        self._client = client or httpx.Client(
            timeout=timeout,
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def lookup(self, artist: str, title: str, duration_sec: int) -> LyricsDoc | None:
        artist = artist.strip()
        title = title.strip()
        if not artist or not title:
            return None
        for provider in (self._fetch_better_lyrics, self._fetch_lrclib):
            try:
                doc = provider(artist, title, duration_sec)
            except Exception:
                logger.warning("lyrics provider %s failed", provider.__name__, exc_info=True)
                doc = None
            if doc is not None:
                return doc
        return None

    def _fetch_better_lyrics(self, artist: str, title: str, duration_sec: int) -> LyricsDoc | None:
        response = self._client.get(
            BETTER_LYRICS_URL,
            params={"s": title, "a": artist, "d": int(round(duration_sec))},
        )
        if response.status_code != 200:
            return None
        payload = response.json()
        ttml = payload.get("ttml") if isinstance(payload, dict) else None
        if not ttml:
            return None
        lines = parse_ttml(ttml)
        if not lines:
            return None
        return LyricsDoc(source="betterlyrics", synced=True, lines=lines)

    def _fetch_lrclib(self, artist: str, title: str, duration_sec: int) -> LyricsDoc | None:
        response = self._client.get(
            LRCLIB_GET_URL,
            params={
                "artist_name": artist,
                "track_name": title,
                "duration": int(round(duration_sec)),
            },
        )
        if response.status_code == 200:
            doc = self._doc_from_lrclib(response.json())
            if doc is not None:
                return doc

        search = self._client.get(
            LRCLIB_SEARCH_URL,
            params={"artist_name": artist, "track_name": title},
        )
        if search.status_code != 200:
            return None
        records = search.json()
        if not isinstance(records, list):
            return None
        record = best_lrclib_record(records, duration_sec)
        return self._doc_from_lrclib(record) if record else None

    @staticmethod
    def _doc_from_lrclib(record: dict | None) -> LyricsDoc | None:
        if not isinstance(record, dict) or record.get("instrumental"):
            return None
        duration = record.get("duration")
        duration_sec = float(duration) if isinstance(duration, (int, float)) else None

        synced_text = record.get("syncedLyrics")
        if synced_text:
            lines = parse_lrc(str(synced_text))
            if lines:
                return LyricsDoc(
                    source="lrclib",
                    synced=True,
                    lines=lines,
                    duration_sec=duration_sec,
                )

        plain_text = record.get("plainLyrics")
        if plain_text and str(plain_text).strip():
            return LyricsDoc(
                source="lrclib",
                synced=False,
                plain_text=str(plain_text).strip(),
                duration_sec=duration_sec,
            )
        return None
