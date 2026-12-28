from singsong.metadata import (
    normalize_album,
    normalize_artist,
    normalize_title,
    parse_video_song,
    tokenize,
)


def test_normalize_artist_strips_channel_decorations():
    assert normalize_artist("Iggy Pop Official") == "Iggy Pop"
    assert normalize_artist("Iggy Pop - Official Artist Channel") == "Iggy Pop"
    assert normalize_artist("Iggy Pop Official Artist Channel") == "Iggy Pop"
    assert normalize_artist("Mori Calliope Ch. hololive") == "Mori Calliope"
    assert normalize_artist("Mori Calliope Ch. hololive English") == "Mori Calliope"
    assert normalize_artist("Mori Calliope hololive") == "Mori Calliope"
    assert normalize_artist("Queen - Topic") == "Queen"
    assert normalize_artist("AdeleVEVO") == "Adele"
    assert normalize_artist("Iggy Pop VEVO") == "Iggy Pop"


def test_normalize_artist_keeps_real_names():
    assert normalize_artist("Radiohead") == "Radiohead"
    assert normalize_artist("Official HIGE DANdism") == "Official HIGE DANdism"
    assert normalize_artist("Mori Calliope") == "Mori Calliope"
    assert normalize_artist("Off With Their Heads") == "Off With Their Heads"
    assert normalize_artist("  Iggy   Pop  ") == "Iggy Pop"
    assert normalize_artist("") == ""


def test_normalize_title_strips_video_noise():
    assert normalize_title("Private Hell") == "Private Hell"
    assert normalize_title("Off With Their Heads") == "Off With Their Heads"
    assert normalize_title("Creep (Official Video)") == "Creep"
    assert normalize_title("Ways to Go [OFFICIAL MUSIC VIDEO]") == "Ways to Go"
    assert normalize_title('"Ways to Go"') == "Ways to Go"
    assert normalize_title("Viva La Vida Official Audio") == "Viva La Vida"
    assert normalize_title("  Private   Hell  ") == "Private Hell"


def test_normalize_album_cleans_promo_suffixes_and_skips_junk():
    assert normalize_album("Skull Ring") == "Skull Ring"
    assert normalize_album("Skull Ring  (Flac)") == "Skull Ring"
    assert normalize_album("Skull Ring-ADVANCE") == "Skull Ring"
    assert normalize_album("Skull Ring [Virgin, 7243 5 80774 2 1]") == "Skull Ring"
    assert normalize_album("Off With Their Heads - Single") == "Off With Their Heads - Single"
    assert normalize_album("NA") == ""
    assert normalize_album(None) == ""


def test_tokenize_drops_punctuation_and_accents():
    assert tokenize("Off With Their Heads") == ["off", "with", "their", "heads"]
    assert tokenize("Mori Calliope / 森カリオペ") == ["mori", "calliope"]
    assert tokenize("Beyoncé") == ["beyonce"]
    assert tokenize("") == []


def test_parse_video_song_splits_artist_and_title_like_the_guest_page():
    assert parse_video_song("Sabrina Carpenter - Espresso (Official Video)", "Sabrina Carpenter") == (
        "Sabrina Carpenter",
        "Espresso",
    )
    assert parse_video_song("Espresso", "Sabrina Carpenter - Topic") == (
        "Sabrina Carpenter",
        "Espresso",
    )
    assert parse_video_song("Off With Their Heads - Calliope Mori", "Mori Calliope Ch. hololive") == (
        "Mori Calliope",
        "Off With Their Heads",
    )
    assert parse_video_song("Iggy Pop - Private Hell", "Iggy Pop Official") == (
        "Iggy Pop",
        "Private Hell",
    )
    assert parse_video_song("Lady Gaga, Bruno Mars - Die With A Smile", "Lady Gaga") == (
        "Lady Gaga, Bruno Mars",
        "Die With A Smile",
    )


def test_parse_video_song_keeps_version_brackets():
    artist, title = parse_video_song(
        "Sabrina Carpenter - Espresso (Live at Coachella 2026)", "Sabrina Carpenter"
    )
    assert (artist, title) == ("Sabrina Carpenter", "Espresso (Live at Coachella 2026)")
    artist, title = parse_video_song("Sabrina Carpenter - Espresso [Remix]", "Sabrina Carpenter")
    assert (artist, title) == ("Sabrina Carpenter", "Espresso [Remix]")
    assert parse_video_song("", "") == ("", "")
