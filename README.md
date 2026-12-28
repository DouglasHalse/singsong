# SingSong

A private karaoke host for one TV, one PC, and two USB microphones. Install the **SingSong desktop app**, finish setup in Chrome, and the TV shows a QR code for guests. The host window (HDMI) or an optional **Cast display** shows the lobby QR, queue, and synced lyrics. YouTube backing tracks play through the official embedded player and the microphones mix on the laptop. Guests search and queue songs from their phones. Every queued song shows how well prepared it is for karaoke.

This is a personal LAN-only project: no accounts, no TLS, no authentication. Do not expose it to the public internet.

## How this was built

The application code in this repository was written with Hermes Agent (Nous Research) under human direction. The human set the goal and constraints, chose and connected the TV and USB microphones, ran the real-hardware tests, and judged the audio, lyric sync, and usability results. Third-party libraries, services, lyrics, and YouTube content are **not** AI work; they are credited below and remain under their own terms. The quality thresholds in `singsong/quality.py` are heuristic constants until supported by the measurements in `docs/alignment-notes.md` — treat the "verified" tier as a label produced by those checks, not a guarantee.

## Design

The post-functional visual direction was explored with the Superdesign skill: a baseline reproduction plus four distinct mockup directions (Stage Lights, Neon Arcade, Vinyl Lounge, Midnight Minimal) were reviewed by the project owner, and the approved direction was implemented across the TV host (with its Settings dialog), guest phone, `/display`/Cast receiver, and the desktop shell's fallback window. Canvas links and the selected direction are recorded in `docs/design/README.md`; implementation screenshots are attached to the development PR and are not committed to the repository.

## Requirements

