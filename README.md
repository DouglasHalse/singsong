# SingSong

A private karaoke host for one TV, one PC, and two USB microphones. Install the **SingSong desktop app**, finish setup in Chrome, and the TV shows a QR code for guests. The host window (HDMI) or an optional **Cast display** shows the lobby QR, queue, and synced lyrics. YouTube backing tracks play through the official embedded player and the microphones mix on the laptop. Guests search and queue songs from their phones. Every queued song shows how well prepared it is for karaoke.

This is a personal LAN-only project: no accounts, no TLS, no authentication. Do not expose it to the public internet.

## How this was built

The application code in this repository was written with Hermes Agent (Nous Research) under human direction. The human set the goal and constraints, chose and connected the TV and USB microphones, ran the real-hardware tests, and judged the audio, lyric sync, and usability results. Third-party libraries, services, lyrics, and YouTube content are **not** AI work; they are credited below and remain under their own terms. The quality thresholds in `singsong/quality.py` are heuristic constants until supported by the measurements in `docs/alignment-notes.md` — treat the "verified" tier as a label produced by those checks, not a guarantee.

## Design

The post-functional visual direction was explored with the Superdesign skill: a baseline reproduction plus four distinct mockup directions (Stage Lights, Neon Arcade, Vinyl Lounge, Midnight Minimal) were reviewed by the project owner, and the approved direction was implemented across the TV host, guest phone, setup page, `/display`/Cast receiver, and desktop control center. Canvas links and the selected direction are recorded in `docs/design/README.md`; implementation screenshots are attached to the development PR and are not committed to the repository.

## Requirements

