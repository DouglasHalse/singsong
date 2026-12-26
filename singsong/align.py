from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from .models import Alignment

Finder = Callable[[str, str], dict[str, Any]]


class ImplausibleAlignmentError(RuntimeError):
    pass


def offset_is_plausible(
    offset_sec: float,
    original_duration_sec: float,
    instrumental_duration_sec: float,
) -> bool:
    shortest = min(float(original_duration_sec), float(instrumental_duration_sec))
    if shortest <= 0:
        return False
    limit = min(30.0, max(10.0, 0.2 * shortest))
    if abs(offset_sec) > limit:
        return False
    return shortest - abs(offset_sec) >= 0.8 * shortest


def find_alignment(
    instrumental_path: Path,
    original_path: Path,
    duration_delta_sec: float,
    *,
    finder: Finder | None = None,
) -> Alignment:
    """Offset in seconds from the instrumental's start to the original's start.

    audio-offset-finder computes the offset of its second argument inside its
    first argument. Passing (instrumental, original) therefore returns how many
    seconds late the original begins in the instrumental timeline; the player
    subtracts this shift from playback time when looking up lyric timestamps.
    """
    if finder is None:
        from audio_offset_finder.audio_offset_finder import (
            find_offset_between_files as finder,
        )
    result = finder(str(instrumental_path), str(original_path))
    return Alignment(
        offset_sec=float(result["time_offset"]),
        standard_score=float(result["standard_score"]),
        duration_delta_sec=abs(float(duration_delta_sec)),
    )


class AudioAligner:
    def __init__(self, youtube, *, finder: Finder | None = None) -> None:
        self.youtube = youtube
        self._finder = finder

    def align(self, original_video_id: str, instrumental_video_id: str) -> Alignment:
        original_path = self.youtube.fetch_audio(original_video_id)
        instrumental_path = self.youtube.fetch_audio(instrumental_video_id)
        original_duration = self.youtube.audio_duration_sec(original_path)
        instrumental_duration = self.youtube.audio_duration_sec(instrumental_path)
        alignment = find_alignment(
            instrumental_path,
            original_path,
            original_duration - instrumental_duration,
            finder=self._finder,
        )
        if not offset_is_plausible(
            alignment.offset_sec, original_duration, instrumental_duration
        ):
            raise ImplausibleAlignmentError(
                "implausible alignment offset "
                f"{alignment.offset_sec:.3f}s for durations "
                f"{original_duration:.1f}s/{instrumental_duration:.1f}s"
            )
        return alignment
