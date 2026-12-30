# Neural karaoke — generated backing track and generated lyrics

SingSong's generated-backing path for the songs the search flow gives up on: a queued
song with **no lyrics from LRCLIB/Better Lyrics** (`no_lyrics`, `skip_suggested`) and **no
usable instrumental**. Instead of searching for a backing video and synced lyrics, generate
both from the song itself:

1. download the queued audio;
2. remove the vocals with a neural source-separation model (instrumental + vocal stem);
3. transcribe the isolated vocal stem with Whisper (word timestamps) — the word clock;
4. generate the lyric text and line structure: **Qwen3-ASR** (default) transcribes the stem
   again with the Qwen3-ASR speech model and aligns that text onto the word clock, with a
   deterministic line-break rule and no LLM; **LLM refine** predicts corrected, line-broken
   lyrics with an LLM over the word-timed transcript; **Raw Whisper transcript** keeps the
   Whisper words;
5. emit a line-synced `LyricsDoc` + LRC that passes the app's own quality gate.

Status: a feature of the app, selected in Settings → Playback → Backing track: **Vocal
remover** (the default, listed first) or **Instrumental search**. It lives in
`singsong/neural_karaoke.py` (pure-Python orchestration, heavy imports lazy), `neural_karaoke/`
(the project's own uv environment, run as a subprocess by `singsong/backing_remover.py`) and
`singsong/remover_install.py` (the in-app installer). The packaged sidecar bundles the project
files so Settings can install the environment in one click (see Installing the vocal remover) —
no repo checkout or environment variable is needed. Tests: `tests/test_neural_karaoke.py`,
`tests/test_backing_remover.py`, `tests/test_remover_install.py`, `tests/test_prep.py`,
`tests/web/player.test.mjs`.

## Demo song

**Bad Suns — "Twenty Years"** (YouTube `wi1zMj-RXlU`, 2:41), queued from the host's "Undemanding
Wubs" playlist. `LyricsService.lookup("Bad Suns", "Twenty Years", 162)` returns `None` (LRCLIB
404/search 0, Better Lyrics cache miss) and no instrumental is used, so the app prepares it as
`no_lyrics` / skip suggested. Audio files (hosted off-repo, linked in the PR):
before = original, after = generated instrumental, plus the vocal stem and the CPU-tier
instrumental.

## Generated lyrics accuracy benchmark

