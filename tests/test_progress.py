import json

import pytest

from singsong.progress import (
    RUN_FULL,
    RUN_INSTRUMENTAL_ONLY,
    STAGE_DECODE,
    STAGE_ENCODE,
    STAGE_QWEN,
    STAGE_SEPARATE,
    STAGE_TRANSCRIBE,
    PrepTimings,
    StageProgress,
)


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def test_stage_progress_maps_weighted_bands_and_never_rewinds():
    events = []
    progress = StageProgress(
        {"decode": 1, "separate": 8, "encode": 1}, lambda pct, stage: events.append((pct, stage))
    )

    progress.begin("decode")
    progress.update("separate", 0.5)
    progress.update("separate", 0.25)  # backwards within the stage: ignored
    progress.update("separate", 1.0)
    progress.update("decode", 0.5)  # a late event from a finished stage: ignored
    progress.begin("encode")
    progress.update("encode", 1.0)

    assert events == [
        (0, "decode"),
        (50, "separate"),
        (90, "separate"),
        (90, "encode"),
        (100, "encode"),
    ]


def test_stage_progress_repeats_a_stage_change_at_the_same_percent():
    events = []
    progress = StageProgress(
        {"decode": 1, "separate": 1}, lambda pct, stage: events.append((pct, stage))
    )
    progress.update("decode", 1.0)  # 50%
    progress.begin("separate")  # 50% but a new stage label has to go out
    assert events == [(50, "decode"), (50, "separate")]


def test_stage_progress_heartbeat_creeps_only_while_the_stage_is_silent_and_not_advancing():
    clock = FakeClock()
    events = []
    progress = StageProgress(
        {"decode": 1, "separate": 10, "encode": 1},
        lambda pct, stage: events.append((pct, stage)),
        clock=clock,
        silence_sec=6.0,
    )
    progress.begin("separate")  # band 8.33%..91.67%
    assert events == [(8, "separate")]

    clock.advance(3.0)
    progress.heartbeat_tick()
    assert events == [(8, "separate")]  # under the silence threshold

    clock.advance(4.0)  # 7 s silent; expected separation is 10 s
    progress.heartbeat_tick()
    assert events[-1] == (67, "separate")

    # A repeated non-advancing line from the CLI heartbeat does not reset the silence timer.
    progress.update("separate", 0.0)
    clock.advance(1.0)
    progress.heartbeat_tick()
    assert events[-1] == (75, "separate")

    progress.update("separate", 0.95)  # real progress takes over
    assert events[-1] == (87, "separate")
    clock.advance(60.0)
    progress.heartbeat_tick()  # creep is capped at 92% of the stage: below the real 95%
    assert events[-1] == (87, "separate")


def test_stage_progress_configure_reweights_without_rewinding():
    events = []
    progress = StageProgress(
        {"decode": 10, "separate": 690, "encode": 5},
        lambda pct, stage: events.append((pct, stage)),
    )
    progress.begin("decode")  # 0%
    progress.update("separate", 0.0)  # cpu band starts at 1.4%
    assert events[-1] == (1, "separate")
    progress.configure({"decode": 4, "separate": 10, "encode": 1})
    progress.update("separate", 0.5)  # cuda band: 26.67% + 33.33% = 60%
    assert events[-1] == (60, "separate")
    assert [pct for pct, _ in events] == sorted(pct for pct, _ in events)


def test_stage_progress_ignores_stages_outside_the_plan():
    events = []
    progress = StageProgress(
        {"decode": 1, "separate": 1}, lambda pct, stage: events.append((pct, stage))
    )
    progress.update("unknown", 0.5)
    progress.update("decode", 1.0)
    assert events == [(50, "decode")]


def test_stage_progress_names_stages_before_the_weights_are_known():
    events = []
    progress = StageProgress({}, lambda pct, stage: events.append((pct, stage)))
    progress.begin("decode")
    progress.update("separate", 0.5)
    assert events == [(0, "decode"), (0, "separate")]

    progress.configure({"decode": 4, "separate": 10, "encode": 1})
    progress.update("separate", 0.5)  # 26.67% + 33.33% = 60%
    assert events[-1] == (60, "separate")


def test_prep_timings_defaults_rolling_average_and_recorded_device(tmp_path):
    timings = PrepTimings(tmp_path / "prep_timings.json")
    assert timings.has_measurements(RUN_FULL) is False
    assert timings.device_kind(RUN_FULL) is None
    defaults_cuda = timings.expected_seconds(RUN_FULL, "cuda")
    defaults_cpu = timings.expected_seconds(RUN_FULL, "cpu")
    assert defaults_cuda[STAGE_SEPARATE] == 10.0
    assert defaults_cpu[STAGE_SEPARATE] == 420.0

    timings.record(RUN_FULL, "cuda", {"decode": 4.0, "separate": 30.0, "encode": 1.0})
    assert timings.has_measurements(RUN_FULL) is True
    assert timings.device_kind(RUN_FULL) == "cuda"
    expected = timings.expected_seconds(RUN_FULL)
    assert expected[STAGE_SEPARATE] == 30.0
    assert expected[STAGE_TRANSCRIBE] == 5.0  # unseen stages keep the device default

    timings.record(RUN_FULL, "cuda", {"separate": 50.0})
    # second sample: alpha = 1/2, so 30 + (50 - 30) / 2
    assert timings.expected_seconds(RUN_FULL)[STAGE_SEPARATE] == 40.0

    stored = json.loads((tmp_path / "prep_timings.json").read_text(encoding="utf-8"))
    assert stored[RUN_FULL]["runs"] == 2
    assert stored[RUN_FULL]["device"] == "cuda"


def test_prep_timings_survive_a_corrupt_file_and_track_run_types_separately(tmp_path):
    path = tmp_path / "prep_timings.json"
    path.write_text("not json", encoding="utf-8")
    timings = PrepTimings(path)
    assert timings.expected_seconds(RUN_FULL, "cpu")[STAGE_SEPARATE] == 420.0
    timings.record(RUN_INSTRUMENTAL_ONLY, "cpu", {"separate": 700.0})
    assert timings.has_measurements(RUN_INSTRUMENTAL_ONLY) is True
    assert timings.has_measurements(RUN_FULL) is False
    assert timings.expected_seconds(RUN_INSTRUMENTAL_ONLY)[STAGE_SEPARATE] == 700.0


def test_prep_timings_rolling_window_forgets_old_runs(tmp_path):
    timings = PrepTimings(tmp_path / "prep_timings.json")
    for value in (10.0, 10.0, 10.0, 10.0, 10.0):
        timings.record(RUN_FULL, "cpu", {STAGE_QWEN: value})
    assert timings.expected_seconds(RUN_FULL)[STAGE_QWEN] == pytest.approx(10.0)
    timings.record(RUN_FULL, "cpu", {STAGE_QWEN: 60.0})
    # sixth run: alpha = 1/5 -> 10 + (60 - 10) / 5 = 20
    assert timings.expected_seconds(RUN_FULL)[STAGE_QWEN] == pytest.approx(20.0)
