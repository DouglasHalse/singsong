"""Web lyrics research: agreement scoring, Genius page extraction and the researcher loop."""

from __future__ import annotations

from dataclasses import replace

import httpx
import pytest

from singsong.web_lyrics import (
    GENIUS_SEARCH_URL,
    Agreement,
    WebLyricsResearcher,
    agreement,
    candidate_accepted,
    distinctive_phrases,
    extract_genius_lyrics,
    genius_search,
    search_queries,
)

TRANSCRIPT = "walking through the neon rain again tonight we run the city lights until the morning"


def test_agreement_counts_matched_content_words_and_bigrams():
    score = agreement("Walking through the neon rain again", TRANSCRIPT)
    assert score.matched_words == 5
    assert score.matched_bigrams == 5
    assert score.candidate_words == 5
    assert score.transcript_words == 11
    assert score.recall == 1.0
    assert score.precision == pytest.approx(5 / 11)


def test_agreement_does_not_accept_unrelated_text():
    score = agreement("completely different words about summer", TRANSCRIPT)
    assert score.matched_words == 0
    assert candidate_accepted(score) is False


def test_candidate_accepted_requires_every_threshold():
    passing = Agreement(
        matched_words=8,
        matched_bigrams=4,
        candidate_words=16,
        transcript_words=16,
        recall=0.5,
        precision=0.5,
    )
    assert candidate_accepted(passing) is True
    for change in ({"matched_words": 7}, {"matched_bigrams": 3}, {"recall": 0.49}, {"precision": 0.49}):
        assert candidate_accepted(replace(passing, **change)) is False


def test_extract_genius_lyrics_reads_containers_breaks_and_entities():
    page = (
        '<div data-lyrics-container="true"><div data-exclude-from-selection="true">'
        "<button>3 Contributors</button></div>[Verse 1]<br>I can&rsquo;t sleep &amp; I run<br>"
        "two  spaces</div>"
        '<div data-lyrics-container="true"><br>Final line</div>'
    )
    assert extract_genius_lyrics(page) == (
        "[Verse 1]\nI can\u2019t sleep & I run\ntwo spaces\nFinal line"
    )


def test_extract_genius_lyrics_ignores_inline_markup():
    page = '<div data-lyrics-container="true"><i>italic</i> words<br><b>bold</b> line</div>'
    assert extract_genius_lyrics(page) == "italic words\nbold line"


def test_extract_genius_lyrics_returns_none_when_no_container():
    assert extract_genius_lyrics("<html><body>no lyrics here</body></html>") is None


def _search_payload(*results: dict) -> dict:
    return {"response": {"sections": [{"type": "song", "hits": [{"result": r} for r in results]}]}}


def test_genius_search_keeps_song_pages_and_drops_translations_and_artists():
    results = [
        {"url": "https://genius.com/Coldplay-yellow-lyrics", "full_title": "Yellow by Coldplay", "artist_names": "Coldplay"},
        {
            "url": "https://genius.com/Genius-english-translations-coldplay-yellow-english-translation-lyrics",
            "full_title": "Yellow (English Translation)",
            "artist_names": "Genius English Translations",
        },
        {"url": "https://genius.com/artists/Coldplay"},
        {"url": "https://genius.com/Coldplay-yellow-lyrics", "full_title": "Yellow by Coldplay"},
        {"url": "https://evil.example/Coldplay-yellow-lyrics"},
    ]
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["q"] = request.url.params["q"]
        return httpx.Response(200, json=_search_payload(*results))

    client = httpx.Client(transport=httpx.MockTransport(handler))
    found = genius_search(client, "Coldplay Yellow")
    assert [candidate.url for candidate in found] == ["https://genius.com/Coldplay-yellow-lyrics"]
    assert found[0].site == "genius.com"
    assert found[0].title == "Yellow by Coldplay"
    assert found[0].artist == "Coldplay"
    assert seen == {"path": "/api/search/multi", "q": "Coldplay Yellow"}
    assert GENIUS_SEARCH_URL == "https://genius.com/api/search/multi"


def test_genius_search_returns_empty_list_without_sections():
    client = httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"response": {}}))
    )
    assert genius_search(client, "nothing") == []


