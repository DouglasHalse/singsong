"""Benchmark LLM lyric refinement against the Jam-ALT verified lyrics dataset.

The dataset fixture stores Jam-ALT's verified reference lyrics, the raw Whisper word stream
(timings + text) and the heuristic raw lines that SingSong's `raw_whisper` mode produces.
Refining sends those exact words through the same `OpenAICompatiblePredictor` the pipeline
uses, then scores raw and refined lyrics with the official Jam-ALT `alt-eval` metrics
(word error rate, case-aware WER and precision/recall/F1 for punctuation, parentheses,
line breaks and section breaks).

    uv sync --group benchmark
    uv run --group benchmark python scripts/lyrics_benchmark.py \
        --base-url http://127.0.0.1:8081/v1 --model Qwen4-35B-A3B-UD-IQ4_XS \
        --disable-thinking --out docs/lyrics-benchmark-qwen4.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if (ROOT / "singsong").is_dir() and str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from singsong.neural_karaoke import (  # noqa: E402
    OpenAICompatiblePredictor,
    TranscribedWord,
    lyric_lines_from_prediction,
)

DEFAULT_DATASET = ROOT / "tests" / "fixtures" / "lyrics_benchmark" / "jam_alt_raw_whisper.json"

METRIC_KEYS = (
    "WER",
    "WER_case",
    "ER_case",
    "hits",
    "substitutions",
    "deletions",
    "insertions",
    "P_punc",
    "R_punc",
    "F1_punc",
    "P_pare",
    "R_pare",
    "F1_pare",
    "P_line",
    "R_line",
    "F1_line",
    "P_sect",
    "R_sect",
    "F1_sect",
)


def _clean(value):
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    return value


def score(references: list[str], hypotheses: list[str], languages: list[str]) -> dict:
    from alt_eval import compute_metrics

    if not references:
        return {}
    result = compute_metrics(references, hypotheses, languages=languages)
    return {key: _clean(result.get(key)) for key in METRIC_KEYS if key in result}


def score_split(items: list[dict]) -> dict:
    if not items:
        return {"songs": 0, "raw": {}, "refined": {}, "delta": {}}
    languages = [item["language"] for item in items]
    raw = score(
        [item["reference_text"] for item in items],
        [item["raw_text"] for item in items],
        languages,
    )
    refined = score(
        [item["reference_text"] for item in items],
        [item["refined_text"] for item in items],
        languages,
    )
    delta = {
        key: round(refined[key] - raw[key], 6)
        for key in raw
        if isinstance(raw[key], (int, float)) and isinstance(refined.get(key), (int, float))
    }
    entry = {"songs": len(items), "raw": raw, "refined": refined, "delta": delta}
    if isinstance(raw.get("WER"), (int, float)) and raw["WER"]:
        entry["relative_wer_reduction_pct"] = round(
            (raw["WER"] - refined["WER"]) / raw["WER"] * 100.0, 2
        )
    return entry


def refine_song(song: dict, predictor: OpenAICompatiblePredictor) -> dict:
    words = [
        TranscribedWord(text=str(word[0]), start_sec=float(word[1]), end_sec=float(word[2]))
        for word in song["words"]
    ]
    started = time.monotonic()
    try:
        prediction = predictor.predict(
            words,
            artist=song["artist"],
            title=song["title"],
            language=song.get("detected_language") or song.get("language"),
        )
    except Exception as exc:  # predict() already catches; never abort the batch
        refined_lines = list(song["raw_lines"])
        return {
            "applied": False,
            "error": f"{type(exc).__name__}: {exc}"[:240],
            "seconds": round(time.monotonic() - started, 2),
            "changed_lines": 0,
            "refined_lines": refined_lines,
        }
    if prediction.applied and prediction.lines:
        refined_lines = [line.text for line in lyric_lines_from_prediction(words, prediction.lines)]
    else:
        refined_lines = list(song["raw_lines"])
    return {
        "applied": bool(prediction.applied),
        "error": prediction.error,
        "seconds": round(prediction.seconds or (time.monotonic() - started), 2),
        "changed_lines": prediction.changed_lines,
        "refined_lines": refined_lines,
    }


def _number(value) -> float | None:
    return value if isinstance(value, (int, float)) else None


def build_summary(results: list[dict]) -> dict:
    applied = [entry for entry in results if entry["applied"]]
    improved = worse = same = 0
    wer_deltas: list[float] = []
    raw_wers: list[float] = []
    refined_wers: list[float] = []
    for entry in results:
        raw_wer = _number(entry["raw"].get("WER"))
        refined_wer = _number(entry["refined"].get("WER"))
        if raw_wer is None or refined_wer is None:
            continue
        raw_wers.append(raw_wer)
        refined_wers.append(refined_wer)
        delta = refined_wer - raw_wer
        wer_deltas.append(delta)
        if delta < -1e-9:
            improved += 1
        elif delta > 1e-9:
            worse += 1
        else:
            same += 1
    total_seconds = round(sum(float(entry["seconds"]) for entry in results), 2)
    language_matches = sum(
        1
        for entry in results
        if entry.get("detected_language")
        and entry["detected_language"] == entry["language"]
    )
    return {
        "songs_total": len(results),
        "songs_refined": len(applied),
        "songs_raw_fallback": len(results) - len(applied),
        "error_count": sum(1 for entry in results if entry.get("error")),
        "songs_wer_improved": improved,
        "songs_wer_worse": worse,
        "songs_wer_unchanged": same,
        "mean_llm_seconds": round(total_seconds / len(results), 2) if results else None,
        "total_llm_seconds": total_seconds,
        "mean_raw_lines": round(statistics.mean(e["raw_lines"] for e in results), 1) if results else None,
        "mean_refined_lines": round(statistics.mean(e["refined_lines"] for e in results), 1) if results else None,
        "mean_changed_lines": round(
            statistics.mean(e["changed_lines"] for e in applied), 1
        )
        if applied
        else None,
        "median_per_song_wer_raw": round(statistics.median(raw_wers), 4) if raw_wers else None,
        "median_per_song_wer_refined": round(statistics.median(refined_wers), 4) if refined_wers else None,
        "median_per_song_wer_delta": round(statistics.median(wer_deltas), 4) if wer_deltas else None,
        "detected_language_matches": language_matches,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--base-url", default=os.environ.get("SINGSONG_LLM_BASE_URL", ""))
    parser.add_argument("--model", default=os.environ.get("SINGSONG_LLM_MODEL", ""))
    parser.add_argument("--api-key", default=os.environ.get("SINGSONG_LLM_API_KEY", ""))
    parser.add_argument("--disable-thinking", action="store_true")
    parser.add_argument("--word-batch", type=int, default=300)
    parser.add_argument("--timeout", type=float, default=180.0)
    parser.add_argument("--label", default="")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--only", default="", help="comma-separated Jam-ALT song names")
    parser.add_argument("--include-text", action="store_true")
    args = parser.parse_args(argv)

    try:
        import alt_eval  # noqa: F401
    except ImportError:
        raise SystemExit(
            "alt-eval is missing: run `uv sync --group benchmark` first "
            "(the benchmark dependency group)."
        )
    if not args.base_url.strip() or not args.model.strip():
        raise SystemExit("--base-url and --model are required (or SINGSONG_LLM_BASE_URL / _MODEL)")

    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    songs = list(dataset["songs"])
    only = {name.strip() for name in args.only.split(",") if name.strip()}
    if only:
        songs = [song for song in songs if song["name"] in only]
    if args.limit is not None:
        songs = songs[: args.limit]
    if not songs:
        raise SystemExit("no songs selected")

    started_all = time.monotonic()
    predictor = OpenAICompatiblePredictor(
        args.base_url,
        args.model,
        api_key=args.api_key.strip() or None,
        timeout_sec=args.timeout,
        word_batch=args.word_batch,
        disable_thinking=args.disable_thinking,
    )
    results: list[dict] = []
    texts: list[dict] = []
    for index, song in enumerate(songs, 1):
        raw_lines = list(song["raw_lines"])
        raw_text = "\n".join(raw_lines)
        outcome = refine_song(song, predictor)
        refined_lines = outcome.pop("refined_lines")
        refined_text = "\n".join(refined_lines)
        raw_metrics = score([song["reference_text"]], [raw_text], [song["language"]])
        refined_metrics = score([song["reference_text"]], [refined_text], [song["language"]])
        entry = {
            "name": song["name"],
            "artist": song["artist"],
            "title": song["title"],
            "language": song["language"],
            "genre": song["genre"],
            "license_type": song.get("license_type"),
            "detected_language": song.get("detected_language"),
            "raw_words": len(song["words"]),
            "raw_lines": len(raw_lines),
            "refined_lines": len(refined_lines),
            **outcome,
            "raw": raw_metrics,
            "refined": refined_metrics,
        }
        if args.include_text:
            entry["raw_text"] = raw_text
            entry["refined_text"] = refined_text
        results.append(entry)
        texts.append(
            {
                "name": song["name"],
                "language": song["language"],
                "genre": song["genre"],
                "reference_text": song["reference_text"],
                "raw_text": raw_text,
                "refined_text": refined_text,
                "raw_wer": _number(raw_metrics.get("WER")),
                "refined_wer": _number(refined_metrics.get("WER")),
            }
        )
        print(
            f"[{index}/{len(songs)}] {song['name']}: WER "
            f"{raw_metrics.get('WER', float('nan')):.3f} -> "
            f"{refined_metrics.get('WER', float('nan')):.3f} "
            f"({'applied' if entry['applied'] else 'raw fallback'}, {entry['seconds']:.1f}s)",
            flush=True,
        )

    languages = sorted({item["language"] for item in texts})
    genres = sorted({item["genre"] for item in texts if item.get("genre")})
    document = {
        "label": args.label or args.model,
        "model": args.model,
        "base_url": args.base_url.rstrip("/"),
        "disable_thinking": bool(args.disable_thinking),
        "word_batch": args.word_batch,
        "timeout_sec": args.timeout,
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "dataset": {
            "name": dataset.get("dataset"),
            "revision": dataset.get("revision"),
            "source": dataset.get("source"),
            "citation": dataset.get("citation"),
            "generated_with": dataset.get("generated_with"),
            "song_count": len(songs),
        },
        "overall": score_split(texts),
        "by_language": {
            language: score_split([item for item in texts if item["language"] == language])
            for language in languages
        },
        "by_genre": {
            genre: score_split([item for item in texts if item.get("genre") == genre])
            for genre in genres
        },
        "summary": build_summary(results),
        "songs": results,
    }
    document["summary"]["wall_seconds"] = round(time.monotonic() - started_all, 1)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.out.with_name(args.out.name + ".tmp")
    tmp.write_text(json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    os.replace(tmp, args.out)
    overall = document["overall"]
    print("\nOVERALL")
    for key in ("WER", "WER_case", "F1_punc", "F1_line", "F1_sect", "F1_pare"):
        raw = overall["raw"].get(key)
        refined = overall["refined"].get(key)
        if raw is not None and refined is not None:
            print(f"  {key}: {raw:.4f} -> {refined:.4f} (delta {refined - raw:+.4f})")
    print("SUMMARY", json.dumps(document["summary"], ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
