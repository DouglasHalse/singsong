"""Re-time synced lyrics against the audio of the video that is actually played.

Lyrics providers timestamp their lines against one edit of a song, usually the album track.
A queued YouTube video can be a different edit — most often a music video with a long intro —
and LRCLIB carries records that pair one edit's timestamps with another edit's duration
("Espresso", record 9640463: declared 200.533 s, album-timed lines starting at 8.97 s, while
the official video sings its first line at about 22 s). The player would then show every line
seconds early for the whole song.

`estimate_offset()` matches the lyric lines against a word-timed transcript of the video audio
and returns a global shift only when the line anchors agree on one; `shift_lyrics()` moves a
line- or word-timed document by that shift.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Sequence

from .models import LyricLine, LyricsDoc
from .quality import MIN_SYNCED_LINES
from .vocal_detect import normalize_tokens

# Repeated choruses can match the wrong occurrence, so the winning cluster needs enough line
# anchors and they must be spread over the song, not gathered in one repeated section.
MIN_TIMING_LINES = 8
MIN_TIMING_SHARE = 0.5
TIMING_TOLERANCE_SEC = 1.5
MIN_TIMING_SPAN_SHARE = 0.4
# Smaller offsets are ordinary provider and transcript timestamp jitter, not another edit.
MIN_SHIFT_SEC = 1.5
MAX_SHIFT_SEC = 60.0
# Inliers must sit tightly around their median, and the first and second half of the song
# must agree on the same shift: a noisy transcript or a mid-song cut can gather enough
# lines otherwise, and shifting a doc by a few seconds when it was fine is worse than none.
MAX_CLUSTER_MAD_SEC = 0.6
MAX_HALF_SHIFT_SEC = 1.0
# A provider doc at the track's own duration is the canonical edit when the song track is
# official or the record carries word timing (aligned by its contributor to that audio).
TRUSTED_TIMING_DELTA_SEC = 3.0


@dataclass(frozen=True)
class TimingEstimate:
    shift_sec: float
    lines: int  # line anchors in the winning cluster
    matched_lines: int  # lines that matched a transcript token at all


def _line_tokens(line: LyricLine) -> tuple[list[str], list[float | None]]:
    """Tokens of one lyric line with each token's own timestamp (None when it has none)."""
    if line.words:
        tokens: list[str] = []
        times: list[float | None] = []
        for word in line.words:
            word_tokens = normalize_tokens(word.text)
            tokens.extend(word_tokens)
            times.extend([word.start_sec] * len(word_tokens))
        if tokens:
            return tokens, times
    tokens = normalize_tokens(line.text)
    if not tokens:
        return [], []
    # A line-timed line only knows when its first token is sung; later tokens have no anchor.
    return tokens, [line.start_sec] + [None] * (len(tokens) - 1)


def _winning_cluster(offsets: Sequence[tuple[int, float]]) -> tuple[float, list[tuple[int, float]]]:
    """Largest group of per-line offsets within `TIMING_TOLERANCE_SEC`; centre is their median."""
    ranked = sorted(offsets, key=lambda item: item[1])
    best_center = ranked[0][1]
    best_key = (-1, 0.0)
    for _, candidate in ranked:
        members = [value for _, value in ranked if abs(value - candidate) <= TIMING_TOLERANCE_SEC]
        key = (len(members), -abs(statistics.median(members)))
        if key > best_key:
            best_key = key
            best_center = candidate
    inliers = [item for item in ranked if abs(item[1] - best_center) <= TIMING_TOLERANCE_SEC]
    return statistics.median(value for _, value in inliers), inliers


def timing_check_skip_reason(
    doc: LyricsDoc | None, *, kind: str, duration_sec: int
) -> str | None:
    """Why `doc` needs no audio timing check, or None when the check should run.

    The check exists because a queued video can be another edit than the one the provider
    timed against. A doc whose declared length is the queued track's own length is trusted
    when the track is an official YouTube Music song row (the catalogue edit) or the record
    carries word timing (its contributor aligned it to audio of that length). Line-level
    docs for video playback are always checked: an LRCLIB record can declare a video's
    duration while its lines were written against the album edit.
    """
    if doc is None or not doc.synced or doc.duration_sec is None:
        return None
    if abs(float(doc.duration_sec) - float(duration_sec)) > TRUSTED_TIMING_DELTA_SEC:
        return None
    if kind == "song":
        return "official song track"
    if doc.timing in {"word", "syllable"}:
        return "word-synced record at this duration"
    return None