- Windows 11 PC connected to the TV, or a Linux x86_64 PC (Ubuntu 22.04+ / Debian 12+, see [Install on Linux](#install-on-linux-appimage)).
- Google Chrome installed (the desktop app opens karaoke pages in dedicated Chrome app windows; Chrome provides YouTube Premium sign-in, native Cast, and microphone handling). On Linux, Chromium also works but a snap-confined Chromium may not be able to use the SingSong profile — Google Chrome is recommended.
- Two USB microphones connected to that PC (two separate audio input devices; one mic also works).
- A YouTube Premium account; sign in once in the Chrome window SingSong opens (the dedicated SingSong Chrome profile).
- Guest phones on the same Wi-Fi network as the host PC.
- Optional TV without HDMI: open the **Remote display** address from **Settings → Display** (`http://<host>:8765/display?room=CODE`) in the TV's browser on the same Wi-Fi. It shows the lobby QR, queue and lyrics; audio and microphones remain on the laptop. Chromecast/Cast receiver support exists in the codebase, but its Settings option is hidden for now (`docs/cast-setup.md`).
- The installed app bundles Python, FFmpeg, and all dependencies. Python/`uv`/FFmpeg are needed only for development from source.
- Desktop environment on Linux: WebKitGTK 4.1 + GTK 3 (present on Ubuntu/Debian desktops) and, for the tray icon, an AppIndicator/StatusNotifier host such as `libayatana-appindicator3` (GNOME needs the AppIndicator extension; Ubuntu includes it). Without a tray host the app still runs; see the Linux notes below.

## Install the desktop app

1. Download `SingSong_<version>_x64-setup.exe` from the latest release at `https://github.com/DouglasHalse/singsong/releases/latest` and run it. The installer is per-user and needs no admin rights.
2. Launch **SingSong** from the Start Menu or Desktop. The tray icon starts the bundled local server (no terminal window appears) and the **host screen** opens directly in a dedicated Chrome app window (`http://localhost:8765/host`, its own profile under `%LOCALAPPDATA%\SingSongData\chrome-profile`).
3. On first launch the host screen shows the **Set up SingSong** gate. Click **Open setup** (or the highlighted **Settings** button in the header) to open **Settings** on its **Get started** guide. The Settings button stays highlighted while setup is needed.
4. Complete the three **Get started** steps (each button opens the matching category):
   - **YouTube Premium:** click **Open YouTube**, sign into Premium inside the Chrome window SingSong opened, then click **I'm signed in**. SingSong cannot verify your Google account; this confirms it for the checklist. The same control lives under **Playback**.
   - **Microphones:** click **Set up microphones** to open the **Microphones** category, then click **Enable microphone access**, allow the Chrome permission, choose Mic 1 and optional Mic 2, click **Test selected mics** and speak into each to confirm its meter moves, then click **Save microphones**.
   - **Phones and network:** click **Open guests** to open the **Guests** category; choose the guest address (Auto detected IP, one of the LAN candidates, or type the PC's IP), click **Use this address** and check the QR preview. If a phone cannot open the guest URL, click **Open firewall for guests** and accept the Windows UAC prompt. Open the guest URL on a phone on the same Wi-Fi, then click **I've checked from a phone**.
   - **Remote display (optional):** open **Display** and open the shown address in a TV or another device's browser on the same Wi-Fi; audio and microphones stay on the device running SingSong. (The Cast display option is hidden in Settings for now.)
5. Back on **Get started**, click **Finish setup**. The guide disappears and the Settings button highlight clears; move the Chrome host window to the TV once and put it fullscreen with F11 if you like.
6. On the host screen click **Enable sound & microphones**. That click unlocks audio playback and starts the saved microphones for that page load; the lobby QR becomes live.
7. For a Cast TV instead of HDMI: click **Cast display** in the host header and pick the Cast device. Audio and microphones stay on the laptop; connect a wired speaker if needed.

Later runs: launch **SingSong** from the Start Menu or tray; the host screen opens directly. Closing the host window only closes that window — the tray shell and server keep running, so a Cast party continues; click the tray icon (**Open SingSong**) to reopen it. **Quit SingSong** in **Settings → App** (or the tray menu) stops the server and exits. If port 8765 is occupied, a fallback window shows the server error and the log location; the host screen shows "Could not reach the SingSong server." when the server stops mid-run.

### Install on Linux (AppImage)

Supported: Ubuntu 22.04+ or Debian 12+ on x86_64 (glibc 2.35 or newer) with a desktop environment. The AppImage bundles Python, FFmpeg and the sidecar, so the host needs no Python, `uv`, Node, Rust or FFmpeg.

1. Download `SingSong_<version>_amd64.AppImage` from the latest release at `https://github.com/DouglasHalse/singsong/releases/latest` and make it executable: `chmod +x SingSong_<version>_amd64.AppImage`.
2. Run `./SingSong_<version>_amd64.AppImage` (or use `--appimage-extract-and-run` if the system lacks FUSE). The tray icon starts the bundled local server (no terminal is needed) and the **host screen** opens directly in a dedicated Chrome app window using `~/.local/share/SingSongData/chrome-profile`. On first launch (once per version) the AppImage unpacks its bundled server and FFmpeg into `~/.local/share/SingSongData/runtime/<version>/` — this takes a few seconds. App, state, caches, logs and the dedicated Chrome profile live in `~/.local/share/SingSongData` (or `$XDG_DATA_HOME/SingSongData`), never inside the AppImage.
3. On first launch the host screen shows the **Set up SingSong** gate. Click **Open setup** (or the highlighted **Settings** button in the header) to open **Settings** on its **Get started** guide. The Settings button stays highlighted while setup is needed.
4. Complete the same three **Get started** steps as Windows:
   - **YouTube Premium:** click **Open YouTube**, sign into Premium in the SingSong Chrome window, then click **I'm signed in**. Signing in with a different Chrome profile does not carry into the host window.
   - **Microphones:** open the **Microphones** category and enable microphone access in that Chrome window, choose Mic 1 / optional Mic 2, test the meters, save.
   - **Phones and network:** open the **Guests** category, choose the guest address, click **Use this address**, and check the QR preview. SingSong detects `ufw` or `firewalld` and shows the state and command there: `sudo ufw allow 8765/tcp`, or `sudo firewall-cmd --permanent --add-port=8765/tcp && sudo firewall-cmd --reload`. If polkit is available on the desktop, **Open firewall for guests** opens the system password prompt (`pkexec`) with that command; otherwise copy the command shown into a terminal. If neither backend is present, SingSong suggests `sudo iptables -I INPUT -p tcp --dport 8765 -j ACCEPT` (or the nftables equivalent), made persistent in your distribution's firewall configuration. The phone check (**I've checked from a phone**) is the real confirmation. Never port-forward SingSong to the internet.
   - **Remote display (optional):** open **Display** and open the shown address in a TV or another device's browser on the same Wi-Fi; audio and microphones stay on the device running SingSong. (The Cast display option is hidden in Settings for now.)
5. Back on **Get started**, click **Finish setup**; put the host window on the TV and press F11 for fullscreen if you like.
6. Click **Enable sound & microphones** in the host screen once; that click unlocks audio playback and the microphones and makes the lobby QR live.
7. For a Cast TV: click **Cast display**, pick the Cast device (audio stays on the laptop).

### Install from the .deb package (optional)

`SingSong_<version>_amd64.deb` installs the same app with a desktop menu entry and icon: `sudo apt install ./SingSong_<version>_amd64.deb` (APT installs the declared WebKitGTK, GTK and AppIndicator dependencies). Like the AppImage, the `.deb` ships the bundled server as a compressed archive that is unpacked once per version into `~/.local/share/SingSongData/runtime/<version>/` on first launch. There is **no in-app installer**: the header version widget highlights when a newer release exists and its update card links to the GitHub release page. Upgrade by downloading the new `.deb` or AppImage from GitHub Releases and installing it with `sudo apt install ./SingSong_<version>_amd64.deb`; user data in `~/.local/share/SingSongData` is preserved. Uninstall with `sudo apt remove sing-song`.

### Linux desktop notes

- **Tray:** the desktop shell lives in the tray (menu: **Open SingSong**, **Quit SingSong**; left click reopens the host screen). It needs an AppIndicator/StatusNotifier host (`libayatana-appindicator3`); GNOME requires the AppIndicator shell extension (Ubuntu enables it by default). If no tray host exists, SingSong still starts and opens the host screen; use **Settings → App → Quit SingSong** to stop the server and exit.
- **Autostart at login:** the checkbox in **Settings → App** writes `~/.config/autostart/SingSong.desktop`. Unchecking it removes the entry. If you delete or move the AppImage, uncheck the box first (or delete that file) so login does not try to start a missing file.
- **Open logs / Open data folder:** **Settings → App → Files** opens `~/.local/share/SingSongData/logs` and the data folder through `xdg-open` (needs `xdg-utils`; it is part of standard desktop installs).
- **Chrome discovery and snap caveat:** SingSong looks on `PATH` for `google-chrome`, `google-chrome-stable`, `chromium`, `chromium-browser` and checks `/usr/bin/...`, `/usr/local/bin/google-chrome`, `/opt/google/chrome/chrome` and `/snap/bin/chromium`. Snap-confined Chromium can be blocked from using `~/.local/share/SingSongData/chrome-profile`; if the karaoke window does not open or cannot retain your YouTube sign-in, install Google Chrome (`google-chrome-stable`) and reopen SingSong (the fallback window and **Settings → App → Show diagnostics** show which browser was found).
- **Quitting:** closing the host window only closes that window (the tray shell and server keep running); **Quit SingSong** in **Settings → App** or the tray menu asks the server to shut down gracefully, waits for its exit, and exits the app. **Settings → App → Show diagnostics** reports app/server versions, OS/distribution, Chrome path, sidecar path, data root and the last server error.
- **Updates:** see [Updating](#updating) — the header version widget highlights available releases and its update card links to the GitHub release page.

## Updating

The host header shows the running version as a version widget. Three seconds after launch, then every six hours and whenever the browser comes back online, the host page asks the public GitHub Releases API for `DouglasHalse/singsong` for the latest release; **Check now** in the update card runs the check immediately. When a newer version exists the version widget highlights; clicking it opens the update card with the release notes. In the desktop app the primary button is **Install v<new>**: the local server records the request, the desktop shell runs the signed Tauri updater against `latest.json`, the card shows `Downloading v<new>… n%` → `Installing…` → `Restarting SingSong…`, and the app restarts into the new version (the AppImage is replaced in place on Linux; the NSIS installer runs on Windows). When the server runs without the desktop shell, or on a `.deb` install, the button stays **Download v<new>** and opens the GitHub release page in a new tab. Failed or offline checks stay silent (the widget simply stays unhighlighted). User data and the dedicated Chrome profile under `%LOCALAPPDATA%\SingSongData` (Windows) or `~/.local/share/SingSongData` (Linux) are preserved across upgrades. The source repository is public; releases contain the Windows installer, the Linux AppImage and `.deb`, their signatures, a single `latest.json` with both `windows-x86_64` and `linux-x86_64` entries, and release notes; the app embeds no GitHub token. See `docs/release.md`.

## Using it

- The TV lobby shows a QR code, the guest URL, and a room code. Phones scan the QR (or type the URL) and land on the guest page. While a song is playing, the host's **Now singing** card carries the same join QR underneath it, so late arrivals can scan and add songs without interrupting playback.
- A guest searches, taps a result, checks/edits **Artist** and **Song title** when needed, and taps **Add to queue**. The first added song becomes the current song; later ones wait in order. Adding the same video twice while it is active returns "already in the queue", and results already in the room are marked **Now singing** or **In queue** instead of being offered again.
- The guest page is a fixed song-request screen: **Now singing** on top, **Up next** as the only scrolling list, **Recently sang** above the bottom **Search a song** dock. On first open a small “What should we call you?” prompt offers the name, with **Skip**; the name is remembered on the phone and shown on every request; your own entries are marked **You** and can be removed with an **Undo** toast that puts the song back in its place, while other guests’ entries cannot be removed. **Search a song** opens the full-screen search; tapping a result opens the add sheet with the title and artist prefilled and an optional **Edit title & artist** fold. Pasting a YouTube link into the search field (or using the link button beside the dock) requests that exact video. Finished songs stay in **Recently sang** with one-tap **Sing again**. Swiping left on a waiting song you added reveals a **Remove** button, and swiping left on your playing song reveals **Skip**; **Settings → Guests → Queue control** (**Let any guest skip the playing song and remove any waiting song**, off by default) lets every guest skip the playing song and remove any waiting song, and the guest page then reveals the same swipe actions on everyone's songs. The page header is a single row — **SINGSONG**, the room pill and the name pill — and tapping the room pill copies the room's join link and confirms with a toast.
- The host queue rail and the TV footer share the phone's vocabulary: an **Up next** heading with the waiting count and estimated minutes (`5 songs · ~20 min`), each card shows the singer's initials and name, the waiting card that is being prepared shows its phase and a thin progress bar, and a **Recently sang** row under the host queue re-queues a song with one **Sing again** click. On the host, hovering (or focusing) a waiting card reveals **×** to remove it — the toast offers **Undo**, which puts the song back in its slot — and clicking the header's join URL copies the guest link with a **Join link copied** toast. While a song plays, the host now card shows **Live** with an equalizer, and the host brand uses the same uppercase **SINGSONG** wordmark as the phone. The TV player shows the same equalizer and singer beside the track and a **Just sang — …** line above the queue footer.
- While a song is prepared, the TV shows **Preparing song** with the current phase and a Skip button. Waiting songs are prepared in the background and their cards show either the current phase or the final tier.
- Quality tiers, from lowest to highest:

| Tier | Meaning |
| --- | --- |
| No lyrics · skip suggested | No lyrics were found. The host shows a Skip / Play anyway prompt instead of auto-playing. |
| Lyrics only · no timings | Lyrics exist but cannot be highlighted reliably. Plays the original track with plain lyrics. |
| Original vocals · synced lyrics | Synced lyrics and the original video; no usable instrumental was found. |
| Original vocals · instrumental unverified | An instrumental candidate was found, but it was not verified: the measured alignment confidence or duration did not reach the verified thresholds, or the local vocal check could not run. The host plays the original video with synced lyrics (no shift); the unverified candidate is never auto-played. |
| Instrumental · verified sync | Instrumental + synced lyrics, with an alignment score of at least 10, duration delta at most 12 seconds, and a clean audio vocal check. |

- Host header controls: the **Mics** pill (live status; hidden until microphones are saved; clicking it opens **Settings** on the **Microphones** category), **Pause / Resume**, **Skip**, **Cast display** (only when a Cast App ID is configured), **Settings** (opens the Settings dialog; highlighted while setup is needed), and the version widget. The host keeps the YouTube IFrame player mounted offscreen for audio-only playback; no video preview is shown and the lyrics take the main stage.
- **Backing source:** the host now-card and player header show `Backing: original video` or `Backing: instrumental`. Only a verified instrumental is ever selected automatically; while one is playing, **Use original** switches playback to the original vocal video (lyrics stay synced, the shift is cleared) through the same fallback path as a player error.
- **Scrolling lyrics and word-by-word highlighting:** synced lyrics render as a vertically scrolling track on the host, `/display` and Cast. Every line keeps identical size and wrapping in upcoming, current and past states; the active line holds a fixed focal position, the track glides up smoothly as lines advance, past lines fade out above, and upcoming lines stay readable below. When the lyrics source carries word or syllable timing (LRCLIB `lyricsfile` YAML with `hasWordSync`, or Better Lyrics TTML `timing="Word"` spans), the active line also lights up token by token: past words stay bright, the word being sung is highlighted, upcoming words are dimmed. Songs with only line timing scroll line by line; a line whose tokens fail timing validation falls back to line-level text. No API keys are involved.
- **Lyrics timing check:** after a synced lyric document is looked up, a word-timed Whisper `tiny` transcript of the queued video's own audio (the same local CPU model used for the vocal checks; no API key) is matched against the lyric lines. When the matched lines agree on a shift of at least 1.5 seconds — the usual cause is a music video whose audio adds a long intro to the edit the lyrics were timed against — the line and word timestamps are moved by that offset before the song is prepared; otherwise the document is kept as it is, and a check that fails or times out never holds up the song.
- **Cast display** (optional; hidden in Settings for now) casts the lobby QR, queue, preparing status, and line-synced scrolling lyrics to a Chromecast via the SingSong Custom Web Receiver. Cast stays line-synced: the sender strips word tokens from Cast snapshots (word timing would add ~23–50 KB per message and Cast's message latency is too high for word-level highlighting). The laptop must stay awake with `/host` open; audio and microphones stay local, so use laptop speakers or a wired speaker. `/display?room=CODE` — the **Remote display** address with **Copy link** under **Settings → Display** — shows the same screen in a TV browser without Cast registration and does use word highlighting, and while a song plays both keep a join QR card beside the lyrics (same QR, URL and room code as the host sidebar) so guests can scan and queue more songs; `docs/cast-setup.md` covers receiver deployment and Cast console registration.
- The **Microphones** category of the Settings dialog holds both the setup controls (microphone permission, Mic 1 / optional Mic 2 selection, **Test selected mics**, **Save microphones** with a meter per mic) and the live mix (**Enable / Restart microphones**, gain sliders, mute checkboxes, live meters). One mixer serves testing and the live mix; saving while it runs makes the saved selection the live one.
- **Finding and matching instrumental candidates:** for a synced song the host runs ten YouTube searches (artist + title for `instrumental`, `karaoke`, `instrumental version` and `minus one`, the quoted exact artist + title, and title-only `instrumental`, `karaoke`, `backing track`, `minus one` and `off vocal`; eight results each, de-duplicated, 45 s search budget with a 15 s per-query limit). Candidates must contain every significant song-title word (meaningful parentheticals such as "Snow (Hey Oh)" included, matched as whole words), carry an instrumental/karaoke hint and stay inside the duration window. Identity checks then reject candidates that visibly belong to someone else: a foreign artist in the title credit ("Simple Plan • Welcome To My Life", "Faber Drive - Tongue Tied"), a Topic/VEVO channel or verified channel of another artist when the title names no requested artist, a description whose `Artist:` field names someone else, an added version the song did not ask for ("(… Remix)", "(Live)", "(Acoustic Version)", "(Radio Edit)") and partial stems ("bass backing track", "drums only", "drumless", "vocals backing track", "acapella"). A remix song keeps its own remix instrumentals because the requested "(… Remix)" title is matched instead of rejected, anonymous karaoke uploads without the artist in the title are allowed, and collaborators or one-letter artist misspellings are tolerated. The survivors are ranked by hint keyword, duration closeness, title match, artist match in title/channel/description and view count, and the top six go on to the caption and audio vocal checks.
- **Vocal verification of instrumental candidates:** titles and YouTube auto-captions can lie or be missing, so an instrumental candidate is checked in two stages before it can be used as the backing track. First the candidate's YouTube auto-generated captions are inspected (a cheap prefilter: auto-captions that transcribe sung lyrics reject the upload). Then the candidate's audio is transcribed locally with a Whisper `tiny` model (CPU only, no API key) and compared with the song's own lyric lines: a candidate whose transcript sings many of those lyric words in order is rejected as a vocal upload, while a genuine instrumental (whose transcript is empty or only Whisper's stock filler such as "thank you for watching") passes. If the vocal check cannot run (model not yet downloaded and offline, timeout, missing runtime), the candidate is treated as unverified and the original video plays instead — the title alone never makes an instrumental play. Results are cached per candidate video in `vocal_cache/`, so each candidate is checked once.
- If an instrumental video cannot be embedded/played, the host falls back to the original vocal video automatically. If that also fails, it skips to the next song. An instrumental candidate that does not reach the verified thresholds or fails the vocal check is never played: it is labelled `Original vocals · instrumental unverified` and the original video plays with synced lyrics.
- If a microphone is unplugged or permission is denied, the party still runs; the **Microphones** category in Settings shows the error and you can fix it there (the Mics pill opens it).

## Changing setup later

Use the **Settings** button in the host header. Settings is organized into categories: **Playback** (backing track, processing, generated lyrics, YouTube Premium), **Microphones**, **Guests** (join QR, guest address, firewall, queue control), **Display** (Remote display address) and **App** (status, folders, maintenance, start at login, about, quit); the **Get started** guide appears first only while setup is incomplete. Microphone IDs, the advertised LAN address, confirmation steps, and the backing track source can be changed at any time; the guest URL, QR and Remote display address update without restarting the server. **Settings → App** also has the server/app status, data and log folders, cache clearing, diagnostics, start-at-login, and **Quit SingSong**.

## Neural karaoke (Backing track → Vocal remover)

The **Backing track** setting under **Settings → Playback** selects how a queued song gets its instrumental: **Vocal remover**
(the default), which generates the backing from the song's own audio: neural vocal separation
(Mel-Band RoFormer on CUDA GPUs with 4 GB+ VRAM, public MDX-Net ONNX on CPU / small GPUs),
faster-whisper `large-v3-turbo` transcription of the isolated vocal stem, and line-synced lyrics
when no lyrics are found, or **Instrumental search** (the YouTube instrumental search). While Vocal remover is selected, a
**Generated lyrics** setting chooses **Raw Whisper transcript** (keep Whisper's output verbatim,
no LLM call) or **LLM refine** (default; an LLM polishes the transcript into corrected lyric lines,
with **LLM URL** and **Model name** fields, a **Test connection** button that checks the endpoint answers, and an inline warning while either is empty). While a song
is prepared its compatibility badge shows the 0–100% progress.
Details, measurements and limits: [docs/neural-karaoke.md](docs/neural-karaoke.md).

**Remote processing**: while Vocal remover is selected, the **Processing** choice under Backing track runs the remover with **Local processing** (this PC, the default) or **Remote processing** (a **SingSong remover server** on another machine — for example a gaming PC on the same Tailscale network) while microphones, playback and display stay here. Enter the server URL (e.g. `https://singsong.douglashalse.com`) and optionally a token; the URL and token save when the field is left, and a status pill shows the connection — **Connected · v0.3.8** with the server's version, or the failure reason. Details: [docs/remote-processing.md](docs/remote-processing.md). Another SingSong host needs no command line to become that worker: under the same Processing section turn on **Host processing** to accept remote processing requests, then enter the shown `http://<this-pc-ip>:<port>` URL on the other host (open the firewall for the port if the button offers it).

### Generated lyrics quality (measured)

Songs without synced lyrics have only the audio, so their lyrics are whatever the vocal-remover
pipeline generates. On the 79-song [Jam-ALT benchmark](docs/lyrics-benchmark.md) (verified
lyrics: 20 English, 20 German, 20 Spanish, 19 French; 12 genres) with raw Whisper transcripts
from SingSong's own CUDA pipeline, LLM refinement with the local Qwen4-35B-A3B model (thinking
off, 300-word chunks) gives:

| Jam-ALT generated lyrics (79 songs) | Raw Whisper | LLM refine (Qwen4-35B-A3B) |
|---|---:|---:|
| Word error rate, lower is better | 27.3% | 25.0% |
| Case-aware WER, lower is better | 32.0% | 30.2% |
| Line-break F1, higher is better | 0.473 | 0.742 |
| Punctuation F1, higher is better | 0.353 | 0.313 |
| Songs with lower WER | — | 35/79 |
| Songs refined / kept raw | — | 64 / 15 |

Refinement cuts WER by 8.3% relative overall (11.9% on the 64 songs it refined; 35 songs
improved, 16 worse) and turns Whisper's pause-based fragments into lyric lines (line-break F1
0.473 → 0.742). French benefits most (39.0% → 30.5% WER); English is roughly flat (27.6% →
27.8%), and punctuation F1 drops under Jam-ALT's no-trailing-period style (0.410 with its
optional `normalize_lyrics()`). 15 songs fell back to the raw transcript because of capped
repetition loops (13) or coverage validation (2). The fixture (verified lyrics + raw Whisper
words and lines), harness (`scripts/lyrics_benchmark.py`) and full breakdown including
per-language/genre tables are in [docs/lyrics-benchmark.md](docs/lyrics-benchmark.md).

