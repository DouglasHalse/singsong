from __future__ import annotations

import asyncio
import hashlib
import logging
import os
from pathlib import Path
from typing import Awaitable, Callable

from pydantic import BaseModel

from .instrumental import build_queries, rank_instrumentals
from .models import (
    Alignment,
    LyricsDoc,
    Phase,
    Playback,
    RoomState,
    SongItem,
    Tier,
)
from .quality import (
    MAX_USABLE_DURATION_DELTA_SEC,
    PREP_VERSION,
    QualityDecision,
    alignment_is_verified,
    decide_quality,
    sanitize_lyrics,
)

logger = logging.getLogger(__name__)


class PreparedOutcome(BaseModel):
    lyrics: LyricsDoc | None = None
    tier: Tier
    playback: Playback
    instrumental_video_id: str | None = None
    shift_sec: float = 0.0
    skip_suggested: bool = False
    alignment: Alignment | None = None


def prep_cache_key(item: SongItem) -> str:
    raw = (
        f"{PREP_VERSION}|{item.video_id}|{item.artist.strip().lower()}|"
        f"{item.title.strip().lower()}|{item.duration_sec}"
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


class PrepCache:
    def __init__(self, directory: Path) -> None:
        self.directory = Path(directory)

    def get(self, key: str) -> PreparedOutcome | None:
        path = self.directory / f"{key}.json"
        if not path.exists():
            return None
        try:
            return PreparedOutcome.model_validate_json(path.read_text(encoding="utf-8"))
        except Exception:
            logger.warning("ignoring unreadable prep cache entry %s", path, exc_info=True)
            return None

    def put(self, key: str, outcome: PreparedOutcome) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        tmp = self.directory / f"{key}.json.tmp"
        tmp.write_text(outcome.model_dump_json(), encoding="utf-8")
        os.replace(tmp, self.directory / f"{key}.json")


class PrepManager:
    def __init__(
        self,
        store,
        publish: Callable[[RoomState], Awaitable[None]],
        youtube,
        lyrics,
        aligner,
        cache: PrepCache | None = None,
        *,
        timeout_sec: float = 90.0,
        max_attempts: int = 3,
    ) -> None:
        self._store = store
        self._publish = publish
        self._youtube = youtube
        self._lyrics = lyrics
        self._aligner = aligner
        self._cache = cache
        self._timeout_sec = timeout_sec
        self._max_attempts = max(1, max_attempts)
        self._task: asyncio.Task[None] | None = None

    def kick(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._task = asyncio.create_task(self._drain(), name="singsong-prep")
        self._task.add_done_callback(self._on_task_done)

    def _on_task_done(self, task: asyncio.Task[None]) -> None:
        if self._task is task:
            self._task = None
        if not task.cancelled() and task.exception() is not None:
            logger.error("prep loop failed", exc_info=task.exception())

    async def drain(self) -> None:
        await self._drain()

    async def _drain(self) -> None:
        while True:
            song_id = self._store.next_unprepared_id()
            if song_id is None:
                return
            try:
                await self._prepare(song_id)
            except Exception:
                logger.exception("preparation failed for %s", song_id)
                item = self._store.find_song(song_id)
                if item is not None and item.phase is not Phase.READY:
                    lyrics = item.lyrics if item.lyrics and item.lyrics.synced else None
                    await self._finish(song_id, lyrics, decide_quality(lyrics, item.duration_sec))

    async def _set_phase(self, song_id: str, phase: Phase, **changes) -> bool:
        updated = self._store.update_song(song_id, phase=phase, **changes)
        if updated is None:
            return False
        await self._publish(self._store.state)
        return True

    async def _lookup_lyrics(self, item: SongItem) -> LyricsDoc | None:
        try:
            return await asyncio.to_thread(
                self._lyrics.lookup, item.artist, item.title, item.duration_sec
            )
        except Exception:
            logger.exception("lyrics lookup failed for %s", item.title)
            return None

    async def _find_candidates(self, item: SongItem):
        seen: dict[str, object] = {}
        for query in build_queries(item.artist, item.title):
            try:
                results = await asyncio.to_thread(self._youtube.search, query, 6)
            except Exception as exc:
                logger.warning("instrumental search failed for %r: %s", query, exc)
                continue
            for result in results:
                seen.setdefault(result.video_id, result)
        return rank_instrumentals(item, list(seen.values()))[
            : max(self._max_attempts * 2, 5)
        ]

    async def _best_alignment(self, item: SongItem, candidates):
        best = None
        attempts = 0
        vocal_check = getattr(self._youtube, "has_sung_vocals", None)
        for candidate in candidates:
            if attempts >= self._max_attempts:
                break
            if vocal_check is not None:
                try:
                    has_vocals = await asyncio.wait_for(
                        asyncio.to_thread(vocal_check, candidate.video_id),
                        timeout=30.0,
                    )
                except Exception as exc:
                    logger.warning(
                        "vocal check failed for %s: %s", candidate.video_id, exc
                    )
                    has_vocals = False
                if has_vocals:
                    logger.info(
                        "skipping instrumental candidate %s: auto captions contain sung lyrics",
                        candidate.video_id,
                    )
                    continue
            attempts += 1
            try:
                alignment = await asyncio.wait_for(
                    asyncio.to_thread(
                        self._aligner.align, item.video_id, candidate.video_id
                    ),
                    timeout=self._timeout_sec,
                )
            except Exception as exc:
                logger.warning(
                    "alignment failed for %s -> %s: %s",
                    item.video_id,
                    candidate.video_id,
                    exc,
                )
                continue
            if abs(float(alignment.duration_delta_sec)) > MAX_USABLE_DURATION_DELTA_SEC:
                continue
            if best is None or alignment.standard_score > best[1].standard_score:
                best = (candidate, alignment)
            if alignment_is_verified(alignment):
                return best
        return best

    async def _prepare(self, song_id: str) -> None:
        item = self._store.find_song(song_id)
        if item is None or item.phase is Phase.READY:
            return

        cache_key = prep_cache_key(item)
        if self._cache is not None:
            cached = self._cache.get(cache_key)
            if cached is not None:
                await self._apply(song_id, cached)
                return

        if not await self._set_phase(song_id, Phase.FINDING_LYRICS):
            return
        doc = sanitize_lyrics(await self._lookup_lyrics(item), item.duration_sec)
        if doc is None:
            await self._finish(song_id, None, decide_quality(None, item.duration_sec))
            return
        if not doc.synced:
            await self._finish(song_id, doc, decide_quality(doc, item.duration_sec))
            return

        if not await self._set_phase(song_id, Phase.FINDING_INSTRUMENTAL, lyrics=doc):
            return
        candidates = await self._find_candidates(item)
        if not candidates:
            await self._finish(song_id, doc, decide_quality(doc, item.duration_sec))
            return

        if not await self._set_phase(song_id, Phase.ALIGNING):
            return
        best = await self._best_alignment(item, candidates)
        if best is None:
            await self._finish(song_id, doc, decide_quality(doc, item.duration_sec))
            return

        candidate, alignment = best
        decision = decide_quality(
            doc,
            item.duration_sec,
            instrumental_video_id=candidate.video_id,
            alignment=alignment,
        )
        if decision.tier is Tier.INSTRUMENTAL_UNVERIFIED:
            logger.info(
                "instrumental candidate %s for %r not verified (score %.2f, delta %.2fs); playing original",
                candidate.video_id,
                item.title,
                alignment.standard_score,
                alignment.duration_delta_sec,
            )
        await self._finish(song_id, doc, decision, alignment=alignment)

    async def _finish(
        self,
        song_id: str,
        lyrics: LyricsDoc | None,
        decision: QualityDecision,
        *,
        alignment: Alignment | None = None,
    ) -> None:
        item = self._store.find_song(song_id)
        if item is None:
            return
        outcome = PreparedOutcome(
            lyrics=lyrics,
            tier=decision.tier,
            playback=decision.playback,
            instrumental_video_id=decision.instrumental_video_id,
            shift_sec=decision.shift_sec,
            skip_suggested=decision.skip_suggested,
            alignment=alignment if decision.instrumental_video_id else None,
        )
        if self._cache is not None:
            self._cache.put(prep_cache_key(item), outcome)
        await self._apply(song_id, outcome)

    async def _apply(self, song_id: str, outcome: PreparedOutcome) -> None:
        updated = self._store.update_song(
            song_id,
            phase=Phase.READY,
            tier=outcome.tier,
            playback=outcome.playback,
            instrumental_video_id=outcome.instrumental_video_id,
            shift_sec=outcome.shift_sec,
            skip_suggested=outcome.skip_suggested,
            lyrics=outcome.lyrics,
            alignment=outcome.alignment,
            note=None,
        )
        if updated is not None:
            await self._publish(self._store.state)
