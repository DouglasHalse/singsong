# Validation notes — Tasks 24 (card T12) and Linux support (card T13)

- **Date:** 2026-12-26
- **Host:** Windows 11 Home 10.0.26300, `x86_64-pc-windows-msvc`, development PC (`DouglasGamingPc`); Linux rows on Ubuntu 24.04.3 LTS under WSL2 (see the T13 section below)
- **Browser:** Google Chrome 159.0.8154.113 (installed at the standard Program Files path)
- **Microphones:** no discrete USB singing microphones on this build host (only headset/virtual devices: GSX 1000, DroidCam Virtual Audio, Xbox NUI Sensor array, Steam Streaming Microphone). The real USB microphone models are recorded by Douglas on the TV setup.
- **App build:** Tauri 2 NSIS current-user installer `SingSong_0.1.0_x64-setup.exe`, bundled PyInstaller one-folder sidecar `singsong-server.exe` (FFmpeg LGPL build bundled), version 0.1.0
- **Data root:** `%LOCALAPPDATA%\SingSongData` (installer binaries: `%LOCALAPPDATA%\SingSong`)
- **Repo / branch:** `DouglasHalse/singsong` · `singsong-build`

**Result meanings**
- **Verified** — observed on this host during Task 24, or by the recorded Task 23 automated browser QA on the real server/UI (screenshots re-inspected for this checklist), as cited.
- **Unverified — handed to Douglas** — needs the TV/audio hardware, installed-app interaction, GitHub release publish, Cast device, or Douglas's own judgement. Not claimed here.
- **Partial** — an automated or logic-level check ran; the real-hardware/runtime half is handed over.

## Checklist (28 rows)

| # | Check | Result | Evidence / handover |
|---:|---|---|---|
| 1 | Offline suites | **Verified** | `uv run pytest -q` → `97 passed, 2 deselected, 1 warning in 0.86s` at Task 24; after T13 (Linux support) → `134 passed, 2 deselected, 1 warning`; `node --test tests/web/*.test.mjs` → `tests 29`, `pass 29`, `fail 0` at Task 24, `35 pass` after T13. |
| 2 | Live diagnostics | **Verified** | `uv run pytest -o addopts="" -m live -q` → `2 passed, 97 deselected in 1.19s` on this network: `LyricsService().lookup("Radiohead", "Creep", 239)` returned synced lines (≥10), `YouTubeGateway.search("Radiohead Creep official audio", 3)` returned results with video ids/titles. |
| 3 | Desktop installer (**Douglas**) | **Partial** | Local build succeeded: `cd desktop && npm install && npm run build && npm run tauri -- build` (with `TAURI_SIGNING_PRIVATE_KEY`/`_PASSWORD` from `~/.tauri/singsong.key`) produced `desktop/src-tauri/target/release/bundle/nsis/SingSong_0.1.0_x64-setup.exe` and its 436-byte `.sig`. Generated `installer.nsi` confirms `installMode: currentUser` → `$LOCALAPPDATA\SingSong`, uninstall removes `$INSTDIR` only; `data_root()` is `%LOCALAPPDATA%\SingSongData` so user data is outside it. No GitHub Release exists yet, so downloading/installing `SingSong_<version>_x64-setup.exe` from `DouglasHalse/singsong` Releases is handed to Douglas. |
| 4 | Control center + tray (**Douglas**) | **Unverified — handed to Douglas** | Code present: tray menu (Open SingSong / Open host / Open setup / Quit SingSong), single-instance plugin, close-requested hides window, autostart plugin toggle, `quit_app` stops the sidecar. Task 23 QA rendered the built Vite bundle at 760×660 with a stubbed `__TAURI_INTERNALS__` (screens inspected); the native Tauri window/tray was not opened on this host. |
| 5 | Chrome karaoke windows (**Douglas**) | **Unverified — handed to Douglas** | Chrome 159.0.8154.113 present; `open_setup`/`open_host` launch Chrome app windows with `--app=` and `--user-data-dir=%LOCALAPPDATA%\SingSongData\chrome-profile` in code; no app-mode window was launched from the installed app on this host. |
| 6 | Setup — YouTube step | **Unverified — handed to Douglas** | Requires signing into YouTube Premium in the dedicated Chrome profile; not attempted. Automated QA only rendered setup with seeded confirmed state. |
| 7 | Setup — microphones (**Douglas**) | **Unverified — handed to Douglas** | No USB singing mics on the build host; meters/permission flow not exercised on real devices. |
| 8 | Setup — network (**Douglas**) | **Unverified — handed to Douglas** | No phone/firewall check run from this host. |
| 9 | Finish + TV display (**Douglas**) | **Unverified — handed to Douglas** | No TV attached. Task 23 QA rendered the host lobby from seeded setup-complete state. |
| 10 | Guest join, search, confirm, add (**Douglas**) | **Partial** | Task 23 browser smoke against the real server (CDP Chromium, 390×844, QA data dir) ran a live guest search, opened the confirm sheet, submitted and saw the host move to the preparing state; no physical phones or TV used. |
| 11 | Best-quality playback (**Douglas**) | **Unverified — handed to Douglas** | Real YouTube playback on the TV was not observed. Task 23 screenshot QA used the disclosed YouTube IFrame API stand-in with a seeded `Instrumental · verified sync` song. |
| 12 | Queue visibility + auto-advance (**Douglas**) | **Partial** | Task 23 QA showed waiting queue cards with phase/tier badges and Skip advancing the queue back to the lobby; automatic advance on a real song ending was not observed. |
| 13 | No-lyrics prompt (**Douglas**) | **Partial** | Prompt screen rendered from a seeded no-lyrics item (screenshot inspected: `Skip song` primary, `Play anyway` secondary, no clipping); the real nonsense-artist/title confirm flow was not run. |
| 14 | Host controls + fallback (**Douglas**) | **Partial** | Task 23 QA exercised Pause/Resume, Skip and the microphone drawer on the real UI; `POST /api/host/fallback` is covered by pytest (`test_fallback_switches_instrumental_to_original`, `test_fallback_to_original_downgrades_instrumental`). Task 24 browser smoke (`qa_fallback.py` in scratch, real server + real `/host` UI + IFrame stand-in) called `POST /api/host/fallback?room=K7QP` on a seeded verified instrumental: state became `playback=original`, `tier=vocal_synced`, `instrumental_video_id=null`, `shift_sec=0.0`; both host badges changed to `Original vocals · synced lyrics`; the active lyric line stayed in place; no JS exceptions. **Defect found and fixed:** the stage header badge (`.player-head .badge`) did not refresh on fallback because the stage key ignores tier changes for the same song; `singsong/web/static/js/host.js` now refreshes that badge in place when only the tier/playback changes. Real mic sliders/meters on USB hardware remain Douglas's. |
| 15 | Setup link + TV legibility (**Douglas**) | **Partial** | 1920×1080 host measurements from Task 23 QA: current lyric 115.2px, prev 41.6px, next 44.8px, no horizontal scroll/clipping (screenshots inspected). Reading distance and the `/start?edit=1` saved-values flow are Douglas's. |
| 16 | Restart/quit persistence (**Douglas**) | **Unverified — handed to Douglas** | Installed-app quit/relaunch not run. Queue/room persistence and atomic JSON writes are covered by `tests/test_room.py` / `tests/test_app.py`. |
| 17 | `/display` TV-browser fallback (**Douglas**) | **Partial** | Task 23 QA ran `/display` lobby + player against the real server with seeded data at 1920×1080 (screenshots inspected) and display clock sync is covered by `tests/web/display-core.test.mjs`. A TV browser and the ~5 s host-tab stale overlay were not observed. |
| 18 | Cast receiver deploy + registration (**Douglas**) | **Unverified — handed to Douglas** | No HTTPS deployment, Cast Developer Console registration, or real App ID; `docs/cast-setup.md` documents the steps. |
| 19 | Cast lobby + queue (**Douglas**) | **Unverified — handed to Douglas** | No Cast hardware. Task 23 previewed `cast/receiver/` with a stubbed `window.cast` (`receiver.js`/`display-core.js`/`display.css` unmodified). |
| 20 | Cast lyric sync + failure handling (**Douglas**) | **Unverified — handed to Douglas** | No Cast hardware; display clock-sync logic covered by JS tests. |
| 21 | GitHub update available + busy gate (**Douglas**) | **Unverified — handed to Douglas** | `gh release list -R DouglasHalse/singsong` is empty and no tags were pushed, so there is no vN/vN+1 install pair to observe. Busy-gate logic (`canInstallUpdate`) has JS tests, and Task 23 QA with a stubbed updater showed release notes + disabled install while the party is busy. Signing secrets `TAURI_SIGNING_PRIVATE_KEY` and `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` already exist on the repo; the repo is public. |
| 22 | Update failure / offline safety | **Partial** | UI/logic paths verified with the built Vite bundle + stubbed `__TAURI_INTERNALS__` (`qa_update_errors.py` in scratch): rejected update check → visible `Update check failed: error sending request … dns error`, no uncaught exceptions, server tile stays `Running · v1.0.0`; manual Check repeats the error without crashing. Rejected install (`signature verification failed`) → visible `Update failed: …`, calls `stop_server` then `start_server`, app/server still report v1.0.0 and the update stays listed. Native Tauri updater download against a real release was not run. |
| 23 | Diagnostics, caches, uninstall (**Douglas**) | **Unverified — handed to Douglas** | Installer/uninstall not run. `diagnostics` and `clear_cache` commands exist in `desktop/src-tauri/src/lib.rs`; UI buttons wired in `desktop/src/main.js`. |
| 24 | Superdesign direction chosen (**Douglas**) | **Verified** | Douglas chose and approved **Midnight Minimal** on 2026-12-26; recorded in `docs/design/README.md` with the preview project id `620c3430-a961-4936-9e8f-f47c9a64a45e`, canvas/preview URLs and the seven surface draft ids. Task 22 made no app-code changes. |
| 25 | Design implementation — TV host/player (**Douglas**) | **Partial** | Task 23 QA captured real 1920×1080 screenshots of lobby, player with 3 queued songs and a verified tier, prompt and mic drawer; re-inspected here: current lyric large/legible, prev/next secondary, queue rail with tier badges, controls, Cast button, Microphones button, visible video frame, no clipping/overflow. Viewing from TV singing distance is Douglas's. |
| 26 | Design implementation — guest phone + setup | **Verified** | Task 23 QA at 390×844 (guest search, confirm, queue) and 1280×800 + full-page setup: no horizontal scroll, readable disabled/error states, touch targets ≥44px (guest Remove: 30px visuals, ~50px hit area). Screenshots re-inspected. Disclosed deltas: native dark `<select>` in setup, QR svg gained `viewBox`. |
| 27 | Design implementation — control center + `/display` + Cast | **Verified** | Task 23 QA: 760×660 control center default / update downloading (62%) / party-busy, 1920×1080 `/display` lobby + player, Cast receiver preview (stub `window.cast`; no Cast device); `tests/web/design-tokens.test.mjs` passes (15 `--ss-*` tokens parity across web, Cast receiver and desktop); no console errors. Screenshots re-inspected. |
| 28 | Functional regression after redesign | **Verified** | Suites re-run for Task 24 after the host.js fix: `97 passed, 2 deselected`; JS `29 pass`. Re-run after T13: `134 passed, 2 deselected`; JS `35 pass`. Task 23 browser smoke covered guest search/add, host Start party, preparing, pause/resume, skip, mic drawer, no-lyrics prompt, `/display` player+lobby, control-center update panel, no console errors; Task 24 fallback smoke covers the fallback browser reload (see row 14). No API or behavior changes rode along with the redesign. |

## Local desktop build artifacts (Step 3)

- `desktop/src-tauri/target/release/bundle/nsis/SingSong_0.1.0_x64-setup.exe` — NSIS per-user installer, built with `npm run tauri -- build` and signed with the Tauri updater key (`~/.tauri/singsong.key`).
- `desktop/src-tauri/target/release/bundle/nsis/SingSong_0.1.0_x64-setup.exe.sig` — Tauri updater signature (minisign, 436 bytes). Since T13 the release workflow builds both platforms and assembles the combined `latest.json` itself: each build job writes a platform fragment with `scripts/update-manifest.py fragment` (version, notes, pub_date, url, signature from the `.sig`), and the publish job merges `manifest-windows.json` + `manifest-linux.json` with `scripts/update-manifest.py merge --require windows-x86_64 --require linux-x86_64` and verifies the result against the release assets before `gh release create`.
- Sidecar smoke: `desktop/src-tauri/resources/singsong-server/singsong-server.exe --data-dir <tmp> --port 8799` answered `/api/health` with `{"app":"singsong","server_version":"0.1.0","setup_complete":false}` and served the rebuilt `host.js` (fallback badge fix included).
- `scripts/install.ps1` is a developer shortcut installer, not the shipped install path.

## Linux support — card T13 validation (Ubuntu 24.04.3 LTS under WSL2, headless Xvfb :99)

Full commands and outputs are in `docs/linux-support.md`. Summary rows:

| # | Check | Result | Evidence / handover |
|---:|---|---|---|
| L1 | Offline suites on Linux | **Verified** | Ubuntu 24.04 (WSL2): `uv run pytest -q` → `134 passed, 2 deselected, 1 warning`; `node --test tests/web/*.test.mjs` → `tests 35, pass 35, fail 0`; `cargo test --release --lib` → `13 passed; 0 failed`. Same Python/JS counts on Windows 11; Windows `cargo test --release --lib` → `10 passed; 0 failed` (3 Linux-only tests `cfg`-gated). |
| L2 | Linux sidecar (PyInstaller) build + bundled FFmpeg | **Verified** | `scripts/fetch_ffmpeg.py` downloaded `ffmpeg-master-latest-linux64-lgpl.tar.xz`, sha256 verified against `checksums.sha256`; `FFMPEG_BIN_DIR=… bash scripts/build-sidecar.sh` produced `packaging/dist/singsong-server/singsong-server` + `_internal` (743M) and `desktop/src-tauri/resources/singsong-server.tar.gz`. Windows `scripts/build-sidecar.ps1` rebuilt through the same driver on Windows 11. |
| L3 | Frozen sidecar direct run | **Verified** | `singsong-server --data-dir ~/ss-val/direct-data --port 8799` → 200 `{"app":"singsong","server_version":"0.1.0","setup_complete":false}`; `_internal/ffmpeg/ffmpeg` and `ffprobe` report `N-130772-g8f210b5753-20261225`; clean SIGTERM shutdown. |
| L4 | Linux desktop build (AppImage + deb) | **Verified** | `cd desktop && npm run build && npx tauri build` → `SingSong_0.1.0_amd64.AppImage` (386.6 MB) + `.AppImage.sig` (440 B), `SingSong_0.1.0_amd64.deb` (308.2 MB) + `.deb.sig` (432 B). |
| L5 | `.deb` metadata, install, launch, quit | **Verified** | `dpkg-deb -I`: `sing-song 0.1.0 amd64`, Depends `libayatana-appindicator3-1, libwebkit2gtk-4.1-0, libgtk-3-0`; desktop entry `Categories=AudioVideo;Audio;Music;`, `Exec=singsong`, `Terminal=false`, hicolor icons 32–512. `dpkg -i` installed; under Xvfb the control center opened (760×660), `/api/health` 200 v0.1.0 from the unpacked runtime, Open host/setup passed the verified Chrome argv with `--user-data-dir=<data>/chrome-profile`, Open data/logs called `xdg-open`, a second launch exited (single instance), Quit exited the app with health down, 0 leftover processes and clean uvicorn shutdown. Clean-env launch with `PATH=/usr/bin:/bin` (no uv/cargo/ffmpeg) still worked. |
| L6 | AppImage launch, actions, quit | **Verified** (headless) | `--appimage-extract-and-run` with `APPIMAGE` set: control center window, runtime unpack to `<data>/runtime/0.1.0/`, bundled ffmpeg/ffprobe `N-130772…`, same Chrome argv and `xdg-open` calls, single instance, clean Quit with 0 leftovers. Update panel shows the self-update branch (no `.deb` notice). |
| L7 | XDG autostart entry | **Verified** | Toggling the checkbox writes `~/.config/autostart/SingSong.desktop` with `Exec=/usr/bin/singsong --hidden`; toggling off removes it. |
| L8 | `.deb` update-capability detection | **Verified** | Control center on the `.deb` install shows the package-managed message and no install button; AppImage run shows the normal update text; launch update check failure ("Could not fetch a valid release JSON from the remote", no release published yet) leaves the app usable. Shared JS tests cover the busy gate and self-update gating. |
| L9 | Diagnostics on Linux | **Verified** | Show diagnostics renders `SingSong 0.1.0`, `Platform: Linux (Ubuntu 24.04.3 LTS)`, `Server running: true`, `Server version: 0.1.0`, setup/party/queue lines (further lines in the scrollable block: Chrome, sidecar path, self-update, data/logs). |
| L10 | Firewall helper on Linux | **Partial** | `tests/test_firewall.py` covers ufw/firewalld/missing-backend/pkexec-failure/Linux-platform and Windows fallback cases; `/api/setup` and the Setup page expose the backend state and copyable command (`tests/test_app.py`, `tests/web/setup-firewall.test.mjs`). No ufw/firewalld backend in the WSL environment, so no real rule was added and no phone reachability check ran. |
| L11 | Combined `latest.json` tooling | **Partial** | `tests/test_update_manifest.py` passes on Windows and Linux; local rehearsal with the real Windows `.exe.sig` and Linux `.AppImage.sig` produced a merged manifest that `verify --assets-dir` accepted. The release workflow has not run on GitHub Actions yet — the operator tags `v0.1.0` after this card merges. |
| L12 | Real desktop session checks (tray icon, close-to-tray, tray Quit, Chrome windows with a real browser, YouTube sign-in, mics) | **Unverified — handed to Douglas** | Xvfb has no AppIndicator host and no browser is installed in the WSL environment; Chrome argv/profile were verified with a stub binary on PATH. |
| L13 | AppImage in-app update end to end from a signed GitHub Release | **Unverified — handed to Douglas** | Needs a published v0.1.0 and a later vN+1; no tag or release was created by T13. |
| L14 | GitHub Actions Linux build job (`ubuntu-22.04`) | **Unverified — operator tag run** | Every step was rehearsed locally on Ubuntu 24.04; the first real execution is the `v0.1.0` tag run after merge. |

## Handover to Douglas (unverified rows)

Rows needing the TV/audio setup, installed app, GitHub Releases or Cast hardware:
3 (install/uninstall interaction), 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14 (real mics/audio), 15 (singing-distance check), 16, 17, 18, 19, 20, 21, 23.
Rows 22, 25 and the browser halves of 10/12/13/14/15/17 have automated or logic-level evidence only, as described above.

