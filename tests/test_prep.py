import hashlib
import time
from pathlib import Path

import pytest

from singsong.models import (
    Alignment,
    LyricLine,
    LyricsDoc,
    Phase,
    Playback,
    SearchResult,
    SongInput,
    SongItem,
    Tier,
)
from singsong.backing_remover import BackingRemoval, RemoverStatus
from singsong.lyrics import LyricsThrottledError
from singsong.prep import PrepCache, PrepManager, PreparedOutcome, prep_cache_key
from singsong.room import RoomStore
from singsong.vocal_detect import VocalCache, VocalCheckResult, lyric_fingerprint

DEFAULT_DETECTOR = object()


def make_song(video_id="origAAAAAAA", title="Creep", artist="Radiohead", duration=200, kind="video"):
    return SongInput(
        video_id=video_id,
        title=title,
        artist=artist,
        duration_sec=duration,
        thumbnail_url="x",
        kind=kind,
    )


def synced(duration=200.0, n=10):
    return LyricsDoc(
        source="test",
        synced=True,
        duration_sec=duration,
        lines=[LyricLine(start_sec=5.0 + i * 10.0, text=f"line {i}") for i in range(n)],
    )


def timed_doc(shift=0.0, n=12):
    return LyricsDoc(
        source="lrclib",
        synced=True,
        duration_sec=200.0,
        lines=[
            LyricLine(start_sec=5.0 + i * 10.0, text=f"verse{i} chorus{i} bridge{i}")
            for i in range(n)
        ],
    )


def transcript_words(doc, shift=0.0):
    words = []
    for line in doc.lines:
        first, second, third = line.text.split()
        words.append((first, line.start_sec + shift))
        words.append((second, line.start_sec + shift + 2.0))
        words.append((third, line.start_sec + shift + 4.0))
    return words


class FakeTimingDetector:
    def __init__(self, words=None, error=None):
        self.words = words or []
        self.error = error
        self.calls = []

    def transcribe_words(self, audio_path):
        self.calls.append(Path(audio_path).stem)
        if self.error is not None:
            raise self.error
        return list(self.words)


def candidate(video_id="instBBBBBBB", title="Radiohead - Creep (Instrumental)", duration=200):
    return SearchResult(
        video_id=video_id,
        title=title,
        channel="Channel",
        duration_sec=duration,
        thumbnail_url="x",
    )


class FakeYouTube:
    def __init__(self, candidates=None, vocal_ids=None, search_delay=0.0):
        self.candidates = candidates or []
        self.vocal_ids = set(vocal_ids or [])
        self.queries = []
        self.limits = []
        self.vocal_checks = []
        self.audio_fetches = []
        self.search_delay = search_delay

    def search(self, query, limit=8):
        self.queries.append(query)
        self.limits.append(limit)
        if self.search_delay:
            time.sleep(self.search_delay)
        return list(self.candidates)

    def has_sung_vocals(self, video_id):
        self.vocal_checks.append(video_id)
        return video_id in self.vocal_ids

    def fetch_audio(self, video_id):
        self.audio_fetches.append(video_id)
        return Path(f"{video_id}.webm")


class FakeDetector:
    detector_id = "fake-detector-v1"

    def __init__(self, verdicts=None, default="clean", error=None, delay=0.0):
        self.verdicts = verdicts or {}
        self.default = default
        self.error = error
        self.delay = delay
        self.calls = []

    def check(self, audio_path, lyrics_lines):
        self.calls.append((Path(audio_path).stem, tuple(lyrics_lines)))
        if self.delay:
            time.sleep(self.delay)
        if self.error is not None:
            raise self.error
        value = self.verdicts.get(Path(audio_path).stem, self.default)
        if isinstance(value, Exception):
            raise value
        fingerprint = lyric_fingerprint(lyrics_lines)
        if value == "vocals":
            return VocalCheckResult(
                detector=self.detector_id,
                verdict="vocals",
                words=180,
                matched_words=24,
                matched_bigrams=30,
                lyrics_fingerprint=fingerprint,
            )
        return VocalCheckResult(
            detector=self.detector_id, verdict=value, lyrics_fingerprint=fingerprint
        )


class FakeLyrics:
    def __init__(self, docs):
        self.docs = docs
        self.calls = []

    def lookup(self, artist, title, duration):
        self.calls.append((artist, title, duration))
        value = self.docs.get(title)
        if isinstance(value, Exception):
            raise value
        return value


class FakeAligner:
    def __init__(self, results=None):
        self.results = results or {}
        self.calls = []

    def align(self, original_video_id, instrumental_video_id):
        self.calls.append((original_video_id, instrumental_video_id))
        value = self.results[instrumental_video_id]
        if isinstance(value, Exception):
            raise value
        return value


def build(
    tmp_path,
    *,
    docs=None,
    candidates=None,
    alignments=None,
    cache=None,
    vocal_ids=None,
    detector=DEFAULT_DETECTOR,
    vocal_cache=None,
    vocal_timeout_sec=None,
    search_delay=0.0,
    search_budget_sec=None,
    youtube=None,
    backing_mode=None,
    lyrics_source=None,
    force_generated_lyrics=None,
    web_lyrics=None,
    remover=None,
    timing_detector=None,
    lyrics=None,
):
    ids = iter([f"song-{i}" for i in range(1, 30)])
    store = RoomStore(tmp_path / "state.json", room_code="ABCD", id_factory=lambda: next(ids))
    events = []

    async def publish(state):
        events.append(state.model_copy(deep=True))

    lyrics = lyrics or FakeLyrics({"Creep": synced()} if docs is None else docs)
    youtube = youtube or FakeYouTube(candidates or [], vocal_ids, search_delay=search_delay)
    aligner = FakeAligner(alignments or {})
    if detector is DEFAULT_DETECTOR:
        detector = FakeDetector()
    extra = {}
    if vocal_timeout_sec is not None:
        extra["vocal_timeout_sec"] = vocal_timeout_sec
    if search_budget_sec is not None:
        extra["search_budget_sec"] = search_budget_sec
    if backing_mode is not None:
        extra["backing_mode"] = backing_mode
    if lyrics_source is not None:
        extra["lyrics_source"] = lyrics_source
    if force_generated_lyrics is not None:
        extra["force_generated_lyrics"] = force_generated_lyrics
    if web_lyrics is not None:
        extra["web_lyrics"] = web_lyrics
    if remover is not None:
        extra["remover"] = remover
    if timing_detector is not None:
        extra["timing_detector"] = timing_detector
    manager = PrepManager(
        store,
        publish,
        youtube,
        lyrics,
        aligner,
        cache,
        timeout_sec=5.0,
        max_attempts=3,
        vocal_detector=detector,
        vocal_cache=vocal_cache,
        **extra,
    )
    return manager, store, lyrics, youtube, aligner, events


