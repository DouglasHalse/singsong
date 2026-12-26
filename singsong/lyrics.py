from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET

import httpx

from .metadata import normalize_album, normalize_artist, normalize_title, token_scores, tokenize
from .models import LyricLine, LyricsDoc

logger = logging.getLogger(__name__)

BETTER_LYRICS_URL = "https://api.betterlyrics.org/getLyrics"
LRCLIB_GET_URL = "https://lrclib.net/api/get"
LRCLIB_SEARCH_URL = "https://lrclib.net/api/search"
ITUNES_SEARCH_URL = "https://itunes.apple.com/search"
USER_AGENT = "singsong/0.1 (private karaoke party app)"

# Better Lyrics is cache-only without an API key: uncached queries answer 401/422/429,
# a missed cache key can answer 404. All of them mean "no cached lyrics", not an outage.
BETTER_LYRICS_CACHE_MISS_STATUSES = frozenset({401, 403, 404, 422, 429})
MAX_BETTER_LYRICS_ALBUMS = 4
MAX_LRCLIB_DURATION_DELTA_SEC = 20.0
MIN_TOKEN_RECALL = 0.5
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


def parse_ttml(ttml: str) -> list[LyricLine]:
    root = ET.fromstring(ttml)
    lines: list[LyricLine] = []
    for elem in root.iter():
        if elem.tag.rsplit("}", 1)[-1] != "p":
            continue
        begin = elem.attrib.get("begin")
        if not begin:
            continue
        text = re.sub(r"\s+", " ", "".join(elem.itertext())).strip()
        if not text:
            continue
        end = elem.attrib.get("end")
        lines.append(
            LyricLine(
                start_sec=_time_to_sec(begin),
                end_sec=_time_to_sec(end) if end else None,
                text=text,
            )
        )
    return sorted(lines, key=lambda line: line.start_sec)


def _json_or_none(response: httpx.Response):
    try:
        return response.json()
    except ValueError:
        return None


def _record_rank(record, duration_sec: int, query_artist: list[str], query_title: list[str]):
    """Sort key for a plausible LRCLIB match; None when the record is a different song."""
    if not isinstance(record, dict) or record.get("instrumental"):
        return None
    synced = bool(record.get("syncedLyrics"))
    if not synced and not record.get("plainLyrics"):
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


@dataclass
class _LrclibOutcome:
    doc: LyricsDoc | None = None
    record: dict | None = None
    albums: list[str] = field(default_factory=list)
    strategy: str | None = None


