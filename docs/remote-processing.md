# Remote processing (use another PC's GPU)

SingSong's vocal remover can run on another machine — for example a gaming PC on the same
Tailscale network — while the karaoke host (microphones, playback, display, Cast) stays on the
laptop. The host keeps doing everything else; only the neural separation (and Whisper/LLM text
prediction for songs without lyrics) moves to the strong PC.

## How it works

- The strong PC runs the **remover server**: `python -m singsong.remover_server`
  (`singsong/remover_server.py`). It wraps the same `NeuralBackingRemover` the app uses locally
  (same CLI, models, MP3 encoding), processes one job at a time and exposes a small HTTP API.
- The host app selects it in **Settings → Playback → Backing track → Vocal remover → Processing → Remote processing**
  and enters the server URL (for example `https://singsong.douglashalse.com`). For a queued song
  the host fetches the audio into `audio_cache/` as usual, uploads the file to the server, polls
  job progress (shown in the 0–100 % badge), downloads the MP3 and generated lyrics, and stores
  them exactly like a local run (`tier=instrumental_generated`, `/media/backing/<video_id>.mp3`).
- **Local processing stays the default**: Processing → **Local processing**. The choice is stored in
  `config.json` as `remover_location` (`local` | `remote`), `remover_remote_url` and
  `remover_remote_token`.
- Switching local / remote processing, URL or token requeues waiting songs (the prep cache key
  includes `remote:<url>`; local cache keys are unchanged).