async def test_no_lyrics_finishes_with_skip_suggested(tmp_path):
    manager, store, lyrics, youtube, aligner, events = build(tmp_path, docs={"Creep": None})
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.phase is Phase.READY
    assert got.tier is Tier.NO_LYRICS
    assert got.playback is Playback.ORIGINAL
    assert got.skip_suggested is True
    assert lyrics.calls == [("Radiohead", "Creep", 200)]
    assert youtube.queries == [] and aligner.calls == []


async def test_plain_lyrics_skips_instrumental_work(tmp_path):
    plain = LyricsDoc(source="lrclib", synced=False, plain_text="hello\nworld")
    manager, store, lyrics, youtube, aligner, events = build(tmp_path, docs={"Creep": plain})
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.phase is Phase.READY
    assert got.tier is Tier.PLAIN_LYRICS
    assert got.playback is Playback.ORIGINAL
    assert youtube.queries == [] and aligner.calls == []


async def test_synced_lyrics_without_instrumental_uses_original(tmp_path):
    manager, store, lyrics, youtube, aligner, events = build(tmp_path, candidates=[])
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.tier is Tier.VOCAL_SYNCED
    assert got.playback is Playback.ORIGINAL
    assert got.lyrics is not None and got.lyrics.synced
    assert youtube.queries, "the instrumental queries should have run"
    assert aligner.calls == []


async def test_lyric_timing_shift_realigns_synced_lyrics_to_the_video(tmp_path):
    doc = timed_doc()
    detector = FakeTimingDetector(transcript_words(doc, shift=12.0))
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path, docs={"Creep": doc}, candidates=[], timing_detector=detector
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.tier is Tier.VOCAL_SYNCED
    assert got.lyrics is not None and got.lyrics.synced
    assert got.lyrics.lines[0].start_sec == pytest.approx(17.0)
    assert got.lyrics.lines[-1].start_sec == pytest.approx(127.0)
    assert detector.calls == ["origAAAAAAA"]
    assert "origAAAAAAA" in youtube.audio_fetches


async def test_lyric_timing_keeps_lyrics_that_already_match_the_video(tmp_path):
    doc = timed_doc()
    detector = FakeTimingDetector(transcript_words(doc, shift=0.3))
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path, docs={"Creep": doc}, candidates=[], timing_detector=detector
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None and got.lyrics is not None
    assert got.lyrics.lines[0].start_sec == pytest.approx(5.0)
    assert got.tier is Tier.VOCAL_SYNCED
    assert detector.calls == ["origAAAAAAA"]


async def test_lyric_timing_failure_keeps_the_original_doc(tmp_path):
    doc = timed_doc()
    detector = FakeTimingDetector(error=RuntimeError("whisper model unavailable"))
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path, docs={"Creep": doc}, candidates=[], timing_detector=detector
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None and got.lyrics is not None
    assert got.lyrics.lines[0].start_sec == pytest.approx(5.0)
    assert got.tier is Tier.VOCAL_SYNCED


async def test_lyric_timing_skips_plain_lyrics(tmp_path):
    plain = LyricsDoc(source="lrclib", synced=False, plain_text="hello\nworld")
    detector = FakeTimingDetector([("hello", 1.0)])
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path, docs={"Creep": plain}, timing_detector=detector
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None and got.tier is Tier.PLAIN_LYRICS
    assert detector.calls == [] and youtube.audio_fetches == []


def plain_doc_and_words(count=10):
    lines = [f"verse{i} chorus{i} bridge{i}" for i in range(count)]
    words = [
        (token, 10.0 + index * 10.0 + offset * 2.0)
        for index, line in enumerate(lines)
        for offset, token in enumerate(line.split())
    ]
    return LyricsDoc(source="lrclib", synced=False, plain_text="\n".join(lines)), words


async def test_plain_lyrics_get_neural_line_timings(tmp_path):
    plain, words = plain_doc_and_words()
    detector = FakeTimingDetector(words)
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path, docs={"Creep": plain}, timing_detector=detector
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.phase is Phase.READY
    assert got.tier is Tier.NEURAL_SYNCED
    assert got.playback is Playback.ORIGINAL
    assert got.lyrics is not None and got.lyrics.synced
    assert got.lyrics.source == "neural-sync"
    assert got.lyrics.timing == "line"
    assert got.lyrics.lines[0].start_sec == pytest.approx(10.0)
    assert got.lyrics.lines[9].start_sec == pytest.approx(100.0)
    assert detector.calls == ["origAAAAAAA"]
    assert "origAAAAAAA" in youtube.audio_fetches
    assert aligner.calls == []


async def test_neural_sync_failure_keeps_plain_lyrics(tmp_path):
    plain, _ = plain_doc_and_words()
    detector = FakeTimingDetector(error=RuntimeError("whisper model unavailable"))
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path, docs={"Creep": plain}, timing_detector=detector
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.tier is Tier.PLAIN_LYRICS
    assert got.playback is Playback.ORIGINAL
    assert got.lyrics is not None and not got.lyrics.synced
    assert youtube.audio_fetches == ["origAAAAAAA"]
    assert youtube.queries == []


async def test_neural_sync_without_anchors_keeps_plain_lyrics(tmp_path):
    plain, _ = plain_doc_and_words()
    detector = FakeTimingDetector([("zebra", 3.0)])
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path, docs={"Creep": plain}, timing_detector=detector
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.tier is Tier.PLAIN_LYRICS
    assert got.lyrics is not None and not got.lyrics.synced
    assert youtube.queries == []


async def test_lyric_timing_is_skipped_for_the_official_song_track(tmp_path):
    doc = timed_doc()
    detector = FakeTimingDetector(transcript_words(doc, shift=12.0))
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path, docs={"Creep": doc}, candidates=[], timing_detector=detector
    )
    item = store.add_song(make_song(kind="song"))
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None and got.lyrics is not None
    assert got.lyrics.lines[0].start_sec == pytest.approx(5.0)
    assert detector.calls == []
    assert youtube.audio_fetches == []


async def test_lyric_timing_is_skipped_for_a_word_synced_record_at_the_tracks_duration(tmp_path):
    doc = timed_doc().model_copy(update={"timing": "word"})
    detector = FakeTimingDetector(transcript_words(doc, shift=12.0))
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path, docs={"Creep": doc}, candidates=[], timing_detector=detector
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None and got.lyrics is not None
    assert got.lyrics.lines[0].start_sec == pytest.approx(5.0)
    assert detector.calls == []
    assert youtube.audio_fetches == []


async def test_lyric_timing_runs_for_a_word_synced_record_of_another_duration(tmp_path):
    doc = timed_doc().model_copy(update={"timing": "word", "duration_sec": 204.0})
    detector = FakeTimingDetector(transcript_words(timed_doc(), shift=10.0))
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path, docs={"Creep": doc}, candidates=[], timing_detector=detector
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None and got.lyrics is not None
    assert got.lyrics.lines[0].start_sec == pytest.approx(15.0)
    assert detector.calls == ["origAAAAAAA"]


