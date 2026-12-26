import httpx

from singsong.lyrics import (
    LyricsService,
    best_lrclib_record,
    parse_lrc,
    parse_ttml,
)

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
