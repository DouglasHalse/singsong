import threading
from types import SimpleNamespace

import httpx

from singsong.lrclib import LrclibGate
from singsong.lyrics_levels import (
    LEVEL_TTL_SEC,
    LyricsLevelService,
    LyricsLevelStore,
    level_key,
    presentation_levels,
)


def make_gate(handler, **kwargs):
    return LrclibGate(httpx.Client(transport=httpx.MockTransport(handler)), **kwargs)


def row(video_id="vid00000001", artist="Queen", title="Bohemian Rhapsody", duration=355):
    return SimpleNamespace(video_id=video_id, artist=artist, title=title, duration_sec=duration)


def summary(**overrides):
    record = {
        "id": 1,
        "trackName": "Bohemian Rhapsody",
        "artistName": "Queen",
        "albumName": "A Night at the Opera",
        "duration": 355.0,
        "instrumental": False,
        "hasWordSync": False,
        "hasPlainLyrics": True,
        "hasSyncedLyrics": True,
        "hasLyricsfile": True,
    }
    record.update(overrides)
    return record


def test_store_persists_entries_and_expires_negative_answers_sooner(tmp_path):
    clock = {"now": 1000.0}
    path = tmp_path / "levels.json"
    store = LyricsLevelStore(path, now=lambda: clock["now"])
    store.put("Queen", "Bohemian Rhapsody", 355, level="line", record_id=7, album="A Night")
    assert store.get("Queen", "Bohemian Rhapsody", 355).level == "line"
    assert store.record_id_for("Queen", "Bohemian Rhapsody", 355) == 7

    reloaded = LyricsLevelStore(path, now=lambda: clock["now"])
    entry = reloaded.get("Queen", "Bohemian Rhapsody", 355)
    assert entry is not None and entry.record_id == 7 and entry.album == "A Night"

    store.put("Nobody", "Nothing", 120, level="none")
    assert store.record_id_for("Nobody", "Nothing", 120) is None
    clock["now"] += 25 * 3600
    assert store.get("Nobody", "Nothing", 120) is None
    assert store.get("Queen", "Bohemian Rhapsody", 355) is not None
    clock["now"] += LEVEL_TTL_SEC
    assert store.get("Queen", "Bohemian Rhapsody", 355) is None


def test_level_key_normalizes_metadata_and_case():
    noisy = level_key("Queen - Topic", "Bohemian Rhapsody (Official Video)", 355.4)
    plain = level_key("queen", "bohemian rhapsody", 355)
    assert noisy == plain


def test_presentation_levels_marks_misses_generated_only_when_prep_will_transcribe():
    levels = {"a": "word", "b": "none", "c": "plain"}
    assert presentation_levels(levels, generation_available=True) == {
        "a": "word",
        "b": "generated",
        "c": "plain",
    }
    assert presentation_levels(levels, generation_available=False) == levels


def test_resolve_probes_the_v2_summary_once_and_serves_repeats_from_cache(tmp_path):
    calls = []

    def handler(request):
        calls.append(request)
        assert request.url.path == "/api/v2/search"
        assert request.url.params["q"] == "Queen Bohemian Rhapsody"
        return httpx.Response(200, json=[summary(id=42, hasWordSync=True)])

    gate = make_gate(handler, burst=5, per_minute=6000)
    store = LyricsLevelStore(tmp_path / "levels.json")
    service = LyricsLevelService(gate, store, wait_sec=1.0)
    try:
        result = service.resolve([row()])
        assert result == {
            "levels": {"vid00000001": "word"},
            "pending": [],
            "rate_limited": False,
            "retry_after": None,
        }
        assert len(calls) == 1
        assert store.record_id_for("Queen", "Bohemian Rhapsody", 355) == 42

        again = service.resolve([row()])
        assert again["levels"] == {"vid00000001": "word"}
        assert len(calls) == 1
    finally:
        service.close()


def test_word_sync_requires_the_record_to_match_the_edit_duration(tmp_path):
    def handler(request):
        return httpx.Response(200, json=[summary(id=5, duration=362.0, hasWordSync=True)])

    gate = make_gate(handler, burst=5, per_minute=6000)
    service = LyricsLevelService(gate, LyricsLevelStore(tmp_path / "levels.json"), wait_sec=1.0)
    try:
        result = service.resolve([row(duration=355)])
        assert result["levels"] == {"vid00000001": "line"}
    finally:
        service.close()


def test_resolve_records_no_match_as_none(tmp_path):
    def handler(request):
        return httpx.Response(200, json=[])

    gate = make_gate(handler, burst=5, per_minute=6000)
    store = LyricsLevelStore(tmp_path / "levels.json")
    service = LyricsLevelService(gate, store, wait_sec=1.0)
    try:
        result = service.resolve([row()])
        assert result["levels"] == {"vid00000001": "none"}
        assert result["pending"] == []
        entry = store.get("Queen", "Bohemian Rhapsody", 355)
        assert entry is not None and entry.level == "none" and entry.record_id is None
    finally:
        service.close()


def test_resolve_reports_rate_limits_without_firing_more_probes(tmp_path):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(429, headers={"Retry-After": "0"})

    gate = make_gate(handler, burst=5, per_minute=6000, max_attempts=2)
    service = LyricsLevelService(gate, LyricsLevelStore(tmp_path / "levels.json"), wait_sec=1.0)
    try:
        result = service.resolve([row()])
        assert result["levels"] == {}
        assert result["pending"] == ["vid00000001"]
        assert result["rate_limited"] is True
        assert result["retry_after"] >= 1
        assert len(calls) == 2  # the gate retried once after the pause, then stopped

        again = service.resolve([row()])
        assert again["rate_limited"] is True
        assert again["pending"] == ["vid00000001"]
        assert len(calls) == 2  # paused: no probe fired
    finally:
        service.close()


def test_pending_probes_are_joined_by_the_next_poll(tmp_path):
    release = threading.Event()
    calls = []

    def handler(request):
        calls.append(request)
        release.wait(timeout=3)
        return httpx.Response(200, json=[summary(id=42, hasWordSync=True)])

    gate = make_gate(handler, burst=5, per_minute=6000)
    service = LyricsLevelService(gate, LyricsLevelStore(tmp_path / "levels.json"), wait_sec=1.0)
    try:
        first = service.resolve([row()], wait_sec=0.05)
        assert first["levels"] == {}
        assert first["pending"] == ["vid00000001"]
        assert first["rate_limited"] is False

        release.set()
        second = service.resolve([row()], wait_sec=1.0)
        assert second["levels"] == {"vid00000001": "word"}
        assert second["pending"] == []
        assert len(calls) == 1
    finally:
        service.close()