def test_distinctive_phrases_picks_quoted_content_windows():
    assert distinctive_phrases(TRANSCRIPT) == [
        '"walking through the neon rain"',
        '"city lights until the morning"',
    ]
    assert distinctive_phrases("la la la oh yeah") == []


def test_search_queries_puts_artist_and_title_first():
    queries = search_queries("Coldplay", "Yellow", TRANSCRIPT)
    assert queries[0] == "Coldplay Yellow"
    assert queries[1:] == distinctive_phrases(TRANSCRIPT)


GOOD_URL = "https://genius.com/artist-demo-lyrics"
BAD_URL = "https://genius.com/artist-other-lyrics"
GOOD_LINES = ["walking through the neon rain again", "tonight we run the city lights", "until the morning"]


def _search_json(urls: list[str]) -> dict:
    return _search_payload(
        *[{"url": url, "full_title": "Demo by Artist", "artist_names": "Artist"} for url in urls]
    )


def _page(lines: list[str]) -> str:
    return '<div data-lyrics-container="true">' + "<br>".join(lines) + "</div>"


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_research_accepts_a_candidate_the_transcript_confirms():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/search/multi":
            return httpx.Response(200, json=_search_json([GOOD_URL]))
        if str(request.url) == GOOD_URL:
            return httpx.Response(200, text=_page(GOOD_LINES))
        return httpx.Response(404)

    hit = WebLyricsResearcher(_client(handler)).research("Artist", "Demo", TRANSCRIPT)
    assert hit is not None
    assert hit.url == GOOD_URL
    assert hit.title == "Demo by Artist"
    assert hit.text == "\n".join(GOOD_LINES)
    assert hit.matched_words == 11
    assert hit.matched_bigrams == 14
    assert hit.recall == 1.0
    assert hit.precision == 1.0


def test_research_skips_a_candidate_the_transcript_rejects():
    fetched = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/search/multi":
            return httpx.Response(200, json=_search_json([BAD_URL, GOOD_URL]))
        fetched.append(str(request.url))
        if str(request.url) == BAD_URL:
            return httpx.Response(200, text=_page(["completely different words about summer"]))
        return httpx.Response(200, text=_page(GOOD_LINES))

    hit = WebLyricsResearcher(_client(handler)).research("Artist", "Demo", TRANSCRIPT)
    assert hit is not None and hit.url == GOOD_URL
    assert fetched == [BAD_URL, GOOD_URL]


def test_research_falls_back_to_a_transcript_phrase_query():
    queries = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/search/multi":
            queries.append(request.url.params["q"])
            if request.url.params["q"] == "Artist Demo":
                return httpx.Response(200, json=_search_json([]))
            return httpx.Response(200, json=_search_json([GOOD_URL]))
        return httpx.Response(200, text=_page(GOOD_LINES))

    hit = WebLyricsResearcher(_client(handler)).research("Artist", "Demo", TRANSCRIPT)
    assert hit is not None
    assert queries == ["Artist Demo", '"walking through the neon rain"']


def test_research_returns_none_when_search_and_pages_fail():
    def search_error(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    def page_error(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/search/multi":
            return httpx.Response(200, json=_search_json([GOOD_URL]))
        return httpx.Response(503)

    def connect_error(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    for handler in (search_error, page_error, connect_error):
        researcher = WebLyricsResearcher(_client(handler), max_queries=1)
        assert researcher.research("Artist", "Demo", TRANSCRIPT) is None


def test_research_stops_after_max_fetches():
    urls = [f"https://genius.com/artist-demo-{index}-lyrics" for index in range(3)]
    pages = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/search/multi":
            return httpx.Response(200, json=_search_json(urls))
        pages.append(str(request.url))
        return httpx.Response(200, text=_page(["completely different words about summer"]))

    researcher = WebLyricsResearcher(_client(handler), max_fetches=2)
    assert researcher.research("Artist", "Demo", TRANSCRIPT) is None
    assert pages == urls[:2]


def test_research_with_an_expired_deadline_makes_no_request():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(500)

    researcher = WebLyricsResearcher(_client(handler), deadline_sec=-1.0)
    assert researcher.research("Artist", "Demo", TRANSCRIPT) is None
    assert calls == []
