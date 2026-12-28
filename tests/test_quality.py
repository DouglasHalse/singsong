import pytest

from singsong.models import Alignment, LyricLine, LyricsDoc, LyricWord, Playback, Tier
from singsong.quality import (
    PREP_VERSION,
    decide_quality,
    generated_instrumental_decision,
    sanitize_lyrics,
    unverified_instrumental_decision,
)


def synced_doc(*, lines=10, duration=200.0, spacing=10.0, source="test"):
    return LyricsDoc(
        source=source,
        synced=True,
        duration_sec=duration,
        lines=[
            LyricLine(
                start_sec=5.0 + i * spacing,
                end_sec=5.0 + i * spacing + 4.0,
                text=f"line {i}",
            )
            for i in range(lines)
        ],
    )


def test_no_lyrics_is_skip_suggested():
    d = decide_quality(None, 200)
    assert d.tier is Tier.NO_LYRICS
    assert d.playback is Playback.ORIGINAL
    assert d.skip_suggested is True
    assert d.shift_sec == 0.0


def test_plain_lyrics_use_original():
    doc = LyricsDoc(source="lrclib", synced=False, plain_text="hello\nworld")
    d = decide_quality(doc, 200)
    assert d.tier is Tier.PLAIN_LYRICS
    assert d.playback is Playback.ORIGINAL
    assert d.skip_suggested is False


def test_synced_without_instrumental_is_vocal_synced():
    d = decide_quality(synced_doc(), 200)
    assert d.tier is Tier.VOCAL_SYNCED
    assert d.playback is Playback.ORIGINAL
    assert d.shift_sec == 0.0


def test_neural_synced_lyrics_without_instrumental_get_their_own_tier():
    d = decide_quality(synced_doc(source="neural-sync"), 200)
    assert d.tier is Tier.NEURAL_SYNCED
    assert d.playback is Playback.ORIGINAL
    assert d.shift_sec == 0.0


def test_neural_synced_lyrics_with_unverified_instrumental_keep_the_unverified_tier():
    a = Alignment(offset_sec=4.2, standard_score=3.0, duration_delta_sec=2.0)
    d = decide_quality(
        synced_doc(source="neural-sync"), 200, instrumental_video_id="instBBBBBBB", alignment=a
    )
    assert d.tier is Tier.INSTRUMENTAL_UNVERIFIED
    assert d.playback is Playback.ORIGINAL


def test_verified_instrumental_uses_offset():
    a = Alignment(offset_sec=4.2, standard_score=12.5, duration_delta_sec=2.0)
    d = decide_quality(synced_doc(), 200, instrumental_video_id="instBBBBBBB", alignment=a)
    assert d.tier is Tier.INSTRUMENTAL_VERIFIED
    assert d.playback is Playback.INSTRUMENTAL
    assert d.instrumental_video_id == "instBBBBBBB"
    assert d.shift_sec == pytest.approx(4.2)


def test_prep_version_bumped_for_safe_fallback():
    assert PREP_VERSION == 14


def test_unverified_instrumental_decision_plays_original():
    d = unverified_instrumental_decision()
    assert d.tier is Tier.INSTRUMENTAL_UNVERIFIED
    assert d.playback is Playback.ORIGINAL
    assert d.instrumental_video_id is None
    assert d.shift_sec == 0.0
    assert d.skip_suggested is False


def test_moderate_score_falls_back_to_original():
    a = Alignment(offset_sec=4.2, standard_score=7.0, duration_delta_sec=2.0)
    d = decide_quality(synced_doc(), 200, instrumental_video_id="instBBBBBBB", alignment=a)
    assert d.tier is Tier.INSTRUMENTAL_UNVERIFIED
    assert d.playback is Playback.ORIGINAL
    assert d.instrumental_video_id is None
    assert d.shift_sec == 0.0
    assert d.skip_suggested is False


