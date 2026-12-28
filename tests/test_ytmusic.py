import copy
import json
from pathlib import Path

import httpx
import pytest

from singsong import ytmusic
from singsong.models import SearchResult
from singsong.ytmusic import (
    SONGS_FILTER,
    YouTubeMusicError,
    YouTubeMusicGateway,
    match_official_audio,
    merge_search_results,
    parse_duration_text,
    parse_plays_text,
    parse_songs_payload,
    song_matches_query,
)

FIXTURE = Path(__file__).parent / "fixtures" / "ytmusic" / "songs_search.json"
PAYLOAD = json.loads(FIXTURE.read_text(encoding="utf-8"))
SONGS = parse_songs_payload(PAYLOAD)
ESPRESSO, SLOWED, DUET = SONGS


def video(video_id, title, channel, duration):
    return SearchResult(
        video_id=video_id,
        title=title,
        channel=channel,
        duration_sec=duration,
        thumbnail_url=f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg",
    )


def song(video_id, title, channel, duration, views=0):
    return SearchResult(
        video_id=video_id,
        title=title,
        channel=channel,
        duration_sec=duration,
        thumbnail_url=f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg",
        view_count=views,
        kind="song",
    )


def test_recorded_songs_payload_parses_title_artist_duration_and_plays():
    assert [row.video_id for row in SONGS] == ["kIft-LUHHVA", "VlxkgR5b2Qc", "DlFXDl_ROAM"]
    assert (ESPRESSO.title, ESPRESSO.channel, ESPRESSO.duration_sec) == (
        "Espresso",
        "Sabrina Carpenter",
        176,
    )
    assert ESPRESSO.kind == "song"
    assert ESPRESSO.view_count == 1_700_000_000
    assert ESPRESSO.channel_id == "UCz51ZodJbYUNfkdPHOjJKKw"
    assert ESPRESSO.thumbnail_url == "https://i.ytimg.com/vi/kIft-LUHHVA/mqdefault.jpg"
    assert (SLOWED.title, SLOWED.duration_sec) == ("Espresso (slowed)", 193)
    assert (DUET.title, DUET.channel, DUET.duration_sec) == (
        "Die With A Smile",
        "Lady Gaga & Bruno Mars",
        252,
    )


def test_unplayable_or_incomplete_rows_are_skipped():
    renderer = PAYLOAD["contents"]["twoColumnSearchResultsRenderer"]["primaryContents"][
        "sectionListRenderer"
    ]["contents"][0]["itemSectionRenderer"]["contents"][0]["musicResponsiveListItemRenderer"]

    disabled = copy.deepcopy(renderer)
    del disabled["overlay"]["musicItemThumbnailOverlayRenderer"]["content"][
        "musicPlayButtonRenderer"
    ]["playNavigationEndpoint"]
    payload = {
        "contents": [
            {"musicResponsiveListItemRenderer": disabled},
            {"musicResponsiveListItemRenderer": renderer},
        ]
    }
    assert [row.video_id for row in parse_songs_payload(payload)] == ["kIft-LUHHVA"]

    no_duration = copy.deepcopy(renderer)
    runs = no_duration["flexColumns"][1]["musicResponsiveListItemFlexColumnRenderer"]["text"][
        "runs"
    ]
    no_duration["flexColumns"][1]["musicResponsiveListItemFlexColumnRenderer"]["text"]["runs"] = [
        run for run in runs if ":" not in str(run.get("text"))
    ]
    assert parse_songs_payload({"musicResponsiveListItemRenderer": no_duration}) == []


def test_duration_and_plays_text_parsing():
    assert parse_duration_text("2:56") == 176
    assert parse_duration_text("1:02:03") == 3723
    assert parse_duration_text("0:45") == 45
    assert parse_duration_text("soon") is None
    assert parse_plays_text("1.7B plays") == 1_700_000_000
    assert parse_plays_text("503M plays") == 503_000_000
    assert parse_plays_text("296 plays") == 296
    assert parse_plays_text("") == 0


def test_search_songs_posts_the_songs_filter(monkeypatch):
    calls = []

    def fake_post(url, *, json=None, headers=None, timeout=None):
        calls.append((url, json, headers, timeout))
        return httpx.Response(200, request=httpx.Request("POST", url), content=json_bytes())

    monkeypatch.setattr(ytmusic.httpx, "post", fake_post)
    rows = YouTubeMusicGateway(timeout_sec=3.0).search_songs("Espresso Sabrina Carpenter", 2)
    assert [row.video_id for row in rows] == ["kIft-LUHHVA", "VlxkgR5b2Qc"]
    url, payload, headers, timeout = calls[0]
    assert url == "https://music.youtube.com/youtubei/v1/search?prettyPrint=false"
    assert payload["params"] == SONGS_FILTER
    assert payload["query"] == "Espresso Sabrina Carpenter"
    assert payload["context"]["client"]["clientName"] == "WEB_REMIX"
    assert headers["Origin"] == "https://music.youtube.com"
    assert timeout == 3.0


def json_bytes():
    return FIXTURE.read_bytes()


def test_search_songs_raises_on_transport_errors(monkeypatch):
    def fake_post(*args, **kwargs):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(ytmusic.httpx, "post", fake_post)
    with pytest.raises(YouTubeMusicError):
        YouTubeMusicGateway().search_songs("anything")


