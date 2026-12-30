"""Prep progress: stage keys, measured per-stage seconds and a monotonic 0-100 mapper.

The vocal-remover CLI reports each pipeline stage as it advances:
`@@progress {"stage": "separate", "fraction": 0..1}` gives the fraction *within* that
stage. `StageProgress` turns those fractions into one total for the song preparation,
weighted by how long each stage took on this host in past runs (`PrepTimings`, rolling
average per run type, built-in defaults until the first run is measured). A background
heartbeat creeps the current stage during silent stretches (model loads, web lookup, LLM
calls) so the bar keeps moving with elapsed time, and the emitted total never decreases.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Callable, Mapping

logger = logging.getLogger(__name__)

STAGE_FETCH = "fetch"
STAGE_UPLOAD = "upload"
STAGE_WAIT = "wait"
STAGE_DECODE = "decode"
STAGE_SEPARATE = "separate"
STAGE_TRANSCRIBE = "transcribe"
STAGE_WEB = "web"
STAGE_QWEN = "qwen"
STAGE_PREDICT = "predict"
STAGE_ENCODE = "encode"

# Stages that take part in a weighted total, in pipeline order. Remote-transfer stages
# (upload / wait) are labels only and are never weighted.
PLAN_STAGES: tuple[str, ...] = (
    STAGE_FETCH,
    STAGE_DECODE,
    STAGE_SEPARATE,
    STAGE_TRANSCRIBE,
    STAGE_WEB,
    STAGE_QWEN,
    STAGE_PREDICT,
    STAGE_ENCODE,
)

RUN_FULL = "full"
RUN_INSTRUMENTAL_ONLY = "instrumental_only"

STAGE_RANK: dict[str, int] = {stage: index for index, stage in enumerate(PLAN_STAGES)}

# Typical wall seconds per stage when a host has no measurements yet. The device profiles
# differ by an order of magnitude in stage mix; a first run picks its profile from the
# device kind the CLI announces, and every completed run is measured into PrepTimings.
DEFAULT_STAGE_SECONDS: dict[tuple[str, str], dict[str, float]] = {
    (RUN_FULL, "cuda"): {
        STAGE_FETCH: 2.0,
        STAGE_DECODE: 4.0,
        STAGE_SEPARATE: 10.0,
        STAGE_TRANSCRIBE: 5.0,
        STAGE_WEB: 6.0,
        STAGE_QWEN: 8.0,
        STAGE_PREDICT: 12.0,
        STAGE_ENCODE: 1.0,
    },
    (RUN_FULL, "cpu"): {
        STAGE_FETCH: 10.0,
        STAGE_DECODE: 10.0,
        STAGE_SEPARATE: 420.0,
        STAGE_TRANSCRIBE: 300.0,
        STAGE_WEB: 8.0,
        STAGE_QWEN: 240.0,
        STAGE_PREDICT: 200.0,
        STAGE_ENCODE: 4.0,
    },
    (RUN_INSTRUMENTAL_ONLY, "cuda"): {
        STAGE_FETCH: 2.0,
        STAGE_DECODE: 4.0,
        STAGE_SEPARATE: 10.0,
        STAGE_ENCODE: 1.0,
    },
    (RUN_INSTRUMENTAL_ONLY, "cpu"): {
        STAGE_FETCH: 10.0,
        STAGE_DECODE: 10.0,
        STAGE_SEPARATE: 690.0,
        STAGE_ENCODE: 5.0,
    },
}

# Rolling average over the last N runs per run type.
ROLLING_WINDOW = 5
# Heartbeat creep stops this far into the current stage so the real end event still moves.
CREEP_CAP = 0.92
HEARTBEAT_SILENCE_SEC = 6.0
HEARTBEAT_CHECK_SEC = 0.25


def normalized_weights(weights: Mapping[str, float]) -> dict[str, float]:
    return {
        stage: seconds
        for stage, seconds in ((key, float(value)) for key, value in weights.items())
        if stage in PLAN_STAGES and seconds > 0
    }


class PrepTimings:
    """Measured per-stage wall seconds for the vocal remover, averaged per run type."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()

    def _load(self) -> dict[str, dict]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(raw, dict):
            return {}
        return {key: value for key, value in raw.items() if isinstance(value, dict)}

    def _save(self, data: dict[str, dict]) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(self.path.name + ".tmp")
            tmp.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError:
            logger.debug("could not write prep timings %s", self.path, exc_info=True)

    def has_measurements(self, run_type: str) -> bool:
        with self._lock:
            entry = self._load().get(run_type) or {}
        seconds = entry.get("seconds")
        return isinstance(seconds, dict) and bool(seconds)

    def device_kind(self, run_type: str) -> str | None:
        with self._lock:
            entry = self._load().get(run_type) or {}
        device = entry.get("device")
        return device if isinstance(device, str) and device else None

    def expected_seconds(self, run_type: str, device_kind: str | None = None) -> dict[str, float]:
        """Expected seconds per stage: measured averages where present, defaults otherwise."""
        with self._lock:
            entry = self._load().get(run_type) or {}
        device = device_kind or entry.get("device") or "cpu"
        profile = DEFAULT_STAGE_SECONDS.get((run_type, device))
        if profile is None:
            profile = DEFAULT_STAGE_SECONDS.get((run_type, "cpu"), {})
        merged = dict(profile)
        averages = entry.get("seconds")
        if isinstance(averages, dict):
            for stage, value in averages.items():
                if isinstance(value, (int, float)) and value >= 0:
                    merged[stage] = float(value)
        return merged

    def record(self, run_type: str, device_kind: str, seconds: Mapping[str, float]) -> None:
        pairs = [
            (stage, float(value))
            for stage, value in seconds.items()
            if stage in PLAN_STAGES and isinstance(value, (int, float)) and value >= 0
        ]
        if not pairs:
            return
        with self._lock:
            data = self._load()
            entry = data.setdefault(run_type, {})
            runs = int(entry.get("runs") or 0)
            alpha = 1.0 / min(runs + 1, ROLLING_WINDOW)
            averages = entry.get("seconds")
            averages = (
                {key: float(value) for key, value in averages.items() if isinstance(value, (int, float)) and value >= 0}
                if isinstance(averages, dict)
                else {}
            )
            for stage, value in pairs:
                if stage in averages:
                    averages[stage] = averages[stage] + (value - averages[stage]) * alpha
                else:
                    averages[stage] = value
            entry["seconds"] = averages
            entry["runs"] = runs + 1
            if device_kind:
                entry["device"] = device_kind
            data[run_type] = entry
            self._save(data)