Raw Whisper transcripts and LLM refinement are measured against the Jam-ALT verified-lyrics
benchmark (79 songs: 20 English, 20 German, 20 Spanish, 19 French; 12 genres). The fixture
`tests/fixtures/lyrics_benchmark/jam_alt_raw_whisper.json` stores Jam-ALT's reference text, the
selected Whisper word stream and the heuristic `raw_lines`; `scripts/lyrics_benchmark.py` sends
those words through `OpenAICompatiblePredictor` and scores raw vs refined with the official
`alt-eval` metrics. Qwen4-35B-A3B results: WER 27.3% → 25.0%, line-break F1 0.473 → 0.742,
64/79 songs refined, 15 raw fallbacks. Smaller models (Qwen3-8B, Qwen3-4B, Qwen2.5-7B,
Gemma-3 4B/12B, Phi-4-mini, EuroLLM-9B, Aya-Expanse-8B) were measured in a follow-up sweep:
none beats Qwen4; Qwen3-8B is closest on WER but much worse on line-break F1 (see
[docs/lyrics-benchmark.md](lyrics-benchmark.md#smaller-model-comparison)). Full tables,
per-language/genre breakdown, caveats and the command for trying another model:
[docs/lyrics-benchmark.md](lyrics-benchmark.md).

## Qwen3-ASR lyric engine (`lyrics_source = qwen_asr`)

Qwen3-ASR (Alibaba's dedicated speech-recognition model) is the default generated-lyrics
engine: it transcribes sung vocals far more accurately than Whisper large-v3-turbo and needs
no LLM. It returns one punctuated paragraph without word timestamps, so the pipeline keeps
the Whisper pass as the **word clock** and derives line breaks and timings from it:

1. **Whisper word clock** — the existing `large-v3-turbo` pass (unchanged, 2.5–4.9 s on the
   RTX 3080 Ti) supplies word timestamps and punctuation/case cues.
2. **Qwen3-ASR text** — the vocal stem (mono 16 kHz WAV) goes to a local llama.cpp
   `llama-server` running `Qwen3-ASR-1.7B-Q8_0.gguf` + `mmproj-Qwen3-ASR-1.7B-Q8_0.gguf`
   (`--alias qwen3-asr`, `-ngl 99` on CUDA / `-ngl 0` on CPU, `-c 16384` / `-c 8192`).
   Transcription uses `/v1/audio/transcriptions`; when the transcript looks like a repetition
   loop (`> 25 chars/s` of audio, or `> 2000 chars` for short songs) or the request fails, the
   song is re-transcribed in 30 s chunks through `/v1/chat/completions` with a token cap
   (`12 × chunk seconds`) — the cap stops runaway loops, and a silent chunk returns empty
   instead of hallucinating. 1.7–4.9 s per song on the 3080 Ti.
3. **Alignment** — `tokenize_transcript_paragraph()` and `_align_token_pairs()` (order-preserving
   DP over case/diacritic-normalised keys, with Whisper's elision fragments like `t` + `'es`
   merged) anchor the transcript tokens on the Whisper words; unmatched tokens get interpolated
   times. Unanchored trailing words (a transcript that outruns the clock, e.g. repeated choruses
   Whisper collapsed) are spread up to the end of the clock/song (`duration_sec` from the
   pipeline) instead of extrapolating past the audio, gap interpolation stays monotonic when
   clock words overlap, and the result is clamped monotonic — so the generated timestamps stay
   inside the song and the synced-lyrics quality gate keeps the lines as synced.
4. **Line breaks** — the deterministic rule measured on the Whisper word stream (sentence end
   `.?!`, capitalised next word — not for German nouns, not `I`/`I'm` — or a silence gap
   ≥ 0.3 s), mapped through the alignment onto the transcript tokens by piecewise-linear
   interpolation between anchors, plus the transcript's own sentence punctuation. Noise lines
   are filtered as before.

Measured on the Jam-ALT 79-song benchmark (same scorer as `docs/lyrics-benchmark.md`):

| pipeline | WER | WER_case | F1_punc | F1_line | notes |
|---|---:|---:|---:|---:|---|
| Whisper raw (`raw_whisper`) | 27.26% | 32.00% | 0.353 | 0.473 | no LLM |
| Whisper + Qwen4-35B LLM refine (`llm_refine`) | 25.01% | 30.19% | 0.313 | 0.742 | 27–61 s/song, 11.7 GB VRAM, 15/79 fallbacks |
| Qwen3-ASR-1.7B Q8 + clock + rule (default, 76 clean songs) | **16.03%** | **23.24%** | 0.288 | **0.766** | 2.4 s/song, ~5.4 GB VRAM |
| same, all 79 songs (3 loop songs retried in 30 s chunks) | 20.17% | 27.27% | 0.288 | 0.738 | as-is the loops give WER 140% |

Alternatives measured: the 1.7B Q4_K_M quantisation scores 17.7% WER on the common clean songs
(+1.1 pp) with 4/79 loop retries; Qwen3-ASR-0.6B Q8 scores 22.3% with much weaker punctuation
(F1 0.139) — 1.7B Q8 is the shipped model. Whisper `tiny` as the word clock instead of
`large-v3-turbo` anchors only 50% of tokens and drops F1_line to 0.640 — the clock stays on
`large-v3-turbo`. CPU-only hosts can run the same 1.7B Q8 model on CPU (`-ngl 0`): ~5.8–7.7×
realtime on a 16-thread desktop CPU (about 6 GB RAM at `-c 16384`, 3–4 GB at `-c 8192`) — the
RoFormer separation (0.58× realtime on the same CPU) remains the CPU bottleneck.

In-app end-to-end (RTX 3080 Ti, app remover path, `lyrics_source = qwen_asr`, 4 real songs):

| song | job | separation | Whisper clock | Qwen3-ASR | lines | tier |
|---|---:|---:|---:|---:|---:|---|
| Espresso (200 s) | 29.4 s | 9.8 s | 3.1 s | 3.8 s | 95 | `vocal_synced` |
| Twenty Years (161 s) | 23.6 s | 7.7 s | 1.7 s | 2.5 s | 45 | `vocal_synced` |
| job audio (252 s) | 30.7 s | 11.6 s | 2.4 s | 4.9 s | 76 | `vocal_synced` |
| job audio (160 s) | 23.3 s | 7.8 s | 1.7 s | 2.2 s | 27 | `vocal_synced` |

Each job took 23–31 s including llama-server startup (vs 47–95 s for the `llm_refine` jobs).
The clock rule can over-split dense choruses where Whisper leaves sub-0.3 s gaps (Espresso's
hook came out in short fragments).

Runtime and settings:

- the vocal-remover installer also fetches the speech runtime: llama.cpp b13598 Vulkan build
  (`llama-b13598-bin-win-vulkan-x64.zip` / `llama-b13598-bin-ubuntu-vulkan-x64.tar.gz`,
  ~30 MB, sha256 pinned — runs on NVIDIA/AMD/Intel GPUs and falls back to CPU) to
  `<data_dir>/tools/llama/`, and the Qwen3-ASR GGUF pair (revision-pinned sha256, 2.5 GB) to
  `<data_dir>/models/qwen3-asr/`. An existing install where the vocal remover is already
  present fetches a missing speech runtime in the background on startup, or as soon as a
  settings change makes the engine `qwen_asr` on Local processing or turns on Host processing
  sharing; the Qwen3-ASR option under Settings → Playback → Generated lyrics shows the
  download progress inline and a **Retry download** button after a failed download
  (`POST /api/remover/install` with a speech-only run; `/api/setup` exposes
  `vocal_remover.asr = {ready, installable}`).
- existing config files that still carry `llm_refine` move to `qwen_asr` once
  (`config_version` 2); saved `llm_base_url` / `llm_model` stay, and `llm_refine` / `raw_whisper`
  remain selectable.
- CLI flags `--asr-bin` / `--asr-model` / `--asr-mmproj` (or `--asr-base-url` for an
  already-running server; `SINGSONG_ASR_BASE_URL` / `_BIN` / `_MODEL` / `_MMPROJ` are
  developer env fallbacks). `NeuralBackingRemover.command()` adds the three paths when
  `lyrics_source` is `qwen_asr` and the runtime is installed; `remover_server.py` accepts
  `qwen_asr` as a job `lyrics_source`, so remote processing uses the worker's own runtime.
- prep cache key: `qwen_asr` outcomes are keyed by `asr_signature` (`qwen3-asr-1.7b-q8`)
  alongside the `lyrics_source` value.
- fallbacks: a missing runtime, a failed request or an empty transcript is logged, recorded as
  `transcription.text_error` in `report.json`, and the Whisper transcript lines are kept (the
  same heuristic lines as `raw_whisper`).

## Web lyrics research (`web_lyrics`)

Before the text engines generate lyrics for a song without synced lyrics, the pipeline
tries to find the real text online (`--web-lyrics`; the app's **web_lyrics** setting,
default on, passed to the remover job as `web_lyrics`):

1. **Search** — Genius' public search API with the metadata, then with up to two quoted
   5-word windows picked from the Whisper transcript (`distinctive_phrases` in
   `singsong/web_lyrics.py`). Translation pages and artist pages are filtered out.
2. **Read** — up to 6 candidate pages (`max_fetches`); the text comes from the page's
   `data-lyrics-container` blocks (`extract_genius_lyrics`).
3. **Verify** — the candidate must agree with the Whisper transcript: matched content
   words >= 8, matched bigrams >= 4, recall >= 0.5 (matched / candidate content words)
   and precision >= 0.5 (matched / transcript content words). Measured on the Jam-ALT
   fixture (`scripts/web_lyrics_probe.py --sweep`): 74/79 same-song pairs pass,
   0/6,162 wrong-song pairs pass.
4. **Anchor** — `neural_sync.infer_line_timings` times the accepted lines from the
   Whisper word clock; a text that cannot be anchored is discarded.
5. **Accept** — the doc is emitted with `source = "web-lyrics"`,
   `transcription.text_model = "web-lyrics"` and `report.json` carries
   `transcription.web` (url, title, match scores). Qwen3-ASR / the LLM are skipped for
   that song. Any miss or error falls through to the configured `lyrics_source`.
   Live probe on the 79 Jam-ALT songs: 8 accepted (all agreeing with the reference
   lyrics, recall 0.79-1.00), 0 false accepts.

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
   breaks (`gap >= 0.8 s`, sentence punctuation, 14 words, 9 s). Each request also caps
   `max_tokens` at `8 × words + 128` (minimum 256): a model that falls into a repetition loop
   hits the cap (`finish_reason: length`) and is rejected quickly instead of waiting out the
   HTTP timeout. `--no-llm` keeps the raw transcript.
   - llama.cpp's `chat_template_kwargs: {"enable_thinking": false}` is sent only with
     `--llm-disable-thinking` (needed for the Qwen4 thinking model; other servers may reject it).
5. **Output** — `lyrics.json` (`LyricsDoc`, `source="neural-karaoke"`, `synced=true`,
   `timing="line"`), `lyrics.lrc`, `transcript_raw.txt`, `report.json` (device, models, timings,
   LLM outcome), stems. `sanitize_lyrics()` + `decide_quality()` from `singsong/quality.py` are
   applied as-is: >= 8 monotonic lines inside the duration → `vocal_synced`; fewer → the doc is
   downgraded to plain lyrics.

## In the app: the Backing track option

The host screen's **Settings → Playback** category carries the **Backing track** card backed by `SetupConfig.backing_mode`
(`instrumental_search` | `vocal_remover`, default `vocal_remover`; `PATCH /api/setup`).
`/api/setup` reports `vocal_remover: {available, reason, llm, installable, install}`. The
environment is resolved in this order: `SINGSONG_NEURAL_KARAOKE_DIR` (a `neural_karaoke` folder;
its `.venv`, or `SINGSONG_NEURAL_KARAOKE_PYTHON`, supplies the interpreter), a source checkout
(`<repo>/neural_karaoke` with `.venv`), then the app-installed copy `<data_dir>/neural_karaoke`.
When none is usable the radio stays disabled: if the build can install it (`installable: true`)
the panel shows the Install button, otherwise it shows the reason.

With `backing_mode = vocal_remover`, `PrepManager` looks up lyrics as before and then runs
`NeuralBackingRemover.generate()` (`singsong/backing_remover.py`), which executes
`neural_karaoke/run.py` in the project environment as a subprocess:

- `--instrumental-only` when synced lyrics were found (separation only, ~8 s on the 3080 Ti);
  otherwise the full pipeline (separation + Whisper + lyric generation) and the generated synced
  lyrics replace a missing or plain-text lookup doc;
- `--lyrics-source qwen_asr|llm_refine|raw_whisper` selects how those lyrics are generated
  (the app passes its configured value; the CLI's own default stays `llm_refine`):
  `qwen_asr` transcribes the stem with the local Qwen3-ASR model and breaks lines
  with the Whisper word clock (`--asr-bin` / `--asr-model` / `--asr-mmproj`, or
  `--asr-base-url`), falling back to the raw transcript on any failure; `llm_refine` asks the
  configured OpenAI-compatible LLM to correct and segment the transcript into lyric lines,
  and falls back to the raw transcript when no LLM is configured or the request fails;
  `raw_whisper` keeps Whisper's word-timed transcript verbatim (no LLM request);
- `--progress-stdout` makes the CLI print `@@progress {"stage", "fraction"}` lines: `fraction`
  is 0..1 *within* `stage` (decode, separate, transcribe, web, qwen, predict) and the first
  `decode` line carries the resolved `"device"`. The CLI repeats its last line every 10 s while
  a stage works silently (model loads, web lookup, LLM call), so the app's idle watchdog only
  fires on a genuinely stuck process. `NeuralBackingRemover` turns the stage fractions into one
  monotonic 0–100 for the song with `StageProgress` (`singsong/progress.py`), weighted by each
  stage's measured wall seconds in `<data_dir>/prep_timings.json` (rolling average per run type,
  device-tier defaults until the first run), creeps the current stage when no event arrived for
  6 s (bounded by the stage's expected duration), and skips audio-separator's second MDX demix
  (`is_match_mix=True`, an STFT-only pass whose result is unused when `invert_using_spec` is
  false — it restarted the chunk progress from zero and cost ~13 s per CPU song);
  `PrepManager` maps remover 0–100 into `SongItem.progress` (5 → 97, ready 100), carries the
  stage key on `SongItem.prep_stage` and broadcasts both over SSE;
- the **Generated lyrics** setting in Settings → Playback → Backing track (persisted as `lyrics_source` in
  `config.json`, shown only while Vocal remover is selected) chooses between `qwen_asr`
  (default), `llm_refine` and `raw_whisper`; choosing `qwen_asr` shows a read-only speech-model status line
  (installed or not) and, when the runtime is missing on a local install, an **Install speech
  model** button that posts to `/api/remover/install`; choosing `llm_refine` shows **LLM URL** and **Model name** fields (persisted as
  `llm_base_url` / `llm_model` in `config.json`) with a **Test connection** button beside them.
  Below the radios, **Force generated lyrics** (`force_generated_lyrics`, off by default, checkbox
  `#lyrics-force`) runs the full pipeline for songs that already have synced lyrics (no
  `--instrumental-only`) and keeps the generated lyrics doc instead of the lookup doc, so the
  selected engine can be checked on any song; it is ignored when the lookup doc has no usable
  generated replacement (the lookup lyrics stay) and toggling it requeues waiting songs.
  `POST /api/llm/test` sends a minimal chat completion to `{LLM URL}/chat/completions` with the
  typed URL and model (30 s timeout; respects `SINGSONG_LLM_API_KEY` and
  `SINGSONG_LLM_DISABLE_THINKING`) and reports “Connection ready — <model> responded in N s.” or
  the HTTP/connection error inline; it does not save the fields. The remover passes the saved
  pair to the CLI as `--llm-base-url` / `--llm-model` on full-pipeline runs;
  `SINGSONG_LLM_BASE_URL`, `SINGSONG_LLM_MODEL`, `SINGSONG_LLM_API_KEY` and
  `SINGSONG_LLM_DISABLE_THINKING=1` remain environment fallbacks for repo checkouts (saved Settings
  values win). Choosing `llm_refine` without a complete URL + model pair shows an inline warning
  in Settings → Playback.

The outcome is `tier=instrumental_generated`, `playback=generated`,
`instrumental_audio=/media/backing/<video_id>.mp3`, `shift_sec=0`, no alignment (the stem is
the song's own timeline). The app encodes `instrumental.wav` to MP3 (`libmp3lame -q:a 2`,
`-f mp3` because the temp file ends in `.tmp`), deletes the WAV stems from
`<data_dir>/backing/<video_id>/` (keeping `report.json`, `lyrics.json`, `lyrics.lrc`,
`transcript_raw.txt`, `remover.stderr.log`) and serves the MP3 at
`GET /media/backing/<video_id>.mp3` (host-local only, Range supported, `no-store`).

The host player (`player.js`) plays a generated backing through an `<audio id="local-audio">`
element instead of the YouTube IFrame: same pause/resume/skip, same lyric clock and
active-line highlight (shift 0), ended → advance, error → switch back to the original. The
**Now singing** card shows a **Backing:** **Instrumental / Original** toggle;
`POST /api/host/backing?room=<code>&source=original` downgrades to the original video
(`instrumental_audio` is cleared while the generated backing stays in `SongItem.backing`), and
`source=instrumental` restores it. The same toggle restores a verified instrumental track
(`instrumental_video_id`, shift and alignment); a song without an instrumental shows a static
`Backing: Original` label. A remover that is unavailable, errors or times out falls back to
the instrumental-search flow for that song; generated audio is never used without synced
lyrics (`instrumental_audio` stays unset for plain/no lyrics).

### YouTube audio fetch: bundled QuickJS and the app prefetch

yt-dlp 2026.12.12 solves YouTube's JS player challenge through a JavaScript runtime
(`js_runtimes`); without one, a subset of videos fails every audio download with
`HTTP Error 403: Forbidden` (`unable to download video data`), which used to fail the vocal
remover on machines without Deno or Node on PATH. The sidecar now bundles **QuickJS-ng
v0.19.0** (`qjs`/`qjs.exe`, ~2 MB, MIT): `scripts/fetch_js_runtime.py` downloads the pinned
release asset and verifies its sha256, `scripts/build_sidecar.py` stages it into
`packaging/jsrt/` (PyInstaller `_internal/jsrt/`, AppImage archive included), and
`singsong/__main__.py` exports its path as `SINGSONG_JS_RUNTIME_PATH`.
`YouTubeGateway._base_opts()` then passes
`{"quickjs": {"path": <bundled>}, "deno": {}, "node": {}}` (system Deno/Node remain
fallbacks; a repo checkout without the bundled binary keeps the old `{"deno", "node"}`
behaviour). Verified: with the app's own PATH (no Node), the video that 403'd on the laptop
(`-RAh2MWQD0s`) downloads with the bundled `qjs`.

The app also prefetches the song audio before starting the vocal remover:
`create_app()` passes `YouTubeGateway.fetch_audio` to `NeuralBackingRemover`, which downloads
(or reuses) `audio_cache/<video_id>.*` and passes it to the CLI as `--audio` (the CLI still
accepts `--video-id` alone when used standalone). The remover subprocess therefore never runs
its own yt-dlp download, and a fetch failure is reported as a remover failure (fallback to
instrumental search) before any GPU/CPU time is spent. `fetch_audio()` retries a failed
download once (`AUDIO_DOWNLOAD_ATTEMPTS = 2`, 1.5 s apart): these 403s are usually
single-attempt and recover on retry.
Caching and invalidation: `prep_cache_key()` includes the backing mode, the lyrics source and
(for `llm_refine`) the LLM URL/model signature, or (for `qwen_asr`) the speech-model signature
(`qwen3-asr-1.7b-q8`), plus a `forced` segment while Force generated lyrics is on;
`PREP_VERSION` is 11. Each prepared song records
`prep_version`; on startup `RoomStore.reset_in_progress(PREP_VERSION)` requeues ready songs whose
`prep_version` is missing or older, so outcomes cached before a fix (a failed vocal-removal
fallback, say) are prepared again after an app update without the user re-queuing them. Switching `backing_mode`,
`lyrics_source`, or the saved LLM URL/model under **Settings → Playback** requeues waiting songs (resets them to
`queued`, progress 0) and kicks prep; the now-playing song stays as it is unless its outcome is
stale.

### Installing the vocal remover

`POST /api/remover/install` (the **Install vocal remover** button in the Playback pane of Settings,
`singsong/remover_install.py`) needs no repository checkout and no Python on the machine:

1. It stages the bundled `neural_karaoke/` project (`run.py`, `pyproject.toml`, `uv.lock`) and
   the `singsong` modules its CLI imports (`__init__.py`, `models.py`, `quality.py`,
   `vocal_detect.py`, `neural_karaoke.py`, `youtube.py`; bundled in the sidecar under
   `remover_src/`) into `<data_dir>/neural_karaoke/`.
2. It locates `uv`: on PATH, then `<data_dir>/tools/uv/uv(.exe)`, else downloads the official
   standalone release (`uv-x86_64-pc-windows-msvc.zip` or `uv-x86_64-unknown-linux-gnu.tar.gz`,
   checksum verified against the published `.sha256`).
3. It runs `uv sync --project <data_dir>/neural_karaoke --frozen --no-progress`; uv fetches its
   own CPython 3.12 and installs the locked environment (torch cu132, audio-separator,
   faster-whisper, NVIDIA cu12 libs) into `<data_dir>/neural_karaoke/.venv`.
4. `NeuralBackingRemover.refresh()` re-resolves the paths. The Playback pane of Settings polls `/api/setup`
   (`vocal_remover.install: {state, percent, stage, error}`), shows the stage and 0–100%
   progress, then enables the radio and switches `backing_mode` to `vocal_remover`.

On every start `RemoverInstaller.sync_sources()` copies the bundled project files and modules
over an existing `<data_dir>/neural_karaoke` when they differ (dropping stale `__pycache__`), so
an install made by an older build picks up new modules — `singsong/youtube.py` was missing from
the 0.2.1 stage and broke the CLI at the audio fetch (`No module named 'singsong.youtube'`,
falling back to instrumental search) — without re-downloading the 5 GB environment.
`tests/test_remover_install.py` checks that `REMOVER_SOURCE_MODULES` covers the CLI's
relative-import closure and matches the PyInstaller spec.

One-time cost: ~15 MB for uv plus ~4 GB of packages (5.2 GB venv), plus the Qwen3-ASR speech
runtime (~30 MB llama.cpp Vulkan build + 2.5 GB GGUF model, sha256-checked, staged to
`<data_dir>/tools/llama/` and `<data_dir>/models/qwen3-asr/`), faster-whisper's
`large-v3-turbo` word-clock model (~1.6 GB, downloaded into the Hugging Face cache under
`<data_dir>/models` by the remover environment) and the separation model — Mel-Band RoFormer
(~0.9 GB) on CUDA, MDX-Net ONNX (~67 MB) on CPU, fetched through the remover CLI's
`--prefetch-separation-model` for the device tier. An install that predates the speech runtime
fetches it in the background on startup or when settings switch Qwen3-ASR on for Local
processing; a failed download can be retried with **Retry download** in the Qwen3-ASR
option. Measured end-to-end on the
3080 Ti host (2026-12-27, fresh data dir, uv 0.14.0 downloaded by the installer): 450 s to
`state: done` with a cold uv cache, including the uv download and `uv sync`; the installed tree
imports torch 2.16.0+cu132, `run.py --help` runs from the staged copy, and `/api/setup` flips
to `available: true` without a restart. Installs that predate the separation prefetch still
download the RoFormer checkpoint (~0.9 GB) on first use into `<data_dir>/models` — inside the
separation stage, where the progress heartbeat keeps the bar creeping instead of freezing. The
install bar itself is a weighted phase meter (`PHASE_ENV_SECONDS` 420 s, Qwen3-ASR 252 s,
Whisper 162 s, separation 91 s; a cached phase jumps ahead): the model downloads report real
bytes (`@@download {"done", "total"}` lines from audio-separator's and Hugging Face's tqdm
bars, bars under 1 MB skipped) and `uv sync` advances on elapsed time from a 1 s heartbeat
while uv is silent, so a cold install's percent moves evenly from 0 to 99 through the ~5 GB of
model downloads. Instrumental search (candidate vocal checks) and lyric timing (`_fit_lyric_timing`,
`_neural_sync_lyrics`) use faster-whisper's ~78 MB `tiny` vocal-detector model in the sidecar's
own environment; the app prefetches it in the background at startup into `<data_dir>/models`
(alongside the remover-installed models) instead of on the first song, and the detector waits
for an in-flight prefetch. LLM text
prediction uses the **LLM URL** and **Model name** saved under Settings → Playback → Backing track → Generated
lyrics → LLM refine (falling back to `SINGSONG_LLM_BASE_URL` / `SINGSONG_LLM_MODEL`, plus
`SINGSONG_LLM_DISABLE_THINKING=1` for the local Qwen4 router). Without a saved or environment
pair — or with **Generated lyrics → Raw Whisper transcript** selected — the pipeline keeps the
raw Whisper transcript with heuristic line breaks, and Settings → Playback shows a warning while LLM
refine is selected without an LLM. A failure records `state: "error"` with the message and leaves the
button as "Retry install".

### Progress on preparing songs

While a song is preparing, the TV display shows the **0–100% progress** instead of a
compatibility tier: `/display`, Cast receiver (`itemStatus` in
`cast/receiver/display-core.js` returns `{label: "Processing · NN%", short: "NN%", cls:
"tier-wait"}` for non-ready, non-queued songs with a numeric `progress`). Song cards on guest
phones carry no tier text, preparation phase or progress — only title, artist and singer. The
host and the display label the **sub-state**
that is actually running (`SongItem.prep_stage`, `STAGE_LABEL`/`prepLabel` in `shared.js`,
`prepStageLabel`/`prepPhaseLabel` in `display-core.js`):

| prep_stage | Label | When |
| --- | --- | --- |
| `fetch` | Downloading audio… | host prefetches the song audio (local, remote or host-shared) |
| `upload` / `wait` | Uploading audio… / Waiting for the remote PC… | remote processing: upload to the worker, or its job queue |
| `decode` | Preparing audio… | CLI start-up + WAV conversion + duration probe |
| `separate` | Removing vocals… | separator model load + vocal separation |
| `transcribe` | Transcribing lyrics… | Whisper word-timestamp transcription |
| `web` | Searching lyrics online… | Genius lyric lookup matched against the transcript |
| `qwen` | Transcribing lyrics… | Qwen3-ASR lyric text on the Vocal stem |
| `predict` | Refining lyrics… | LLM refine of the transcript |
| `encode` | Encoding backing track… | MP3 encode of the instrumental |
| `timing` | Checking lyric timing… | Whisper timing check of a synced lookup doc |
| `sync` | Syncing lyrics… | neural line-sync of plain lyrics |

Without a `prep_stage` (older worker, lookup phase, search flow) the phase label is the
fallback: lyrics 2, searching instrumentals 8–38 (per query), aligning 45–90 (per
candidate). The host preparing screen has a determinate bar (`#prep-bar-fill`) and
`<label> · NN%`; waiting songs keep "Waiting". Progress is persisted on
`SongItem.progress` / `prep_stage` and included in `/api/state`, `/api/room` and the
display snapshot.

How the 0–100 is computed (`singsong/progress.py`): each stage has an expected duration
from `PrepTimings` (`<data_dir>/prep_timings.json`, rolling average of the last 5 runs per
run type — `instrumental_only` vs `full` — with device-tier defaults until the first run;
the CLI's first line announces `cuda`/`cpu` so a fresh host picks the right defaults, and
until that line arrives a fresh host has no weights: `StageProgress` names the stage and
leaves the bar at its floor instead of guessing a CPU percentage).
`StageProgress` maps each within-stage fraction onto its weighted band, only emits a
non-decreasing total, ignores events for stages that already finished, and creeps the
current stage (`max(stage fraction, elapsed / expected)`, capped at 92 % of the band) when
no event arrived for 6 s. The remover measures every stage's wall seconds itself (fetch,
the CLI stages from timestamped `@@progress` lines, encode) and records them after a
successful run. `PrepManager` maps the remover total into 5 → 97 and sets `prep_stage`
from the event; every later progress write is clamped to the percent already reached, so
after a remover failure the neural sync, instrumental search and alignment bands start from
the floor the remover got to instead of rewinding.
Measured on the 3080 Ti host (2026-12-30, scratch host, fresh data dir without
calibration): Espresso (synced lyrics found, instrumental-only) 2 → 5 → 16 → 37 → 40 … 91
→ (encode) 91 → 100 in 13.2 s; Twenty Years (full pipeline, Qwen3-ASR runtime missing so
Whisper lines kept): 2 → 5 → 11 → 23 → 25 … 54 → (transcribe) 54 → 57 … 69 → (qwen) 94 →
(encode) 94 → 100 in 16.9 s — monotonic throughout (5 is the label-only step before the
device line), and `prep_timings.json` recorded decode 1.9 s / separate 9.3 s / encode 1.3 s
for the instrumental-only run and decode 1.8 s / separate 7.9 s / transcribe 3.9 s /
encode 1.1 s for the full run. On the CPU tier the MDX
separator's discarded second demix is gone: `--device cpu --instrumental-only` on Twenty
Years streams 43 within-stage `separate` fractions 0.0 → 1.0 with no drop (the old
cumulative mapping jumped back from 62 % to ~11 % there; on the laptop 2026-12-30 the
second pass took 13 s), and `MDXSeparator.demix` is called once.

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
| CUDA, < 4 GB VRAM | `UVR-MDX-NET-Voc_FT.onnx` (public MDX-Net) | `large-v3-turbo`, `int8_float16` | separation runs on onnxruntime CPU unless `onnxruntime-gpu` is installed (no CUDA provider in this environment); audio-separator's STFT still runs on torch's CUDA device |
| CUDA GPU with no kernels in the PyTorch build | `UVR-MDX-NET-Voc_FT.onnx` | `large-v3-turbo`, `int8` | e.g. Maxwell GeForce 940MX (CC 5.0) with torch 2.16.0+cu132 (built for sm_75…sm_120) → hidden from torch (`CUDA_VISIBLE_DEVICES=-1`), pure CPU tier |
| CPU (`--device cpu`, no CUDA, or unsupported GPU) | `UVR-MDX-NET-Voc_FT.onnx` | `large-v3-turbo`, `int8` | `--whisper-model small` is 3.4x faster with visibly worse lyrics |

`cuda_kernels_available()` compares the GPU's compute capability (`nvidia-smi --query-gpu=compute_cap`,
queried without initializing CUDA) with `torch.cuda.get_arch_list()` before anything touches
CUDA; when the build has no kernels for the GPU, `auto` sets `CUDA_VISIBLE_DEVICES=-1` up front.
That hiding step is required because `audio-separator` picks CUDA from `torch.cuda.is_available()`
alone and its first STFT fails otherwise with `CUDA error: no kernel image is available for
execution on the device`. `probe_device()` applies the same arch check for direct callers.

Overrides: `--separation-model`, `--whisper-model`, `--whisper-compute-type`, `--device
auto|cuda|cpu`. `--device cpu` sets `CUDA_VISIBLE_DEVICES=-1` before torch loads (on Windows an
empty value unsets the variable instead of hiding the GPU). The app kills a remover run after
`remover_timeout_sec` (default **1800 s**; it was 300 s when only GPUs were considered) — a
CPU-only ultrabook needs minutes per song and the song badge shows progress meanwhile. The CLI
repeats its last progress line every 10 s while a stage works silently, so a silence of
`IDLE_TIMEOUT_SEC` (240 s) from the CLI process means it is wedged: the run is stopped and
reported as stalled, whatever stage it was in. The CLI entry (`run.py`) ends with `os._exit`, so a sticky CUDA error
cannot wedge interpreter teardown after `main()` logs the failure.

Licences: `audio-separator` MIT; Mel-Band RoFormer weights MIT; the UVR MDX-Net ONNX weights
are a public UVR model whose licence the distributor does not state (see
`THIRD_PARTY_NOTICES.md`); `faster-whisper`/CTranslate2 MIT with OpenAI Whisper MIT weights;
PyTorch BSD-3 (CUDA wheels `2.16.0+cu132` from `download.pytorch.org/whl/cu132`). CTranslate2
needs **CUDA 12** cuBLAS/cuDNN, which the cu13 libraries PyTorch installs do not provide:
`nvidia-cublas-cu12` + `nvidia-cudnn-cu12` are in the project dependencies and
`_ensure_cuda_libraries()` puts their DLL folders on the loader path before the first CUDA
transcription.

Why a separate project: `audio-separator` requires `numpy>=2`, while the app's
`audio-offset-finder==0.5.5` requires `numpy<2`; `neural_karaoke/` pins its own environment and
its `run.py` imports `singsong` from the checkout (or from the staged copy under
`<data_dir>/neural_karaoke/singsong`), which is why the app installs and runs it as a separate
uv environment rather than adding torch/audio-separator to its own dependency graph.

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

## Measured on the laptop (Linux, CPU tier, 2026-12-27)

Host: HP UX430UQ, i5-7200U (2 cores), GeForce 940MX 2 GB, Ubuntu. The 940MX is compute
capability 5.0 while torch 2.16.0+cu132 ships kernels for sm_75+, so `auto` hides it and runs
the CPU tier (before 0.2.2 it surfaced as `CUDA error: no kernel image is available for
execution on the device` inside audio-separator's STFT). Song: Royal & the Serpent —
"Love Abuser" (3:38, `l3TETzpkDgM`), synced LRCLIB lyrics found (51 lines) →
`--instrumental-only`.

- MDX-Net (`UVR-MDX-NET-Voc_FT.onnx`, onnxruntime CPU) separation: **557.7 s** (9.3 min,
  0.36× realtime; 66.8 MB model downloaded on first run); full CLI run 573.1 s. A standalone
  run of the same song took 611 s.
- Whisper `large-v3-turbo` int8 on the same CPU, 218 s vocal stem: **359.7 s** transcription
  (1.65× realtime, 237 words, readable transcript); 618.5 s wall including model load and a
  cold 1.6 GB model download.
- Vocal bleed check (faster-whisper tiny int8, 15–30 s per stem): instrumental → 136 words of
  stock filler ("Thank you for watching…", "yeah yeah…") → `clean`; vocal stem → 500 words of
  the sung lyrics. The separated instrumental is genuinely vocal-free.
- End-to-end in the shipped 0.2.2 Linux sidecar (the AppImage's bundled server, data dir on
  the laptop, one ready song without `prep_version`): startup requeued the song, the remover
  ran on the CPU tier (progress 5 → 97 over ~9.5 min in `/api/room`) and finished
  `instrumental_generated` / `playback=generated` / `/media/backing/l3TETzpkDgM.mp3`
  (4.9 MB MP3, HTTP 200 `audio/mpeg`), keeping the 51 LRCLIB synced lines.
- On this laptop a no-lyrics song costs ≈ 9.5 min separation + ≈ 6 min Whisper (no LLM
  configured) — inside the 1800 s `remover_timeout_sec` added in 0.2.2 (the 300 s default
  killed it).

## Run

```bash
# one-time: GPU/CUDA 12 environment (torch cu132, audio-separator, faster-whisper, nvidia cu12 libs)
uv sync --project neural_karaoke

# GPU tier, with local LLM text prediction
uv run --project neural_karaoke python neural_karaoke/run.py \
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
# and SINGSONG_LLM_DISABLE_THINKING=1 (needed for the local Qwen4 thinking model); the app passes
# the Settings-saved URL/model as --llm-base-url / --llm-model on full-pipeline runs
# SINGSONG_JS_RUNTIME_PATH=/path/to/qjs gives yt-dlp the QuickJS runtime (fetch one with
#   scripts/fetch_js_runtime.py) when no Deno/Node is on PATH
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
  fewer than 8 lines downgrades the document to plain lyrics via the app's own gate. The
  Jam-ALT benchmark ([docs/lyrics-benchmark.md](lyrics-benchmark.md)) quantifies this: Qwen4
  cut WER 27.3% → 25.0% and raised line-break F1 0.473 → 0.742 on 79 songs across four
  languages, and left 15/79 on the raw transcript (13 capped repetition loops).
- **One song measured.** Thresholds (0.8 s gap, 14 words, 9 s, `-50 dB` / 40 dB gate, 4 GB
  VRAM cut-off) come from this song's word timings and Whisper's known hallucination behaviour
  (`tests/fixtures/vocal_detector_recorded.json`); the Jam-ALT benchmark exercises 79 songs in
  four languages for lyrics accuracy, but separation/alignment thresholds are still tuned on
  this song.
- **Not verified here:** Linux CUDA (only Windows used), GPU tiers other than the 3080 Ti and
  the 940MX, `onnxruntime-gpu` / DirectML separation paths, other LLM endpoints (response_format
  `json_schema` and `enable_thinking` are llama.cpp-tested; OpenAI-compatible servers that
  reject json_schema fall back to the raw transcript).
- **Packaged app:** the sidecar bundles the project files (`remover_src/`), not torch; the
  vocal remover becomes available after **Settings → Playback → Install vocal remover** (one-time ~4 GB
  download, above) or via `SINGSONG_NEURAL_KARAOKE_DIR` / `SINGSONG_NEURAL_KARAOKE_PYTHON`.
  The install was exercised end-to-end on Windows with the real uv download and sync
  (2026-12-26) and on the Linux laptop through the in-app **Install vocal remover** (2026-12-27).
- **Generated backing is the original timeline** — no alignment/shift; a generated
  instrumental is tied to its video id, and stale `backing/<video_id>.mp3` files are not yet
  pruned.
