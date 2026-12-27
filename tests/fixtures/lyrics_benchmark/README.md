# Lyrics benchmark fixture — Jam-ALT

`jam_alt_raw_whisper.json` is SingSong's raw-Whisper snapshot of the
[Jam-ALT](https://huggingface.co/datasets/jamendolyrics/jam-alt) automatic lyrics transcription
benchmark (79 songs: 20 English, 20 German, 20 Spanish, 19 French; 12 genres). Each entry keeps:

- the verified Jam-ALT reference lyrics (`reference_text`, including punctuation and section breaks)
- the raw Whisper word stream (`words`: `[text, start_sec, end_sec]`) after SingSong's vocal-stem
  separation, `large-v3-turbo` transcription and silence gate (`select_words`)
- the heuristic `raw_lines` that `lyrics_source=raw_whisper` produces from those words
- Jam-ALT metadata (`artist`, `title`, `language`, `genre`, `license_type`)

Audio is **not** included. Jam-ALT's audio and lyrics are distributed under per-song Creative
Commons licences (recorded per entry in `license_type`); see the dataset card for terms and the
ISMIR 2024 paper and Zenodo DOI for citation:

> O. Cífka, H. Schreiber, L. Miner, F.-R. Stöter. *Lyrics Transcription for Humans: A
> Readability-Aware Benchmark.* ISMIR 2024. doi:10.5281/zenodo.14877443.

## Rebuilding the fixture

The raw Whisper stages need the vocal-remover environment (torch + audio-separator +
faster-whisper); no LLM is called:

```sh
uv run hf download jamendolyrics/jam-alt --repo-type dataset --revision v1.4.0 \
  --include "metadata.jsonl" "subsets/*/audio/*" --local-dir data/lyrics_benchmark
neural_karaoke/.venv/Scripts/python.exe scripts/lyrics_raw_transcripts.py \
  --metadata data/lyrics_benchmark/metadata.jsonl \
  --audio-dir data/lyrics_benchmark \
  --models-dir data/models \
  --out tests/fixtures/lyrics_benchmark/jam_alt_raw_whisper.json
```

The fixture was built on the CUDA tier (`vocals_mel_band_roformer.ckpt` + `large-v3-turbo`
`int8_float16`); `scripts/lyrics_raw_transcripts.py` is resumable and records per-song timings
and the detected language. It is only needed to refresh the raw transcripts — scoring models
against this fixture does not touch the audio.

## Scoring models

```sh
uv sync --group benchmark
uv run --group benchmark python scripts/lyrics_benchmark.py \
  --base-url http://127.0.0.1:8081/v1 --model <model-id> --disable-thinking \
  --out docs/lyrics-benchmark-<model>.json
```

The script feeds `words` through the same `OpenAICompatiblePredictor` the pipeline uses and scores
raw vs refined lyrics with the official Jam-ALT [`alt-eval`](https://github.com/audioshake/alt-eval)
metrics. See [docs/lyrics-benchmark.md](../../../docs/lyrics-benchmark.md) for the measured results.
