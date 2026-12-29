from __future__ import annotations

import logging
import math
import re
import time
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET

import httpx
import yaml

from .lrclib import (
    LRCLIB_GET_URL,
    LRCLIB_SEARCH_URL,
    USER_AGENT,
    LrclibGate,
    client_headers,
    is_throttled,
)
from .metadata import normalize_album, normalize_artist, normalize_title, token_scores, tokenize
from .models import LyricLine, LyricsDoc, LyricWord
from .vocal_detect import lyric_reference

logger = logging.getLogger(__name__)

BETTER_LYRICS_URL = "https://api.betterlyrics.org/getLyrics"
ITUNES_SEARCH_URL = "https://itunes.apple.com/search"

# How long a queued song's lookup may wait inside the LRCLIB budget (pauses and token
# pacing included) before prep treats the answer as unknown and retries later.
LRCLIB_LOOKUP_DEADLINE_SEC = 20.0

LYRICS_LEVEL_WORD = "word"
LYRICS_LEVEL_LINE = "line"
LYRICS_LEVEL_PLAIN = "plain"
LYRICS_LEVEL_NONE = "none"


class LyricsThrottledError(RuntimeError):
    """LRCLIB rate-limited the lookup: the lyrics are unknown, not absent."""

    def __init__(self, retry_after: float | None = None) -> None:
        super().__init__("LRCLIB rate limited the lyrics lookup")
        self.retry_after = retry_after

# Better Lyrics is cache-only without an API key: uncached queries answer 401/422/429,
# a missed cache key can answer 404. All of them mean "no cached lyrics", not an outage.
BETTER_LYRICS_CACHE_MISS_STATUSES = frozenset({401, 403, 404, 422, 429})
MAX_BETTER_LYRICS_ALBUMS = 4
MAX_LRCLIB_DURATION_DELTA_SEC = 20.0
MIN_TOKEN_RECALL = 0.5
# Word timing is only trusted from a record that is the same edit as the video.
WORD_SYNC_MAX_DURATION_DELTA_SEC = 3.0
WORD_TIME_TOLERANCE_SEC = 0.25
WORD_TIMINGS = frozenset({"word", "syllable"})
# Two lyric documents of the same song share most of their content words even when the
# providers split lines or punctuate differently; different songs of one artist share
# almost none. Used to verify an album-less Better Lyrics cache hit.
MIN_AGREEMENT_WORDS = 8
MIN_AGREEMENT_RECALL = 0.5
# Extra words in a record title that mark a different recording of the song.
VERSION_TOKENS = frozenset(
    {
        "live",
        "acoustic",
        "acapella",
        "cappella",
        "cover",
        "karaoke",
        "instrumental",
        "remix",
        "remixed",
        "demo",
        "unplugged",
        "nightcore",
        "slowed",
        "reverb",
        "sped",
        "orchestral",
        "piano",
        "radio",
        "edit",
        "edited",
        "extended",
        "lullaby",
        "lofi",
        "8d",
        "version",
    }
)

_TIMESTAMP_RE = re.compile(r"\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]")
_ENHANCED_RE = re.compile(r"<\d{1,3}:\d{2}(?:[.:]\d{1,3})?>")


def _fraction_to_seconds(frac: str | None) -> float:
    if not frac:
        return 0.0
    return int(frac.ljust(3, "0")) / 1000.0


def parse_lrc(text: str) -> list[LyricLine]:
    lines: list[LyricLine] = []
    for raw in text.splitlines():
        stamps = list(_TIMESTAMP_RE.finditer(raw))
        if not stamps:
            continue
        line_text = _ENHANCED_RE.sub("", _TIMESTAMP_RE.sub("", raw)).strip()
        if not line_text:
            continue
        for match in stamps:
            start = int(match.group(1)) * 60 + int(match.group(2)) + _fraction_to_seconds(match.group(3))
            lines.append(LyricLine(start_sec=start, text=line_text))
    return sorted(lines, key=lambda line: line.start_sec)


def _time_to_sec(raw: str) -> float:
    parts = raw.strip().split(":")
    if len(parts) == 1:
        return float(parts[0])
    if len(parts) == 2:
        return int(parts[0]) * 60 + float(parts[1])
    if len(parts) == 3:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    raise ValueError(f"Invalid TTML time: {raw!r}")


def _time_to_sec_or_none(raw) -> float | None:
    if not raw:
        return None
    try:
        return _time_to_sec(raw)
    except (TypeError, ValueError):
        return None


