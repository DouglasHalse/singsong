import json
from pathlib import Path

import pytest

from singsong.lyric_timing import (
    MAX_CLUSTER_MAD_SEC,
    MAX_HALF_SHIFT_SEC,
    MAX_SHIFT_SEC,
    MIN_SHIFT_SEC,
    MIN_SYNCED_LINES,
    MIN_TIMING_LINES,
    estimate_offset,
    shift_lyrics,
    timing_check_skip_reason,
)
from singsong.models import LyricLine, LyricsDoc, LyricWord

RECORDED = Path(__file__).parent / "fixtures" / "lyric_timing" / "recorded.json"


def load_recorded(video_id):
    song = json.loads(RECORDED.read_text(encoding="utf-8"))["songs"][video_id]
    lines = [LyricLine.model_validate(line) for line in song["lines"]]
    words = [(word[0], word[1]) for word in song["words"]]
    return lines, words


def make_doc(n=20, start=5.0, step=10.0, word_timed=False, duration=400.0):
    lines = []
    for index in range(n):
        begin = start + index * step
        line = LyricLine(start_sec=begin, end_sec=begin + 6.0, text=f"verse{index} chorus{index} bridge{index}")
        if word_timed:
            line.words = [
                LyricWord(text=f"verse{index} ", start_sec=begin, end_sec=begin + 1.0),
                LyricWord(text=f"chorus{index} ", start_sec=begin + 2.0, end_sec=begin + 3.0),
                LyricWord(text=f"bridge{index}", start_sec=begin + 4.0, end_sec=begin + 5.0),
            ]
        lines.append(line)
    return LyricsDoc(source="lrclib", synced=True, duration_sec=duration, lines=lines)


def transcript_for(doc, shifts, *, skip=(), noise_before=()):
    """Word stream of the doc's tokens moved by per-line `shifts` (a float or a callable)."""
    words = [(token, 0.0) for token in noise_before]
    for index, line in enumerate(doc.lines):
        if index in skip:
            continue
        shift = shifts(index) if callable(shifts) else shifts
        words.append((line.text.split()[0], line.start_sec + shift))
        words.append((line.text.split()[1], line.start_sec + shift + 2.0))
        words.append((line.text.split()[2], line.start_sec + shift + 4.0))
    return words


def test_late_edit_is_measured_against_the_audio():
    doc = make_doc(n=20)
    shifts = {3: 13.1, 12: 13.9, 17: 13.2}
    words = transcript_for(doc, lambda index: shifts.get(index, 13.4), skip={4, 9, 14})
    estimate = estimate_offset(doc.lines, words)
    assert estimate is not None
    assert estimate.shift_sec == pytest.approx(13.4, abs=0.6)
    assert estimate.lines == 17
    assert estimate.matched_lines == 17


def test_lines_that_already_fit_the_audio_need_no_shift():
    doc = make_doc(n=20)
    words = transcript_for(doc, lambda index: 0.2 + (index % 3) * 0.2)
    assert estimate_offset(doc.lines, words) is None


def test_shift_below_the_jitter_floor_is_not_applied():
    doc = make_doc(n=20)
    assert MIN_SHIFT_SEC > 1.0
    assert estimate_offset(doc.lines, transcript_for(doc, MIN_SHIFT_SEC - 0.6)) is None


def test_too_few_anchored_lines_are_rejected():
    doc = make_doc(n=20)
    words = transcript_for(doc, 12.0, skip=set(range(MIN_TIMING_LINES - 1, 20)))
    assert estimate_offset(doc.lines, words) is None