- A remote failure (unreachable server, job error, timeout) is treated like any remover failure:
  that song falls back to instrumental search; nothing else breaks. Every started job is bounded
  and ends `done` or `error` with a reason: the remover CLI hard-exits on a fatal error, the
  worker stops it when it makes no progress for 4 minutes while computing (model loads and
  downloads are exempt) or when the job deadline passes (the remover timeout minus 30 s, so the
  worker answers before the host's own timeout), and a stalled or crashed run reports the
  stderr tail.

## On the strong PC (server)

Prerequisites: the SingSong repo checkout with the `neural_karaoke` environment
(`uv sync --project neural_karaoke`, the same environment the local vocal remover uses — the
CUDA tier runs on this PC's GPU), FFmpeg on `PATH` or `--ffmpeg-dir`, and the models in
`<data-dir>/models` (downloaded on first use; pointing `--data-dir` at an existing SingSong data
folder avoids re-downloading them).

Windows (PowerShell/cmd):

```
cd C:\path\to\singsong
uv run python -m singsong.remover_server ^
  --data-dir "%LOCALAPPDATA%\SingSongData" ^
  --host 0.0.0.0 --port 8790
```

Linux: the same with `--data-dir ~/.local/share/SingSongData`.

Options: `--data-dir` (jobs/ and backing/ work files; default `data/remover-server`),
`--models-dir` (default `<data-dir>/models`), `--audio-cache`, `--host` (default `127.0.0.1`),
`--port` (default `8790`), `--token` or env `SINGSONG_REMOVER_TOKEN` (bearer auth), `--max-jobs`
(finished jobs kept before pruning, default 20), `--remover-timeout-sec` (default 1800),
`--ffmpeg-dir` (directory with ffmpeg prepended to `PATH`).

LLM lyrics: for `llm_refine` the worker passes its own `SINGSONG_LLM_BASE_URL` /
`SINGSONG_LLM_MODEL` (plus `SINGSONG_LLM_API_KEY`, `SINGSONG_LLM_DISABLE_THINKING`) environment to
the CLI; `/api/health` reports `llm: true|false`. The host's LLM URL/model fields under **Settings → Playback** apply
to local processing only; with Remote processing the server's own LLM settings are used and the host
section hides those fields.

## Sharing from the app (Settings -> Host processing)

A host that already has the vocal remover installed can act as the remover server itself;
no checkout or terminal is needed. Under **Settings -> Playback -> Backing track -> Vocal remover ->
Processing** turn on **Host processing** (below Local processing / Remote processing):

- The app serves the standalone worker API (`/api/health`, `/api/jobs`, ...) on its own port
  (default 8790) from inside the app process, sharing this app's data folder (`models/`,
  `audio_cache/`, `backing/`, `jobs/`), its local remover runtime and its configured LLM
  (`llm_url`/`llm_model`), so models already installed for Local processing are reused.
- **Port** and an optional **Token** (bearer auth, same as `--token` on the standalone worker)
  save when the field loses focus (or Enter is pressed) — there is no Save button — or with the
  toggle. The status pill shows the state: green **Serving on** `http://<this-pc-ip>:<port>`
  (hover for the instruction to give the other host; the guest address from **Settings → Guests** is used when
  one is set), grey **Not sharing this PC**, or the failure text (e.g. port already in use).
- **Open firewall for this port** runs the same firewall helper as the guest-network step
  (Windows asks for UAC; ufw/firewalld are checked on Linux); its feedback appears beside the
  button.
- The sharing PC needs the vocal remover installed; the toggle is disabled with a hint
  until it is. Jobs queue separately from this PC's own prep (`ThreadPoolExecutor(1)`), and a
  shared job and a local prep run for the same video serialize so their `backing/` work folder
  never collides. The share restarts with the app when it was left on.
- Config keys: `remover_share`, `remover_share_port`, `remover_share_token`; setup payload
  `vocal_remover.share` (`enabled`, `running`, `port`, `url`, `token`, `error`); firewall
  helper `POST /api/remover/share/firewall`. On the other host use **Remote processing** exactly as
  with the standalone worker (enter the scheme explicitly for plain HTTP on the LAN).
- The standalone `python -m singsong.remover_server` (above) is still the option for a PC
  that does not run the SingSong app; if it already holds port 8790 on the sharing PC, pick
  another port (or stop it first) or the toggle reports `Port 8790 is already in use.`

### Reaching the server from the host

1. **Plain HTTP on the tailnet**: bind the Tailscale address (`--host 100.x.y.z`) or `0.0.0.0`,
   allow TCP 8790 inbound in the PC's firewall, and use
   `http://<tailscale-ip-or-magicdns-name>:8790` as the URL under **Settings → Playback** (Remote processing).
2. **HTTPS through a reverse proxy** (recommended, and what `https://singsong.douglashalse.com`
   would be): keep the worker on `--host 127.0.0.1`, run Caddy (or another TLS proxy) on the same
   PC restricted to the tailnet, and proxy to `127.0.0.1:8790`, for example:

   ```
   singsong.douglashalse.com {
       reverse_proxy 127.0.0.1:8790
   }
   ```

   with the DNS name pointing at the PC's Tailscale address (MagicDNS / `tailscale cert` or a
   public DNS A record for the tailnet IP). Open only the proxy's listening port (443) in the
   firewall.

The server speaks plain HTTP/1.1 JSON; uploads are the song's cached audio (~3–6 MB), responses
are polled with ordinary GETs (no websockets, default body limits are fine).

## On the karaoke host

**Settings → Playback → Backing track → Vocal remover → Processing**:

- **Local processing** — run the vocal remover on this computer (default).
- **Remote processing** — request processing from a remote processing server; shows **Server URL**
  and an optional **Token**; a bare host
  (`singsong.douglashalse.com`) is stored as `https://singsong.douglashalse.com` (write
  `http://…` explicitly for a plain-HTTP tailnet address). There is no Save button: the URL and
  token are stored when the field loses focus (or Enter is pressed), and a status pill under the
  fields probes `GET {url}/api/health` automatically — **Connected · v0.3.8** on success (hover
  for the full ready message, including whether the server has an LLM), otherwise the failure
  text (unreachable, HTTP 401, not a remover server, not ready).
- With Remote processing selected the host no longer needs the local vocal-remover environment;
  the local **Install vocal remover** panel remains available for switching back to Local processing.

## Worker API

- `GET /api/health` →
  `{"app": "singsong-remover", "server_version": "0.2.2", "status": "ready"|"missing", "reason": null|str, "llm": bool}`