def test_song_rows_must_cover_the_query_and_not_add_a_version():
    assert song_matches_query(ESPRESSO, "Espresso Sabrina Carpenter")
    assert song_matches_query(ESPRESSO, "espresso")
    assert song_matches_query(ESPRESSO, "espresso sabrina carpenter lyrics")
    assert song_matches_query(ESPRESSO, "espresso official music video")
    assert not song_matches_query(ESPRESSO, "Sabrina Carpenter Taste")
    assert not song_matches_query(ESPRESSO, "Aiden Grimshaw Curtains Up unreleased")
    # Version rows only show when the guest asked for that version.
    assert not song_matches_query(SLOWED, "Espresso Sabrina Carpenter")
    assert song_matches_query(SLOWED, "espresso slowed")
    assert song_matches_query(DUET, "Die With A Smile Lady Gaga Bruno Mars")


def test_song_row_query_match_allows_one_letter_misspellings_and_cjk():
    assert song_matches_query(ESPRESSO, "espresso sabrina carpinter")
    cjk = song("cjkAAAAAAA1", "夜に駆ける", "YOASOBI", 261)
    assert song_matches_query(cjk, "夜に駆ける")
    assert not song_matches_query(cjk, "夜壊")


def test_official_audio_matches_the_same_recording_only():
    def match(artist, title, duration):
        return match_official_audio(artist, title, duration, SONGS)

    assert match("Sabrina Carpenter", "Espresso", 201) is ESPRESSO
    assert match("Sabrina Carpenter", "Espresso", 175) is ESPRESSO
    assert match("Lady Gaga & Bruno Mars", "Die With A Smile", 262) is DUET
    assert match("Lady Gaga", "Die With A Smile", 262) is DUET
    assert match("Sabrina Carpenter", "Espresso (Live at Coachella 2026)", 296) is None
    assert match("Sabrina Carpenter", "Espresso (slowed)", 193) is None
    assert match("Sabrina Carpenter", "Espresso (Cover)", 176) is None
    assert match("Cromagnum Dan", "Espresso", 177) is None
    assert match("Someone Else", "Espresso", 176) is None
    assert match("Sabrina Carpenter", "Taste", 158) is None
    assert match("Sabrina Carpenter", "Espresso", 400) is None
    assert match("", "Espresso", 176) is None


def test_live_official_audio_matches_a_live_request():
    live_song = song("liveAAAAAAA", "Die With A Smile (Live in Las Vegas)", "Lady Gaga & Bruno Mars", 281)
    hit = match_official_audio("Lady Gaga & Bruno Mars", "Die With A Smile (Live)", 281, [live_song])
    assert hit is live_song
    assert match_official_audio("Lady Gaga & Bruno Mars", "Die With A Smile (Live)", 281, [DUET]) is None


def test_merge_lists_songs_first_and_collapses_video_editions_of_the_same_song():
    videos = [
        video("eVli-tstM5E", "Sabrina Carpenter - Espresso", "Sabrina Carpenter", 201),
        video("4h0a1NCeC14", "Sabrina Carpenter - Espresso", "LatinHype", 176),
        video("HsgqOpO20mU", "Sabrina Carpenter - Espresso (Lyrics)", "7clouds TikTok", 176),
        video("51zjlMhdSTE", "Sabrina Carpenter - Espresso (Official Audio)", "Sabrina Carpenter", 176),
        video("nrvQl4Nfqfc", "Sabrina Carpenter - Espresso - Live at Coachella 2026", "Sabrina Carpenter", 182),
        video("dJa-R_Pdyo0", "Sabrina Carpenter - Espresso (Karaoke Version)", "Sing King", 190),
        video("fJQsKTbo6j8", "Sabrina Carpenter: Espresso | The Tonight Show", "The Tonight Show", 212),
    ]
    merged = merge_search_results("Espresso Sabrina Carpenter", SONGS, videos)
    assert [(row.kind, row.video_id) for row in merged] == [
        ("song", "kIft-LUHHVA"),
        ("video", "nrvQl4Nfqfc"),
        ("video", "dJa-R_Pdyo0"),
        ("video", "fJQsKTbo6j8"),
    ]


def test_merge_keeps_plain_videos_when_no_song_matches():
    videos = [
        video("origAAAAAAA", "Radiohead - Creep", "Radiohead", 239),
        video("origBBBBBBB", "Radiohead - Creep (Live)", "Radiohead", 280),
    ]
    assert merge_search_results("Creep Radiohead", [], videos) == videos
    # A song row for another song does not swallow or reorder the videos.
    assert merge_search_results("Creep Radiohead", SONGS, videos) == videos


def test_merge_dedupes_video_ids_and_respects_the_limit():
    videos = [video("origAAAAAAA", "Radiohead - Creep", "Radiohead", 239)] * 2 + [
        video(f"orig{i:07d}", f"Other Song {i}", "Someone", 200) for i in range(10)
    ]
    merged = merge_search_results("Creep Radiohead", [], videos, limit=4)
    assert [row.video_id for row in merged] == [
        "origAAAAAAA",
        "orig0000000",
        "orig0000001",
        "orig0000002",
    ]


def test_merge_caps_song_rows_and_backfills_with_videos():
    songs = [
        song(f"son{i:08d}", "Creep", "Radiohead", 239, views=100 - i) for i in range(7)
    ]
    videos = [video("origAAAAAAA", "Radiohead - Creep (Live)", "Radiohead", 280)]
    merged = merge_search_results("Creep Radiohead", songs, videos, limit=8, max_songs=5)
    assert [row.kind for row in merged] == ["song"] * 5 + ["video"]


def test_merge_ignores_song_rows_that_do_not_answer_the_query():
    songs = [song(f"son{i:08d}", "Taste", "Sabrina Carpenter", 158) for i in range(3)]
    videos = [video("eVli-tstM5E", "Sabrina Carpenter - Espresso (Official Video)", "Sabrina Carpenter", 201)]
    merged = merge_search_results("Espresso Sabrina Carpenter", songs, videos)
    assert [(row.kind, row.video_id) for row in merged] == [("video", "eVli-tstM5E")]
