"""Approximate line timings for plain lyrics, inferred from a Whisper word transcript.

Songs whose lyric providers only carry plain text have no timings to scroll by. The
song's own audio does: a word-timed Whisper transcript, matched token-for-token against
the lyric lines, anchors the timeline — matched tokens pin their line's place and
unmatched lines fall between the surrounding anchors by token position. The result is a
line-timed document (accurate to a second or two, never word-synced) labelled
`source="neural-sync"` so quality maps it to `Tier.NEURAL_SYNCED`.
"""

from __future__ import annotations

import logging
import math
import re
from bisect import bisect_right
from difflib import SequenceMatcher
from typing import Sequence

from .models import LyricLine, LyricsDoc
from .quality import MIN_SYNCED_LINES, NEURAL_SYNC_SOURCE
from .vocal_detect import normalize_tokens

logger = logging.getLogger(__name__)

# Unrelated lyrics still share scattered common words with a transcript, so the gates
# mirror lyric_timing.estimate_offset(): enough anchored lines, spread over the doc,
# plus enough consecutive-token matches (random word overlap matches single tokens).
MIN_ANCHOR_LINES = 8
MIN_ANCHOR_SHARE = 0.4
MIN_ANCHOR_SPAN_SHARE = 0.4
MIN_MATCHED_BIGRAMS = 12
# Adjacent lines never share a start; the player would only ever light the last one.
MIN_LINE_GAP_SEC = 0.2

_SECTION_WORDS = frozenset(
    {
        "chorus", "verse", "bridge", "intro", "outro", "prechorus", "postchorus", "hook",
        "refrain", "instrumental", "solo", "interlude", "break", "reprise", "pre", "post",
    }
)
_COUNT_RE = re.compile(r"^x?\d+$")


def _is_section_marker(tokens: Sequence[str]) -> bool:
    words = [token for token in tokens if not _COUNT_RE.match(token)]
    return bool(words) and len(words) <= 3 and all(word in _SECTION_WORDS for word in words)


def plain_lyric_lines(plain_text: str) -> list[str]:
    """Singable lines of a plain lyrics doc: non-empty, without section markers."""
    lines: list[str] = []
    for raw in (plain_text or "").splitlines():
        text = " ".join(raw.split())
        if not text:
            continue
        tokens = normalize_tokens(text)
        if not tokens or _is_section_marker(tokens):
            continue
        lines.append(text)
    return lines


def _transcript_tokens(words: Sequence[Sequence[object]]) -> tuple[list[str], list[float]]:
    tokens: list[str] = []
    times: list[float] = []
    for entry in words:
        try:
            text, start = entry[0], float(entry[1])
        except (TypeError, ValueError, IndexError):
            continue
        if not math.isfinite(start) or start < 0:
            continue
        for token in normalize_tokens(str(text)):
            tokens.append(token)
            times.append(start)
    return tokens, times


def _monotone_anchors(pairs: Sequence[tuple[int, float]]) -> list[tuple[int, float]]:
    """Longest chain of (lyric token index, start_sec) pairs with non-decreasing time.

    A repeated chorus or a stray common word can match the wrong transcript position;
    those anchors break the order of the transcript and are dropped.
    """
    if not pairs:
        return []
    tails: list[float] = []
    tail_pos: list[int] = []
    prev = [-1] * len(pairs)
    for index, (_, time_sec) in enumerate(pairs):
        pos = bisect_right(tails, time_sec)
        if pos > 0:
            prev[index] = tail_pos[pos - 1]
        if pos == len(tails):
            tails.append(time_sec)
            tail_pos.append(index)
        else:
            tails[pos] = time_sec
            tail_pos[pos] = index
    end = tail_pos[-1]
    chain: list[tuple[int, float]] = []
    while end >= 0:
        chain.append(pairs[end])
        end = prev[end]
    chain.reverse()
    return chain


def _segment_slope(k0: int, t0: float, k1: int, t1: float) -> float | None:
    if k1 <= k0:
        return None
    slope = (t1 - t0) / (k1 - k0)
    return slope if slope > 0 else None


