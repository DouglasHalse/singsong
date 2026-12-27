"""Build the raw-Whisper lyrics benchmark dataset from Jam-ALT audio.

Run inside the neural karaoke environment (torch/audio-separator/faster-whisper live there):

    neural_karaoke/.venv/Scripts/python.exe scripts/lyrics_raw_transcripts.py \
        --metadata data/lyrics_benchmark/metadata.jsonl \
        --audio-dir data/lyrics_benchmark/audio \
        --models-dir data/models \
        --out tests/fixtures/lyrics_benchmark/jam_alt_raw_whisper.json

Each song goes through the same stages the vocal-remover pipeline runs before text prediction:
ffmpeg decode, Mel-Band RoFormer vocal separation, faster-whisper large-v3-turbo word
timestamps, the vocal-stem silence gate (`select_words`) and the heuristic line grouping used
by `raw_whisper`. No LLM is called; the verified Jam-ALT lyrics stay in `reference_text`.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import os
import re
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if (ROOT / "singsong").is_dir() and str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from singsong.neural_karaoke import (  # noqa: E402
    AudioSeparatorBackend,
    DeviceInfo,
    WhisperTranscriber,
    _ffmpeg_to_wav,
    group_words_into_lines,
    probe_device,
    probe_duration,
    release_cuda_memory,
    select_plan,
    select_words,
    vocal_activity_from_file,
)

logger = logging.getLogger("lyrics-benchmark")

DATASET_NAME = "Jam-ALT"
DATASET_SOURCE = "https://huggingface.co/datasets/jamendolyrics/jam-alt"
DATASET_REVISION = "v1.4.0"
DATASET_CITATION = (
    "Cífka, Schreiber, Miner, Stöter. Lyrics Transcription for Humans: "
    "A Readability-Aware Benchmark. ISMIR 2024 (doi:10.5281/zenodo.14877443)."
)
DATASET_LICENSE = (
    "Lyrics and audio are per-song Creative Commons licences (see license_type on each song); "
    "audio is not redistributed here."
)


def _slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", name)[:80] or "song"


def resolve_device(requested: str) -> DeviceInfo:
    if requested == "cpu":
        # Hide CUDA before torch loads so audio-separator cannot pick it (same as the CLI).
        os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
        return DeviceInfo(kind="cpu", name="cpu")
    device = probe_device()
    if requested == "cuda" and device.kind != "cuda":
        raise SystemExit("CUDA requested but PyTorch cannot see a CUDA device")
    return device


def transcribe_song(
    song: dict,
    *,
    audio_dir: Path,
    work_root: Path,
    models_dir: Path,
    device: DeviceInfo,
    plan,
    transcriber: WhisperTranscriber,
) -> dict:
    audio_path = audio_dir / Path(song["file_name"])
    if not audio_path.is_file():
        audio_path = audio_dir / Path(song["file_name"]).name
    if not audio_path.is_file():
        raise FileNotFoundError(f"missing audio: {audio_path}")
    work = work_root / _slug(song["name"])
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    try:
        wav_path = _ffmpeg_to_wav(audio_path, work / "source.wav")
        duration = probe_duration(wav_path)
        stems = AudioSeparatorBackend(models_dir).separate(
            wav_path, work, model=plan.separation_model, device=device
        )
        transcription = transcriber.transcribe(
            stems.vocals,
            model=plan.whisper_model,
            compute_type=plan.whisper_compute_type,
            device=device,
            language=None,
        )
        activity = vocal_activity_from_file(stems.vocals)
        selected = select_words(transcription.words, is_voiced=activity.is_voiced)
        lines = group_words_into_lines(selected)
        raw_lines = [line.text for line in lines]
    finally:
        shutil.rmtree(work, ignore_errors=True)
        release_cuda_memory()
    return {
        "name": song["name"],
        "artist": song["artist"],
        "title": song["title"],
        "language": song["language"],
        "genre": song["genre"],
        "license_type": song.get("license_type"),
        "source_file": song.get("file_name"),
        "duration_sec": round(duration, 2),
        "detected_language": transcription.language,
        "language_probability": (
            round(float(transcription.language_probability), 4)
            if transcription.language_probability is not None
            else None
        ),
        "words": [
            [word.text, round(float(word.start_sec), 3), round(float(word.end_sec), 3)]
            for word in selected
        ],
        "raw_lines": raw_lines,
        "raw_word_count": len(selected),
        "raw_line_count": len(raw_lines),
        "whisper_model": transcription.model,
        "separation_model": stems.model,
        "separation_sec": round(stems.seconds, 2),
        "transcription_sec": round(transcription.seconds, 2),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--audio-dir", type=Path, required=True)
    parser.add_argument("--models-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, default=None)
    parser.add_argument("--device", choices=("auto", "cuda", "cpu"), default="auto")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--only", default="", help="comma-separated Jam-ALT song names")
    parser.add_argument("--refresh", action="store_true", help="redo songs already in --out")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    rows = [json.loads(line) for line in args.metadata.read_text(encoding="utf-8").splitlines() if line.strip()]
    existing: dict[str, dict] = {}
    if args.out.is_file() and not args.refresh:
        try:
            previous = json.loads(args.out.read_text(encoding="utf-8"))
            existing = {song["name"]: song for song in previous.get("songs", [])}
        except Exception:
            logger.warning("ignoring unreadable previous dataset %s", args.out, exc_info=True)

    only = {name.strip() for name in args.only.split(",") if name.strip()}
    pending = [
        row
        for row in rows
        if (not only or row["name"] in only)
        and (args.refresh or row["name"] not in existing)
    ]
    if args.limit is not None:
        pending = pending[: args.limit]

    device = resolve_device(args.device)
    plan = select_plan(device)
    logger.info(
        "device=%s (%s) separation=%s whisper=%s/%s; %d songs pending, %d cached",
        device.kind,
        device.name,
        plan.separation_model,
        plan.whisper_model,
        plan.whisper_compute_type,
        len(pending),
        len(existing),
    )
    work_root = args.work_dir or (args.out.parent / ".work")
    work_root.mkdir(parents=True, exist_ok=True)
    transcriber = WhisperTranscriber(args.models_dir)
    started = time.monotonic()
    songs = dict(existing)

    def write_dataset() -> None:
        ordered = [songs[row["name"]] for row in rows if row["name"] in songs]
        document = {
            "dataset": DATASET_NAME,
            "revision": DATASET_REVISION,
            "source": DATASET_SOURCE,
            "citation": DATASET_CITATION,
            "license": DATASET_LICENSE,
            "generated_with": {
                "pipeline": "singsong vocal-remover pipeline (separation -> whisper -> silence gate -> heuristic lines)",
                "separation_model": plan.separation_model,
                "whisper_model": plan.whisper_model,
                "whisper_compute_type": plan.whisper_compute_type,
                "device": f"{device.kind}: {device.name}",
            },
            "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "song_count": len(ordered),
            "songs": ordered,
        }
        tmp = args.out.with_name(args.out.name + ".tmp")
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(document, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, args.out)

    for index, row in enumerate(pending, 1):
        song_started = time.monotonic()
        try:
            song = transcribe_song(
                row,
                audio_dir=args.audio_dir,
                work_root=work_root,
                models_dir=args.models_dir,
                device=device,
                plan=plan,
                transcriber=transcriber,
            )
        except Exception as exc:
            logger.exception("[%d/%d] %s failed: %s", index, len(pending), row["name"], exc)
            continue
        song["reference_text"] = row["text"]
        songs[row["name"]] = song
        write_dataset()
        logger.info(
            "[%d/%d] %s: %d words, %d lines (%s, sep %.1fs, whisper %.1fs, total %.1fs)",
            index,
            len(pending),
            row["name"],
            song["raw_word_count"],
            song["raw_line_count"],
            song["detected_language"],
            song["separation_sec"],
            song["transcription_sec"],
            time.monotonic() - song_started,
        )
    write_dataset()
    logger.info(
        "dataset %s: %d/%d songs in %.1fs",
        args.out,
        len(songs),
        len(rows),
        time.monotonic() - started,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
