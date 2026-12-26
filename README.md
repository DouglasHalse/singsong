# SingSong

A private karaoke host for one TV, one PC, and two USB microphones. Install the **SingSong desktop app**, finish setup in Chrome, and the TV shows a QR code for guests. The host window (HDMI) or an optional **Cast display** shows the lobby QR, queue, and synced lyrics. YouTube backing tracks play through the official embedded player and the microphones mix on the laptop. Guests search and queue songs from their phones. Every queued song shows how well prepared it is for karaoke.

This is a personal LAN-only project: no accounts, no TLS, no authentication. Do not expose it to the public internet.

## How this was built

The application code in this repository was written with Hermes Agent (Nous Research) under human direction. The human set the goal and constraints, chose and connected the TV and USB microphones, ran the real-hardware tests, and judged the audio, lyric sync, and usability results. Third-party libraries, services, lyrics, and YouTube content are **not** AI work; they are credited below and remain under their own terms. The quality thresholds in `singsong/quality.py` are heuristic constants until supported by the measurements in `docs/alignment-notes.md` — treat the "verified" tier as a label produced by those checks, not a guarantee.

## Design

The post-functional visual direction was explored with the Superdesign skill: a baseline reproduction plus four distinct mockup directions (Stage Lights, Neon Arcade, Vinyl Lounge, Midnight Minimal) were reviewed by the project owner, and the approved direction was implemented across the TV host, guest phone, setup page, `/display`/Cast receiver, and desktop control center. Canvas links and the selected direction are recorded in `docs/design/README.md`; implementation screenshots are attached to the development PR and are not committed to the repository.

## Requirements

- Windows 11 PC connected to the TV.
- Google Chrome installed (the desktop app opens karaoke pages in dedicated Chrome app windows; Chrome provides YouTube Premium sign-in, native Cast, and microphone handling).
- Two USB microphones connected to that PC (two separate audio input devices; one mic also works).
- A YouTube Premium account; sign in once in the Chrome window SingSong opens (the dedicated SingSong Chrome profile).
- Guest phones on the same Wi-Fi network as the host PC.
- Optional TV without HDMI: a Chromecast/Google TV/Cast-enabled TV on the same Wi-Fi plus a Google Cast Custom Web Receiver App ID (see `docs/cast-setup.md`). Audio and microphones remain on the laptop; Cast shows the display only. A TV browser can also open `/display?room=CODE` without Cast.
- The installed app bundles Python, FFmpeg, and all dependencies. Python/`uv`/FFmpeg are needed only for development from source.

## Install the desktop app

