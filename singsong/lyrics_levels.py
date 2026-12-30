"""Search-result lyrics levels: one LRCLIB v2 summary lookup per cold row, cached.

The probe only asks LRCLIB's lightweight summary search (no lyrics payloads) and ranks the
returned records with the same rules the full lookup uses. Levels live in a small JSON
cache keyed by normalized artist / title / duration so repeat searches and repeat
sessions cost no requests; a matched record id is kept so the real prep lookup can fetch
``/api/get/{id}`` directly instead of fanning out through search fallbacks.

Every request goes through the shared :class:`LrclibGate` as a *normal* (non-priority)
waiter, so a queued song's lyrics lookup always gets a token first.
"""

from __future__ import annotations

import json
import logging
import math
import os
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from pathlib import Path

from .lrclib import LRCLIB_V2_SEARCH_URL, LrclibGate, is_throttled
from .lyrics import (
    LYRICS_LEVEL_NONE,
    LYRICS_LEVEL_PLAIN,
    LYRICS_LEVEL_LINE,
    LYRICS_LEVEL_WORD,
    lyrics_level_of_record,
    ranked_lrclib_records,
)
from .metadata import normalize_artist, normalize_title

logger = logging.getLogger(__name__)

LEVEL_VALUES = frozenset(
    {LYRICS_LEVEL_WORD, LYRICS_LEVEL_LINE, LYRICS_LEVEL_PLAIN, LYRICS_LEVEL_NONE}
)
# Search-pill-only level: an LRCLIB miss on a host whose vocal remover will transcribe the
# song after queueing. Never stored — the cache keeps the provider fact (``none``).
LYRICS_LEVEL_GENERATED = "generated"
# Positive levels rarely change; a "no match" can appear in LRCLIB any day.
LEVEL_TTL_SEC = 30 * 24 * 3600.0
NO_LEVEL_TTL_SEC = 24 * 3600.0
# A probe may wait this long for a budget slot; the endpoint waits a little longer for the
# batch so a cold search page resolves in one round trip when burst tokens are free.
PROBE_DEADLINE_SEC = 1.2
RESOLVE_WAIT_SEC = 1.5
MAX_LEVEL_ROWS = 12


def level_key(artist: str, title: str, duration_sec) -> str:
    try:
        duration = int(round(float(duration_sec)))
    except (TypeError, ValueError):
        duration = 0
    return f"{normalize_artist(artist).casefold()}|{normalize_title(title).casefold()}|{duration}"


def presentation_levels(levels: dict, *, generation_available: bool) -> dict:
    """Map resolved levels to search-pill states: misses read generated when prep will transcribe."""
    if not generation_available:
        return dict(levels)
    return {
        video_id: LYRICS_LEVEL_GENERATED if level == LYRICS_LEVEL_NONE else level
        for video_id, level in levels.items()
    }


@dataclass(frozen=True)
class LyricsLevelEntry:
    level: str
    record_id: int | None = None
    album: str = ""
    stored_at: float = 0.0

    def fresh(self, now: float) -> bool:
        ttl = NO_LEVEL_TTL_SEC if self.level == LYRICS_LEVEL_NONE else LEVEL_TTL_SEC
        return now - self.stored_at < ttl