async def test_verified_instrumental_outcome(tmp_path):
    alignment = Alignment(offset_sec=4.2, standard_score=12.5, duration_delta_sec=2.0)
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        candidates=[candidate()],
        alignments={"instBBBBBBB": alignment},
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.phase is Phase.READY
    assert got.tier is Tier.INSTRUMENTAL_VERIFIED
    assert got.playback is Playback.INSTRUMENTAL
    assert got.instrumental_video_id == "instBBBBBBB"
    assert got.shift_sec == pytest.approx(4.2)
    assert got.alignment == alignment


@pytest.mark.parametrize(
    "score",
    [9.9, 7.0, 3.0, 0.0],
)
async def test_unverified_instrumental_falls_back_to_original(tmp_path, score):
    alignment = Alignment(offset_sec=4.2, standard_score=score, duration_delta_sec=2.0)
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        candidates=[candidate()],
        alignments={"instBBBBBBB": alignment},
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.phase is Phase.READY
    assert got.tier is Tier.INSTRUMENTAL_UNVERIFIED
    assert got.playback is Playback.ORIGINAL
    assert got.instrumental_video_id is None
    assert got.shift_sec == 0.0
    assert got.alignment is None
    assert got.lyrics is not None and got.lyrics.synced
    assert aligner.calls == [("origAAAAAAA", "instBBBBBBB")]


async def test_vocal_caption_candidate_is_skipped(tmp_path):
    candidates = [
        candidate("vocalAAAAAA", "Radiohead - Creep (Instrumental)", duration=200),
        candidate("instBBBBBBB", "Radiohead - Creep (Karaoke Version)", duration=200),
    ]
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        candidates=candidates,
        alignments={
            "vocalAAAAAA": Alignment(offset_sec=0.0, standard_score=21.0, duration_delta_sec=0.0),
            "instBBBBBBB": Alignment(offset_sec=1.0, standard_score=13.0, duration_delta_sec=0.0),
        },
        vocal_ids={"vocalAAAAAA"},
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.tier is Tier.INSTRUMENTAL_VERIFIED
    assert got.instrumental_video_id == "instBBBBBBB"
    assert youtube.vocal_checks == ["vocalAAAAAA", "instBBBBBBB"]
    assert aligner.calls == [("origAAAAAAA", "instBBBBBBB")]


async def test_failed_candidate_falls_through_to_next(tmp_path):
    candidates = [
        candidate("instBBBBBBB", "Radiohead - Creep (Instrumental)"),
        candidate("karaokeBBBB", "Radiohead - Creep (Karaoke Version)"),
    ]
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        candidates=candidates,
        alignments={
            "instBBBBBBB": RuntimeError("download failed"),
            "karaokeBBBB": Alignment(offset_sec=1.5, standard_score=13.0, duration_delta_sec=0.5),
        },
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.tier is Tier.INSTRUMENTAL_VERIFIED
    assert got.instrumental_video_id == "karaokeBBBB"
    assert aligner.calls == [
        ("origAAAAAAA", "instBBBBBBB"),
        ("origAAAAAAA", "karaokeBBBB"),
    ]


async def test_all_alignment_failures_fall_back_to_original(tmp_path):
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        candidates=[candidate()],
        alignments={"instBBBBBBB": RuntimeError("download failed")},
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.tier is Tier.VOCAL_SYNCED
    assert got.playback is Playback.ORIGINAL
    assert got.instrumental_video_id is None


def test_prep_cache_round_trip(tmp_path):
    cache = PrepCache(tmp_path / "cache")
    outcome = PreparedOutcome(
        lyrics=synced(),
        tier=Tier.INSTRUMENTAL_VERIFIED,
        playback=Playback.INSTRUMENTAL,
        instrumental_video_id="instBBBBBBB",
        shift_sec=4.2,
        alignment=Alignment(offset_sec=4.2, standard_score=13.0, duration_delta_sec=0.2),
    )
    key = prep_cache_key(SongItem(**make_song().model_dump(), id="seed"))
    assert key == prep_cache_key(SongItem(**make_song().model_dump(), id="other"))
    cache.put(key, outcome)
    assert cache.get(key) == outcome


async def test_prep_cache_hit_skips_dependencies(tmp_path):
    cache = PrepCache(tmp_path / "cache")
    key = prep_cache_key(SongItem(**make_song().model_dump(), id="seed"))
    cache.put(
        key,
        PreparedOutcome(
            lyrics=synced(),
            tier=Tier.INSTRUMENTAL_VERIFIED,
            playback=Playback.INSTRUMENTAL,
            instrumental_video_id="instBBBBBBB",
            shift_sec=4.2,
            alignment=Alignment(offset_sec=4.2, standard_score=13.0, duration_delta_sec=0.2),
        ),
    )
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        docs={"Creep": RuntimeError("lyrics must not be called on a cache hit")},
        cache=cache,
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.phase is Phase.READY
    assert got.tier is Tier.INSTRUMENTAL_VERIFIED
    assert lyrics.calls == [] and youtube.queries == [] and aligner.calls == []


async def test_prep_cache_hit_broadcast_is_newer_than_the_queued_snapshot(tmp_path):
    cache = PrepCache(tmp_path / "cache")
    key = prep_cache_key(SongItem(**make_song().model_dump(), id="seed"))
    cache.put(
        key,
        PreparedOutcome(
            lyrics=synced(),
            tier=Tier.INSTRUMENTAL_GENERATED,
            playback=Playback.GENERATED,
            instrumental_audio="/media/backing/origAAAAAAA.mp3",
        ),
    )
    manager, store, lyrics, youtube, aligner, events = build(tmp_path, cache=cache)
    current = store.add_song(make_song(video_id="currAAAAAAA", title="Current"))
    store.update_song(
        current.id,
        phase=Phase.READY,
        tier=Tier.VOCAL_SYNCED,
        playback=Playback.ORIGINAL,
        progress=100,
    )
    events.clear()
    store.add_song(make_song())
    queued = store.state.model_copy(deep=True)
    assert queued.queue[0].phase is Phase.QUEUED

    await manager.drain()

    assert store.state.revision > queued.revision
    assert events[-1].revision == store.state.revision
    assert events[-1].queue[0].phase is Phase.READY
    assert events[-1].queue[0].tier is Tier.INSTRUMENTAL_GENERATED


