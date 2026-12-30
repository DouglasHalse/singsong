from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import time
from pathlib import Path
from typing import Any, Awaitable, Callable

from pydantic import BaseModel

from .backing_remover import (
    LYRICS_SOURCE_LLM_REFINE,
    LYRICS_SOURCE_QWEN,
    BackingRemoval,
)
from .instrumental import build_queries, rank_instrumentals
from .lyric_timing import estimate_offset, shift_lyrics, timing_check_skip_reason
from .lyrics import LyricsThrottledError
from .models import (
    Alignment,
    LyricsDoc,
    Phase,
    Playback,
    RoomState,
    SongItem,
    Tier,
)
from .neural_sync import infer_line_timings, plain_lyric_lines
from .quality import (
    MAX_USABLE_DURATION_DELTA_SEC,
    MIN_SYNCED_LINES,
    PREP_VERSION,
    QualityDecision,
    alignment_is_verified,
    decide_quality,
    generated_instrumental_decision,
    sanitize_lyrics,
    unverified_instrumental_decision,
)
from .vocal_detect import VocalCache, VocalCheckResult, VocalDetector, lyric_fingerprint

logger = logging.getLogger(__name__)

SEARCH_RESULTS_PER_QUERY = 8
SEARCH_QUERY_TIMEOUT_SEC = 15.0
SEARCH_BUDGET_SEC = 45.0

BACKING_INSTRUMENTAL_SEARCH = "instrumental_search"
BACKING_VOCAL_REMOVER = "vocal_remover"

# LRCLIB rate-limited a queued song's lyrics lookup: hold the song on "Finding lyrics"
# and retry instead of finishing it as "no lyrics". The gate has already waited out any
# short pause, so the retry delay only lets the next attempt hit a refilled window.
MAX_LYRICS_THROTTLE_RETRIES = 2
LYRICS_RETRY_DELAY_SEC = 0.25


class PrepRetryLater(RuntimeError):
    """Prep must come back to the same song after a short wait (lyrics lookup throttled)."""

    def __init__(self, delay_sec: float) -> None:
        super().__init__(f"retry preparation in {delay_sec:.2f}s")
        self.delay_sec = delay_sec


class PreparedOutcome(BaseModel):
    lyrics: LyricsDoc | None = None
    tier: Tier
    playback: Playback
    instrumental_video_id: str | None = None
    instrumental_audio: str | None = None
    shift_sec: float = 0.0
    skip_suggested: bool = False
    alignment: Alignment | None = None


