from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class Tier(str, Enum):
    NO_LYRICS = "no_lyrics"
    PLAIN_LYRICS = "plain_lyrics"
    VOCAL_SYNCED = "vocal_synced"
    NEURAL_SYNCED = "neural_synced"
    INSTRUMENTAL_UNVERIFIED = "instrumental_unverified"
    INSTRUMENTAL_VERIFIED = "instrumental_verified"
    INSTRUMENTAL_GENERATED = "instrumental_generated"


class Phase(str, Enum):
    QUEUED = "queued"
    FINDING_LYRICS = "finding_lyrics"
    FINDING_INSTRUMENTAL = "finding_instrumental"
    SEPARATING_VOCALS = "separating_vocals"
    ALIGNING = "aligning"
    READY = "ready"


class Playback(str, Enum):
    ORIGINAL = "original"
    INSTRUMENTAL = "instrumental"
    GENERATED = "generated"


class LyricWord(BaseModel):
    text: str
    start_sec: float
    end_sec: float | None = None


class LyricLine(BaseModel):
    start_sec: float
    end_sec: float | None = None
    text: str
    words: list[LyricWord] | None = None


class LyricsDoc(BaseModel):
    source: str
    synced: bool
    lines: list[LyricLine] = Field(default_factory=list)
    plain_text: str | None = None
    duration_sec: float | None = None
    timing: Literal["line", "word", "syllable"] | None = None


class Alignment(BaseModel):
    offset_sec: float
    standard_score: float
    duration_delta_sec: float


class BackingSource(BaseModel):
    """The prepared instrumental backing kept while the original video plays."""

    playback: Playback
    tier: Tier
    instrumental_video_id: str | None = None
    instrumental_audio: str | None = None
    shift_sec: float = 0.0
    alignment: Alignment | None = None


class SearchResult(BaseModel):
    video_id: str = Field(pattern=r"^[A-Za-z0-9_-]{11}$")
    title: str
    channel: str
    duration_sec: int
    thumbnail_url: str
    view_count: int = 0
    channel_id: str = ""
    channel_is_verified: bool = False
    description: str = ""
    kind: Literal["song", "video"] = "video"


class SongInput(BaseModel):
    video_id: str = Field(pattern=r"^[A-Za-z0-9_-]{11}$")
    title: str = Field(min_length=1, max_length=300)
    artist: str = Field(min_length=1, max_length=200)
    duration_sec: int = Field(ge=1, le=4 * 60 * 60)
    thumbnail_url: str = Field(max_length=500)
    kind: Literal["song", "video"] = "video"


class PlayedSong(SongInput):
    singer: str = Field(default="", max_length=60)


class SongItem(SongInput):
    id: str
    singer: str = Field(default="", max_length=60)
    phase: Phase = Phase.QUEUED
    tier: Tier | None = None
    playback: Playback | None = None
    backing: BackingSource | None = None
    instrumental_video_id: str | None = None
    instrumental_audio: str | None = None
    shift_sec: float = 0.0
    lyrics: LyricsDoc | None = None
    alignment: Alignment | None = None
    skip_suggested: bool = False
    note: str | None = None
    progress: int = Field(default=0, ge=0, le=100)
    # Sub-state inside the preparing phase (e.g. "separate", "transcribe"); labels live in the UI.
    prep_stage: str | None = None
    prep_version: int | None = None


class RoomState(BaseModel):
    room_code: str
    # Bumped on every save so clients can drop snapshots that arrive out of order.
    revision: int = 0
    now_playing: SongItem | None = None
    queue: list[SongItem] = Field(default_factory=list)
    history: list[PlayedSong] = Field(default_factory=list)
    # Full ready snapshots of earlier songs (newest first) so the host's Back button can
    # replay one instantly with its prepared lyrics, backing and tier.
    played: list[SongItem] = Field(default_factory=list)