def test_disagreeing_lines_are_rejected():
    doc = make_doc(n=24)
    groups = {0: 30.0, 1: 12.0, 2: -12.0, 3: -30.0}
    words = transcript_for(doc, lambda index: groups[index // 6])
    assert estimate_offset(doc.lines, words) is None


def test_cluster_inside_one_repeated_section_is_rejected():
    """A chorus matched to the wrong verse moves a handful of neighbouring lines only."""
    doc = make_doc(n=30)
    chorus = set(range(10, 10 + MIN_TIMING_LINES))

    def offsets(index):
        return 12.0 if index in chorus else 25.0 + index * 3.0

    words = transcript_for(doc, offsets)
    assert estimate_offset(doc.lines, words) is None


def test_shift_beyond_the_limit_is_rejected():
    doc = make_doc(n=20)
    assert estimate_offset(doc.lines, transcript_for(doc, MAX_SHIFT_SEC + 5.0)) is None


def test_early_edit_is_measured_as_a_negative_shift():
    doc = make_doc(n=20, start=20.0)
    estimate = estimate_offset(doc.lines, transcript_for(doc, -7.5))
    assert estimate is not None
    assert estimate.shift_sec == pytest.approx(-7.5, abs=0.5)


def test_word_timed_lines_anchor_on_every_token():
    doc = make_doc(n=12, word_timed=True)
    words = []
    for index, line in enumerate(doc.lines):
        for word in line.words:
            token = word.text.strip().split()[0]
            words.append((token, word.start_sec + 9.0))
    estimate = estimate_offset(doc.lines, words)
    assert estimate is not None
    assert estimate.shift_sec == pytest.approx(9.0, abs=0.3)
    assert estimate.matched_lines == 12


def test_transcript_without_lyric_words_does_not_estimate():
    doc = make_doc(n=20)
    noise = [("la", 1.0), ("na", 2.0), ("da", 3.0)] * 30
    assert estimate_offset(doc.lines, noise) is None


def test_espresso_music_video_lines_are_moved_onto_the_video_audio():
    """Recorded tiny transcript of the 201 s official video vs its album-timed LRCLIB doc."""
    lines, words = load_recorded("eVli-tstM5E")
    estimate = estimate_offset(lines, words)
    assert estimate is not None
    assert estimate.shift_sec == pytest.approx(13.7, abs=1.0)
    assert estimate.lines >= MIN_TIMING_LINES


@pytest.mark.parametrize("video_id", ["YQqbmcIG0_I", "m9dsybDoNk4"])
def test_recorded_songs_that_already_match_their_audio_are_left_alone(video_id):
    lines, words = load_recorded(video_id)
    assert estimate_offset(lines, words) is None


def test_shift_lyrics_moves_lines_and_words():
    doc = make_doc(n=10, word_timed=True)
    shifted = shift_lyrics(doc, 4.5)
    assert shifted is not None
    first = shifted.lines[0]
    assert first.start_sec == pytest.approx(9.5)
    assert first.end_sec == pytest.approx(15.5)
    assert first.words is not None
    assert first.words[0].start_sec == pytest.approx(9.5)
    assert first.words[-1].start_sec == pytest.approx(13.5)
    assert shifted.lines[-1].start_sec == pytest.approx(doc.lines[-1].start_sec + 4.5)
    assert shifted.duration_sec == doc.duration_sec
    assert doc.lines[0].start_sec == 5.0, "the input document is not mutated"


def test_negative_shift_drops_lines_before_the_audio_start():
    doc = make_doc(n=12, start=5.0)
    shifted = shift_lyrics(doc, -12.0)
    assert shifted is not None
    assert [line.start_sec for line in shifted.lines] == pytest.approx(
        [line.start_sec - 12.0 for line in doc.lines if line.start_sec >= 12.0]
    )
    assert len(shifted.lines) == 11


def test_negative_shift_that_leaves_too_few_lines_returns_none():
    doc = make_doc(n=MIN_SYNCED_LINES, start=1.0)
    assert shift_lyrics(doc, -2.0) is None


def test_shift_drops_word_times_that_fall_before_zero():
    line = LyricLine(
        start_sec=0.1,
        text="edge case",
        words=[
            LyricWord(text="edge ", start_sec=0.0, end_sec=0.05),
            LyricWord(text="case", start_sec=0.1, end_sec=0.2),
        ],
    )
    doc = LyricsDoc(source="test", synced=True, lines=[line] + make_doc(n=9).lines)
    shifted = shift_lyrics(doc, -0.05)
    assert shifted is not None
    assert shifted.lines[0].start_sec == pytest.approx(0.05)
    assert shifted.lines[0].words is None
    assert shifted.lines[1].start_sec == pytest.approx(4.95)


def test_a_noisy_cluster_is_rejected():
    """Offsets spread across the whole tolerance window must not shift the doc."""
    doc = make_doc(n=20)
    assert MAX_CLUSTER_MAD_SEC < 1.0
    words = transcript_for(doc, lambda index: 12.2 + (index % 4) * 0.9)
    assert estimate_offset(doc.lines, words) is None


def test_halves_that_disagree_are_rejected():
    """A mid-song cut shifts one half against the other; the median is not an edit offset."""
    doc = make_doc(n=20)
    assert MAX_HALF_SHIFT_SEC < 1.5
    words = transcript_for(doc, lambda index: 13.0 if index < 10 else 14.1)
    assert estimate_offset(doc.lines, words) is None


def test_skip_reason_trusts_official_songs_and_word_records_at_their_duration():
    line_doc = make_doc(n=12, duration=200.0).model_copy(update={"timing": "line"})
    word_doc = line_doc.model_copy(update={"timing": "word"})
    plain_doc = line_doc.model_copy(update={"synced": False})

    assert timing_check_skip_reason(line_doc, kind="song", duration_sec=200) == "official song track"
    assert timing_check_skip_reason(line_doc, kind="song", duration_sec=202) == "official song track"
    assert timing_check_skip_reason(line_doc, kind="song", duration_sec=204) is None
    assert timing_check_skip_reason(line_doc, kind="video", duration_sec=200) is None
    assert (
        timing_check_skip_reason(word_doc, kind="video", duration_sec=202)
        == "word-synced record at this duration"
    )
    assert timing_check_skip_reason(word_doc, kind="video", duration_sec=204) is None
    assert timing_check_skip_reason(word_doc, kind="song", duration_sec=204) is None
    assert timing_check_skip_reason(plain_doc, kind="song", duration_sec=200) is None
    assert timing_check_skip_reason(None, kind="video", duration_sec=200) is None
    no_duration = line_doc.model_copy(update={"duration_sec": None})
    assert timing_check_skip_reason(no_duration, kind="song", duration_sec=200) is None