class LyricsLevelStore:
    """Persistent level cache; safe to share between threads."""

    def __init__(self, path: Path | str, *, now=time.time) -> None:
        self._path = Path(path)
        self._now = now
        self._lock = threading.Lock()
        self._entries: dict[str, LyricsLevelEntry] = {}
        self._load()

    def _load(self) -> None:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        items = raw.get("entries") if isinstance(raw, dict) else None
        if not isinstance(items, dict):
            return
        entries: dict[str, LyricsLevelEntry] = {}
        for key, value in items.items():
            if not isinstance(value, dict):
                continue
            level = value.get("level")
            stored_at = value.get("stored_at")
            if level not in LEVEL_VALUES or not isinstance(stored_at, (int, float)):
                continue
            record_id = value.get("record_id")
            if isinstance(record_id, bool) or not isinstance(record_id, int):
                record_id = None
            entries[str(key)] = LyricsLevelEntry(
                level=level,
                record_id=record_id,
                album=str(value.get("album") or ""),
                stored_at=float(stored_at),
            )
        self._entries = entries

    def _save_locked(self) -> None:
        payload = {
            "version": 1,
            "entries": {
                key: {
                    "level": entry.level,
                    "record_id": entry.record_id,
                    "album": entry.album,
                    "stored_at": entry.stored_at,
                }
                for key, entry in self._entries.items()
            },
        }
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_name(self._path.name + ".tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self._path)
        except OSError:
            logger.warning("could not save lyrics level cache %s", self._path, exc_info=True)

    def get(self, artist: str, title: str, duration_sec) -> LyricsLevelEntry | None:
        key = level_key(artist, title, duration_sec)
        with self._lock:
            entry = self._entries.get(key)
            if entry is None or not entry.fresh(self._now()):
                return None
            return entry

    def record_id_for(self, artist: str, title: str, duration_sec) -> int | None:
        entry = self.get(artist, title, duration_sec)
        if entry is None or entry.level == LYRICS_LEVEL_NONE:
            return None
        return entry.record_id

    def put(
        self,
        artist: str,
        title: str,
        duration_sec,
        *,
        level: str,
        record_id: int | None = None,
        album: str = "",
    ) -> LyricsLevelEntry:
        entry = LyricsLevelEntry(
            level=level, record_id=record_id, album=album, stored_at=self._now()
        )
        key = level_key(artist, title, duration_sec)
        with self._lock:
            self._entries[key] = entry
            # Drop expired rows so the file does not grow forever.
            self._entries = {
                existing_key: existing
                for existing_key, existing in self._entries.items()
                if existing.fresh(entry.stored_at)
            }
            self._save_locked()
        return entry


@dataclass(frozen=True)
class ProbeResult:
    level: str | None = None
    rate_limited: bool = False
    retry_after: float | None = None


class LyricsLevelService:
    """Resolves lyrics levels for search-result rows, probing cold ones in the background."""

    def __init__(
        self,
        gate: LrclibGate,
        store: LyricsLevelStore,
        *,
        wait_sec: float = RESOLVE_WAIT_SEC,
        probe_deadline_sec: float = PROBE_DEADLINE_SEC,
        workers: int = 4,
        monotonic=time.monotonic,
    ) -> None:
        self._gate = gate
        self._store = store
        self._wait_sec = wait_sec
        self._probe_deadline_sec = probe_deadline_sec
        self._monotonic = monotonic
        self._pool = ThreadPoolExecutor(
            max_workers=max(1, workers), thread_name_prefix="lyrics-level"
        )
        self._inflight: dict[str, Future] = {}
        self._inflight_lock = threading.Lock()

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)

    def resolve(self, rows, *, wait_sec: float | None = None) -> dict:
        """Return the levels known now for ``rows`` plus what is still pending.

        Rows are objects with ``video_id``, ``artist``, ``title`` and ``duration_sec``.
        Cold rows start (or join) a background probe; this call waits up to ``wait_sec``
        for them and reports whether LRCLIB is currently rate limiting.
        """
        timeout = self._wait_sec if wait_sec is None else wait_sec
        levels: dict[str, str] = {}
        waiting: list[tuple[str, Future]] = []
        pause = self._gate.paused_for()
        for row in rows:
            entry = self._store.get(row.artist, row.title, row.duration_sec)
            if entry is not None:
                levels[row.video_id] = entry.level
                continue
            if pause > 0:
                continue  # limited: don't queue probes that can only burn a deadline
            waiting.append((row.video_id, self._request(row)))
        if waiting:
            wait([future for _, future in waiting], timeout=timeout)
            for video_id, future in waiting:
                if not future.done():
                    continue
                try:
                    result: ProbeResult = future.result()
                except Exception:
                    logger.warning("lyrics level probe failed video_id=%s", video_id, exc_info=True)
                    continue
                if result.level is not None:
                    levels[video_id] = result.level
                elif result.rate_limited:
                    pause = max(pause, result.retry_after or 0.0)
        pending = [row.video_id for row in rows if row.video_id not in levels]
        remaining = max(pause, self._gate.paused_for())
        rate_limited = bool(pending) and remaining > 0
        return {
            "levels": levels,
            "pending": pending,
            "rate_limited": rate_limited,
            "retry_after": int(math.ceil(remaining)) if rate_limited else None,
        }

    def _request(self, row) -> Future:
        key = level_key(row.artist, row.title, row.duration_sec)
        with self._inflight_lock:
            existing = self._inflight.get(key)
            if existing is not None and not existing.done():
                return existing
            future = self._pool.submit(
                self._probe, row.artist, row.title, int(round(float(row.duration_sec)))
            )
            self._inflight[key] = future
            future.add_done_callback(lambda done, k=key: self._forget(k, done))
            return future

    def _forget(self, key: str, future: Future) -> None:
        with self._inflight_lock:
            if self._inflight.get(key) is future:
                del self._inflight[key]

    def _probe(self, artist: str, title: str, duration_sec: int) -> ProbeResult:
        if not str(artist or "").strip() or not str(title or "").strip():
            return ProbeResult()
        deadline = self._monotonic() + self._probe_deadline_sec
        response = self._gate.get(
            LRCLIB_V2_SEARCH_URL,
            params={"q": f"{artist} {title}".strip()},
            priority=False,
            deadline=deadline,
        )
        if is_throttled(response):
            remaining = self._gate.paused_for()
            return ProbeResult(rate_limited=True, retry_after=remaining or None)
        if response.status_code != 200:
            logger.info(
                "lyrics level probe status=%s artist=%r title=%r",
                response.status_code,
                artist,
                title,
            )
            return ProbeResult()
        try:
            records = response.json()
        except ValueError:
            return ProbeResult()
        if not isinstance(records, list):
            return ProbeResult()
        ranked = ranked_lrclib_records(records, duration_sec, artist=artist, title=title)
        if not ranked:
            self._store.put(artist, title, duration_sec, level=LYRICS_LEVEL_NONE)
            return ProbeResult(level=LYRICS_LEVEL_NONE)
        record = ranked[0]
        level = lyrics_level_of_record(record, duration_sec)
        record_id = record.get("id")
        if isinstance(record_id, bool) or not isinstance(record_id, int):
            record_id = None
        self._store.put(
            artist,
            title,
            duration_sec,
            level=level,
            record_id=record_id,
            album=str(record.get("albumName") or ""),
        )
        logger.info(
            "lyrics level artist=%r title=%r duration=%s -> %s record=%r",
            artist,
            title,
            duration_sec,
            level,
            record.get("trackName"),
        )
        return ProbeResult(level=level)
