# Neural karaoke PoC — generated backing track and generated lyrics

Proof of concept for a different approach to the songs SingSong currently gives up on: a queued
song with **no lyrics from LRCLIB/Better Lyrics** (`no_lyrics`, `skip_suggested`) and **no
usable instrumental**. Instead of searching for a backing video and synced lyrics, generate
both from the song itself:

1. download the queued audio;
2. remove the vocals with a neural source-separation model (instrumental + vocal stem);
3. transcribe the isolated vocal stem with Whisper (word timestamps);
4. predict the lyric text and line structure with an LLM over the word-timed transcript;
5. emit a line-synced `LyricsDoc` + LRC that passes the app's own quality gate.

Status: wired into the app as an **opt-in backing source**. Setup → Playback → Backing track
offers **Instrumental search** (default, unchanged) or **Vocal remover** (this pipeline). It
lives in `singsong/neural_karaoke.py` (pure-Python orchestration, heavy imports lazy),
`poc/neural_karaoke/` (its own uv environment) and `singsong/backing_remover.py` (the
app-side subprocess runner). The packaged sidecar has no PoC environment, so the option is
shown disabled there with the reason. Tests: `tests/test_neural_karaoke.py`,
`tests/test_backing_remover.py`, `tests/test_prep.py`, `tests/web/player.test.mjs`.

## Demo song

**Bad Suns — "Twenty Years"** (YouTube `wi1zMj-RXlU`, 2:41), queued from the host's "Undemanding
Wubs" playlist. `LyricsService.lookup("Bad Suns", "Twenty Years", 162)` returns `None` (LRCLIB
404/search 0, Better Lyrics cache miss) and no instrumental is used, so the app prepares it as
`no_lyrics` / skip suggested. Audio files (hosted off-repo, linked in the PR):
before = original, after = generated instrumental, plus the vocal stem and the CPU-tier
instrumental.

## Pipeline

`singsong/neural_karaoke.py`:

1. **Decode** — `YouTubeGateway.fetch_audio()` (existing `audio_cache/`) then `ffmpeg` to
   44.1 kHz stereo WAV (`source.wav`).
2. **Vocal removal** — `audio-separator` 0.49.2 (MIT) wrapper `AudioSeparatorBackend`; two
   stems, `vocals.wav` and `instrumental.wav`.
3. **Voice to text** — `WhisperTranscriber`: faster-whisper `large-v3-turbo`, word timestamps,
   `beam_size=5`, `condition_on_previous_text=False`, no VAD filter (Silero VAD drops singing).
   - **Silence gate**: `VocalActivity` computes a 50 ms RMS envelope of the vocal stem; a word
     whose span has no frame above `max(-50 dBFS, p95 - 40 dB)` is dropped. This removes
     Whisper's stock hallucinations in instrumental gaps ("Let's get started", "We'll be right
     back", "Thank you for watching", `[Music]`) without throwing away quiet singing.
   - Noise-only lines (stock phrases, bracket markers, symbol-only text) are dropped;
     plausible short lines ("Thank you", "The end", "Goodbye") are kept.
4. **Text prediction** — `OpenAICompatiblePredictor`: one JSON chat-completion request per
   ≤ 300 words (the whole song for most songs; longer transcripts are chunked at the widest
   nearby pause). The prompt receives artist, title, language and the word-timed transcript
   (`{"i": 0, "w": "..."}`) and must return
   `{"lines": [{"first": <word index>, "last": <word index>, "text": "..."}]}` that covers every
   word index exactly once, in order. The LLM therefore does both jobs: it segments the words
   into natural lyric lines (not mid-phrase splits) and corrects the text (misheard words,
   spelling, contractions, casing, punctuation, consistent choruses). Line timing is taken from
   the word timestamps of the first/last word — the LLM never produces timestamps.
   Validation is strict (complete ordered coverage, string text, JSON only); any HTTP error,
   timeout, malformed JSON or bad coverage falls back to the raw transcript with heuristic line
   breaks (`gap >= 0.8 s`, sentence punctuation, 14 words, 9 s). `--no-llm` keeps the raw
   transcript.
   - llama.cpp's `chat_template_kwargs: {"enable_thinking": false}` is sent only with
     `--llm-disable-thinking` (needed for the Qwen4 thinking model; other servers may reject it).
