"""Measure how well transcript/lyrics content-word agreement identifies a wrong-lyrics doc.

Uses the raw Whisper transcripts stored in the Jam-ALT fixture as stand-ins for a song's
transcript and each song's verified reference lyrics as the served doc: same song pairs are
positives, transcript-vs-another-song pairs are negatives. Prints the matched-word, bigram
and recall distributions and the threshold sweep (matched >= k AND recall >= r).

    uv run python scripts/lyrics_agreement_probe.py
"""

from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if (ROOT / "singsong").is_dir() and str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from singsong.vocal_detect import (  # noqa: E402
    MIN_MATCHED_LYRIC_BIGRAMS,
    MIN_MATCHED_LYRIC_WORDS,
    _content_words,
    analyze_transcript,
    normalize_tokens,
)

FIXTURE = ROOT / "tests" / "fixtures" / "lyrics_benchmark" / "jam_alt_raw_whisper.json"


def score(transcript: str, reference: str) -> dict:
    result = analyze_transcript(transcript, reference.splitlines())
    vocab = set(_content_words(normalize_tokens(reference)))
    content = set(_content_words(normalize_tokens(transcript)))
    return {
        "matched_words": result.matched_words,
        "matched_bigrams": result.matched_bigrams,
        "vocab": len(vocab),
        "recall": result.matched_words / len(vocab) if vocab else 0.0,
        "precision": result.matched_words / len(content) if content else 0.0,
    }


def summarize(name: str, rows: list[dict]) -> None:
    words = sorted(r["matched_words"] for r in rows)
    recall = sorted(r["recall"] for r in rows)
    gated = sum(
        1
        for r in rows
        if r["matched_words"] >= MIN_MATCHED_LYRIC_WORDS
        or r["matched_bigrams"] >= MIN_MATCHED_LYRIC_BIGRAMS
    )
    print(f"{name}: n={len(rows)}")
    print(
        f"  matched_words: min={words[0]} p25={words[len(words)//4]} median={statistics.median(words)} "
        f"p75={words[3*len(words)//4]} p95={words[int(len(words)*0.95)]} max={words[-1]}"
    )
    print(f"  recall: min={recall[0]:.3f} p05={recall[int(len(recall)*0.05)]:.3f} median={statistics.median(recall):.3f} max={recall[-1]:.3f}")
    print(
        f"  vocal-gate verdict (>= {MIN_MATCHED_LYRIC_WORDS} words or >= {MIN_MATCHED_LYRIC_BIGRAMS} bigrams): "
        f"{gated}/{len(rows)} ({gated/len(rows):.1%})"
    )


def main() -> None:
    songs = json.loads(FIXTURE.read_text(encoding="utf-8"))["songs"]
    transcripts = [" ".join(song["raw_lines"]) for song in songs]
    references = [song["reference_text"] for song in songs]
    langs = [song["language"] for song in songs]
    positives = [score(t, r) for t, r in zip(transcripts, references)]
    negatives = [
        score(t, r)
        for i, t in enumerate(transcripts)
        for j, r in enumerate(references)
        if i != j
    ]
    same_language = [
        score(transcripts[i], references[j])
        for i in range(len(songs))
        for j in range(len(songs))
        if i != j and langs[i] == langs[j]
    ]

    print(f"songs: {len(songs)} languages: { {lang: langs.count(lang) for lang in sorted(set(langs))} }")
    summarize("POSITIVES (own transcript vs own reference)", positives)
    summarize("NEGATIVES (other song, all languages)", negatives)
    summarize("NEGATIVES (other song, same language)", same_language)

    print("\nThreshold sweep: matched_words >= k AND recall >= r")
    print(f"{'k':>3} {'r':>5}  positives  negatives  same-language negatives")
    for k in (6, 8, 10, 12):
        for r in (0.3, 0.4, 0.5, 0.6):
            tp = sum(1 for x in positives if x["matched_words"] >= k and x["recall"] >= r)
            fp = sum(1 for x in negatives if x["matched_words"] >= k and x["recall"] >= r)
            fp_lang = sum(1 for x in same_language if x["matched_words"] >= k and x["recall"] >= r)
            print(f"{k:>3} {r:>5.1f}  {tp:>4}/{len(positives)}   {fp:>4}/{len(negatives)}   {fp_lang:>4}/{len(same_language)}")

    print("\nWeakest positives (Whisper rows that would fail a recall >= 0.5 check):")
    for i in sorted(range(len(positives)), key=lambda i: positives[i]["recall"])[:5]:
        p = positives[i]
        print(
            f"  {songs[i]['name'][:52]:52s} lang={songs[i]['language']} "
            f"matched={p['matched_words']}/{p['vocab']} recall={p['recall']:.3f} bigrams={p['matched_bigrams']}"
        )


if __name__ == "__main__":
    main()