def _legacy_prep_key_for_version(version, item):
    raw = (
        f"{version}|{item.video_id}|{item.artist.strip().lower()}|"
        f"{item.title.strip().lower()}|{item.duration_sec}"
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


async def test_cache_version_bump_invalidates_unverified_outcomes(tmp_path):
    from singsong.quality import PREP_VERSION

    cache = PrepCache(tmp_path / "cache")
    item = SongItem(**make_song().model_dump(), id="seed")
    legacy_key = _legacy_prep_key_for_version(PREP_VERSION - 1, item)
    assert legacy_key != prep_cache_key(item)
    cache.put(
        legacy_key,
        PreparedOutcome(
            lyrics=synced(),
            tier=Tier.INSTRUMENTAL_UNVERIFIED,
            playback=Playback.INSTRUMENTAL,
            instrumental_video_id="instBBBBBBB",
            shift_sec=4.2,
        ),
    )
    alignment = Alignment(offset_sec=4.2, standard_score=7.0, duration_delta_sec=2.0)
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        candidates=[candidate()],
        alignments={"instBBBBBBB": alignment},
        cache=cache,
    )
    added = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(added.id)
    assert got is not None
    assert got.phase is Phase.READY
    assert got.tier is Tier.INSTRUMENTAL_UNVERIFIED
    assert got.playback is Playback.ORIGINAL
    assert got.instrumental_video_id is None
    assert lyrics.calls and aligner.calls, "the stale cache entry must be ignored"
    assert (tmp_path / "cache" / f"{prep_cache_key(item)}.json").exists()


async def test_prep_drain_prioritises_now_playing_then_queue_order(tmp_path):
    docs = {"A": synced(), "B": synced(), "C": synced()}
    manager, store, lyrics, youtube, aligner, events = build(tmp_path, docs=docs)
    store.add_song(make_song("vidAAAAAAAA", "A", "X"))
    store.add_song(make_song("vidBBBBBBBB", "B", "X"))
    store.add_song(make_song("vidCCCCCCCC", "C", "X"))
    await manager.drain()
    assert [title for _, title, _ in lyrics.calls] == ["A", "B", "C"]


VERIFIED = Alignment(offset_sec=1.0, standard_score=13.0, duration_delta_sec=0.0)


async def test_audio_vocal_candidate_is_skipped(tmp_path):
    candidates = [
        candidate("vocalAAAAAA", "Radiohead - Creep (Instrumental)", duration=200),
        candidate("instBBBBBBB", "Radiohead - Creep (Karaoke Version)", duration=200),
    ]
    detector = FakeDetector(verdicts={"vocalAAAAAA": "vocals"})
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        candidates=candidates,
        alignments={"vocalAAAAAA": VERIFIED, "instBBBBBBB": VERIFIED},
        detector=detector,
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.tier is Tier.INSTRUMENTAL_VERIFIED
    assert got.instrumental_video_id == "instBBBBBBB"
    assert [video for video, _ in detector.calls] == ["vocalAAAAAA", "instBBBBBBB"]
    assert youtube.audio_fetches == ["vocalAAAAAA", "instBBBBBBB"]
    assert aligner.calls == [("origAAAAAAA", "instBBBBBBB")]


async def test_audio_vocal_candidate_seen_by_detector_after_caption_gate(tmp_path):
    candidates = [
        candidate("vocalAAAAAA", "Radiohead - Creep (Instrumental)", duration=200),
        candidate("instBBBBBBB", "Radiohead - Creep (Karaoke Version)", duration=200),
    ]
    detector = FakeDetector()
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        candidates=candidates,
        alignments={"instBBBBBBB": VERIFIED},
        detector=detector,
        vocal_ids={"vocalAAAAAA"},
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None and got.instrumental_video_id == "instBBBBBBB"
    assert youtube.vocal_checks == ["vocalAAAAAA", "instBBBBBBB"]
    assert [video for video, _ in detector.calls] == ["instBBBBBBB"]
    assert youtube.audio_fetches == ["instBBBBBBB"]


async def test_genuine_audio_candidate_is_accepted_with_detector_inputs(tmp_path):
    detector = FakeDetector()
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        candidates=[candidate()],
        alignments={"instBBBBBBB": VERIFIED},
        detector=detector,
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.tier is Tier.INSTRUMENTAL_VERIFIED
    assert got.playback is Playback.INSTRUMENTAL
    assert got.instrumental_video_id == "instBBBBBBB"
    (video_id, lyric_lines), = detector.calls
    assert video_id == "instBBBBBBB"
    assert len(lyric_lines) == 10 and lyric_lines[0] == "line 0"


async def test_detector_error_falls_back_to_original_unverified(tmp_path):
    detector = FakeDetector(error=RuntimeError("model missing"))
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        candidates=[candidate()],
        alignments={"instBBBBBBB": VERIFIED},
        detector=detector,
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.phase is Phase.READY
    assert got.tier is Tier.INSTRUMENTAL_UNVERIFIED
    assert got.playback is Playback.ORIGINAL
    assert got.instrumental_video_id is None
    assert got.shift_sec == 0.0
    assert got.alignment is None
    assert got.lyrics is not None and got.lyrics.synced
    assert aligner.calls == []
    assert len(detector.calls) == 1


async def test_detector_timeout_falls_back_to_original_unverified(tmp_path):
    detector = FakeDetector(delay=0.4)
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        candidates=[candidate()],
        alignments={"instBBBBBBB": VERIFIED},
        detector=detector,
        vocal_timeout_sec=0.05,
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.tier is Tier.INSTRUMENTAL_UNVERIFIED
    assert got.playback is Playback.ORIGINAL
    assert got.instrumental_video_id is None
    assert aligner.calls == []


async def test_missing_detector_falls_back_to_original_unverified(tmp_path):
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        candidates=[candidate()],
        alignments={"instBBBBBBB": VERIFIED},
        detector=None,
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.tier is Tier.INSTRUMENTAL_UNVERIFIED
    assert got.playback is Playback.ORIGINAL
    assert got.instrumental_video_id is None
    assert youtube.audio_fetches == []
    assert aligner.calls == []


async def test_detector_failure_then_clean_candidate_is_verified(tmp_path):
    candidates = [
        candidate("instBBBBBBB", "Radiohead - Creep (Instrumental)", duration=200),
        candidate("karaokeBBBB", "Radiohead - Creep (Karaoke Version)", duration=200),
    ]
    detector = FakeDetector(verdicts={"instBBBBBBB": RuntimeError("decode failed")})
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        candidates=candidates,
        alignments={"karaokeBBBB": VERIFIED},
        detector=detector,
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.tier is Tier.INSTRUMENTAL_VERIFIED
    assert got.instrumental_video_id == "karaokeBBBB"
    assert aligner.calls == [("origAAAAAAA", "karaokeBBBB")]


