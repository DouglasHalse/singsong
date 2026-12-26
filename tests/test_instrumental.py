import pytest

from singsong.instrumental import (
    build_queries,
    candidate_identity,
    explain_candidate,
    rank_instrumentals,
    song_identity,
)
from singsong.models import SearchResult, SongInput


def original(title="Creep", artist="Radiohead", duration=239):
    return SongInput(
        video_id="origAAAAAAA",
        title=title,
        artist=artist,
        duration_sec=duration,
        thumbnail_url="x",
    )


def cand(
    video_id,
    title,
    duration=239,
    channel="Channel",
    view_count=0,
    description="",
    verified=False,
):
    return SearchResult(
        video_id=video_id,
        title=title,
        channel=channel,
        duration_sec=duration,
        thumbnail_url="x",
        view_count=view_count,
        channel_is_verified=verified,
        description=description,
    )


def ids(ranked):
    return [c.video_id for c in ranked]


def test_build_queries_expand_variants_and_quote_artist_title():
    queries = build_queries("Radiohead", "Creep")
    assert queries[0] == "Radiohead Creep instrumental"
    assert '"Radiohead" "Creep" instrumental' in queries
    assert "Radiohead Creep karaoke" in queries
    assert "Radiohead Creep instrumental version" in queries
    assert "Radiohead Creep minus one" in queries
    assert "Creep instrumental" in queries
    assert "Creep karaoke" in queries
    assert "Creep backing track" in queries
    assert "Creep minus one" in queries
    assert "Creep off vocal" in queries
    assert len(queries) == 10
    assert len(queries) == len(set(queries))
    no_artist = build_queries("", "Creep")
    assert len(no_artist) == 5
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
    assert ids(ranked) == ["instEEEEEEE"]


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
            channel="CC Karaoke",
            verified=True,
        ),
        cand(
            "tearsfearAA",
            "Tears for Fears - Everybody Wants to Rule the World (Instrumental)",
            duration=247,
            view_count=374_000,
        ),
    ]
    assert rank_instrumentals(song, candidates) == []


