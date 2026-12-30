# SingSong

A private karaoke host for one TV, one PC, and two USB microphones. Install the **SingSong desktop app**, complete setup in the host window, and the TV shows a QR code for guests. Guests search and queue songs from their phones, and the host window can search and queue songs too; the host window (or a remote display) shows the lobby QR, the queue and synced lyrics while YouTube backing tracks play through the official embedded player and the microphones mix on the PC.

LAN-only: no accounts, no TLS, no authentication, no telemetry. Do not expose it to the public internet.

## Features

### Phone requests
- **Join by QR** — Guests scan the QR code on the TV (or open the guest URL) and land on a phone page with no app or account. A remembered name is shown on each request.
- **Search that prefers real audio** — Official audio tracks from YouTube Music's song catalogue come first with an **Audio** badge and videos of the same recording fold into the song row. Live, remix, karaoke and cover videos stay listed with a **Video** badge (a one-time notice explains audio tracks usually sync best). Pasting a YouTube link requests that exact video — or its official song track when one matches. Queueing a song closes the search and returns to the queue.
- **Lyrics hints in search** — Every result row carries a lyrics pill before you pick it: **Word sync** (word-level timing), **Synced** (line-timed), **Text only** (plain lyrics) or **No lyrics**, and **Generated lyrics** when LRCLIB has no record and the vocal remover will transcribe the song after queueing. **Checking** shows while the lookup runs; when LRCLIB rate limits the check rows show **Not checked** and a brief yellow toast says when it retries. Search and queueing are unaffected; preparing a song can still find lyrics on the web or add timings.
- **Live queue** — **Now singing**, **Up next** (the only scrolling list), and **Recently sang** with one-tap **Sing again**. Songs already in the room are marked **Now singing** or **In queue**.
- **Remove and skip** — Swipe left on your own waiting song to remove it (Undo restores its slot), or on your playing song to skip it. **Settings → Guests → Queue control** lets every guest remove any waiting song and control the playing one.
- **Playback controls** — The **Now singing** card carries the host's **Back**, **Play/Pause** and **Skip** buttons while a song plays. **Back** restarts the current song; pressed again within the first 3 seconds, it steps back to the previously played song.
- **Share the room** — Tapping the room pill copies the join link.

### Host screen and lyrics
- **TV-ready host window** — Lobby QR, guest URL and room code; while a song is preparing or playing, a join QR stays in the right panel — beside the stage while the song is prepared and under the **Now singing** card once it plays — so late arrivals can queue without interrupting anything.
- **Scrolling synced lyrics** — The active line holds a fixed spot while the track glides up and upcoming lines stay readable. Sources with word timing (LRCLIB, Better Lyrics) highlight word by word; line-timed lyrics scroll line by line.
- **Long titles and artist lines** — The processing screen's title and artist and the lyrics header each stay on one line: a line wider than the stage scrolls across to its end and back, fading at the edges, instead of wrapping the stage or cutting the artist off. The TV display's processing screen and track header behave the same way.
- **Lyrics that fit the video** — When lyrics were timed to a different edit (a music video with a long intro is the usual case), the lines are shifted onto the queued video's own audio while the song is prepared.
- **Neural synced lyrics** — When providers only return plain lyrics, Whisper word timestamps from the song's own audio are matched against the text to estimate line timings, so the plain lyrics still scroll line by line (approximate, typically within a second or two).
- **Lyrics timeline** — A thin progress rail on the bottom edge of the lyrics with a tick at each lyric line start. Hover it to preview the line nearest the pointer (its timestamp and text, with the closest tick lit); drag across the rail to scrub — the active lyric line follows the pointer and the seek lands on release, with a single seek so a slow player never cancels itself mid-drag. Focused, ← → step 5 s, PageUp/PageDown 15 s and Home/End jump to the ends. Plain lyrics keep the rail without ticks. The TV display and Cast receiver mirror the same rail as a passive progress line — playhead and lit ticks, no controls.
- **Queue rail** — **Up next** heading with waiting count and estimated minutes, singer initials, phase and progress bar on the song being prepared, hover **×** to remove with **Undo**, and a **Recently sang** row that queues a song again. The rail lists waiting songs only; the playing song stays above the lyrics.
- **Search and queue from the host** — **Search a song** in the **Up next** rail opens the phone's search on the host window: **Audio** / **Video** badges, **Now singing** / **In queue** markers, **Recent searches**, the one-time video-track notice, and an **Add to queue** dialog with an optional **Singer** name and **Edit title & artist**. Pasting a YouTube link resolves that video, and the search window closes once a song is queued.
- **Host controls** — Mics pill, transport buttons (**Back**, **Play/Pause**, **Skip forward**), Settings and the version widget. **Back** restarts the current song, and pressed again within the first 3 seconds of a song it steps back to the previously played song — earlier songs replay instantly with their prepared lyrics and backing, and the interrupted song returns to the front of **Up next**. Lyrics own the stage; the YouTube player runs offscreen.
- **Audio mix** — **Mix** in the header opens **Master** and **Song** faders plus one level fader for each configured microphone. Master scales the whole output, Song sets the playback level of the YouTube video or generated backing, and each microphone fader sets that microphone's monitor level. Levels show as percentages and are remembered on the host computer.