async def test_vocal_cache_hit_skips_audio_fetch_and_detector(tmp_path):
    cache = VocalCache(tmp_path / "vocal_cache")
    first_detector = FakeDetector()
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path / "run1",
        candidates=[candidate()],
        alignments={"instBBBBBBB": VERIFIED},
        detector=first_detector,
        vocal_cache=cache,
    )
    item = store.add_song(make_song())
    await manager.drain()
    assert len(first_detector.calls) == 1
    assert youtube.audio_fetches == ["instBBBBBBB"]
    assert list(cache.directory.glob("instBBBBBBB__*.json"))

    second_detector = FakeDetector()
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path / "run2",
        candidates=[candidate()],
        alignments={"instBBBBBBB": VERIFIED},
        detector=second_detector,
        vocal_cache=cache,
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.tier is Tier.INSTRUMENTAL_VERIFIED
    assert got.instrumental_video_id == "instBBBBBBB"
    assert second_detector.calls == []
    assert youtube.audio_fetches == []
    assert aligner.calls == [("origAAAAAAA", "instBBBBBBB")]


async def test_vocal_cache_ignores_different_lyric_lines(tmp_path):
    cache = VocalCache(tmp_path / "vocal_cache")
    first_detector = FakeDetector()
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path / "run1",
        candidates=[candidate()],
        alignments={"instBBBBBBB": VERIFIED},
        detector=first_detector,
        vocal_cache=cache,
    )
    store.add_song(make_song())
    await manager.drain()
    assert len(first_detector.calls) == 1

    other_lyrics = LyricsDoc(
        source="test",
        synced=True,
        duration_sec=200.0,
        lines=[LyricLine(start_sec=5.0 + i * 10.0, text=f"other {i}") for i in range(10)],
    )
    second_detector = FakeDetector()
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path / "run2",
        docs={"Creep": other_lyrics},
        candidates=[candidate()],
        alignments={"instBBBBBBB": VERIFIED},
        detector=second_detector,
        vocal_cache=cache,
    )
    store.add_song(make_song())
    await manager.drain()
    assert len(second_detector.calls) == 1


async def test_vocal_rejections_do_not_consume_alignment_attempts(tmp_path):
    candidates = [
        candidate("vocal1AAAAA", "Radiohead - Creep (Instrumental)", duration=200),
        candidate("vocal2AAAAA", "Radiohead - Creep (Instrumental)", duration=200),
        candidate("vocal3AAAAA", "Radiohead - Creep (Instrumental)", duration=200),
        candidate("instBBBBBBB", "Radiohead - Creep (Karaoke Version)", duration=200),
    ]
    detector = FakeDetector(
        verdicts={"vocal1AAAAA": "vocals", "vocal2AAAAA": "vocals", "vocal3AAAAA": "vocals"}
    )
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        candidates=candidates,
        alignments={"instBBBBBBB": VERIFIED},
        detector=detector,
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.tier is Tier.INSTRUMENTAL_VERIFIED
    assert got.instrumental_video_id == "instBBBBBBB"


async def test_candidate_discovery_runs_expanded_queries_with_eight_results(tmp_path):
    manager, store, lyrics, youtube, aligner, events = build(tmp_path, candidates=[])
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert len(youtube.queries) == 10
    assert set(youtube.limits) == {8}
    assert youtube.queries[0] == "Radiohead Creep instrumental"
    assert '"Radiohead" "Creep" instrumental' in youtube.queries
    assert "Creep off vocal" in youtube.queries


async def test_candidate_discovery_stops_at_search_budget(tmp_path):
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path, candidates=[], search_delay=0.4, search_budget_sec=1.2
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.tier is Tier.VOCAL_SYNCED
    assert len(youtube.queries) == 1


async def test_candidate_search_timeout_skips_query_and_continues(tmp_path, monkeypatch):
    class SlowFirstYouTube(FakeYouTube):
        def search(self, query, limit=8):
            self.queries.append(query)
            self.limits.append(limit)
            if query == "slow query":
                time.sleep(0.5)
            return list(self.candidates)

    monkeypatch.setattr("singsong.prep.build_queries", lambda artist, title: ["slow query", "fast query"])
    monkeypatch.setattr("singsong.prep.SEARCH_QUERY_TIMEOUT_SEC", 0.15)
    youtube = SlowFirstYouTube(candidates=[candidate()])
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        candidates=[candidate()],
        alignments={"instBBBBBBB": VERIFIED},
        youtube=youtube,
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.tier is Tier.INSTRUMENTAL_VERIFIED
    assert youtube.queries == ["slow query", "fast query"]



# --- vocal remover backing mode ---------------------------------------------


class FakeRemover:
    def __init__(self, removal=None, *, available=True, reason=None, error=None, progress=((25, "separate"), (75, "separate")), llm_signature="", asr_signature=""):
        self.removal = removal
        self.available = available
        self.reason = reason
        self.error = error
        self.progress = progress
        self.calls = []
        self.lyrics_sources = []
        self.web_lyrics = []
        self._llm_signature = llm_signature
        self._asr_signature = asr_signature

    def status(self):
        return RemoverStatus(available=self.available, reason=self.reason, llm=False)

    def llm_signature(self):
        return self._llm_signature

    def asr_signature(self):
        return self._asr_signature

    def generate(self, item, *, lyrics_known, lyrics_source="llm_refine", on_progress=None, web_lyrics=False):
        self.calls.append((item.video_id, lyrics_known))
        self.lyrics_sources.append(lyrics_source)
        self.web_lyrics.append(web_lyrics)
        if on_progress is not None:
            for pct, stage in self.progress:
                on_progress(pct, stage)
                time.sleep(0.05)
        if self.error is not None:
            raise self.error
        return self.removal


def removal(audio="/media/backing/origAAAAAAA.mp3", lyrics=None):
    return BackingRemoval(
        instrumental_audio=audio,
        lyrics=lyrics,
        seconds=3.5,
        model="vocals_mel_band_roformer.ckpt",
        device="cuda",
    )


def generated(duration=200.0, n=10):
    return LyricsDoc(
        source="neural-karaoke",
        synced=True,
        duration_sec=duration,
        timing="line",
        lines=[LyricLine(start_sec=4.0 + i * 9.0, end_sec=7.0 + i * 9.0, text=f"gen {i}") for i in range(n)],
    )


async def test_vocal_remover_uses_lookup_lyrics_and_generated_instrumental(tmp_path):
    remover = FakeRemover(removal())
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path, remover=remover, backing_mode=lambda: "vocal_remover"
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.phase is Phase.READY
    assert got.tier is Tier.INSTRUMENTAL_GENERATED
    assert got.playback is Playback.GENERATED
    assert got.instrumental_audio == "/media/backing/origAAAAAAA.mp3"
    assert got.instrumental_video_id is None
    assert got.shift_sec == 0.0 and got.alignment is None
    assert got.lyrics is not None and got.lyrics.source == "test" and got.lyrics.synced
    assert got.skip_suggested is False
    assert got.progress == 100
    assert remover.calls == [("origAAAAAAA", True)]
    assert youtube.queries == [] and aligner.calls == []


