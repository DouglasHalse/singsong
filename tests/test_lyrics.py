import json
import logging
from pathlib import Path

import httpx
import pytest

from singsong.lyrics import (
    LyricsService,
    best_lrclib_record,
    parse_lrc,
    parse_ttml,
    ranked_lrclib_records,
)

FIXTURES = Path(__file__).parent / "fixtures" / "lrclib"


def fixture(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))

TTML_TWO_LINES = """<tt xmlns="http://www.w3.org/ns/ttml"><body><div>
<p begin="6.677" end="8.240"><span begin="6.677" end="7.0">Hel</span><span>lo</span></p>
<p begin="00:00:10.500" end="00:00:12.000">World</p>
</div></body></tt>"""


def test_parse_lrc_handles_multiple_timestamps_and_enhanced_tags():
    lrc = (
        "[ar:Radiohead]\n"
        "[00:12.50][00:42.5] Hello <00:13.00>world\n"
        "[01:02.123] Second line\n"
        "[00:20.00]\n"
    )
    lines = parse_lrc(lrc)
    assert [(line.start_sec, line.text) for line in lines] == [
        (12.5, "Hello world"),
        (42.5, "Hello world"),
        (62.123, "Second line"),
    ]


def test_parse_ttml_handles_seconds_and_colon_times():
    lines = parse_ttml(TTML_TWO_LINES)
    assert [(l.start_sec, l.end_sec, l.text) for l in lines] == [
        (6.677, 8.24, "Hello"),
        (10.5, 12.0, "World"),
    ]


def test_better_lyrics_is_used_first():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if request.url.host == "api.betterlyrics.org":
            return httpx.Response(200, json={"ttml": TTML_TWO_LINES})
        return httpx.Response(500)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    doc = LyricsService(client=client).lookup("Radiohead", "Creep", 239)
    assert doc is not None
    assert doc.source == "betterlyrics" and doc.synced is True
    assert [line.text for line in doc.lines] == ["Hello", "World"]
    assert calls and all("api.betterlyrics.org" in url for url in calls)
    assert "d=239" in calls[0]


def test_lrclib_synced_is_used_when_better_lyrics_misses():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.betterlyrics.org":
            return httpx.Response(404)
        if request.url.path == "/api/get":
            return httpx.Response(
                200,
                json={
                    "syncedLyrics": "[00:10.00]One\n[00:12.00]Two",
                    "plainLyrics": "One\nTwo",
                    "duration": 239.0,
                    "instrumental": False,
                },
            )
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    doc = LyricsService(client=client).lookup("Radiohead", "Creep", 239)
    assert doc is not None
    assert doc.source == "lrclib" and doc.synced is True
    assert doc.duration_sec == 239.0
    assert [line.text for line in doc.lines] == ["One", "Two"]