- `POST /api/jobs` with
  `{"video_id", "artist", "title", "duration_sec", "lyrics_known", "lyrics_source", "web_lyrics"}`
  → `201 {"id", "state": "awaiting_audio"}`
- `PUT /api/jobs/{id}/audio` with the raw audio bytes (≤ 256 MB) → `{"id", "state": "queued"}`
- `GET /api/jobs/{id}` → `{"id", "state": "awaiting_audio"|"queued"|"running"|"done"|"error",
  "progress": 0–100, "error", "video_id", "title", "artist", "created_at", "updated_at"}`
- `GET /api/jobs/{id}/result` → `{"lyrics": <LyricsDoc>|null, "seconds", "model", "device"}`
  (`409` until the job is done)
- `GET /api/jobs/{id}/audio` → the instrumental MP3 (`audio/mpeg`; `409` until done)
- `DELETE /api/jobs/{id}` → drop a job and its files; a running job's remover process is stopped

With `--token` / `SINGSONG_REMOVER_TOKEN` every request must send
`Authorization: Bearer <token>` (otherwise `401`).

## Security and cleanup

The server has no authentication unless a token is configured. Keep it on the tailnet (bind the
Tailscale address or reverse-proxy it from the tailnet only) and never expose it to the public
internet. Uploaded audio and results live under `<data-dir>/jobs/<job_id>/` and
`<data-dir>/backing/`; finished jobs are pruned past `--max-jobs` (oldest first) and `DELETE`
removes one immediately. Nothing is uploaded anywhere else: the worker only runs the local
pipeline.

## Verified (2026-12-27)

- Windows gaming PC (RTX 3080 Ti) as the worker; a second SingSong instance on the same PC as
  the host (`backing_mode=vocal_remover`, `remover_location=remote`,
  `remover_remote_url=http://127.0.0.1:8790`): "Love Abuser" (LRCLIB synced lyrics) went
  `separating_vocals` 5 → 97 → ready with `tier=instrumental_generated`,
  `playback=generated`, `/media/backing/l3TETzpkDgM.mp3` (4,493,742 bytes, `audio/mpeg`) and the
  51 synced lines kept; worker job log: `device cuda, model vocals_mel_band_roformer.ckpt`.
- That separation took 260 s only because the local Qwen4-35B llama-server held 11.9 GB of the
  12 GB VRAM concurrently; with the GPU free the same CLI separation is ~8 s
  (`docs/neural-karaoke.md`). The remote path adds just the audio upload, polling and MP3
  download.
- Failure path: with the server URL pointed at a closed port, prep logged
  `vocal remover failed for 'Turn': remote vocal remover request failed: … ; using instrumental
  search` and continued with instrumental search; changing the URL back requeued the waiting
  song.
- `POST /api/remover/remote/test` (the Remote processing status-pill probe) returned
  `{"ok": true, "message": "Remote vocal remover ready (0.2.2; …)"}` from the running worker.
- **Laptop → gaming PC over Tailscale**: the laptop (100.87.89.33) reached the worker at
  `http://100.98.113.89:8790` (health 200 in 47 ms; worker log shows the request sources as
  100.87.89.33) and ran "Turn" (3,328,938-byte cached audio) through the API: upload accepted,
  progress 0→100, job `96704fe0cf83435a` `done` in 25.0 s on `device cuda`
  (`vocals_mel_band_roformer.ckpt`), `result.seconds=25.03`; the instrumental MP3 came back
  4,529,765 bytes `audio/mpeg` (206.25 s, 175 kb/s, mean volume −17.5 dB), total wall 27.2 s.
  This required the one-time Windows firewall rule `New-NetFirewallRule -DisplayName "SingSong
  remover server (TCP 8790)" -Direction Inbound -Protocol TCP -LocalPort 8790 -Action Allow
  -Profile Any` on the gaming PC.
- Not verified yet: HTTPS through a reverse proxy (Caddy for `singsong.douglashalse.com`), the
  bearer-token flow against the real worker, and a no-lyrics song through the remote worker
  (remote Whisper/LLM text prediction).