async def test_vocal_remover_generates_synced_lyrics_when_lookup_has_none(tmp_path):
    remover = FakeRemover(removal(lyrics=generated()))
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path, docs={"Creep": None}, remover=remover, backing_mode=lambda: "vocal_remover"
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.tier is Tier.INSTRUMENTAL_GENERATED
    assert got.playback is Playback.GENERATED
    assert got.lyrics is not None
    assert got.lyrics.source == "neural-karaoke" and got.lyrics.synced
    assert len(got.lyrics.lines) == 10
    assert remover.calls == [("origAAAAAAA", False)]
    assert youtube.queries == []


async def test_vocal_remover_prefers_generated_synced_lyrics_over_plain_lookup(tmp_path):
    plain = LyricsDoc(source="lrclib", synced=False, plain_text="hello\nworld")
    remover = FakeRemover(removal(lyrics=generated()))
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path, docs={"Creep": plain}, remover=remover, backing_mode=lambda: "vocal_remover"
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.tier is Tier.INSTRUMENTAL_GENERATED
    assert got.lyrics is not None and got.lyrics.synced
    assert got.lyrics.source == "neural-karaoke"
    assert remover.calls == [("origAAAAAAA", False)]


async def test_vocal_remover_without_any_lyrics_ends_as_no_lyrics(tmp_path):
    remover = FakeRemover(removal())
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path, docs={"Creep": None}, remover=remover, backing_mode=lambda: "vocal_remover"
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.tier is Tier.NO_LYRICS
    assert got.playback is Playback.ORIGINAL
    assert got.instrumental_audio is None
    assert got.skip_suggested is True
    assert remover.calls == [("origAAAAAAA", False)]


async def test_vocal_remover_failure_falls_back_to_instrumental_search(tmp_path):
    alignment = Alignment(offset_sec=4.2, standard_score=12.5, duration_delta_sec=2.0)
    remover = FakeRemover(error=RuntimeError("remover exploded"))
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        candidates=[candidate()],
        alignments={"instBBBBBBB": alignment},
        remover=remover,
        backing_mode=lambda: "vocal_remover",
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.tier is Tier.INSTRUMENTAL_VERIFIED
    assert got.playback is Playback.INSTRUMENTAL
    assert got.instrumental_video_id == "instBBBBBBB"
    assert got.instrumental_audio is None
    assert remover.calls == [("origAAAAAAA", True)]
    assert youtube.queries, "the search flow must run after a remover failure"


async def test_vocal_remover_unavailable_falls_back_to_instrumental_search(tmp_path):
    remover = FakeRemover(removal(), available=False, reason="Vocal remover is not installed yet.")
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        remover=remover,
        backing_mode=lambda: "vocal_remover",
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.tier is Tier.VOCAL_SYNCED
    assert got.playback is Playback.ORIGINAL
    assert remover.calls == []
    assert youtube.queries, "unavailable remover must fall back to the search flow"


async def test_vocal_remover_reports_progress_while_separating(tmp_path):
    remover = FakeRemover(removal())
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path, remover=remover, backing_mode=lambda: "vocal_remover"
    )
    item = store.add_song(make_song())
    await manager.drain()
    assert any(state.now_playing.phase is Phase.SEPARATING_VOCALS for state in events)
    progresses = {state.now_playing.progress for state in events}
    assert 2 in progresses  # finding lyrics
    assert 28 in progresses and 74 in progresses  # remover 25%/75% mapped into 5..97
    assert 100 in progresses
    stages = {(state.now_playing.progress, state.now_playing.prep_stage) for state in events}
    assert (28, "separate") in stages and (74, "separate") in stages
    got = store.find_song(item.id)
    assert got is not None and got.prep_stage is None  # cleared on ready


async def test_vocal_remover_fallback_keeps_the_progress_bar_monotonic(tmp_path):
    alignment = Alignment(offset_sec=4.2, standard_score=12.5, duration_delta_sec=2.0)
    remover = FakeRemover(error=RuntimeError("remover exploded"))
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        candidates=[candidate()],
        alignments={"instBBBBBBB": alignment},
        remover=remover,
        backing_mode=lambda: "vocal_remover",
    )
    item = store.add_song(make_song())
    await manager.drain()
    progresses = [state.now_playing.progress for state in events]
    assert progresses == sorted(progresses), "fallback must never rewind the bar"
    assert max(progresses[:-1]) >= 74  # the remover got to 75% before failing
    assert progresses[-1] == 100


async def test_vocal_remover_fallback_with_plain_lyrics_never_rewinds_for_neural_sync(tmp_path):
    plain, words = plain_doc_and_words()
    alignment = Alignment(offset_sec=4.2, standard_score=12.5, duration_delta_sec=2.0)
    remover = FakeRemover(error=RuntimeError("remover exploded"))
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        docs={"Creep": plain},
        candidates=[candidate()],
        alignments={"instBBBBBBB": alignment},
        remover=remover,
        backing_mode=lambda: "vocal_remover",
        timing_detector=FakeTimingDetector(words),
    )
    item = store.add_song(make_song())
    await manager.drain()
    progresses = [state.now_playing.progress for state in events]
    assert progresses == sorted(progresses), "neural sync must not restart from its low band"
    assert max(progresses[:-1]) >= 74
    stages = {(state.now_playing.progress, state.now_playing.prep_stage) for state in events}
    assert (74, "sync") in stages or any(
        progress >= 74 and stage == "sync" for progress, stage in stages
    )
    got = store.find_song(item.id)
    assert got is not None and got.phase is Phase.READY


def test_prep_cache_key_depends_on_backing_mode():
    item = SongItem(**make_song().model_dump(), id="seed")
    assert prep_cache_key(item) == prep_cache_key(item, "instrumental_search")
    assert prep_cache_key(item, "vocal_remover") != prep_cache_key(item, "instrumental_search")


async def test_vocal_remover_outcome_is_cached_per_backing_mode(tmp_path):
    cache = PrepCache(tmp_path / "cache")
    remover = FakeRemover(removal())
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path, cache=cache, remover=remover, backing_mode=lambda: "vocal_remover"
    )
    item = store.add_song(make_song())
    await manager.drain()
    assert (tmp_path / "cache" / f"{prep_cache_key(item, 'vocal_remover')}.json").exists()

    # A second manager in search mode must not reuse the vocal-remover outcome.
    manager2, store2, lyrics2, youtube2, aligner2, events2 = build(
        tmp_path / "other", cache=cache
    )
    item2 = store2.add_song(make_song())
    await manager2.drain()
    got = store2.find_song(item2.id)
    assert got is not None
    assert got.tier is Tier.VOCAL_SYNCED
    assert got.playback is Playback.ORIGINAL
    assert remover.calls == [("origAAAAAAA", True)]