def test_low_score_falls_back_to_original():
    a = Alignment(offset_sec=4.2, standard_score=3.0, duration_delta_sec=2.0)
    d = decide_quality(synced_doc(), 200, instrumental_video_id="instBBBBBBB", alignment=a)
    assert d.tier is Tier.INSTRUMENTAL_UNVERIFIED
    assert d.playback is Playback.ORIGINAL
    assert d.instrumental_video_id is None
    assert d.shift_sec == 0.0


def test_verified_score_with_long_duration_delta_falls_back_to_original():
    a = Alignment(offset_sec=4.2, standard_score=12.0, duration_delta_sec=15.0)
    d = decide_quality(synced_doc(), 200, instrumental_video_id="instBBBBBBB", alignment=a)
    assert d.tier is Tier.INSTRUMENTAL_UNVERIFIED
    assert d.playback is Playback.ORIGINAL
    assert d.instrumental_video_id is None
    assert d.shift_sec == 0.0


def test_long_duration_delta_falls_back_to_original():
    a = Alignment(offset_sec=4.2, standard_score=20.0, duration_delta_sec=25.0)
    d = decide_quality(synced_doc(), 200, instrumental_video_id="instBBBBBBB", alignment=a)
    assert d.tier is Tier.VOCAL_SYNCED
    assert d.playback is Playback.ORIGINAL
    assert d.instrumental_video_id is None


@pytest.mark.parametrize(
    "doc",
    [
        synced_doc(lines=7),
        synced_doc(duration=215.0),
        synced_doc(lines=10, spacing=30.0),
    ],
)
def test_unreliable_synced_lyrics_become_plain(doc):
    out = sanitize_lyrics(doc, 200)
    assert out is not None and out.synced is False
    assert "line 0" in (out.plain_text or "")
    assert decide_quality(out, 200).tier is Tier.PLAIN_LYRICS


def test_sanitize_lyrics_keeps_word_timing_for_reliable_docs():
    lines = [
        LyricLine(
            start_sec=5.0 + i * 10.0,
            end_sec=9.0 + i * 10.0,
            text=f"line {i}",
            words=[
                LyricWord(text="line ", start_sec=5.0 + i * 10.0),
                LyricWord(text=str(i), start_sec=7.0 + i * 10.0),
            ],
        )
        for i in range(10)
    ]
    doc = LyricsDoc(source="lrclib", synced=True, duration_sec=200.0, lines=lines, timing="word")
    sanitized = sanitize_lyrics(doc, 200)
    assert sanitized is doc
    d = decide_quality(sanitized, 200)
    assert d.tier is Tier.VOCAL_SYNCED
    # Tiers are unchanged: a word-timed doc with an unreliable timeline still falls back.
    bad = doc.model_copy(update={"duration_sec": 260.0})
    plain = sanitize_lyrics(bad, 200)
    assert plain is not None and plain.synced is False and plain.timing is None


def test_generated_instrumental_uses_generated_playback_with_no_shift():
    doc = synced_doc()
    decision = generated_instrumental_decision(doc, "/media/backing/vidAAAAAAA.mp3")
    assert decision.tier is Tier.INSTRUMENTAL_GENERATED
    assert decision.playback is Playback.GENERATED
    assert decision.instrumental_video_id is None
    assert decision.instrumental_audio == "/media/backing/vidAAAAAAA.mp3"
    assert decision.shift_sec == 0.0
    assert decision.skip_suggested is False


def test_generated_instrumental_without_lyrics_falls_back_to_original_playback():
    assert generated_instrumental_decision(None, "/media/backing/x.mp3").tier is Tier.NO_LYRICS
    assert generated_instrumental_decision(None, "/media/backing/x.mp3").skip_suggested is True
    plain = LyricsDoc(source="lrclib", synced=False, plain_text="hello")
    decision = generated_instrumental_decision(plain, "/media/backing/x.mp3")
    assert decision.tier is Tier.PLAIN_LYRICS
    assert decision.playback is Playback.ORIGINAL
    assert decision.instrumental_audio is None
