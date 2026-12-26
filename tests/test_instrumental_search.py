"""Offline regression fixtures for instrumental search ranking (card T20).

tests/fixtures/instrumental_search/<video_id>.json records YouTube search metadata
(flat search fields only, no audio or lyrics) for the 37 songs of
tests/fixtures/lyrics_testset.json plus the known hard cases, annotated with manual
review labels. These tests rank the recorded results deterministically, without
touching the network.
"""
import json
from pathlib import Path

import pytest

from singsong.instrumental import build_queries, rank_instrumentals
from singsong.models import SearchResult, SongInput

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "instrumental_search"
MANIFEST = json.loads((FIXTURE_DIR / "manifest.json").read_text(encoding="utf-8"))
SONG_IDS = sorted(MANIFEST["songs"])
FIXTURES = [
    json.loads((FIXTURE_DIR / MANIFEST["songs"][vid]).read_text(encoding="utf-8"))
    for vid in SONG_IDS
]
BY_ID = {fx["song"]["video_id"]: fx for fx in FIXTURES}
HARD_CASE_IDS = {"ng8cDzyktEY", "w869Avr_fXI"}


def song_input(fx):
    song = fx["song"]
    return SongInput(
        video_id=song["video_id"],
        title=song["title"],
        artist=song["artist"],
        duration_sec=song["duration_sec"],
        thumbnail_url=f"https://i.ytimg.com/vi/{song['video_id']}/mqdefault.jpg",
    )


def to_result(row):
    return SearchResult(
        video_id=row["video_id"],
        title=row["title"],
        channel=row["channel"],
        duration_sec=row["duration_sec"],
        thumbnail_url="x",
        view_count=row["view_count"],
        channel_id=row["channel_id"],
        channel_is_verified=row["channel_is_verified"],
        description=row["description"],
    )


def recorded_candidates(fx):
    by_query = {row["query"]: row["results"] for row in fx["queries"]}
    seen: dict[str, SearchResult] = {}
    for query in build_queries(fx["song"]["artist"], fx["song"]["title"]):
        for row in by_query.get(query, [])[: fx["results_per_query"]]:
            if row["duration_sec"] < 30:
                continue
            seen.setdefault(row["video_id"], to_result(row))
    return list(seen.values())


def ranked_ids(fx):
    return [c.video_id for c in rank_instrumentals(song_input(fx), recorded_candidates(fx))]


def _label_sets(fx):
    expect = fx["expect"]
    return (
        set(expect["genuine"]),
        set(expect["vocal_upload"]),
        set(expect["wrong"]),
    )


def test_manifest_covers_testset_and_hard_cases():
    testset = json.loads((FIXTURE_DIR.parent / "lyrics_testset.json").read_text(encoding="utf-8"))
    testset_ids = {row["video_id"] for row in testset["songs"]}
    assert len(SONG_IDS) == 39
    assert testset_ids <= set(SONG_IDS)
    assert set(SONG_IDS) - testset_ids == HARD_CASE_IDS
    assert MANIFEST["results_per_query"] == 8
    for fx in FIXTURES:
        assert fx["version"] == 1
        queries = [row["query"] for row in fx["queries"]]
        assert queries == build_queries(fx["song"]["artist"], fx["song"]["title"])
        assert all(len(row["results"]) <= 8 for row in fx["queries"])
        assert any(row["results"] for row in fx["queries"]), f"{fx['song']['video_id']}: no search results recorded"


def test_fixture_labels_are_consistent():
    for fx in FIXTURES:
        expect = fx["expect"]
        genuine, vocal, wrong = _label_sets(fx)
        vid = fx["song"]["video_id"]
        assert not (genuine & wrong), vid
        assert not (vocal & (genuine | wrong)), vid
        if expect["verified_candidate"]:
            assert expect["verified_candidate"] in genuine, vid
        known = {row["video_id"] for q in fx["queries"] for row in q["results"]}
        for cid in genuine | vocal | wrong | set(expect["never_shortlist"]) | set(expect["ranked"]):
            assert cid in known, f"{vid}: {cid} is not in the recorded results"
        ranked = set(expect["ranked"])
        assert ranked <= genuine | vocal | wrong, vid
        assert not (ranked & set(expect["never_shortlist"])), vid
        assert set(expect["leaked"]) == ranked & (vocal | wrong), vid
        assert expect["review_instrumental_available"] == bool(genuine), vid