def _local_name(tag) -> str:
    return str(tag).rsplit("}", 1)[-1]


def _validated_words(words: list[LyricWord] | None, line: LyricLine) -> list[LyricWord] | None:
    """Timed tokens are only kept when they can drive highlighting safely inside the line."""
    if not words:
        return None
    end_limit = None if line.end_sec is None else line.end_sec + WORD_TIME_TOLERANCE_SEC
    previous: float | None = None
    for word in words:
        if not isinstance(word.text, str) or not word.text.strip():
            return None
        if not math.isfinite(word.start_sec):
            return None
        if word.start_sec < line.start_sec - WORD_TIME_TOLERANCE_SEC:
            return None
        if end_limit is not None and word.start_sec > end_limit:
            return None
        if previous is not None and word.start_sec < previous:
            return None
        if word.end_sec is not None and (
            not math.isfinite(word.end_sec) or word.end_sec < word.start_sec
        ):
            return None
        previous = word.start_sec
    return words


def _doc_timing(lines: list[LyricLine]) -> str | None:
    """``syllable`` when most token joins carry no whitespace, ``word`` when timed, else None."""
    boundaries = 0
    tight = 0
    timed = False
    for line in lines:
        words = line.words or []
        if words:
            timed = True
        for first, second in zip(words, words[1:]):
            boundaries += 1
            if not first.text[-1:].isspace() and not second.text[:1].isspace():
                tight += 1
    if not timed:
        return None
    if boundaries and tight * 2 >= boundaries:
        return "syllable"
    return "word"


_BOOL_TAG = "tag:yaml.org,2002:bool"
_INT_TAG = "tag:yaml.org,2002:int"
_FLOAT_TAG = "tag:yaml.org,2002:float"
_DROPPED_YAML_TAGS = frozenset({_BOOL_TAG, _INT_TAG, _FLOAT_TAG, "tag:yaml.org,2002:timestamp"})


class _LyricsYamlLoader(yaml.SafeLoader):
    """YAML 1.2 core-schema scalars for LRCLIB `lyricsfile`.

    LRCLIB emits YAML 1.1: bare lyric tokens such as `no`, `on`, `yes` or `off` load as
    booleans and `12:30` as a sexagesimal integer under the default loader. Boolean scalars
    construct back to their original text here, and timestamps stay strings.
    """


