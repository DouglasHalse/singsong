from __future__ import annotations

import math
import re

from .models import SearchResult, SongInput

INSTRUMENTAL_QUERIES = (
    "{artist} {title} instrumental",
    "{artist} {title} karaoke",
    "{title} instrumental",
    "{title} backing track",
)

# Strongest single hint wins; these are deliberately conservative to keep
# covers, tutorials, and unrelated "instrumental" tracks out of the queue.
HINT_WEIGHTS = (
    ("instrumental", 35),
    ("karaoke", 32),
    ("backing track", 32),
    ("no vocals", 26),
    ("no vocal", 24),
    ("without vocals", 26),
    ("off vocal", 25),
    ("off-vocal", 25),
    ("minus one", 22),
    ("伴奏", 25),
    ("オフボーカル", 25),
)

REJECT_TERMS = (
    "cover",
    "reaction",
    "tutorial",
    "lesson",
    "how to play",
    "piano version",
    "guitar version",
    "bass version",
    "drum version",
    "remix",
    "mashup",
    "slowed",
    "nightcore",
    "8d audio",
    "1 hour",
    "loop",
    "bass backing",
    "bass only",
    "guitar backing",
    "guitar only",
    "drum backing",
    "drum only",
    "lead guitar",
    "partial stem",
)

MIN_TITLE_OVERLAP = 0.5
POPULARITY_WEIGHT = 30.0

_WORD_RE = re.compile(r"[a-z0-9]+")


def _popularity_score(view_count: int) -> float:
    if view_count <= 0:
        return 0.0
    return POPULARITY_WEIGHT * min(1.0, math.log10(1 + view_count) / 6.0)


def _norm(text: str) -> str:
    return " ".join(str(text).lower().split())


def build_queries(artist: str, title: str) -> list[str]:
    artist = artist.strip()
    title = title.strip()
    out: list[str] = []
    seen: set[str] = set()
    for template in INSTRUMENTAL_QUERIES:
        if "{artist}" in template and not artist:
            continue
        query = " ".join(template.format(artist=artist, title=title).split())
        key = query.lower()
        if query and key not in seen:
            seen.add(key)
            out.append(query)
    return out


def _title_words(title: str) -> set[str]:
    words = {w for w in _WORD_RE.findall(title.lower()) if len(w) >= 3}
    return words or set(_WORD_RE.findall(title.lower()))


def _title_overlap(title: str, candidate_title: str) -> float:
    words = _title_words(title)
    if not words:
        return 0.0
    lowered = candidate_title.lower()
    return sum(1 for word in words if word in lowered) / len(words)


def score_candidate(candidate: SearchResult, original: SongInput) -> float | None:
    if candidate.video_id == original.video_id:
        return None
    if candidate.duration_sec <= 0 or original.duration_sec <= 0:
        return None

    title = _norm(candidate.title)
    if any(term in title for term in REJECT_TERMS):
        return None

    hint = max((weight for term, weight in HINT_WEIGHTS if term in title), default=0)
    if hint == 0:
        return None

    delta = abs(candidate.duration_sec - original.duration_sec)
    if delta > 25 and delta > 0.20 * original.duration_sec:
        return None

    overlap = _title_overlap(original.title, candidate.title)
    if overlap < MIN_TITLE_OVERLAP:
        return None

    duration_score = max(0.0, 35.0 - 1.5 * delta)
    overlap_score = 25.0 * overlap
    return hint + duration_score + overlap_score + _popularity_score(candidate.view_count)


def rank_instrumentals(original: SongInput, candidates: list[SearchResult]) -> list[SearchResult]:
    scored: list[tuple[float, int, int, SearchResult]] = []
    for index, candidate in enumerate(candidates):
        score = score_candidate(candidate, original)
        if score is None:
            continue
        delta = abs(candidate.duration_sec - original.duration_sec)
        scored.append((-score, delta, index, candidate))
    scored.sort(key=lambda row: row[:3])
    return [row[3] for row in scored]