class _Timeline:
    """Piecewise-linear token-index -> time curve through the anchors."""

    def __init__(self, indices: Sequence[int], times: Sequence[float], total_tokens: int, duration: float):
        self.indices = list(indices)
        self.times = list(times)
        self.duration = duration
        average = duration / max(1, total_tokens)
        self.global_slope = (
            _segment_slope(self.indices[0], self.times[0], self.indices[-1], self.times[-1]) or average
        )
        self.first_slope = self.global_slope
        for j in range(1, len(self.indices)):
            slope = _segment_slope(self.indices[0], self.times[0], self.indices[j], self.times[j])
            if slope:
                self.first_slope = slope
                break
        self.last_slope = self.global_slope
        for i in range(len(self.indices) - 2, -1, -1):
            slope = _segment_slope(self.indices[i], self.times[i], self.indices[-1], self.times[-1])
            if slope:
                self.last_slope = slope
                break

    def at(self, token_index: int) -> float:
        indices, times = self.indices, self.times
        if token_index <= indices[0]:
            return max(0.0, times[0] - (indices[0] - token_index) * self.first_slope)
        if token_index >= indices[-1]:
            return min(self.duration, times[-1] + (token_index - indices[-1]) * self.last_slope)
        pos = bisect_right(indices, token_index) - 1
        k0, k1 = indices[pos], indices[pos + 1]
        t0, t1 = times[pos], times[pos + 1]
        if k1 == k0:
            return t0
        return t0 + (t1 - t0) * (token_index - k0) / (k1 - k0)


def infer_line_timings(
    plain_text: str,
    transcript_words: Sequence[Sequence[object]],
    duration_sec: float,
) -> LyricsDoc | None:
    """Line-timed doc for `plain_text` from `(token, start_sec)` transcript words, or None."""
    duration = float(duration_sec or 0.0)
    if duration <= 0:
        return None
    lines = plain_lyric_lines(plain_text)
    if len(lines) < MIN_SYNCED_LINES:
        return None
    lyric_tokens: list[str] = []
    token_line: list[int] = []
    line_first: list[int] = []
    for line_index, line in enumerate(lines):
        tokens = normalize_tokens(line)
        line_first.append(len(lyric_tokens))
        lyric_tokens.extend(tokens)
        token_line.extend([line_index] * len(tokens))
    transcript_tokens, transcript_times = _transcript_tokens(transcript_words)
    if not lyric_tokens or not transcript_tokens:
        return None

    matcher = SequenceMatcher(None, lyric_tokens, transcript_tokens, autojunk=False)
    pairs: list[tuple[int, float]] = []
    bigrams = 0
    for lyric_start, transcript_start, size in matcher.get_matching_blocks():
        bigrams += max(0, size - 1)
        for offset in range(size):
            time_sec = transcript_times[transcript_start + offset]
            if time_sec <= duration + 2.0:
                pairs.append((lyric_start + offset, time_sec))
    anchors = _monotone_anchors(pairs)
    anchor_lines = {token_line[index] for index, _ in anchors}
    span = (max(anchor_lines) - min(anchor_lines)) if anchor_lines else 0
    if (
        len(anchor_lines) < MIN_ANCHOR_LINES
        or len(anchor_lines) < MIN_ANCHOR_SHARE * len(lines)
        or span < MIN_ANCHOR_SPAN_SHARE * (len(lines) - 1)
        or bigrams < MIN_MATCHED_BIGRAMS
    ):
        logger.info(
            "neural sync rejected: %d/%d lines anchored, span %d, %d token matches, %d bigrams",
            len(anchor_lines),
            len(lines),
            span,
            len(anchors),
            bigrams,
        )
        return None

    anchor_indices = [index for index, _ in anchors]
    anchor_times = [time_sec for _, time_sec in anchors]
    timeline = _Timeline(anchor_indices, anchor_times, len(lyric_tokens), duration)
    starts: list[float] = []
    for first in line_first:
        start = max(0.0, min(timeline.at(first), duration))
        if starts and start < starts[-1] + MIN_LINE_GAP_SEC:
            start = min(duration, starts[-1] + MIN_LINE_GAP_SEC)
        starts.append(start)

    logger.info(
        "neural sync: %d/%d lines anchored from %d token matches",
        len(anchor_lines),
        len(lines),
        len(anchors),
    )
    return LyricsDoc(
        source=NEURAL_SYNC_SOURCE,
        synced=True,
        lines=[LyricLine(start_sec=round(start, 2), text=text) for start, text in zip(starts, lines)],
        duration_sec=duration,
        timing="line",
    )