5. **Output** — `lyrics.json` (`LyricsDoc`, `source="neural-karaoke"`, `synced=true`,
   `timing="line"`), `lyrics.lrc`, `transcript_raw.txt`, `report.json` (device, models, timings,
   LLM outcome), stems. `sanitize_lyrics()` + `decide_quality()` from `singsong/quality.py` are
   applied as-is: >= 8 monotonic lines inside the duration → `vocal_synced`; fewer → the doc is
   downgraded to plain lyrics.

## In the app: the Backing track option

The host screen's **Setup** popup gains a **Playback → Backing track** step backed by `SetupConfig.backing_mode`
(`instrumental_search` | `vocal_remover`, default `instrumental_search`; `PATCH /api/setup`).
The vocal-remover radio is disabled with a reason when `/api/setup` reports
`vocal_remover: {available: false, reason, llm}` — availability means the PoC environment was
found: `SINGSONG_NEURAL_KARAOKE_DIR` (a `poc/neural_karaoke` folder, typically a repo checkout;
its `.venv` or `SINGSONG_NEURAL_KARAOKE_PYTHON` supplies the interpreter), else
`<repo>/poc/neural_karaoke/.venv` + `run.py` in a source checkout. The packaged sidecar has no
PoC folder of its own, so in the installed app the option is enabled only when
`SINGSONG_NEURAL_KARAOKE_DIR` (and optionally the `SINGSONG_LLM_*` variables) are set in its
environment; otherwise it stays disabled with that reason.

With `backing_mode = vocal_remover`, `PrepManager` looks up lyrics as before and then runs
`NeuralBackingRemover.generate()` (`singsong/backing_remover.py`), which executes
`poc/neural_karaoke/run.py` in the PoC environment as a subprocess:

- `--instrumental-only` when synced lyrics were found (separation only, ~8 s on the 3080 Ti);
  otherwise the full pipeline (separation + Whisper + LLM), and the generated synced lyrics
  replace a missing or plain-text lookup doc;
- `--progress-stdout` makes the CLI print `@@progress {"fraction", "stage"}` lines; the app
  maps them into `SongItem.progress` (5 → 97, ready 100) and broadcasts them over SSE;
- the LLM settings reach the CLI through the server's environment: `SINGSONG_LLM_BASE_URL`,
  `SINGSONG_LLM_MODEL`, `SINGSONG_LLM_API_KEY`, `SINGSONG_LLM_DISABLE_THINKING=1` (the local
  Qwen4 router needs thinking off).

The outcome is `tier=instrumental_generated`, `playback=generated`,
`instrumental_audio=/media/backing/<video_id>.mp3`, `shift_sec=0`, no alignment (the stem is
the song's own timeline). The app encodes `instrumental.wav` to MP3 (`libmp3lame -q:a 2`,
`-f mp3` because the temp file ends in `.tmp`), deletes the WAV stems from
`<data_dir>/backing/<video_id>/` (keeping `report.json`, `lyrics.json`, `lyrics.lrc`,
`transcript_raw.txt`, `remover.stderr.log`) and serves the MP3 at
`GET /media/backing/<video_id>.mp3` (host-local only, Range supported, `no-store`).
The host player (`player.js`) plays a generated backing through an `<audio id="local-audio">`
element instead of the YouTube IFrame: same pause/resume/skip, same lyric clock and
active-line highlight (shift 0), ended → advance, error → "use original". The header and now
card show `Backing: vocal removed`; **Use original** (`/api/host/fallback`) downgrades to the
original video and clears `instrumental_audio`. A remover that is unavailable, errors or
times out falls back to the instrumental-search flow for that song; generated audio is never
used without synced lyrics (`instrumental_audio` stays unset for plain/no lyrics).

Caching and invalidation: `prep_cache_key()` includes the backing mode and `PREP_VERSION` is 9.
Switching `backing_mode` in Setup requeues waiting songs (resets them to `queued`, progress 0)
and kicks prep; the song that is currently playing is left alone.

