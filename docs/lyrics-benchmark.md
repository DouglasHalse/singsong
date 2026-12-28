# Generated lyrics benchmark — raw Whisper vs LLM refine

> The **Qwen3-ASR** engine (`lyrics_source = qwen_asr`, the default: Qwen3-ASR-1.7B text +
> Whisper word clock + deterministic line breaks, no LLM) reaches WER 16.0 % / F1_line 0.766
> on the 76 clean songs of this benchmark (20.2 % / 0.738 across all 79) — see
> [docs/neural-karaoke.md](neural-karaoke.md#qwen3-asr-lyric-engine-lyrics_source--qwen_asr).
> The rest of this page measures the `llm_refine` path (selectable, no longer the default).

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

## Smaller-model comparison

To see whether a smaller local model can match or beat Qwen4-35B-A3B on this task, the same
harness was run against eight smaller models. Screening uses a 16-song stratified Jam-ALT probe
(4 songs per language; includes the 4 probe songs where Qwen4 hit its fallback path) so every
candidate is compared with Qwen4 on identical songs; a candidate that beat Qwen4 on the probe
would be run on all 79. None did (Qwen4 probe baseline: WER 28.70% → 26.51%, -7.64% relative;
line-break F1 0.435 → 0.735; 12/16 refined. Full 79-song Qwen4: WER 27.26% → 25.01%, line-break
F1 0.473 → 0.742, 64/79 refined).

All models ran at temperature 0 with `--disable-thinking` only for Qwen3-8B, 300-word chunks,
ctx 8192, llama.cpp b13598 on the RTX 3080 Ti (Qwen4 used the router with ctx 131072 and
`--cpu-moe`). GGUF sources: unsloth Qwen3-4B-Instruct-2507 / gemma-3-4b-it-qat /
gemma-3-12b-it-qat / Phi-4-mini-instruct, Qwen Qwen3-8B, bartowski Qwen2.5-7B-Instruct /
aya-expanse-8b, mradermacher EuroLLM-9B-Instruct-2512. Machine-readable results:
[`docs/lyrics-benchmark-models.json`](lyrics-benchmark-models.json).

| Model | Size / quant | Probe refined | WER raw → refined | Relative WER reduction | Line F1 raw → refined | Punc F1 refined | s/song | Fallbacks (max_tokens / coverage) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| **Qwen4-35B-A3B (baseline)** | 35B MoE (3B active), UD-IQ4_XS, 31.7 GB | 12/16 | 28.70% → 26.51% | **+7.64%** | 0.435 → **0.735** | 0.354 | 29.0* | 4 / 0 |
| Qwen3-8B | 8B, Q4_K_M, 5.03 GB | 11/16 | 28.70% → 26.69% | +6.99% | 0.435 → 0.603 | **0.406** | 9.8 | 0 / 5 |
| Gemma-3-12B-it | 12B, QAT Q4_0, 6.91 GB | 8/16 | 28.70% → 28.62% | +0.29% | 0.435 → 0.526 | 0.354 | 13.4 | 1 / 7 |
| Qwen3-4B-Instruct-2507 | 4B, Q4_K_M, 2.50 GB | 7/16 | 28.70% → 29.94% | -4.33% | 0.435 → 0.449 | 0.352 | 7.1 | 2 / 7 |
| Gemma-3-4B-it | 4B, QAT Q4_0, 2.37 GB | 1/16 | 28.70% → 32.32% | -12.62% | 0.435 → 0.454 | 0.370 | 10.5 | 12 / 3 |
| Qwen2.5-7B-Instruct | 7B, Q4_K_M, 4.68 GB | 0/16 | 28.70% → 28.70% | +0.00% | 0.435 → 0.435 | 0.379 | 8.5 | 4 / 12 |
| Phi-4-mini-instruct | 3.8B, Q4_K_M, 2.49 GB | 0/16 | 28.70% → 28.70% | +0.00% | 0.435 → 0.435 | 0.379 | 7.2 | 6 / 10 |

\* Qwen4 probe mean includes its 4 slow capped fallbacks; its full 79-song mean is 18.66 s/song.
Relative WER reduction is (raw − refined) / raw; positive is better; rows with 0 refined show no
change because every song kept the raw transcript.

**Not scorable (server incompatibility):**

- **EuroLLM-9B-Instruct-2512** (`Q4_K_M`, 5.58 GB) — llama.cpp b13598 returns HTTP 500 for
  `response_format: json_schema` (`Unexpected empty grammar stack after accepting piece:
  assistant`). Without `response_format`, it pretty-prints JSON and hits the 2,528-token cap at
  27.9 s on the 307-word test song without closing the JSON, and its first line covered words
  0–159 instead of splitting the song.
- **Aya-Expanse-8B** (`Q4_K_M`, 5.06 GB) — loads with a tokenizer warning (`special_eos_id
  255001 is not in special_eog_ids`); `response_format: json_schema` returns HTTP 500 (`does not
  match the expected peg-native format`); without it the response appends a literal
  `<|END_OF_TURN_TOKEN|>` after the JSON fence and hits the token cap on the test song.

**Why smaller models lose:** the bottleneck is the strict word-index coverage contract
(every word index exactly once, in order), not vocabulary. Coverage rejections are the majority
of failures for Qwen3-8B (5/16), Gemma-3-12B (7/16), Qwen3-4B (7/16), Qwen2.5-7B (12/16) and
Phi-4-mini (10/16); Gemma-3-4B rarely even finishes within the token cap (12/16 capped).
Qwen3-8B is the strongest small candidate: WER within 0.2 pp of Qwen4 on the probe and the
best punctuation F1 (0.406 vs 0.354), at 5 GB and ~3× faster, but its line-break F1 is much
lower (0.603 vs 0.735) and it falls back on 5/16 probe songs instead of 4/16. No smaller model
tested beats Qwen4-35B-A3B overall; smaller `--word-batch` values could reduce coverage
failures for 4–8B models but were not tested here.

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
- **Smaller models fail on the 300-word coverage contract.** In the smaller-model sweep,
  4–12B models mostly failed strict word-index coverage (or hit the max_tokens cap), not
  vocabulary; Qwen3-8B came closest (probe WER 26.69% vs Qwen4 26.51%, line F1 0.603 vs 0.735).
  Testing a shorter `--word-batch` is the obvious next experiment for bundling a 4–8B model.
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
(`Qwen4-35B-A3B`, full 79 songs) and [`docs/lyrics-benchmark-models.json`](lyrics-benchmark-models.json)
(smaller-model sweep on the 16-song probe).

## Transcript agreement as a wrong-lyrics check

Would comparing a Whisper transcript of the song against the lyrics on screen identify a
wrong-song provider match (e.g. Better Lyrics serving VOID's lyrics for EVIL)? Using the 79
raw Jam-ALT transcripts as stand-ins for the song's audio and each song's verified lyrics as
the served doc, with `vocal_detect.analyze_transcript`:

| Pair (transcript vs served lyrics) | Pairs | matched words (median / min) | recall (median / min) | pass `>=8 words or >=4 bigrams` |
|---|---:|---|---|---:|
| same song | 79 | 76 / 11 | 0.898 / 0.164 | 79/79 (100%) |
| other song, all languages | 6,162 | 1 / 0 | 0.010 / 0.000 | 1,207/6,162 (19.6%) |
| other song, same language | 1,482 | 13 / 0 | 0.151 / 0.000 | 1,120/1,482 (75.6%) |

The vocal-presence thresholds alone are not an identity test: same-language songs share common
content words, so 75.6% of other-song pairs pass them. Adding a recall floor
(`matched_words >= 8 AND matched_words >= 0.5 * smaller content vocabulary`) separates the
fixture: 74/79 same-song pairs pass, 0/6,162 other-song pairs pass (at recall >= 0.4: 76/79
same-song, 7/6,162 other-song). The 5 same-song misses are weak transcripts (recall 0.164–0.461; 3 German, 1 French,
1 English) — a failed agreement is evidence against the doc, not proof.

On the live case, the vocal-remover pipeline transcribed EVIL's audio (large-v3-turbo, 453
words, 3.1 s on the RTX 3080 Ti after 11.4 s separation): the transcript matches the correct
EVIL lyrics with 95/112 content words (recall 0.85, 173 bigrams) and the wrong VOID lyrics the
app served with 6/80 content words (recall 0.08, 1 bigram). Reproduce the fixture table with
`uv run python scripts/lyrics_agreement_probe.py`.
