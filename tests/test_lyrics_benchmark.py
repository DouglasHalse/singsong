import json
from pathlib import Path

FIXTURE = (
    Path(__file__).parent / "fixtures" / "lyrics_benchmark" / "jam_alt_raw_whisper.json"
)


def test_jam_alt_fixture_has_diverse_verified_songs_and_raw_whisper():
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    songs = data["songs"]
    assert data["dataset"] == "Jam-ALT"
    assert data["source"] == "https://huggingface.co/datasets/jamendolyrics/jam-alt"
    assert data["citation"]
    assert len(songs) == 79
    assert {song["language"] for song in songs} == {"en", "de", "es", "fr"}
    assert len({song["genre"] for song in songs}) >= 10
    assert data["generated_with"]["whisper_model"] == "large-v3-turbo"
    for song in songs:
        assert song["artist"].strip() and song["title"].strip()
        assert song["reference_text"].strip()
        assert song["license_type"]
        assert song["detected_language"]
        assert song["duration_sec"] > 30
        assert song["raw_word_count"] == len(song["words"]) > 20
        assert song["raw_line_count"] == len(song["raw_lines"]) > 0
        assert all(
            isinstance(word[0], str) and word[0].strip() and len(word) == 3
            for word in song["words"]
        )
        assert all(word[1] <= word[2] for word in song["words"])
        assert "\n".join(song["raw_lines"]) != song["reference_text"]
