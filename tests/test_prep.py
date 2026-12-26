import hashlib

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
from singsong.prep import PrepCache, PrepManager, PreparedOutcome, prep_cache_key
from singsong.room import RoomStore


def make_song(video_id="origAAAAAAA", title="Creep", artist="Radiohead", duration=200):
    return SongInput(
        video_id=video_id,
        title=title,
        artist=artist,
        duration_sec=duration,
        thumbnail_url="x",
    )


def synced(duration=200.0, n=10):
    return LyricsDoc(
        source="test",
        synced=True,
        duration_sec=duration,
        lines=[LyricLine(start_sec=5.0 + i * 10.0, text=f"line {i}") for i in range(n)],
    )


def candidate(video_id="instBBBBBBB", title="Radiohead - Creep (Instrumental)", duration=200):
    return SearchResult(
        video_id=video_id,
        title=title,
        channel="Channel",
        duration_sec=duration,
        thumbnail_url="x",
    )


class FakeYouTube:
    def __init__(self, candidates=None, vocal_ids=None):
        self.candidates = candidates or []
        self.vocal_ids = set(vocal_ids or [])
        self.queries = []
        self.vocal_checks = []

    def search(self, query, limit=8):
        self.queries.append(query)
        return list(self.candidates)

    def has_sung_vocals(self, video_id):
        self.vocal_checks.append(video_id)
        return video_id in self.vocal_ids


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


def build(tmp_path, *, docs=None, candidates=None, alignments=None, cache=None, vocal_ids=None):
    ids = iter([f"song-{i}" for i in range(1, 30)])
    store = RoomStore(tmp_path / "state.json", room_code="ABCD", id_factory=lambda: next(ids))
    events = []

    async def publish(state):
        events.append(state.model_copy(deep=True))

    lyrics = FakeLyrics({"Creep": synced()} if docs is None else docs)
    youtube = FakeYouTube(candidates or [], vocal_ids)
    aligner = FakeAligner(alignments or {})
    manager = PrepManager(
        store,
        publish,
        youtube,
        lyrics,
        aligner,
        cache,
        timeout_sec=5.0,
        max_attempts=3,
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