def estimate_offset(
    lines: Sequence[LyricLine],
    transcript_words: Sequence[tuple[str, float]],
) -> TimingEstimate | None:
    """Global offset to apply to `lines` so they line up with the audio, or None.

    `transcript_words` are ``(token, start_sec)`` pairs from the video's own audio. Returns
    an estimate only when the matched lines agree on one shift that is large enough to matter.
    """
    lyric_tokens: list[str] = []
    token_line: list[int] = []
    token_time: list[float | None] = []
    for index, line in enumerate(lines):
        tokens, times = _line_tokens(line)
        lyric_tokens.extend(tokens)
        token_line.extend([index] * len(tokens))
        token_time.extend(times)
    transcript_tokens: list[str] = []
    transcript_starts: list[float] = []
    for text, start in transcript_words:
        for token in normalize_tokens(text):
            transcript_tokens.append(token)
            transcript_starts.append(float(start))
    if not lyric_tokens or not transcript_tokens:
        return None

    matcher = SequenceMatcher(None, lyric_tokens, transcript_tokens, autojunk=False)
    per_line: dict[int, list[float]] = {}
    for lyric_start, transcript_start, size in matcher.get_matching_blocks():
        for offset in range(size):
            reference = token_time[lyric_start + offset]
            if reference is None:
                continue
            per_line.setdefault(token_line[lyric_start + offset], []).append(
                transcript_starts[transcript_start + offset] - reference
            )
    if len(per_line) < MIN_TIMING_LINES:
        return None

    offsets = [(index, statistics.median(values)) for index, values in sorted(per_line.items())]
    center, inliers = _winning_cluster(offsets)
    if len(inliers) < MIN_TIMING_LINES or len(inliers) < MIN_TIMING_SHARE * len(per_line):
        return None
    if not MIN_SHIFT_SEC <= abs(center) <= MAX_SHIFT_SEC:
        return None
    deviations = [abs(value - center) for _, value in inliers]
    if statistics.median(deviations) > MAX_CLUSTER_MAD_SEC:
        return None
    midpoint = len(lines) / 2
    first_half = [value for index, value in inliers if index < midpoint]
    second_half = [value for index, value in inliers if index >= midpoint]
    if (
        len(first_half) >= 2
        and len(second_half) >= 2
        and abs(statistics.median(first_half) - statistics.median(second_half))
        > MAX_HALF_SHIFT_SEC
    ):
        return None
    span = max(index for index, _ in inliers) - min(index for index, _ in inliers)
    if span < MIN_TIMING_SPAN_SHARE * max(1, len(lines) - 1):
        return None
    return TimingEstimate(shift_sec=center, lines=len(inliers), matched_lines=len(per_line))


def shift_lyrics(doc: LyricsDoc, shift_sec: float) -> LyricsDoc | None:
    """Move every line and word timestamp in `doc` by `shift_sec`.

    Lines that would start before the audio does are dropped; None when too few remain.
    """
    lines: list[LyricLine] = []
    for line in doc.lines:
        start = line.start_sec + shift_sec
        if start < 0:
            continue
        words = None
        if line.words:
            words = [
                word.model_copy(
                    update={
                        "start_sec": word.start_sec + shift_sec,
                        "end_sec": (
                            word.end_sec + shift_sec if word.end_sec is not None else None
                        ),
                    }
                )
                for word in line.words
            ]
            if words[0].start_sec < 0:
                words = None
        lines.append(
            line.model_copy(
                update={
                    "start_sec": start,
                    "end_sec": (
                        line.end_sec + shift_sec if line.end_sec is not None else None
                    ),
                    "words": words,
                }
            )
        )
    if len(lines) < MIN_SYNCED_LINES:
        return None
    return doc.model_copy(update={"lines": lines})
