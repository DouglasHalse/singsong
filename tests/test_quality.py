import pytest

from singsong.models import Alignment, LyricLine, LyricsDoc, Playback, Tier
from singsong.quality import decide_quality, sanitize_lyrics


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


def test_verified_instrumental_uses_offset():
    a = Alignment(offset_sec=4.2, standard_score=12.5, duration_delta_sec=2.0)
    d = decide_quality(synced_doc(), 200, instrumental_video_id="instBBBBBBB", alignment=a)
    assert d.tier is Tier.INSTRUMENTAL_VERIFIED
    assert d.playback is Playback.INSTRUMENTAL
    assert d.instrumental_video_id == "instBBBBBBB"
    assert d.shift_sec == pytest.approx(4.2)


def test_moderate_score_is_unverified_and_keeps_offset():
    a = Alignment(offset_sec=4.2, standard_score=7.0, duration_delta_sec=2.0)
    d = decide_quality(synced_doc(), 200, instrumental_video_id="instBBBBBBB", alignment=a)
    assert d.tier is Tier.INSTRUMENTAL_UNVERIFIED
    assert d.shift_sec == pytest.approx(4.2)


def test_low_score_is_unverified_and_zeroes_offset():
    a = Alignment(offset_sec=4.2, standard_score=3.0, duration_delta_sec=2.0)
    d = decide_quality(synced_doc(), 200, instrumental_video_id="instBBBBBBB", alignment=a)
    assert d.tier is Tier.INSTRUMENTAL_UNVERIFIED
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