def prep_cache_key(
    item: SongItem,
    backing_mode: str = BACKING_INSTRUMENTAL_SEARCH,
    lyrics_source: str = LYRICS_SOURCE_LLM_REFINE,
    llm_signature: str = "",
    remover_signature: str = "",
    force_generated: bool = False,
    web_lyrics: bool = False,
) -> str:
    parts = f"{PREP_VERSION}|{backing_mode}|{lyrics_source}|{llm_signature}"
    # Only forced outcomes append a segment, so existing cache entries stay valid.
    if force_generated:
        parts = f"{parts}|forced"
    # Only web research appends this segment, so caches made with it off stay valid.
    if web_lyrics:
        parts = f"{parts}|web"
    # Only remote processing appends a segment, so existing local cache entries stay valid.
    if remover_signature:
        parts = f"{parts}|{remover_signature}"
    raw = (
        f"{parts}|{item.video_id}|"
        f"{item.artist.strip().lower()}|{item.title.strip().lower()}|{item.duration_sec}"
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
        vocal_detector: VocalDetector | None = None,
        vocal_cache: VocalCache | None = None,
        vocal_timeout_sec: float = 180.0,
        search_budget_sec: float = SEARCH_BUDGET_SEC,
        backing_mode: Callable[[], str] | None = None,
        lyrics_source: Callable[[], str] | None = None,
        force_generated_lyrics: Callable[[], bool] | None = None,
        web_lyrics: Callable[[], bool] | None = None,
        remover: Any | None = None,
        remover_timeout_sec: float = 1800.0,
        timing_detector: Any | None = None,
        timing_timeout_sec: float = 180.0,
    ) -> None:
        self._store = store
        self._publish = publish
        self._youtube = youtube
        self._lyrics = lyrics
        self._aligner = aligner
        self._cache = cache
        self._timeout_sec = timeout_sec
        self._max_attempts = max(1, max_attempts)
        self._vocal_detector = vocal_detector
        self._vocal_cache = vocal_cache
        self._vocal_timeout_sec = vocal_timeout_sec
        self._search_budget_sec = search_budget_sec
        self._backing_mode = backing_mode or (lambda: BACKING_INSTRUMENTAL_SEARCH)
        self._lyrics_source = lyrics_source or (lambda: LYRICS_SOURCE_LLM_REFINE)
        self._force_generated_lyrics = force_generated_lyrics or (lambda: False)
        self._web_lyrics = web_lyrics or (lambda: False)
        self._remover = remover
        self._remover_timeout_sec = remover_timeout_sec
        self._timing_detector = timing_detector
        self._timing_timeout_sec = timing_timeout_sec
        self._task: asyncio.Task[None] | None = None
        self._lyrics_retries: dict[str, int] = {}

    def kick(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._task = asyncio.create_task(self._drain(), name="singsong-prep")
        self._task.add_done_callback(self._on_task_done)

    def _cache_key(self, item: SongItem) -> str:
        source = self._lyrics_source()
        signature = ""
        if source in {LYRICS_SOURCE_LLM_REFINE, LYRICS_SOURCE_QWEN} and self._remover is not None:
            resolver = getattr(
                self._remover,
                "llm_signature" if source == LYRICS_SOURCE_LLM_REFINE else "asr_signature",
                None,
            )
            if callable(resolver):
                signature = str(resolver() or "")
        remover_signature = ""
        resolver = getattr(self._remover, "cache_signature", None)
        if callable(resolver):
            remover_signature = str(resolver() or "")
        return prep_cache_key(
            item,
            self._backing_mode(),
            source,
            signature,
            remover_signature,
            force_generated=bool(self._force_generated_lyrics()),
            web_lyrics=bool(self._web_lyrics()),
        )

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
            except PrepRetryLater as exc:
                await asyncio.sleep(exc.delay_sec)
                continue
            except Exception:
                logger.exception("preparation failed for %s", song_id)
                item = self._store.find_song(song_id)
                if item is not None and item.phase is not Phase.READY:
                    lyrics = item.lyrics if item.lyrics and item.lyrics.synced else None
                    await self._finish(song_id, lyrics, decide_quality(lyrics, item.duration_sec))

    async def _set_phase(self, song_id: str, phase: Phase, **changes) -> bool:
        changes.setdefault("prep_stage", None)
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
        except LyricsThrottledError:
            raise
        except Exception:
            logger.exception("lyrics lookup failed for %s", item.title)
            return None

    async def _fit_lyric_timing(
        self, song_id: str, item: SongItem, doc: LyricsDoc | None
    ) -> LyricsDoc | None:
        """Shift a synced doc that timestamps another edit of the song onto this video's audio."""
        detector = self._timing_detector
        fetch_audio = getattr(self._youtube, "fetch_audio", None)
        if detector is None or fetch_audio is None or doc is None or not doc.synced:
            return doc
        reason = timing_check_skip_reason(
            doc, kind=item.kind, duration_sec=item.duration_sec
        )
        if reason is not None:
            logger.info("lyric timing check skipped for %r: %s", item.title, reason)
            return doc
        await self._set_progress(song_id, 5, stage="timing")
        try:
            audio_path = await asyncio.wait_for(
                asyncio.to_thread(fetch_audio, item.video_id), timeout=self._timeout_sec
            )
            words = await asyncio.wait_for(
                asyncio.to_thread(detector.transcribe_words, audio_path),
                timeout=self._timing_timeout_sec,
            )
        except Exception as exc:
            logger.warning("lyric timing check failed for %r: %s", item.title, exc)
            return doc
        estimate = estimate_offset(doc.lines, words)
        if estimate is None:
            return doc
        shifted = shift_lyrics(doc, estimate.shift_sec)
        if shifted is not None:
            shifted = sanitize_lyrics(shifted, item.duration_sec)
        if shifted is None or not shifted.synced:
            return doc
        logger.info(
            "lyrics timing shifted for %r by %+.2fs (%d of %d anchored lines agree)",
            item.title,
            estimate.shift_sec,
            estimate.lines,
            estimate.matched_lines,
        )
        return shifted

    async def _neural_sync_lyrics(
        self, song_id: str, item: SongItem, doc: LyricsDoc | None
    ) -> LyricsDoc | None:
        """Infer approximate line timings for plain lyrics from the song's own audio."""
        detector = self._timing_detector
        fetch_audio = getattr(self._youtube, "fetch_audio", None)
        if doc is None or doc.synced or not (doc.plain_text or "").strip():
            return doc
        if detector is None or fetch_audio is None:
            return doc
        if len(plain_lyric_lines(doc.plain_text)) < MIN_SYNCED_LINES:
            return doc
        await self._set_progress(song_id, 5, stage="sync")
        try:
            audio_path = await asyncio.wait_for(
                asyncio.to_thread(fetch_audio, item.video_id), timeout=self._timeout_sec
            )
            words = await asyncio.wait_for(
                asyncio.to_thread(detector.transcribe_words, audio_path),
                timeout=self._timing_timeout_sec,
            )
        except Exception as exc:
            logger.warning("neural lyric sync failed for %r: %s", item.title, exc)
            return doc
        synced = infer_line_timings(doc.plain_text, words, float(item.duration_sec))
        if synced is None:
            logger.info("neural lyric sync kept plain lyrics for %r (no confident anchors)", item.title)
            return doc
        logger.info(
            "neural synced lyrics for %r: %d lines timed from %d transcript words",
            item.title,
            len(synced.lines),
            len(words),
        )
        return synced

    async def _set_progress(
        self, song_id: str, progress: int, stage: str | None = None
    ) -> None:
        item = self._store.find_song(song_id)
        if item is None or item.phase is Phase.READY:
            return
        # The bar never moves backwards: a stage that starts after the remover failed (neural
        # sync, instrumental search) keeps the floor the remover reached instead of restarting
        # from its low starting percent.
        clamped = max(item.progress, max(0, min(100, int(progress))))
        if item.progress == clamped and item.prep_stage == stage:
            return
        updated = self._store.update_song(song_id, progress=clamped, prep_stage=stage)
        if updated is not None:
            await self._publish(self._store.state)

    async def _generate_backing(
        self, song_id: str, item: SongItem, doc: LyricsDoc | None
    ) -> BackingRemoval | None:
        """Run the neural vocal remover; None means fall back to instrumental search."""
        remover = self._remover
        if remover is None:
            logger.info("vocal remover selected for %r but no remover is configured", item.title)
            return None
        status = remover.status()
        if not status.available:
            logger.warning(
                "vocal remover unavailable for %r: %s; using instrumental search",
                item.title,
                status.reason,
            )
            return None
        if not await self._set_phase(song_id, Phase.SEPARATING_VOCALS, lyrics=doc, progress=5):
            return None

        loop = asyncio.get_running_loop()
        latest: dict[str, object] = {"pct": None, "stage": None}
        wake = asyncio.Event()

        def on_progress(pct: int, stage: str = "") -> None:
            # Remover 0-100 maps to song progress 5-97; ready finishes at 100.
            latest["pct"] = 5 + int(round(max(0, min(100, pct)) * 0.92))
            latest["stage"] = stage or None
            try:
                loop.call_soon_threadsafe(wake.set)
            except RuntimeError:
                pass

        async def pump() -> None:
            while True:
                await wake.wait()
                wake.clear()
                pct = latest["pct"]
                if pct is not None:
                    await self._set_progress(song_id, int(pct), latest["stage"])

        lyrics_known = (
            doc is not None and doc.synced and not self._force_generated_lyrics()
        )
        worker = asyncio.create_task(
            asyncio.to_thread(
                remover.generate,
                item,
                lyrics_known=lyrics_known,
                lyrics_source=self._lyrics_source(),
                web_lyrics=self._web_lyrics(),
                on_progress=on_progress,
            )
        )
        pump_task = asyncio.create_task(pump())
        try:
            removal = await asyncio.wait_for(worker, timeout=self._remover_timeout_sec)
        except Exception as exc:
            logger.warning(
                "vocal remover failed for %r: %s; using instrumental search", item.title, exc
            )
            return None
        finally:
            pump_task.cancel()
        logger.info(
            "vocal remover produced %s for %r in %.1fs (device %s, model %s)",
            removal.instrumental_audio,
            item.title,
            removal.seconds,
            removal.device,
            removal.model,
        )
        return removal

    async def _find_candidates(self, item: SongItem, progress=None):
        seen: dict[str, object] = {}
        deadline = time.monotonic() + self._search_budget_sec
        queries = build_queries(item.artist, item.title)
        for index, query in enumerate(queries, 1):
            remaining = deadline - time.monotonic()
            if remaining <= 1.0:
                logger.warning(
                    "instrumental search budget of %.0fs exhausted for %r",
                    self._search_budget_sec,
                    item.title,
                )
                break
            try:
                results = await asyncio.wait_for(
                    asyncio.to_thread(
                        self._youtube.search, query, SEARCH_RESULTS_PER_QUERY
                    ),
                    timeout=min(SEARCH_QUERY_TIMEOUT_SEC, remaining),
                )
            except Exception as exc:
                logger.warning("instrumental search failed for %r: %s", query, exc)
                continue
            for result in results:
                seen.setdefault(result.video_id, result)
            if progress is not None:
                await progress(index / max(1, len(queries)))
        return rank_instrumentals(item, list(seen.values()))[
            : max(self._max_attempts * 2, 5)
        ]

    async def _check_candidate_vocals(
        self, candidate, lyrics: LyricsDoc
    ) -> VocalCheckResult:
        """Audio-level vocal check for a candidate the caption gate could not rule out."""
        lines = [line.text for line in lyrics.lines]
        fingerprint = lyric_fingerprint(lines)
        detector = self._vocal_detector
        detector_id = detector.detector_id if detector is not None else "none"
        if detector is not None and self._vocal_cache is not None:
            cached = self._vocal_cache.get(candidate.video_id, detector_id, fingerprint)
            if cached is not None:
                logger.info(
                    "vocal check for %s served from cache: %s (%d words, %d matched lyric words; detector %s)",
                    candidate.video_id,
                    cached.verdict,
                    cached.words,
                    cached.matched_words,
                    detector_id,
                )
                return cached
        if detector is None:
            return VocalCheckResult(
                detector="none",
                verdict="unverifiable",
                lyrics_fingerprint=fingerprint,
                error="no vocal detector configured",
            )
        try:
            audio_path = await asyncio.wait_for(
                asyncio.to_thread(self._youtube.fetch_audio, candidate.video_id),
                timeout=self._timeout_sec,
            )
            result = await asyncio.wait_for(
                asyncio.to_thread(detector.check, audio_path, lines),
                timeout=self._vocal_timeout_sec,
            )
        except Exception as exc:
            logger.warning(
                "vocal check failed for instrumental candidate %s (%s): %s",
                candidate.video_id,
                detector_id,
                exc,
            )
            return VocalCheckResult(
                detector=detector_id,
                verdict="unverifiable",
                lyrics_fingerprint=fingerprint,
                error=str(exc) or exc.__class__.__name__,
            )
        logger.info(
            "vocal check for %s: %s (%d words, %d matched lyric words, %d lyric bigrams; detector %s)",
            candidate.video_id,
            result.verdict,
            result.words,
            result.matched_words,
            result.matched_bigrams,
            result.detector,
        )
        if self._vocal_cache is not None:
            self._vocal_cache.put(candidate.video_id, result)
        return result

    async def _best_alignment(self, item: SongItem, candidates, lyrics: LyricsDoc, progress=None):
        best = None
        attempts = 0
        detector_blocked = False
        vocal_check = getattr(self._youtube, "has_sung_vocals", None)
        for candidate in candidates:
            if attempts >= self._max_attempts:
                break
            if progress is not None:
                await progress(min(1.0, attempts / max(1, self._max_attempts)))
            if vocal_check is not None:
                try:
                    has_vocals = await asyncio.wait_for(
                        asyncio.to_thread(vocal_check, candidate.video_id),
                        timeout=30.0,
                    )
                except Exception as exc:
                    logger.warning(
                        "caption vocal check failed for %s: %s", candidate.video_id, exc
                    )
                    has_vocals = False
                if has_vocals:
                    logger.info(
                        "skipping instrumental candidate %s: auto captions contain sung lyrics",
                        candidate.video_id,
                    )
                    continue
            audio_vocals = await self._check_candidate_vocals(candidate, lyrics)
            if audio_vocals.verdict == "vocals":
                logger.info(
                    "skipping instrumental candidate %s: audio contains sung lyrics "
                    "(%d matched lyric words, %d lyric bigrams; detector %s)",
                    candidate.video_id,
                    audio_vocals.matched_words,
                    audio_vocals.matched_bigrams,
                    audio_vocals.detector,
                )
                continue
            if audio_vocals.verdict != "clean":
                detector_blocked = True
                attempts += 1
                logger.warning(
                    "instrumental candidate %s not verified: vocal check unavailable (%s)",
                    candidate.video_id,
                    audio_vocals.error or audio_vocals.verdict,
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
                return best, detector_blocked
        return best, detector_blocked

    async def _prepare(self, song_id: str) -> None:
        item = self._store.find_song(song_id)
        if item is None or item.phase is Phase.READY:
            return

        mode = self._backing_mode()
        cache_key = self._cache_key(item)
        if self._cache is not None:
            cached = self._cache.get(cache_key)
            if cached is not None:
                await self._apply(song_id, cached)
                return

        if not await self._set_phase(song_id, Phase.FINDING_LYRICS, progress=2):
            return
        cacheable = True
        try:
            raw_doc = await self._lookup_lyrics(item)
        except LyricsThrottledError as exc:
            attempts = self._lyrics_retries.get(song_id, 0) + 1
            if attempts <= MAX_LYRICS_THROTTLE_RETRIES:
                self._lyrics_retries[song_id] = attempts
                logger.warning(
                    "lyrics lookup throttled for %r (attempt %d/%d); retrying shortly",
                    item.title,
                    attempts,
                    MAX_LYRICS_THROTTLE_RETRIES,
                )
                raise PrepRetryLater(LYRICS_RETRY_DELAY_SEC) from exc
            logger.warning(
                "lyrics lookup still throttled for %r; continuing without a lyrics answer",
                item.title,
            )
            raw_doc = None
            # A rate-limited lookup says nothing about the song: never store its outcome.
            cacheable = False
        self._lyrics_retries.pop(song_id, None)
        doc = sanitize_lyrics(raw_doc, item.duration_sec)
        doc = await self._fit_lyric_timing(song_id, item, doc)

        if mode == BACKING_VOCAL_REMOVER:
            removal = await self._generate_backing(song_id, item, doc)
            if removal is not None:
                lyrics = doc
                generated = sanitize_lyrics(removal.lyrics, item.duration_sec)
                if (
                    generated is not None
                    and generated.synced
                    and (
                        self._force_generated_lyrics()
                        or lyrics is None
                        or not lyrics.synced
                    )
                ):
                    lyrics = generated
                elif lyrics is None:
                    lyrics = generated
                decision = generated_instrumental_decision(lyrics, removal.instrumental_audio)
                await self._finish(song_id, lyrics, decision, cache=cacheable)
                return
            # Remover unavailable or failed: fall back to the instrumental search flow.

        if doc is None:
            await self._finish(
                song_id, None, decide_quality(None, item.duration_sec), cache=cacheable
            )
            return
        if not doc.synced:
            doc = await self._neural_sync_lyrics(song_id, item, doc) or doc
        if not doc.synced:
            await self._finish(
                song_id, doc, decide_quality(doc, item.duration_sec), cache=cacheable
            )
            return

        current = self._store.find_song(song_id)
        floor = current.progress if current is not None else 8
        # The remover may have got far before failing: keep the bar monotonic and fit the
        # search and alignment stages into the remaining band above it.
        search_start = max(8, floor)
        remaining = max(0, 97 - search_start)
        search_end = search_start + int(round(remaining * 0.4))
        align_start = search_end

        if not await self._set_phase(
            song_id, Phase.FINDING_INSTRUMENTAL, lyrics=doc, progress=search_start
        ):
            return

        async def search_progress(fraction: float) -> None:
            await self._set_progress(
                song_id, search_start + int(round(fraction * (search_end - search_start)))
            )

        candidates = await self._find_candidates(item, progress=search_progress)
        if not candidates:
            await self._finish(
                song_id, doc, decide_quality(doc, item.duration_sec), cache=cacheable
            )
            return

        if not await self._set_phase(song_id, Phase.ALIGNING, progress=align_start):
            return

        async def align_progress(fraction: float) -> None:
            await self._set_progress(
                song_id, align_start + int(round(fraction * (97 - align_start)))
            )

        best, detector_blocked = await self._best_alignment(
            item, candidates, doc, progress=align_progress
        )
        if best is None:
            if detector_blocked:
                await self._finish(
                    song_id, doc, unverified_instrumental_decision(), cache=cacheable
                )
            else:
                await self._finish(
                    song_id, doc, decide_quality(doc, item.duration_sec), cache=cacheable
                )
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
        await self._finish(song_id, doc, decision, alignment=alignment, cache=cacheable)

    async def _finish(
        self,
        song_id: str,
        lyrics: LyricsDoc | None,
        decision: QualityDecision,
        *,
        alignment: Alignment | None = None,
        cache: bool = True,
    ) -> None:
        item = self._store.find_song(song_id)
        if item is None:
            return
        outcome = PreparedOutcome(
            lyrics=lyrics,
            tier=decision.tier,
            playback=decision.playback,
            instrumental_video_id=decision.instrumental_video_id,
            instrumental_audio=decision.instrumental_audio,
            shift_sec=decision.shift_sec,
            skip_suggested=decision.skip_suggested,
            alignment=alignment if decision.instrumental_video_id else None,
        )
        if self._cache is not None and cache:
            self._cache.put(self._cache_key(item), outcome)
        await self._apply(song_id, outcome)

    async def _apply(self, song_id: str, outcome: PreparedOutcome) -> None:
        updated = self._store.update_song(
            song_id,
            phase=Phase.READY,
            tier=outcome.tier,
            playback=outcome.playback,
            backing=None,
            instrumental_video_id=outcome.instrumental_video_id,
            instrumental_audio=outcome.instrumental_audio,
            shift_sec=outcome.shift_sec,
            skip_suggested=outcome.skip_suggested,
            lyrics=outcome.lyrics,
            alignment=outcome.alignment,
            note=None,
            progress=100,
            prep_stage=None,
            prep_version=PREP_VERSION,
        )
        if updated is not None:
            await self._publish(self._store.state)