Smaller models tested against the same benchmark (Qwen3-8B, Qwen3-4B, Qwen2.5-7B, Gemma-3 4B/12B, Phi-4-mini, EuroLLM-9B, Aya-Expanse-8B) do not beat Qwen4-35B-A3B: Qwen3-8B comes closest on WER (26.7% vs 26.5% on the 16-song probe) but gets much worse line-break F1 (0.603 vs 0.735) and falls back more often; see [docs/lyrics-benchmark.md](docs/lyrics-benchmark.md#smaller-model-comparison).

The vocal remover runs from its own environment in the SingSong data folder. In the installed app,
**Settings → Playback** → **Install vocal remover** downloads and sets it up once (no repo checkout or
Python needed; about 4 GB). From a repo checkout you can sync it directly:

```sh
uv sync --project neural_karaoke
SINGSONG_LLM_BASE_URL=http://127.0.0.1:8081/v1 SINGSONG_LLM_MODEL=Qwen4-35B-A3B-UD-IQ4_XS \
  SINGSONG_LLM_DISABLE_THINKING=1 uv run python -m singsong
```

## Commands for development

| Command | Purpose |
| --- | --- |
| `uv sync` | Install/update Python dependencies in `.venv` (includes PyInstaller). |
| `uv run python -m singsong` | Run the server in the foreground using repo `data/`; no browser opens. |
| `uv run python -m singsong.launch` | Source-run fallback: starts the server and opens `/host` in the default browser. |
| `bash scripts/install.sh` | Linux source-run setup: checks uv/FFmpeg/Chrome, runs `uv sync`, prints launch commands. |
| `powershell -ExecutionPolicy Bypass -File scripts\\build-sidecar.ps1` | Windows sidecar build into `desktop/src-tauri/resources/singsong-server/` (needs FFmpeg on `PATH` or `FFMPEG_BIN_DIR`). |
| `bash scripts/build-sidecar.sh` | Linux sidecar build into the same resources folder (`uv run python scripts/fetch_ffmpeg.py` downloads a checksum-verified LGPL FFmpeg build first). |
| `uv run python scripts/fetch_ffmpeg.py --dest build/ffmpeg` | Download the LGPL FFmpeg/FFprobe binaries for the current platform into `build/ffmpeg`. |
| `cd desktop && npm install && npm run tauri dev` | Run the Tauri tray shell in development with the built sidecar (opens the host screen in Chrome). |
| `cd desktop && npm run build && npm run tauri build` | Build the local desktop bundles: NSIS installer on Windows; AppImage + `.deb` on Linux (requires the Tauri signing key env vars; AppImage gets a `.sig`). |
| `--port 8765` | Change the port for direct `python -m singsong` runs only. |
| `--cookies-from-browser chrome` | Optional: let analysis-only yt-dlp downloads use a browser's YouTube cookies if YouTube asks for a sign-in. |

## Tests

```bash
uv run pytest -q
node --test tests/web/*.test.mjs
```

- `uv run pytest -q` runs the offline Python suite and prints `568 passed, 50 deselected`. It does not touch the network.
- `node --test tests/web/*.test.mjs` runs the pure browser/desktop-helper tests (escaping, metadata parsing, playback clock, lyric lookup/markup including word-token highlighting and escaping, host backing-source/fallback markup, queue marquee metrics, microphone constraints/mixer logic, display/Cast clock sync, display join QR rail markup, word-timing stripping and snapshots, settings dialog categories / Get started guide / Remote display, remote-processing header pill, setup popup banner copy, remover install panel view and lyrics-source/LLM settings gating and LLM connection test, firewall setup helpers, cross-surface design-token parity) and prints `# pass 150`.
- Live diagnostics, network required: `uv run pytest -o addopts="" -m live -q`.
- Labeled lyrics/instrumental testset: `tests/fixtures/lyrics_testset.json` holds 37 songs sampled from the "Undemanding Wubs" YouTube Music playlist, with verified `expected_lyrics` (`synced`/`plain`/`none`), `expected_word_sync`, and manually reviewed `instrumental_available` labels plus evidence. Run its live checks with `uv run pytest -o addopts="" -m live -q tests/test_lyrics_testset.py`.
- Instrumental ranking fixtures: `tests/fixtures/instrumental_search/` holds the recorded YouTube search metadata (queries, titles, channels, durations, view counts, descriptions; no audio) for the 37-song testset plus the two known hard cases (Grouplove "Welcome To Your Life", Caesars "Jerk It Out"), annotated with manual review labels in `manifest.json`; `tests/test_instrumental_search.py` reproduces the ranking offline and checks the recorded baseline-versus-current metrics.

Releases: see `docs/release.md`. Installers and `latest.json` are published to GitHub Releases at `https://github.com/DouglasHalse/singsong/releases`.

## Privacy, limits, and legal notes

- Installed app state lives under `%LOCALAPPDATA%\SingSongData\` on Windows and `~/.local/share/SingSongData/` on Linux (`state.json`, `config.json`, `prep_cache/`, `vocal_cache/`, `audio_cache/`, `models/`, `logs/`, the dedicated `chrome-profile/`, and on Linux `runtime/<version>/` with the unpacked AppImage server). The source tree uses `data/` only when running from source. `audio_cache/` is only for offset and vocal analysis and is never served to guests. Use **Clear audio cache - <size>** and **Clear processing cache - <size>** in **Settings → App** (or delete the folders) to reclaim space or force re-preparation; those buttons leave `vocal_cache/` and `models/` in place, so delete them by hand to force vocal re-checks or remove the downloaded model. Updates, `.deb` removal, and AppImage deletion do not delete this folder; on Linux also remove `~/.config/autostart/SingSong.desktop` if you had enabled autostart and `~/.local/share/SingSongData/runtime/` to reclaim the unpacked server copy.
- All playback is through the official embedded YouTube IFrame player in the Chrome app window. Audio extraction via `yt-dlp` is only for analysis, not playback. This project is private-use software; YouTube's terms, the lyrics providers' terms, and copyright still apply. Do not redistribute downloaded audio or lyrics.
- Lyrics lookup queries LRCLIB first for synced LRC, plain lyrics, its `lyricsfile` YAML word timing (`hasWordSync`) and the album names. Better Lyrics (`api.betterlyrics.org`) TTML lyrics (line or word timing from `<span>` children) are requested with the album in the cache key, so another track of the same artist with a similar duration cannot be served for the title (a no-album EVIL lookup once answered VOID's lyrics). Cached songs work without a key; fresh fetches may be rate-limited or unavailable. An album-less Better Lyrics hit is only a fallback and must agree with the LRCLIB text when LRCLIB knows the song. A word-timed record is only used when it matches the song and is within 3 seconds of the video's duration; otherwise the line-synced record is used, so a different radio/live edit never drives word highlighting.
- Audio alignment uses `audio-offset-finder`'s MFCC cross-correlation. Instrumentals that are a different arrangement or heavily edited may be rejected (classified unverified or original-vocals); an unverified candidate is never played, so the song falls back to the original vocals with synced lyrics. This is deliberate.
- Vocal verification is local-only: candidate audio is decoded and transcribed on this PC by `faster-whisper` (CTranslate2, CPU, `int8`) and is never uploaded anywhere. The Whisper `tiny` model (~78 MB, MIT) is downloaded once from Hugging Face (`Systran/faster-whisper-tiny`) into `models/` under the data root; later runs load it from disk without touching the network. The lyric timing check uses the same local Whisper `tiny` model on the queued song's audio. If the model is missing and the download fails, the check cannot run and candidates stay unverified (the original video plays). The check needs no API key and no telemetry.
- Microphone capture uses Web Audio with browser echo cancellation, noise suppression, and automatic gain control disabled for singing. A high-pass at 80 Hz, a compressor, per-mic gain, and mute are provided. Speaker feedback is still possible: keep TV volume sensible, point mics away from the TV, and mute unused mics. No feedback suppressor is included.
- Two microphones must appear as separate input devices. A single stereo USB receiver exposing both mics on one device is not supported in v1.
- Use the Chrome window/profile that SingSong opens. Microphone permission and saved device IDs belong to that Chrome profile/origin; signing into YouTube Premium in a different Chrome profile will not carry into the host window.
- Browsers require a click for microphone access and audio playback. The **Microphones** category performs the permission request and device test; the **Start the party** gate on the host screen is required once per page load (before setup is complete the gate offers **Open setup** instead).
- The desktop app is packaged with PyInstaller (sidecar) and Tauri (shell). Third-party notices and license notes are in `THIRD_PARTY_NOTICES.md`; FFmpeg is bundled from an LGPL build and QuickJS-ng (MIT) from a pinned release. Release artifacts are signed with the Tauri updater signing key and the combined `latest.json` manifest is still published with each release; the first installer is not Authenticode-signed unless a Windows certificate is added later (SmartScreen may warn on first download).
- The server binds to `0.0.0.0` so guests can reach it, but setup and host controls are restricted to localhost clients. Guests on the LAN can reach the guest page, search, queue, remove waiting songs (their own by default; any waiting song and skip the playing song when **Queue control** is on), and the SSE stream without authentication; keep this on a trusted private network, never port-forward it.
- The Windows firewall helper launches an elevated `netsh` command via a UAC prompt. On Linux Settings detects `ufw` or `firewalld`, shows the exact `sudo` command, and can open the desktop's `pkexec` password prompt when available; without a polkit prompt it shows a copyable command (or iptables/nftables guidance). No automatic step can confirm the rule; the phone check is the real confirmation.
- **Cast display is visual-only.** Cast support uses a Google Cast Custom Web Receiver registered in the Cast SDK Developer Console (historically a one-time non-refundable $5 developer fee, up to 48 h processing; check current terms). Unpublished receivers require registering the Cast device serial for testing; publish the receiver to remove that step. Receiver pages must be served over HTTPS; the receiver folder contains no secrets. The host must stay awake with `/host` open; a Screen Wake Lock is requested while the session is active. Cast adds latency (line-level lyrics only — word timing is stripped from Cast snapshots; roughly 100–300 ms expected) and is not used for audio, YouTube playback, or live microphone monitoring. Microphone permission/device IDs and Cast sender support live in the browser used for `/host` (use Chrome for casting). See `docs/cast-setup.md`.

## Credits and licenses

- [yt-dlp](https://github.com/yt-dlp/yt-dlp) — Unlicense; YouTube search metadata and analysis-only audio downloads.
- [QuickJS-ng](https://github.com/quickjs-ng/quickjs) — MIT; the small JavaScript runtime bundled in the sidecar (`jsrt/qjs`, v0.19.0, sha256 pinned in `scripts/fetch_js_runtime.py`) so yt-dlp can solve YouTube's player challenges.
- [audio-offset-finder](https://github.com/bbc/audio-offset-finder) — Apache-2.0; MFCC offset and standard score. Its dependency librosa/scipy/numpy stack is installed via the project.
- [LRCLIB](https://lrclib.net/) — synced/plain lyrics API and word-timed `lyricsfile` YAML (`hasWordSync`).
- [Better Lyrics API](https://docs.betterlyrics.org/) — TTML synced lyrics API; its backend is GPL-3.0 and is consumed only over HTTP here.
- [PiKaraoke](https://github.com/vicwomg/pikaraoke) and [OpenHomeKaraoke](https://github.com/xuancong84/OpenHomeKaraoke) — product-flow references for TV splash/QR join/queue (no code copied; PiKaraoke had no detected license, OpenHomeKaraoke is GPL-3.0).
- [open-karaoke](https://github.com/osmanahmadxai/open-karaoke) — MIT; reference for LRCLIB timing and future Whisper-based lyric auto-sync ideas (no code copied).
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper) / [CTranslate2](https://github.com/OpenNMT/CTranslate2) — MIT; local CPU transcription of instrumental candidates for the vocal-presence check. The Whisper `tiny` weights (`Systran/faster-whisper-tiny`, MIT, from [OpenAI Whisper](https://github.com/openai/whisper)) are downloaded at runtime into the data folder and are not redistributed with SingSong.
- [FastAPI](https://fastapi.tiangolo.com/), [uvicorn](https://www.uvicorn.org/), [pydantic](https://docs.pydantic.dev/), [httpx](https://www.python-httpx.org/), [Segno](https://github.com/heuer/segno), [FFmpeg](https://ffmpeg.org/), and YouTube's IFrame Player API.
- [Tauri](https://tauri.app/) (desktop shell), [PyInstaller](https://pyinstaller.org/) (bundled sidecar), [Google Cast Web Sender/Receiver SDKs](https://developers.google.com/cast), [Chrome](https://www.google.com/chrome/) for the karaoke windows, and [Superdesign](https://superdesign.dev/) for the post-functional design exploration (mockup directions on its canvas).
