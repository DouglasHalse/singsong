# Generated lyrics benchmark — raw Whisper vs LLM refine

SingSong's **Generated lyrics** path is the fallback for songs that have no synced lyrics from
LRCLIB / Better Lyrics: the vocal remover separates the song, faster-whisper
`large-v3-turbo` produces a word-timed transcript, and **LLM refine** asks a chat model
(OpenAI-compatible) to fix misheard words, capitalise, punctuate and group the words into
lyric lines. This page measures how much that refinement actually helps, against verified
lyrics the pipeline never sees.

## Dataset: Jam-ALT

[`tests/fixtures/lyrics_benchmark/jam_alt_raw_whisper.json`](../tests/fixtures/lyrics_benchmark/jam_alt_raw_whisper.json)
is a raw-Whisper snapshot of the
[Jam-ALT benchmark](https://huggingface.co/datasets/jamendolyrics/jam-alt) (revision
`v1.4.0`, 79 songs: 20 English, 20 German, 20 Spanish, 19 French;
12 genres; readability-revised, line-timed verified lyrics). Every entry keeps the verified
`reference_text`, the selected Whisper word stream (`[text, start, end]`), and the heuristic
`raw_lines` that `raw_whisper` produces from those words. Audio is not redistributed; see
[`tests/fixtures/lyrics_benchmark/README.md`](../tests/fixtures/lyrics_benchmark/README.md) for
licences (per-song Creative Commons) and rebuild steps.

Raw transcripts come from SingSong's own pipeline stages on the CUDA tier:

- separation model `vocals_mel_band_roformer.ckpt`
- transcription `large-v3-turbo` / `int8_float16` on `cuda: NVIDIA GeForce RTX 3080 Ti`
- silence gate + heuristic line grouping, 22,157 words across 79 songs
- Whisper's auto-detected language matched Jam-ALT's label on 71/79 songs

## Method

- **Raw baseline:** the stored heuristic `raw_lines` (`raw_whisper`).
- **Refined:** the same word stream through `OpenAICompatiblePredictor` with `Qwen4-35B-A3B-UD-IQ4_XS` at
  `http://127.0.0.1:8081/v1` — the pipeline's 300-word chunking, JSON-schema prompt, strict coverage
  validation and `max_tokens` cap (`8 × words + 128`, minimum 256), `disable_thinking=True`,
  temperature 0. A failed or malformed response (including a capped repetition loop) keeps the
  raw lines, as in the app: 64/79 songs were refined, 15 fell back to raw (13 hit the
  `max_tokens` cap, 2 failed coverage validation).