### Backing tracks
- **Vocal remover (default)** — Generates the instrumental from the song's own audio with neural vocal separation and generates line-synced lyrics when none are found. Install it in one click from the **Get started** checklist or **Settings → Playback** (~8 GB incl. the speech and transcript models, stored in the SingSong data folder).
- **Generated lyrics** — **Qwen3-ASR** (default) transcribes the vocal stem with the Qwen3-ASR speech model and breaks lyric lines with the Whisper word clock (no LLM, one-time ~2.5 GB speech model and ~1.6 GB Whisper transcript model downloads); **LLM refine** has an OpenAI-compatible LLM (URL and model fields, **Test connection** button) polish the transcript into corrected lyric lines; **Raw Whisper transcript** keeps the transcription verbatim. Measured results: [docs/lyrics-benchmark.md](docs/lyrics-benchmark.md) and [docs/neural-karaoke.md](docs/neural-karaoke.md#qwen3-asr-lyric-engine-lyrics_source--qwen_asr).
- **Instrumental search** — Searches YouTube for karaoke and instrumental versions. Candidates are checked before use (auto-captions, local vocal transcription, alignment and duration): only a verified instrumental is ever played automatically; otherwise the original video plays with synced lyrics.
- **Backing switch** — The **Now singing** card shows **Backing:** with an **Instrumental / Original** toggle (the lyric header keeps just the tier badge and track title). Switch between the prepared instrumental (a verified instrumental track or a vocal-removed neural backing) and the original vocal video at any time; the quality badge and synced lyrics follow the active backing. Songs without an instrumental show **Backing: Original**.

### Remote processing
- **Remote processing** — Run the vocal remover on another machine (for example a gaming PC on the same Tailscale network) while playback, microphones and display stay on the host. Server URL and optional token save as you leave the field; a status pill shows the connection and server version, mirrored by a pill in the host header.
- **Host processing** — Turn any SingSong host into a remover server for other hosts on the network: one checkbox, port and optional token, a firewall helper, and a live status pill.

### Microphones
- Two USB microphones on the host PC, each its own audio input device (one mic also works). A single stereo USB receiver exposing both mics on one device is not supported in v1.
- Per-mic gain slider, mute checkbox and live meter; **Test selected mics** before the party.
- **Delay test** — Settings → Microphones plays short tone bursts through the speakers and shows how many milliseconds each microphone takes to hear them (the speaker-to-mic round trip). Monitoring is muted while it measures, so the tone cannot loop back. With the native monitor running the card also shows the monitor's own delay — the voice-to-speaker delay you hear while singing: about 10 ms with PipeWire, about 50 ms with WASAPI on Windows.
- On Linux with PipeWire the monitor runs natively in the sound server (`pw-loopback`) instead of through the browser: the delay between speaking and hearing yourself through the speakers drops from about 200 ms to about 10 ms. Gain and mute still apply per mic.
- On Windows the monitor runs natively in the sidecar as one WASAPI duplex stream per microphone instead of through the browser: about 50 ms between speaking and hearing yourself, with the same per-mic gain and mute.
- Tuned for singing: echo cancellation, noise suppression and automatic gain control are disabled; an 80 Hz high-pass, compressor and per-mic gain sit in the chain. No feedback suppressor is included.

### Displays
- **Remote display** — Open `http://<host>:8765/display?room=CODE` in a TV or another device's browser on the same Wi-Fi (copy it from **Settings → Display**). It shows the lobby QR, queue, lyrics and word highlighting; audio and microphones stay on the host PC.
- **Cast display** — Casts the lobby QR, queue and line-synced lyrics to a Chromecast (visual only). The Settings option is hidden for now; see [docs/cast-setup.md](docs/cast-setup.md).

### Settings and updates
- **Settings dialog** — **Get started** (only while setup is incomplete), **Playback**, **Microphones**, **Guests**, **Display**, **Appearance**, **App**. **App** holds status, data and log folders, cache clearing with sizes, diagnostics, start at login, the repository link and **Quit SingSong**.
- **Themes** — **Settings → Appearance** switches the colour theme: **Midnight** (the default), **Stage Lights**, **Neon Arcade**, **Green Room** or **Vinyl Lounge** (a light theme). The theme applies to the host window, the phone page and the TV display / Cast receiver.
- **In-app updates** — The header version widget checks GitHub Releases; when a newer version exists the update card shows release notes and **Install** downloads, installs and restarts the app (signed updater; NSIS installer on Windows, AppImage replaced in place on Linux). `.deb` installs get a link to the release page. User data is preserved.

## Song quality badges

Every queued song shows how well SingSong can prepare it. On the host screen the **Now singing** card shows a three-row quality badge — **Backing**, **Lyrics** and **Sync** — and clicking it opens a short summary explaining each part. The lyrics header keeps just the track title; the host **Up next** rail lists waiting songs only and shows no quality badges.

- **Backing** — **Original** · **Instrumental** with its alignment shift (`Instrumental -3.2s`, `Instrumental +2.4s`) · **Generated** (vocal separation).
- **Lyrics** — **Found** (LRCLIB / Better Lyrics) · **Generated** (from the song's own audio) · **None**.
- **Sync** — **Synced · word / line / inferred**, **Text only**, **None**.

Guest phones and the TV display's **Up next** cards keep the tier badges below. The TV display shows the playing song's quality as a horizontal **Backing / Lyrics / Sync** bar under the track title.

| Badge | What plays |
| --- | --- |
| No lyrics · skip suggested | No lyrics were found; the host asks Skip / Play anyway instead of auto-playing. |
| Lyrics only · no timings | Lyrics exist without reliable timings; the original track plays with plain lyrics. |
| Neural synced lyrics | Plain lyrics whose line timing was estimated from the song's own audio with Whisper; the text scrolls line by line and the original track plays. |
| Original vocals · synced lyrics | Synced lyrics over the original video; no usable instrumental was found. |
| Original vocals · instrumental unverified | An instrumental candidate was found but not verified; the original video plays with synced lyrics and the candidate is never auto-played. |
| Neural instrumental · synced lyrics | The vocal remover generated the backing track (and lyrics when needed) from the song's own audio. |
| Instrumental · verified sync | A verified instrumental with synced lyrics and a clean vocal check. |

## Install

### Requirements
- A Windows 11 PC or a Linux x86_64 PC (Ubuntu 22.04+ / Debian 12+) connected to the TV.
- Google Chrome (Microsoft Edge works on Windows; on Linux, Chromium works too, but a snap-confined Chromium may not be able to use the SingSong profile — Google Chrome is recommended).
- Two USB microphones on that PC (separate audio input devices; one mic also works).
- A YouTube Premium account, signed in once in the host window SingSong opens.
- Guest phones on the same Wi-Fi network as the host PC.
- The installed app bundles Python, FFmpeg and all dependencies — no Python, `uv` or FFmpeg needed.

### Windows
1. Download `SingSong_<version>_x64-setup.exe` from the [latest release](https://github.com/DouglasHalse/singsong/releases/latest) and run it (per-user installer, no admin rights).
2. Launch **SingSong** from the Start Menu. The tray icon starts the bundled local server and the host screen opens in a dedicated Chrome or Edge app window (`%LOCALAPPDATA%\SingSongData\chrome-profile`).
3. Complete the **Get started** checklist in **Settings**:
   - **YouTube Premium** — press **Sign in with Google** and sign in inside the window SingSong opens; the button then shows **Signed in as <email>**.
   - **Vocal remover (recommended)** — install it in one click (one-time ~8 GB download, including the Qwen3-ASR speech model and the Whisper transcript model), or choose **Use instrumental search instead**: SingSong then looks for existing instrumental videos on YouTube and may not find one for every song.
   - **Microphones** — allow the microphone permission, choose Mic 1 and optional Mic 2, test the meters, save.
   - **Phones and network** — choose the guest address, check the QR preview, open the firewall for guests (Windows UAC prompt), and verify the guest URL opens on a phone.
4. Back on the host screen, click **Enable sound & microphones** once per page load to unlock playback and start the saved microphones.

Closing the host window leaves the server running from the tray; reopen it from the tray icon, or quit with **Settings → App → Quit SingSong**.

### Linux
- **AppImage** — download `SingSong_<version>_amd64.AppImage`, `chmod +x` it and run it (`--appimage-extract-and-run` if the system lacks FUSE). The first launch unpacks the bundled server into `~/.local/share/SingSongData/runtime/<version>/`.
- **.deb** — `sudo apt install ./SingSong_<version>_amd64.deb` (APT pulls the WebKitGTK, GTK and AppIndicator dependencies). Upgrade by installing the newer package; `.deb` installs have no in-app updater.
- Setup is the same **Get started** checklist. For the firewall, SingSong detects `ufw` or `firewalld` and shows the exact `sudo` command (and can open the polkit password prompt when available).
- The tray icon needs an AppIndicator host (Ubuntu ships one; GNOME needs the AppIndicator extension). Without a tray, stop the app with **Settings → App → Quit SingSong**.

User data lives in `%LOCALAPPDATA%\SingSongData` (Windows) or `~/.local/share/SingSongData` (Linux), never in the install directory, and survives updates.

## Documentation

| Document | Contents |
| --- | --- |
| [docs/settings.md](docs/settings.md) | Settings dialog reference |
| [docs/neural-karaoke.md](docs/neural-karaoke.md) | Vocal remover: models, install, generated lyrics |
| [docs/remote-processing.md](docs/remote-processing.md) | Remote processing and Host processing |
| [docs/lyrics-benchmark.md](docs/lyrics-benchmark.md) | Generated-lyrics benchmark (raw Whisper vs LLM refine) |
| [docs/alignment-notes.md](docs/alignment-notes.md) | Alignment calibration measurements |
| [docs/cast-setup.md](docs/cast-setup.md) | Cast display receiver setup |
| [docs/linux-support.md](docs/linux-support.md) | Linux support notes |
| [docs/validation-notes.md](docs/validation-notes.md) | Hardware and desktop validation notes |
| [docs/release.md](docs/release.md) | Release process |

## Development

```sh
uv sync
uv run python -m singsong          # server in the foreground, repo data/ folder
uv run python -m singsong.launch   # server + open /host in the default browser
```

| Command | Purpose |
| --- | --- |
| `bash scripts/install.sh` | Linux source-run setup (checks uv/FFmpeg/Chrome, runs `uv sync`) |
| `powershell -ExecutionPolicy Bypass -File scripts\build-sidecar.ps1` | Windows sidecar build into `desktop/src-tauri/resources/singsong-server/` |
| `bash scripts/build-sidecar.sh` | Linux sidecar build |
| `cd desktop && npm install && npm run tauri dev` | Run the Tauri tray shell in development |
| `cd desktop && npm run build && npm run tauri build` | Build the NSIS installer (Windows) or AppImage + `.deb` (Linux) |
| `--port 8765` | Change the port for direct `python -m singsong` runs |
| `--cookies-from-browser chrome` | Optional cookies for analysis-only yt-dlp downloads |

Tests (offline):

```sh
uv run pytest -q
node --test tests/web/*.test.mjs
```

Live network checks: `uv run pytest -o addopts="" -m live -q`.

## Privacy and legal notes

- **LAN-only.** Setup and host controls are restricted to localhost; guest endpoints (phone page, search, queue, SSE stream) are open to the local network without authentication. Keep this on a trusted private network and never port-forward it.
- **Playback** uses the official embedded YouTube IFrame player. Audio extraction via `yt-dlp` is for analysis only and never served to guests. YouTube's terms, the lyrics providers' terms and copyright still apply — do not redistribute downloaded audio or lyrics.
- **Lyrics** come from LRCLIB and the Better Lyrics API; no API keys are involved. Word-timed records are only used when they match the song within 3 seconds of the video's duration. Requests identify as `SingSong/<version>` with the project link and SingSong's registered client-side app id (`Lrclib-App-Id`), lifting LRCLIB's per-IP allowance from about 90 to about 180 requests per minute; set `SINGSONG_LRCLIB_APP_ID` to use your own registration.
- **Local analysis only.** Instrumental vocal verification and the lyrics timing check transcribe audio on this PC with `faster-whisper` (CPU); nothing is uploaded. The Whisper `tiny` model is downloaded once from Hugging Face into the data folder.
- **Microphones** are captured with Web Audio (echo cancellation, noise suppression and AGC off for singing). On Linux with PipeWire (`pw-loopback`, about 10 ms) and on Windows with WASAPI streams in the sidecar (about 50 ms) the monitor is routed natively instead of through Web Audio. Speaker feedback is still possible: keep TV volume sensible, point mics away from the TV and mute unused mics. Two mics must be separate input devices; a single stereo USB receiver is not supported in v1.
- **Use the host window SingSong opens** — microphone permission and the YouTube sign-in belong to that dedicated profile.
- **Storage** lives in the SingSong data folder; clear the audio and processing caches from **Settings → App** (they leave `vocal_cache/` and `models/` in place).
- **Installers** are signed with the Tauri updater key and published with a combined `latest.json`; the Windows installer is not Authenticode-signed (SmartScreen may warn on first download). Third-party notices and licenses: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## How this was built

The application code in this repository was written with Hermes Agent (Nous Research) under human direction. The human set the goal and constraints, chose and connected the TV and USB microphones, ran the real-hardware tests, and judged the audio, lyric sync, and usability results. Third-party libraries, services, lyrics, and YouTube content are **not** AI work; they are credited below and remain under their own terms. The quality thresholds in `singsong/quality.py` are heuristic constants until supported by the measurements in `docs/alignment-notes.md` — treat the "verified" tier as a label produced by those checks, not a guarantee.

## Credits and licenses

- [yt-dlp](https://github.com/yt-dlp/yt-dlp) — Unlicense; YouTube search metadata and analysis-only audio downloads.
- [QuickJS-ng](https://github.com/quickjs-ng/quickjs) — MIT; the bundled JavaScript runtime (v0.19.0, sha256 pinned) that lets yt-dlp solve YouTube's player challenges.
- [audio-offset-finder](https://github.com/bbc/audio-offset-finder) — Apache-2.0; MFCC offset and standard score.
- [LRCLIB](https://lrclib.net/) — synced and plain lyrics API, word-timed `lyricsfile` YAML.
- [Better Lyrics API](https://docs.betterlyrics.org/) — TTML synced lyrics API (backend GPL-3.0, consumed over HTTP only).
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper) / [CTranslate2](https://github.com/OpenNMT/CTranslate2) — MIT; local CPU transcription for vocal verification, lyric timing and generated lyrics. Whisper `tiny` weights (`Systran/faster-whisper-tiny`, MIT, from [OpenAI Whisper](https://github.com/openai/whisper)) are prefetched in the background at app start, not redistributed.
- [llama.cpp](https://github.com/ggml-org/llama.cpp) — MIT; the Vulkan `llama-server` build that runs the Qwen3-ASR speech model locally (downloaded at runtime, not redistributed). [Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR) — Apache-2.0; the `Qwen3-ASR-1.7B` GGUF weights and projector from [ggml-org/Qwen3-ASR-1.7B-GGUF](https://huggingface.co/ggml-org/Qwen3-ASR-1.7B-GGUF) are downloaded at runtime, not redistributed.
- [PiKaraoke](https://github.com/vicwomg/pikaraoke) and [OpenHomeKaraoke](https://github.com/xuancong84/OpenHomeKaraoke) — product-flow references (no code copied; PiKaraoke had no detected license, OpenHomeKaraoke is GPL-3.0).
- [open-karaoke](https://github.com/osmanahmadxai/open-karaoke) — MIT; reference for LRCLIB timing and lyric auto-sync ideas (no code copied).
- [FastAPI](https://fastapi.tiangolo.com/), [uvicorn](https://www.uvicorn.org/), [pydantic](https://docs.pydantic.dev/), [httpx](https://www.python-httpx.org/), [Segno](https://github.com/heuer/segno), [FFmpeg](https://ffmpeg.org/), and YouTube's IFrame Player API.
- [Tauri](https://tauri.app/) (desktop shell), [PyInstaller](https://pyinstaller.org/) (bundled sidecar), [Google Cast Web Sender/Receiver SDKs](https://developers.google.com/cast), [Chrome](https://www.google.com/chrome/) or Microsoft Edge for the host window, and [Superdesign](https://superdesign.dev/) for the design exploration (approved direction: Midnight Minimal; see [docs/design/README.md](docs/design/README.md)).

Releases: https://github.com/DouglasHalse/singsong/releases — see [docs/release.md](docs/release.md).
