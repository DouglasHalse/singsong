from singsong.instrumental import build_queries, rank_instrumentals
from singsong.models import SearchResult, SongInput


def original(title="Creep", artist="Radiohead", duration=239):
    return SongInput(
        video_id="origAAAAAAA",
        title=title,
        artist=artist,
        duration_sec=duration,
        thumbnail_url="x",
    )


def cand(video_id, title, duration=239, channel="Channel", view_count=0):
    return SearchResult(
        video_id=video_id,
        title=title,
        channel=channel,
        duration_sec=duration,
        thumbnail_url="x",
        view_count=view_count,
    )


def test_build_queries_are_unique_and_include_instrumental_intents():
    queries = build_queries("Radiohead", "Creep")
    assert queries[0] == "Radiohead Creep instrumental"
    assert "Creep backing track" in queries
    assert len(queries) == len(set(queries))
    no_artist = build_queries("", "Creep")
    assert all(not q.startswith(" ") and "Creep" in q for q in no_artist)


def test_rejects_original_cover_tutorial_and_plain_results():
    candidates = [
        cand("origAAAAAAA", "Radiohead - Creep (Instrumental)"),
        cand("coverCCCCCC", "Radiohead - Creep (guitar cover)"),
        cand("tutorialXXX", "Creep guitar tutorial"),
        cand("plainDDDDDD", "Radiohead - Creep (Official Video)"),
        cand("instEEEEEEE", "Radiohead - Creep (Instrumental)"),
    ]
    ranked = rank_instrumentals(original(), candidates)
    assert [c.video_id for c in ranked] == ["instEEEEEEE"]


def test_prefers_closer_duration_over_higher_keyword():
    candidates = [
        cand("instruAAAAA", "Creep Instrumental", duration=260),
        cand("karaokeBBBB", "Creep Karaoke Version", duration=239),
    ]
    ranked = rank_instrumentals(original(), candidates)
    assert ranked[0].video_id == "karaokeBBBB"


def test_duration_outlier_is_rejected():
    candidates = [cand("instruAAAAA", "Creep Instrumental", duration=400)]
    assert rank_instrumentals(original(), candidates) == []


def test_rejects_hint_only_unrelated_song():
    song = original(title="Flame", artist="Sundara Karma", duration=263)
    candidates = [cand("ymcaAAAAAAA", "Village People - YMCA (Karaoke Version)", duration=263)]
    assert rank_instrumentals(song, candidates) == []


def test_rejects_different_song_sharing_most_title_words():
    song = original(title="Welcome To Your Life", artist="Grouplove", duration=245)
    candidates = [
        cand(
            "simpleplanA",
            "CC Karaoke • Simple Plan • Welcome To My Life (CC) [Karaoke] [Instrumental Lyrics]",
            duration=218,
            view_count=467_000,
        )
    ]
    assert rank_instrumentals(song, candidates) == []


def test_rejects_partial_stem_backing_tracks():
    song = original(title="Jerk It Out", artist="Caesars Palace", duration=189)
    candidates = [
        cand("bassAAAAAAA", "Caesars - Jerk It Out (bass backing track)", duration=192),
        cand("guitarAAAAA", "Caesars - Jerk It Out (guitar only)", duration=189),
    ]
    assert rank_instrumentals(song, candidates) == []


def test_prefers_popular_credible_instrumental_over_low_view_fake():
    song = original(title="Jerk It Out", artist="Caesars Palace", duration=189)
    candidates = [
        cand(
            "fakeAAAAAAA",
            "Caesars - Jerk It Out (instrumental backing track)",
            duration=192,
            view_count=54,
        ),
        cand(
            "realBBBBBBB",
            "The Caesars - Jerk it out (INSTRUMENTAL - no vocals)",
            duration=197,
            view_count=246_000,
        ),
    ]
    ranked = rank_instrumentals(song, candidates)
    assert [c.video_id for c in ranked] == ["realBBBBBBB", "fakeAAAAAAA"]
