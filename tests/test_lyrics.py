import json
import logging
from pathlib import Path

import httpx
import pytest

from singsong.lyrics import (
    LyricsService,
    best_lrclib_record,
    parse_lrc,
    parse_lyricsfile,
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


def test_better_lyrics_is_used_when_lrclib_misses():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.url.host == "api.betterlyrics.org":
            return httpx.Response(200, json={"ttml": TTML_TWO_LINES})
        return httpx.Response(500)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    doc = LyricsService(client=client).lookup("Radiohead", "Creep", 239)
    assert doc is not None
    assert doc.source == "betterlyrics" and doc.synced is True
    assert [line.text for line in doc.lines] == ["Hello", "World"]
    better_calls = [r for r in calls if r.url.host == "api.betterlyrics.org"]
    assert better_calls and better_calls[0].url.params.get("d") == "239"
    assert better_calls[0].url.params.get("al") is None
    assert calls[0].url.host == "lrclib.net"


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
    assert requests and requests[0].url.path == "/api/get"
    # The /api/get hit is line-only, so one strict two-field search probes for a word-timed
    # alternate; no q=/track fallbacks are needed.
    probe = [
        r
        for r in requests
        if r.url.path == "/api/search"
        and r.url.params.get("artist_name") == "Mori Calliope"
        and r.url.params.get("track_name") == "Off With Their Heads"
    ]
    fallbacks = [
        r
        for r in requests
        if r.url.path == "/api/search" and "q" in r.url.params
    ]
    assert fallbacks == [] and len(probe) <= 1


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


def test_lookup_uses_lrclib_album_for_better_lyrics():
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
    assert len(calls) == 1
    hit = calls[0]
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
    assert albums == ["Skull Ring"]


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


# --- word / syllable timing -------------------------------------------------

WORD_SYNC_YAML_HEAD = """version: '1.0'
metadata:
  title: Test Signal
  artist: Example Artist
lines:
"""


def _word_yaml(lines: str) -> str:
    return WORD_SYNC_YAML_HEAD + lines


def _word_record(lyricsfile: str, **overrides) -> dict:
    record = {
        "id": 1,
        "artistName": "Example Artist",
        "trackName": "Test Signal",
        "albumName": "Fixture Album",
        "duration": 100.0,
        "instrumental": False,
        "hasWordSync": True,
        "plainLyrics": "one\ntwo",
        "syncedLyrics": "[00:01.00] LRC one\n[00:03.00] LRC two",
        "lyricsfile": lyricsfile,
    }
    record.update(overrides)
    return record


def _line_record(record_id: int = 2, duration: float = 100.0, **overrides) -> dict:
    record = {
        "id": record_id,
        "artistName": "Example Artist",
        "trackName": "Test Signal",
        "albumName": "Fixture Album",
        "duration": duration,
        "instrumental": False,
        "hasWordSync": False,
        "plainLyrics": "one\ntwo",
        "syncedLyrics": "[00:01.00] LRC one\n[00:03.00] LRC two",
        "lyricsfile": None,
    }
    record.update(overrides)
    return record


def _mock_lyrics(handler):
    return LyricsService(client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_parse_lyricsfile_preserves_word_tokens_and_yaml11_text():
    text = fixture("word_sync_get.json")["lyricsfile"]
    lines = parse_lyricsfile(text)
    assert len(lines) == 10
    assert lines[0].start_sec == 13.48 and lines[0].end_sec == 16.799
    assert lines[0].text == "Turn the radio on"
    assert [word.text for word in lines[0].words] == ["Turn ", "the ", "radio ", "on"]
    assert lines[0].words[0].start_sec == 13.48
    # YAML 1.1 would load `on` as True and `12:30` as 750; the lyrics loader keeps text.
    assert lines[1].words[-1].text == "12:30"
    assert "".join(word.text for word in lines[1].words) == lines[1].text
    assert "".join(word.text for word in lines[5].words) == lines[5].text
    syllable_fixture = _word_yaml(
        "- text: Hello world\n"
        "  start_ms: 1000\n"
        "  end_ms: 2000\n"
        "  words:\n"
        "  - text: Hel\n"
        "    start_ms: 1000\n"
        "  - text: 'lo '\n"
        "    start_ms: 1300\n"
        "  - text: world\n"
        "    start_ms: 1600\n"
    )
    syllable_lines = parse_lyricsfile(syllable_fixture)
    assert [word.text for word in syllable_lines[0].words] == ["Hel", "lo ", "world"]


def test_lrclib_word_sync_record_returns_word_timing():
    record = fixture("word_sync_get.json")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.betterlyrics.org":
            return httpx.Response(401, json={"error": "API key required"})
        if request.url.path == "/api/get":
            return httpx.Response(200, json=record)
        return httpx.Response(200, json=[])

    doc = _mock_lyrics(handler).lookup("Example Artist", "Test Signal", 197)
    assert doc is not None
    assert doc.source == "lrclib" and doc.synced is True
    assert doc.timing == "word"
    assert doc.duration_sec == 197.0
    assert len(doc.lines) == 10
    assert all(line.words for line in doc.lines)
    assert doc.lines[1].words[-1].text == "12:30"
    assert doc.lines[0].words[0].model_dump() == {
        "text": "Turn ",
        "start_sec": 13.48,
        "end_sec": None,
    }


def test_lrclib_record_without_words_stays_line_level():
    lyricsfile = _word_yaml(
        "- text: First line\n"
        "  start_ms: 1000\n"
        "  end_ms: 2000\n"
        "- text: ''\n"
        "  start_ms: 2500\n"
        "  end_ms: 3000\n"
        "- text: Second line\n"
        "  start_ms: 4000\n"
        "  end_ms: 5000\n"
        "  words: []\n"
    )
    record = _word_record(lyricsfile, hasWordSync=False)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.betterlyrics.org":
            return httpx.Response(401, json={"error": "API key required"})
        if request.url.path == "/api/get":
            return httpx.Response(200, json=record)
        return httpx.Response(200, json=[])

    doc = _mock_lyrics(handler).lookup("Example Artist", "Test Signal", 100)
    assert doc is not None and doc.synced is True
    assert doc.timing == "line"
    assert [line.text for line in doc.lines] == ["First line", "Second line"]
    assert all(line.words is None for line in doc.lines)


def test_lyricsfile_words_are_preferred_over_synced_lrc():
    lyricsfile = _word_yaml(
        "- text: Yaml line\n"
        "  start_ms: 1000\n"
        "  end_ms: 2000\n"
        "  words:\n"
        "  - text: 'Yaml '\n"
        "    start_ms: 1000\n"
        "  - text: line\n"
        "    start_ms: 1500\n"
    )
    record = _word_record(lyricsfile, syncedLyrics="[00:09.00] LRC line")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.betterlyrics.org":
            return httpx.Response(401, json={"error": "API key required"})
        if request.url.path == "/api/get":
            return httpx.Response(200, json=record)
        return httpx.Response(200, json=[])

    doc = _mock_lyrics(handler).lookup("Example Artist", "Test Signal", 100)
    assert doc is not None and doc.timing == "word"
    assert [line.text for line in doc.lines] == ["Yaml line"]
    assert doc.lines[0].start_sec == 1.0


@pytest.mark.parametrize(
    "words_yaml",
    [
        # out-of-order starts
        "- text: 'a '\n  start_ms: 1200\n- text: b\n  start_ms: 1100\n",
        # starts before the line
        "- text: 'a '\n  start_ms: 500\n- text: b\n  start_ms: 1200\n",
        # starts after the line end
        "- text: 'a '\n  start_ms: 1000\n- text: b\n  start_ms: 9000\n",
        # empty token text
        "- text: ' '\n  start_ms: 1000\n- text: b\n  start_ms: 1200\n",
        # missing start timestamp
        "- text: 'a '\n  start_ms: nope\n- text: b\n  start_ms: 1200\n",
    ],
)
def test_invalid_lyricsfile_words_fall_back_to_line_level(words_yaml):
    lyricsfile = (
        WORD_SYNC_YAML_HEAD
        + "- text: Keep this line\n"
        + "  start_ms: 1000\n"
        + "  end_ms: 2000\n"
        + "  words:\n"
        + "".join("  " + row + "\n" for row in words_yaml.strip().splitlines())
    )
    lines = parse_lyricsfile(lyricsfile)
    assert len(lines) == 1
    assert lines[0].text == "Keep this line"
    assert lines[0].words is None


def test_unreadable_lyricsfile_falls_back_to_synced_lrc():
    record = _word_record("lines: [unterminated", syncedLyrics="[00:01.00] LRC one\n[00:03.00] LRC two")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.betterlyrics.org":
            return httpx.Response(401, json={"error": "API key required"})
        if request.url.path == "/api/get":
            return httpx.Response(200, json=record)
        return httpx.Response(200, json=[])

    doc = _mock_lyrics(handler).lookup("Example Artist", "Test Signal", 100)
    assert doc is not None and doc.synced is True and doc.timing == "line"
    assert [line.text for line in doc.lines] == ["LRC one", "LRC two"]


TTML_WORD_LINES = """<tt xmlns="http://www.w3.org/ns/ttml" xmlns:itunes="http://music.apple.com/lyric-ttml-internal" xmlns:ttm="http://www.w3.org/ns/ttml#metadata" itunes:timing="Word"><body><div>
<p begin="27.395" end="28.960"><span begin="27.395" end="27.549">I</span> <span begin="27.549" end="27.900">been</span> <span begin="27.900" end="28.960">calling</span></p>
<p begin="29.100" end="31.000"><span begin="29.100" end="29.400">You</span> <span begin="29.400" end="29.800">and</span> <span begin="29.800" end="30.200">me</span><span ttm:role="x-bg"><span begin="30.200" end="30.600">(oh</span><span begin="30.600" end="31.000">yeah)</span></span></p>
</div></body></tt>"""

TTML_LINE_ONLY = """<tt xmlns="http://www.w3.org/ns/ttml" xmlns:itunes="http://music.apple.com/lyric-ttml-internal" itunes:timing="Line"><body><div>
<p begin="6.677" end="8.240">Hello</p>
<p begin="10.500" end="12.000">World</p>
</div></body></tt>"""


def test_parse_ttml_word_spans_build_exact_tokens():
    lines = parse_ttml(TTML_WORD_LINES)
    assert [line.text for line in lines] == ["I been calling", "You and me(ohyeah)"]
    first = lines[0]
    assert [(w.text, w.start_sec, w.end_sec) for w in first.words] == [
        ("I ", 27.395, 27.549),
        ("been ", 27.549, 27.9),
        ("calling", 27.9, 28.96),
    ]
    assert "".join(w.text for w in first.words) == first.text
    second = lines[1]
    assert [w.text for w in second.words] == ["You ", "and ", "me", "(oh", "yeah)"]
    assert "".join(w.text for w in second.words) == second.text


def test_parse_ttml_line_only_has_no_words():
    ttml = """<tt xmlns="http://www.w3.org/ns/ttml" itunes:timing="Line" xmlns:itunes="http://music.apple.com/lyric-ttml-internal"><body><div>
<p begin="1.000" end="2.000">Plain   line  one</p>
<p begin="2.500" end="3.500">  Second line </p>
</div></body></tt>"""
    lines = parse_ttml(ttml)
    assert [(line.start_sec, line.end_sec, line.text) for line in lines] == [
        (1.0, 2.0, "Plain line one"),
        (2.5, 3.5, "Second line"),
    ]
    assert all(line.words is None for line in lines)


def test_parse_ttml_handles_untimed_and_malformed_spans():
    ttml = """<tt xmlns="http://www.w3.org/ns/ttml"><body><div>
<p begin="5.000" end="8.000"><span begin="5.000" end="5.500">Hel</span><span>lo</span> <span begin="oops">world</span> <span begin="6.000" end="7.000"><b>bold</b></span></p>
</div></body></tt>"""
    lines = parse_ttml(ttml)
    assert len(lines) == 1
    line = lines[0]
    assert line.text == "Hello world bold"
    # Untimed text between two timed spans joins the preceding token; a malformed begin
    # degrades to plain text instead of failing the line.
    assert [word.text for word in line.words] == ["Hello world ", "bold"]


def test_word_timing_detects_syllable_boundaries():
    syllable = _word_yaml(
        "- text: Hello there\n"
        "  start_ms: 1000\n"
        "  end_ms: 2000\n"
        "  words:\n"
        "  - text: Hel\n"
        "    start_ms: 1000\n"
        "  - text: 'lo '\n"
        "    start_ms: 1300\n"
        "  - text: there\n"
        "    start_ms: 1600\n"
    )
    words = _word_yaml(
        "- text: Hello there\n"
        "  start_ms: 1000\n"
        "  end_ms: 2000\n"
        "  words:\n"
        "  - text: 'Hello '\n"
        "    start_ms: 1000\n"
        "  - text: there\n"
        "    start_ms: 1600\n"
    )
    assert LyricsService._doc_from_lrclib(_word_record(syllable), duration_sec=100).timing == "syllable"
    assert LyricsService._doc_from_lrclib(_word_record(words), duration_sec=100).timing == "word"
    assert LyricsService._doc_from_lrclib(_line_record(), duration_sec=100).timing == "line"


def test_better_lyrics_word_ttml_returns_word_timing_and_wins_over_lrclib():
    lrclib_calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.betterlyrics.org":
            return httpx.Response(200, json={"ttml": TTML_WORD_LINES})
        lrclib_calls.append(request)
        return httpx.Response(200, json=fixture("word_sync_get.json"))

    doc = _mock_lyrics(handler).lookup("Example Artist", "Test Signal", 100)
    assert doc is not None and doc.source == "betterlyrics" and doc.timing == "word"
    assert len(doc.lines[0].words) == 3
    assert any(r.url.path == "/api/get" for r in lrclib_calls)


def test_lrclib_word_sync_wins_over_better_lyrics_line_hit():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.betterlyrics.org":
            return httpx.Response(200, json={"ttml": TTML_LINE_ONLY})
        if request.url.path == "/api/get":
            return httpx.Response(200, json=fixture("word_sync_get.json"))
        return httpx.Response(200, json=[])

    doc = _mock_lyrics(handler).lookup("Example Artist", "Test Signal", 197)
    assert doc is not None and doc.source == "lrclib" and doc.timing == "word"
    assert len(doc.lines) == 10


def test_better_lyrics_line_hit_survives_when_lrclib_has_no_word_sync():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.betterlyrics.org":
            return httpx.Response(200, json={"ttml": TTML_LINE_ONLY})
        if request.url.path == "/api/get":
            return httpx.Response(200, json=_line_record(duration=197.0))
        return httpx.Response(200, json=[])

    doc = _mock_lyrics(handler).lookup("Example Artist", "Test Signal", 197)
    assert doc is not None and doc.source == "betterlyrics" and doc.timing == "line"
    assert [line.text for line in doc.lines] == ["Hello", "World"]


def test_lookup_rejects_mismatched_duration_word_edit():
    word_record = _word_record(
        fixture("word_sync_get.json")["lyricsfile"], id=3, duration=185.0
    )
    line_record = _line_record(id=2, duration=200.0)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.betterlyrics.org":
            return httpx.Response(401, json={"error": "API key required"})
        if request.url.path == "/api/get":
            return httpx.Response(404, json=fixture("track_not_found.json"))
        if "q" in request.url.params or "track_name" in request.url.params and "artist_name" not in request.url.params:
            return httpx.Response(200, json=[])
        if request.url.params.get("artist_name") == "Example Artist":
            return httpx.Response(200, json=[word_record, line_record])
        return httpx.Response(200, json=[])

    doc = _mock_lyrics(handler).lookup("Example Artist", "Test Signal", 200)
    assert doc is not None and doc.synced is True
    assert doc.timing == "line"
    assert doc.duration_sec == 200.0
    assert all(line.words is None for line in doc.lines)


def test_lookup_prefers_word_synced_alternate_with_matching_duration():
    word_record = _word_record(
        fixture("word_sync_get.json")["lyricsfile"], id=3, duration=199.5
    )
    line_record = _line_record(id=2, duration=200.0)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.betterlyrics.org":
            return httpx.Response(401, json={"error": "API key required"})
        if request.url.path == "/api/get":
            return httpx.Response(404, json=fixture("track_not_found.json"))
        if "artist_name" in request.url.params and "track_name" in request.url.params:
            return httpx.Response(200, json=[line_record, word_record])
        return httpx.Response(200, json=[])

    doc = _mock_lyrics(handler).lookup("Example Artist", "Test Signal", 200)
    assert doc is not None and doc.timing == "word"
    assert doc.duration_sec == 199.5
    assert len(doc.lines) == 10


def test_line_only_get_hit_probes_strict_search_for_word_alternate():
    search_params = []
    word_record = _word_record(fixture("word_sync_get.json")["lyricsfile"], id=3, duration=200.0)
    line_record = _line_record(id=2, duration=200.0)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.betterlyrics.org":
            return httpx.Response(401, json={"error": "API key required"})
        if request.url.path == "/api/get":
            return httpx.Response(200, json=line_record)
        search_params.append(dict(request.url.params))
        return httpx.Response(200, json=[line_record, word_record])

    doc = _mock_lyrics(handler).lookup("Example Artist", "Test Signal", 200)
    assert doc is not None and doc.timing == "word"
    assert doc.duration_sec == 200.0
    assert len(doc.lines) == 10
    assert search_params == [{"artist_name": "Example Artist", "track_name": "Test Signal"}]


def test_line_only_get_hit_keeps_line_doc_when_probe_finds_nothing():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.betterlyrics.org":
            return httpx.Response(401, json={"error": "API key required"})
        if request.url.path == "/api/get":
            return httpx.Response(200, json=_line_record(id=2, duration=200.0))
        return httpx.Response(200, json=[])

    doc = _mock_lyrics(handler).lookup("Example Artist", "Test Signal", 200)
    assert doc is not None and doc.timing == "line"
    assert doc.duration_sec == 200.0


def test_models_default_and_roundtrip_word_timing():
    from singsong.models import LyricLine, LyricWord, LyricsDoc

    legacy_line = LyricLine.model_validate({"start_sec": 1.0, "text": "legacy"})
    assert legacy_line.words is None and legacy_line.end_sec is None
    legacy_doc = LyricsDoc.model_validate(
        {"source": "lrclib", "synced": True, "lines": [{"start_sec": 1.0, "text": "legacy"}]}
    )
    assert legacy_doc.timing is None and legacy_doc.lines[0].words is None

    doc = LyricsDoc(
        source="betterlyrics",
        synced=True,
        timing="word",
        lines=[
            LyricLine(
                start_sec=1.0,
                end_sec=2.0,
                text="hello world",
                words=[
                    LyricWord(text="hello ", start_sec=1.0, end_sec=1.4),
                    LyricWord(text="world", start_sec=1.5),
                ],
            )
        ],
    )
    restored = LyricsDoc.model_validate_json(doc.model_dump_json())
    assert restored == doc
    assert restored.timing == "word"
    assert restored.lines[0].words[1].end_sec is None
    # Line-only documents still carry no words field content for old clients.
    plain = LyricsDoc(source="lrclib", synced=True, lines=[LyricLine(start_sec=1, text="x")])
    assert plain.model_dump()["timing"] is None
    assert plain.model_dump()["lines"][0]["words"] is None


# --- album-scoped Better Lyrics and lyric text agreement ---------------------

TTML_EVIL_WORD = """<tt xmlns="http://www.w3.org/ns/ttml" xmlns:itunes="http://music.apple.com/lyric-ttml-internal" itunes:timing="Word"><body><div>
<p begin="8.376" end="13.406"><span begin="8.376" end="8.679">You</span> <span begin="8.679" end="9.036">called</span> <span begin="9.036" end="9.358">the</span> <span begin="9.358" end="9.988">other</span> <span begin="9.988" end="11.297">day,</span> <span begin="11.297" end="12.118">I</span> <span begin="12.118" end="12.900">stayed</span> <span begin="12.900" end="13.406">away</span></p>
<p begin="14.230" end="19.400"><span begin="14.230" end="14.500">I</span> <span begin="14.500" end="14.900">left</span> <span begin="14.900" end="15.200">your</span> <span begin="15.200" end="15.900">shit</span> <span begin="15.900" end="16.200">on</span> <span begin="16.200" end="16.700">read</span> <span begin="16.700" end="17.300">four</span> <span begin="17.300" end="18.100">times</span> <span begin="18.100" end="19.400">today</span></p>
</div></body></tt>"""

TTML_VOID_WORD = """<tt xmlns="http://www.w3.org/ns/ttml" xmlns:itunes="http://music.apple.com/lyric-ttml-internal" itunes:timing="Word"><body><div>
<p begin="18.959" end="20.575"><span begin="18.959" end="19.265">Ba</span><span begin="19.265" end="20.575">by</span></p>
<p begin="22.244" end="25.471"><span begin="22.244" end="22.601">I'm</span> <span begin="22.601" end="23.202">spinning</span> <span begin="23.202" end="23.690">'round</span> <span begin="23.690" end="23.865">the</span> <span begin="23.865" end="25.471">corner</span></p>
</div></body></tt>"""


def _evil_lrclib_record(**overrides):
    record = _word_record(
        fixture("word_sync_get.json")["lyricsfile"],
        artistName="Melanie Martinez",
        trackName="EVIL",
        albumName="PORTALS",
        duration=246.0,
    )
    record.update(overrides)
    return record


def test_lookup_prefers_album_scoped_better_lyrics_over_album_less_cache_hit():
    # EVIL's album-less Better Lyrics cache entry holds VOID's TTML; the album-scoped
    # key (album=PORTALS) answers EVIL itself.
    better_calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.betterlyrics.org":
            better_calls.append(request)
            if request.url.params.get("al") == "PORTALS":
                return httpx.Response(200, json={"ttml": TTML_EVIL_WORD})
            return httpx.Response(200, json={"ttml": TTML_VOID_WORD})
        if request.url.host == "itunes.apple.com":
            return httpx.Response(200, json={"results": []})
        if request.url.path == "/api/get":
            return httpx.Response(200, json=_evil_lrclib_record())
        return httpx.Response(200, json=[])

    doc = _mock_lyrics(handler).lookup("Melanie Martinez", "EVIL", 247)
    assert doc is not None and doc.source == "betterlyrics" and doc.timing == "word"
    assert [line.text for line in doc.lines] == [
        "You called the other day, I stayed away",
        "I left your shit on read four times today",
    ]
    assert [r.url.params.get("al") for r in better_calls] == ["PORTALS"]


def test_lookup_rejects_album_less_better_lyrics_that_disagrees_with_lrclib(caplog):
    better_calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.betterlyrics.org":
            better_calls.append(request)
            if request.url.params.get("al") == "PORTALS":
                return httpx.Response(401, json={"error": "API key required"})
            return httpx.Response(200, json={"ttml": TTML_VOID_WORD})
        if request.url.host == "itunes.apple.com":
            return httpx.Response(200, json={"results": []})
        if request.url.path == "/api/get":
            return httpx.Response(200, json=_evil_lrclib_record())
        return httpx.Response(200, json=[])

    with caplog.at_level(logging.WARNING, logger="singsong.lyrics"):
        doc = _mock_lyrics(handler).lookup("Melanie Martinez", "EVIL", 247)
    assert doc is not None and doc.source == "lrclib" and doc.timing == "word"
    assert [r.url.params.get("al") for r in better_calls] == ["PORTALS", None]
    assert any("album-less hit disagrees with lrclib" in r.getMessage() for r in caplog.records)


def test_lookup_accepts_album_less_better_lyrics_that_agrees_with_lrclib():
    record = _line_record(
        record_id=2,
        duration=246.0,
        artistName="Melanie Martinez",
        trackName="EVIL",
        albumName="PORTALS",
        syncedLyrics=(
            "[00:08.24] You called the other day, I stayed away\n"
            "[00:14.23] I left your shit on read four times today"
        ),
        plainLyrics="You called the other day, I stayed away\nI left your shit on read four times today",
    )
    better_calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.betterlyrics.org":
            better_calls.append(request)
            if request.url.params.get("al") == "PORTALS":
                return httpx.Response(401, json={"error": "API key required"})
            return httpx.Response(200, json={"ttml": TTML_EVIL_WORD})
        if request.url.host == "itunes.apple.com":
            return httpx.Response(200, json={"results": []})
        if request.url.path == "/api/get":
            return httpx.Response(200, json=record)
        return httpx.Response(200, json=[])

    doc = _mock_lyrics(handler).lookup("Melanie Martinez", "EVIL", 247)
    assert doc is not None and doc.source == "betterlyrics" and doc.timing == "word"
    assert [r.url.params.get("al") for r in better_calls] == ["PORTALS", None]


def test_lyrics_docs_agree_uses_content_words_across_line_splits_and_plain_text():
    from singsong.lyrics import lyrics_docs_agree
    from singsong.models import LyricLine, LyricsDoc

    better = LyricsDoc(
        source="betterlyrics",
        synced=True,
        timing="word",
        lines=[
            LyricLine(start_sec=1.0, text="You called the other day, I stayed away"),
            LyricLine(start_sec=2.0, text="I left your shit on read four times today"),
        ],
    )
    lrclib = LyricsDoc(
        source="lrclib",
        synced=True,
        timing="line",
        lines=[
            LyricLine(start_sec=0.5, text="You called the other day I stayed away I left your shit"),
            LyricLine(start_sec=5.0, text="on read four times today"),
        ],
    )
    void = LyricsDoc(
        source="betterlyrics",
        synced=True,
        timing="word",
        lines=[
            LyricLine(start_sec=1.0, text="Baby, I'm spinning 'round the corner"),
            LyricLine(start_sec=2.0, text="It's tasting kinda lonely and my mind wants to control me"),
        ],
    )
    plain = LyricsDoc(
        source="lrclib",
        synced=False,
        plain_text="You called the other day, I stayed away\nI left your shit on read four times today",
    )
    empty = LyricsDoc(
        source="lrclib",
        synced=True,
        lines=[LyricLine(start_sec=1.0, text="oh oh yeah")],
    )
    assert lyrics_docs_agree(better, lrclib)
    assert lyrics_docs_agree(better, plain)
    assert not lyrics_docs_agree(better, void)
    assert not lyrics_docs_agree(better, empty)



def test_lrclib_throttle_raises_and_aborts_the_fallback_requests():
    from singsong.lyrics import LyricsThrottledError

    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.host)
        if request.url.host == "lrclib.net":
            return httpx.Response(429, headers={"Retry-After": "0"})
        raise AssertionError(f"unexpected request to {request.url.host}")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    with pytest.raises(LyricsThrottledError) as threw:
        LyricsService(client=client).lookup("Radiohead", "Creep", 239)
    assert threw.value.retry_after is not None
    # One retry after the Retry-After pause; the search fallbacks and Better Lyrics are skipped.
    assert calls == ["lrclib.net", "lrclib.net"]


def test_lrclib_retries_after_a_throttle_and_uses_the_record():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.host)
        if request.url.host != "lrclib.net":
            return httpx.Response(404)
        if calls.count("lrclib.net") == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(
            200,
            json={
                "syncedLyrics": "[00:10.00]One\n[00:12.00]Two",
                "plainLyrics": "One\nTwo",
                "duration": 239.0,
                "instrumental": False,
                "albumName": "Pablo Honey",
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    doc = LyricsService(client=client).lookup("Radiohead", "Creep", 239)
    assert doc is not None and doc.source == "lrclib" and doc.synced is True
    assert calls[:2] == ["lrclib.net", "lrclib.net"]


def test_lrclib_hint_fetches_the_probed_record_by_id():
    class Store:
        def record_id_for(self, artist, title, duration):
            return 4242

    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.url.host, request.url.path))
        if request.url.host != "lrclib.net":
            return httpx.Response(404)
        if request.url.path != "/api/get/4242":
            raise AssertionError(f"unexpected lrclib request {request.url}")
        return httpx.Response(
            200,
            json={
                "syncedLyrics": "[00:10.00]One\n[00:12.00]Two",
                "plainLyrics": "One\nTwo",
                "duration": 239.0,
                "instrumental": False,
                "albumName": "Pablo Honey",
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    doc = LyricsService(client=client, level_store=Store()).lookup("Radiohead", "Creep", 239)
    assert doc is not None and doc.source == "lrclib"
    assert [call for call in calls if call[0] == "lrclib.net"] == [
        ("lrclib.net", "/api/get/4242")
    ]


def test_ranked_lrclib_records_accept_v2_search_summaries_and_levels():
    from singsong.lyrics import lyrics_level_of_record

    summaries = [
        {
            "id": 1,
            "trackName": "Bohemian Rhapsody",
            "artistName": "Queen",
            "albumName": "A Night at the Opera",
            "duration": 355.0,
            "instrumental": False,
            "hasWordSync": False,
            "hasPlainLyrics": True,
            "hasSyncedLyrics": False,
            "hasLyricsfile": True,
        },
        {
            "id": 2,
            "trackName": "Bohemian Rhapsody",
            "artistName": "Queen",
            "albumName": "A Night at the Opera",
            "duration": 355.0,
            "instrumental": False,
            "hasWordSync": True,
            "hasPlainLyrics": True,
            "hasSyncedLyrics": True,
            "hasLyricsfile": True,
        },
        {
            "id": 3,
            "trackName": "Bohemian Rhapsody",
            "artistName": "Queen",
            "albumName": "Bohemian Rhapsody",
            "duration": 355.0,
            "instrumental": True,
            "hasWordSync": False,
            "hasPlainLyrics": False,
            "hasSyncedLyrics": False,
            "hasLyricsfile": False,
        },
    ]
    ranked = ranked_lrclib_records(summaries, 355, artist="Queen", title="Bohemian Rhapsody")
    assert [record["id"] for record in ranked] == [2, 1]
    assert lyrics_level_of_record(ranked[0], 355) == "word"
    assert lyrics_level_of_record(ranked[1], 355) == "plain"
    assert lyrics_level_of_record(ranked[0], 360) == "line"



def test_lrclib_throttle_during_the_word_sync_probe_keeps_the_record_already_found():
    lrclib_calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host != "lrclib.net":
            return httpx.Response(404)
        lrclib_calls.append(request.url.path)
        if request.url.path == "/api/get":
            return httpx.Response(
                200,
                json={
                    "syncedLyrics": "[00:10.00]One\n[00:12.00]Two",
                    "plainLyrics": "One\nTwo",
                    "duration": 239.0,
                    "instrumental": False,
                    "albumName": "Pablo Honey",
                },
            )
        return httpx.Response(429, headers={"Retry-After": "0"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    doc = LyricsService(client=client).lookup("Radiohead", "Creep", 239)
    assert doc is not None and doc.source == "lrclib" and doc.synced is True
    assert lrclib_calls[0] == "/api/get"
    assert lrclib_calls[1:] == ["/api/search", "/api/search"]