class LyricsService:
    def __init__(self, client: httpx.Client | None = None, *, timeout: float = 8.0) -> None:
        self._owns_client = client is None
        self._client = client or httpx.Client(
            timeout=timeout,
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
        )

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

        doc = None
        try:
            doc = self._fetch_better_lyrics(artist, title, duration_sec)
        except Exception:
            logger.warning("lyrics provider betterlyrics failed", exc_info=True)
        if doc is not None:
            logger.info("lyrics lookup artist=%r title=%r -> source=%s synced=%s", artist, title, doc.source, doc.synced)
            return doc

        try:
            lrclib = self._fetch_lrclib(artist, title, duration_sec)
        except Exception:
            logger.warning("lyrics provider lrclib failed", exc_info=True)
            lrclib = _LrclibOutcome()
        if lrclib.doc is not None and lrclib.doc.synced:
            logger.info(
                "lyrics lookup artist=%r title=%r -> source=%s synced=True strategy=%s",
                artist,
                title,
                lrclib.doc.source,
                lrclib.strategy,
            )
            return lrclib.doc

        canonical_artist, canonical_title = _canonical_names(lrclib.record, artist, title)
        albums = list(lrclib.albums)
        if not albums:
            try:
                albums = self._itunes_album_candidates(canonical_artist, canonical_title)
            except Exception:
                logger.warning("lyrics album lookup via itunes failed", exc_info=True)
                albums = []
        for album in albums[:MAX_BETTER_LYRICS_ALBUMS]:
            try:
                doc = self._fetch_better_lyrics(
                    canonical_artist, canonical_title, duration_sec, album=album
                )
            except Exception:
                logger.warning("lyrics provider betterlyrics failed album=%r", album, exc_info=True)
                doc = None
            if doc is not None:
                logger.info(
                    "lyrics lookup artist=%r title=%r album=%r -> source=%s synced=True",
                    canonical_artist,
                    canonical_title,
                    album,
                    doc.source,
                )
                return doc
        if lrclib.doc is not None:
            logger.info("lyrics lookup artist=%r title=%r -> source=%s synced=False", artist, title, lrclib.doc.source)
            return lrclib.doc
        logger.info("lyrics lookup artist=%r title=%r -> no lyrics found", artist, title)
        return None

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
        return LyricsDoc(source="betterlyrics", synced=True, lines=lines)

    def _fetch_lrclib(self, artist: str, title: str, duration_sec: int) -> _LrclibOutcome:
        variants = [(artist, title)]
        if (title.lower(), artist.lower()) != (artist.lower(), title.lower()):
            variants.append((title, artist))

        outcome = _LrclibOutcome()
        plain: tuple[LyricsDoc, dict, str] | None = None
        attempts: list[str] = []

        def handle_search(
            records: list, q_artist: str, q_title: str, strategy: str, label: str
        ) -> LyricsDoc | None:
            nonlocal plain
            ranked = ranked_lrclib_records(records, duration_sec, artist=q_artist, title=q_title)
            attempts.append(f"{label}={len(records)}/{len(ranked)}")
            for album in _album_candidates(records, duration_sec, artist=q_artist, title=q_title):
                if album not in outcome.albums:
                    outcome.albums.append(album)
            if not ranked:
                return None
            record = ranked[0]
            doc = self._doc_from_lrclib(record)
            if doc is None:
                return None
            if doc.synced:
                outcome.doc = doc
                outcome.record = record
                outcome.strategy = strategy
                logger.info(
                    "lyrics lrclib hit strategy=%s record=%r - %r duration=%s",
                    strategy,
                    record.get("artistName"),
                    record.get("trackName"),
                    record.get("duration"),
                )
                return doc
            if plain is None:
                plain = (doc, record, strategy)
            return None

        for index, (v_artist, v_title) in enumerate(variants):
            tag = "swap-" if index else ""

            response = self._client.get(
                LRCLIB_GET_URL,
                params={
                    "artist_name": v_artist,
                    "track_name": v_title,
                    "duration": int(round(duration_sec)),
                },
            )
            attempts.append(f"{tag}get={response.status_code}")
            if response.status_code == 200:
                record = _json_or_none(response)
                if isinstance(record, dict):
                    album = normalize_album(record.get("albumName"))
                    if album and album not in outcome.albums:
                        outcome.albums.insert(0, album)
                    doc = self._doc_from_lrclib(record)
                    if doc is not None:
                        if doc.synced:
                            outcome.doc, outcome.record, outcome.strategy = doc, record, f"{tag}get"
                            logger.info(
                                "lyrics lrclib hit strategy=%s record=%r - %r duration=%s",
                                outcome.strategy,
                                record.get("artistName"),
                                record.get("trackName"),
                                record.get("duration"),
                            )
                            return outcome
                        if plain is None:
                            plain = (doc, record, f"{tag}get")

            searches = (
                ("search", {"artist_name": v_artist, "track_name": v_title}),
                ("q", {"q": f"{v_artist} {v_title}"}),
                ("track", {"track_name": v_title}),
            )
            for strategy, params in searches:
                response = self._client.get(LRCLIB_SEARCH_URL, params=params)
                label = f"{tag}{strategy}"
                if response.status_code != 200:
                    attempts.append(f"{label}={response.status_code}")
                    continue
                records = _json_or_none(response)
                if not isinstance(records, list):
                    attempts.append(f"{label}=bad-body")
                    continue
                doc = handle_search(records, v_artist, v_title, strategy, label)
                if doc is not None:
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
    def _doc_from_lrclib(record: dict | None) -> LyricsDoc | None:
        if not isinstance(record, dict) or record.get("instrumental"):
            return None
        duration = record.get("duration")
        duration_sec = float(duration) if isinstance(duration, (int, float)) else None

        synced_text = record.get("syncedLyrics")
        if synced_text:
            lines = parse_lrc(str(synced_text))
            if lines:
                return LyricsDoc(
                    source="lrclib",
                    synced=True,
                    lines=lines,
                    duration_sec=duration_sec,
                )

        plain_text = record.get("plainLyrics")
        if plain_text and str(plain_text).strip():
            return LyricsDoc(
                source="lrclib",
                synced=False,
                plain_text=str(plain_text).strip(),
                duration_sec=duration_sec,
            )
        return None


def _canonical_names(record: dict | None, artist: str, title: str) -> tuple[str, str]:
    """Names to retry Better Lyrics with: the matched record's canonical metadata."""
    if not isinstance(record, dict):
        return artist, title
    record_artist = str(record.get("artistName") or "").strip()
    if " / " in record_artist:
        record_artist = record_artist.split(" / ", 1)[0].strip()
    record_title = str(record.get("trackName") or "").strip()
    return normalize_artist(record_artist) or artist, normalize_title(record_title) or title
