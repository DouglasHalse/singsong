import json
import re
import tempfile
import time
from collections import Counter
from pathlib import Path

import pytest

from singsong.instrumental import build_queries, rank_instrumentals
from singsong.lyrics import LyricsService
from singsong.models import SongInput
from singsong.youtube import YouTubeGateway

TESTSET_PATH = Path(__file__).parent / "fixtures" / "lyrics_testset.json"
TESTSET = json.loads(TESTSET_PATH.read_text(encoding="utf-8"))
SONGS = TESTSET["songs"]
INSTRUMENTAL_POSITIVES = [song for song in SONGS if song["instrumental_available"]]


def _song_id(song: dict) -> str:
    return f"{song['video_id']} {song['artist']} - {song['title']}"


def test_testset_schema_and_coverage():
    assert TESTSET["version"] == 1
    assert TESTSET["source_playlist"]["title"] == "Undemanding Wubs"
    assert TESTSET["source_playlist"]["selected_tracks"] == len(SONGS) == 37
    assert len({song["video_id"] for song in SONGS}) == len(SONGS)
    for song in SONGS:
        assert re.fullmatch(r"[A-Za-z0-9_-]{11}", song["video_id"])
        assert song["youtube_title"] and song["youtube_channel"]
        assert song["artist"].strip() and song["title"].strip()
        assert isinstance(song["duration_sec"], int) and song["duration_sec"] >= 30
        assert song["expected_lyrics"] in {"synced", "plain", "none"}
        assert isinstance(song["expected_word_sync"], bool)
        assert isinstance(song["instrumental_available"], bool)
        evidence = song["lyrics_evidence"]
        assert isinstance(evidence, dict)
        if song["expected_lyrics"] == "none":
            assert evidence["provider"] is None
            assert evidence["lines"] == 0 and evidence["plain_chars"] == 0
        elif song["expected_lyrics"] == "synced":
            assert evidence["provider"] in {"lrclib", "betterlyrics"}
            assert evidence["lines"] >= 4
        else:
            assert evidence["provider"] in {"lrclib", "betterlyrics"}
            assert evidence["plain_chars"] > 0
        if song["expected_word_sync"]:
            assert song["word_sync_source"]
        else:
            assert song["word_sync_source"] is None
        assert song["instrumental_evidence"]
        if song["instrumental_available"]:
            candidate = song["instrumental_candidate"]
            assert candidate and re.fullmatch(r"[A-Za-z0-9_-]{11}", candidate["video_id"])
            assert candidate["title"] and candidate["channel"]
        else:
            assert song["instrumental_candidate"] is None

    counts = Counter(song["expected_lyrics"] for song in SONGS)
    assert counts == {"synced": 24, "plain": 3, "none": 10}
    assert sum(1 for song in SONGS if song["expected_word_sync"]) == 16
    assert sum(1 for song in SONGS if song["instrumental_available"]) == 11


def test_testset_labels_match_recorded_evidence():
    for song in SONGS:
        evidence = song["lyrics_evidence"]
        lrclib = evidence.get("lrclib") or {}
        better = evidence.get("better_lyrics") or {}
        if song["expected_lyrics"] == "synced":
            assert lrclib.get("synced") or better.get("lines", 0) >= 4
            assert evidence["provider"] == "betterlyrics" or lrclib.get("synced")
        elif song["expected_lyrics"] == "plain":
            assert lrclib.get("plain") and not lrclib.get("synced")
            assert not better
        else:
            assert not lrclib
            assert not better
        if song["expected_word_sync"]:
            assert lrclib.get("has_word_sync") or (
                better.get("timing") == "Word" and better.get("spans", 0) > 0
            ) or "alternate" in (song["word_sync_source"] or "")


@pytest.fixture(scope="module")
def lyrics_service():
    service = LyricsService()
    try:
        yield service
    finally:
        service.close()


@pytest.mark.live
@pytest.mark.parametrize("song", SONGS, ids=_song_id)
def test_live_lyrics_lookup_matches_testset(lyrics_service, song):
    expected = song["expected_lyrics"]
    attempts = 3 if expected in {"synced", "plain"} else 1
    doc = None
    for attempt in range(attempts):
        doc = lyrics_service.lookup(song["artist"], song["title"], song["duration_sec"])
        if doc is not None or attempt + 1 >= attempts:
            break
        # LRCLIB occasionally rate-limits; retry transient misses for positive rows.
        time.sleep(1.0 + attempt)
    if expected == "none":
        assert doc is None
    elif expected == "plain":
        assert doc is not None
        assert doc.synced is False
        assert (doc.plain_text or "").strip()
    else:
        assert doc is not None
        assert doc.synced is True
        assert len(doc.lines) >= 4


@pytest.mark.live
@pytest.mark.parametrize("song", INSTRUMENTAL_POSITIVES, ids=_song_id)
def test_live_verified_instrumental_candidate_is_found(song):
    candidate_id = song["instrumental_candidate"]["video_id"]
    with tempfile.TemporaryDirectory(prefix="singsong-testset-") as tmp:
        gateway = YouTubeGateway(Path(tmp))
        found = {}
        for attempt in range(2):
            for query in build_queries(song["artist"], song["title"]):
                try:
                    results = gateway.search(query, 6)
                except Exception:
                    continue
                for result in results:
                    found.setdefault(result.video_id, result)
                if candidate_id in found:
                    break
                time.sleep(0.25)
            if candidate_id in found:
                break
            time.sleep(1.0)
    assert candidate_id in found, f"verified instrumental {candidate_id} was not returned by YouTube search"
    original = SongInput(
        video_id=song["video_id"],
        title=song["title"],
        artist=song["artist"],
        duration_sec=int(song["duration_sec"]),
        thumbnail_url=f"https://i.ytimg.com/vi/{song['video_id']}/mqdefault.jpg",
    )
    ranked_ids = [result.video_id for result in rank_instrumentals(original, list(found.values()))]
    assert candidate_id in ranked_ids
