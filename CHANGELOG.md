# Changelog

## [Unreleased]

- In-app AppImage updates stop before downloading when the AppImage SingSong was started from has been moved or renamed, telling you to reopen it from its new location instead of failing after the download with `No such file or directory`.

## [0.7.2]

- Settings → Microphones **Delay test** also shows the native monitor's own delay — the voice-to-speaker delay you hear while singing: 10 ms with PipeWire, about 50 ms with WASAPI — next to the measured speaker-to-mic round trip.
- Windows microphone monitoring runs each microphone as one WASAPI duplex stream (its capture endpoint straight into the default output; WASAPI's own converter joins mismatched mix rates) instead of two streams bridged by a ring buffer: the monitor delay drops from 64 ms to about 49 ms.
- Song cards on guest phones and the TV display's **Up next** queue no longer show the tier badge (`Neural instrumental · synced lyrics`, `Neural`, …); on the TV display a song still being prepared keeps its phase row and progress badge.
- The phone page drops the **Now singing** header and **Live** indicator, leaving the queue more room, and covers itself with a **Reconnecting…** overlay whenever its live connection is down.
- The phone page no longer shows song preparation status or progress on its cards: a song being prepared or waiting shows only its title, artist and singer, giving the queue more room; preparation progress stays on the host and TV display.

## [0.7.1]

- The phone's **Now singing** card carries the host's **Back**, **Play/Pause** and **Skip** buttons while a song plays: Back restarts the current song or, pressed again within the first 3 seconds, steps back to the previously played song; pause freezes the host, the phone and the TV display together. A song restored with Back keeps its controls on the phone that requested it, and **Settings → Guests → Queue control** lets every guest use those playback controls and remove any waiting song.
- **Microsoft Edge as the Windows host browser** — when Google Chrome is not installed, the host window opens in Microsoft Edge; Chrome is still preferred, and the Cast display still needs Chrome.
- Vocal removal now runs for songs whose YouTube video id starts with `-`: the id was passed to the vocal-remover CLI as an option flag, the CLI exited with an argument error, and the song fell back to the original track.
- Settings → **Appearance** adds five colour themes — **Midnight** (the default), **Stage Lights**, **Neon Arcade**, **Green Room** and **Vinyl Lounge** (a light theme) — that recolour the host window, the phone page and the TV display. Picking one applies it immediately everywhere, including phones and displays already open.
- Microphones survive a USB port change: the microphone list refreshes when a mic is plugged in or moved, a saved mic the browser no longer lists shows as **Saved microphone — not connected** instead of **Off**, and a pick in **Mic 2** saves even when **Mic 1** has no connected mic. Picking the same mic in both slots clears the other slot.
- **Microphone delay test** — Settings → Microphones: **Play test tone** plays short 1 kHz bursts through the speakers and reports how many milliseconds each microphone takes to hear them (the speaker-to-mic round trip). Monitoring is muted while it measures so the tone cannot loop back.
- **Audio mix**: **Mix** in the host header opens **Master** and **Song** faders plus one fader per microphone. Master scales the whole output, Song sets the playback volume of the YouTube video or generated backing, and each microphone fader sets that microphone's monitor level; the levels are remembered on the host.

## [0.7.0]

- **Sign in with Google** replaces the Open YouTube link in Get started and Playback: the branded button opens Google's YouTube sign-in page as an app-style SingSong Chrome window in the dedicated profile, then shows `Waiting for Google sign-in…` until the server verifies the session in the Chrome profile (DevTools cookie check + account lookup); the button turns into `Signed in as <email>` and the Google/YouTube window closes itself. The manual `I'm signed in` button only appears where the profile cannot be verified (source runs).

- The **Get started** checklist now includes the vocal remover as a **Recommended** step: the copy explains the one-time ~8 GB download, **Install vocal remover** downloads it in place with live progress, and **Use instrumental search instead** notes that SingSong may not find an instrumental version of every song. Setup stays open until the vocal remover is installed (with the Qwen3-ASR speech model when the engine needs it), remote processing is configured, or instrumental search is selected. The Get started pane drops its subtitle and “Setup steps remaining” banner — the numbered steps, checkmarks and rail badge already show progress.

- On NVIDIA GPUs the vocal remover separates about twice as fast and uses about 40% less graphics memory, with the same audio quality.

- When the lyric providers find nothing, the vocal remover now searches Genius for the song's lyric text, checks it against the Whisper transcript and times it from the word clock before falling back to generated lyrics (web_lyrics setting, on by default; --web-lyrics for the CLI).

- The host's Up next rail lists waiting songs only — the playing song stays on the Now singing card above the lyrics — and queue cards show no badge; the Backing, Lyrics and Sync detail stays on the Now singing card's quality badge and popover.

- Long titles and artist names no longer wrap the processing screen or cut the artist off the lyrics header: the title and artist lines stay on one line and scroll across to reveal the rest when they don't fit, on the host and the TV display alike.

- Search-result lyrics pills read **Generated lyrics** when LRCLIB has no record and the vocal remover will transcribe the song after queueing — the quality badge shows **Web** when the web lookup finds the lyrics instead; hosts that don't generate lyrics keep **No lyrics**.

- The TV display and Cast receiver show **Web** and **Synced · inferred** for lyrics found on the web, matching the host quality badge.

- Processing progress now only moves forward and reflects how much of the work is done: the vocal separator no longer reports its CPU-tier chunk loop twice (the bar used to jump back from ~62% to ~11% mid-separation), stages are weighted by their measured share of the work on this computer (the instrumental-only and full pipelines, CPU and GPU, learn their own timings), and long silent stretches — downloads, model loads, the web lyrics lookup, the LLM call — creep forward instead of freezing. A failed vocal-removal run no longer rewinds the bar when processing falls back to instrumental search.

- While a song is processing, the host processing screen, queue cards, phone page and TV display name the step that is actually running: Downloading audio…, Preparing audio…, Removing vocals…, Transcribing lyrics…, Searching lyrics online…, Refining lyrics…, Encoding backing track…, Checking lyric timing… and Syncing lyrics….

- The Whisper transcript model (~1.6 GB) is downloaded with the speech model install instead of on the first song that needs generated lyrics.

- The separation model (~0.9 GB Mel-Band RoFormer on CUDA, ~67 MB MDX-Net on CPU) downloads with the vocal remover install instead of on the first song that needs it.

- The vocal remover install bar follows the real downloads instead of parking around 90–95%: Qwen3-ASR, Whisper large-v3-turbo and the separation model report byte progress (Hugging Face and audio-separator tqdm bars → `@@download` lines), uv sync advances on elapsed time while uv is silent, and the phases are weighted by expected minutes so the bar moves evenly through the long downloads.

- The vocal detection model for instrumental search and lyric timing — faster-whisper `tiny` (~78 MB) — is prefetched in the background at app start instead of inside the first song's prep; the detector joins an in-flight prefetch and still falls back to its lazy download when offline.

## [0.6.1]

- Update checks rank a release candidate below the release it leads to, so an installed release candidate is offered the final release and later updates (for example v0.6.0-rc.2 is offered v0.6.0).

## [0.6.0]

- While a song is being prepared, the host window keeps its right panel up with the join QR card, so guests can keep scanning and queueing until the song starts.
- On Linux with PipeWire the microphones are monitored straight through the sound server instead of the browser: the delay between speaking and hearing yourself through the speakers drops from about 200 ms to about 10 ms, and the per-mic volume and Mute controls keep working.
- On Windows the microphones are monitored through WASAPI streams in the sidecar instead of the browser: the delay between speaking and hearing yourself through the speakers drops from about 200 ms to about 50 ms, with the same per-mic volume and Mute controls.

## [0.5.1]

- Search results show a lyrics pill on every row before a song is picked: **Word sync**, **Synced**, **Text only** or **No lyrics**, from one LRCLIB summary lookup per row that is cached on disk. Rows show **Checking** while the lookup runs; when LRCLIB rate limits the check they show **Not checked** and a brief yellow toast says when it retries.
- Every LRCLIB request now shares one rate-limit budget: a queued song's lyrics lookup is served before search-result probes, a 429/503 pauses requests for the advertised Retry-After instead of being treated as “no lyrics”, and a throttled lookup is retried (the song stays on **Finding lyrics**) instead of finishing the song without lyrics or caching that outcome. A probe's matched LRCLIB record is reused by prep as a single request by id.
- The LRCLIB client identifies as SingSong with its project link and ships with SingSong's registered client-side app id (`Lrclib-App-Id`), raising the per-IP allowance from about 90 to about 180 requests per minute; `SINGSONG_LRCLIB_APP_ID` overrides it. Requests are spaced 200 ms apart as LRCLIB asks, so a cold search page's probes fill in one by one instead of all at once.
- Search result cards now stack the lyrics pill and duration on their own row with the channel on a full-width line below, so long artist/uploader names wrap instead of being cut off on the guest phone and the host search dialog.
- The Qwen3-ASR speech model downloads as soon as settings put it to use (switching to Local processing, selecting Qwen3-ASR, or enabling Host processing sharing) instead of waiting for the next app start.
- The **Qwen3-ASR** option in Settings shows the speech-model download progress inline and a **Retry download** button after a failed download; the separate status line, **Install speech model** button and installed blurb are gone.
- The Qwen3-ASR stage reports progress every 10 s while the speech model works and allows a 15-minute request on CPU, so slow CPU-only machines no longer trip the vocal remover's 4-minute no-progress watchdog.
- Stopping a stalled or cancelled vocal-remover run now kills its child processes too, so a llama-server left behind by a killed run no longer keeps using the CPU.
- The vocal remover ignores inherited `PYTHONPATH`, `PYTHONHOME` and `VIRTUAL_ENV`, so starting SingSong from another Python environment no longer breaks local processing with an import error.
- The host now card shows a three-row quality badge — backing source (with any alignment shift), lyrics source and sync — and host queue cards show the same values as a one-line strip; clicking a badge opens a short summary popover with one sentence per part. The lyrics header keeps just the track title; the TV display shows the playing song's three quality values as a horizontal labelled bar under the track title, while guest phones and TV Up next cards keep the tier badges.

## [0.5.0]

- Qwen3-ASR line-timing hardening: unanchored trailing transcript words stay inside the
  Whisper word clock/song instead of extrapolating past the end, and gap interpolation stays
  monotonic when Whisper word timestamps overlap, so generated lyrics no longer get demoted
  to plain lyrics by the synced-lyrics quality gate.
- Generated lyrics now default to the new **Qwen3-ASR** engine: the vocal stem is transcribed
  with the Qwen3-ASR speech model and lines are broken with the Whisper word clock, no LLM
  needed (16.0% WER vs 25.0% for LLM refine on the Jam-ALT benchmark; lyric jobs take 23–31 s
  instead of 47–95 s). The vocal-remover install also fetches the ~2.5 GB speech runtime,
  existing installs download it in the background on startup, and configs still on LLM refine
  switch to Qwen3-ASR once (their LLM settings are kept if they want it back).
- New **Force generated lyrics** checkbox under Settings → Playback → Generated lyrics (off by
  default): generates lyrics for every song, even ones with synced lyrics, to compare accuracy.
- Vocal-remover jobs that crash or stall on the processing PC now fail within minutes with the
  reason instead of leaving the song stuck on “Removing vocals” until the 30-minute timeout; deleting
  a running job stops its remover process.

## [0.4.7]

- A progress timeline now sits on the bottom edge of the host's lyrics with a tick at each lyric line start: hover it to preview a line's timestamp and text, drag across it to scrub through the song (the active lyric line follows the pointer and the seek lands on release), or focus it and step with ← → (5 s), PageUp/PageDown (15 s) and Home/End. The TV display and Cast receiver mirror the rail with the playhead and lit ticks, with no controls.

## [0.4.6]

- A cached song queued while another song plays no longer stays on **Waiting** after it is prepared: the host and guest pages ignore room state snapshots older than the one already shown.
- Queuing a song from search closes the search on both the host window and the phone request page, returning to the queue with the new song and the **Queued** / **Added** toast.
- The host header replaces the **Pause** and **Skip** text buttons with **Back**, **Play/Pause** and **Skip forward** transport buttons. **Back** restarts the current song; pressed again within the first 3 seconds of a song it steps back to the previously played song, which replays instantly with its prepared lyrics and backing. Earlier songs stay in a replay stack and the interrupted song returns to the front of **Up next** (`POST /api/host/previous`); **Play/Pause** switches between the play and pause icons.
- The **Now singing** equalizers freeze while the host has the song paused: the host card's equalizer and **Live** pill switch to **Paused** (dimmed dot and bars), the phone page's equalizer and **Live** pill follow the host's play/pause state, and the TV display / Cast equalizer shows only while the host reports the song playing.
- Songs with plain lyrics only now scroll as **Neural synced lyrics**: Whisper word timestamps from the song's own audio are matched against the text to estimate line timings (approximate, typically within a second or two).

## [0.4.5]

- The backing toggle now appears only in the **Now singing** card; the lyric header keeps just the tier badge and track title, so it stays on one line at small window sizes.

## [0.4.4]

- The host header and **Now singing** card replace the **Use original** button with a **Backing:** **Instrumental / Original** toggle: switch between the prepared instrumental (a found instrumental track or a vocal-removed backing) and the original video at any time, and back again, with the quality badge and synced lyrics following the active backing (`POST /api/host/backing`, `source=original|instrumental`). Songs without an instrumental show **Backing: Original**.
- Windows in-app updates now close the bundled server before the installer replaces its files, and the installer stops a server left running by an older version first, so updating no longer stops on **Error opening file for writing** dialogs for the server's files or relaunches into a server that cannot bind its port; a failed install start brings the current server back up.

## [0.4.3]

- The host window can search and queue songs itself: **Search a song** in the **Up next** rail opens the phone's search flow on the desktop — **Audio** / **Video** badges, **Now singing** / **In queue** states, **Recent searches**, the one-time video-track notice, and an **Add to queue** dialog with an optional **Singer** name and **Edit title & artist**. Pasting a YouTube link finds that video, and the results stay open so the host can queue several songs in a row.

## [0.4.2]

- The update popup and the Settings dialog sit on solid dark panels now, so page text behind them no longer shows through.
- The guest page header is a single row — **SINGSONG** on the left with the room pill and name pill beside it — the **Pick a song** label is gone and the **Now singing** / **Up next** / **Recently sang** headings are tighter, giving the scrolling queue 61 px more height on a 390×844 phone (+14.7%). Tapping the room pill copies the room's join link and confirms with a toast.
- The host window and TV display borrow the guest page's patterns: singer initials and names on the host Now singing card, the queue rail and the TV queue footer; an **Up next** heading with the waiting count and estimated minutes (`5 songs · ~20 min`); a **Recently sang** row under the host queue whose chips queue the song again; hover **×** **Remove** on the host's waiting cards with an **Undo** toast that restores the original slot (`DELETE /api/host/queue/{id}`); the animated equalizer and **Live** dot on the host now card and beside the TV track; phase words plus a thin progress bar on the waiting card being prepared; a copy-join-link pill and the uppercase **SINGSONG** wordmark in the host header; and a **Just sang** line above the TV queue. The display snapshot now carries each item's singer, the queue durations and the last played song.
- Synced lyrics are checked against the video's own audio while a song is prepared: when the lyric timestamps come from a different edit of the song — a music video with a long intro is the usual case (the official "Espresso" video showed every line about 13 seconds early) — every line is shifted to where the song is actually sung. `PREP_VERSION` is 13, so cached songs are prepared again on update.
- Guest search lists official audio tracks first: results from YouTube Music's song catalogue come before YouTube videos with an **Audio** badge, videos of the same recording fold into the song row, and pasting a music video link queues the official song track instead — the length the synced lyrics were timed against. Live, remix, karaoke and cover videos stay listed unchanged and carry a **Video** badge; picking one shows a short notice that audio tracks usually work best on SingSong, with a **Don't show this again** checkbox.
- The lyrics timing check skips tracks that are already the canonical edit (an official song row, or a word-timed record written for the track's own length) and only applies a shift when the agreeing lines sit tightly around one offset and the song's two halves agree, so correctly timed lyrics are left alone.

## [0.4.1]

- Vocal remover is now the default **Backing track** source and is listed above Instrumental search in Settings → Playback; a saved Instrumental search choice is kept.
- Settings → App: **Show diagnostics** turns into **Close diagnostics** while the diagnostics text is open, so the panel can be closed again.
- Settings → App → About now shows only a link to the GitHub repository (github.com/DouglasHalse/singsong).
- Settings → App → Maintenance buttons now read **Clear audio cache - <size>** and **Clear processing cache - <size>** with the space each cache takes; the size refreshes after clearing.
- /display and the Cast receiver show a determinate loading bar, the phase name and the live percent while the next song is prepared, keep the join QR rail beside the preparing and no-lyrics prompt screens, and keep the queue footer badges' 0-100% progress current. A paused song shows a Paused pill instead of silently freezing.
- The display patches the queue footer and prep progress in place instead of rebuilding the whole screen, so a guest queueing, a waiting song changing phase or a lyric line advancing no longer resets the lyric scroll on the TV.
- The host reports playback position four times a second instead of once, keeping the display's lyric timing in step when its browser window is hidden or not painting frames.
- The guest song request page is redesigned: a pinned **Now singing** card, **Up next** as the only scrolling list, **Recently sang** with one-tap **Sing again** above the bottom **Search a song** dock, and a full-screen search that marks songs already **Now singing** or **In queue**. A remembered guest name is attached to each request and shown on its card (a small one-time name prompt on first open can be skipped); guests remove only their own waiting songs, with an **Undo** toast that restores the song's queue position; pasting a YouTube link requests that exact video.
- On the guest page, swiping left on a song you added reveals **Remove**, and swiping left on your playing song reveals **Skip**. **Settings → Guests → Queue control** (**Let any guest skip the playing song and remove any waiting song**, off by default) lets any guest skip the playing song and remove any waiting song; the guest page then shows the swipe actions on everyone's songs.

## [0.4.0]

- Lyrics lookup no longer serves another track of the same artist when Better Lyrics' album-less cache entry is wrong (EVIL showed VOID's lyrics): LRCLIB is queried first for album and canonical metadata, Better Lyrics is requested with the album in the cache key, and an album-less Better Lyrics hit is only a fallback that must agree with the LRCLIB text. `PREP_VERSION` is 11, so cached songs are prepared again on update.
- `/display` and the Cast receiver show a join QR card beside the lyrics while a song plays (the same QR, URL and room code as the host sidebar), so guests can scan and keep queueing mid-song.
- The Setup button and popup are now **Settings**: a categorized dialog with a sidebar (Get started, Playback, Microphones, Guests, Display, App) instead of stacked setup steps. **Get started** is a short three-step checklist that appears first only while setup is incomplete and links into the categories: YouTube Premium sign-in under Playback, microphones under Microphones, the join QR, guest address, firewall and phone check under Guests, and status, folders, maintenance, startup and quit under App; the sidebar badge counts the remaining steps and **Finish setup** closes the guide and lands on Playback.
- Configuration details collapse once they are done: the Get started guide disappears after setup, the YouTube Premium sign-in copy hides once confirmed, the Microphone instructions hide once microphones are saved, and the setup banner is no longer shown for a completed setup.
- **Settings → Display** shows a **Remote display** address — `http://<host>:<port>/display?room=<code>`, the page to open in a TV or another device's browser on the same Wi-Fi — with a **Copy link** button; it notes that audio and microphones stay on the device running SingSong. The Cast display option is hidden for now. `/api/setup` carries `display_url` built from the same guest address.
- Vocal remover processing options are now **Local processing** and **Remote processing** (was This PC / Another PC); the server-sharing section is now **Host processing** (was Share this PC) and its checkbox explains that this PC accepts remote processing requests; the redundant status lines under Backing track are gone; the **Port** field uses the standard input style at a compact width. Remote processing drops the **Save server** and **Test connection** buttons: the server URL and token save when the field is left, and a status pill shows the connection with the server's version (Connected · v0.3.8) or the failure reason.
- **Host processing** section drops **Save share settings** too: Port and Token save when the field is left, the status is a pill (Serving on http://<ip>:<port> / the error text), and firewall feedback sits beside the firewall button.
- The Vocal remover description drops its "Takes a little longer while preparing." sentence.
- The host header gains a remote-processing status pill immediately left of the mic pill: it shows the server URL colored by the live connection state (connected, checking, unreachable with the failure reason in the tooltip), stays hidden unless **Vocal remover** uses **Remote processing** with a saved server URL, and clicking it opens Setup on the Backing track → Processing section.

## [0.3.8]

- Host page layout fits any window size and aspect ratio: the Now singing / join QR sidebar scales type, spacing and QR with both viewport width and height, wraps long titles, artist names, tier badges and the backing row inside the card (no more clipped "Use original" or long badges), and scrolls only as a last resort; the queue rail keeps a readable minimum card width and scrolls horizontally instead of squeezing titles to a few letters, and sizes to its cards instead of a fixed height.
- Narrow (≤900 px) and short (≤680 px) host windows: the sidebar becomes a side-by-side row (Now singing + join QR), the header keeps every action on screen (Pause now reads Pause/Resume with playback state instead of "Pause / Resume"), the update card fits narrow windows, and short windows use a compact sidebar.
- TV display and Cast receiver: the shell fills the viewport again (the loading placeholder no longer leaves a 40 px inset that clipped the queue at every size, and the shell grid no longer blows out at 4:3 / portrait), placeholder and error text use `.display-status`, and the queue footer keeps readable cards with horizontal scroll.
- Fixed the host stage showing no lyrics for a new song until its first lyric line arrived (e.g. a long instrumental intro): advancing a song repainted the stage a second time after the SSE update had already rendered it, leaving `#lyrics` empty because the player skipped repainting for the matching song key. `advance()` no longer forces a stage rebuild, and the player repaints into a replaced `#lyrics` box when `setSong()` short-circuits.

## [0.3.7]

- Vocal remover settings gain **Share this PC**: turn this computer into a remover server for other SingSong hosts on the network from Setup (port, optional token, firewall button, live status URL). The app serves the same worker API as `python -m singsong.remover_server`, sharing this PC's models, remover runtime and LLM, and restarts the share after an app restart.
- Settings checkboxes (Start at login and Share this PC) now sit on the same row as their label.

## [0.3.6]

- The host page keeps a QR join card under the **Now singing** card while a song plays, so guests can scan and keep queueing mid-song (the lobby QR still fills the stage when nothing is playing).

## [0.3.5]

- Maintenance release with no code changes: 0.3.4 installs it in place from the version card (signed in-app update with automatic restart on Windows and Linux AppImage).

## [0.3.4]

- In-app update restart fixed: the relaunched app inherited the old process's stdout/stderr and died on SIGPIPE at startup (its first GTK warning was enough); the shell now relaunches the AppImage or installed exe with detached stdio, and spawns the Chrome host window the same way. Updates from 0.3.4 onwards restart cleanly after installing.

## [0.3.3]

- Maintenance release with no code changes: 0.3.2 installs it in place from the version card (signed in-app update on Windows and Linux AppImage).

## [0.3.2]

- In-app updates on Linux AppImage installs: the update card shows **Install v<new>** again (it had fallen back to the release-page link because the desktop shell strips `APPIMAGE` from the sidecar environment); the server now also recognises the AppImage mount point in `--app-exe` (`/.mount_<id>/usr/bin/singsong`). A `.deb` install still upgrades with apt.

## [0.3.1]

- In-app updates are back in the desktop app: with an update available the version card's **Install v<new>** button asks the local server (`POST /api/update/install`), the Tauri shell picks the request up (`GET /api/update`), runs the signed Tauri updater against `latest.json`, reports `Downloading … n%` / `Installing…` / `Restarting…` back through `POST /api/update/report` and restarts SingSong (AppImage replaced in place on Linux, NSIS installer on Windows). Running the server alone (`python -m singsong`) or a `.deb` install keeps the **Download v<new>** release-page link.

## [0.3.0]

- Generated lyrics setting for Vocal remover (Setup → Backing track → **Generated lyrics**): choose **LLM refine** (`lyrics_source=llm_refine`, default — the configured LLM polishes the Whisper transcript into corrected, line-synced lyrics) or **Raw Whisper transcript** (`raw_whisper`, Whisper’s transcript kept verbatim, no LLM request). With LLM refine the block shows LLM URL and Model name fields (`llm_base_url`, `llm_model` in `config.json`; Enter or **Save LLM settings** saves) plus **Test connection** (`POST /api/llm/test` probes the typed or saved pair), and an amber notice appears while URL and model are incomplete; changing the lyrics source or the LLM settings requeues waiting songs and `prep_cache_key()` includes both.
- YouTube audio downloads no longer fail with `HTTP Error 403: Forbidden` on machines without Deno or Node on PATH: the sidecar bundles the MIT-licensed QuickJS-ng `v0.19.0` runtime (`scripts/fetch_js_runtime.py`, sha256-pinned; `packaging/jsrt/` -> `_internal/jsrt/`), the app exports it as `SINGSONG_JS_RUNTIME_PATH` and `YouTubeGateway` hands it to yt-dlp via `js_runtimes` (system Deno/Node remain fallbacks); `fetch_audio()` also retries a failed download once.
- The vocal remover no longer runs its own yt-dlp download: the app prefetches the song audio with `YouTubeGateway.fetch_audio()` (reusing `audio_cache/`) and passes it to the CLI as `--audio`, so a 403 on the fetch falls back to instrumental search before any separation time is spent.
- Remote vocal-remover processing: Setup → Backing track → Vocal remover → **Processing** chooses **This PC** (local, default) or **Another PC** — a `python -m singsong.remover_server` server on another machine, e.g. a gaming PC on the same Tailscale network (`remover_location`, `remover_remote_url`, `remover_remote_token` in `config.json`; `POST /api/remover/remote/test` powers **Test connection**). The host prefetches the song audio, uploads it, polls the 0-100% progress and stores the returned MP3 and lyrics like a local run; a remote failure falls back to instrumental search for that song. See `docs/remote-processing.md`.

## [0.2.2]

- Fix the vocal remover failing after an in-app install on 0.2.1 with `No module named 'singsong.youtube'`: `singsong/youtube.py` is now in `REMOVER_SOURCE_MODULES` and in the sidecar's `remover_src/`; `RemoverInstaller.sync_sources()` refreshes the staged project and modules of an existing install on every app start (the environment is left untouched), so an install from an earlier build heals after updating; tests assert the module list covers the CLI's relative-import closure and matches the PyInstaller spec.
- GPUs without kernels in the installed PyTorch build (Maxwell GeForce 940MX, CC 5.0, with torch 2.16.0+cu132) no longer fail with `CUDA error: no kernel image is available for execution on the device`: `cuda_kernels_available()` compares the compute capability with `torch.cuda.get_arch_list()` before CUDA is initialized, and `auto` hides the GPU (`CUDA_VISIBLE_DEVICES=-1`) so separation, transcription and the app take the CPU tier.
- Songs record `prep_version`; on startup `RoomStore.reset_in_progress(PREP_VERSION)` requeues ready songs prepared by an older `PREP_VERSION`, so an outcome cached before a fix (a failed vocal-removal fallback) is prepared again automatically after updating.
- Vocal remover timeout raised from 300 s to 1800 s (`remover_timeout_sec`): the CPU tier takes minutes per song on a laptop and the badge shows progress while it runs.
- Host screen consolidation (PR #15): the Control Center and Setup windows are retired — `/host` is the app's single screen. A header **Setup** button opens one Setup & settings popup with **Setup** (YouTube Premium, Microphones, Phones and network, Backing track incl. **Install vocal remover**, Cast display App ID, Finish setup), **Microphones** (mic test, live mix) and **App** (versions, folders, Clear audio cache, Clear prep cache, Show diagnostics, Start SingSong at login, Quit SingSong) tabs; a header **v<version>** widget checks GitHub Releases shortly after mount, every 6 h and when back online, highlights when a newer release exists and its card links to the release page (the in-app signed update download/install is removed). New localhost-only `/api/app` and `/api/support/*` endpoints (`singsong/support.py`), `setup_needed` on `/api/health`/`/api/room`/`/api/setup`, graceful sidecar shutdown on quit; the Tauri shell is tray-only (Open SingSong / Quit) and opens `/host` after `/api/health` answers. `/start`, `setup.js`, `mic-panel.js` and the old desktop Control Center UI are gone.


## [0.2.1]

- The vocal remover installs from inside the app: Setup → Backing track shows **Install vocal remover** when no environment is present. `POST /api/remover/install` (`singsong/remover_install.py`) stages the bundled `neural_karaoke` project and the `singsong` modules its CLI imports under `<data_dir>/neural_karaoke`, downloads the official `uv` release when the machine has none (checksum verified), runs `uv sync --frozen` there, reports `{state, percent, stage, error}` through `/api/setup` (`vocal_remover.install`, `installable`), and the Setup page polls it, enables the radio when done and switches the backing mode to the vocal remover. No repo checkout, Python install or environment variable is needed; `SINGSONG_NEURAL_KARAOKE_DIR` / `SINGSONG_NEURAL_KARAOKE_PYTHON` remain optional overrides.
- Neural karaoke is a first-class feature with its own top-level project (`neural_karaoke/`, package `singsong-neural-karaoke`, CLI program `neural-karaoke`), doc `docs/neural-karaoke.md`, and "Vocal remover" / "Neural karaoke" wording across UI, docs and notes. The sidecar bundles the project files under `remover_src/` for the in-app install; `backing_remover.default_remover_paths()` resolves env overrides → source checkout → app-installed runtime, and `NeuralBackingRemover.refresh()` picks the runtime up after an install.

## [0.2.0]

- `SINGSONG_NEURAL_KARAOKE_DIR` lets the vocal remover use a `neural_karaoke` folder outside the app tree (its `.venv`, or `SINGSONG_NEURAL_KARAOKE_PYTHON`, supplies the interpreter): the installed app enables the vocal remover when this points at a synced repo checkout, and the Setup availability reason now names both variables.

- Backing track option (Setup → Playback): choose **Instrumental search** (default) or **Vocal remover**. Vocal remover runs the neural karaoke pipeline (`neural_karaoke/run.py` in its own uv env, via `singsong/backing_remover.py`) for each queued song: `--instrumental-only` when synced lyrics already exist, otherwise vocal separation + Whisper `large-v3-turbo` + LLM text prediction so songs without lyrics get generated synced lines. Outcome: tier `instrumental_generated`, playback `generated`, `instrumental_audio` at `/media/backing/<video_id>.mp3` (host-local media route with Range support; MP3 encoded from the instrumental stem, WAV stems removed); the host plays it through an `<audio>` element instead of the YouTube IFrame, keeps the lyric clock (shift 0) and offers **Use original**; the header/now card shows `Backing: vocal removed`. Remover unavailable/failed/timed out → falls back to the instrumental search flow; no generated backing without synced lyrics. `prep_cache_key()` includes the backing mode and `PREP_VERSION` 8 → 9; changing the mode requeues waiting songs. LLM settings come from `SINGSONG_LLM_BASE_URL` / `SINGSONG_LLM_MODEL` / `SINGSONG_LLM_API_KEY` / `SINGSONG_LLM_DISABLE_THINKING`. The option is disabled (with the reason) when no neural karaoke environment is found, e.g. in the packaged sidecar.
- While a song is preparing its compatibility badge now shows **0–100% progress** instead of the phase/tier badge: host queue rail, guest page, `/display` and Cast (`itemStatus` returns `Processing · NN%` / `NN%` for non-ready songs from `SongItem.progress`), and the host preparing screen has a determinate bar plus `Removing vocals… · NN%`. Progress is fed by the CLI's `@@progress` lines during vocal removal (separation chunk progress via audio-separator's tqdm loops, Whisper segment progress, LLM stage) and by query/candidate milestones in the instrumental-search flow; waiting songs still show "Waiting".
- Neural karaoke (`singsong/neural_karaoke.py`, `neural_karaoke/`, `docs/neural-karaoke.md`) for queued songs with no lyrics and no usable instrumental, generate both — vocal removal with audio-separator 0.49.2 (Mel-Band RoFormer on CUDA GPUs with >= 4 GB VRAM, public MDX-Net ONNX on CPU / small GPUs), faster-whisper `large-v3-turbo` word-timestamped transcription of the isolated vocal stem with a vocal-energy silence gate against Whisper's stock hallucinations, and an LLM text-prediction request that segments the word-timed transcript into natural lyric lines and corrects the text (strict word-coverage validation; raw transcript kept on any failure). The generated `LyricsDoc`/LRC pass `sanitize_lyrics`/`decide_quality` (`vocal_synced` with >= 8 lines).

## [0.1.7]

- Fixed the lyrics view being blank until the first line started (host, `/display`, Cast): runtime-sized top/bottom spacers were measured before their height reached flex layout, shifting the whole track below the viewport until a line became active. The scrolling track now positions directly from stable line offsets with no spacers, so upcoming lines are visible immediately during long intros.
- Queue cards on the host, `/display` and Cast now give the song title and artist the full card width: the sequence number is smaller and the compatibility badge moves to its own row below instead of sitting between the number and the text. Title and artist lines that still do not fit scroll horizontally (paused at each end, speed scaled to distance) instead of truncating to a tiny ellipsis; reduced-motion users keep the ellipsis.
- Instrumental search now runs ten query variants per song instead of four (artist + title instrumental/karaoke/instrumental version/minus one, quoted exact artist + title, and title-only instrumental/karaoke/backing track/minus one/off vocal), eight results each instead of six, de-duplicated, bounded by a 45 s search budget (15 s per query) so prep cannot hang on YouTube search.
- Candidate matching (`singsong/instrumental.py`) normalizes title, artist and credits before comparing: case, punctuation, Unicode folding, apostrophes, `feat.`/`ft.`/`featuring`/`with` credits and `Official Video/Audio` noise are folded away while meaningful parentheticals ("Snow (Hey Oh)") stay required title words. Every significant title word is still required, whole tokens now instead of substrings.
- Artist identity is scored and conflicts reject a candidate: a foreign artist named in the title credit ("Simple Plan • Welcome To My Life", "Faber Drive - Tongue Tied", "Die Krupps - Crossfire"), a Topic/VEVO channel of another artist, a description whose `Artist:` field names someone else (vocal reuploads such as "Tongue Tied FABER DRIVE Karaoke"), or a verified channel of another artist when the title names no requested artist are rejected. Anonymous karaoke channels without the artist in the title still pass, collaborators ("Porter Robinson & Madeon") and one-letter misspellings ("Caesers" for Caesars) are tolerated, and title/channel/description artist matches add to the score.
- Version qualifiers are handled deliberately instead of rejecting every "remix": a plain song rejects candidates carrying a version it did not ask for ("(Roosevelt Remix) Instrumental", "(Live) [Instrumental]", "(Acoustic Version) Instrumental", "(Radio Edit)"), neutral "(Original Mix)"/"(Instrumental Mix)" blocks pass, and a remix song ("Flame (Roosevelt Remix)", "From Nowhere (Baardsen Remix)") requires the full remix title and accepts its genuine instrumental. Partial stems and non-song uploads are rejected more broadly (drums backing, drumless, vocals backing, isolated vocals, acapella, tribute, type beat, piano karaoke).
- Recording search fixtures: `tests/fixtures/instrumental_search/` stores the recorded YouTube search metadata (queries, titles, channels, durations, view counts, descriptions; no audio) for the 37-song testset plus Grouplove "Welcome To Your Life" and Caesars "Jerk It Out", with manual review labels; `tests/test_instrumental_search.py` ranks them offline and deterministically. On those recordings the wrong/vocal candidates in the six-candidate shortlist drop from 45 to 23, songs whose shortlist holds only genuine right-song candidates rise from 18 to 26 of 39 (testset positives 4/11 to 7/11), negatives (no genuine instrumental) with a clean shortlist rise from 14/27 to 19/27, wrong/vocal candidates admitted at any rank drop from 58 to 32, and every verified positive candidate stays in the top six (12/12). The remix fix also surfaces five genuine Baardsen Remix instrumentals/karaoke for "From Nowhere".
- Prep cache version bumped to 8 (0.1.6 used 7) so cached candidate choices are recomputed.

## [0.1.6]

- Instrumental candidates are now verified on their audio, not only by title and auto-captions: after the caption prefilter, the candidate's audio is transcribed locally with Whisper `tiny` (`faster-whisper`, CPU, `int8`, no API key) and matched against the song's own lyric lines. A candidate whose transcript sings many lyric words in sequence (>= 8 distinct content words or >= 4 lyric bigrams) is rejected as a vocal upload; Whisper's stock filler over instrumental music ("thank you for watching", "the end of the video", repeated filler lines) matches almost none of the lyrics and still passes. Tested against 21 clips: the vocal uploads `XOB0r6n_rEg`, `MKYEYKYWRaM` and the official vocal video `w869Avr_fXI` (no auto-captions, so the caption gate alone would have admitted it) are rejected; `6P83Ignwdck` and the ten testset instrumentals with a lyrics source are accepted. Instrumental playback now needs both the verified alignment from 0.1.5 and this clean vocal check.
- Vocal check failures fail safe: if the model is not cached and cannot be downloaded, the runtime is missing, decoding fails or the check exceeds its timeout (180 s per candidate), the candidate is treated as unverified and the original video plays with synced lyrics instead of trusting the title. A candidate rejected by the audio check does not consume an alignment attempt.
- Vocal check results (verdict, word count, matched lyric words and bigrams, detector id) are cached per candidate video + detector version under `vocal_cache/` and keyed on the song's lyric lines, so the audio is not transcribed again for the same song and a lyrics change invalidates the entry. The model (~78 MB, MIT) is downloaded once from Hugging Face into `models/` under the data root; an already-cached model loads without touching the network.
- Prep cache version bumped to 7 (0.1.5 used 6) so cached outcomes from versions without the audio vocal check are re-prepared; `audio_cache/`, `vocal_cache/` and `models/` are untouched by the bump.
- Package changes: `faster-whisper>=1.2` added (CTranslate2, PyAV, tokenizers, huggingface_hub); the PyInstaller sidecar collects those packages and excludes `onnxruntime` (only faster-whisper's unused VAD filter needs it), `av` (PyAV's FFmpeg libs; the bundled ffmpeg decodes candidate audio) and `hf_xet` (Hugging Face falls back to plain HTTPS downloads).
- Synced lyrics now render as a vertically scrolling track: every lyric line uses the same font size, weight and wrapping whether it is upcoming, current or past, so lines no longer reflow/re-wrap when they become active. The active line stays at a fixed focal position, the track glides up smoothly (~500 ms) as lines advance, past lines fade out above and several upcoming lines stay readable below. Host, `/display` and the Cast receiver share the layout; word/syllable token highlighting and plain/no-lyrics views are preserved.
- The host now hides the YouTube video preview entirely (`App` audio-only): the IFrame player remains mounted offscreen at a real box size so playback and the API continue to work, while the stage is dedicated to the scrolling lyrics and the sidebar shows only the now-playing card.

## [0.1.5]

- Guest phone page now keeps a single SSE connection tied to page visibility: it closes on `pagehide`/hidden and reconnects on `pageshow`/visible, so reopened or backgrounded tabs no longer pile up EventSource connections and stall new searches. Search UI state (button/status/in-flight request) is reset when the page resumes.
- Guest search now aborts after 15 s with a visible "Search timed out — try again" message instead of leaving the button stuck; the server bounds yt-dlp searches at 20 s (504 timeout) and caches identical queries for 45 s.
- SSE keep-alive interval tightened to 5 s so disconnected guest streams are dropped sooner.
- Static assets are served under a versioned URL (`/static/<version>/...`), HTML pages are `Cache-Control: no-store` with versioned asset links, the guest QR URL carries `&v=<version>`, and Chrome launches `/host`/`/start` with `?v=<version>`. Packaged files have an epoch mtime that made browsers cache pre-0.1.5 JS (line-level lyrics / old guest page) for years; versioned URLs force fresh assets after each update.
- Instrumental playback is safe by default: `Playback.INSTRUMENTAL` is selected only when the alignment is verified (score >= 10 and duration delta <= 12 s). Moderate/low-score or otherwise unverified candidates fall back to the original vocal video with synced lyrics and no shift; the unverified candidate id is cleared so it can never be the played video.
- The `instrumental_unverified` tier is now labelled **Original vocals · instrumental unverified** on the host, guest page, `/display` and Cast, and no longer claims instrumental playback. A saved state left by an older version with unverified instrumental playback is downgraded to the original on load.
- Host now-card and player header show the active backing source (`Backing: original video` / `Backing: instrumental`); while a verified instrumental plays, a **Use original** button calls `POST /api/host/fallback` to switch to the original video (lyrics stay synced, shift cleared, pause/resume and playback reporting unchanged).
- Prep cache version bumped to 6 (0.1.4 used 5) so cached outcomes that chose an unverified instrumental are re-prepared; `audio_cache/` is untouched.

## [0.1.4]

- Audio alignment sanity: offsets larger than the plausible lead/trim window (capped at 30 s and leaving at least 80% overlap of the shorter file) are rejected, so a spurious MFCC peak like the -232.5 s match on *Beneath the Mask* is skipped and the next candidate or original-vocals fallback is used. Prep cache version bumped to 5.

## [0.1.3]

- Instrumental candidate selection: candidates must include every significant song-title word, partial-stem uploads (`bass backing track`, `guitar only`, etc.) are rejected, and higher-view uploads get a popularity prior so credible instrumentals outrank low-view uploads.
- Candidates whose YouTube auto-generated captions transcribe sung lyrics are skipped before audio alignment; a vocal upload titled "instrumental" (e.g. a reuploaded vocal mix) can no longer be selected as the backing track.
- Prep cache version bumped to 4 so cached songs are re-prepared with the stricter instrumental selection.

- Word/syllable-level lyric highlighting on the host and `/display`: when the lyrics source carries word timing, the current line renders token by token with past, active and upcoming words; songs without word timing keep the existing line-level highlight and markup.
- LRCLIB `lyricsfile` YAML is now parsed (PyYAML dependency): `lines[]` and `words[]` supply word timing when `hasWordSync` is set, with YAML 1.1 bare tokens such as `no`/`on`/`12:30` kept as lyric text and words validated (monotonic starts inside the line, non-empty text) before use; invalid words fall back to the line.
- Better Lyrics TTML keeps `<span begin end>` word tokens (`itunes:timing="Word"`); line-only TTML output is unchanged, nested background-vocal spans are flattened, and untimed/malformed spans degrade to plain text.
- Lyrics source selection: a word-timed LRCLIB record (or a word-timed Better Lyrics document) wins over a line-timed hit only when the record matches artist/title and is within 3 seconds of the video duration; a line-only `/api/get` hit gets one strict search probe for a same-duration word-timed alternate, and unrelated radio/live edits are never used for word timing.
- Cast display remains line-synced: Cast snapshots strip `words` before sending (measured snapshot growth with words: 11–63 KB vs 4–12 KB stripped), while `/display` and the host use word highlighting.
- Prep cache version bumped to invalidate cached songs for the new word timing and instrumental validation; `audio_cache/` is untouched. Sidecar spec collects `yaml`.

## [0.1.2]

- YouTube metadata parsing now strips channel decorations (`Official`, `Official Artist Channel`, `VEVO`, `- Topic`, `Ch. …`, `hololive`) and detects reversed `Song - Artist` video titles from the channel name; noisy or swapped artist/title values on saved queue items are normalized again on the server before any lyrics provider call.
- LRCLIB lookup falls back from `/api/get` and strict two-field search to `q=` word search, title-only search, and swapped artist/title variants; candidates are ranked by artist/title token similarity and duration closeness, and live, acoustic, cover, radio-edit and far-duration records are rejected.
- Better Lyrics requests send the album (`al`) when known (album candidates come from the matched LRCLIB records or the iTunes Search API); 401/404/422/429 responses are treated as cache misses and fall through to LRCLIB, and a reliable LRCLIB match wins over a guessed-album Better Lyrics hit.
- Lyrics provider outcomes (status, cache miss/hit, lookup strategy, source) are now written to `server.log`.
- Prep cache version bumped to 2: songs previously cached as `no_lyrics` are looked up again on the next queue; `audio_cache/` is untouched.

## [0.1.1]

- Linux AppImage: external processes started by the control center (`xdg-open`, the Chromium window, the bundled server and `kill`) no longer inherit the AppImage runtime environment (`APPDIR`, `APPIMAGE`, `LD_LIBRARY_PATH`, `LD_PRELOAD`, GTK/GIO/GSettings paths, `GTK_THEME`, and the AppImage entries in `PATH`/`XDG_DATA_DIRS`), which crashed host file managers and dialogs with library version and symbol errors.
- Linux: native Google Chrome and native Chromium now rank above snap Chromium when picking the karaoke window browser.
- Linux: snap Chromium is supported with a snap-writable profile under `~/snap/chromium/common/SingSongData/chrome-profile` instead of failing on the unreachable `~/.local/share` profile.
- Control center diagnostics now report the effective Chrome profile directory.
- Release workflow fixes from the v0.1.0 run: nested artifacts from the platform build jobs are collected before publishing, and the workflow actions run on Node 24.

## [0.1.0]

- Initial private release: local karaoke host, YouTube playback, synced lyrics, two-mic mixing, phone queue, Cast display.
- Windows NSIS installer and Linux AppImage/.deb packages (same features; signed in-app updates on Windows and Linux AppImage, combined multi-platform `latest.json`).
