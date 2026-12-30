"""Measure the web-lyrics research harness against the Jam-ALT lyrics benchmark.

    uv run python scripts/web_lyrics_probe.py --sweep   # offline acceptance-rule audit
    uv run python scripts/web_lyrics_probe.py --live    # run Genius research on every fixture song

--sweep scores each fixture song's stored Whisper transcript against its own reference
text (positives) and against the other 78 references (negatives) and prints how many
pairs the acceptance rule in singsong/web_lyrics.py accepts.
--live searches Genius for every fixture song and checks each accepted hit against the
song's reference text (false accept = accepted hit whose reference agreement fails).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if (ROOT / "singsong").is_dir() and str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from singsong.web_lyrics import WebLyricsResearcher, agreement, candidate_accepted  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "lyrics_benchmark" / "jam_alt_raw_whisper.json"


def transcript(song: dict) -> str:
    return " ".join(word[0] for word in song["words"])


def sweep(songs: list[dict]) -> int:
    positives = sum(
        1
        for song in songs
        if candidate_accepted(agreement(song["reference_text"], transcript(song)))
    )
    negatives = 0
    for index, song in enumerate(songs):
        text = transcript(song)
        for other_index, other in enumerate(songs):
            if index == other_index:
                continue
            if candidate_accepted(agreement(other["reference_text"], text)):
                negatives += 1
    print(f"positives accepted: {positives}/{len(songs)}")
    print(f"negatives accepted: {negatives}/{len(songs) * (len(songs) - 1)}")
    return 0 if negatives == 0 else 1


def live(songs: list[dict], *, limit: int) -> int:
    researcher = WebLyricsResearcher()
    accepted = 0
    false_accepts = 0
    try:
        for song in songs[:limit]:
            hit = researcher.research(song["artist"], song["title"], transcript(song))
            if hit is None:
                print(f"miss  {song['name']}")
                continue
            accepted += 1
            check = agreement(song["reference_text"], hit.text)
            agrees = candidate_accepted(check)
            false_accepts += 0 if agrees else 1
            print(
                f"{'ok   ' if agrees else 'WRONG'} {song['name']} -> {hit.url} "
                f"(transcript {hit.matched_words}w/{hit.matched_bigrams}b, "
                f"reference {check.matched_words}w recall {check.recall:.2f})"
            )
    finally:
        researcher.close()
    print(f"accepted: {accepted}, false accepts: {false_accepts}")
    return 0 if false_accepts == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sweep", action="store_true", help="offline acceptance-rule audit")
    parser.add_argument("--live", action="store_true", help="run the Genius research per fixture song")
    parser.add_argument("--limit", type=int, default=79)
    args = parser.parse_args()
    songs = json.loads(FIXTURE.read_text(encoding="utf-8"))["songs"]
    if args.sweep:
        return sweep(songs)
    if args.live:
        return live(songs, limit=args.limit)
    parser.error("pass --sweep or --live")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