### Progress instead of the compatibility badge

While a song is preparing, the badge that would show the compatibility tier shows the
**0–100% progress** instead: host queue rail, guest queue, `/display`, Cast receiver
(`itemStatus` in `shared.js` / `cast/receiver/display-core.js` returns
`{label: "Processing · NN%", short: "NN%", cls: "tier-wait"}` for non-ready, non-queued
songs with a numeric `progress`). The host preparing screen has a determinate bar
(`#prep-bar-fill`) and `Removing vocals… · NN%`; waiting songs keep "Waiting". Phase-based
milestones for the search flow: lyrics 2, searching instrumentals 8–38 (per query), aligning
45–90 (per candidate). Progress is persisted on `SongItem.progress` and included in
`/api/state`, `/api/room` and the display snapshot.

### Measured in the app (Windows, 3080 Ti, local Qwen4 router, 2026-12-26)

- `GET /api/setup` → `vocal_remover: {available: true, reason: null, llm: true}`;
  `PATCH backing_mode=vocal_remover` persisted.
- **Bad Suns — Twenty Years** (queued with no lyrics): phases observed
  `finding_lyrics 2%` → `separating_vocals 5, 7, 11, 15, 19, 22, 26, 30, 34, 36, 40, 44, 47, 51,
  55, 58, 62, 66, 75, 84, 88, 97%` → `ready 100%`; tier `instrumental_generated`,
  playback `generated`, 30 lines (`source=neural-karaoke`), MP3 4,130,699 bytes served with
  `audio/mpeg` (starts `ID3`).
- **Halsey — Gasoline** (synced lyrics from Better Lyrics): instrumental-only run, progress
  2 → 5…97 → 100, lyrics kept (`betterlyrics`, 32 lines), MP3 4,855,131 bytes.
- Host page in a headless browser: `Removing vocals… · 7% … 62% … 97%`, queue badge `7%…97%`,
  then badge `Neural`, header `Neural instrumental · synced lyrics`, `Now singing` card
  `Backing: vocal removed`, 30 lyric lines rendered, `audio#local-audio` src
  `/media/backing/wi1zMj-RXlU.mp3`. Setup panel toggled instrumental search ↔ vocal remover and
  persisted.
- Not verified: audible playback in the automated browser — HeadlessChrome leaves the audio
  element at `readyState 0` (`play()` resolves but never buffers), so the local-audio player
  state machine is covered by `tests/web/player.test.mjs` and the DOM/media-URL wiring by the
  headless run above; a real-listening check on the host PC is still Douglas's.

## Model and device tiers

`select_plan()` picks the models from `probe_device()` (CUDA + VRAM via PyTorch, else CPU):

| device | separation model | whisper | notes |
| --- | --- | --- | --- |
| CUDA, >= 4 GB VRAM (`auto` on the 3080 Ti) | `vocals_mel_band_roformer.ckpt` (Mel-Band RoFormer, Kim) | `large-v3-turbo`, `int8_float16` | vocals SDR 12.6 in audio-separator's list; weights MIT (`KimberleyJSN/melbandroformer`); PyTorch model |
| CUDA, < 4 GB VRAM | `UVR-MDX-NET-Voc_FT.onnx` (public MDX-Net) | `large-v3-turbo`, `int8_float16` | separation runs on onnxruntime CPU unless `onnxruntime-gpu` is installed (CUDA provider not present in this PoC env) |
| CPU (`--device cpu` or no CUDA) | `UVR-MDX-NET-Voc_FT.onnx` | `large-v3-turbo`, `int8` | `--whisper-model small` is 3.4x faster with visibly worse lyrics |

Overrides: `--separation-model`, `--whisper-model`, `--whisper-compute-type`, `--device
auto|cuda|cpu`. `--device cpu` sets `CUDA_VISIBLE_DEVICES=-1` before torch loads (on Windows an
empty value unsets the variable instead of hiding the GPU).

