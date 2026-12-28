import json
import statistics
from pathlib import Path

import pytest

from singsong.models import Tier
from singsong.neural_sync import (
    infer_line_timings,
    plain_lyric_lines,
)
from singsong.quality import NEURAL_SYNC_SOURCE, decide_quality, sanitize_lyrics

FIXTURE = Path(__file__).parent / "fixtures" / "neural_sync" / "looptroopland.json"


def lines_text(count: int = 12) -> str:
    return "\n".join(f"verse{i} chorus{i} bridge{i}" for i in range(count))


def words_for(count: int = 12, start: float = 10.0, step: float = 10.0, skip=()) -> list[tuple[str, float]]:
    words: list[tuple[str, float]] = []
    for index in range(count):
        if index in skip:
            continue
        for offset, token in enumerate(f"verse{index} chorus{index} bridge{index}".split()):
            words.append((token, start + index * step + offset * 2.0))
    return words


def test_lines_are_timed_from_matching_transcript_words():
    doc = infer_line_timings(lines_text(10), words_for(10), 200.0)
    assert doc is not None
    assert doc.source == NEURAL_SYNC_SOURCE
    assert doc.synced is True
    assert doc.timing == "line"
    assert doc.duration_sec == 200.0
    assert [line.text for line in doc.lines] == lines_text(10).splitlines()
    assert doc.lines[0].start_sec == pytest.approx(10.0)
    assert doc.lines[4].start_sec == pytest.approx(50.0)
    assert doc.lines[9].start_sec == pytest.approx(100.0)
    assert doc.lines[0].words is None


def test_unmatched_lines_fall_between_the_surrounding_anchors():
    doc = infer_line_timings(lines_text(12), words_for(12, skip={5, 6}), 200.0)
    assert doc is not None
    starts = [line.start_sec for line in doc.lines]
    assert starts == sorted(starts)
    # Line 4's tokens (12..14) sit at 50, 52, 54; line 7's (21..23) at 80, 82, 84:
    # the two missing lines interpolate by token position across that gap.
    assert starts[5] == pytest.approx(54.0 + (80.0 - 54.0) * 1 / 7, abs=0.05)
    assert starts[6] == pytest.approx(54.0 + (80.0 - 54.0) * 4 / 7, abs=0.05)
    assert starts[7] == pytest.approx(80.0)


def test_section_markers_and_blank_lines_are_dropped():
    real = [f"verse{i} chorus{i} bridge{i}" for i in range(10)]
    plain = "\n\n".join(
        "\n".join(
            [
                real[i],
                "" if i % 2 else "Chorus",
                "" if i % 2 == 0 else "Verse 2",
            ]
        )
        for i in range(10)
    )
    words = words_for(10)
    doc = infer_line_timings(plain, words, 200.0)
    assert doc is not None
    assert [line.text for line in doc.lines] == real
    assert plain_lyric_lines("Chorus\n\nVerse 1\nPre-Chorus\nChorus x2\nsing the chorus now") == [
        "sing the chorus now"
    ]


def test_plain_lyrics_with_too_few_anchors_stay_plain():
    words = words_for(10, skip=set(range(3, 10)))
    assert infer_line_timings(lines_text(10), words, 200.0) is None


def test_unrelated_transcript_is_rejected():
    words = [(f"zebra{i}", 5.0 + i * 3.0) for i in range(40)]
    assert infer_line_timings(lines_text(10), words, 200.0) is None


def test_an_out_of_order_burst_is_ignored():
    words: list[tuple[str, float]] = []
    for index in range(12):
        for offset, token in enumerate(f"verse{index} chorus{index} bridge{index}".split()):
            time_sec = 10.0 + index * 10.0 + offset * 2.0
            if index == 2:
                time_sec = 150.0 + offset
            words.append((token, time_sec))
    doc = infer_line_timings(lines_text(12), words, 200.0)
    assert doc is not None
    starts = [line.start_sec for line in doc.lines]
    assert starts == sorted(starts)
    assert 24.0 < starts[2] < 40.0
    assert starts[3] == pytest.approx(40.0)


def test_short_plain_text_and_empty_transcript_are_rejected():
    assert infer_line_timings("one two three\nfour five six", [("one", 1.0)], 200.0) is None
    assert infer_line_timings(lines_text(10), [], 200.0) is None


def test_recorded_looptroopland_stays_close_to_the_large_model_reference():
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    doc = infer_line_timings(data["plain_text"], data["words"], data["duration_sec"])
    assert doc is not None
    assert [line.text for line in doc.lines] == plain_lyric_lines(data["plain_text"])
    assert len(doc.lines) == len(data["reference_starts"])
    starts = [line.start_sec for line in doc.lines]
    assert starts == sorted(starts)
    errors = [
        abs(start - ref)
        for start, ref in zip(starts, data["reference_starts"])
        if ref is not None
    ]
    assert len(errors) >= 50
    assert statistics.median(errors) <= 1.0
    assert sum(1 for error in errors if error <= 3.0) >= 0.9 * len(errors)
    assert sanitize_lyrics(doc, int(data["duration_sec"])) is doc
    assert decide_quality(doc, int(data["duration_sec"])).tier is Tier.NEURAL_SYNCED