@pytest.mark.parametrize("fx", FIXTURES, ids=lambda fx: fx["song"]["video_id"])
def test_recorded_searches_rank_to_expected_shortlist(fx):
    assert ranked_ids(fx) == fx["expect"]["ranked"]


@pytest.mark.parametrize(
    "fx",
    [fx for fx in FIXTURES if fx["expect"]["verified_candidate"]],
    ids=lambda fx: fx["song"]["video_id"],
)
def test_verified_candidates_stay_in_the_top_six(fx):
    top6 = ranked_ids(fx)[:6]
    assert fx["expect"]["verified_candidate"] in top6


def test_welcome_to_your_life_wrong_song_candidates_never_rank():
    fx = BY_ID["ng8cDzyktEY"]
    assert ranked_ids(fx) == []
    for wrong_id in ("_IFjam3qu-I", "p6mflH0MWt0"):
        assert wrong_id in fx["expect"]["never_shortlist"]
        assert wrong_id not in fx["expect"]["ranked"]


def test_jerk_it_out_keeps_genuine_instrumentals_ahead_of_stems_and_vocal_uploads():
    fx = BY_ID["w869Avr_fXI"]
    ranked = ranked_ids(fx)
    assert ranked[0] == "6P83Ignwdck"
    for stem_id in ("MKYEYKYWRaM", "ZW_47TT_q-k", "UZPc5NeN5mQ", "AVSPtkwMKW0"):
        assert stem_id in fx["expect"]["never_shortlist"]
        assert stem_id not in ranked
    assert "XOB0r6n_rEg" in fx["expect"]["vocal_upload"]
    assert "jt2xsFVXkmE" in fx["expect"]["genuine"] and "jt2xsFVXkmE" in ranked[:6]


def test_from_nowhere_remix_instrumentals_are_discovered():
    fx = BY_ID["6Fna2ZMO9VA"]
    ranked = ranked_ids(fx)[:6]
    assert len(ranked) == 5
    assert set(ranked) == set(fx["expect"]["genuine"])
    assert fx["expect"]["testset_instrumental_available"] is False
    assert fx["expect"]["review_instrumental_available"] is True


def test_fixture_metrics_match_recorded_baseline_and_new():
    computed = {
        "admitted": 0, "empty_top6": 0, "top6_clean": 0, "top6_genuine": 0,
        "top6_wrong": 0, "verified_top6": 0, "want_verified": 0, "wrong_leaked_any": 0,
        "negative_clean_top6": 0, "negative_empty_top6": 0, "negative_top6_wrong": 0,
    }
    for fx in FIXTURES:
        expect = fx["expect"]
        genuine, vocal, wrong = _label_sets(fx)
        bad = vocal | wrong
        top6 = expect["ranked"][:6]
        bad_top6 = [cid for cid in top6 if cid in bad]
        computed["admitted"] += len(expect["ranked"])
        computed["empty_top6"] += 1 if not top6 else 0
        computed["top6_clean"] += 1 if not bad_top6 else 0
        computed["top6_genuine"] += len([cid for cid in top6 if cid in genuine])
        computed["top6_wrong"] += len(bad_top6)
        computed["want_verified"] += 1 if expect["verified_candidate"] else 0
        computed["verified_top6"] += 1 if expect["verified_candidate"] in top6 else 0
        computed["wrong_leaked_any"] += len([cid for cid in expect["ranked"] if cid in bad])
        if fx["kind"] == "testset" and not expect["testset_instrumental_available"] or fx["song"]["video_id"] == "ng8cDzyktEY":
            computed["negative_clean_top6"] += 1 if not bad_top6 else 0
            computed["negative_empty_top6"] += 1 if not top6 else 0
            computed["negative_top6_wrong"] += len(bad_top6)

    new = MANIFEST["metrics"]["new"]
    baseline = MANIFEST["metrics"]["baseline"]
    assert computed == {key: new[key] for key in computed}
    assert computed["verified_top6"] == computed["want_verified"] == 12
    assert new["top6_wrong"] < baseline["top6_wrong"]
    assert new["negative_clean_top6"] > baseline["negative_clean_top6"]
    assert new["wrong_leaked_any"] < baseline["wrong_leaked_any"]
    assert new["testset_positive_clean_top6"] > baseline["testset_positive_clean_top6"]