Licences: `audio-separator` MIT; Mel-Band RoFormer weights MIT; the UVR MDX-Net ONNX weights
are a public UVR model whose licence the distributor does not state (see
`THIRD_PARTY_NOTICES.md`); `faster-whisper`/CTranslate2 MIT with OpenAI Whisper MIT weights;
PyTorch BSD-3 (CUDA wheels `2.16.0+cu132` from `download.pytorch.org/whl/cu132`). CTranslate2
needs **CUDA 12** cuBLAS/cuDNN, which the cu13 libraries PyTorch installs do not provide:
`nvidia-cublas-cu12` + `nvidia-cudnn-cu12` are in the PoC dependencies and
`_ensure_cuda_libraries()` puts their DLL folders on the loader path before the first CUDA
transcription.

Why a separate project: `audio-separator` requires `numpy>=2`, while the app's
`audio-offset-finder==0.5.5` requires `numpy<2`; the PoC project pins its own environment and
imports `singsong` from the repo root. Integrating into the app needs that conflict resolved
(or a separate sidecar/worker process) plus a model-download story (~1 GB Mel-Band RoFormer,
~1.6 GB Whisper turbo, plus torch).

## Measured on Bad Suns — "Twenty Years" (2:41, 215 Whisper words)

Host: RTX 3080 Ti 12 GB, Ryzen 7 9800X3D, Windows 11, Python 3.12; llama.cpp Qwen4-35B-A3B
router on `127.0.0.1:8081` (`--llm-disable-thinking`).

| run | separation | whisper | LLM | total | lines | tier |
| --- | --- | --- | --- | --- | --- | --- |
| GPU (`auto`, Mel-Band RoFormer) | 7.6–7.9 s | 1.7–2.3 s | 14.8–21.6 s warm, 55 s when the router reloads the model | 30.8–74.9 s | 29–30 | `vocal_synced` |
| CPU (`--device cpu`, MDX-Net) | 36.6–42.3 s | 24.3 s (`large-v3-turbo` int8) | 5.5–12.7 s | 79–82 s | 24 | `vocal_synced` |

- Separation on the 3080 Ti: 7.6–11.1 s across runs, peak PyTorch allocation **2009 MB**
  (model + activations, measured with `torch.cuda.max_memory_allocated`).
- **Vocal bleed check** (`vocal_detect.analyze_transcript` of the instrumental's transcript
  against the generated lyrics, large-v3-turbo): RoFormer instrumental → 33 words, all Whisper
  stock filler ("Let's get started", "We'll be right back", "I'll see you next time"), 2 lyric
  words / 0 lyric bigrams → `clean`; vocal stem → 215 words, 49 lyric words / 88 bigrams →
  `vocals`. MDX-Net instrumental → 21 words, 2 / 0 → `clean`. Original mix → 213 words, 43 / 70.
- What the pipeline produced for the demo (GPU): 30 line-synced lines in `lyrics.lrc` (see the
  PR); the raw transcript is 29 heuristic lines (`transcript_raw.txt`). 20 of 30 lines were
  changed by the LLM (spelling, punctuation, line splits, "20 years" → "Twenty years").
  Chorus lines are consistent (`She looked around, how did I get here?` ×2, `Twenty years, it
  goes by so fast,` ×2).