def test_rejects_partial_stem_backing_tracks():
    song = original(title="Jerk It Out", artist="Caesars Palace", duration=189)
    candidates = [
        cand("bassAAAAAAA", "Caesars - Jerk It Out (bass backing track)", duration=192),
        cand("guitarAAAAA", "Caesars - Jerk It Out (guitar only)", duration=189),
        cand("vocalAAAAAA", "Caesars - Jerk It Out (vocals backing track)", duration=189),
        cand("drumsAAAAAA", "Caesars - Jerk It Out (drums backing track)", duration=189),
        cand("drumlessAAA", "Caesars - Jerk It Out (drumless)", duration=189),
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
    assert ids(ranked) == ["realBBBBBBB", "fakeAAAAAAA"]


def test_credits_are_not_required_title_tokens_but_match_the_artist():
    song = song_identity("Calvin Harris feat. Rihanna", "This Is What You Came For (feat. Rihanna)")
    assert song.artist_tokens == {"calvin", "harris"}
    assert song.artist_credit_tokens == {"rihanna"}
    assert "rihanna" not in song.title_tokens

    original_song = original(title="This Is What You Came For (feat. Rihanna)", artist="Calvin Harris feat. Rihanna", duration=224)
    candidates = [
        cand("withcreditA", "Calvin Harris - This Is What You Came For (Instrumental)", duration=224),
        cand("noartistAAA", "This Is What You Came For (Instrumental)", duration=224, channel="Karaoke Hits"),
        cand("wrongartAAA", "Taylor Swift - This Is What You Came For (Instrumental)", duration=224),
    ]
    assert ids(rank_instrumentals(original_song, candidates)) == ["withcreditA", "noartistAAA"]


def test_unicode_punctuation_official_noise_and_apostrophes_normalize():
    song = original(title="Déjà Vu", artist="Beyoncé", duration=240)
    candidates = [
        cand("unicodeAAAA", "BEYONCE - DEJA VU (Instrumental) [Official Audio]", duration=240),
    ]
    assert ids(rank_instrumentals(song, candidates)) == ["unicodeAAAA"]

    apostrophe_song = original(title="Don't Stop Believin'", artist="Journey", duration=250)
    candidates = [
        cand("apostropheA", "Journey - Dont Stop Believin (Instrumental)", duration=250),
    ]
    assert ids(rank_instrumentals(apostrophe_song, candidates)) == ["apostropheA"]


def test_meaningful_parenthetical_title_words_are_required():
    song = original(title="Snow (Hey Oh)", artist="Red Hot Chili Peppers", duration=335)
    candidates = [
        cand("shortAAAAAA", "Red Hot Chili Peppers - Snow (Instrumental)", duration=335),
        cand("fullAAAAAAA", "Red Hot Chili Peppers - Snow [Hey Oh] (Instrumental)", duration=335),
    ]
    assert ids(rank_instrumentals(song, candidates)) == ["fullAAAAAAA"]


def test_remix_song_requires_and_accepts_the_requested_remix():
    song = original(title="Flame (Roosevelt Remix)", artist="Sundara Karma", duration=263)
    candidates = [
        cand("origAAAAAAA", "Sundara Karma - Flame (Instrumental)", duration=263),
        cand("otherRemixA", "Sundara Karma - Flame (Gigamesh Remix) Instrumental", duration=263),
        cand("extendedAAA", "Sundara Karma - Flame (Roosevelt Remix) [Extended Mix] Instrumental", duration=263),
        cand("rooseveltAA", "Sundara Karma - Flame (Roosevelt Remix) [Instrumental]", duration=263),
    ]
    assert ids(rank_instrumentals(song, candidates)) == ["rooseveltAA"]


def test_plain_song_rejects_added_versions_but_keeps_neutral_mixes():
    candidates = [
        cand("instruAAAAA", "Radiohead - Creep (Instrumental Mix)", duration=239),
        cand("remixAAAAAA", "Radiohead - Creep (Roosevelt Remix) Instrumental", duration=239),
        cand("liveAAAAAAA", "Radiohead - Creep (Live) [Instrumental]", duration=239),
        cand("acousticAAA", "Radiohead - Creep (Acoustic Version) Instrumental", duration=239),
        cand("originalMix", "Radiohead - Creep (Original Mix) Instrumental", duration=239),
    ]
    assert ids(rank_instrumentals(original(), candidates)) == ["instruAAAAA", "originalMix"]


def test_slowed_nightcore_and_tribute_variants_rejected():
    candidates = [
        cand("slowedAAAAA", "Radiohead - Creep (Instrumental Slowed)", duration=239),
        cand("nightcoreAA", "Radiohead - Creep (Nightcore Instrumental)", duration=239),
        cand("tributeAAAA", "Radiohead Tribute - Creep (Instrumental)", duration=239),
    ]
    assert rank_instrumentals(original(), candidates) == []


def test_wrong_artist_credit_is_rejected_but_collaborators_pass():
    song = original(title="Tongue Tied", artist="Grouplove", duration=219)
    candidates = [
        cand("faberdriveA", "Faber Drive - Tongue Tied (HQ Instrumental)", duration=219),
        cand("shuraAAAAAA", "Shura - Tongue Tied (Instrumental)", duration=219),
        cand("karaokeAAAA", "Karaoke All Night - Tongue Tied (Instrumental)", duration=219, channel="Karaoke All Night"),
    ]
    assert ids(rank_instrumentals(song, candidates)) == ["karaokeAAAA"]

    shelter_song = original(title="Shelter", artist="Porter Robinson", duration=219)
    collaborators = [
        cand("collabAAAAA", "Porter Robinson & Madeon - Shelter (Instrumental)", duration=221),
        cand("birdyAAAAAA", "Birdy - Shelter (Instrumental)", duration=219),
    ]
    assert ids(rank_instrumentals(shelter_song, collaborators)) == ["collabAAAAA"]


def test_reversed_title_artist_order_is_recognized():
    song = original(title="Crossfire", artist="Stephen", duration=271)
    candidates = [
        cand("reversedAAA", "Crossfire - Stephen (Instrumental)", duration=271),
        cand("brandonAAAA", "Crossfire - Brandon Flowers (KARAOKE)", duration=271),
        cand("kruppsAAAAA", "Die Krupps - Crossfire ( instrumental )", duration=283),
    ]
    assert ids(rank_instrumentals(song, candidates)) == ["reversedAAA"]


def test_anonymous_karaoke_channel_without_artist_token_is_not_rejected():
    song = original(title="The Moss", artist="Cosmo Sheldrake", duration=243)
    candidates = [
        cand("anonymousAA", "The Moss Karaoke (Cosmo Sheldrake)", duration=242, channel="karaoke :D yippee"),
        cand("noartistAAA", "The Moss (Instrumental)", duration=242, channel="anon uploads"),
    ]
    assert ids(rank_instrumentals(song, candidates)) == ["anonymousAA", "noartistAAA"]


def test_other_artist_topic_channel_is_rejected_but_karaoke_topics_pass():
    song = original(title="Creep", artist="Radiohead", duration=239)
    candidates = [
        cand("stpAAAAAAAA", "Creep (Instrumental)", duration=239, channel="Stone Temple Pilots - Topic"),
        cand("rhcpAAAAAAA", "Creep (Instrumental)", duration=239, channel="Radiohead - Topic"),
    ]
    assert ids(rank_instrumentals(song, candidates)) == ["rhcpAAAAAAA"]

    jerk_song = original(title="Jerk It Out", artist="Caesars", duration=188)
    karaoke_topics = [
        cand("karaoketopA", "Jerk It Out (Karaoke Version)", duration=195, channel="The Karaoke Channel - Topic"),
        cand("popularAAAA", "Jerk It Out (Made Popular By Caesars) [Karaoke Version]", duration=201, channel="Release - Topic"),
    ]
    assert set(ids(rank_instrumentals(jerk_song, karaoke_topics))) == {"karaoketopA", "popularAAAA"}


def test_description_artist_field_rejects_a_foreign_singer():
    song = original(title="Tongue Tied", artist="Grouplove", duration=219)
    candidates = [
        cand(
            "faberdescAA",
            "Tongue Tied FABER DRIVE Karaoke",
            duration=205,
            channel="Tenshikun Karaoke",
            description="Song: Tongue Tied Artist: Faber Drive Official Video: x Cover By: Tenshikun Karaoke",
            view_count=95_155,
        ),
        cand(
            "masteredAAA",
            "Grouplove - Tongue Tied (Mastered Instrumental)",
            duration=219,
            channel="Absolute Instrumentals",
            description="Artist: Grouplove Song: Tongue Tied PRODUCER: Ryan Rabin",
        ),
    ]
    assert ids(rank_instrumentals(song, candidates)) == ["masteredAAA"]


def test_verified_channel_of_another_artist_is_rejected_without_title_evidence():
    song = original(title="Glow", artist="Attom", duration=240)
    candidates = [
        cand(
            "clarksonAAA",
            "Kelly Clarkson & Chris Stapleton - Glow (Karaoke Video)",
            duration=199,
            channel="Kelly Clarkson",
            verified=True,
        ),
        cand("unknownAAAA", "glow (Instrumental)", duration=240, channel="Random Uploader"),
    ]
    assert ids(rank_instrumentals(song, candidates)) == ["unknownAAAA"]

    karaoke_song = original(title="Tongue Tied", artist="Grouplove", duration=219)
    verified_karaoke = [
        cand("singkingAAA", "Grouplove - Tongue Tied (Karaoke Version)", duration=239, channel="Sing King", verified=True),
    ]
    assert ids(rank_instrumentals(karaoke_song, verified_karaoke)) == ["singkingAAA"]


def test_misspelled_artist_in_credit_slot_is_tolerated():
    song = original(title="Jerk It Out", artist="Caesars", duration=188)
    candidates = [
        cand("misspelledA", "Caesers Palace - Jerk It Out (instrumental)", duration=184),
        cand("unrelatedAA", "Distant Cousins - Jerk It Out (instrumental)", duration=184),
    ]
    assert ids(rank_instrumentals(song, candidates)) == ["misspelledA"]


def test_empty_or_missing_metadata_does_not_crash():
    assert song_identity("", "").title_tokens == frozenset()
    identity = candidate_identity(cand("emptyAAAAAA", ""))
    assert identity.title_tokens == frozenset()

    song = original()
    candidates = [
        cand("blankAAAAAA", "(Instrumental)", duration=239, channel="", description=""),
        cand("noduraAAAAA", "Radiohead - Creep (Instrumental)", duration=0, channel=""),
        cand("minimalAAAA", "Creep instrumental", duration=239, channel="", description="", view_count=0),
    ]
    ranked = rank_instrumentals(song, candidates)
    assert ids(ranked) == ["minimalAAAA"]

    assert rank_instrumentals(song, []) == []
    assert explain_candidate(cand("blankAAAAAA", "(Instrumental)"), song).score is None
    assert explain_candidate(cand("blankAAAAAA", "(Instrumental)"), song).reason.startswith("title_missing")


def test_identity_explains_rejections():
    song = original()
    reason = explain_candidate(cand("coverCCCCCC", "Radiohead - Creep (guitar cover)"), song).reason
    assert reason == "reject_term:cover"
    reason = explain_candidate(cand("plainDDDDDD", "Radiohead - Creep (Official Video)"), song).reason
    assert reason == "no_hint"
    reason = explain_candidate(cand("farAAAAAAAA", "Creep Instrumental", duration=400), song).reason
    assert reason == "duration_outlier"
    reason = explain_candidate(cand("halseyAAAAA", "Halsey - Colors (Official Instrumental)"), original(title="Colors", artist="Beck", duration=262)).reason
    assert reason == "artist_credit:halsey"


@pytest.mark.parametrize(
    "artist,title",
    [
        ("Grouplove", "Welcome To Your Life"),
        ("Caesars", "Jerk It Out"),
        ("Cosmo Sheldrake", "The Moss"),
        ("Sundara Karma", "Flame (Roosevelt Remix)"),
        ("B. Reith", "Old School"),
        ("Drifters Play", "Catherine: Full Body OST - YO!!!"),
    ],
)
def test_identity_parsing_is_stable_for_classic_shapes(artist, title):
    identity = song_identity(artist, title)
    assert identity.artist_tokens
    assert identity.title_tokens
