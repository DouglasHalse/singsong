from pathlib import Path

import pytest

from singsong.align import (
    AudioAligner,
    ImplausibleAlignmentError,
    find_alignment,
    offset_is_plausible,
)
from singsong.models import Alignment


def test_find_alignment_passes_instrumental_as_within_and_original_as_target(tmp_path):
    calls = {}

    def finder(within, target):
        calls["args"] = (within, target)
        return {"time_offset": 5.25, "standard_score": 14.0}

    inst = tmp_path / "inst.m4a"
    orig = tmp_path / "orig.m4a"
    out = find_alignment(inst, orig, 3.5, finder=finder)
    assert calls["args"] == (str(inst), str(orig))
    assert out == Alignment(offset_sec=5.25, standard_score=14.0, duration_delta_sec=3.5)


def test_audio_aligner_downloads_both_and_uses_file_durations(tmp_path):
    calls = {}

    class FakeYouTube:
        def fetch_audio(self, video_id):
            return tmp_path / f"{video_id}.m4a"

        def audio_duration_sec(self, path):
            return 200.0 if "orig" in Path(path).name else 207.5

    def finder(within, target):
        calls["args"] = (within, target)
        return {"time_offset": -1.5, "standard_score": 11.0}

    aligner = AudioAligner(FakeYouTube(), finder=finder)
    out = aligner.align("origAAAAAAA", "instBBBBBBB")
    assert calls["args"] == (
        str(tmp_path / "instBBBBBBB.m4a"),
        str(tmp_path / "origAAAAAAA.m4a"),
    )
    assert out == Alignment(offset_sec=-1.5, standard_score=11.0, duration_delta_sec=7.5)


class DurationYouTube:
    def __init__(self, original, instrumental):
        self.durations = {"origAAAAAAA": original, "instBBBBBBB": instrumental}

    def fetch_audio(self, video_id):
        return Path(f"{video_id}.m4a")

    def audio_duration_sec(self, path):
        return self.durations[Path(path).stem]


def test_audio_aligner_rejects_implausible_offset_for_matching_durations():
    def finder(within, target):
        return {"time_offset": -232.512, "standard_score": 10.6}

    aligner = AudioAligner(DurationYouTube(278.0, 279.12), finder=finder)
    with pytest.raises(ImplausibleAlignmentError):
        aligner.align("origAAAAAAA", "instBBBBBBB")


def test_audio_aligner_accepts_a_short_karaoke_intro_offset():
    def finder(within, target):
        return {"time_offset": 8.864, "standard_score": 11.0}

    aligner = AudioAligner(DurationYouTube(239.0, 239.5), finder=finder)
    out = aligner.align("origAAAAAAA", "instBBBBBBB")
    assert out.offset_sec == pytest.approx(8.864)


def test_offset_is_plausible_bounds():
    assert offset_is_plausible(0.0, 240.0, 240.0)
    assert offset_is_plausible(-8.8, 239.0, 239.5)
    assert not offset_is_plausible(-232.512, 278.0, 279.12)
    assert not offset_is_plausible(60.0, 278.0, 279.0)
    assert not offset_is_plausible(0.0, 0.0, 240.0)