def test_lrclib_plain_is_used_when_no_synced_exists():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.betterlyrics.org":
            return httpx.Response(404)
        return httpx.Response(
            200,
            json={
                "syncedLyrics": None,
                "plainLyrics": "One\nTwo",
                "duration": 239.0,
                "instrumental": False,
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    doc = LyricsService(client=client).lookup("Radiohead", "Creep", 239)
    assert doc is not None
    assert doc.source == "lrclib" and doc.synced is False
    assert doc.plain_text == "One\nTwo"


def test_best_lrclib_record_prefers_synced_near_duration():
    records = [
        {"id": 1, "syncedLyrics": "x", "plainLyrics": None, "duration": 260.0, "instrumental": False},
        {"id": 2, "syncedLyrics": "x", "plainLyrics": None, "duration": 239.0, "instrumental": False},
        {"id": 3, "syncedLyrics": None, "plainLyrics": "x", "duration": 239.0, "instrumental": False},
        {"id": 4, "syncedLyrics": None, "plainLyrics": None, "duration": 239.0, "instrumental": True},
    ]
    assert best_lrclib_record(records, 239)["id"] == 2


def test_lookup_returns_none_when_all_providers_miss():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.betterlyrics.org":
            return httpx.Response(404)
        if request.url.path == "/api/get":
            return httpx.Response(404, json={"code": 404, "name": "TrackNotFound"})
        return httpx.Response(200, json=[])

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert LyricsService(client=client).lookup("Nobody", "Nothing", 123) is None


def test_provider_failure_falls_back():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.betterlyrics.org":
            raise httpx.ConnectError("upstream down", request=request)
        return httpx.Response(
            200,
            json={
                "syncedLyrics": None,
                "plainLyrics": "Fallback lyrics",
                "duration": 100.0,
                "instrumental": False,
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    doc = LyricsService(client=client).lookup("A", "B", 100)
    assert doc is not None and doc.source == "lrclib" and doc.plain_text == "Fallback lyrics"


def _no_album_better_lyrics(status: int = 401):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.betterlyrics.org":
            return httpx.Response(status, json={"error": "API key required"})
        if request.url.host == "itunes.apple.com":
            return httpx.Response(200, json={"results": []})
        return httpx.Response(500)

    return handler


def test_lookup_normalizes_iggy_pop_official_channel_metadata():
    requests = []
    iggy_get = fixture("iggy_pop_private_hell_get.json")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.betterlyrics.org":
            return httpx.Response(401, json={"error": "API key required"})
        requests.append(request)
        if request.url.path == "/api/get":
            if (
                request.url.params.get("artist_name") == "Iggy Pop"
                and request.url.params.get("track_name") == "Private Hell"
                and request.url.params.get("duration") == "171"
            ):
                return httpx.Response(200, json=iggy_get)
            return httpx.Response(404, json=fixture("track_not_found.json"))
        return httpx.Response(200, json=[])

    client = httpx.Client(transport=httpx.MockTransport(handler))
    for artist in ("Iggy Pop Official", "Iggy Pop"):
        doc = LyricsService(client=client).lookup(artist, "Private Hell", 171)
        assert doc is not None
        assert doc.source == "lrclib" and doc.synced is True
        assert doc.duration_sec == 170.0
        assert len(doc.lines) == 3

    sent_artists = {r.url.params.get("artist_name") for r in requests if r.url.path == "/api/get"}
    assert "Iggy Pop" in sent_artists
    assert "Iggy Pop Official" not in sent_artists


def test_lookup_raw_swapped_calliope_uses_q_fallback():
    requests = []
    calliope_q = fixture("calliope_off_with_their_heads_search_q.json")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.betterlyrics.org":
            return httpx.Response(401, json={"error": "API key required"})
        if request.url.host == "itunes.apple.com":
            return httpx.Response(200, json={"results": []})
        requests.append(request)
        if request.url.path == "/api/get":
            return httpx.Response(404, json=fixture("track_not_found.json"))
        if "q" in request.url.params:
            q = request.url.params.get("q")
            if q in {"Off With Their Heads Calliope Mori", "Calliope Mori Off With Their Heads"}:
                return httpx.Response(200, json=calliope_q)
            return httpx.Response(200, json=[])
        if "artist_name" in request.url.params:
            return httpx.Response(200, json=[])
        return httpx.Response(200, json=[])

    client = httpx.Client(transport=httpx.MockTransport(handler))
    doc = LyricsService(client=client).lookup("Off With Their Heads", "Calliope Mori", 219)
    assert doc is not None
    assert doc.source == "lrclib" and doc.synced is True
    assert doc.duration_sec == pytest.approx(218.337234)
    assert len(doc.lines) == 3
    assert doc.lines[0].text == "Dead Beats, swinging now"

    strict = [
        r
        for r in requests
        if r.url.path == "/api/search"
        and r.url.params.get("artist_name") == "Off With Their Heads"
        and r.url.params.get("track_name") == "Calliope Mori"
    ]
    assert strict, "the strict two-field search must be tried before the q= fallback"
    q_calls = [r for r in requests if r.url.path == "/api/search" and "q" in r.url.params]
    assert any(r.url.params.get("q") == "Calliope Mori Off With Their Heads" for r in q_calls)
    assert requests.index(strict[0]) < requests.index(
        next(r for r in q_calls if r.url.params.get("q") == "Calliope Mori Off With Their Heads")
    )


def test_lookup_normalized_calliope_hits_get():
    requests = []
    calliope_get = fixture("calliope_off_with_their_heads_get.json")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.betterlyrics.org":
            return httpx.Response(401, json={"error": "API key required"})
        if request.url.host == "itunes.apple.com":
            return httpx.Response(200, json={"results": []})
        requests.append(request)
        if request.url.path == "/api/get":
            if (
                request.url.params.get("artist_name") == "Mori Calliope"
                and request.url.params.get("track_name") == "Off With Their Heads"
            ):
                return httpx.Response(200, json=calliope_get)
            return httpx.Response(404, json=fixture("track_not_found.json"))
        return httpx.Response(200, json=[])

    client = httpx.Client(transport=httpx.MockTransport(handler))
    doc = LyricsService(client=client).lookup("Mori Calliope", "Off With Their Heads", 219)
    assert doc is not None and doc.source == "lrclib" and doc.synced is True
    assert doc.duration_sec == 218.0
    assert [r.url.path for r in requests] == ["/api/get"]


def test_lookup_strict_search_empty_falls_back_to_q():
    requests = []
    record = {
        "id": 1,
        "artistName": "The Example Band",
        "trackName": "Example Song",
        "albumName": "Example",
        "duration": 199.5,
        "instrumental": False,
        "syncedLyrics": "[00:10.00] One\n[00:12.00] Two",
        "plainLyrics": "One\nTwo",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.betterlyrics.org":
            return httpx.Response(401, json={"error": "API key required"})
        if request.url.host == "itunes.apple.com":
            return httpx.Response(200, json={"results": []})
        requests.append(request)
        if request.url.path == "/api/get":
            return httpx.Response(404, json=fixture("track_not_found.json"))
        if "artist_name" in request.url.params and "track_name" in request.url.params:
            return httpx.Response(200, json=[])
        if request.url.params.get("q") == "The Example Band Example Song":
            return httpx.Response(200, json=[record])
        return httpx.Response(200, json=[])

    client = httpx.Client(transport=httpx.MockTransport(handler))
    doc = LyricsService(client=client).lookup("The Example Band", "Example Song", 200)
    assert doc is not None and doc.synced is True
    assert doc.duration_sec == 199.5
    seq = [
        ("strict" if "artist_name" in r.url.params else r.url.params.get("q") or "track")
        for r in requests
        if r.url.path == "/api/search"
    ]
    assert seq[:2] == ["strict", "The Example Band Example Song"]


def test_best_lrclib_record_rejects_closer_duration_cover_and_live_edits():
    records = fixture("private_hell_versions.json")
    best = best_lrclib_record(records, 171, artist="Iggy Pop", title="Private Hell")
    assert best is not None and best["id"] == 1122953
    assert [r["id"] for r in ranked_lrclib_records(records, 171, artist="Iggy Pop", title="Private Hell")] == [
        1122953
    ]


def test_ranked_track_search_filters_other_artists():
    records = fixture("private_hell_search_track.json")
    ranked = ranked_lrclib_records(records, 171, artist="Iggy Pop", title="Private Hell")
    assert ranked and ranked[0]["id"] == 4819917
    assert {r["artistName"] for r in ranked} <= {"Iggy Pop", "Iggy & Green Day", "Iggy Pop & Green Day"}
    best = best_lrclib_record(records, 171, artist="Iggy Pop", title="Private Hell")
    assert best is not None and best["artistName"] == "Iggy Pop"


def test_lookup_retries_better_lyrics_with_lrclib_album():
    calls = []
    plain = dict(fixture("iggy_pop_private_hell_get.json"))
    plain["syncedLyrics"] = None
    plain["plainLyrics"] = "line one\nline two"
    plain["albumName"] = "Skull Ring"

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.betterlyrics.org":
            calls.append(request)
            if request.url.params.get("al") == "Skull Ring":
                return httpx.Response(200, json={"ttml": TTML_TWO_LINES})
            return httpx.Response(401, json={"error": "API key required"})
        if request.url.host == "itunes.apple.com":
            return httpx.Response(200, json={"results": []})
        if request.url.path == "/api/search":
            return httpx.Response(200, json=[plain])
        return httpx.Response(200, json=plain)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    doc = LyricsService(client=client).lookup("Iggy Pop", "Private Hell", 171)
    assert doc is not None
    assert doc.source == "betterlyrics" and doc.synced is True
    assert [line.text for line in doc.lines] == ["Hello", "World"]
    assert calls[0].url.params.get("al") is None
    assert calls[0].url.params.get("d") == "171"
    hit = calls[-1]
    assert hit.url.params.get("s") == "Private Hell"
    assert hit.url.params.get("a") == "Iggy Pop"
    assert hit.url.params.get("al") == "Skull Ring"
    assert hit.url.params.get("d") == "171"


@pytest.mark.parametrize("status", [401, 404, 422, 429])
def test_better_lyrics_cache_miss_statuses_fall_back_to_lrclib(status):
    synced = {
        "id": 1122953,
        "artistName": "Iggy Pop",
        "trackName": "Private Hell",
        "albumName": "Iggy Pop",
        "duration": 170.0,
        "instrumental": False,
        "syncedLyrics": "[00:10.00] One\n[00:12.00] Two",
        "plainLyrics": "One\nTwo",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.betterlyrics.org":
            return httpx.Response(status, json={"error": "API key required"})
        if request.url.host == "itunes.apple.com":
            return httpx.Response(200, json={"results": []})
        if request.url.path == "/api/get":
            return httpx.Response(200, json=synced)
        return httpx.Response(200, json=[synced])

    client = httpx.Client(transport=httpx.MockTransport(handler))
    doc = LyricsService(client=client).lookup("Iggy Pop", "Private Hell", 171)
    assert doc is not None and doc.source == "lrclib" and doc.synced is True


def test_lookup_uses_itunes_album_when_lrclib_misses():
    better_lyrics_calls = []
    itunes_calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.betterlyrics.org":
            better_lyrics_calls.append(request)
            if request.url.params.get("al") == "Skull Ring":
                return httpx.Response(200, json={"ttml": TTML_TWO_LINES})
            return httpx.Response(401, json={"error": "API key required"})
        if request.url.host == "itunes.apple.com":
            itunes_calls.append(request)
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "artistName": "Somebody Else",
                            "trackName": "Private Hell",
                            "collectionName": "Wrong Album",
                        },
                        {
                            "artistName": "Iggy Pop",
                            "trackName": "Private Hell (feat. Green Day)",
                            "collectionName": "Skull Ring",
                        },
                    ]
                },
            )
        if request.url.path == "/api/get":
            return httpx.Response(404, json=fixture("track_not_found.json"))
        return httpx.Response(200, json=[])

    client = httpx.Client(transport=httpx.MockTransport(handler))
    doc = LyricsService(client=client).lookup("Iggy Pop", "Private Hell", 171)
    assert doc is not None
    assert doc.source == "betterlyrics" and doc.synced is True
    assert len(itunes_calls) == 1
    albums = [r.url.params.get("al") for r in better_lyrics_calls]
    assert albums == [None, "Skull Ring"]


def test_lookup_logs_provider_outcomes(caplog):
    iggy_get = fixture("iggy_pop_private_hell_get.json")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.betterlyrics.org":
            return httpx.Response(401, json={"error": "API key required"})
        if request.url.host == "itunes.apple.com":
            return httpx.Response(200, json={"results": []})
        if request.url.path == "/api/get":
            return httpx.Response(200, json=iggy_get)
        return httpx.Response(200, json=[])

    client = httpx.Client(transport=httpx.MockTransport(handler))
    with caplog.at_level(logging.INFO, logger="singsong.lyrics"):
        doc = LyricsService(client=client).lookup("Iggy Pop Official", "Private Hell", 171)
    assert doc is not None
    messages = [record.getMessage() for record in caplog.records]
    assert any("lyrics metadata normalized" in m and "Iggy Pop" in m for m in messages)
    assert any("betterlyrics cache-miss status=401" in m for m in messages)
    assert any("lrclib hit strategy=get" in m for m in messages)
    assert any("source=lrclib synced=True" in m for m in messages)