def test_prep_cache_key_depends_on_lyrics_source():
    item = SongItem(**make_song().model_dump(), id="seed")
    assert prep_cache_key(item, "vocal_remover") == prep_cache_key(item, "vocal_remover", "llm_refine")
    assert prep_cache_key(item, "vocal_remover", "raw_whisper") != prep_cache_key(
        item, "vocal_remover", "llm_refine"
    )
    assert prep_cache_key(item, "vocal_remover", "llm_refine", "http://a/v1|m1") != prep_cache_key(
        item, "vocal_remover", "llm_refine", "http://a/v1|m2"
    )


async def test_vocal_remover_passes_the_configured_lyrics_source(tmp_path):
    remover = FakeRemover(removal())
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        docs={"Creep": None},
        remover=remover,
        backing_mode=lambda: "vocal_remover",
        lyrics_source=lambda: "raw_whisper",
    )
    item = store.add_song(make_song())
    await manager.drain()
    assert remover.calls == [(item.video_id, False)]
    assert remover.lyrics_sources == ["raw_whisper"]


async def test_vocal_remover_lyrics_source_outcomes_are_cached_separately(tmp_path):
    cache = PrepCache(tmp_path / "cache")
    remover = FakeRemover(removal(lyrics=generated()))
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        docs={"Creep": None},
        cache=cache,
        remover=remover,
        backing_mode=lambda: "vocal_remover",
        lyrics_source=lambda: "raw_whisper",
    )
    item = store.add_song(make_song())
    await manager.drain()
    assert (
        tmp_path / "cache" / f"{prep_cache_key(item, 'vocal_remover', 'raw_whisper')}.json"
    ).exists()

    # Switching to LLM-refined lyrics must prepare the song again instead of reusing the raw outcome.
    remover2 = FakeRemover(removal(lyrics=generated()))
    manager2, store2, lyrics2, youtube2, aligner2, events2 = build(
        tmp_path / "other",
        docs={"Creep": None},
        cache=cache,
        remover=remover2,
        backing_mode=lambda: "vocal_remover",
        lyrics_source=lambda: "llm_refine",
    )
    item2 = store2.add_song(make_song())
    await manager2.drain()
    assert remover2.calls == [(item2.video_id, False)]
    assert remover2.lyrics_sources == ["llm_refine"]


async def test_vocal_remover_llm_settings_outcomes_are_cached_separately(tmp_path):
    cache = PrepCache(tmp_path / "cache")
    remover = FakeRemover(removal(lyrics=generated()), llm_signature="http://a/v1|m1")
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        docs={"Creep": None},
        cache=cache,
        remover=remover,
        backing_mode=lambda: "vocal_remover",
        lyrics_source=lambda: "llm_refine",
    )
    item = store.add_song(make_song())
    await manager.drain()
    assert (
        tmp_path / "cache" / f"{prep_cache_key(item, 'vocal_remover', 'llm_refine', 'http://a/v1|m1')}.json"
    ).exists()

    # A different LLM endpoint/model must prepare the song again instead of reusing the old outcome.
    remover2 = FakeRemover(removal(lyrics=generated()), llm_signature="http://a/v1|m2")
    manager2, store2, lyrics2, youtube2, aligner2, events2 = build(
        tmp_path / "other",
        docs={"Creep": None},
        cache=cache,
        remover=remover2,
        backing_mode=lambda: "vocal_remover",
        lyrics_source=lambda: "llm_refine",
    )
    item2 = store2.add_song(make_song())
    await manager2.drain()
    assert remover2.calls == [(item2.video_id, False)]

    # Raw Whisper outcomes do not depend on the LLM settings.
    remover3 = FakeRemover(removal(lyrics=generated()), llm_signature="http://a/v1|m1")
    manager3, store3, lyrics3, youtube3, aligner3, events3 = build(
        tmp_path / "raw",
        docs={"Creep": None},
        cache=cache,
        remover=remover3,
        backing_mode=lambda: "vocal_remover",
        lyrics_source=lambda: "raw_whisper",
    )
    item3 = store3.add_song(make_song())
    await manager3.drain()
    assert (
        tmp_path / "cache" / f"{prep_cache_key(item3, 'vocal_remover', 'raw_whisper')}.json"
    ).exists()


async def test_vocal_remover_qwen_asr_outcomes_key_on_the_speech_model_signature(tmp_path):
    cache = PrepCache(tmp_path / "cache")
    remover = FakeRemover(removal(lyrics=generated()), asr_signature="qwen3-asr-1.7b-q8")
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        docs={"Creep": None},
        cache=cache,
        remover=remover,
        backing_mode=lambda: "vocal_remover",
        lyrics_source=lambda: "qwen_asr",
    )
    item = store.add_song(make_song())
    await manager.drain()
    assert remover.lyrics_sources == ["qwen_asr"]
    assert (
        tmp_path / "cache" / f"{prep_cache_key(item, 'vocal_remover', 'qwen_asr', 'qwen3-asr-1.7b-q8')}.json"
    ).exists()


async def test_vocal_remover_defaults_to_llm_refine_without_a_configured_source(tmp_path):
    seen_kwargs = []

    class RecordingRemover:
        def status(self):
            return RemoverStatus(available=True, reason=None, llm=False)

        def generate(self, item, **kwargs):
            seen_kwargs.append(kwargs)
            return removal(lyrics=generated())

    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        docs={"Creep": None},
        remover=RecordingRemover(),
        backing_mode=lambda: "vocal_remover",
    )
    store.add_song(make_song())
    await manager.drain()
    assert seen_kwargs[0]["lyrics_source"] == "llm_refine"


def test_prep_cache_key_appends_an_optional_remover_signature():
    item = SongItem(**make_song().model_dump(), id="seed")
    base = prep_cache_key(item, "vocal_remover")
    assert prep_cache_key(item, "vocal_remover", remover_signature="") == base
    remote_a = prep_cache_key(item, "vocal_remover", remover_signature="remote:https://a.example")
    remote_b = prep_cache_key(item, "vocal_remover", remover_signature="remote:https://b.example")
    assert remote_a != base
    assert remote_a != remote_b
    # The default (local) cache keys are unchanged by the new parameter.
    assert prep_cache_key(item, "vocal_remover", "llm_refine", "http://a/v1|m1") == prep_cache_key(
        item, "vocal_remover", "llm_refine", "http://a/v1|m1", ""
    )


class RemoteSignatureRemover(FakeRemover):
    def __init__(self, *args, signature="remote:https://a.example", **kwargs):
        super().__init__(*args, **kwargs)
        self.signature = signature

    def cache_signature(self):
        return self.signature


