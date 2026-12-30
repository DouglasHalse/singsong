"""Web lyric research: find a song's lyric text online and check it against the transcript.

When the lyric providers miss, the neural karaoke pipeline asks this module to search
Genius for the song's lyric page, read the candidate texts and keep the first one whose
content words agree with the song's Whisper transcript. The caller anchors the accepted
text to the Whisper word clock (singsong.neural_sync.infer_line_timings).
"""

from __future__ import annotations

import html
import logging
import re
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

from .vocal_detect import _IGNORED_WORDS, _content_words, analyze_transcript, normalize_tokens

logger = logging.getLogger(__name__)

WEB_LYRICS_SOURCE = "web-lyrics"
GENIUS_HOST = "genius.com"
GENIUS_SEARCH_URL = "https://genius.com/api/search/multi"
USER_AGENT = "SingSong (https://github.com/DouglasHalse/singsong)"

# Acceptance rule measured on the Jam-ALT benchmark (79 songs, 6,162 wrong-song pairs,
# scripts/web_lyrics_probe.py --sweep): 74/79 same-song pairs pass (min matched 28 words,
# min 40 bigrams, min recall 0.62, min precision 0.61); 0/6,162 wrong-song pairs pass.
MIN_CANDIDATE_MATCHED_WORDS = 8
MIN_CANDIDATE_MATCHED_BIGRAMS = 4
MIN_CANDIDATE_RECALL = 0.5
MIN_CANDIDATE_PRECISION = 0.5


@dataclass(frozen=True)
class Agreement:
    matched_words: int
    matched_bigrams: int
    candidate_words: int
    transcript_words: int
    recall: float
    precision: float


def agreement(text: str, transcript: str) -> Agreement:
    """Content-word agreement between a candidate lyric text and a transcript."""
    result = analyze_transcript(transcript, text.splitlines())
    candidate_words = len(set(_content_words(normalize_tokens(text))))
    transcript_words = len(set(_content_words(normalize_tokens(transcript))))
    return Agreement(
        matched_words=result.matched_words,
        matched_bigrams=result.matched_bigrams,
        candidate_words=candidate_words,
        transcript_words=transcript_words,
        recall=result.matched_words / candidate_words if candidate_words else 0.0,
        precision=result.matched_words / transcript_words if transcript_words else 0.0,
    )


def candidate_accepted(score: Agreement) -> bool:
    """True when the transcript confirms the text strongly enough to replace generated lyrics."""
    return (
        score.matched_words >= MIN_CANDIDATE_MATCHED_WORDS
        and score.matched_bigrams >= MIN_CANDIDATE_MATCHED_BIGRAMS
        and score.recall >= MIN_CANDIDATE_RECALL
        and score.precision >= MIN_CANDIDATE_PRECISION
    )


_TRANSLATION_MARKERS = ("translat", "traduc", "uebersetz", "ubersetz", "ceviri", "vertal")
_DIV_TAG_RE = re.compile(r"<(/?)div\b[^>]*>", re.IGNORECASE)
_LYRICS_BLOCK_RE = re.compile(r'<div[^>]*data-lyrics-container="true"[^>]*>', re.IGNORECASE)
_EXCLUDED_BLOCK_RE = re.compile(r'<div[^>]*data-exclude-from-selection="true"[^>]*>', re.IGNORECASE)
_BR_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
_TAG_RE = re.compile(r"<[^>]+>")


def _div_block_end(raw: str, start: int) -> tuple[str, int] | None:
    """Content of the div whose opening tag ends at `start`, and the index right after its close."""
    depth = 1
    for match in _DIV_TAG_RE.finditer(raw, start):
        depth += -1 if match.group(1) else 1
        if depth == 0:
            return raw[start : match.start()], match.end()
    return None


def _strip_excluded_divs(block: str) -> str:
    parts: list[str] = []
    pos = 0
    while True:
        match = _EXCLUDED_BLOCK_RE.search(block, pos)
        if match is None:
            parts.append(block[pos:])
            break
        parts.append(block[pos : match.start()])
        tail = _div_block_end(block, match.end())
        if tail is None:
            break
        pos = tail[1]
    return "".join(parts)


def extract_genius_lyrics(html_text: str) -> str | None:
    """Lyric lines of a Genius song page (containers joined, excluded widgets dropped)."""
    blocks: list[str] = []
    pos = 0
    while True:
        match = _LYRICS_BLOCK_RE.search(html_text, pos)
        if match is None:
            break
        tail = _div_block_end(html_text, match.end())
        if tail is None:
            break
        blocks.append(_strip_excluded_divs(tail[0]))
        pos = tail[1]
    if not blocks:
        return None
    text = _BR_RE.sub("\n", "\n".join(blocks))
    lines = [" ".join(line.split()) for line in html.unescape(_TAG_RE.sub("", text)).splitlines()]
    lines = [line for line in lines if line]
    return "\n".join(lines) if lines else None


@dataclass(frozen=True)
class WebCandidate:
    url: str
    site: str
    title: str
    artist: str