- CPU-tier lyrics are recognisably the same song but with more misheard words ("know what
  you're allowed to", "eyes aren't shy") because the MDX separation bleeds more and feeds a
  noisier vocal stem; `--whisper-model small` is worse still (missed the opening line,
  "allergic to").
- Whisper (`large-v3-turbo`) on the full 2:41 clip: 1.7–2.3 s on the 3080 Ti; 19.6–24.3 s CPU
  int8 (8 cores); `small` CPU int8 7.1 s; `medium` CPU int8 20.6 s.
- GPU memory sharing: on a 12 GB card the local Qwen4-35B router needs ~11.4 GB, so the
  separation + Whisper models cannot stay resident during the LLM call (observed: the router
  returned HTTP 500 with `CUDA error: out of memory` and exited when the pipeline held ~1 GB of
  CUDA memory and sent a 3.2k-token prompt). The pipeline now calls `WhisperTranscriber.release()`
  + `release_cuda_memory()` (gc, `torch.cuda.empty_cache()`, `ipc_collect`) before the LLM
  request; a cold router reload then succeeded (120-word and 300-word prompts). A remote LLM
  has no such constraint; an LLM failure only costs the correction (raw transcript is kept).

## Run

```bash
# one-time: GPU/CUDA 12 PoC environment (torch cu132, audio-separator, faster-whisper, nvidia cu12 libs)
uv sync --project poc/neural_karaoke

# GPU tier, with local LLM text prediction
uv run --project poc/neural_karaoke python poc/neural_karaoke/run.py \
  --video-id wi1zMj-RXlU --artist "Bad Suns" --title "Twenty Years" --duration 161 \
  --out build/neural-karaoke/twenty-years \
  --llm-base-url http://127.0.0.1:8081/v1 --llm-model Qwen4-35B-A3B-UD-IQ4_XS --llm-disable-thinking

# CPU tier (same command with --device cpu)
# without LLM text prediction (raw transcript + heuristic lines)
#   ... --no-llm
# separation only (the app passes this when synced lyrics already exist)
#   ... --instrumental-only
# machine-readable progress lines for the app's 0-100% badge
#   ... --progress-stdout
# local file instead of a YouTube id
#   ... --audio path/to/song.webm --artist "..." --title "..."
# LLM settings also come from SINGSONG_LLM_BASE_URL / SINGSONG_LLM_MODEL / SINGSONG_LLM_API_KEY
# and SINGSONG_LLM_DISABLE_THINKING=1 (needed for the local Qwen4 thinking model)
```

Models cache in `data/models` (shared with the app's Whisper detector) and the downloaded
audio in `data/audio_cache` (both gitignored). Outputs: `source.wav`, `vocals.wav`,
`instrumental.wav`, `lyrics.json`, `lyrics.lrc`, `transcript_raw.txt`, `report.json`.

## Limits and what is not verified

- **Line-level sync only.** LLM text correction can change the word count, so corrected words
  are not mapped back to Whisper's word timestamps and no `LyricWord` list is emitted
  (`timing="line"`). Word timestamps exist and are good enough to drive SingSong's word
  highlight; mapping corrected tokens back to them is the next step.
- **Lyric accuracy has a ceiling.** Whisper mishears singing ("lamenting on her birthday",
  "parlay", "eyes on shine" on this song) and the LLM guesses plausible words without ground
  truth; it fixes spelling, punctuation, line breaks and chorus consistency. It does not
  translate. Songs with long instrumental sections yield no lines there (silence gate) and
  fewer than 8 lines downgrades the document to plain lyrics via the app's own gate.
- **One song measured.** Thresholds (0.8 s gap, 14 words, 9 s, `-50 dB` / 40 dB gate, 4 GB
  VRAM cut-off) come from this song's word timings and Whisper's known hallucination behaviour
  (`tests/fixtures/vocal_detector_recorded.json`); a testset run across the 37 graded songs
  is the obvious next validation, including non-English songs.
- **Not verified here:** Linux CUDA (only Windows used), the 940MX / i5-7200U laptop (2 GB VRAM
  → MDX-Net tier on CPU; not measured), `onnxruntime-gpu` / DirectML separation paths,
  non-English lyrics quality, other LLM endpoints (response_format `json_schema` and
  `enable_thinking` are llama.cpp-tested; OpenAI-compatible servers that reject json_schema
  fall back to the raw transcript).
- **Packaged app:** the frozen sidecar has no PoC environment (audio-separator/torch/venv are
  not bundled), so Backing track → Vocal remover is disabled there unless
  `SINGSONG_NEURAL_KARAOKE_DIR` points at a synced `poc/neural_karaoke` checkout (plus its
  `.venv`, and `SINGSONG_LLM_*` for text prediction). Bundling the runtime in the installer
  still needs a model/runtime story on top of the numpy conflict.
- **Generated backing is the original timeline** — no alignment/shift; a generated
  instrumental is tied to its video id, and stale `backing/<video_id>.mp3` files are not yet
  pruned.
