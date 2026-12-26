from pathlib import Path

from singsong.align import AudioAligner, find_alignment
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