def _genius_song_url(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme == "https" and parts.netloc == GENIUS_HOST and parts.path.endswith("-lyrics")


def _translation_url(url: str) -> bool:
    slug = urlsplit(url).path.lower()
    return any(marker in slug for marker in _TRANSLATION_MARKERS)


def genius_search(client: httpx.Client, query: str, *, limit: int = 5) -> list[WebCandidate]:
    """Lyric-page candidates for a Genius search query, in result order, deduplicated."""
    response = client.get(GENIUS_SEARCH_URL, params={"per_page": limit, "q": query})
    response.raise_for_status()
    payload = response.json()
    candidates: list[WebCandidate] = []
    seen: set[str] = set()
    for section in (payload.get("response") or {}).get("sections") or []:
        for hit in section.get("hits") or []:
            result = hit.get("result") or {}
            url = str(result.get("url") or "")
            if url in seen or not _genius_song_url(url) or _translation_url(url):
                continue
            seen.add(url)
            candidates.append(
                WebCandidate(
                    url=url,
                    site=GENIUS_HOST,
                    title=str(result.get("full_title") or result.get("title") or "").strip(),
                    artist=str(result.get("artist_names") or "").strip(),
                )
            )
            if len(candidates) >= limit:
                return candidates
    return candidates


def distinctive_phrases(transcript: str, *, count: int = 2, window: int = 5) -> list[str]:
    """Quoted windows of the transcript with the most distinctive words, in text order."""
    tokens = normalize_tokens(transcript)
    if len(tokens) < window:
        return []
    scored: list[tuple[int, int]] = []
    for start in range(len(tokens) - window + 1):
        chunk = tokens[start : start + window]
        content = [token for token in chunk if token not in _IGNORED_WORDS and len(token) >= 3]
        if len(content) >= 3:
            scored.append((sum(len(token) for token in content), start))
    scored.sort(key=lambda item: (-item[0], item[1]))
    starts: list[int] = []
    for _, start in scored:
        if any(abs(start - chosen) < window for chosen in starts):
            continue
        starts.append(start)
        if len(starts) >= count:
            break
    return ['"' + " ".join(tokens[start : start + window]) + '"' for start in sorted(starts)]


def search_queries(artist: str, title: str, transcript: str) -> list[str]:
    """Metadata query first, then the transcript's most distinctive phrase windows."""
    base = " ".join(part for part in (artist.strip(), title.strip()) if part).strip()
    queries = [base] if base else []
    queries.extend(distinctive_phrases(transcript))
    return queries


@dataclass(frozen=True)
class WebLyricsHit:
    text: str
    url: str
    title: str
    matched_words: int
    matched_bigrams: int
    recall: float
    precision: float


class WebLyricsResearcher:
    """Search Genius for a song's lyric text; keep the first candidate the transcript confirms."""

    def __init__(
        self,
        client: httpx.Client | None = None,
        *,
        timeout_sec: float = 10.0,
        deadline_sec: float = 30.0,
        max_fetches: int = 6,
        max_queries: int = 3,
    ) -> None:
        self._owns_client = client is None
        self._client = client or httpx.Client(
            timeout=timeout_sec, headers={"User-Agent": USER_AGENT}, follow_redirects=True
        )
        self._deadline_sec = deadline_sec
        self._max_fetches = max_fetches
        self._max_queries = max_queries

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def research(self, artist: str, title: str, transcript: str) -> WebLyricsHit | None:
        deadline = time.monotonic() + self._deadline_sec
        fetched: set[str] = set()
        for query in search_queries(artist, title, transcript)[: self._max_queries]:
            if time.monotonic() >= deadline:
                break
            try:
                candidates = genius_search(self._client, query)
            except Exception as exc:
                logger.info("web lyrics search failed for %r (%s): %s", title, query, exc)
                continue
            for candidate in candidates:
                if candidate.url in fetched:
                    continue
                if len(fetched) >= self._max_fetches or time.monotonic() >= deadline:
                    return None
                fetched.add(candidate.url)
                try:
                    response = self._client.get(candidate.url)
                except Exception as exc:
                    logger.info("web lyrics page %s failed: %s", candidate.url, exc)
                    continue
                if response.status_code != 200:
                    logger.info("web lyrics page %s returned HTTP %s", candidate.url, response.status_code)
                    continue
                text = extract_genius_lyrics(response.text)
                if text is None:
                    continue
                score = agreement(text, transcript)
                if not candidate_accepted(score):
                    logger.info(
                        "web lyrics %s rejected: %d matched words, recall %.2f, precision %.2f",
                        candidate.url,
                        score.matched_words,
                        score.recall,
                        score.precision,
                    )
                    continue
                return WebLyricsHit(
                    text=text,
                    url=candidate.url,
                    title=candidate.title,
                    matched_words=score.matched_words,
                    matched_bigrams=score.matched_bigrams,
                    recall=score.recall,
                    precision=score.precision,
                )
        return None