1. Download `SingSong_<version>_x64-setup.exe` from the latest release at `https://github.com/DouglasHalse/singsong/releases/latest` and run it. The installer is per-user and needs no admin rights.
2. Launch **SingSong** from the Start Menu or Desktop. The **SingSong control center** opens and starts its bundled local server; no terminal window appears.
3. Click **Set up SingSong**. This opens `http://localhost:8765/start` in a dedicated Chrome app window (its own profile under `%LOCALAPPDATA%\SingSongData\chrome-profile`).
4. Complete the setup cards:
   - **YouTube Premium:** click **Open YouTube**, sign into Premium inside the Chrome window SingSong opened, then click **I'm signed in**. SingSong cannot verify your Google account; this confirms it for the checklist.
   - **Microphones:** click **Enable microphone access**, allow the Chrome permission, choose Mic 1 and optional Mic 2, click **Test selected mics** and speak into each to confirm its meter moves, then click **Save microphones**.
   - **Phones and network:** choose the guest address (Auto detected IP, one of the LAN candidates, or type the PC's IP), click **Use this address** and check the QR preview on the right. If a phone cannot open the guest URL, click **Open firewall for guests** and accept the Windows UAC prompt. Open the guest URL on a phone on the same Wi-Fi, then click **I've checked from a phone**.
   - **Cast display (optional):** paste the App ID from your deployed Google Cast receiver (steps in `docs/cast-setup.md`) and click **Save Cast App ID**.
5. Click **Finish setup**, then **Open TV display** (or return to the control center and click **Start party**). Move the Chrome host window to the TV once; Chrome remembers its placement. Put it fullscreen with F11 if you like.
6. On the host window click **Start the party**. That click unlocks audio playback and starts the saved microphones for that page load; the lobby QR becomes live.
7. For a Cast TV instead of HDMI: reload `/host` after saving the Cast App ID, click **Cast display** in the host header, and pick the Cast device. Audio and microphones stay on the laptop; connect a wired speaker if needed.

Later runs: launch **SingSong** from the Start Menu or tray, then click **Start party** in the control center. The control center shows server/setup/party status, opens setup/host/logs/data, checks for updates, and can quit SingSong cleanly. Closing its window hides it to the tray; use **Quit SingSong** in the control center or tray to stop the server and exit. If port 8765 is occupied, the control center shows the server error and links to the log.

## Updating

The control center checks GitHub Releases on `DouglasHalse/singsong` on launch and via **Check for updates**. When an update is available it shows the version and release notes; **Download & install** verifies the signed update, stops the local server, installs, and relaunches. Updates are blocked while a party is active (a song is playing/preparing or the queue is non-empty) so an update cannot interrupt the queue. User data and the dedicated Chrome profile under `%LOCALAPPDATA%\SingSongData` are preserved across updates. The source repository is public; releases contain the installers, signatures, `latest.json`, and release notes, and the app embeds no GitHub token. See `docs/release.md`.

## Using it

- The TV lobby shows a QR code, the guest URL, and a room code. Phones scan the QR (or type the URL) and land on the guest page.
- A guest searches, taps a result, checks/edits **Artist** and **Song title**, and taps **Add to queue**. The first added song becomes the current song; later ones wait in order. Adding the same video twice while it is active returns "already in the queue".
- While a song is prepared, the TV shows **Preparing song** with the current phase and a Skip button. Waiting songs are prepared in the background and their cards show either the current phase or the final tier.
- Quality tiers, from lowest to highest:

| Tier | Meaning |
| --- | --- |
| No lyrics · skip suggested | No lyrics were found. The host shows a Skip / Play anyway prompt instead of auto-playing. |
| Lyrics only · no timings | Lyrics exist but cannot be highlighted reliably. Plays the original track with plain lyrics. |
| Original vocals · synced lyrics | Synced lyrics and the original video; no usable instrumental was found. |
| Instrumental · sync unverified | Instrumental + synced lyrics, but the measured alignment confidence/duration did not reach the verified thresholds. |
| Instrumental · verified sync | Instrumental + synced lyrics, with an alignment score of at least 10 and duration delta at most 12 seconds. |

- Host header controls: **Pause / Resume**, **Skip**, **Cast display** (only when a Cast App ID is configured), **Setup** (opens `/start?edit=1` in a new tab), **Microphones**. The visible YouTube player sits in the sidebar; lyrics take the main stage.
- **Cast display** (optional) casts the lobby QR, queue, preparing status, and line-synced lyrics to a Chromecast via the SingSong Custom Web Receiver. The laptop must stay awake with `/host` open; audio and microphones stay local, so use laptop speakers or a wired speaker. `/display?room=CODE` shows the same screen in a TV browser without Cast registration; `docs/cast-setup.md` covers receiver deployment and Cast console registration.
- The Microphones drawer shows the saved devices, **Enable / Restart microphones**, gain sliders, mute checkboxes, and live meters. Device selection and testing live in Setup.
- If an instrumental video cannot be embedded/played, the host falls back to the original vocal video automatically. If that also fails, it skips to the next song.
- If a microphone is unplugged or permission is denied, the party still runs; the drawer shows the error and you can fix it in Setup.

## Changing setup later

Use the **Setup** link in the host header, or **Open setup** in the control center. Microphone IDs, the advertised LAN address, confirmation steps, and the optional Cast App ID can be changed at any time; the guest URL and QR update without restarting the server.

## Commands for development

| Command | Purpose |
| --- | --- |
| `uv sync` | Install/update Python dependencies in `.venv` (includes PyInstaller). |
| `uv run python -m singsong` | Run the server in the foreground using repo `data/`; no browser opens. |
| `uv run python -m singsong.launch` | Source-run fallback: starts the server and opens `/start` or `/host` in the default Chrome profile. |
| `powershell -ExecutionPolicy Bypass -File scripts\build-sidecar.ps1` | Build the PyInstaller sidecar into `desktop/src-tauri/resources/singsong-server/` (needs FFmpeg on `PATH` or `FFMPEG_BIN_DIR`). |
| `cd desktop && npm install && npm run tauri dev` | Run the Tauri control center in development with the built sidecar. |
| `cd desktop && npm run build && npm run tauri build` | Build the NSIS installer/updater artifacts locally (requires the Tauri signing key env vars). |
| `--port 8765` | Change the port for direct `python -m singsong` runs only. |
| `--cookies-from-browser chrome` | Optional: let analysis-only yt-dlp downloads use a browser's YouTube cookies if YouTube asks for a sign-in. |

## Tests

```bash
uv run pytest -q
node --test tests/web/*.test.mjs
```

- `uv run pytest -q` runs the offline Python suite and prints `97 passed, 2 deselected`. It does not touch the network.
- `node --test tests/web/*.test.mjs` runs the pure browser/desktop-helper tests (escaping, metadata parsing, playback clock, lyric lookup/markup, microphone constraints/mixer logic, display/Cast clock sync and snapshots, update gating/progress formatting, cross-surface design-token parity) and prints `# pass 29`.
- Live diagnostics, network required: `uv run pytest -o addopts="" -m live -q`.

Releases: see `docs/release.md`. Installers and `latest.json` are published to GitHub Releases at `https://github.com/DouglasHalse/singsong/releases`.

## Privacy, limits, and legal notes

- Installed app state lives under `%LOCALAPPDATA%\SingSongData\` (`state.json`, `config.json`, `prep_cache/`, `audio_cache/`, `logs/`, and the dedicated `chrome-profile/`). The source tree uses `data/` only when running from source. `audio_cache/` is only for offset analysis and is never served to guests. Use **Clear audio cache / Clear prep cache** in the control center (or delete the folders) to reclaim space or force re-preparation. Updates and uninstall do not delete this folder.
- All playback is through the official embedded YouTube IFrame player in the Chrome app window. Audio extraction via `yt-dlp` is only for analysis, not playback. This project is private-use software; YouTube's terms, the lyrics providers' terms, and copyright still apply. Do not redistribute downloaded audio or lyrics.
- Better Lyrics (`api.betterlyrics.org`) is tried first for TTML lyrics. Cached songs work without a key; fresh fetches may be rate-limited or unavailable. LRCLIB is the fallback for synced LRC and plain lyrics.
- Audio alignment uses `audio-offset-finder`'s MFCC cross-correlation. Instrumentals that are a different arrangement or heavily edited may be rejected (classified unverified or original-vocals); this is deliberate.
- Microphone capture uses Web Audio with browser echo cancellation, noise suppression, and automatic gain control disabled for singing. A high-pass at 80 Hz, a compressor, per-mic gain, and mute are provided. Speaker feedback is still possible: keep TV volume sensible, point mics away from the TV, and mute unused mics. No feedback suppressor is included.
- Two microphones must appear as separate input devices. A single stereo USB receiver exposing both mics on one device is not supported in v1.
- Use the Chrome window/profile that SingSong opens. Microphone permission and saved device IDs belong to that Chrome profile/origin; signing into YouTube Premium in a different Chrome profile will not carry into the host window.
- Browsers require a click for microphone access and audio playback. Setup performs the permission request and device test; the **Start the party** gate on `/host` is required once per page load.
- The desktop app is packaged with PyInstaller (sidecar) and Tauri (shell). Third-party notices and license notes are in `THIRD_PARTY_NOTICES.md`; FFmpeg is bundled from an LGPL build. Updates are verified with Tauri's updater signature; the first installer is not Authenticode-signed unless a Windows certificate is added later (SmartScreen may warn on first download).
- The server binds to `0.0.0.0` so guests can reach it, but setup and host controls are restricted to localhost clients. Guests on the LAN can reach the guest page, search, queue, remove waiting songs, and the SSE stream without authentication; keep this on a trusted private network, never port-forward it.
- The Windows firewall helper launches an elevated `netsh` command via a UAC prompt. It cannot verify whether you accepted it; the phone check is the real confirmation.
- **Cast display is visual-only.** Cast support uses a Google Cast Custom Web Receiver registered in the Cast SDK Developer Console (historically a one-time non-refundable $5 developer fee, up to 48 h processing; check current terms). Unpublished receivers require registering the Cast device serial for testing; publish the receiver to remove that step. Receiver pages must be served over HTTPS; the receiver folder contains no secrets. The host must stay awake with `/host` open; a Screen Wake Lock is requested while the session is active. Cast adds latency (line-level lyrics only; roughly 100–300 ms expected) and is not used for audio, YouTube playback, or live microphone monitoring. Microphone permission/device IDs and Cast sender support live in the browser used for `/host` (use Chrome for casting). See `docs/cast-setup.md`.

## Credits and licenses

- [yt-dlp](https://github.com/yt-dlp/yt-dlp) — Unlicense; YouTube search metadata and analysis-only audio downloads.
- [audio-offset-finder](https://github.com/bbc/audio-offset-finder) — Apache-2.0; MFCC offset and standard score. Its dependency librosa/scipy/numpy stack is installed via the project.
- [LRCLIB](https://lrclib.net/) — synced/plain lyrics API.
- [Better Lyrics API](https://docs.betterlyrics.org/) — TTML synced lyrics API; its backend is GPL-3.0 and is consumed only over HTTP here.
- [PiKaraoke](https://github.com/vicwomg/pikaraoke) and [OpenHomeKaraoke](https://github.com/xuancong84/OpenHomeKaraoke) — product-flow references for TV splash/QR join/queue (no code copied; PiKaraoke had no detected license, OpenHomeKaraoke is GPL-3.0).
- [open-karaoke](https://github.com/osmanahmadxai/open-karaoke) — MIT; reference for LRCLIB timing and future Whisper-based lyric auto-sync ideas (no code copied).
- [FastAPI](https://fastapi.tiangolo.com/), [uvicorn](https://www.uvicorn.org/), [pydantic](https://docs.pydantic.dev/), [httpx](https://www.python-httpx.org/), [Segno](https://github.com/heuer/segno), [FFmpeg](https://ffmpeg.org/), and YouTube's IFrame Player API.
- [Tauri](https://tauri.app/) (desktop shell/updater), [PyInstaller](https://pyinstaller.org/) (bundled sidecar), [Google Cast Web Sender/Receiver SDKs](https://developers.google.com/cast), [Chrome](https://www.google.com/chrome/) for the karaoke windows, and [Superdesign](https://superdesign.dev/) for the post-functional design exploration (mockup directions on its canvas).