- Windows 11 PC connected to the TV, or a Linux x86_64 PC (Ubuntu 22.04+ / Debian 12+, see [Install on Linux](#install-on-linux-appimage)).
- Google Chrome installed (the desktop app opens karaoke pages in dedicated Chrome app windows; Chrome provides YouTube Premium sign-in, native Cast, and microphone handling). On Linux, Chromium also works but a snap-confined Chromium may not be able to use the SingSong profile — Google Chrome is recommended.
- Two USB microphones connected to that PC (two separate audio input devices; one mic also works).
- A YouTube Premium account; sign in once in the Chrome window SingSong opens (the dedicated SingSong Chrome profile).
- Guest phones on the same Wi-Fi network as the host PC.
- Optional TV without HDMI: a Chromecast/Google TV/Cast-enabled TV on the same Wi-Fi plus a Google Cast Custom Web Receiver App ID (see `docs/cast-setup.md`). Audio and microphones remain on the laptop; Cast shows the display only. A TV browser can also open `/display?room=CODE` without Cast.
- The installed app bundles Python, FFmpeg, and all dependencies. Python/`uv`/FFmpeg are needed only for development from source.
- Desktop environment on Linux: WebKitGTK 4.1 + GTK 3 (present on Ubuntu/Debian desktops) and, for the tray icon, an AppIndicator/StatusNotifier host such as `libayatana-appindicator3` (GNOME needs the AppIndicator extension; Ubuntu includes it). Without a tray host the app still runs; see the Linux notes below.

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

### Install on Linux (AppImage)

Supported: Ubuntu 22.04+ or Debian 12+ on x86_64 (glibc 2.35 or newer) with a desktop environment. The AppImage bundles Python, FFmpeg and the sidecar, so the host needs no Python, `uv`, Node, Rust or FFmpeg.

1. Download `SingSong_<version>_amd64.AppImage` from the latest release at `https://github.com/DouglasHalse/singsong/releases/latest` and make it executable: `chmod +x SingSong_<version>_amd64.AppImage`.
2. Run `./SingSong_<version>_amd64.AppImage` (or use `--appimage-extract-and-run` if the system lacks FUSE). The **SingSong control center** opens and starts its bundled local server; no terminal is needed. On first launch (once per version) the AppImage unpacks its bundled server and FFmpeg into `~/.local/share/SingSongData/runtime/<version>/` — this takes a few seconds. App, state, caches, logs and the dedicated Chrome profile live in `~/.local/share/SingSongData` (or `$XDG_DATA_HOME/SingSongData`), never inside the AppImage.
3. Click **Set up SingSong**. Setup opens `http://localhost:8765/start` in a dedicated Chrome app window using `~/.local/share/SingSongData/chrome-profile`.
4. Complete the same setup cards as Windows:
   - **YouTube Premium:** click **Open YouTube**, sign into Premium in the SingSong Chrome window, then click **I'm signed in**. Signing in with a different Chrome profile does not carry into the host window.
   - **Microphones:** enable microphone access in that Chrome window, choose Mic 1 / optional Mic 2, test the meters, save.
   - **Phones and network:** choose the guest address, click **Use this address**, and check the QR preview. SingSong detects `ufw` or `firewalld` and shows the state and command on the Setup page: `sudo ufw allow 8765/tcp`, or `sudo firewall-cmd --permanent --add-port=8765/tcp && sudo firewall-cmd --reload`. If polkit is available on the desktop, **Open firewall for guests** opens the system password prompt (`pkexec`) with that command; otherwise copy the command shown into a terminal. If neither backend is present, the Setup page suggests `sudo iptables -I INPUT -p tcp --dport 8765 -j ACCEPT` (or the nftables equivalent), made persistent in your distribution's firewall configuration. The phone check (**I've checked from a phone**) is the real confirmation. Never port-forward SingSong to the internet.
   - **Cast display (optional):** paste the Cast receiver App ID and click **Save Cast App ID** (`docs/cast-setup.md`).
5. Click **Finish setup**, then **Open TV display** (or **Start party** in the control center) to open `/host` in Chrome with the dedicated profile; put it on the TV and press F11 for fullscreen if you like.
6. Click **Start the party** in the host window once; that click unlocks audio playback and the microphones and makes the lobby QR live.
7. For a Cast TV: reload `/host`, click **Cast display**, pick the Cast device (audio stays on the laptop).

### Install from the .deb package (optional)

`SingSong_<version>_amd64.deb` installs the same app with a desktop menu entry and icon: `sudo apt install ./SingSong_<version>_amd64.deb` (APT installs the declared WebKitGTK, GTK and AppIndicator dependencies). Like the AppImage, the `.deb` ships the bundled server as a compressed archive that is unpacked once per version into `~/.local/share/SingSongData/runtime/<version>/` on first launch. The `.deb` install has **no in-app installer**: the control center detects that it was installed from a package and replaces the install button with upgrade instructions. Upgrade by downloading the new `.deb` or AppImage from GitHub Releases and installing it with `sudo apt install ./SingSong_<version>_amd64.deb`; user data in `~/.local/share/SingSongData` is preserved. Uninstall with `sudo apt remove sing-song`. The AppImage is the primary Linux package because it supports in-app signed updates.

### Linux desktop notes

- **Tray / hide-to-tray:** the control center registers a tray icon (Open SingSong, Start party, Open setup, Quit SingSong). It needs an AppIndicator/StatusNotifier host (`libayatana-appindicator3`); GNOME requires the AppIndicator shell extension (Ubuntu enables it by default). If no tray host exists, SingSong still starts and the window simply stays in the task switcher; **Quit SingSong** in the control center stops the server and exits.
- **Autostart at login:** the checkbox writes `~/.config/autostart/singsong.desktop` via the XDG autostart plugin. Unchecking it removes the entry. If you delete or move the AppImage, uncheck the box first (or delete that file) so login does not try to start a missing file.
- **Open logs / Open data folder:** opens `~/.local/share/SingSongData/logs` and the data folder through `xdg-open` (needs `xdg-utils`; it is part of standard desktop installs).
- **Chrome discovery and snap caveat:** SingSong looks on `PATH` for `google-chrome`, `google-chrome-stable`, `chromium`, `chromium-browser` and checks `/usr/bin/...`, `/usr/local/bin/google-chrome`, `/opt/google/chrome/chrome` and `/snap/bin/chromium`. Snap-confined Chromium can be blocked from using `~/.local/share/SingSongData/chrome-profile`; if a karaoke window does not open or cannot retain your YouTube sign-in, install Google Chrome (`google-chrome-stable`) and reopen SingSong. The control center and diagnostics show which browser was found.
- **Quitting:** closing the window hides it to the tray; **Quit SingSong** (or the tray's Quit) sends SIGTERM to the bundled server, waits for a clean shutdown, and exits. `diagnostics` reports app/server versions, OS/distribution, Chrome path, sidecar path, data root and the last server error.
- **Updates:** see [Updating](#updating) — AppImage builds update in place from signed GitHub Releases; `.deb` builds show manual upgrade instructions instead.

## Updating

The control center checks GitHub Releases on `DouglasHalse/singsong` on launch and via **Check for updates**. When an update is available it shows the version and release notes; **Download & install** verifies the signed update, stops the local server, installs, and relaunches. Updates are blocked while a party is active (a song is playing/preparing or the queue is non-empty) so an update cannot interrupt the queue. User data and the dedicated Chrome profile under `%LOCALAPPDATA%\SingSongData` (Windows) or `~/.local/share/SingSongData` (Linux) are preserved across updates. The source repository is public; releases contain the Windows installer, the Linux AppImage and `.deb`, their signatures, a single `latest.json` with both `windows-x86_64` and `linux-x86_64` entries, and release notes; the app embeds no GitHub token. See `docs/release.md`.

On Linux the in-app update replaces the AppImage file in place, so it requires launching SingSong from the AppImage (the runtime sets `APPIMAGE`). A `.deb` install detects that it is package-managed and shows the upgrade command instead of an enabled install button.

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
| Original vocals · instrumental unverified | An instrumental candidate was found, but it was not verified: the measured alignment confidence or duration did not reach the verified thresholds, or the local vocal check could not run. The host plays the original video with synced lyrics (no shift); the unverified candidate is never auto-played. |
| Instrumental · verified sync | Instrumental + synced lyrics, with an alignment score of at least 10, duration delta at most 12 seconds, and a clean audio vocal check. |

- Host header controls: **Pause / Resume**, **Skip**, **Cast display** (only when a Cast App ID is configured), **Setup** (opens `/start?edit=1` in a new tab), **Microphones**. The host keeps the YouTube IFrame player mounted offscreen for audio-only playback; no video preview is shown and the lyrics take the main stage.
- **Backing source:** the host now-card and player header show `Backing: original video` or `Backing: instrumental`. Only a verified instrumental is ever selected automatically; while one is playing, **Use original** switches playback to the original vocal video (lyrics stay synced, the shift is cleared) through the same fallback path as a player error.
- **Scrolling lyrics and word-by-word highlighting:** synced lyrics render as a vertically scrolling track on the host, `/display` and Cast. Every line keeps identical size and wrapping in upcoming, current and past states; the active line holds a fixed focal position, the track glides up smoothly as lines advance, past lines fade out above, and upcoming lines stay readable below. When the lyrics source carries word or syllable timing (LRCLIB `lyricsfile` YAML with `hasWordSync`, or Better Lyrics TTML `timing="Word"` spans), the active line also lights up token by token: past words stay bright, the word being sung is highlighted, upcoming words are dimmed. Songs with only line timing scroll line by line; a line whose tokens fail timing validation falls back to line-level text. No API keys are involved.
- **Cast display** (optional) casts the lobby QR, queue, preparing status, and line-synced scrolling lyrics to a Chromecast via the SingSong Custom Web Receiver. Cast stays line-synced: the sender strips word tokens from Cast snapshots (word timing would add ~23–50 KB per message and Cast's message latency is too high for word-level highlighting). The laptop must stay awake with `/host` open; audio and microphones stay local, so use laptop speakers or a wired speaker. `/display?room=CODE` shows the same screen in a TV browser without Cast registration and does use word highlighting; `docs/cast-setup.md` covers receiver deployment and Cast console registration.
- The Microphones drawer shows the saved devices, **Enable / Restart microphones**, gain sliders, mute checkboxes, and live meters. Device selection and testing live in Setup.
- **Finding and matching instrumental candidates:** for a synced song the host runs ten YouTube searches (artist + title for `instrumental`, `karaoke`, `instrumental version` and `minus one`, the quoted exact artist + title, and title-only `instrumental`, `karaoke`, `backing track`, `minus one` and `off vocal`; eight results each, de-duplicated, 45 s search budget with a 15 s per-query limit). Candidates must contain every significant song-title word (meaningful parentheticals such as "Snow (Hey Oh)" included, matched as whole words), carry an instrumental/karaoke hint and stay inside the duration window. Identity checks then reject candidates that visibly belong to someone else: a foreign artist in the title credit ("Simple Plan • Welcome To My Life", "Faber Drive - Tongue Tied"), a Topic/VEVO channel or verified channel of another artist when the title names no requested artist, a description whose `Artist:` field names someone else, an added version the song did not ask for ("(… Remix)", "(Live)", "(Acoustic Version)", "(Radio Edit)") and partial stems ("bass backing track", "drums only", "drumless", "vocals backing track", "acapella"). A remix song keeps its own remix instrumentals because the requested "(… Remix)" title is matched instead of rejected, anonymous karaoke uploads without the artist in the title are allowed, and collaborators or one-letter artist misspellings are tolerated. The survivors are ranked by hint keyword, duration closeness, title match, artist match in title/channel/description and view count, and the top six go on to the caption and audio vocal checks.
- **Vocal verification of instrumental candidates:** titles and YouTube auto-captions can lie or be missing, so an instrumental candidate is checked in two stages before it can be used as the backing track. First the candidate's YouTube auto-generated captions are inspected (a cheap prefilter: auto-captions that transcribe sung lyrics reject the upload). Then the candidate's audio is transcribed locally with a Whisper `tiny` model (CPU only, no API key) and compared with the song's own lyric lines: a candidate whose transcript sings many of those lyric words in order is rejected as a vocal upload, while a genuine instrumental (whose transcript is empty or only Whisper's stock filler such as "thank you for watching") passes. If the vocal check cannot run (model not yet downloaded and offline, timeout, missing runtime), the candidate is treated as unverified and the original video plays instead — the title alone never makes an instrumental play. Results are cached per candidate video in `vocal_cache/`, so each candidate is checked once.
- If an instrumental video cannot be embedded/played, the host falls back to the original vocal video automatically. If that also fails, it skips to the next song. An instrumental candidate that does not reach the verified thresholds or fails the vocal check is never played: it is labelled `Original vocals · instrumental unverified` and the original video plays with synced lyrics.
- If a microphone is unplugged or permission is denied, the party still runs; the drawer shows the error and you can fix it in Setup.

## Changing setup later

Use the **Setup** link in the host header, or **Open setup** in the control center. Microphone IDs, the advertised LAN address, confirmation steps, and the optional Cast App ID can be changed at any time; the guest URL and QR update without restarting the server.

## Neural karaoke (Backing track → Vocal remover)

Setup → **Backing track** selects how a queued song gets its instrumental: **Instrumental search**
(the default YouTube instrumental search) or **Vocal remover**, which generates the backing from the
song's own audio: neural vocal separation (Mel-Band RoFormer on CUDA GPUs with 4 GB+ VRAM, public
MDX-Net ONNX on CPU / small GPUs), faster-whisper `large-v3-turbo` transcription of the isolated vocal
stem, and LLM text prediction that turns the word-timed transcript into corrected, line-synced lyrics
when no lyrics are found. While a song is prepared its compatibility badge shows the 0–100% progress.
Details, measurements and limits: [docs/neural-karaoke-poc.md](docs/neural-karaoke-poc.md).

The vocal remover runs from its own project environment (`uv sync --project poc/neural_karaoke`);
the packaged app does not bundle it, so the option is disabled there unless you point the app at a
synced checkout with `SINGSONG_NEURAL_KARAOKE_DIR` (the `poc/neural_karaoke` folder). From a repo
checkout:

```sh
uv sync --project poc/neural_karaoke
SINGSONG_LLM_BASE_URL=http://127.0.0.1:8081/v1 SINGSONG_LLM_MODEL=Qwen4-35B-A3B-UD-IQ4_XS \
  SINGSONG_LLM_DISABLE_THINKING=1 uv run python -m singsong
```

## Commands for development

| Command | Purpose |
| --- | --- |
| `uv sync` | Install/update Python dependencies in `.venv` (includes PyInstaller). |
| `uv run python -m singsong` | Run the server in the foreground using repo `data/`; no browser opens. |
| `uv run python -m singsong.launch` | Source-run fallback: starts the server and opens `/start` or `/host` in the default browser. |
| `bash scripts/install.sh` | Linux source-run setup: checks uv/FFmpeg/Chrome, runs `uv sync`, prints launch commands. |
| `powershell -ExecutionPolicy Bypass -File scripts\\build-sidecar.ps1` | Windows sidecar build into `desktop/src-tauri/resources/singsong-server/` (needs FFmpeg on `PATH` or `FFMPEG_BIN_DIR`). |
| `bash scripts/build-sidecar.sh` | Linux sidecar build into the same resources folder (`uv run python scripts/fetch_ffmpeg.py` downloads a checksum-verified LGPL FFmpeg build first). |
| `uv run python scripts/fetch_ffmpeg.py --dest build/ffmpeg` | Download the LGPL FFmpeg/FFprobe binaries for the current platform into `build/ffmpeg`. |
| `cd desktop && npm install && npm run tauri dev` | Run the Tauri control center in development with the built sidecar. |
| `cd desktop && npm run build && npm run tauri build` | Build the local desktop bundles: NSIS installer on Windows; AppImage + `.deb` on Linux (requires the Tauri signing key env vars; AppImage gets a `.sig`). |
| `--port 8765` | Change the port for direct `python -m singsong` runs only. |
| `--cookies-from-browser chrome` | Optional: let analysis-only yt-dlp downloads use a browser's YouTube cookies if YouTube asks for a sign-in. |

## Tests

```bash
uv run pytest -q
node --test tests/web/*.test.mjs
```

- `uv run pytest -q` runs the offline Python suite and prints `314 passed, 50 deselected`. It does not touch the network.
- `node --test tests/web/*.test.mjs` runs the pure browser/desktop-helper tests (escaping, metadata parsing, playback clock, lyric lookup/markup including word-token highlighting and escaping, host backing-source/fallback markup, queue marquee metrics, microphone constraints/mixer logic, display/Cast clock sync, word-timing stripping and snapshots, update gating/progress formatting, firewall setup helpers, cross-surface design-token parity) and prints `# pass 52`.
- Live diagnostics, network required: `uv run pytest -o addopts="" -m live -q`.
- Labeled lyrics/instrumental testset: `tests/fixtures/lyrics_testset.json` holds 37 songs sampled from the "Undemanding Wubs" YouTube Music playlist, with verified `expected_lyrics` (`synced`/`plain`/`none`), `expected_word_sync`, and manually reviewed `instrumental_available` labels plus evidence. Run its live checks with `uv run pytest -o addopts="" -m live -q tests/test_lyrics_testset.py`.
- Instrumental ranking fixtures: `tests/fixtures/instrumental_search/` holds the recorded YouTube search metadata (queries, titles, channels, durations, view counts, descriptions; no audio) for the 37-song testset plus the two known hard cases (Grouplove "Welcome To Your Life", Caesars "Jerk It Out"), annotated with manual review labels in `manifest.json`; `tests/test_instrumental_search.py` reproduces the ranking offline and checks the recorded baseline-versus-current metrics.

Releases: see `docs/release.md`. Installers and `latest.json` are published to GitHub Releases at `https://github.com/DouglasHalse/singsong/releases`.

## Privacy, limits, and legal notes

- Installed app state lives under `%LOCALAPPDATA%\SingSongData\` on Windows and `~/.local/share/SingSongData/` on Linux (`state.json`, `config.json`, `prep_cache/`, `vocal_cache/`, `audio_cache/`, `models/`, `logs/`, the dedicated `chrome-profile/`, and on Linux `runtime/<version>/` with the unpacked AppImage server). The source tree uses `data/` only when running from source. `audio_cache/` is only for offset and vocal analysis and is never served to guests. Use **Clear audio cache / Clear prep cache** in the control center (or delete the folders) to reclaim space or force re-preparation; those buttons leave `vocal_cache/` and `models/` in place, so delete them by hand to force vocal re-checks or remove the downloaded model. Updates, `.deb` removal, and AppImage deletion do not delete this folder; on Linux also remove `~/.config/autostart/singsong.desktop` if you had enabled autostart and `~/.local/share/SingSongData/runtime/` to reclaim the unpacked server copy.
- All playback is through the official embedded YouTube IFrame player in the Chrome app window. Audio extraction via `yt-dlp` is only for analysis, not playback. This project is private-use software; YouTube's terms, the lyrics providers' terms, and copyright still apply. Do not redistribute downloaded audio or lyrics.
- Better Lyrics (`api.betterlyrics.org`) is tried first for TTML lyrics (line or word timing from `<span>` children). Cached songs work without a key; fresh fetches may be rate-limited or unavailable. LRCLIB is the fallback for synced LRC, plain lyrics, and its `lyricsfile` YAML, which supplies word timing (`hasWordSync`) when present. A word-timed record is only used when it matches the song and is within 3 seconds of the video's duration; otherwise the line-synced record is used, so a different radio/live edit never drives word highlighting.
- Audio alignment uses `audio-offset-finder`'s MFCC cross-correlation. Instrumentals that are a different arrangement or heavily edited may be rejected (classified unverified or original-vocals); an unverified candidate is never played, so the song falls back to the original vocals with synced lyrics. This is deliberate.
- Vocal verification is local-only: candidate audio is decoded and transcribed on this PC by `faster-whisper` (CTranslate2, CPU, `int8`) and is never uploaded anywhere. The Whisper `tiny` model (~78 MB, MIT) is downloaded once from Hugging Face (`Systran/faster-whisper-tiny`) into `models/` under the data root; later runs load it from disk without touching the network. If the model is missing and the download fails, the check cannot run and candidates stay unverified (the original video plays). The check needs no API key and no telemetry.
- Microphone capture uses Web Audio with browser echo cancellation, noise suppression, and automatic gain control disabled for singing. A high-pass at 80 Hz, a compressor, per-mic gain, and mute are provided. Speaker feedback is still possible: keep TV volume sensible, point mics away from the TV, and mute unused mics. No feedback suppressor is included.
- Two microphones must appear as separate input devices. A single stereo USB receiver exposing both mics on one device is not supported in v1.
- Use the Chrome window/profile that SingSong opens. Microphone permission and saved device IDs belong to that Chrome profile/origin; signing into YouTube Premium in a different Chrome profile will not carry into the host window.
- Browsers require a click for microphone access and audio playback. Setup performs the permission request and device test; the **Start the party** gate on `/host` is required once per page load.
- The desktop app is packaged with PyInstaller (sidecar) and Tauri (shell). Third-party notices and license notes are in `THIRD_PARTY_NOTICES.md`; FFmpeg is bundled from an LGPL build. Updates are verified with Tauri's updater signature; the first installer is not Authenticode-signed unless a Windows certificate is added later (SmartScreen may warn on first download).
- The server binds to `0.0.0.0` so guests can reach it, but setup and host controls are restricted to localhost clients. Guests on the LAN can reach the guest page, search, queue, remove waiting songs, and the SSE stream without authentication; keep this on a trusted private network, never port-forward it.
- The Windows firewall helper launches an elevated `netsh` command via a UAC prompt. On Linux the Setup page detects `ufw` or `firewalld`, shows the exact `sudo` command, and can open the desktop's `pkexec` password prompt when available; without a polkit prompt it shows a copyable command (or iptables/nftables guidance). No automatic step can confirm the rule; the phone check is the real confirmation.
- **Cast display is visual-only.** Cast support uses a Google Cast Custom Web Receiver registered in the Cast SDK Developer Console (historically a one-time non-refundable $5 developer fee, up to 48 h processing; check current terms). Unpublished receivers require registering the Cast device serial for testing; publish the receiver to remove that step. Receiver pages must be served over HTTPS; the receiver folder contains no secrets. The host must stay awake with `/host` open; a Screen Wake Lock is requested while the session is active. Cast adds latency (line-level lyrics only — word timing is stripped from Cast snapshots; roughly 100–300 ms expected) and is not used for audio, YouTube playback, or live microphone monitoring. Microphone permission/device IDs and Cast sender support live in the browser used for `/host` (use Chrome for casting). See `docs/cast-setup.md`.

## Credits and licenses

- [yt-dlp](https://github.com/yt-dlp/yt-dlp) — Unlicense; YouTube search metadata and analysis-only audio downloads.
- [audio-offset-finder](https://github.com/bbc/audio-offset-finder) — Apache-2.0; MFCC offset and standard score. Its dependency librosa/scipy/numpy stack is installed via the project.
- [LRCLIB](https://lrclib.net/) — synced/plain lyrics API and word-timed `lyricsfile` YAML (`hasWordSync`).
- [Better Lyrics API](https://docs.betterlyrics.org/) — TTML synced lyrics API; its backend is GPL-3.0 and is consumed only over HTTP here.
- [PiKaraoke](https://github.com/vicwomg/pikaraoke) and [OpenHomeKaraoke](https://github.com/xuancong84/OpenHomeKaraoke) — product-flow references for TV splash/QR join/queue (no code copied; PiKaraoke had no detected license, OpenHomeKaraoke is GPL-3.0).
- [open-karaoke](https://github.com/osmanahmadxai/open-karaoke) — MIT; reference for LRCLIB timing and future Whisper-based lyric auto-sync ideas (no code copied).
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper) / [CTranslate2](https://github.com/OpenNMT/CTranslate2) — MIT; local CPU transcription of instrumental candidates for the vocal-presence check. The Whisper `tiny` weights (`Systran/faster-whisper-tiny`, MIT, from [OpenAI Whisper](https://github.com/openai/whisper)) are downloaded at runtime into the data folder and are not redistributed with SingSong.
- [FastAPI](https://fastapi.tiangolo.com/), [uvicorn](https://www.uvicorn.org/), [pydantic](https://docs.pydantic.dev/), [httpx](https://www.python-httpx.org/), [Segno](https://github.com/heuer/segno), [FFmpeg](https://ffmpeg.org/), and YouTube's IFrame Player API.
- [Tauri](https://tauri.app/) (desktop shell/updater), [PyInstaller](https://pyinstaller.org/) (bundled sidecar), [Google Cast Web Sender/Receiver SDKs](https://developers.google.com/cast), [Chrome](https://www.google.com/chrome/) for the karaoke windows, and [Superdesign](https://superdesign.dev/) for the post-functional design exploration (mockup directions on its canvas).
