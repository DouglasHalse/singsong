from __future__ import annotations

import re
import unicodedata

# Channel names carry decorations that are not part of the artist's name
# ("Iggy Pop Official", "Mori Calliope Ch. hololive", "Queen - Topic", "AdeleVEVO").
_ARTIST_DECORATIONS = (
    re.compile(r"\s*[-–—]\s*topic\s*$", re.I),
    re.compile(r"vevo\s*$", re.I),
    re.compile(
        r"(?:\s*[-–—]\s*|\s+)official(?:\s+(?:artist\s+)?(?:channel|music))?\s*$",
        re.I,
    ),
    re.compile(r"\s+ch(?:annel)?(?:\.\s*|\s+).*$", re.I),
    re.compile(r"\s+hololive(?:\s+(?:english|en|id|jp|dev_is))?\s*$", re.I),
)

_BRACKETED_NOISE = re.compile(
    r"[\(\[【（][^\)\]】）]*(?:official|video|audio|lyrics?|visuali[sz]er|hd|4k|remaster|m/?v|color\s+coded|subtitle)[^\)\]】）]*[\)\]】）]",
    re.I,
)
_TITLE_NOISE = re.compile(
    r"\s+(?:official\s+)?(?:music\s+)?(?:video|lyric\s+video|lyrics|audio|visuali[sz]er|hd|4k|remaster(?:ed)?)\b.*$",
    re.I,
)
_ALBUM_BRACKETS = re.compile(r"[\(\[【（][^\)\]】）]*[\)\]】）]")
_ALBUM_SUFFIX = re.compile(r"\s*[-–—]\s*(?:advance|promo|explicit|clean)\s*$", re.I)


def normalize_artist(value: str) -> str:
    name = re.sub(r"\s+", " ", str(value or "")).strip()
    while True:
        previous = name
        for pattern in _ARTIST_DECORATIONS:
            name = pattern.sub("", name)
        name = re.sub(r"\s*[-–—]\s*$", "", name).strip()
        if name == previous:
            return name


def normalize_title(value: str) -> str:
    title = re.sub(r"\s+", " ", str(value or "")).strip()
    title = _BRACKETED_NOISE.sub(" ", title)
    title = _TITLE_NOISE.sub(" ", title)
    title = re.sub(r"\s+", " ", title).strip()
    title = title.strip('"“”')
    title = re.sub(r"\s*[-–—]\s*$", "", title).strip()
    return title


def _token_similarity(side: list[str], channel: list[str]) -> float:
    if not side or not channel:
        return 0.0
    if "".join(side) == "".join(channel):
        return 1.0
    channel_set = set(channel)
    matched = sum(1 for token in side if token in channel_set)
    if not matched:
        return 0.0
    recall = matched / len(side)
    precision = matched / len(channel_set)
    return 2 * recall * precision / (recall + precision)


def parse_video_song(video_title: str, channel: str) -> tuple[str, str]:
    """Artist and title of a YouTube video, read from its title and channel.

    Mirrors parseSongMetadata() in shared.js; the difference is that only noise brackets
    ("(Official Video)") are removed. A version bracket such as "(Live)" stays in the title
    so callers can tell the upload is another edit of the song.
    """
    channel_artist = normalize_artist(channel)
    title = normalize_title(video_title)
    match = re.match(r"^(.+?)\s+[-–—]\s+(.+)$", title)
    if match:
        left = match.group(1).strip()
        right = match.group(2).strip().strip('"“”')
        channel_tokens = tokenize(channel_artist)
        left_score = _token_similarity(tokenize(left), channel_tokens)
        right_score = _token_similarity(tokenize(right), channel_tokens)
        if right_score >= 0.5 and right_score > left_score:
            return channel_artist or right, left
        return normalize_artist(left), right or match.group(2).strip()
    return channel_artist, title.strip('"“”') or str(video_title or "").strip()


def normalize_album(value) -> str:
    if not isinstance(value, str):
        return ""
    album = _ALBUM_BRACKETS.sub(" ", value)
    album = re.sub(r"\s+", " ", album).strip()
    album = _ALBUM_SUFFIX.sub("", album).strip()
    if album.lower() in {"", "na", "n/a", "none", "unknown"}:
        return ""
    return album


def tokenize(value: str) -> list[str]:
    normalized = unicodedata.normalize("NFKD", str(value or ""))
    stripped = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    tokens = re.findall(r"[a-z0-9]+", stripped.lower())
    return [token for token in tokens if len(token) >= 2 or token.isdigit()]


def token_scores(query: list[str], candidate: list[str]) -> tuple[float, float]:
    """Return (recall, f1) of query tokens found in the candidate token list."""
    if not query or not candidate:
        return 0.0, 0.0
    if "".join(query) == "".join(candidate):
        return 1.0, 1.0
    overlap = len(set(query) & set(candidate))
    if not overlap:
        return 0.0, 0.0
    recall = overlap / len(set(query))
    precision = overlap / len(set(candidate))
    return recall, 2 * recall * precision / (recall + precision)