- **Scoring:** the official Jam-ALT
  [`alt-eval`](https://github.com/audioshake/alt-eval) metrics (MIT): word error rate on the
  normalized token stream, case-aware WER, and precision/recall/F1 for punctuation, parentheses,
  line breaks and section breaks. Lower WER is better, higher F1 is better; metrics are
  corpus-level (words pooled across songs), as in the Jam-ALT publications.

Host: RTX 3080 Ti 12 GB, Ryzen 7 9800X3D, Windows 11; llama.cpp router serving
`Qwen4-35B-A3B-UD-IQ4_XS` (Qwen4 35B-A3B, UD-IQ4_XS, `--cpu-moe`, ctx 131072). Refinement took
18.66 s/song on average (1474.4 s total;
first song includes a cold model load).

## Results

### Overall (79 songs)

| Metric | Raw Whisper | LLM refine | Change | Direction |
|---|---:|---:|---:|---|
| Word error rate (lower is better) | 27.3% | 25.0% | -2.2 pp | better |
| Case-aware WER (lower is better) | 32.0% | 30.2% | -1.8 pp | better |
| Punctuation F1 (higher is better) | 0.353 | 0.313 | -0.0403 | worse |
| Line-break F1 (higher is better) | 0.473 | 0.742 | +0.2687 | better |

- Relative WER reduction: **8.25%**; on the 64 songs where refinement applied, WER
  22.8% → 20.1% (**-11.9%** relative). The 15 raw fallbacks are much harder songs
  (raw WER 48.9%): 13 hit the `max_tokens` cap in a repetition loop, 2 failed coverage.
- Per-song WER improved for **35/79** songs, worse for **16**, unchanged for **28** (15 raw
  fallbacks + 13 formatting-only rewrites); median per-song WER 24.2% → 20.2%
- Line count: raw 28.5 lines/song → refined 37.1 (reference averages 45.5 non-empty lines);
  30.9 lines/song were rewritten by the LLM
- Punctuation F1 drops 0.353 → 0.313 because Jam-ALT's annotation style forbids end-of-line
  periods while the refine prompt asks for normal punctuation; applying Jam-ALT's optional
  `normalize_lyrics()` raises refined F1 to **0.410** (raw 0.353 without / 0.368 with).
  Parentheses and section-break F1 are undefined for both sides: neither output emits them.

### By language

| Language | Songs | WER raw | WER refined | Relative WER reduction | Line F1 raw | Line F1 refined | Punctuation F1 raw | Punctuation F1 refined |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| de | 20 | 21.4% | 21.0% | 1.8% | 0.552 | 0.743 | 0.391 | 0.333 |
| en | 20 | 27.6% | 27.8% | -0.66% | 0.459 | 0.741 | 0.274 | 0.250 |
| es | 20 | 19.4% | 19.3% | 0.47% | 0.400 | 0.749 | 0.402 | 0.338 |
| fr | 19 | 39.0% | 30.5% | 21.65% | 0.481 | 0.735 | 0.350 | 0.341 |

### By genre

| Genre | Songs | WER raw | WER refined | Line F1 raw | Line F1 refined |
|---|---:|---:|---:|---:|---:|
| Pop | 22 | 25.6% | 23.6% | 0.508 | 0.768 |
| Rock | 16 | 23.0% | 21.2% | 0.541 | 0.777 |
| Hip-Hop | 9 | 27.5% | 23.6% | 0.322 | 0.776 |
| Indie | 8 | 29.6% | 25.9% | 0.559 | 0.676 |
| Reggae | 7 | 33.1% | 32.3% | 0.465 | 0.681 |
| Electronic | 4 | 35.8% | 36.9% | 0.523 | 0.723 |
| Folk | 4 | 22.9% | 23.6% | 0.440 | 0.719 |
| Country | 2 | 23.1% | 16.1% | 0.359 | 0.475 |
| Jazz | 2 | 30.1% | 22.0% | 0.544 | 0.824 |
| Metal | 2 | 34.5% | 28.2% | 0.377 | 0.707 |
| RNB | 2 | 24.5% | 25.0% | 0.433 | 0.736 |
| Blues | 1 | 52.3% | 52.3% | 0.632 | 0.632 |

## How much it helps songs without lyrics

When a song has no synced lyrics, SingSong has nothing but the audio: the raw Whisper transcript
is what `raw_whisper` would display as the song's lyrics. This benchmark starts from that exact
raw output and measures what **LLM refine** adds against verified lyrics:

- **Word accuracy:** WER 27.3% → 25.0% across all 79 songs (relative **-8.3%**; 35 songs
  improved, 16 worse, 28 unchanged); case-aware WER 32.0% → 30.2%. On the 64 songs where the
  model actually produced refined lyrics, WER fell 22.8% → 20.1% (**-11.9%** relative).
- **Language split:** French gains most (39.0% → 30.5%, -21.7% relative); German (21.4% →
  21.0%) and Spanish (19.4% → 19.3%) are nearly flat; English slips slightly (27.6% → 27.8%,
  -0.7% relative) as the model occasionally rewrites already-correct words.
- **Readable lyrics formatting:** line-break F1 0.473 → **0.742** (+57% relative), the largest
  win — the LLM turns Whisper's pause-based fragments into natural lyric lines (37.1 lines/song
  vs 28.5 raw; 45.5 reference). Punctuation F1 is 0.353 → 0.313 under Jam-ALT's no-trailing-
  punctuation style; with its optional `normalize_lyrics()` post-step it is 0.410 (raw 0.353).
- **Fallbacks:** 15/79 songs kept the raw transcript: 13 hit the new `max_tokens` cap in a
  repetition loop (mostly dense or repetitive French/Spanish/German songs) and 2 failed coverage
  validation. Those 15 songs are the hardest in the set (raw WER 48.9%), so LLM refine improves
  the typical no-lyrics song more than the overall average shows, but does not yet rescue the
  worst transcripts.

## Limitations

- Jam-ALT is Creative Commons / Jamendo music spanning four languages and twelve genres; it is
  not a sample of mainstream chart releases. Non-English songs (especially French) benefit most.
- Raw transcripts use the CUDA tier (Mel-Band RoFormer + `large-v3-turbo`); CPU-tier separation
  produces noisier vocal stems and weaker transcripts.
- An LLM cannot recover words Whisper never heard; most of the WER change comes from spelling,
  contractions and context guesses, while formatting gains (capitalisation, line breaks) are
  larger. The model also over-corrects some already-good transcripts (worst: `te amo` 4.7% →
  13.6% WER; a handful of English songs slip similarly).
- 13/79 songs hit the `max_tokens` cap because Qwen4 falls into a repetition loop on some
  stretches (often repeated hook syllables); the predictor rejects a capped response and keeps
  the raw transcript. Retry/repair strategies or a model that follows the "cover each word once"
  constraint more strictly could recover these.
- Single run per song at temperature 0; LLM refinement is nondeterministic on some backends.

## Testing another model

The fixture fixes the raw Whisper output, so trying a model needs no audio and no GPU
separation — just an OpenAI-compatible endpoint:

```sh
uv sync --group benchmark
uv run --group benchmark python scripts/lyrics_benchmark.py \
  --base-url http://127.0.0.1:8081/v1 --model <model-id> --disable-thinking \
  --label <label> --out docs/lyrics-benchmark-<label>.json
```

`--word-batch`, `--timeout` and `--only` let smaller-context models be measured on the same 79
songs. Current results: [`docs/lyrics-benchmark-qwen4.json`](lyrics-benchmark-qwen4.json)
(`Qwen4-35B-A3B`).