async def test_remote_remover_signature_changes_the_prep_cache_entry(tmp_path):
    cache = PrepCache(tmp_path / "cache")
    remover = RemoteSignatureRemover(removal())
    manager, store, *_ = build(
        tmp_path, cache=cache, remover=remover, backing_mode=lambda: "vocal_remover"
    )
    item = store.add_song(make_song())
    await manager.drain()
    key = prep_cache_key(item, "vocal_remover", "llm_refine", "", "remote:https://a.example")
    assert (tmp_path / "cache" / f"{key}.json").exists()

    other_remover = RemoteSignatureRemover(removal(), signature="remote:https://b.example")
    manager2, store2, *_ = build(
        tmp_path / "b", cache=cache, remover=other_remover, backing_mode=lambda: "vocal_remover"
    )
    item2 = store2.add_song(make_song())
    await manager2.drain()
    assert other_remover.calls, "a different remote server must not reuse the cached outcome"
    other_key = prep_cache_key(item2, "vocal_remover", "llm_refine", "", "remote:https://b.example")
    assert (tmp_path / "cache" / f"{other_key}.json").exists()


def test_prep_cache_key_depends_on_force_generated():
    item = SongItem(**make_song().model_dump(), id="seed")
    plain = prep_cache_key(item, "vocal_remover", "qwen_asr")
    assert prep_cache_key(item, "vocal_remover", "qwen_asr", force_generated=True) != plain
    assert prep_cache_key(item, "vocal_remover", "qwen_asr", "", "", False) == plain


async def test_force_generated_lyrics_overrides_synced_lookup_lyrics(tmp_path):
    remover = FakeRemover(removal(lyrics=generated()))
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        docs={"Creep": synced()},
        remover=remover,
        backing_mode=lambda: "vocal_remover",
        force_generated_lyrics=lambda: True,
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None and got.phase is Phase.READY
    assert got.tier is Tier.INSTRUMENTAL_GENERATED
    assert got.playback is Playback.GENERATED
    assert got.lyrics is not None and got.lyrics.source == "neural-karaoke"
    assert got.lyrics.lines[0].text == "gen 0"
    assert remover.calls == [("origAAAAAAA", False)]
    assert youtube.queries == [] and aligner.calls == []


async def test_force_generated_lyrics_keeps_lookup_when_generation_is_missing(tmp_path):
    remover = FakeRemover(removal())
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        docs={"Creep": synced()},
        remover=remover,
        backing_mode=lambda: "vocal_remover",
        force_generated_lyrics=lambda: True,
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None
    assert got.lyrics is not None and got.lyrics.source == "test" and got.lyrics.synced
    assert remover.calls == [("origAAAAAAA", False)]


async def test_force_generated_lyrics_outcomes_are_cached_separately(tmp_path):
    cache = PrepCache(tmp_path / "cache")
    remover = FakeRemover(removal(lyrics=generated()))
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        docs={"Creep": synced()},
        cache=cache,
        remover=remover,
        backing_mode=lambda: "vocal_remover",
        force_generated_lyrics=lambda: True,
    )
    item = store.add_song(make_song())
    await manager.drain()
    assert remover.calls == [("origAAAAAAA", False)]
    forced_key = prep_cache_key(item, "vocal_remover", "llm_refine", force_generated=True)
    assert (tmp_path / "cache" / f"{forced_key}.json").exists()

    # A non-forced prep must not reuse the forced outcome and keeps the lookup lyrics path.
    remover2 = FakeRemover(removal(lyrics=generated()))
    manager2, store2, lyrics2, youtube2, aligner2, events2 = build(
        tmp_path / "plain",
        docs={"Creep": synced()},
        cache=cache,
        remover=remover2,
        backing_mode=lambda: "vocal_remover",
    )
    item2 = store2.add_song(make_song())
    await manager2.drain()
    assert remover2.calls == [("origAAAAAAA", True)]
    got = store2.find_song(item2.id)
    assert got is not None and got.lyrics is not None and got.lyrics.source == "test"



class FlakyThrottledLyrics:
    """Raises the throttle error for the first N lookups, then returns synced lyrics."""

    def __init__(self, failures=2, error=None):
        self.failures = failures
        self.calls = 0
        self.error = error or LyricsThrottledError(retry_after=1.0)

    def lookup(self, artist, title, duration):
        self.calls += 1
        if self.calls <= self.failures:
            raise self.error
        return synced()


async def test_throttled_lyrics_lookup_retries_before_using_other_paths(tmp_path):
    lyrics = FlakyThrottledLyrics(failures=2)
    manager, store, *_ = build(tmp_path, lyrics=lyrics)
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None and got.phase is Phase.READY
    assert got.tier is Tier.VOCAL_SYNCED
    assert got.lyrics is not None and got.lyrics.source == "test"
    assert lyrics.calls == 3


async def test_persistent_throttle_finishes_without_poisoning_the_prep_cache(tmp_path):
    cache = PrepCache(tmp_path / "cache")
    lyrics = FlakyThrottledLyrics(failures=10**6)
    manager, store, *_ = build(tmp_path, cache=cache, lyrics=lyrics)
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None and got.phase is Phase.READY
    assert got.tier is Tier.NO_LYRICS
    assert got.skip_suggested is True
    assert lyrics.calls == 3
    # The unknown answer from a rate-limited lookup must not stick in the prep cache.
    assert list((tmp_path / "cache").glob("*.json")) == []
    assert cache.get(prep_cache_key(item)) is None


async def test_throttled_lyrics_in_vocal_remover_mode_uses_generated_lyrics_uncached(tmp_path):
    cache = PrepCache(tmp_path / "cache")
    remover = FakeRemover(removal(lyrics=generated()))
    lyrics = FlakyThrottledLyrics(failures=10**6)
    manager, store, *_ = build(
        tmp_path,
        cache=cache,
        remover=remover,
        backing_mode=lambda: "vocal_remover",
        lyrics=lyrics,
    )
    item = store.add_song(make_song())
    await manager.drain()
    got = store.find_song(item.id)
    assert got is not None and got.phase is Phase.READY
    assert got.tier is Tier.INSTRUMENTAL_GENERATED
    assert got.lyrics is not None and got.lyrics.source == "neural-karaoke"
    assert remover.calls == [("origAAAAAAA", False)]
    assert list((tmp_path / "cache").glob("*.json")) == []


async def test_web_lyrics_setting_is_passed_to_the_remover(tmp_path):
    remover = FakeRemover(removal(lyrics=generated()))
    manager, store, lyrics, youtube, aligner, events = build(
        tmp_path,
        docs={"Creep": None},
        remover=remover,
        backing_mode=lambda: "vocal_remover",
        web_lyrics=lambda: True,
    )
    store.add_song(make_song())
    await manager.drain()
    assert remover.web_lyrics == [True]


def test_prep_cache_key_appends_web_lyrics_segment():
    item = SongItem(**make_song().model_dump(), id="seed")
    base = prep_cache_key(item, "vocal_remover")
    assert prep_cache_key(item, "vocal_remover", web_lyrics=False) == base
    assert prep_cache_key(item, "vocal_remover", web_lyrics=True) != base