For card T13 (Linux) the handed-over rows are L12 (real desktop session: tray icon, close-to-tray, tray Quit, Chrome windows with a real browser, YouTube sign-in, microphones), L13 (AppImage in-app update from a signed GitHub Release) and L14 (first GitHub Actions `ubuntu-22.04` release run, triggered by the operator's `v0.1.0` tag after merge).

No failures were left open: the one defect found during Task 24 validation (stale host stage badge after fallback to original) was fixed and re-verified.

## Word/syllable-level lyrics — card T17 validation (2026-12-26)

Host: Windows 11 development PC (`DouglasGamingPc`); server run from the worktree
`word-level-lyrics` (`uv run python -m singsong --data-dir <scratch> --port 8797`) and headless
Google Chrome 159.0.8154.113 driven over CDP. No Cast hardware, TV or USB microphones were used.

| # | Check | Result | Evidence / handover |
|---:|---|---|---|
| W1 | Offline suites | **Verified** | `uv run pytest -q` → `179 passed, 50 deselected, 1 warning` (was 155 passed before T17); `node --test tests/web/*.test.mjs` → `tests 46, pass 46, fail 0` (was 38). `cd desktop && npm ci && npm run build` → `vite v7.3.8 … 14 modules transformed`, built in 148 ms. |
| W2 | Live lyrics probe (LRCLIB word sync + line-only) | **Verified** | Through `LyricsService.lookup`: MARINA — Purge The Poison (197 s) → `source=lrclib timing=word lines=65 words=445`; Iggy Pop — Private Hell (171 s) → `source=lrclib timing=word lines=28 words=135` (word timing from the same-duration alternate record `Private Hell (Iggy & Green Day)`, 170 s, found by the strict-search probe; T16 regression song still returns synced lyrics); Red Hot Chili Peppers — Snow (Hey Oh) (335 s) → `source=betterlyrics timing=word lines=73 words=514` (TTML Word spans); Smash Into Pieces — Six Feet Under (200 s) → `source=lrclib timing=line lines=59 words=0` (line-only fallback). Full 24 synced rows of `tests/fixtures/lyrics_testset.json` re-run live: 24/24 non-null synced (no lookup regression), **15/16 `expected_word_sync` rows returned `timing=word`**, 8/8 line-only rows stayed `timing=line`; the one word-sync miss is Dan Croll — From Nowhere (Baardsen Remix), whose current LRCLIB records all report `hasWordSync: false` (Better Lyrics cache is line-only), i.e. no word source exists live today. |
| W3 | Malformed / mismatched data stays line-level | **Verified** | Unit tests: out-of-order, out-of-bounds, empty-token and missing-timestamp word arrays fall back to line-level; a word-synced record 15 s off the video duration is rejected for word timing while the matched line record is used; a line-only `/api/get` hit keeps its doc when the strict-search probe finds no word alternate. YAML 1.1 traps from LRCLIB `lyricsfile` (`text: on`, `text: 12:30`) are preserved as lyric text. |
| W4 | Real browser `/display` word highlighting (headless Chrome, real server, real JS/CSS) | **Verified** | Seeded MARINA word-synced song; `/display?room=T17X` rendered over CDP: paused at 14.9 s → `.disp-current.has-words` with active token `witches ` (computed opacity 1, color `rgb(232, 235, 239)`), 4 `.lyric-word.past` (opacity 0.7), upcoming tokens 0.34; SSE playback report to 17.5 s moved the highlight to `Mystical `; a playing report at 24.0 s advanced the active word to `planet, ` after 1.2 s; after `POST /api/host/advance` to a line-only song the DOM had no `.lyric-word` spans and `.disp-current` showed the plain line text. Zero JS exceptions; 1920×1080 screenshots re-inspected (prev/current/next layout, queue footer, no clipping). |
| W5 | Host lyrics markup + CSS | **Partial** | `lyricsMarkup` from `singsong/web/static/js/lyrics-view.js` rendered with `singsong/web/static/app.css` in headless Chrome at 1600×900: active word glow, past/upcoming ladder, prev/next intact (screenshot inspected). The live `/host` page with the YouTube IFrame player and real playback clock was not driven headlessly; `player.js` repaints on line **and** active-word change using the same `PlaybackClock`/`shift_sec` path. Handed to Douglas: real HDMI/TV playback feel. |
| W6 | Cast decision: line-level only | **Verified (payload) / Unverified (hardware)** | Measured `/api/display` snapshots with real word-synced docs: MARINA 30,971 B with words vs 7,858 B stripped; 2Pac — Ambitionz Az A Ridah (901 words) 63,075 B vs 12,391 B (near Cast custom-message size limits); Iggy Pop 10,989 B vs 4,150 B; a line-only song is unchanged (~7.0 KB). Because Cast message latency is ~100–300 ms and word changes are ~1–4/s, `cast-sender.js` calls `stripWordTiming(snapshot)` on every message (unit-tested; Cast receiver still renders word spans if a worded snapshot ever arrives). `/display` and the host use local clocks (display: per-frame extrapolation from `position_sec`/`at_ms`; `lyricFrame` costs 0.034 µs and `lyricsMarkup` ~0.9 µs on a 102×9-word doc in Node). Real Cast device latency/visual check: **Unverified — handed to Douglas**. |
| W7 | Packaging with PyYAML | **Verified** | `pyyaml>=6` added to `pyproject.toml` (uv.lock updated); `packaging/singsong-server.spec` collects `yaml`. `uv run python scripts/build_sidecar.py` → exit 0, `packaging/dist/singsong-server/_internal/yaml` contains `__init__.py`, `_yaml.cp312-win_amd64.pyd`, …; frozen `singsong-server.exe --data-dir <scratch> --port 8798` answered `/api/health` with `{"app":"singsong","server_version":"0.1.2","setup_complete":false}`. (Build artifacts removed from the worktree after the smoke; the staged copy under `desktop/src-tauri/resources/` is gitignored.) |

Handed to Douglas for card T17: W5 real `/host` HDMI playback with YouTube and singing-distance
legibility, W6 real Cast device payload/latency (and receiver registration), guest-phone queue
display unchanged (it does not render lyrics). No defects were found that remain open; the CSS
contrast ladder was tuned once after inspecting the first `/display` screenshots (active word got
a glow, past 0.78→0.70, upcoming 0.38→0.34) and re-captured.

## Instrumental playback safety — card T18 validation (2026-12-26)

Host: Windows 11 development PC (`DouglasGamingPc`); server run from the worktree
`instrumental-safety` (`uv run python -m singsong --data-dir <scratch> --port 8796`) and headless
Chromium (Playwright build `chromium-1223`) driven over CDP with the disclosed YouTube IFrame
API stand-in. No TV, real YouTube embed or USB microphones were used.

| # | Check | Result | Evidence / handover |
|---:|---|---|---|
| S1 | Offline suites | **Verified** | After rebasing onto `a70379b` (v0.1.4): `uv run pytest -q` → `199 passed, 50 deselected, 1 warning` (191 passed on `origin/main` before T18); `node --test tests/web/*.test.mjs` → `tests 51, pass 51, fail 0` (was 46), including the new `tests/web/host-view.test.mjs`; `cd desktop && npm ci && npm run build` → `✓ built in 130ms`. Version files stay at 0.1.4; `PREP_VERSION` is 6 (0.1.4 bumped 4→5, T18 bumps 5→6 to invalidate 0.1.4's cached unverified outcomes). No Rust files changed, so `cargo check --locked` was not run. |
| S2 | Safe playback policy | **Verified** | `tests/test_quality.py`: verified alignment (score 12.5, delta 2 s) still yields `instrumental_verified` + `Playback.INSTRUMENTAL` + offset shift; moderate (7.0), low (3.0/0.0), below-threshold (9.9) and long-duration-delta (score 12, delta 15 s) alignments all yield `instrumental_unverified` + `Playback.ORIGINAL`, `instrumental_video_id=None`, `shift_sec=0`. `tests/test_prep.py`: prep outcomes match, synced lyrics are preserved, and a cached v5 entry with unverified instrumental playback is ignored after the `PREP_VERSION=6` bump (re-prepared to original playback). |
| S3 | Saved-state migration | **Verified** | `tests/test_room.py` plus real-server load: a seeded `state.json` with a legacy `instrumental_unverified`/`instrumental` item was rewritten on load to `playback=original`, `instrumental_video_id=null`, `shift_sec=0`, `tier=vocal_synced`; verified instrumental state survives unchanged. |
| S4 | Host backing label + Use original (real server, real `/host` UI) | **Verified** | Seeded verified instrumental now-playing, then headless CDP run at 1920×1080: header and now-card both showed `Instrumental · verified sync` / `Backing: instrumental` with a `Use original` button; a real click on the header button changed state to `playback=original`, `tier=vocal_synced`, `instrumental_video_id=null`, `shift_sec=0`, both badges became `Original vocals · synced lyrics`, both backing labels became `Backing: original video`, the button disappeared, lyrics stayed synced (current line rendered) and the player loaded `origAAAAAAA` after `instBBBBBBB` (stand-in load log). Pause → `/api/display` reported `playing=false`, Resume → `playing=true`. Screenshots inspected: compact inline header row, now-card backing row, no clipping. |
| S5 | Unverified fallback in the live UI + `/display` label | **Verified** | Advancing to the seeded safe unverified item rendered `Original vocals · instrumental unverified` in both host badges with `Backing: original video` and no `Use original` control; the original video id was loaded. `/display?room=T18X` badge rendered `Original vocals · instrumental unverified`; `tests/web/display-core.test.mjs` and `shared.test.mjs` cover the same labels. Zero JS exceptions. |
| S6 | Real TV/YouTube playback, HDMI legibility, Cast hardware | **Unverified — handed to Douglas** | The browser run used the IFrame stand-in; no real YouTube video, TV or Cast device was tested. Real-embed behavior and singing-distance legibility of the backing line and **Use original** button remain Douglas's. |

Handed to Douglas for card T18: S6 (real YouTube embed, TV readability of the backing label and
**Use original** button, Cast hardware). No defects stayed open; the only failure during the
browser run was in the QA script itself (button text concatenated into `textContent`), fixed in
the scratch script before the recorded run.

## Audio vocal-presence check — card T19 validation (2026-12-26)

Host: Windows 11 development PC (`DouglasGamingPc`, 16 logical CPUs, no GPU used); Python 3.12.13
venv; FFmpeg 9.0.1 from the Hermes toolchain for decoding. Base: `origin/main` `e3b3642` (v0.1.5);
version files kept at 0.1.5, `PREP_VERSION` 6 → 7. No TV, YouTube embed or Cast hardware was used.

### Detector choice (spike on 21 saved candidate clips)

Corpus (scratch, not committed): the ten Caesars "Jerk It Out" search clips (vocal uploads
`XOB0r6n_rEg`, `MKYEYKYWRaM`, the karaoke/guide-vocal `cg10FeEYSSQ`, the official vocal video
`w869Avr_fXI`, and six genuine instrumentals including `6P83Ignwdck`) plus all 11 instrumental
candidates of `tests/fixtures/lyrics_testset.json`; 69 MB of webm/mp3, 95–335 s each. Lyrics
for matching came from the app's own `LyricsService` lookup (LRCLIB / Better Lyrics), 20 of 21
clips; the Catherine: Full Body OST row has no lyrics source (`expected_lyrics: none`).

| Option (all CPU, local, no API key) | Footprint | Load | Per 3–4 min clip | Result on the corpus | Verdict |
|---|---|---|---|---|---|
| **faster-whisper `tiny` (multilingual, language auto, CTranslate2 `int8`)** | model 78.2 MB (`model.bin` 75,538,270 B + tokenizer/vocab/config); installed deps ctranslate2 70 MB, onnxruntime 49 MB, tokenizers 7.8 MB, PyAV 2 MB + 81.5 MB FFmpeg libs, huggingface_hub + hf_xet 13.6 MB | 8.3 s first run (78 MB download from Hugging Face), 0.5–0.7 s warm | mean 3.3 s, median 2.5 s, max 8.6 s (20 clips = 66.5 s) | vocal uploads rejected (15–21 matched lyric words, 17–23 bigrams across 3 runs); 16 clean clips: max 3 matched words / 2 bigrams | **chosen** |
| faster-whisper `tiny.en` | same model/runtime size; English only | 8.8 s first, 0.5 s warm | 1.0–5.6 s (21 clips = 55 s) | vocal uploads rejected (23–27 words / 31–34 bigrams), but Whisper-en hallucinated 154 words on the genuine *The Moss* karaoke in one run and 0 in another | rejected: English-only, heavier hallucination loops, no size saving |
| whisper.cpp `tiny.en` (`pywhispercpp`) | `ggml-tiny.en.bin` 77.7 MB; 2 pip packages, no CTranslate2 | 7.1 s first, 0.1 s warm | 0.5–2.5 s | all 18 instrumentals 0 words, but low sensitivity on vocal mixes: `MKYEYKYWRaM` 13 words (2 matched words / 6 bigrams), `XOB0r6n_rEg` 27 (8/7), `w869Avr_fXI` 78 (11/18), `cg10FeEYSSQ` 0 words (missed) | rejected: thresholds would have to drop; risk of missing quiet vocal mixes; another native lib to package |
| Silero VAD v5 ONNX (vocal-activity model, 2.2 MB, onnxruntime) | 2.2 MB model, onnxruntime 49 MB | — | 0.2–0.6 s | speech probability mean ≤ 0.08 on every clip, including the pure vocal mix `XOB0r6n_rEg` (max 0.5 s rolling average 0.04–0.25) | rejected: does not classify singing as voice activity |
| faster-whisper with `vad_filter=True` (Silero VAD v6) | — | — | 0.2–0.8 s | vocal uploads transcribed as 0 words (`XOB`, `w869`) or "Thank you" (`MKY`) | rejected: the VAD filter removes sung vocals; the check runs with VAD off |

Raw word counting was rejected outright: Whisper's hallucinated filler over instrumental music
is run-dependent (0 to 154 words for the same file in two runs), so the verdict is a lyric-token
match against the song's own synced lyrics — distinct content words (stopwords, sung filler and
Whisper boilerplate like "thank you for watching"/"the end of the video" ignored) ≥ 8 or matching
word bigrams ≥ 4. The multilingual `tiny` model was chosen over `tiny.en` at the same size because
the library contains non-English songs; transcription runs with `language=None` (auto-detect).

### Acceptance rows

| # | Check | Result | Evidence / handover |
|---:|---|---|---|
| V1 | Offline suites | **Verified** | `uv run pytest -q` → `231 passed, 50 deselected` (203 on `e3b3642` before this card); `node --test tests/web/*.test.mjs` → `tests 51, pass 51, fail 0`; `uv run python scripts/check-version.py 0.1.5` → `Version files match 0.1.5`; `uv run python scripts/release-notes.py 0.1.5` renders 0.1.5 notes. Unit tests: `tests/test_vocal_detect.py` (19: markers/apostrophes, hallucination loop stays clean, stray "thank you", marker-only, thresholds, lyric fingerprint/vocabulary, cache round-trip/fingerprint/detector-version/unverifiable/corrupt, detector check with stubbed transcribe, no-lyrics → unverifiable, ffmpeg decode, PyAV stub, recorded 21-clip results) and 10 new `tests/test_prep.py` cases (audio-vocal skip, caption gate runs first, genuine accept, detector error, timeout, missing detector, failure-then-clean candidate, cache hit skips audio fetch + detector, cache ignores changed lyric lines, vocal rejections do not consume alignment attempts). |
| V2 | Production detector over the 21-clip corpus | **Verified** | `uv run --with faster-whisper python scratch/t19/record_corpus.py <worktree> <scratch>` → 21 rows in `tests/fixtures/vocal_detector_recorded.json` + the text below: vocal uploads `XOB0r6n_rEg` (145 words, 15 matched words, 17 bigrams, 2.6 s), `MKYEYKYWRaM` (192/20/20, 5.5 s), `w869Avr_fXI` official vocal video (225/22/27, 4.5 s) → **vocals**; `cg10FeEYSSQ` Zoom Karaoke with guide vocals (79/5/4, 8.6 s) → vocals, but it is auto-captioned so the caption gate rejects it first and its audio verdict is borderline across runs (0–5 matched words); `6P83Ignwdck`, `8YATlXVaOP4`, `jt2xsFVXkmE`, `p_3Hh03FeuQ`, `yiIVgvFRmnQ`, `yXWrzNTjA7o` → **clean** (0–4 words, 0 matched); ten testset instrumental candidates → **clean** (max `-ONs12auOuo` 38 words/3 matched/2 bigrams, `khwdMAe4jhQ` 54/2/1, `zu4BqWu_M28` 11/1/1, `pWImPA8ixAU` 3/0/0, rest 0–2 words). `Au77TB14xHo` has no lyrics source → **unverifiable** (fail-safe); its testset song (`expected_lyrics: none`) never enters instrumental search in the app. Margins: vocal uploads ≥ 15 matched words / ≥ 17 bigrams vs threshold 8 / 4; clean clips ≤ 3 / ≤ 2. Two extra multilingual reruns gave the same verdicts on the three vocal uploads (13–21 matched words, 15–23 bigrams). `pWImPA8ixAU` transcribed as 134 hallucinated words in a `tiny.en` run and 3 words in the multilingual run — the reason raw counts are never used. |
| V3 | Caption-unavailable vocal upload rejected by audio check (real pipeline) | **Verified** | The official vocal video `w869Avr_fXI` has no auto-captions (`has_sung_vocals` → `False`); its audio check returns **vocals** (22 matched words, 27 bigrams, V2), so the caption gate alone would admit it and the audio check rejects it. End-to-end `scratch/t19/e2e_prep_check.py <worktree> <scratch> captions-stripped` (real `WhisperVocalDetector` + `VocalCache` + caption gate stubbed to "captions unavailable" + cached corpus audio, alignment stubbed): rank-boosted `XOB0r6n_rEg` is fetched, audio-checked and skipped as `vocals` (cache file `XOB0r6n_rEg__faster-whisper-tiny-int8-v1.json`), no alignment call is spent on it, and the next ranked genuine candidate `jt2xsFVXkmE` (cache `clean`) is aligned and verified in 5.9 s. |
| V4 | Prep integration and fail-safe paths (unit + real detector) | **Verified** | `tests/test_prep.py`: vocal candidate skipped (genuine next candidate verified, alignment called only for it), `fetch_audio` used once per candidate, caption gate runs before the detector, detector exception → `instrumental_unverified` + `Playback.ORIGINAL` + cleared candidate id + no alignment call, timeout (`vocal_timeout_sec`) → same, `vocal_detector=None` → same without audio fetch, one failing candidate does not stop the next clean candidate, `VocalCache` hit skips audio fetch and detector, changed lyric lines invalidate the cache, three vocal rejections do not consume the 3 alignment attempts. Real detector: `e2e_prep_check.py … happy` → 7.5 s, `instrumental_verified` `6P83Ignwdck` with one fetch; `… detector-missing-model` (invalid model → load failure) → 5.9 s, `instrumental_unverified`, `playback=original`, `instrumental_video_id=None`, zero alignment calls, warning logs `vocal check failed for instrumental candidate …` and `not verified: vocal check unavailable`; `… cache-hit` → second prep 2.0 s with 0 detector calls and 0 audio fetches. |
| V5 | Packaging (PyInstaller sidecar) | **Verified** | `pyproject.toml` adds `faster-whisper>=1.2` (uv.lock updated); `packaging/singsong-server.spec` collects `faster_whisper`, `ctranslate2`, `tokenizers`, `huggingface_hub` and excludes `onnxruntime` (only faster-whisper's unused VAD filter needs it), `av` (PyAV, 83.5 MB of FFmpeg libs, only used by faster-whisper's file decoder — `vocal_detect._ensure_av_importable()` stubs it because SingSong decodes with the bundled ffmpeg) and `hf_xet` (optional Hugging Face download accelerator; the frozen app falls back to plain HTTPS). |
| V6 | Frozen sidecar build + live smoke (Windows) | **Verified** | `uv run python scripts/build_sidecar.py` on this tree → exit 0; `packaging/dist/singsong-server` 731 MB (new packages: ctranslate2 72.3 MB, tokenizers 8.1 MB, huggingface_hub 3.4 MB, faster_whisper 1.4 MB; no `onnxruntime`, `av`/`av.libs` or `hf_xet` in `_internal`). Three live runs of `singsong-server.exe --host 127.0.0.1 --port 8791..8793` with `POST /api/queue` for `w869Avr_fXI` "Jerk It Out" / Caesars / 188 s: **(a) cold model**: fresh data dir → `/api/health` `{"app":"singsong","server_version":"0.1.5","setup_complete":false}`; log `vocal detector model tiny not cached under …\sidecar-data\models; downloading from Hugging Face` → `vocal detector model tiny ready in 7.6s` → `vocal check for 6P83Ignwdck: clean (0 words, 0 matched lyric words, 0 lyric bigrams; detector faster-whisper-tiny-int8-v1)`; ready in ~56 s with `tier=instrumental_verified`, `playback=instrumental`, `instrumental_video_id=6P83Ignwdck`, `shift_sec=-0.88`, `alignment={offset_sec:-0.88, standard_score:21.80, duration_delta_sec:8.02}`; data dir held `models/` (75 MB), `vocal_cache/6P83Ignwdck__faster-whisper-tiny-int8-v1.json` (`verdict":"clean"`) and `prep_cache/`. **(b) warm cache**: data dir pre-seeded with the downloaded model → log `vocal detector model tiny ready in 0.2s` (no download line), `vocal check for 6P83Ignwdck: clean (1 words, 0 matched lyric words, 0 lyric bigrams…)`, same verified state in ~42 s. **(c) offline cold** (`HF_HUB_OFFLINE=1`, empty models dir): candidates `6P83Ignwdck`, `jt2xsFVXkmE`, `8YATlXVaOP4` each logged `vocal check failed for instrumental candidate …: Cannot find an appropriate cached snapshot folder …` + `not verified: vocal check unavailable`, one candidate (`EeELkNrQr-A`) was skipped earlier by the caption gate (`auto captions contain sung lyrics`), and after 3 attempts the song finished `tier=instrumental_unverified`, `playback=original`, `instrumental_video_id=null`, `shift_sec=0.0`, `alignment: null` (~27 s). |
| V7 | Cold model download / offline behaviour | **Verified** | Cold load 8.3 s in the venv / 7.6 s in the frozen sidecar (78 MB `Systran/faster-whisper-tiny`, MIT per the Hugging Face API); warm load via `local_files_only=True` 0.5–0.7 s (venv) and 0.2 s (frozen), no network. Empty models dir + offline → detector raises and prep falls back to original playback (V4, V6c). |
| V8 | Linux build and smoke | **Unverified — handed to Douglas / CI** | No Linux run in this card. The change is Python-only (no Rust, no JS); `uv.lock` resolves the same wheels for Linux (`onnxruntime`, `av` and `hf_xet` excluded from the bundle), and `scripts/build-sidecar.sh` is unchanged; the first Linux sidecar build and AppImage/deb run needs a Linux host or the release workflow. |
| V9 | Non-English songs | **Partial / untested row** | The multilingual model was chosen for language coverage (auto language detection), but the labeled corpus is English-only; no non-English vocal-upload/instrumental pair was measured. English vocal uploads were transcribed in English by auto-detection in every run. |
| V10 | Real TV/YouTube playback, Cast hardware | **Unverified — handed to Douglas** | Unchanged from T18: no real embed, TV or Cast hardware was exercised; the tier labels and fallback behaviour are unchanged. |

Handed to Douglas for card T19: V8 (Linux sidecar build/AppImage), V9 (non-English songs),
V10 (real TV/YouTube embed and Cast, unchanged from T18). No defects remained open during this
card; the two script-side failures during acceptance (`e2e_prep_check.py` ordering being
re-ranked by the pipeline itself, and the second cache-hit run reusing a store that already
contained the song) were fixed in the scratch script before the recorded runs.


## Song-identity matching and candidate discovery — card T20 validation (2026-12-26)

Host: Windows 11 development PC (`DouglasGamingPc`, 16 logical CPUs, no GPU used); Python 3.12.13
venv. Base: `origin/main` `cc08842` (v0.1.6); version files stay at 0.1.6, `PREP_VERSION` 7 → 8.
Python-only change (no Rust or JS files touched), so `cargo check --locked` / `npm run build` were
not run. No TV, YouTube embed or Cast hardware was used.

### Recorded fixtures and metric table

`tests/fixtures/instrumental_search/` holds recorded YouTube flat-search metadata (video id, title,
channel, channel id, verified flag, duration, view count, first 200 description characters; no audio
or lyrics) for the 37 testset songs plus the two hard cases (Grouplove "Welcome To Your Life" 245 s,
Caesars "Jerk It Out" 188 s): 39 song files + `manifest.json`. Each song was searched with the ten
`build_queries()` templates (8 results each) on 2026-12-26 from this PC; 39 × 10 = 390 searches took
87 s in the recorder (3 threads). A live replay of the ten queries for "Jerk It Out" through
`YouTubeGateway.search` took 6.1 s (0.50–0.72 s per query, 37 unique candidates, 19 ranked, top six
identical to the fixture). `PrepManager` runs the queries sequentially under a 45 s search budget
with a 15 s per-query timeout and stops when the budget is exhausted (`tests/test_prep.py` covers
the budget stop and a timed-out query being skipped while the next query still runs).

Labels were reviewed by hand (`expect.genuine` = right-song instrumental/karaoke of the requested
version; `expect.vocal_upload` = right title but sung vocals in captions/audio; `expect.wrong` =
another song, artist, arrangement or partial stem). Baseline = the 0.1.6 matcher (`origin/main`:
four queries × 6 results, old hint/duration/title-substring scoring) re-run over the same recorded
results (first 6 results of the four old queries). New = this card. Shortlist = top six candidates
(`PrepManager` keeps `max(2 * max_attempts, 5)` = 6).

| Metric (39 recordings) | Baseline | New |
|---|---:|---:|
| Verified/positive candidate in shortlist | 12/12 | 12/12 |
| Songs whose shortlist holds only genuine right-song candidates | 18/39 | 26/39 |
| Testset positives with a clean shortlist (11 songs) | 4/11 | 7/11 |
| Testset negatives with a clean shortlist (26 songs) | 13/26 | 18/26 |
| Negatives incl. "Welcome To Your Life" with a clean shortlist (27) | 14/27 | 19/27 |
| Negatives with an empty shortlist (27) | 14/27 | 18/27 |
| Wrong/vocal candidates in the shortlist (all songs) | 45 | 23 |
| Genuine candidates in the shortlist (all songs) | 48 | 54 |
| Wrong/vocal candidates admitted at any rank | 58 | 32 |
| Candidates ranked in total | 121 | 115 |

Hard cases:

- **"Welcome To Your Life"** (245 s): no genuine Grouplove instrumental exists in the recorded
  results. Both 0.1.2 false positives are rejected: CC Karaoke `_IFjam3qu-I` "Simple Plan • Welcome
  To My Life …" (`title_missing:your` and the foreign credit "Simple Plan"), and `p6mflH0MWt0`
  Tears for Fears "Everybody Wants to Rule the World (Instrumental)" (`title_missing:welcome,your,life`).
- **"Jerk It Out"** (188 s): six genuine instrumentals rank ahead of the stems (`6P83Ignwdck` first,
  `jt2xsFVXkmE` second); `MKYEYKYWRaM` (bass backing), `ZW_47TT_q-k` (drumless), `UZPc5NeN5mQ`
  (guitar tuition backing) and `PvmQF0WdHsk` ("Instrumental Edit") are rejected outright. The vocal
  upload `XOB0r6n_rEg` still ranks 4th because it carries the artist and title in its title; like
  the karaoke-with-guide-vocals uploads (`EeELkNrQr-A`, `cg10FeEYSSQ`) it is left to the T19 caption
  and audio gates.
- **"From Nowhere (Baardsen Remix)"**: the old matcher rejected every title containing "remix". The
  new version handling finds five Baardsen Remix instrumentals/karaoke (Love Music ×2, Metal
  Instrumentals, Empty Orchestra Karaoke, Sam); all five pass the caption prefilter
  (`YouTubeGateway.has_sung_vocals` → False) but were not re-transcribed with the Whisper gate. The
  testset row keeps its old `instrumental_available: false` review; the fixture records the new
  review separately (`review_instrumental_available: true`).

Known leaks that remain (visible metadata cannot separate these from the right song): Retrograde —
`XgdVBZeEGQ8` "Retrograde WeanNaomi 3022 karaoke" (wrong song, 5th); Beck "Colors" —
`G6vrYEk8CSk` "Colors Karaoke - Black Pumas Instrumental …" (wrong artist, 3rd) and `tK2wkbZwPhU`
generic "Colors Backing Track" (4th); Stephen "Crossfire" — `tbzAJtJPn2s` "Brandon Flowers Crossfire
Instrumental Original" (5th) and `syO72sch23s` "Crossfire Kebangkitan Karaoke No Vocal" (6th);
generic one-word titles ("Glow", "Rust", "Underwater", "Lyla", "Ghosts", "Nova Scotia") still admit
unrelated songs with the same word; the alias "Tupac" for 2Pac is rejected as a foreign credit in
`kh1R19QpP9o` (genuine remake). All of these end up in the unverified path: T18 keeps the original
video playing unless alignment and the T19 audio vocal check pass.

### Acceptance rows

| # | Check | Result | Evidence / handover |
|---:|---|---|---|
| W1 | Offline suites | **Verified** | `uv run pytest -q` → `314 passed, 50 deselected` (231 on `cc08842` before this card); `node --test tests/web/*.test.mjs` → `tests 51, pass 51, fail 0`; `uv run python scripts/check-version.py 0.1.6` → `Version files match 0.1.6`; `uv run python scripts/release-notes.py 0.1.6` renders the 0.1.6 notes. New/changed tests: `tests/test_instrumental.py` (29 total, 21 new: query expansion/quoting, credit normalization, Unicode/apostrophe folding, meaningful parentheticals, remix requests and added-version conflicts, neutral `(Original Mix)`/`(Instrumental Mix)`, partial stems/tribute/slowed rejections, foreign credit vs collaborator vs reversed title, anonymous karaoke acceptance, Topic/VEVO channel rejection and karaoke-Topic exception, description `Artist:` field conflict, verified-channel conflict, misspelling tolerance, empty/missing metadata, explain reasons), `tests/test_instrumental_search.py` (57: manifest/testset coverage, label consistency, 39 golden ranked lists, 12 verified-candidate top-6 checks, Welcome/Jerk/From Nowhere hard-case tests, metric-vs-manifest check), `tests/test_prep.py` (3 new: 10 queries at 8 results, budget stop after one slow query, timed-out query skipped and next query still used), `tests/test_youtube.py` (2 new: identity metadata → `SearchResult`, defaults when absent), `tests/test_quality.py` (`PREP_VERSION == 8`). |
| W2 | Recorded search fixtures | **Verified** | 39 files + `manifest.json` (1.4 MB) under `tests/fixtures/instrumental_search/`: 37 testset songs + `ng8cDzyktEY` ("Welcome To Your Life") + `w869Avr_fXI` ("Jerk It Out"); ten queries per song, ≤8 results each, 390 searches in 87 s; `manifest.json` stores the query templates, the song→file map, group counts (11 positives / 26 negatives / 2 hard cases) and baseline/new metrics. Every label id is asserted to exist in the recorded results, labels are disjoint, `expect.ranked` (golden order) equals what `rank_instrumentals()` produces from the recording, and `never_shortlist` ids are disjoint from it. |
| W3 | Metric table | **Verified** | Baseline vs new computed from the same recorded results (table above); `tests/test_instrumental_search.py::test_fixture_metrics_match_recorded_baseline_and_new` recomputes the new column from the fixtures and asserts it equals `manifest.json`, plus the recorded improvements (top-6 wrong 45→23, negative clean shortlist 14→19, wrong leaked at any rank 58→32, testset positive clean shortlist 4→11). |
| W4 | Identity/version rules offline | **Verified** | See W1 unit list. Every rejection path has a reason string (`reject_term:<term>`, `no_hint`, `duration_outlier`, `title_missing:<tokens>`, `version_conflict:<keywords>`, `artist_credit:<name>`, `artist_channel:<owner>`, `description_artist:<name>`, `verified_channel:<channel>`). |
| W5 | Candidate discovery bounds and latency | **Verified** | Ten `build_queries()` templates (5 when the artist is empty), 8 results requested per query (`tests/test_prep.py`), 45 s `search_budget_sec` with 15 s per-query timeout (`asyncio.wait_for` around the to-thread search; failures/timeouts are logged and skipped); live replay for "Jerk It Out" took 6.1 s for 10 queries (37 unique candidates, 19 ranked). `YouTubeGateway._entry_to_result` carries `channel_id`, `channel_is_verified` and the first 200 description characters from the existing flat search entry (no extra network calls). |
| W6 | Remix handling and expanded recall | **Verified** | "From Nowhere (Baardsen Remix)" fixture: five genuine remix instrumentals/karaoke found (baseline 0) and all five caption-clean via `has_sung_vocals`; "Flame (Roosevelt Remix)" still finds none (no remix instrumental exists in its recorded results); unit tests cover remix request match, remix-of-remix mismatch, added-remix rejection on a plain song and the neutral `(Instrumental Mix)` block. |
| W7 | Linux build and live network reruns | **Unverified — handed to Douglas / CI** | No Linux run in this card (Python-only change; `scripts/build-sidecar.sh` and the PyInstaller spec are untouched). The `-m live` testset checks were not re-run this session; the payloads they search for were recorded live on 2026-12-26 into the fixtures instead. |
| W8 | Whisper verification of the From Nowhere candidates and real TV/Cast playback | **Unverified — handed to Douglas** | The five Baardsen Remix candidates passed the caption prefilter only; the T19 audio check runs at prep time. Real YouTube embed/TV/Cast behaviour is unchanged from T18/T19. |

Handed to Douglas for card T20: W7 (Linux build, `-m live` testset rerun) and W8 (Whisper check of
the five From Nowhere candidates, real TV/Cast playback, unchanged). No defects remained open during
this card.


## Host screen consolidation — cards t_f45fa82a / t_0e97d45a (Control Center + Setup retired)

- **Date:** 2026-12-27
- **Spec:** `docs/host-screen-spec.md` (inventory C1–C31, S1–S35 and the target architecture)
- **Scope of this section:** the host-screen consolidation (t_f45fa82a). The header version widget and automatic update check are card t_0e97d45a; manual QA, screenshots and the draft PR are card t_bf3095da.

### What changed

- `singsong/support.py` (new): `ShellContext`, `platform_label`, `os_name`, `open_folder`, `AutostartManager` (Windows `HKCU\…\Run` value `SingSong`; Linux `~/.config/autostart/SingSong.desktop`), `diagnostics_text`.
- `singsong/app.py`: `/api/health`, `/api/room` (+`server_version`) and `/api/setup` expose `setup_needed`; new local-only endpoints `GET /api/app`, `POST /api/support/open-folder`, `POST /api/support/clear-cache`, `POST /api/support/autostart`, `GET /api/support/diagnostics`, `POST /api/app/quit`; `GET /start` removed. SSE streams close when a quit is requested and `timeout_graceful_shutdown=3.0` is the backstop, so the sidecar exits cleanly even with the host page's EventSource open.
- `singsong/setup.py`: `setup_needed(config)` = `not setup_complete or missing_setup_steps(config)`.
- `singsong/__main__.py`: `--app-exe/--chrome-path/--chrome-profile/--chrome-note`, `uvicorn.Server` on `app.state.uvicorn_server`. `singsong/launch.py`: `/host` is always the target.
- `singsong/web/static/js/host-popup.js` (new): one `#host-popup` modal with Setup | Microphones | App tabs, one shared `MicMixer` for test + live, live propagation to the host (setup_needed, mics, Cast App ID, guest URL/QR, lobby re-render). `host.js`: Setup button `#setup-open` with `.attention` highlight, mic pill as a button, setup-needed gate variant, `#version-widget` slot, 5 s `/api/health` poll, quit overlay. `app.css`: popup/tabs/attention/version-widget/app-tab styles; drawer and old setup-page rules removed.
- Tauri shell: tray-only (`Open SingSong` / `Quit SingSong`), launcher thread waits for `/api/health` (60 s) then opens `/host`, exit monitor (clean exit → quit, unexpected → fallback window), fallback page (`desktop/index.html`, `src/main.js`, `src/styles.css`) with Retry/Quit, sidecar context args, `retry_host`/`quit_app` IPC. Removed: updater/process/autostart plugins, `desktop_status`, `open_setup`, data/logs/clear-cache/diagnostics/stop-server/start-server commands, the control-center UI, `desktop/src/update-logic.js`.
- Deleted: `singsong/web/start.html`, `static/js/setup.js`, `static/js/mic-panel.js`, `desktop/src/update-logic.js`, `tests/web/update-logic.test.mjs`.

### Acceptance rows

| # | Check | Result | Evidence |
|---:|---|---|---|
| H1 | Offline suites | **Verified** | `uv run pytest -q` → `436 passed, 50 deselected`; `node --test tests/web/*.test.mjs` → `tests 55, pass 55, fail 0`; `cargo test --release --lib` (`desktop/src-tauri`) → `20 passed`; `cd desktop && npm run build` → Vite build OK; `cargo check --release` clean. |
| H2 | New backend endpoints | **Verified** | `tests/test_app.py` (`setup_needed` on health/room/setup; `/api/app`; open-folder; clear-cache leaving `vocal_cache`/`models`; autostart; diagnostics lines; quit no-op + `should_exit`; remote 403; `/start` 404), `tests/test_setup.py::test_setup_needed_*`, `tests/test_support.py` (AutostartManager Linux/Windows/unsupported, entries, diagnostics text), `tests/test_launch.py` (`/host` always). |
| H3 | Host screen only screen + popup | **Partial — browser smoke on this host** | Real server (`python -m singsong`, port 8877, scratch data dir) + Chrome via the browser harness at 764×429: first launch shows the setup gate variant (`Set up SingSong` / `Open setup`) and the header Setup button carries `.attention` + `data-setup-needed="true"`; the gate button opens `#host-popup` on the Setup tab; tabs switch; `Esc`/Close close the popup and restore `aria-expanded="false"`; no JS errors. |
| H4 | Setup highlight lifecycle | **Verified (browser smoke)** | Completing YouTube/microphones/network + **Finish setup** cleared `.attention` from the PATCH/POST response without reload and switched the gate to `Start the party`; changing the guest address reset `network_confirmed` and the highlight returned; an out-of-band PATCH was picked up by the 5 s `/api/health` poll (highlight cleared within 5 s). |
| H5 | Migrated controls | **Verified (browser smoke + unit tests)** | YouTube confirm, mic jump/tab, guest address save (join hint + popup URL + lobby URL updated), Cast App ID save showed `#cast-open` live and clearing hid it, Finish setup, diagnostics text, clear audio cache, mic permission error visible, permission → enumerate → **Test selected mics** → **Save microphones** made the test selection live (`Microphones active (2).`, pill `Mics 1 + 2 live`), gate **Enable sound & microphones** started the session, mic pill opens the Microphones tab, the Quit overlay shows "SingSong has quit — you can close this window." and the sidecar exits cleanly (exit code 0, ~1 s, no traceback in the server log). |
| H6 | Setup needed condition | **Verified** | `setup_needed` is false only with `setup_complete` + youtube + ≥1 mic + network confirmed; mic ids `[]` or a host change → true (`tests/test_setup.py`, `tests/test_app.py`). |
| H7 | Control Center / Setup windows retired | **Verified (code + cargo check)** | `desktop_status`, `open_setup`, the `open_host` IPC, data/logs/cache/diagnostics commands, the updater/process/autostart plugins and the three old tray items are gone; `tauri.conf.json` has `windows: []` and no updater plugin; tray is Open SingSong / Quit SingSong. A grep for `/start`, `open_setup`, `desktop_status`, `start.html`, `setup.js`, `mic-panel.js`, `update-logic` leaves only historical notes and the kept `quit_app` IPC. |
| H8 | Tauri runtime (tray + launcher + fallback window + `retry_host`) | **Unverified — handed to t_bf3095da** | Needs the built sidecar and a native run of the tray shell; `cargo test --release --lib` and `cargo check --release` pass, `npm run build` builds the fallback page. |
| H9 | Version widget + automatic update check | **Implemented in t_0e97d45a** | `#version-widget` slot and `.version-wrap`/`.version-widget`/`.attention` styles landed here; the update-widget module, update card and GitHub Releases check are covered in the section below. |
| H10 | Screenshots + draft PR | **Deferred to t_bf3095da** | Card t_bf3095da captures the five screenshots and opens the draft PR. |

### Notes for the verifier

- The header Setup button sits behind the session gate overlay while the gate is up (existing modal behavior); the gate's own `Open setup` button is the entry point at that point, and the header button is reachable once the gate is dismissed.
- Server smoke runs used port 8877 because 8765 was occupied on this host; the packaged shell always uses 8765.
- Mic flows in the smoke run used a stubbed `navigator.mediaDevices` (oscillator stream) since no USB microphones are attached to the build host; real hardware remains Douglas's check.


## Header version widget + automatic update check — card t_0e97d45a

- **Date:** 2026-12-27
- **Spec:** `docs/host-screen-spec.md` §4.1, §4.3, §5.2
- **Base:** built on top of `wt/t_f45fa82a` (`27c88c4`, host-screen consolidation) because the header slot and `.version-wrap` styles live there.

### What changed

- `singsong/web/static/js/update-widget.js` (new): `compareVersions`, `parseRelease`, `updateView`, `checkLatestRelease`, `mountVersionWidget`. Fetches `https://api.github.com/repos/DouglasHalse/singsong/releases/latest` (Accept header only, no token) with an 8 s `AbortController` timeout; first check 3 s after mount, then every 6 h, plus on `online` when the last check failed or is older than 6 h; `Check now` in the card. Every failure (offline, non-200, rate limit, invalid JSON, timeout) resolves `{status: "error", release: null}` with no dialog, toast or console output.
- `singsong/web/static/js/host.js`: mounts the widget once after `/api/room` loads (`current: roomInfo.server_version`) instead of writing `v<server_version>` as static text.
- `singsong/web/static/app.css`: `#update-card` popover (`.update-card`, `.update-title`, `.update-notes`, `.update-actions`) inside `.version-wrap`; `.host-top` gets `position: relative; z-index: 20` so the card paints above the stage's positioned lyrics but below the session gate (35) and popup (40).
- `tests/web/update-widget.test.mjs` (new): 20 tests over `compareVersions`, `parseRelease`, `updateView` and `checkLatestRelease` (fake fetch: 200, 403, 404, 500, network throw, sync throw, invalid JSON, draft, timeout, silent logging).

### Acceptance rows

| # | Check | Result | Evidence |
|---:|---|---|---|
| V1 | Offline suites + builds | **Verified** | `node --test tests/web/*.test.mjs` → `tests 75, pass 75, fail 0`; `uv run pytest -q` → `436 passed, 50 deselected`; desktop/Rust untouched by this card (consolidation rows H1/H7 cover those builds). |
| V2 | Version shown in the header from the existing version source | **Verified** | Real sidecar (`uv run python -m singsong --data-dir <scratch> --port 8877`) + `/host` in Chrome at 1920×1080: pill text `v0.2.0` from `GET /api/room` `server_version`; `?v=` URL fallback for an unknown `server_version`. |
| V3 | Automatic check on launch, non-blocking | **Verified (browser)** | Navigation `domContentLoadedEventEnd` 16 ms / load 22 ms; the GitHub request starts at 3203 ms (`performance` resource entry, status 200, 39 ms). First check fires 3 s after mount; 6 h `setInterval` and the `online` listener are wired in `mountVersionWidget` (`online` verified live: failed check → dispatch `online` → second fetch → highlight). |
| V4 | Up-to-date and failed states do not highlight | **Verified (browser + tests)** | Live check against the real API → `SingSong v0.2.0 is up to date.`, pill has no `.attention`, `data-update-available="false"`. Stubbed offline fetch → `Couldn't check for updates.`, no highlight, zero `error`/`unhandledrejection` events and zero `console.error` calls (`window.__errs`, `window.__consoleErrors` collected on the page). |
| V5 | Highlight only when newer; card exposes notes and action | **Verified (browser)** | Stubbed `releases/latest` (`v0.9.0`): pill gets `.attention` (computed color `rgb(214, 195, 139)`, warn tint), `data-update-available="true"`, `title="Update v0.9.0 available"`; card shows `Update available: v0.9.0`, `Checked HH:MM`, notes as plain text (`<b>not html</b>` rendered literally), `Download v0.9.0` → `window.open(release_url, "_blank", "noopener")`; `Checking for updates…` with `#update-check` disabled while the request is in flight. |
| V6 | Card open/close behavior | **Verified (browser)** | Click toggles (`aria-expanded` true/false); Escape closes and returns focus to the pill; outside click closes; click inside the card keeps it open; card `elementFromPoint` test with an overlapping positioned stage element hits `#update-title` (card is on top). |
| V7 | Announced update survives a failed re-check | **Verified (browser + tests)** | First check returns `v0.9.0`, manual `Check now` rejects → level stays `available`, pill keeps `.attention`, `Download v0.9.0` stays; `updateView` unit tests also cover `error` after `up_to_date` → `unknown` without highlight. |

### Notes for the verifier

- Screenshots for the PR (t_bf3095da): the header pill normal state, the highlighted pill + open update card with notes and the Download button, and the offline card.
- To simulate an update for QA, stub `window.fetch` for `api.github.com` (or override `roomInfo.server_version`) before the page script runs; no app code change is needed.
- `checkLatestRelease` accepts `current` for signature parity with `updateView`; the comparison happens in `updateView`/`mountVersionWidget`.

## Host screen QA, screenshots and draft PR — card t_bf3095da

- **Date:** 2026-12-27
- **Spec:** `docs/host-screen-spec.md` §9
- **Draft PR:** https://github.com/DouglasHalse/singsong/pull/15 (branch `wt/t_bf3095da`, base `main`)
- **Branch:** `main` (`4a06584`, v0.2.1) → `1e68b54` spec (from PR #14) → `27b2e17` consolidation → `c12b105` version widget → QA commit. The consolidation and version-widget cards were cut from `cd22104` (v0.2.0); the rebase onto `main` also picks up `73c4a69` (vocal remover install) and `4a06584` (v0.2.1).

### Integration with main

`main` gained `73c4a69` (install the vocal remover from Setup) after the consolidation branches were cut, so the replay conflicted and was resolved as:

- `singsong/web/start.html` and `singsong/web/static/js/setup.js` (modified on `main`, deleted by the consolidation): stay deleted; the vocal-remover install UI moved into the popup's Setup tab — `#step-backing` install panel plus `removerInstallView`, `renderInstallPanel`, `pollRemoverInstall`, `refreshRemoverState`, `startRemoverInstall` in `host-popup.js` (`.remover-install` styles kept in `app.css`).
- `singsong/app.py`, `tests/test_app.py`: keep both `remover_installer` and `shell`/`autostart`/`folder_opener` parameters (and both `make_app` kwargs).
- `desktop/src-tauri/Cargo.toml`: `version = "0.2.1"` (main) with description `SingSong desktop shell` (consolidation).
- `docs/neural-karaoke.md`: "The Setup page polls" → "The Setup tab of the host popup polls"; the install button is described as living in the Setup tab of the host popup.

### What changed (this card)

- `singsong/web/static/js/host-popup.js`: backing-track install panel ported from the deleted `setup.js`, pure `removerInstallView()` view model, 1.2 s `/api/setup` polling while installing, auto-switch to `vocal_remover` when the install completes.
- `tests/web/host-popup.test.mjs`: 5 new `removerInstallView` tests (visibility, idle button, installing progress, retry after error, percent clamping).
- `README.md`: test counts (453 pytest, 80 node).
- `docs/host-screen-spec.md`: carried in this branch (same content as PR #14) so the branch is self-contained.
- Screenshots are hosted off-repo in gist `59a96df207ffa132b3bed39c86e79fac` and embedded in the draft PR; nothing image-related is committed.

### Acceptance rows

| # | Check | Result | Evidence |
|---:|---|---|---|
| Q1 | Offline suites + builds | **Verified** | `uv run pytest -q` → `453 passed, 50 deselected` (436 consolidation + main's vocal-remover install tests); `node --test tests/web/*.test.mjs` → `tests 80, pass 80, fail 0` (75 + 5 new `removerInstallView`); `cargo test --release --lib` → `20 passed`; `cargo check --release` clean; `cd desktop && npm ci && npm run build` → Vite build OK; `uv run python scripts/check-version.py 0.2.1` → `Version files match 0.2.1`. |
| Q2 | Host screen is the only main screen on launch; old windows gone | **Verified (browser + static)** | Real sidecar (`uv run python -m singsong --data-dir <scratch> --port 8877`) + headless Chromium via CDP at 1920×1080: `/host` boots as the only page (`document.title` "SingSong — host"), no other window/target, empty config → setup gate variant (**Set up SingSong** / **Open setup**), `Setup` has `.attention` + `data-setup-needed="true"` + `title="Setup needed"`, no `/start` link in the host DOM, `GET /start` → 404; `start.html`, `setup.js`, `mic-panel.js`, `update-logic.js` absent from the tree; `tauri.conf.json` `windows: []` and tray-only shell (H7 static checks, `cargo test` 20 passed). |
| Q3 | Setup & settings popup and every migrated control | **Verified (browser smoke)** | Popup opens on Setup from the gate and from `#setup-open`; tabs Setup \| Microphones \| App switch; Escape/Close restore `aria-expanded="false"`; YouTube **I'm signed in** → Done; Microphones: **Enable microphone access** enumerates inputs (fake-device Chrome + QA stub for a second mic), **Test selected mics** → "Testing — speak into each mic and watch its meter." with 2 meter rows, **Save microphones** → "Microphones saved." + `Microphones active (2).` + header pill `Mics 1 + 2 live`; **Restart microphones** label when live; Phones and network: join block (room/URL/QR), **Use this address** with a candidate IP → "Guest address updated…" + QR/URL/join hint live, **I've checked from a phone**; Backing track: **Install vocal remover** panel visible when installable and missing, stubbed install `Downloading uv · 4%` → `Installing packages · 42%` on the 1.2 s poll, then radio enabled + `backing_mode: vocal_remover` + "Vocal remover is on…" (no 4 GB download started); Cast display: **Save Cast App ID** → "Cast App ID saved…", header `Cast display` appears without reload, chip "Configured"; **Finish setup** → "Setup complete."; App tab: `Running · v0.2.1`, app `v0.2.1`, platform `Windows`, data/logs paths, Chrome rows, **Clear audio cache** + **Clear prep cache** (confirm accepted) without error, **Show diagnostics** renders the text block (`SingSong 0.2.1` … `Setup needed: False`), autostart checkbox disabled + hint in a source run, **Quit SingSong** path verified separately (`POST /api/app/quit` → `{"quitting":true}`, sidecar exits); zero `error`/`unhandledrejection` events and zero `console.error` calls across the flow. |
| Q4 | Setup highlight lifecycle | **Verified (browser)** | Launch (empty config): `.attention`, `data-setup-needed="true"`, `title="Setup needed"`; still highlighted after YouTube confirm; cleared by `POST /api/setup/complete` (`.attention` gone, gate → **Start the party**); changing the guest address (`#host-select` candidate → **Use this address**) resets `network_confirmed` → highlight returns immediately (`data-setup-needed="true"`, title `Setup needed`); re-confirming clears it; restoring Auto keeps it clear; out-of-band `PATCH /api/setup {youtube_confirmed:false}` picked up by the 5 s `/api/health` poll in 4.51 s (highlight on) and cleared 5.01 s after the out-of-band restore. |
| Q5 | Version widget: up-to-date, update-available and offline states | **Verified (browser + live API)** | Normal: pill `v0.2.1` from `room.server_version`, `rgb(140, 148, 161)`, `data-update-available="false"`, `title="SingSong version"`; live check → `SingSong v0.2.1 is up to date.`, `Checked HH:MM`, no action button; **Check now** re-runs and stays up to date. Available (stubbed `releases/latest` `v0.9.0`): pill `.attention`, computed `rgb(214, 195, 139)`, `data-update-available="true"`, `title="Update v0.9.0 available"`; card `Update available: v0.9.0`, notes as plain text, `Download v0.9.0` → `window.open(release_url, "_blank", "noopener")`; a failing re-check keeps the announced update highlighted. Offline (stubbed rejecting fetch): no highlight, card `Couldn't check for updates.`, no action, **Check now** retries silently, zero console output. Restored: fresh live check against the real API → `SingSong v0.2.1 is up to date.`, no highlight. |
| Q6 | Automatic update check on launch, non-blocking | **Verified (browser, `performance` entries)** | DCL 35–36 ms, load 113–199 ms; the GitHub `releases/latest` request starts 3053–3062 ms after navigation (3 s after mount), status 200 in 34–43 ms; failing/offline checks are silent. |
| Q7 | Five screenshots (a)–(e) | **Verified** | Captured at 1920×1080 (d/e are 3840×136 2× header crops): (a) `host-screen-normal.png` lobby with gate dismissed and `Mics 1 + 2 live`; (b) `host-screen-setup-highlighted.png` Setup highlighted after the guest-address change; (c) `setup-popup.png` popup on the Setup tab; (d) `header-version-widget-normal.png`; (e) `header-version-widget-update-available.png` (stubbed v0.9.0). Extras: gate, Microphones tab, App tab, Backing track install, update card up to date / available / offline. Stored in gist `59a96df207ffa132b3bed39c86e79fac`; all 12 raw URLs return `image/png` with the expected sizes, and a headless Chromium load of PR #15 confirmed all 12 body images loaded with real pixel dimensions. |
| Q8 | Draft PR opened with screenshots in the description | **Verified** | https://github.com/DouglasHalse/singsong/pull/15 — `isDraft: true`, state OPEN, base `main`, head `wt/t_bf3095da`, `MERGEABLE`; description covers what was consolidated, the removed windows (Control Center, `/start` Setup window, Microphones drawer, in-app signed update install), both highlight rules, (a)–(e) embedded plus extras, verification and review notes. |
| Q9 | Native Tauri tray run (H8) | **Unverified — handed to Douglas** | No built sidecar exe (`scripts/build-sidecar.ps1`) and no interactive tray/Chrome launch in this headless run; Rust side covered by `cargo test --release --lib` (20 passed) and `cargo check --release`; `tauri.conf.json` has `windows: []`; the tray-only shell code is unchanged from `27b2e17`. |

### QA harness (worker scratch, not committed)

`qa1.py` (fresh-config setup flow, highlight lifecycle, screenshots a–d), `qa2.py` (update widget: available stub, offline stub, restored live check, screenshot e + cards), `qa3.py` (vocal-remover install panel with a fetch stub + popup tab screenshots), `qa4.py` (5 s `/api/health` poll with out-of-band PATCH), `qa_pr.py` (loads PR #15 and checks image pixels), all driving headless Chromium over CDP against the real sidecar on port 8877; microphone flows use Chrome's fake audio device plus a `enumerateDevices` stub for a second input. Chrome logs: DCL 35–36 ms throughout, zero page errors.

## Raw transcript vs LLM refine setting — card t_254fd7b8

- **Date:** 2026-12-27
- **Branch:** `wt/t_254fd7b8`, based on `main` (`1b7f85a`, after PR #15 merged).
- **Default:** `lyrics_source = "llm_refine"`. Today's behaviour is kept: when `SINGSONG_LLM_BASE_URL` / `SINGSONG_LLM_MODEL` are configured the transcript is refined; when they are not, the pipeline still keeps the raw Whisper transcript (same output as before, now with an inline warning in Setup instead of the old hardcoded status sentence).

### What changed

- `singsong/setup.py`: `LyricsSource = Literal["raw_whisper", "llm_refine"]`, `SetupConfig.lyrics_source` (persisted in `config.json` next to `backing_mode`).
- `singsong/app.py`: `SetupUpdate.lyrics_source` (validated by `SetupConfig`, 422 on unknown values); changing it requeues waiting songs and kicks prep like `backing_mode`; `PrepManager` reads it from the setup store.
- `singsong/prep.py`: passes `lyrics_source` to `NeuralBackingRemover.generate()`; `prep_cache_key()` includes it so raw and refined outcomes cache separately.
- `singsong/backing_remover.py`: non-instrumental runs pass `--lyrics-source <value>` to the CLI; `--instrumental-only` runs do not.
- `singsong/neural_karaoke.py`: `PipelineConfig.lyrics_source`, `--lyrics-source {raw_whisper,llm_refine}` CLI flag (`--no-llm` still forces `raw_whisper`); `raw_whisper` builds no predictor, so no LLM request is made and the raw transcript is kept.
- `singsong/web/static/js/host-popup.js` + `app.css`: **Generated lyrics** block (`#lyrics-source`, `lyricsSourceView()`, `lyricsSourceHtml()`) under Backing track, shown only while Vocal remover is selected; the block is hidden and emptied (radios removed from the DOM) when Instrumental search is selected; **LLM refine** (default) / **Raw Whisper transcript** radios PATCH `lyrics_source`; amber inline warning when `llm_refine` is selected and `vocal_remover.llm` is false. The retired hardcoded status sentence about an unconfigured LLM is gone from the tree.
- `docs/neural-karaoke.md`, `README.md`: setting, `--lyrics-source`, cache key, test counts (464 pytest, 83 node).

### Acceptance rows

| # | Check | Result | Evidence |
|---:|---|---|---|
| L1 | Offline suites | **Verified** | `uv run pytest -q` → `464 passed, 50 deselected` (453 before; 11 new); `node --test tests/web/*.test.mjs` → `tests 83, pass 83, fail 0` (80 before; 3 new). |
| L2 | Toggling vocal remover shows/hides the setting | **Verified (browser)** | Real server (`uv run python -m singsong --port 8766`, `SINGSONG_NEURAL_KARAOKE_DIR` = repo `neural_karaoke`) + `/host` in Chromium: Instrumental search → `#lyrics-source` hidden, 0 child nodes, 0 `input[name="lyrics-source"]` in the DOM; Vocal remover → block visible with `llm_refine` checked; back to Instrumental search → hidden and radios gone; Vocal remover again → radios back with the persisted selection (`raw_whisper`). |
| L3 | Raw vs refined actually changes generated lyrics | **Verified (unit + CLI)** | Pipeline tests with a fake predictor: `lyrics_source="raw_whisper"` → predictor never called, `prediction.applied=False`, lines `word0…`; `llm_refine` → predictor called once, lines `WORD0…` (changed). `backing_remover` tests: full run passes `--lyrics-source raw_whisper` / `llm_refine`, `--instrumental-only` never does. `neural_karaoke/run.py --help` shows the flag. `prep` tests: setting reaches `remover.generate()` and raw/refined cache entries differ; `PATCH /api/setup {lyrics_source}` requeues waiting songs. |
| L4 | Inline warning when llm_refine has no LLM | **Verified (browser)** | Server without LLM env (`vocal_remover.llm: false`): `llm_refine` selected → `#lyrics-source-warning` visible with "LLM refine is selected, but SINGSONG_LLM_BASE_URL and SINGSONG_LLM_MODEL are not set: generated lyrics stay as the raw Whisper transcript. Set both variables on this PC, or choose Raw Whisper transcript."; `raw_whisper` → warning hidden. Server with `SINGSONG_LLM_BASE_URL` / `SINGSONG_LLM_MODEL` set (`llm: true`): `llm_refine` → warning hidden. |
| L5 | Old hardcoded sentence removed | **Verified** | Full-tree case-insensitive grep for the retired status copy (the old "Vocal remover is on. …" LLM sentence) → 0 matches; it is not referenced in code, tests or docs. The status line now says "Vocal remover is on: queued songs are prepared from the song's own audio." |
| L6 | Default preserves current behaviour | **Verified** | `SetupConfig().lyrics_source == "llm_refine"` (`test_setup.py`); `config_from_args` with no flag and LLM env set → `llm_refine` + env endpoint, no flag and no env → `llm_refine` with no predictor (raw transcript kept); `--no-llm` → `raw_whisper`. |

## Test and verify the vocal-remover-gated lyrics setting — card t_ef63715e

- **Date:** 2026-12-27
- **Branch:** `wt/t_ef63715e`, based on `main` (`afebb88`) with the implementation commit `3f1df55` cherry-picked (one conflict in `docs/neural-karaoke.md`'s cache paragraph, resolved to keep `PREP_VERSION` 10 and `RoomStore.reset_in_progress` while adding the lyrics source to `prep_cache_key`).

### Tests added

- `tests/web/host-popup-dom.test.mjs` (new, 2 tests): a minimal fake DOM (element registry keyed by id, `<input>` elements parsed from `innerHTML`) drives a real `HostPopup` via `applyPayload()`. Instrumental search → `#lyrics-source` hidden, `firstChild === null`, no `input[name="lyrics-source"]`; Vocal remover → block visible with both radios, persisted selection checked, `#lyrics-source-warning` visible with `LLM_REFINE_WARNING` when `vocal_remover.llm` is false; toggled Instrumental → Vocal → Instrumental → Vocal; `raw_whisper` and `llm_refine` with `llm: true` both hide the warning. Second test: picking the Vocal remover backing radio PATCHes `{backing_mode: "vocal_remover"}` and shows the block; picking the `raw_whisper` radio PATCHes `{lyrics_source: "raw_whisper"}`, re-renders with it checked and hides the warning.
- `tests/test_neural_karaoke.py` (3 new): raw vs refine over an `httpx.MockTransport` — `raw_whisper` makes zero LLM requests and its lyrics equal the no-LLM baseline; `llm_refine` posts once to `/chat/completions` and returns the LLM's lines (`refined0…refined8`); default `lyrics_source == "llm_refine"`, refining when an LLM is configured and keeping the raw transcript otherwise; CLI `config_from_args` with `SINGSONG_LLM_*` unset → `llm_refine` with no endpoint/model.
- `tests/test_backing_remover.py` (1 new): `RemoverStatus.llm` is true only when both `SINGSONG_LLM_BASE_URL` and `SINGSONG_LLM_MODEL` are non-empty (6 env cases).
- `tests/test_app.py` (1 new): `/api/setup` reports `vocal_remover.llm` false/true from a real `NeuralBackingRemover` with the env pair unset/set (the data behind the inline warning), with `config.lyrics_source` at its default.
- `tests/test_setup.py` (1 new): a `config.json` written before the setting existed loads `lyrics_source == "llm_refine"`.
- `tests/test_prep.py` (1 new): `PrepManager` passes `lyrics_source="llm_refine"` to `remover.generate()` when no resolver is configured.
- `README.md`: test counts 480 pytest / 85 node.

### Acceptance rows

| # | Check | Result | Evidence |
|---:|---|---|---|
| T1 | (a) setting renders with vocal remover on, absent from the DOM when off, across toggles | **Verified** | `tests/web/host-popup-dom.test.mjs` — `node --test tests/web/host-popup-dom.test.mjs` → `tests 2, pass 2, fail 0`. |
| T2 | (b) raw mode returns the Whisper transcript unmodified, no LLM request | **Verified** | `test_pipeline_raw_whisper_vs_llm_refine_over_http`: mock-transport request list stays empty, `prediction.applied is False`, lines `word0…word8` equal the no-LLM baseline's `LyricsDoc`. |
| T3 | (c) refine mode invokes the LLM and returns the refined output | **Verified** | Same test: one POST to `http://127.0.0.1:8081/v1/chat/completions`, `prediction.applied is True`, `prediction.model == "Qwen4"`, lines `refined0…refined8` with `synced is True`. |
| T4 | (d) refine without `SINGSONG_LLM_BASE_URL` / `SINGSONG_LLM_MODEL` shows the inline warning, not a silent fallback | **Verified** | `#lyrics-source-warning` visible with `LLM_REFINE_WARNING` (names both env vars) when `vocal_remover.llm` is false and `llm_refine` is selected (DOM test); `/api/setup` reports `vocal_remover.llm: False` from a real remover with the env unset and `True` with both set (`test_app.py`); remover `status()` needs both vars (`test_backing_remover.py`); CLI with env unset keeps `lyrics_source="llm_refine"` and no endpoint (`test_cli_lyrics_source_defaults_without_llm_env`), so the pipeline keeps the raw transcript rather than calling anything. |
| T5 | (e) default preserves previous behavior | **Verified** | `PipelineConfig` default `llm_refine`: refines when an LLM is configured, keeps the raw transcript when not (`test_default_lyrics_source_matches_the_previous_behaviour`); legacy `config.json` loads as `llm_refine` (`test_setup.py`); `PrepManager` default passes `llm_refine` (`test_prep.py`); `SetupConfig().lyrics_source == "llm_refine"` (existing test). |
| T6 | New tests fail without the implementation | **Verified** | Detached worktree at pre-implementation `afebb88` with only the test files from `39baafa`: `node --test tests/web/host-popup-dom.test.mjs` → 2 failed; the new pytest tests → 6 failed, 1 passed. The pass is `test_status_llm_flag_requires_both_llm_env_vars`, which pins the pre-existing `RemoverStatus.llm` computation the warning depends on (not new behavior). |
| T7 | Full suites / lint / typecheck | **Verified** | `uv run pytest -q` → `480 passed, 50 deselected in 6.96s` (473 before; 7 new); `node --test tests/web/*.test.mjs` → `tests 85, pass 85, fail 0` (83 before; 2 new). No lint/typecheck config exists in the repo (CI runs `uv run pytest -q` and `node --test tests/web/*.test.mjs` only; no ruff/mypy/eslint/tsconfig). |

## LLM URL and model inputs under Generated lyrics — PR #16 update

- **Date:** 2026-12-27
- **Branch:** `wt/t_f00c05cb` (PR #16), based on `main` (`158681a`).
- **What changed:** with **LLM refine** selected under Setup → Backing track → Generated lyrics, the block now shows **LLM URL** and **Model name** input boxes and a **Save LLM settings** button (Enter in either field saves too). Saving PATCHes `llm_base_url` / `llm_model` to `/api/setup` (persisted in `config.json`), requeues waiting songs, kicks prep, and removes the amber warning once both values are set; **Raw Whisper transcript** hides the inputs. The remover passes the saved pair to the neural karaoke CLI as `--llm-base-url` / `--llm-model` on full-pipeline `llm_refine` runs (`SINGSONG_LLM_BASE_URL` / `SINGSONG_LLM_MODEL` stay as dev fallbacks; saved Setup values win). `prep_cache_key()` includes the URL/model signature for `llm_refine` outcomes.

### Code changes

- `singsong/setup.py`: `SetupConfig.llm_base_url` / `llm_model` default `None`; `SetupStore.update()` trims them and stores empty input as `None`, next to `lyrics_source` in `config.json`.
- `singsong/app.py`: `SetupUpdate` accepts `llm_base_url` / `llm_model` (explicit `null` clears); changing either requeues waiting songs and kicks prep like `backing_mode` / `lyrics_source`; the default remover is created with config callables so `vocal_remover.llm` in `/api/setup` follows the saved values.
- `singsong/backing_remover.py`: `_llm_settings()` resolves saved Setup values over `SINGSONG_LLM_BASE_URL` / `SINGSONG_LLM_MODEL`; `llm_signature()` returns the configured pair for cache keys; `command()` adds `--llm-base-url` / `--llm-model` only on full-pipeline `llm_refine` runs when both are present; `status().llm` reflects the resolved pair.
- `singsong/prep.py`: `prep_cache_key(..., llm_signature="")`; `PrepManager._cache_key()` passes the remover's signature for `llm_refine` only.
- `singsong/web/static/js/host-popup.js` + `app.css`: `#lyrics-source-llm-fields` with `#llm-base-url`, `#llm-model`, `#lyrics-source-save`, `#lyrics-source-status`; `lyricsSourceView()` adds `showLlmFields`, `llmUrl`, `llmModel`; fields render only while `llm_refine` is selected (whole block still hidden/emptied for Instrumental search); warning copy now asks for the fields above instead of naming `SINGSONG_LLM_*` variables; the redundant intro paragraph was removed so the Backing track step fits the popup viewport at 1920×1080.
- `README.md`, `docs/neural-karaoke.md`: updated setting description, CLI flags, cache key and test counts.

### Tests added / changed

- `tests/test_setup.py` (+1): LLM URL/model persist trimmed, reload, and clear to `None`.
- `tests/test_backing_remover.py` (+3): saved config wins over env and reaches the CLI command; env fallback still works and incomplete pairs are skipped; `raw_whisper` and `--instrumental-only` runs never pass LLM flags.
- `tests/test_app.py` (+2): `/api/setup` `vocal_remover.llm` follows PATCHed LLM settings through the default-remover wiring; PATCHing LLM settings requeues waiting songs, leaves the now-playing song alone, is a no-op on identical saves, and clears with `null`.
- `tests/test_prep.py` (+1 plus `FakeRemover.llm_signature`): `llm_refine` outcomes cache separately per URL/model signature; `raw_whisper` ignores it.
- `tests/web/host-popup.test.mjs`: `lyricsSourceView` field/warning assertions and `lyricsSourceHtml` input/Save-button assertions.
- `tests/web/host-popup-dom.test.mjs` (+1): fields shown for `llm_refine`, hidden for `raw_whisper` and Instrumental search, input values from saved config; clicking **Save LLM settings** and pressing Enter PATCH the trimmed `llm_base_url` / `llm_model` and show "LLM settings saved.".

### Acceptance rows

| # | Check | Result | Evidence |
|---:|---|---|---|
| U1 | Input boxes appear only with LLM refine selected (and Vocal remover on) | **Verified (browser)** | Real sidecar (`uv run python -m singsong --port 8881`, worktree build) + `/host` in headless Chromium 1920×1080: Instrumental search → `#lyrics-source` hidden, 0 children; Vocal remover + LLM refine → `#lyrics-source-llm-fields` visible with empty LLM URL / Model name inputs; Raw Whisper transcript → fields hidden, warning hidden; back to LLM refine → fields visible again. |
| U2 | Saving URL and model persists, requeues and clears the warning | **Verified (browser + tests)** | Typed `http://127.0.0.1:8081/v1` and `Qwen4` into the two inputs and clicked **Save LLM settings**: `PATCH /api/setup` returned `config.llm_base_url = http://127.0.0.1:8081/v1`, `config.llm_model = Qwen4`, `vocal_remover.llm: true`, `#lyrics-source-warning` hidden, button status "LLM settings saved."; `config.json` on disk held both values. Reload → same inputs restored, still no warning. `test_app.py`: PATCH requeues waiting songs and kicks prep, leaves the now-playing song untouched, identical save does not kick again, `null` clears. |
| U3 | Missing pair still warns | **Verified (browser + tests)** | Empty inputs with env unset: amber `#lyrics-source-warning` visible with "LLM refine is selected, but the LLM URL and model name are not set: generated lyrics stay as the raw Whisper transcript. Enter both above, or choose Raw Whisper transcript."; hidden once saved. Remover `status().llm` needs both values (`test_backing_remover.py`: env fallback and incomplete pairs). |
| U4 | Saved LLM reaches the CLI for full-pipeline refine runs | **Verified (unit)** | `test_backing_remover.py`: saved values win over env and produce `--llm-base-url http://app/v1 --llm-model app-model`; env fallback still passed; incomplete pair adds neither flag; `raw_whisper` and `--instrumental-only` runs add neither. `test_prep.py`: LLM signature changes cache keys for `llm_refine`, not for `raw_whisper`. |
| U5 | Offline suites | **Verified** | `uv run pytest -q` → `487 passed, 50 deselected` (480 before; 7 new); `node --test tests/web/*.test.mjs` → `tests 86, pass 86, fail 0` (85 before; 1 new). Browser run: 0 page errors, 0 console errors. |

## Test connection button for the LLM settings — PR #16 update

- **Date:** 2026-12-27
- **Branch:** `wt/t_f00c05cb` (PR #16), based on `main` (`158681a`).
- **What changed:** the **LLM URL** / **Model name** row under Generated lyrics now has a **Test connection** button beside **Save LLM settings**. It POSTs the values currently typed in the two fields to `POST /api/llm/test`, which sends one minimal OpenAI-compatible chat completion (`POST {LLM URL}/chat/completions`, `model` = the typed/saved/env model, `max_tokens: 16`, 30 s timeout) and answers `{ok, message, latency_ms}`. The UI shows “Testing connection…” with the button disabled and “Testing…” on it while the probe runs, then a green “Connection ready — <model> responded in N s.” or the HTTP/connection error inline, and restores the button. The probe does not save the fields; it uses the typed values first, falls back to the saved `config.json` pair and then `SINGSONG_LLM_BASE_URL` / `SINGSONG_LLM_MODEL`, and forwards `SINGSONG_LLM_API_KEY` and `SINGSONG_LLM_DISABLE_THINKING` when set.

### Code changes

- `singsong/llm.py` (new): `LlmConnectionResult` (`ok`, `message`, `latency_ms`, `as_dict()`) and `check_llm_connection(base_url, model, *, api_key=None, disable_thinking=False, timeout_sec=30.0, transport=None)`. Rejects an incomplete pair or non-http(s) URL without a request; maps timeouts, connect/HTTP errors (404 hints the `/v1` API prefix, 401/403 hints `SINGSONG_LLM_API_KEY`), non-chat 200 bodies, and success with latency.
- `singsong/app.py`: `LlmTestRequest`; host-local `POST /api/llm/test` (typed → saved → env resolution, env API key / thinking flag) returning `LlmConnectionResult.as_dict()`.
- `singsong/web/static/js/host-popup.js` + `app.css`: **Test connection** button (`#lyrics-source-test`) inside `#lyrics-source`, delegated click handler, `testLlmConnection()` posting `/api/llm/test` with the trimmed field values, in-flight disabled state, status styling (`.ok` green / `.error` red, `.muted` for saved/in-flight), plus save-failure error styling.
- `tests/test_llm.py` (new, 16 tests): request shape/URL/model/messages, API key + `chat_template_kwargs`, 404/401/500 hints, non-chat 200 body, connect error, timeout, missing pair and non-http URLs (no request).
- `tests/test_app.py` (+3): endpoint resolution precedence typed → saved → env plus API key / thinking flag forwarding; missing-pair result; real probe against a local `HTTPServer` stub checking path `/v1/chat/completions` and body; remote 403 added to the local-only test.
- `tests/web/host-popup.test.mjs`: `lyricsSourceHtml` includes the Test connection button.
- `tests/web/host-popup-dom.test.mjs` (+2): clicking Test connection POSTs typed values, shows in-flight state, then the ready message with `small ok`; a failed probe shows the HTTP error with `small error` and restores the button.
- `README.md`, `docs/neural-karaoke.md`: Test connection button / `/api/llm/test` description, test counts.

### Acceptance rows

| # | Check | Result | Evidence |
|---:|---|---|---|
| C1 | Test connection button next to the URL/model fields | **Verified (browser)** | Real sidecar (`uv run python -m singsong --port 8881`, worktree build) + `/host` at 1920×1080: with Vocal remover + LLM refine the fields row shows **Test connection** beside **Save LLM settings**; hidden with Raw Whisper transcript and Instrumental search with the rest of the block. `lyricsSourceHtml` unit test asserts the button. |
| C2 | Successful probe reports ready | **Verified (browser + real HTTP)** | Local OpenAI-compatible stub HTTP server (random port) entered as `LLM URL` with model `Qwen4`: clicking **Test connection** showed green “Connection ready — Qwen4 responded in 0.0 s.”; the stub received `POST /v1/chat/completions` with `{"model":"Qwen4","temperature":0,"max_tokens":16,...}`; button disabled/text “Testing…” only while in flight. `test_app.py` runs the real `check_llm_connection` against a local `HTTPServer` stub; `tests/test_llm.py` covers the request shape. (Stub server, not a real model inference.) |
| C3 | Failure paths are reported inline and the button recovers | **Verified (browser + tests)** | Browser: unreachable `http://127.0.0.1:1/v1` → red “Could not reach the LLM at http://127.0.0.1:1/v1: … actively refused it”, button restored to “Test connection”. `tests/test_llm.py`: HTTP 404/401/500 with hints, non-chat 200 body, connect error, timeout (`No response within 5 s`), missing pair and non-http(s) URL without sending a request. `host-popup-dom.test.mjs`: failed probe shows `small error`, restores the button. |
| C4 | Typed values win; saved and env fallbacks work; env API key/thinking flag forwarded | **Verified** | `test_llm_test_endpoint_uses_typed_values_over_saved_and_env`: typed body beats saved config; empty body uses saved `llm_base_url`/`llm_model`; after clearing config it falls back to `SINGSONG_LLM_*` env; `api_key` and `disable_thinking=True` reach the probe. |
| C5 | Endpoint is host-local | **Verified** | `test_setup_and_host_endpoints_are_local_only`: `POST /api/llm/test` from 192.168.1.20 → 403. |
| C6 | Offline suites | **Verified** | `uv run pytest -q` → `506 passed, 50 deselected` (487 before; 19 new); `node --test tests/web/*.test.mjs` → `tests 88, pass 88, fail 0` (86 before; 2 new). Browser run: 0 page errors, 0 console errors. |

## Generated lyrics benchmark (Jam-ALT) + Qwen4 results — PR #19

- **Date:** 2026-12-27
- **Branch:** `feat/lyrics-benchmark`, rebased onto `main` (`6ce58e9`, 0.3.7).
- **Dataset:** Jam-ALT (`jamendolyrics/jam-alt`, revision v1.4.0), 79 songs — 20 English, 20 German, 20 Spanish, 19 French; 12 genres; 22,157 selected Whisper words; per-song CC licence metadata, audio not committed. Fixture `tests/fixtures/lyrics_benchmark/jam_alt_raw_whisper.json` stores verified `reference_text`, selected word stream `[text, start, end]`, heuristic `raw_lines`, detected language and per-song timings; provenance/citation/licences and rebuild commands in `tests/fixtures/lyrics_benchmark/README.md`.
- **Raw transcripts:** SingSong's own CUDA pipeline stages via `scripts/lyrics_raw_transcripts.py` (neural_karaoke env): ffmpeg decode → Mel-Band RoFormer (`vocals_mel_band_roformer.ckpt`) → faster-whisper `large-v3-turbo` `int8_float16` word timestamps → `select_words` silence gate → `group_words_into_lines`; 79/79 songs in 1103.5 s (~18 s/song; separation mean 10.09 s, whisper mean 1.76 s; model download excluded from per-song totals). Whisper auto-detected the Jam-ALT language on 71/79 songs (8 en/de/es/fr/swaps incl. 1 pt).
- **Harness:** `scripts/lyrics_benchmark.py` (`uv sync --group benchmark`, `alt-eval>=1.2` MIT dependency group) sends the stored word stream through `OpenAICompatiblePredictor` (300-word chunks, JSON-schema prompt, strict coverage, max-token cap) and scores raw vs refined with the official Jam-ALT `alt-eval` metrics. `tests/test_lyrics_benchmark.py` validates the fixture schema/diversity; `tests/test_neural_karaoke.py` pins the new `max_tokens` cap.
- **Predictor fix found while benchmarking:** Qwen4 fell into repetition loops on some songs (e.g. 30,562 generated tokens on `Songwriterz - Back In Time` without a cap, hitting the 180 s timeout). `OpenAICompatiblePredictor._payload` now sets `max_tokens = max(256, 8 × words + 128)`, and `_predict_chunk` rejects `finish_reason == "length"` with a clear error so the pipeline falls back to the raw transcript quickly; a capped song takes ~15–25 s instead of 180 s.
- **Model under test:** local llama.cpp router `http://127.0.0.1:8081/v1`, `Qwen4-35B-A3B-UD-IQ4_XS` (Qwen4 35B-A3B, UD-IQ4_XS, `--cpu-moe`, ctx 131072), `--disable-thinking`, temperature 0, 300-word chunks; RTX 3080 Ti 12 GB / Ryzen 7 9800X3D host. Full run 1499 s wall; mean 18.66 s/song (contended CPU stretch included).
- **Results (results JSON: `docs/lyrics-benchmark-qwen4.json`):** overall WER 27.26% → 25.01% (relative -8.25%; 35/79 songs improved, 16 worse, 28 unchanged); case-aware WER 32.00% → 30.19%; line-break F1 0.473 → 0.742; punctuation F1 0.353 → 0.313 (Jam-ALT no-trailing-period style; optional `normalize_lyrics()` on refined gives 0.410); parentheses/section-break F1 undefined for both sides. 64/79 songs refined; 15 raw fallbacks (13 `max_tokens` cap, 2 coverage validation). Applied-only subset: WER 22.83% → 20.12% (relative -11.86%), line-break F1 0.465 → 0.791; fallback subset raw WER 48.89%. By language: fr 39.0% → 30.5% (relative -21.65%), de 21.4% → 21.0% (+1.8%), es 19.4% → 19.3% (+0.47%), en 27.6% → 27.8% (-0.66% relative).
- **Docs:** README gains a "Generated lyrics quality (measured)" table and paragraph; new `docs/lyrics-benchmark.md` covers dataset/method/overall, per-language and per-genre tables, how it helps no-lyrics songs, limitations, and how to test another model; `docs/neural-karaoke.md` pipeline/limits updated.

### Acceptance rows

| # | Check | Result | Evidence |
|---:|---|---|---|
| B1 | Robust multi-genre/multi-language dataset with verified lyrics + raw Whisper output | **Verified** | `tests/fixtures/lyrics_benchmark/jam_alt_raw_whisper.json` (79 songs, 4 languages, 12 genres, 22,157 words) from Jam-ALT v1.4.0; `tests/test_lyrics_benchmark.py` passes; `scripts/lyrics_raw_transcripts.py` generated 79/79 in 1103.5 s and matches the CLI `raw_whisper` transcript line-for-line on the sampled song. |
| B2 | Qwen4 benchmark scored with official metrics | **Verified (real run)** | `scripts/lyrics_benchmark.py` against the local Qwen4 router: 79/79 songs scored, 64 refined, 15 raw fallback; results + per-song metrics in `docs/lyrics-benchmark-qwen4.json`; summary/tables in `docs/lyrics-benchmark.md` and README. |
| B3 | How much refine helps no-lyrics songs | **Verified** | Overall WER 27.3% → 25.0% (-8.25% rel), line-break F1 0.473 → 0.742; applied-only 64 songs WER 22.8% → 20.1% (-11.9% rel); French -21.7% rel; English flat (27.6% → 27.8%); fallbacks 15/79 (raw WER 48.9%) documented as limitation. |
| B4 | Future models can be benchmarked without audio/GPU separation | **Verified** | Fixture stores the word stream; `uv sync --group benchmark` + `scripts/lyrics_benchmark.py --base-url ... --model ... --out ...` ran end-to-end against Qwen4 and a stub; documented in `tests/fixtures/lyrics_benchmark/README.md` and `docs/lyrics-benchmark.md`. |
| B5 | Runaway-generation guard | **Verified** | `test_predictor_caps_max_tokens_and_reports_truncated_generation`; live: runaway `Songwriterz - Back In Time` previously timed out at 180 s / 30,562 tokens, now fails at the cap in 18.3 s with `LLM response hit the max_tokens limit before finishing` and falls back to raw; benchmark uses capping (13 capped songs). |
| B6 | Offline suites | **Verified** | `uv run pytest -q` → `567 passed, 50 deselected` (556 before this rebase; 0.3.5–0.3.7 added 11; this PR adds 2: fixture schema + max_tokens cap); `node --test tests/web/*.test.mjs` → `tests 109, pass 109, fail 0`; `compileall` ok. |

## Generated lyrics smaller-model sweep — follow-up to PR #19

- **Date:** 2026-12-27
- **Branch:** `feat/lyrics-benchmark-models`, based on `main` (`926cea0`, merged PR #19).
- **Probe:** 16-song stratified Jam-ALT subset (4 English / 4 German / 4 Spanish / 4 French; includes the 4 probe songs where Qwen4 fell back: `Songwriterz_-_Back_In_Time`, `Intro_[Pulsschlag]_-_Zeugen_der_Leere_(2)`, `Diosa_de_la_noche_-_Brunela_Crochenci`, `CHRISTMAS_AVEC_TOI_-_imfreshyourepretty`). Each candidate was compared with Qwen4-35B-A3B on the identical 16 songs; full 79-song run stayed the baseline from PR #19. Qwen4 probe: 12/16 refined, WER 28.70% → 26.51% (-7.64% relative), line F1 0.435 → 0.735, punc F1 0.379 → 0.354.
- **Hardware/engine:** RTX 3080 Ti 12 GB, Ryzen 7 9800X3D, llama.cpp b13598 direct `llama-server` per model with ctx 8192, q8_0 KV, `--jinja`, 300-word chunks, temp 0; Qwen4 baseline used the router with ctx 131072 and `--cpu-moe`. Qwen3-8B with `--disable-thinking`; all others default non-thinking/template.
- **Screened models (probe):** Qwen3-8B Q4_K_M (5.03 GB) 11/16 refined, WER 28.70% → 26.69% (-6.99% rel), line F1 0.435 → 0.603, punc 0.406, 9.8 s/song, 5 coverage fallbacks; Gemma-3-12B-it QAT Q4_0 (6.91 GB) 8/16, 28.70% → 28.62% (+0.29% rel), line F1 0.526, punc 0.354, 13.4 s/song, 7 coverage + 1 max_tokens; Qwen3-4B-Instruct-2507 Q4_K_M (2.50 GB) 7/16, 28.70% → 29.94% (-4.33% rel), line F1 0.449, punc 0.352, 7.1 s/song, 7 coverage + 2 max_tokens; Gemma-3-4B-it QAT Q4_0 (2.37 GB) 1/16, 28.70% → 32.32% (-12.62% rel), line F1 0.454, punc 0.370, 10.5 s/song, 12 max_tokens + 3 coverage; Qwen2.5-7B-Instruct Q4_K_M (4.68 GB) 0/16 (unchanged), 12 coverage + 4 max_tokens; Phi-4-mini-instruct Q4_K_M (2.49 GB) 0/16 (unchanged), 10 coverage + 6 max_tokens.
- **Not scorable:** EuroLLM-9B-Instruct-2512 Q4_K_M (5.58 GB) — llama.cpp b13598 HTTP 500 for `response_format: json_schema` ("Unexpected empty grammar stack after accepting piece: assistant"); without schema it emitted pretty-printed JSON and hit the 2,528-token cap at 27.9 s on the 307-word test song, with words 0–159 grouped as one line. Aya-Expanse-8B Q4_K_M (5.06 GB) — GGUF tokenizer warning (`special_eos_id 255001 is not in special_eog_ids`), HTTP 500 for json_schema ("does not match expected peg-native format"); no-schema response appended `<|END_OF_TURN_TOKEN|>` after the JSON fence and hit the cap on the test song.
- **Outcome:** no smaller model tested beats Qwen4-35B-A3B. Qwen3-8B is the strongest small candidate (WER within 0.2 pp of Qwen4 on the probe; best punctuation F1 0.406) but line F1 is 0.603 vs 0.735 and it falls back on 5/16 probe songs vs 4/16 for Qwen4. Failure mode is strict 300-word word-index coverage, not vocabulary; shorter `--word-batch` is untested.
- **Docs/artifacts:** `docs/lyrics-benchmark-models.json` (aggregate metrics, fallback reasons, probe song list, incompatible-model notes), new "Smaller-model comparison" section in `docs/lyrics-benchmark.md`, README summary sentence, `docs/neural-karaoke.md` pointer; no app/predictor/benchmark-script code changes.

### Acceptance rows

| # | Check | Result | Evidence |
|---:|---|---|---|
| S1 | Model overview table with size, metrics and fallback breakdown | **Verified** | `docs/lyrics-benchmark-models.json` + `docs/lyrics-benchmark.md#smaller-model-comparison` + PR description table; seven scorable models + two incompatibility notes. |
| S2 | Does any smaller/specific model beat Qwen4? | **Verified (no)** | Probe: Qwen4 WER 28.70→26.51%, line F1 0.435→0.735; best smaller Qwen3-8B WER 28.70→26.69%, line F1 0.603, 5 coverage fallbacks; Qwen3-4B/Gemma/Phi/Qwen2.5 worsened or did not apply. |
| S3 | Models that could not run are recorded honestly | **Verified** | EuroLLM-9B-Instruct-2512 and Aya-Expanse-8B HTTP 500 / tokenizer failure evidence from logs recorded in JSON/docs; no fabricated results. |
| S4 | Reproducibility | **Verified** | `scripts/lyrics_benchmark.py --word-batch 300 --only <probe list>` with llama.cpp b13598; GGUF sources and runtime settings listed in docs/validation notes; `docs/lyrics-benchmark-models.json` probe song list matches the fixture. |
| S5 | Offline suites unchanged | **Verified** | `uv run pytest -q` → `567 passed, 50 deselected`; `node --test tests/web/*.test.mjs` → `tests 109, pass 109, fail 0`; `compileall` ok (docs-only change). |


## Host backing toggle — Instrumental / Original switch (2026-12-28)

- **Date:** 2026-12-28
- **Branch:** `feat/backing-toggle`, based on `origin/main` `99ee8f4` (v0.4.3); `PREP_VERSION` stays 13.
- **Host:** Windows 11 development PC; main checkout venv (Python 3.12); scratch data dir on port 8805, headless Chromium over CDP with the disclosed YouTube IFrame API stand-in (no real YouTube embed, TV or microphones).
- **Shots:** 1440×900 host captures of the generated-backing toggle before/after switching (a 30 s silent MP3 stands in for the vocal-removed backing), plus 1280×720 / 1024×640 / 764×429 layout probes.

| # | Check | Result | Evidence |
|---:|---|---|---|
| B1 | API round trip and rejections | **Verified** | Scratch server: initial `playback=generated`, `tier=instrumental_generated`, `backing=null`; `POST /api/host/backing?room=TGGL&source=original` → `playback=original`, `tier=vocal_synced`, `instrumental_audio=null`, `backing={playback: generated, tier: instrumental_generated, instrumental_audio: /media/backing/origAAAAAAA.mp3}`; `source=instrumental` restores `playback=generated`, `tier=instrumental_generated`, `instrumental_audio=/media/backing/origAAAAAAA.mp3`, `note=null`; `source=karaoke` → 422. `tests/test_room.py` and `tests/test_app.py` cover the verified-instrumental snapshot (shift 4.2 s and alignment restored), idempotent switches, 409 on a song without an instrumental, 403 from a remote client, and load-time dropping of an unverified snapshot. |
| B2 | Host UI toggle, both directions | **Verified (browser)** | Real `/host` page at 1440×900: header and now card both render `Backing: [Instrumental] [Original]` (`aria-pressed` true on the active option) with badge `Neural instrumental · synced lyrics`; clicking **Original** in the header flips both toggles, both badges to `Original vocals · synced lyrics`, the room state to `playback=original` / `tier=vocal_synced`, and keeps the snapshot in `backing`; clicking **Instrumental** in the now card flips both back, restores `audio#local-audio` src `/media/backing/origAAAAAAA.mp3` and the generated tier. Zero page errors, no toast. |
| B3 | No-instrumental label and layouts | **Verified (browser)** | A seeded `instrumental_unverified` original item renders static `Backing: Original` in header and card with no `.backing-switch` and no `data-action`; 1280×720, 1024×640 and 764×429 keep `.now-card` and `.player-head` at `scrollWidth == clientWidth`, and the now-card row stays on one line at 1280×720. |
| B4 | Offline suites | **Verified** | `.venv/Scripts/python.exe -m pytest -q` (main checkout venv, worktree cwd) → 667 passed, 50 deselected; `node --test tests/web/*.test.mjs` → tests 201, pass 201, fail 0. |
| B5 | Real YouTube embed and TV legibility | **Unverified — handed to Douglas** | The browser run used the YouTube IFrame stand-in and a silent generated MP3; switching mid-song on a real embed/video and singing-distance legibility of the toggle are Douglas's to check. |

## Windows in-app update: stop the sidecar before the NSIS installer (2026-12-28)

- **Date:** 2026-12-28
- **Branch:** `fix/windows-in-app-update`, based on `origin/main` `b030003` (v0.4.3).
- **Report (user on Windows 11):** updating 0.4.2 to 0.4.3 through the host update card produced a chain of NSIS dialogs `Error opening file for writing: C:\Users\…\AppData\Local\SingSong\resources\singsong-server\_internal\MSVCP140.dll`, then a server log showing a new process `Started server process [16100]` -> `ERROR: [Errno 10048] error while attempting to bind on address ('0.0.0.0', 8765): [WinError 10048] only one usage of each socket address` -> shutdown, while the previous server kept answering `/api/update` and the new shell had already served `/host?v=0.4.3`.
- **Cause:** on Windows tauri-plugin-updater's `install` ShellExecutes the NSIS setup (`/P /UPDATE /R /ARGS …`) and calls `std::process::exit(0)`; the sidecar (`singsong-server.exe`) is a separate process and never stops, so its exe and `_internal\*.dll` stay mapped from the install directory and NSIS cannot overwrite them. The template's `CheckIfAppIsRunning` only Restart-Manager-registers `singsong-desktop.exe`, so it never sees the sidecar. The relaunched shell's `wait_for_health` accepted the OLD server's `/api/health` (it only checks `app == "singsong"`), opened `/host?v=0.4.3`, and its own sidecar died on the still-bound port.

| # | Check | Result | Evidence |
|---:|---|---|---|
| U1 | Shell stops the sidecar tree before the installer runs (Windows) | **Verified (code + tests)** | `spawn_update` splits `update.download(...)` / `update.install(bytes)`; on Windows `stop_child` runs in between (`install` ends the process, so nothing after it runs); `terminate_child` on Windows runs `taskkill /F /T /PID <pid>` so prep `ffmpeg.exe`/`ffprobe.exe` children die too; when `install` returns `Err`, `start_child` brings the current server back; Linux order unchanged. `cargo test --lib` -> 21 passed, incl. the new `stop_child_reports_whether_it_stopped_a_server`. |
| U2 | Installer stops a server left by an older shell | **Verified (real bundler run)** | `bundle.windows.nsis.installerHooks: "./windows/hooks.nsh"`; a worktree `npm run tauri -- build --debug` (signed with `~/.tauri/singsong.key`) generated `nsis/x64/installer.nsi` line 40 `!include "…\win-update-fix\desktop\src-tauri\windows\hooks.nsh"` and makensis compiled it into `target/debug/bundle/nsis/SingSong_0.4.3_x64-setup.exe`. The hook inserts `CheckIfAppIsRunning "$INSTDIR\resources\singsong-server\singsong-server.exe" "${PRODUCTNAME}"` (Restart Manager: silent under the updater's `/P`, prompt otherwise) in `NSIS_HOOK_PREINSTALL` and `NSIS_HOOK_PREUNINSTALL`. |
| U3 | Update card keeps polling through the installer run | **Verified (tests)** | `INSTALL_POLL_MAX_FAILURES` 30 -> 240 (700 ms polls, about 168 s): the server is deliberately down while the installer runs. `node --test tests/web/*.test.mjs` -> tests 201, pass 201, fail 0. |
| U4 | Offline suites | **Verified** | `.venv/Scripts/python.exe -m pytest -q` (main checkout venv, worktree cwd) -> 667 passed, 50 deselected; `node --test tests/web/*.test.mjs` -> tests 201, pass 201, fail 0; `cargo test --lib` -> 21 passed; `cargo check --lib` clean. |
| U5 | Real Windows in-app update with the fix | **Unverified — needs a release pair** | 0.4.3 -> 0.4.4 exercises the installer hook (the old shell still leaves its sidecar running); 0.4.4 -> 0.4.5 exercises the shell pre-stop. Needs v0.4.4 published and installed on a Windows PC, then v0.4.5 published and installed from the update card. |


## Backing toggle in the Now singing card only (2026-12-28)

- **Date:** 2026-12-28
- **Branch:** `feat/backing-toggle-card`, based on `origin/main` `8f1e553` (v0.4.4).
- **Change:** `playerHeadMarkup()` drops `backingMarkup(now)`, so the lyric header shows only the tier badge and track title; the **Backing:** **Instrumental / Original** toggle stays in the **Now singing** card.
- **Host:** Windows 11 development PC; main checkout venv; scratch data dir on port 8805, headless Chromium over CDP with the disclosed YouTube IFrame API stand-in; a 30 s silent MP3 stands in for the generated backing.

| # | Check | Result | Evidence |
|---:|---|---|---|
| H1 | Header shows only badge and track | **Verified (browser + tests)** | Real `/host` at 1440×900: `.player-head` innerHTML is `<span class="badge tier-generated">Neural instrumental · synced lyrics</span><span class="track">Creep · Radiohead</span>` with 0 `.backing` / `.backing-opt` / `[data-action]` elements in either backing state; `tests/web/host-view.test.mjs` asserts the header keeps no backing control and the card carries the toggle. |
| H2 | Card toggle still switches both ways | **Verified (browser)** | Clicking **Original** in the now card changed the room state to `playback=original` / `tier=vocal_synced`, both badges to `Original vocals · synced lyrics`, and `aria-pressed` to Original active while the header stayed badge + track; clicking **Instrumental** restored `playback=generated`, the generated tier and `audio#local-audio` src `/media/backing/origAAAAAAA.mp3`. Zero page errors, no toast. |
| H3 | Header no longer wraps at 1024×640 | **Verified (measured)** | `.player-head` is 28 px tall (one row: badge top 100, track top 102) at 1024×640, 1280×720 and 764×429 — 74 px at 1024×640 with the toggle before; the `.now-card` backing row stays one line (216×29 px) at all three sizes and `scrollWidth == clientWidth` for header and card. |
| H4 | No-instrumental state | **Verified (browser)** | Seeded `instrumental_unverified` original item: header shows `Original vocals · instrumental unverified` + track only; the card shows static `Backing: Original` with no switch and no `data-action`. |
| H5 | Offline suites | **Verified** | `.venv/Scripts/python.exe -m pytest -q` (main checkout venv, worktree cwd) → 667 passed, 50 deselected; `node --test tests/web/*.test.mjs` → tests 202, pass 202, fail 0. |
| H6 | Real YouTube embed and TV legibility | **Unverified — handed to Douglas** | Same standing gap as section B: the headless run uses the YouTube IFrame stand-in; real embed switching and TV-distance legibility are Douglas's. |


## Search closes once a song is queued — host window and phone page (2026-12-28)

- **Date:** 2026-12-28
- **Branch:** `feat/search-close-on-queue`, based on `origin/main` `6e0f4c2`.
- **Change:** `host-search.js` `submitAdd()` and `guest.js` `addSelected()` call `closeSearch()` after a successful `POST /api/queue` instead of only closing the add dialog / re-rendering results, so the queue is back in view with the **Queued <title>** (host) or **Added <title> — preparing it now** (phone) toast; a failed add still keeps the dialog/sheet open on both surfaces.
- **Host:** Windows 11 development PC; main checkout venv; scratch data dir on port 8806 through the preview launcher (`KeepPrepStore` + `IdlePrep`), headless Chromium (host 1440×900; phone 390×844 at DPR 2) with the disclosed YouTube IFrame API stand-in; the before shots come from the same seeded room served by the unmodified `main` checkout.

| # | Check | Result | Evidence |
|---:|---|---|---|
| S1 | Host: queueing closes the search and add dialogs | **Verified (browser)** | Real `/host` at 1440×900, live `/api/search` "dancing queen abba": adding the **Audio** row as "Maya" leaves `#host-search-dialog.hidden === true` and `#host-add-dialog.hidden === true`, toast `Queued Dancing Queen`, `document.activeElement` BODY; room queue becomes `Mr. Brightside [Jordan] song`, `Take On Me [Sam] song`, `Dancing Queen [Maya] song`; rail reads `3 songs · ~11 min` with a fourth card `Dancing Queen · ABBA · Maya · Waiting`. With the same flow on the unmodified build the search dialog stayed open with the row marked **In queue**. |
| S2 | Phone: queueing closes the search overlay | **Verified (browser)** | Real guest page at 390×844, same search: adding the **Audio** row as "Alex" leaves `#search-overlay.hidden === true`, `#confirm-sheet.hidden === true`, `#scrim.hidden === true`, toast `Added Dancing Queen — preparing it now`, and the queue list shows `3 Dancing Queen · ABBA · Alex · YOU · Waiting`; room queue becomes `Dancing Queen [Alex] song`. With the same flow on the unmodified build the overlay stayed open with the row marked **In queue**. |
| S3 | Search reopens clean | **Verified (browser)** | After the add, both **Search a song** buttons open with an empty input, empty results and the `dancing queen abba` recent chip; the host dialog still closes on Escape. |
| S4 | Failed add keeps the search open | **Verified (tests)** | `tests/web/host-search-dom.test.mjs` and `tests/web/guest-search-dom.test.mjs` return HTTP 500 with `{"detail": "Room is full."}` from `/api/queue`: the search dialog/overlay and add dialog/sheet stay open, the submit button re-enables, the error toast is shown and `onState` is not called on the host. |
| S5 | Offline suites | **Verified** | `.venv/Scripts/python.exe -m pytest -q` (main checkout venv, worktree cwd) → 669 passed, 50 deselected; `node --test tests/web/*.test.mjs` → tests 208, pass 208, fail 0. |
| S6 | Real YouTube embed | **Unverified — not changed** | The browser runs used the YouTube IFrame stand-in; playback itself is unchanged. |

## Windows WASAPI microphone monitor (`feat/windows-mic-monitor`)

- **Date:** 2026-12-29 · **Host:** Windows 11 development PC (`DouglasGamingPc`) · **Devices:** virtual endpoints only — GSX 1000 Communication Audio (48 kHz capture) → GSX 1000 Main Audio (96 kHz render); no USB singing microphones attached.
- **Measured on the pair:** PortAudio stream latencies 22 ms input + 22 ms output plus the 20 ms ring target (≈ 65 ms total); ring fill held at its 960-frame target over 1.5 s; gain/mute apply in place without reopening streams; `stop()` closes both.
- **Verified (tests / HTTP / frozen):** `tests/test_win_mic_monitor.py` (11 tests — label matching incl. case and substring, stream parameters at each endpoint rate, gain/mute callback math across the resampling ring, unknown-label browser fallback, device-loss silence then reopen on a new index with the old gain, stop); a scratch server answered `{"mode": "wasapi"}` for a matching label, `{"mode": "browser"}` for an unknown one and after `DELETE`; a PyInstaller probe built with the spec's `_sounddevice_data` collect flags loaded PortAudio and enumerated 50 devices.
- **Not verified here:** real USB microphones, physical unplug/replug (recovery is covered by the fake-sounddevice test), and the rebuilt NSIS sidecar with the new spec (the release build runs it).
