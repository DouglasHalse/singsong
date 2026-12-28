from __future__ import annotations

from dataclasses import dataclass

from .models import Alignment, LyricsDoc, Playback, Tier

PREP_VERSION = 14

# LyricsDoc.source of line timings inferred from a Whisper transcript of the song audio.
NEURAL_SYNC_SOURCE = "neural-sync"

MIN_VERIFIED_SCORE = 10.0
MAX_VERIFIED_DURATION_DELTA_SEC = 12.0
MAX_USABLE_DURATION_DELTA_SEC = 20.0
MIN_SYNCED_LINES = 8
MAX_LYRICS_DURATION_DELTA_SEC = 5.0


@dataclass(frozen=True)
class QualityDecision:
    tier: Tier
    playback: Playback
    instrumental_video_id: str | None
    shift_sec: float
    skip_suggested: bool
    instrumental_audio: str | None = None


def synced_lyrics_reliable(doc: LyricsDoc, original_duration_sec: int) -> bool:
    if not doc.synced or len(doc.lines) < MIN_SYNCED_LINES:
        return False
    if any(line.start_sec < 0 for line in doc.lines):
        return False
    if any(b.start_sec < a.start_sec for a, b in zip(doc.lines, doc.lines[1:])):
        return False
    if (
        doc.duration_sec is not None
        and abs(doc.duration_sec - original_duration_sec) > MAX_LYRICS_DURATION_DELTA_SEC
    ):
        return False
    if doc.lines[-1].start_sec > original_duration_sec + MAX_LYRICS_DURATION_DELTA_SEC:
        return False
    return True


def sanitize_lyrics(doc: LyricsDoc | None, original_duration_sec: int) -> LyricsDoc | None:
    """Never let a known-bad synced timeline reach the player."""
    if doc is None:
        return None
    if doc.synced and not synced_lyrics_reliable(doc, original_duration_sec):
        text = "\n".join(line.text for line in doc.lines if line.text.strip())
        if not text:
            return None
        return LyricsDoc(
            source=doc.source,
            synced=False,
            plain_text=text,
            duration_sec=doc.duration_sec,
        )
    return doc


def alignment_is_verified(alignment: Alignment) -> bool:
    return (
        alignment.standard_score >= MIN_VERIFIED_SCORE
        and abs(float(alignment.duration_delta_sec)) <= MAX_VERIFIED_DURATION_DELTA_SEC
    )


def generated_instrumental_decision(
    lyrics: LyricsDoc | None, instrumental_audio: str
) -> QualityDecision:
    """A vocal-removed instrumental is the song's own timeline (shift 0, no alignment)."""
    if lyrics is None:
        return QualityDecision(Tier.NO_LYRICS, Playback.ORIGINAL, None, 0.0, True)
    if not lyrics.synced:
        return QualityDecision(Tier.PLAIN_LYRICS, Playback.ORIGINAL, None, 0.0, False)
    return QualityDecision(
        Tier.INSTRUMENTAL_GENERATED, Playback.GENERATED, None, 0.0, False, instrumental_audio
    )


def unverified_instrumental_decision() -> QualityDecision:
    """A candidate exists but the app could not verify it (e.g. the vocal check could not run)."""
    return QualityDecision(Tier.INSTRUMENTAL_UNVERIFIED, Playback.ORIGINAL, None, 0.0, False)


def synced_lyrics_tier(doc: LyricsDoc) -> Tier:
    """Tier for a synced-lyrics doc playing over the original video."""
    return Tier.NEURAL_SYNCED if doc.source == NEURAL_SYNC_SOURCE else Tier.VOCAL_SYNCED


def decide_quality(
    lyrics: LyricsDoc | None,
    original_duration_sec: int,
    instrumental_video_id: str | None = None,
    alignment: Alignment | None = None,
) -> QualityDecision:
    if lyrics is None:
        return QualityDecision(Tier.NO_LYRICS, Playback.ORIGINAL, None, 0.0, True)
    if not lyrics.synced:
        return QualityDecision(Tier.PLAIN_LYRICS, Playback.ORIGINAL, None, 0.0, False)
    if not instrumental_video_id or alignment is None:
        return QualityDecision(synced_lyrics_tier(lyrics), Playback.ORIGINAL, None, 0.0, False)

    delta = abs(float(alignment.duration_delta_sec))
    if delta > MAX_USABLE_DURATION_DELTA_SEC:
        return QualityDecision(synced_lyrics_tier(lyrics), Playback.ORIGINAL, None, 0.0, False)

    if alignment_is_verified(alignment):
        return QualityDecision(
            Tier.INSTRUMENTAL_VERIFIED,
            Playback.INSTRUMENTAL,
            instrumental_video_id,
            float(alignment.offset_sec),
            False,
        )

    # A weak match may be another song: never auto-play the candidate; keep the
    # original video and synced lyrics, and record that an instrumental was found.
    return QualityDecision(Tier.INSTRUMENTAL_UNVERIFIED, Playback.ORIGINAL, None, 0.0, False)