class StageProgress:
    """Map per-stage fractions onto one monotonic 0-100 total and emit changes.

    `weights` are expected seconds per stage; only the stages present in the mapping take
    part in the total. `emit(percent, stage)` is called under this object's lock and must
    not block (PrepManager's callback only wakes its asyncio loop). A background heartbeat
    creeps the current stage when no advancing event arrived for `silence_sec`, bounded by
    the stage's expected duration so a stalled run never claims its stage finished.
    """

    def __init__(
        self,
        weights: Mapping[str, float],
        emit: Callable[[int, str], None] | None,
        *,
        clock: Callable[[], float] = time.monotonic,
        silence_sec: float = HEARTBEAT_SILENCE_SEC,
        check_sec: float = HEARTBEAT_CHECK_SEC,
    ) -> None:
        self._lock = threading.Lock()
        self._emit = emit
        self._clock = clock
        self._silence = float(silence_sec)
        self._check = float(check_sec)
        self._weights = normalized_weights(weights)
        self._stage: str | None = None
        self._stage_started = 0.0
        self._stage_fraction = 0.0
        self._last_advance = 0.0
        self._high = -1
        self._emitted_stage = ""
        self._closed = threading.Event()
        self._thread: threading.Thread | None = None

    # -- configuration / lifecycle ---------------------------------------------------

    def configure(self, weights: Mapping[str, float]) -> None:
        with self._lock:
            self._weights = normalized_weights(weights)

    def start(self) -> None:
        if self._emit is None or self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._beat, name="prep-progress-heartbeat", daemon=True
        )
        self._thread.start()

    def close(self) -> None:
        self._closed.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=1.0)

    # -- events ------------------------------------------------------------------------

    def begin(self, stage: str) -> None:
        self.update(stage, 0.0)

    def update(self, stage: str, fraction: float) -> None:
        now = self._clock()
        with self._lock:
            if self._stage is not None and stage != self._stage:
                previous = STAGE_RANK.get(self._stage)
                incoming = STAGE_RANK.get(stage)
                if previous is not None and incoming is not None and incoming < previous:
                    return  # a late event from a stage that already finished
            changed = stage != self._stage
            if changed:
                self._stage = stage
                self._stage_started = now
                self._stage_fraction = 0.0
            value = min(1.0, max(0.0, float(fraction)))
            advanced = value > self._stage_fraction
            if advanced:
                self._stage_fraction = value
            if changed or advanced:
                self._last_advance = now
            self._emit_locked(stage, self._stage_fraction)

    def heartbeat_tick(self) -> None:
        now = self._clock()
        with self._lock:
            stage = self._stage
            if stage is None or now - self._last_advance < self._silence:
                return
            weight = self._weights.get(stage, 0.0)
            if weight <= 0:
                return
            creep = min(CREEP_CAP, max(0.0, now - self._stage_started) / weight)
            if creep <= self._stage_fraction:
                return
            self._stage_fraction = creep
            self._emit_locked(stage, creep)

    # -- internals (lock held) ---------------------------------------------------------

    def _band(self, stage: str) -> tuple[float, float] | None:
        total = sum(self._weights.values())
        if total <= 0 or stage not in self._weights:
            return None
        before = 0.0
        for candidate in PLAN_STAGES:
            weight = self._weights.get(candidate, 0.0)
            if candidate == stage:
                return before / total, (before + weight) / total
            before += weight
        return None

    def _emit_locked(self, stage: str, fraction: float) -> None:
        band = self._band(stage)
        if band is None:
            # While the weights are still unknown (fresh host, before the CLI announces its
            # device) the step is named and the bar stays where it is. With weights known, a
            # stage outside the plan (or a zero-weight stage) is ignored.
            if self._weights:
                return
            percent = max(0, self._high)
        else:
            total = band[0] + (band[1] - band[0]) * fraction
            percent = int(round(min(1.0, max(0.0, total)) * 100))
            if percent < self._high:
                percent = self._high
        if percent == self._high and stage == self._emitted_stage:
            return
        self._high = percent
        self._emitted_stage = stage
        if self._emit is not None:
            self._emit(percent, stage)

    def _beat(self) -> None:
        while not self._closed.wait(self._check):
            try:
                self.heartbeat_tick()
            except Exception:
                logger.debug("prep progress heartbeat failed", exc_info=True)