_LyricsYamlLoader.yaml_implicit_resolvers = {
    first: [
        (tag, regexp)
        for tag, regexp in resolvers
        if tag not in _DROPPED_YAML_TAGS
    ]
    for first, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
_LyricsYamlLoader.add_implicit_resolver(
    _BOOL_TAG, re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"), list("tTfF")
)
_LyricsYamlLoader.add_implicit_resolver(
    _INT_TAG, re.compile(r"^[-+]?[0-9]+$"), list("-+0123456789")
)
_LyricsYamlLoader.add_implicit_resolver(
    _FLOAT_TAG,
    re.compile(r"^[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)(?:[eE][-+]?[0-9]+)?$"),
    list("-+0123456789."),
)
_LyricsYamlLoader.add_constructor(
    _BOOL_TAG, lambda loader, node: loader.construct_scalar(node)
)


def _yaml_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return value if isinstance(value, str) else str(value)


def _ms_to_sec(value) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        milliseconds = float(value)
    elif isinstance(value, str):
        try:
            milliseconds = float(value.strip())
        except ValueError:
            return None
    else:
        return None
    if not math.isfinite(milliseconds):
        return None
    return milliseconds / 1000.0


def _parse_yaml_words(raw) -> list[LyricWord] | None:
    if not isinstance(raw, list) or not raw:
        return None
    words: list[LyricWord] = []
    for entry in raw:
        if not isinstance(entry, dict):
            return None
        start = _ms_to_sec(entry.get("start_ms"))
        if start is None:
            return None
        words.append(
            LyricWord(
                text=_yaml_text(entry.get("text")),
                start_sec=start,
                end_sec=_ms_to_sec(entry.get("end_ms")),
            )
        )
    return words


def parse_lyricsfile(text: str) -> list[LyricLine]:
    """Parse LRCLIB `lyricsfile` YAML into timed lines, with word tokens when present."""
    if not text:
        return []
    try:
        payload = yaml.load(text, Loader=_LyricsYamlLoader)
    except yaml.YAMLError:
        logger.warning("ignoring unreadable LRCLIB lyricsfile YAML", exc_info=True)
        return []
    if not isinstance(payload, dict) or not isinstance(payload.get("lines"), list):
        return []
    lines: list[LyricLine] = []
    for entry in payload["lines"]:
        if not isinstance(entry, dict):
            continue
        start = _ms_to_sec(entry.get("start_ms"))
        if start is None:
            continue
        words = _parse_yaml_words(entry.get("words"))
        line_text = _yaml_text(entry.get("text")).strip()
        if not line_text and words:
            line_text = "".join(word.text for word in words).strip()
        if not line_text:
            continue
        line = LyricLine(
            start_sec=start,
            end_sec=_ms_to_sec(entry.get("end_ms")),
            text=line_text,
        )
        line.words = _validated_words(words, line)
        lines.append(line)
    return sorted(lines, key=lambda line: line.start_sec)


def _ttml_word_events(elem) -> list:
    """Document-order ``("text", str)`` / ``("word", start, end, str)`` TTML events.

    A timed ``<span>`` without timed descendants is one token; containers (like
    ``<span ttm:role="x-bg">``) are descended into. Untimed spans stay plain text.
    """
    events: list = []

    def walk(parent) -> None:
        if parent.text:
            events.append(("text", parent.text))
        for child in parent:
            timed_start = None
            if _local_name(child.tag) == "span":
                timed_start = _time_to_sec_or_none(child.attrib.get("begin"))
            has_timed_child = any(
                _local_name(descendant.tag) == "span"
                and _time_to_sec_or_none(descendant.attrib.get("begin")) is not None
                for descendant in child.iter()
                if descendant is not child
            )
            if timed_start is not None and not has_timed_child:
                events.append(
                    (
                        "word",
                        timed_start,
                        _time_to_sec_or_none(child.attrib.get("end")),
                        "".join(child.itertext()),
                    )
                )
            elif len(child):
                walk(child)
            elif timed_start is None:
                events.append(("text", "".join(child.itertext())))
            if child.tail:
                events.append(("text", child.tail))

    walk(elem)
    return events


def _ttml_words(p_elem) -> list[LyricWord] | None:
    words: list[LyricWord] = []
    gap = ""
    for event in _ttml_word_events(p_elem):
        if event[0] == "text":
            gap += re.sub(r"\s+", " ", event[1])
            continue
        _, start, end, raw_text = event
        token_text = re.sub(r"\s+", " ", raw_text)
        if words:
            if gap:
                words[-1].text += gap
            if token_text[:1].isspace() and words[-1].text[-1:].isspace():
                token_text = token_text.lstrip()
        else:
            token_text = (gap + token_text).lstrip()
        gap = ""
        words.append(LyricWord(text=token_text, start_sec=start, end_sec=end))
    if not words:
        return None
    if gap:
        words[-1].text += gap
    words[-1].text = words[-1].text.rstrip()
    return words


def parse_ttml(ttml: str) -> list[LyricLine]:
    root = ET.fromstring(ttml)
    lines: list[LyricLine] = []
    for elem in root.iter():
        if _local_name(elem.tag) != "p":
            continue
        begin = elem.attrib.get("begin")
        if not begin:
            continue
        text = re.sub(r"\s+", " ", "".join(elem.itertext())).strip()
        if not text:
            continue
        end = elem.attrib.get("end")
        line = LyricLine(
            start_sec=_time_to_sec(begin),
            end_sec=_time_to_sec(end) if end else None,
            text=text,
        )
        line.words = _validated_words(_ttml_words(elem), line)
        lines.append(line)
    return sorted(lines, key=lambda line: line.start_sec)


def _json_or_none(response: httpx.Response):
    try:
        return response.json()
    except ValueError:
        return None


def _record_lyrics_flags(record: dict) -> tuple[bool, bool]:
    """(synced, plain) availability for a v1 record or a v2 search summary."""
    if "hasSyncedLyrics" in record or "hasPlainLyrics" in record:
        return bool(record.get("hasSyncedLyrics")), bool(record.get("hasPlainLyrics"))
    return bool(record.get("syncedLyrics")), bool(record.get("plainLyrics"))


def _record_rank(record, duration_sec: int, query_artist: list[str], query_title: list[str]):
    """Sort key for a plausible LRCLIB match; None when the record is a different song."""
    if not isinstance(record, dict) or record.get("instrumental"):
        return None
    synced, plain = _record_lyrics_flags(record)
    if not synced and not plain:
        return None
    try:
        delta = abs(float(record.get("duration")) - float(duration_sec))
    except (TypeError, ValueError):
        delta = None
    if delta is not None and delta > MAX_LRCLIB_DURATION_DELTA_SEC:
        return None
    match_score = 0.0
    if query_artist and record.get("artistName"):
        recall, f1 = token_scores(query_artist, tokenize(record.get("artistName")))
        if recall < MIN_TOKEN_RECALL:
            return None
        match_score += f1
    if query_title and record.get("trackName"):
        record_title = tokenize(record.get("trackName"))
        recall, f1 = token_scores(query_title, record_title)
        if recall < MIN_TOKEN_RECALL:
            return None
        if (set(record_title) - set(query_title)) & VERSION_TOKENS:
            return None
        match_score += f1
    return (
        0 if synced else 1,
        -round(match_score, 4),
        delta if delta is not None else 1e9,
    )


def ranked_lrclib_records(
    records: list[dict],
    duration_sec: int,
    *,
    artist: str | None = None,
    title: str | None = None,
) -> list[dict]:
    query_artist = tokenize(artist) if artist else []
    query_title = tokenize(title) if title else []
    ranked = []
    for record in records:
        key = _record_rank(record, duration_sec, query_artist, query_title)
        if key is not None:
            ranked.append((key, record))
    ranked.sort(key=lambda item: item[0])
    return [record for _, record in ranked]


def best_lrclib_record(
    records: list[dict],
    duration_sec: int,
    *,
    artist: str | None = None,
    title: str | None = None,
) -> dict | None:
    ranked = ranked_lrclib_records(records, duration_sec, artist=artist, title=title)
    return ranked[0] if ranked else None


def _album_candidates(
    records: list[dict], duration_sec: int, *, artist: str, title: str
) -> list[str]:
    albums: list[str] = []
    for record in ranked_lrclib_records(records, duration_sec, artist=artist, title=title):
        album = normalize_album(record.get("albumName"))
        if album and album not in albums:
            albums.append(album)
    return albums


def lyrics_level_of_record(record: dict, duration_sec: int) -> str:
    """Search-result pill level for a ranked LRCLIB record (v1 record or v2 summary)."""
    synced, plain = _record_lyrics_flags(record)
    if record.get("hasWordSync") and record_matches_duration(record.get("duration"), duration_sec):
        return LYRICS_LEVEL_WORD
    if synced:
        return LYRICS_LEVEL_LINE
    if plain:
        return LYRICS_LEVEL_PLAIN
    return LYRICS_LEVEL_NONE


@dataclass
class _LrclibOutcome:
    doc: LyricsDoc | None = None
    record: dict | None = None
    albums: list[str] = field(default_factory=list)
    strategy: str | None = None
    throttled: bool = False


def _doc_lines(doc: LyricsDoc) -> list[str]:
    if doc.lines:
        return [line.text for line in doc.lines]
    return [doc.plain_text] if doc.plain_text else []


def lyrics_docs_agree(
    first: LyricsDoc,
    second: LyricsDoc,
    *,
    min_shared: int = MIN_AGREEMENT_WORDS,
    min_recall: float = MIN_AGREEMENT_RECALL,
) -> bool:
    """True when two lyric documents are the same song by content-word overlap."""
    first_vocab, _ = lyric_reference(_doc_lines(first))
    second_vocab, _ = lyric_reference(_doc_lines(second))
    if not first_vocab or not second_vocab:
        return False
    shared = len(first_vocab & second_vocab)
    return shared >= min_shared and shared >= min_recall * min(len(first_vocab), len(second_vocab))


class LyricsService:
    def __init__(
        self,
        client: httpx.Client | None = None,
        *,
        timeout: float = 8.0,
        gate: LrclibGate | None = None,
        level_store=None,
    ) -> None:
        self._owns_client = client is None
        self._client = client or httpx.Client(
            timeout=timeout,
            headers=client_headers(),
            follow_redirects=True,
        )
        # The gate is shared with the search-result probes, so LRCLIB sees one budget.
        self.gate = gate or LrclibGate(self._client, timeout=timeout)
        self._level_store = level_store

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def lookup(self, artist: str, title: str, duration_sec: int) -> LyricsDoc | None:
        raw_artist = str(artist or "").strip()
        raw_title = str(title or "").strip()
        artist = normalize_artist(raw_artist)
        title = normalize_title(raw_title)
        if not artist or not title:
            logger.info("lyrics lookup skipped artist=%r title=%r (empty metadata)", raw_artist, raw_title)
            return None
        if (artist, title) != (raw_artist, raw_title):
            logger.info(
                "lyrics metadata normalized artist=%r->%r title=%r->%r",
                raw_artist,
                artist,
                raw_title,
                title,
            )

        # LRCLIB first: its record names the album that makes a Better Lyrics cache
        # key specific to one track, and its own hit can be returned when Better
        # Lyrics has nothing better.
        try:
            lrclib = self._fetch_lrclib(artist, title, duration_sec)
        except Exception:
            logger.warning("lyrics provider lrclib failed", exc_info=True)
            lrclib = _LrclibOutcome()
        if lrclib.throttled:
            raise LyricsThrottledError(self.gate.paused_for() or None)
        canonical_artist, canonical_title = _canonical_names(lrclib.record, artist, title)
        albums = list(lrclib.albums)
        if not albums:
            try:
                albums = self._itunes_album_candidates(canonical_artist, canonical_title)
            except Exception:
                logger.warning("lyrics album lookup via itunes failed", exc_info=True)
                albums = []

        better = self._better_lyrics_with_albums(
            canonical_artist, canonical_title, duration_sec, albums
        )
        if better is None:
            better = self._better_lyrics_without_album(artist, title, duration_sec, lrclib.doc)

        if better is not None and (not better.synced or better.timing in WORD_TIMINGS):
            logger.info(
                "lyrics lookup artist=%r title=%r -> source=%s synced=%s timing=%s",
                artist,
                title,
                better.source,
                better.synced,
                better.timing,
            )
            return better

        if lrclib.doc is not None and lrclib.doc.synced and (
            better is None or lrclib.doc.timing in WORD_TIMINGS
        ):
            logger.info(
                "lyrics lookup artist=%r title=%r -> source=%s synced=True strategy=%s timing=%s",
                artist,
                title,
                lrclib.doc.source,
                lrclib.strategy,
                lrclib.doc.timing,
            )
            return lrclib.doc
        # A line-timed Better Lyrics hit still wins over a line-timed LRCLIB record.
        if better is not None:
            logger.info(
                "lyrics lookup artist=%r title=%r -> source=%s synced=%s timing=%s",
                artist,
                title,
                better.source,
                better.synced,
                better.timing,
            )
            return better
        if lrclib.doc is not None:
            logger.info("lyrics lookup artist=%r title=%r -> source=%s synced=False", artist, title, lrclib.doc.source)
            return lrclib.doc
        logger.info("lyrics lookup artist=%r title=%r -> no lyrics found", artist, title)
        return None

    def _better_lyrics_with_albums(
        self, artist: str, title: str, duration_sec: int, albums: list[str]
    ) -> LyricsDoc | None:
        # The album is part of the cache key, so another track of the same artist with a
        # similar duration cannot be served for this title (a no-album EVIL lookup once
        # answered VOID's TTML).
        for album in albums[:MAX_BETTER_LYRICS_ALBUMS]:
            try:
                doc = self._fetch_better_lyrics(artist, title, duration_sec, album=album)
            except Exception:
                logger.warning("lyrics provider betterlyrics failed album=%r", album, exc_info=True)
                doc = None
            if doc is not None:
                logger.info(
                    "lyrics lookup artist=%r title=%r album=%r -> source=%s synced=True",
                    artist,
                    title,
                    album,
                    doc.source,
                )
                return doc
        return None

    def _better_lyrics_without_album(
        self, artist: str, title: str, duration_sec: int, lrclib_doc: LyricsDoc | None
    ) -> LyricsDoc | None:
        try:
            doc = self._fetch_better_lyrics(artist, title, duration_sec)
        except Exception:
            logger.warning("lyrics provider betterlyrics failed", exc_info=True)
            return None
        if doc is not None and lrclib_doc is not None and not lyrics_docs_agree(doc, lrclib_doc):
            logger.warning(
                "lyrics betterlyrics album-less hit disagrees with lrclib artist=%r title=%r",
                artist,
                title,
            )
            return None
        return doc

    def _fetch_better_lyrics(
        self, artist: str, title: str, duration_sec: int, *, album: str | None = None
    ) -> LyricsDoc | None:
        params = {"s": title, "a": artist}
        if album:
            params["al"] = album
        params["d"] = int(round(duration_sec))
        response = self._client.get(BETTER_LYRICS_URL, params=params)
        cache_status = response.headers.get("x-cache-status") or "-"
        if response.status_code != 200:
            if response.status_code in BETTER_LYRICS_CACHE_MISS_STATUSES:
                logger.info(
                    "lyrics betterlyrics cache-miss status=%s cache=%s album=%r artist=%r title=%r",
                    response.status_code,
                    cache_status,
                    album or "",
                    artist,
                    title,
                )
            else:
                logger.warning(
                    "lyrics betterlyrics unexpected status=%s cache=%s album=%r artist=%r title=%r",
                    response.status_code,
                    cache_status,
                    album or "",
                    artist,
                    title,
                )
            return None
        payload = _json_or_none(response)
        ttml = payload.get("ttml") if isinstance(payload, dict) else None
        if not ttml:
            logger.info(
                "lyrics betterlyrics miss status=200 cache=%s reason=no-ttml album=%r artist=%r title=%r",
                cache_status,
                album or "",
                artist,
                title,
            )
            return None
        try:
            lines = parse_ttml(ttml)
        except ET.ParseError:
            logger.warning(
                "lyrics betterlyrics invalid ttml artist=%r title=%r", artist, title
            )
            return None
        if not lines:
            logger.info(
                "lyrics betterlyrics miss status=200 cache=%s reason=empty-ttml album=%r artist=%r title=%r",
                cache_status,
                album or "",
                artist,
                title,
            )
            return None
        logger.info(
            "lyrics betterlyrics hit status=200 cache=%s lines=%d album=%r artist=%r title=%r",
            cache_status,
            len(lines),
            album or "",
            artist,
            title,
        )
        return LyricsDoc(
            source="betterlyrics", synced=True, lines=lines, timing=_doc_timing(lines) or "line"
        )

    def _level_record_hint(self, artist: str, title: str, duration_sec: int) -> int | None:
        """LRCLIB record id the search-result probe already matched for this row."""
        store = self._level_store
        if store is None:
            return None
        try:
            return store.record_id_for(artist, title, duration_sec)
        except Exception:
            logger.warning("lyrics level store lookup failed", exc_info=True)
            return None

    def _fetch_lrclib(self, artist: str, title: str, duration_sec: int) -> _LrclibOutcome:
        variants = [(artist, title)]
        if (title.lower(), artist.lower()) != (artist.lower(), title.lower()):
            variants.append((title, artist))

        outcome = _LrclibOutcome()
        plain: tuple[LyricsDoc, dict, str] | None = None
        attempts: list[str] = []
        deadline = time.monotonic() + LRCLIB_LOOKUP_DEADLINE_SEC

        def throttled() -> _LrclibOutcome:
            outcome.throttled = True
            attempts.append("throttled")
            logger.warning(
                "lyrics lrclib throttled artist=%r title=%r attempts=%s",
                artist,
                title,
                ",".join(attempts),
            )
            return outcome

        # The search-result probe already ranked a matching record for this row: fetching it
        # by id costs one request instead of the get + three search strategies per variant.
        hint_id = self._level_record_hint(artist, title, duration_sec)
        if hint_id is not None:
            response = self.gate.get(
                f"{LRCLIB_GET_URL}/{hint_id}", priority=True, deadline=deadline
            )
            if is_throttled(response):
                return throttled()
            if response.status_code == 200:
                record = _json_or_none(response)
                if isinstance(record, dict):
                    album = normalize_album(record.get("albumName"))
                    if album and album not in outcome.albums:
                        outcome.albums.insert(0, album)
                    doc = self._doc_from_lrclib(record, duration_sec=duration_sec)
                    if doc is not None:
                        outcome.doc, outcome.record, outcome.strategy = doc, record, "hint"
                        logger.info(
                            "lyrics lrclib hint hit record=%r - %r duration=%s timing=%s",
                            record.get("artistName"),
                            record.get("trackName"),
                            record.get("duration"),
                            doc.timing if doc.synced else "plain",
                        )
                        return outcome

        def word_record_doc(record) -> LyricsDoc | None:
            """Word-timed doc for a record only when it matches artist/title/duration closely."""
            if not isinstance(record, dict) or not record.get("hasWordSync"):
                return None
            if not record_matches_duration(record.get("duration"), duration_sec):
                return None
            doc = self._doc_from_lrclib(record, duration_sec=duration_sec)
            if doc is not None and doc.synced and doc.timing in WORD_TIMINGS:
                return doc
            return None

        def handle_search(
            records: list,
            q_artist: str,
            q_title: str,
            strategy: str,
            label: str,
            *,
            word_only: bool = False,
        ) -> LyricsDoc | None:
            nonlocal plain
            ranked = ranked_lrclib_records(records, duration_sec, artist=q_artist, title=q_title)
            attempts.append(f"{label}={len(records)}/{len(ranked)}")
            for album in _album_candidates(records, duration_sec, artist=q_artist, title=q_title):
                if album not in outcome.albums:
                    outcome.albums.append(album)
            if not ranked:
                return None
            for candidate in ranked:
                doc = word_record_doc(candidate)
                if doc is not None:
                    outcome.doc, outcome.record, outcome.strategy = doc, candidate, strategy
                    logger.info(
                        "lyrics lrclib word-sync hit strategy=%s record=%r - %r duration=%s timing=%s",
                        strategy,
                        candidate.get("artistName"),
                        candidate.get("trackName"),
                        candidate.get("duration"),
                        doc.timing,
                    )
                    return doc
            if word_only:
                return None
            record = ranked[0]
            doc = self._doc_from_lrclib(record, duration_sec=duration_sec)
            if doc is None:
                return None
            if doc.synced:
                outcome.doc = doc
                outcome.record = record
                outcome.strategy = strategy
                logger.info(
                    "lyrics lrclib hit strategy=%s record=%r - %r duration=%s timing=%s",
                    strategy,
                    record.get("artistName"),
                    record.get("trackName"),
                    record.get("duration"),
                    doc.timing,
                )
                return doc
            if plain is None:
                plain = (doc, record, strategy)
            return None

        for index, (v_artist, v_title) in enumerate(variants):
            tag = "swap-" if index else ""

            response = self.gate.get(
                LRCLIB_GET_URL,
                params={
                    "artist_name": v_artist,
                    "track_name": v_title,
                    "duration": int(round(duration_sec)),
                },
                priority=True,
                deadline=deadline,
            )
            if is_throttled(response):
                return throttled()
            attempts.append(f"{tag}get={response.status_code}")
            get_hit: tuple[LyricsDoc, dict, str] | None = None
            if response.status_code == 200:
                record = _json_or_none(response)
                if isinstance(record, dict):
                    album = normalize_album(record.get("albumName"))
                    if album and album not in outcome.albums:
                        outcome.albums.insert(0, album)
                    doc = self._doc_from_lrclib(record, duration_sec=duration_sec)
                    if doc is not None:
                        if doc.synced and doc.timing in WORD_TIMINGS:
                            outcome.doc, outcome.record, outcome.strategy = doc, record, f"{tag}get"
                            logger.info(
                                "lyrics lrclib word-sync hit strategy=%s record=%r - %r duration=%s timing=%s",
                                outcome.strategy,
                                record.get("artistName"),
                                record.get("trackName"),
                                record.get("duration"),
                                doc.timing,
                            )
                            return outcome
                        if doc.synced:
                            get_hit = (doc, record, f"{tag}get")
                        elif plain is None:
                            plain = (doc, record, f"{tag}get")

            # A line-timed /api/get hit gets one strict search probe for a word-timed alternate.
            searches = (
                ("search", {"artist_name": v_artist, "track_name": v_title}),
                ("q", {"q": f"{v_artist} {v_title}"}),
                ("track", {"track_name": v_title}),
            )
            for strategy, params in searches:
                if get_hit is not None and strategy != "search":
                    break
                response = self.gate.get(
                    LRCLIB_SEARCH_URL, params=params, priority=True, deadline=deadline
                )
                if is_throttled(response):
                    if get_hit is None and plain is None:
                        return throttled()
                    break  # keep the record already in hand instead of losing it to a pause
                label = f"{tag}{strategy}"
                if response.status_code != 200:
                    attempts.append(f"{label}={response.status_code}")
                    continue
                records = _json_or_none(response)
                if not isinstance(records, list):
                    attempts.append(f"{label}=bad-body")
                    continue
                doc = handle_search(
                    records,
                    v_artist,
                    v_title,
                    strategy,
                    label,
                    word_only=get_hit is not None,
                )
                if doc is not None:
                    return outcome
            if get_hit is not None:
                doc, record, strategy = get_hit
                outcome.doc, outcome.record, outcome.strategy = doc, record, strategy
                logger.info(
                    "lyrics lrclib hit strategy=%s record=%r - %r duration=%s timing=%s",
                    strategy,
                    record.get("artistName"),
                    record.get("trackName"),
                    record.get("duration"),
                    doc.timing,
                )
                return outcome
            if plain is not None:
                break

        if plain is not None:
            doc, record, strategy = plain
            outcome.doc, outcome.record, outcome.strategy = doc, record, strategy
            logger.info(
                "lyrics lrclib plain-only strategy=%s record=%r - %r attempts=%s",
                strategy,
                record.get("artistName"),
                record.get("trackName"),
                ",".join(attempts),
            )
        else:
            logger.info(
                "lyrics lrclib miss artist=%r title=%r attempts=%s",
                artist,
                title,
                ",".join(attempts),
            )
        return outcome

    def _itunes_album_candidates(self, artist: str, title: str) -> list[str]:
        response = self._client.get(
            ITUNES_SEARCH_URL,
            params={"term": f"{artist} {title}", "entity": "song", "limit": 5, "media": "music"},
        )
        if response.status_code != 200:
            logger.info(
                "lyrics itunes album lookup status=%s artist=%r title=%r",
                response.status_code,
                artist,
                title,
            )
            return []
        payload = _json_or_none(response)
        results = payload.get("results") if isinstance(payload, dict) else None
        if not isinstance(results, list):
            return []
        query_artist = tokenize(artist)
        query_title = tokenize(title)
        albums: list[str] = []
        for entry in results:
            if not isinstance(entry, dict):
                continue
            artist_recall, _ = token_scores(query_artist, tokenize(entry.get("artistName")))
            title_recall, _ = token_scores(query_title, tokenize(entry.get("trackName")))
            if query_artist and artist_recall < MIN_TOKEN_RECALL:
                continue
            if query_title and title_recall < MIN_TOKEN_RECALL:
                continue
            album = normalize_album(entry.get("collectionName"))
            if album and album not in albums:
                albums.append(album)
        logger.info(
            "lyrics itunes album candidates artist=%r title=%r albums=%r",
            artist,
            title,
            albums[:MAX_BETTER_LYRICS_ALBUMS],
        )
        return albums

    @staticmethod
    def _doc_from_lrclib(record: dict | None, *, duration_sec: float | None = None) -> LyricsDoc | None:
        if not isinstance(record, dict) or record.get("instrumental"):
            return None
        duration = record.get("duration")
        record_duration = float(duration) if isinstance(duration, (int, float)) else None
        allow_words = record_matches_duration(record_duration, duration_sec)

        lyricsfile = record.get("lyricsfile")
        if lyricsfile:
            lines = parse_lyricsfile(str(lyricsfile))
            if lines:
                if not allow_words:
                    lines = [line.model_copy(update={"words": None}) for line in lines]
                return LyricsDoc(
                    source="lrclib",
                    synced=True,
                    lines=lines,
                    duration_sec=record_duration,
                    timing=_doc_timing(lines) or "line",
                )

        synced_text = record.get("syncedLyrics")
        if synced_text:
            lines = parse_lrc(str(synced_text))
            if lines:
                return LyricsDoc(
                    source="lrclib",
                    synced=True,
                    lines=lines,
                    duration_sec=record_duration,
                    timing="line",
                )

        plain_text = record.get("plainLyrics")
        if plain_text and str(plain_text).strip():
            return LyricsDoc(
                source="lrclib",
                synced=False,
                plain_text=str(plain_text).strip(),
                duration_sec=record_duration,
            )
        return None


def record_matches_duration(record_duration, query_duration_sec) -> bool:
    """True when a record is the same edit as the video (word timing depends on it)."""
    if record_duration is None or query_duration_sec is None:
        return False
    try:
        delta = abs(float(record_duration) - float(query_duration_sec))
    except (TypeError, ValueError):
        return False
    return delta <= WORD_SYNC_MAX_DURATION_DELTA_SEC


def _canonical_names(record: dict | None, artist: str, title: str) -> tuple[str, str]:
    """Names to retry Better Lyrics with: the matched record's canonical metadata."""
    if not isinstance(record, dict):
        return artist, title
    record_artist = str(record.get("artistName") or "").strip()
    if " / " in record_artist:
        record_artist = record_artist.split(" / ", 1)[0].strip()
    record_title = str(record.get("trackName") or "").strip()
    return normalize_artist(record_artist) or artist, normalize_title(record_title) or title
