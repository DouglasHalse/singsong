# Linux support — parity checklist and platform notes

Card T13 brings SingSong on Linux x86_64 to the same product level as the Windows v1.
This page is the working checklist for every deliverable and every platform-specific
branch; the validation evidence at the bottom distinguishes what was verified on Linux
hardware/VM from what is handed over.

## Supported targets

- **Linux x86_64**, Ubuntu 22.04+ or Debian 12+ (glibc 2.35 or newer). The release
  workflow builds on `ubuntu-22.04`, so the produced AppImage/.deb run on any distro with
  at least that glibc.
- **Validation environment:** Ubuntu 24.04.3 LTS (`x86_64`), kernel
  `5.15.167.4-microsoft-standard-WSL2` under WSL2, headless X display (`Xvfb :99`,
  1280×1024; no window manager — one probe also ran under `openbox`). No Google
  Chrome/Chromium, no `ufw`/`firewalld`, no microphones, TV or Cast device in the
  validation environment. GUI rows that need a visible desktop session or real hardware
  are marked unverified below and handed to Douglas.
- **Windows is unchanged:** Windows 11 x86_64, NSIS per-user installer, `%LOCALAPPDATA%`
  data root. Any shared change keeps the Windows code path and tests intact.

## Audit summary — platform assumptions in the Windows v1 code

| File | Windows assumption found | Linux branch added |
| --- | --- | --- |
| `desktop/src-tauri/src/lib.rs` | `singsong-server.exe` hardcoded; `CREATE_NO_WINDOW`; `PROGRAMFILES`/`%LOCALAPPDATA%` Chrome lookup; `child.kill()`; `explorer`; no updater capability check | `consts`-style platform binary name; `#[cfg(windows)]` creation flags; PATH + absolute Chrome candidates for `google-chrome`, `google-chrome-stable`, `chromium`, `chromium-browser`, `/opt/google/chrome/chrome`, `/snap/bin/chromium`; SIGTERM then kill; `xdg-open`; AppImage vs package-managed update capability; OS label + diagnostics; tray build failure is non-fatal; AppImage/deb sidecar is shipped as `singsong-server.tar.gz` and unpacked to `<data>/runtime/<version>/` (see deviation note below) |
| `desktop/src-tauri/tauri.conf.json` | `targets: ["nsis"]`, Windows icons only, Windows resources glob | base config keeps NSIS + version + updater plugin; `tauri.windows.conf.json` holds the Windows resource glob; `tauri.linux.conf.json` overrides targets to `["deb", "appimage"]`, adds PNG icons, deb metadata, AppImage desktop entry and the sidecar archive resource |
| `desktop/src/main.js`, `desktop/src/update-logic.js` | assumes the updater can always install | `can_self_update` from `desktop_status`; disabled install button + package upgrade instructions on `.deb`; platform-aware update/log messages |
| `singsong/firewall.py` | `netsh` + UAC only | Linux detection (`ufw`, `firewalld`, generic iptables fallback), copyable commands, `pkexec` attempt when available, structured result; Windows code unchanged |
| `singsong/resources.py` | looks for `ffmpeg.exe` or `ffmpeg` | already platform-agnostic; tests now cover the non-`.exe` (Linux) layout |
| `singsong/launch.py` | Windows `creationflags` branch only | POSIX branch already works (`webbrowser.open`); docs and `scripts/install.sh` describe the Linux source-run path |
| `packaging/singsong-server.spec` | `packaging/ffmpeg/` Windows binaries | same spec works on Linux when `packaging/ffmpeg/` holds Linux ELF `ffmpeg`/`ffprobe`; spec anchored to `SPECPATH` |
| `scripts/build-sidecar.ps1` | copies `ffmpeg.exe`/`ffprobe.exe` and runs PyInstaller itself | shared `scripts/build_sidecar.py` driver + `scripts/build-sidecar.sh`; the PowerShell script delegates to the same driver |
| `.github/workflows/release.yml` | single Windows job + tauri-action single-platform `latest.json` | Linux job (ubuntu-22.04) + Windows job upload artifacts/fragments; a final publish job merges both platform entries into one `latest.json` and creates the release once |
| `singsong/web/static/js/setup.js`, `singsong/web/start.html`, `singsong/app.py` | firewall status text mentions Windows UAC only | shows detected backend state and a copyable command; Windows wording kept for Windows |

### Deviation: Linux sidecar ships as an archive and is unpacked into the data root

Tauri's AppImage bundler runs `linuxdeploy`, which treats every ELF file under
`usr/lib` as a shared library to patch; it fails on the PyInstaller one-folder tree
(hashed `_internal` shared objects). The Linux bundle therefore ships
`resources/singsong-server.tar.gz` (built by `scripts/build_sidecar.py`) and the Tauri
app unpacks it once per version into `<data root>/runtime/<version>/singsong-server/`
and runs it from there (`ensure_sidecar_extracted` in `lib.rs`). The data root is a
normal writable directory, so the packed AppImage itself stays read-only/immutable.
Windows keeps the direct `resource_dir/resources/singsong-server/singsong-server.exe`
layout. The cost is a one-time unpack of ~300 MiB on first launch and a duplicate copy
under `~/.local/share/SingSongData/runtime/`; `runtime/<older version>/` is pruned on
upgrade, and removing it by hand only costs one re-unpack.

## Parity checklist

### Packaging and sidecar

- [x] `scripts/build-sidecar.sh` (and shared `scripts/build_sidecar.py`) builds the Linux PyInstaller sidecar into `packaging/dist/singsong-server/singsong-server` + `_internal/`; `scripts/build-sidecar.ps1` still works on Windows through the same driver (rebuilt on Windows 11 with the driver: `Sidecar ready at …\desktop\src-tauri\resources\singsong-server`).
- [x] `singsong/web`, `cast/receiver` and `ffmpeg/` resolve when frozen on Linux (`sys._MEIPASS`): present under `_internal/` of the Linux dist and served by the running sidecar.
- [x] Linux FFmpeg/FFprobe come from an LGPL build (BtbN `ffmpeg-master-latest-linux64-lgpl.tar.xz`, sha256 verified against the release `checksums.sha256` by `scripts/fetch_ffmpeg.py`) and are bundled inside the sidecar; never a Windows `.exe`, never `/usr/bin/ffmpeg` from the host.
- [x] `ffmpeg -version` and `ffprobe -version` resolve inside the frozen bundle (`_internal/ffmpeg/ffmpeg`, with `LICENSE.txt`).
- [x] Frozen sidecar answers `GET http://127.0.0.1:<port>/api/health` 200 with `server_version`; alternate `--data-dir`/`--port` work.
- [x] Sidecar executable name test: host platform name (`.exe` on Windows, none on Linux) is not hardcoded in shared code (`cargo test` `sidecar_binary_name_matches_platform_suffix`, plus `tests/test_sidecar_build.py`).
- [x] FFmpeg license text/notice updated (`THIRD_PARTY_NOTICES.md`) for the Linux build.

### Tauri control center on Linux

- [x] Sidecar discovery: `resources/singsong-server/singsong-server` (installed resource dir, bundled resource dir, `CARGO_MANIFEST_DIR` dev path) and the archive-relative `resources/singsong-server.tar.gz` on Linux; Windows keeps `singsong-server.exe`.
- [x] Spawn: no Windows-only creation flags on Unix; logs to `<data>/logs/server.log`.
- [x] Stop: SIGTERM, wait up to 5 s, then kill; Quit/restart leaves no orphan `singsong-server` (verified: zero leftover processes, uvicorn logs `Application shutdown complete`).
- [x] Data root: `$XDG_DATA_HOME/SingSongData` or `~/.local/share/SingSongData` (never the AppImage/install dir); keeps `%LOCALAPPDATA%\SingSongData` on Windows; creates `logs/` and `chrome-profile/`.
- [x] Chrome discovery: PATH (`google-chrome`, `google-chrome-stable`, `chromium`, `chromium-browser`) + `/usr/bin/...`, `/usr/local/bin/google-chrome`, `/opt/google/chrome/chrome`, `/snap/bin/chromium`; actionable error if missing (and the host/setup buttons are disabled while Chrome is absent).
- [x] Chrome launch: `--app=http://localhost:<port>/host` / `/start`, `--user-data-dir=<data_root>/chrome-profile`, `--no-first-run`, `--no-default-browser-check` (verified with a stub `google-chrome` on PATH; exact argv in the evidence below).
- [x] Open logs / open data uses `xdg-open` (files and directories).
- [x] Tray build is non-fatal (no tray host): `TrayIconBuilder` failure is logged with `eprintln!` and the app keeps running; the tray menu wires Open SingSong / Start party / Open setup / Quit SingSong with the same handlers as Windows.
- [ ] Tray icon actually visible + close-to-tray + tray Quit in a real desktop session (needs an AppIndicator/StatusNotifier host) — **handed to Douglas**.
- [x] Single instance: a second launch exits while the first control center stays up (focusing the existing window is wired; the visible focus change is handed to Douglas).
- [x] Autostart registers/removes an XDG `.desktop` entry: toggling the checkbox writes `~/.config/autostart/SingSong.desktop` with `Exec=/usr/bin/singsong --hidden`, toggling it off deletes the file; docs explain removing it after deleting the AppImage.
- [x] Updater: AppImage runs (`APPIMAGE` env set) can install updates (`can_self_update = true`, normal update panel); non-AppImage runs (`.deb`) report `can_self_update = false` with package upgrade instructions and a disabled/hidden install action; busy-party gate, release notes, signature verification, error reporting unchanged (shared JS, tests).
- [x] Diagnostics/About: platform + distro label (`Linux (Ubuntu 24.04.3 LTS)`), data root, logs, Chrome path, sidecar path, app/server versions, server status, last error, self-update capability; Linux notices for WebKitGTK/AppIndicator/FFmpeg; AI-authorship disclosure kept.
- [x] Rust unit tests for sidecar binary name, data-root suffix, Chrome candidate builder, update support, archive extraction; `cargo test --release --lib` passes on Linux (`13 passed; 0 failed`) and Windows (`10 passed; 0 failed` — the 3 Linux-only tests are `#[cfg(target_os = "linux")]`).

### Linux bundle

- [x] `desktop/src-tauri/tauri.linux.conf.json` merges targets `["deb", "appimage"]`, icons, resources, `createUpdaterArtifacts` (base), deb metadata (category/description/maintainer/license/depends), AppImage desktop entry (name/icon/categories/terminal=false).
- [x] Local Linux build produces `SingSong_0.1.0_amd64.AppImage` (+ 440-byte `.AppImage.sig`) and `SingSong_0.1.0_amd64.deb` (+ 432-byte `.deb.sig`).
- [x] AppImage launches under Xvfb, control center window opens (760×660), sidecar starts, `/api/health` 200 from the bundled sidecar.
- [x] `.deb` installs cleanly with `dpkg -i`, desktop menu entry + icon present, installed binary launches.
- [x] Both work without host Python, uv, Node, Rust or FFmpeg on the app's PATH: launched the `.deb` binary with `env -i HOME=… DISPLAY=:99 XDG_DATA_HOME=… PATH=/usr/bin:/bin` (no `~/.local/bin`, no `~/.cargo/bin`, no uv/cargo/ffmpeg); the app started, the window opened, `/api/health` returned 200, and the sidecar ran with `PATH=/usr/bin:/bin` from its unpacked runtime. The validation host has no system FFmpeg at all.

### Firewall and setup page

- [x] `singsong/firewall.py` detects `ufw` (`ufw status`) / `firewalld` (`firewall-cmd --state`, `--query-port`) quickly without hanging; generic copyable iptables guidance otherwise.
- [x] Per-backend commands: `sudo ufw allow 8765/tcp`; `sudo firewall-cmd --permanent --add-port=8765/tcp && sudo firewall-cmd --reload`; fallback `sudo iptables -I INPUT -p tcp --dport 8765 -j ACCEPT`.
- [x] Additions go through `pkexec` only when available; otherwise structured "needs manual action" result with the exact command, never raising.
- [x] Windows `netsh` + UAC path unchanged.
- [x] Python unit tests for ufw, firewalld, missing backend, pkexec failure, Linux platform, Windows unchanged (`tests/test_firewall.py`).
- [x] `/api/setup` includes firewall status (backend, active, allowed, command, auto, guidance); Setup page shows state and a copyable command; `/api/setup` + phone check remain the source of truth (`tests/test_app.py`, `tests/web/setup-firewall.test.mjs`).
- [x] LAN IP detection ignores loopback/link-local; candidate list/QR unchanged on Linux.
- [ ] Real `ufw`/`firewalld` rule added on a Linux desktop + phone reachability check — **handed to Douglas** (no firewall backend in the WSL validation environment).

### Release workflow and combined manifest

- [ ] Linux build job on `ubuntu-22.04` executed on GitHub Actions (version check, Python tests, JS tests, Rust checks, LGPL Linux FFmpeg download, sidecar build, `npm ci && npm run build`, Tauri build with signing secrets producing AppImage + `.sig` + deb) — workflow written and every step rehearsed locally on Ubuntu 24.04; the first real run is the operator's `v0.1.0` tag after this card merges.
- [x] Windows job keeps the NSIS + `.sig` path (`npm run tauri -- build --target x86_64-pc-windows-msvc`) and uploads artifacts + a platform manifest fragment (`manifest-windows.json`).
- [x] Final publish job downloads both platforms' artifacts, runs `scripts/update-manifest.py merge`, validates both `windows-x86_64` and `linux-x86_64` entries with URLs pointing at the released assets and non-empty signatures, and publishes the release once (`gh release create`, no racing `latest.json`).
- [x] `latest.json` is a combined manifest with both platform keys, version, notes, pub_date; never one platform overwriting the other.
- [x] Python unit tests for fragment/merge/validation using fixtures (`tests/test_update_manifest.py`), plus a local rehearsal with the real `.sig` files from the Windows and Linux builds (evidence below).
- [x] Workflow fails loudly on sidecar/build/signature/manifest failures (no `continue-on-error`); minimal permissions (`contents: read` at top level, `contents: write` only on the publish job).

### Docs and source-run

- [x] README Linux section: AppImage primary + `.deb`, `chmod +x`, no host Python/FFmpeg, Chrome requirement, tray/AppIndicator note, firewall setup, data path `~/.local/share/SingSongData`, update behavior, uninstall/data retention, AI-authorship kept.
- [x] `docs/release.md`: Linux artifacts, combined manifest verification, ubuntu-22.04 glibc floor.
- [x] `docs/cast-setup.md`: Linux Chrome notes.
- [x] `docs/validation-notes.md`: Linux rows (verified vs unverified).
- [x] `scripts/install.sh`: POSIX dev setup (checks uv/ffmpeg/Chrome, `uv sync`, launch instructions); Windows scripts untouched.
- [x] `THIRD_PARTY_NOTICES.md`: Linux FFmpeg, WebKitGTK, AppIndicator/GTK notices.

### Validation matrix

- [x] `uv run pytest -q` on Linux and Windows; `node --test tests/web/*.test.mjs` on Linux and Windows.
- [x] `npm run build`, `cargo test`/`cargo check`, sidecar build, AppImage + deb build on Linux — exact output recorded below.
- [x] Frozen sidecar `/api/health` + bundled `ffmpeg -version`/`ffprobe -version`.
- [x] AppImage under Xvfb: control center opens, sidecar starts, data root/logs created, Quit leaves no orphan, Open logs/data path works, Chrome app-window argv verified with a stub browser on PATH.
- [x] `.deb` clean install/launch/upgrade-guidance check.
- [ ] AppImage update from a real signed GitHub Release: **not run** — v0.1.0 is tagged only after T13 merges; documented as unverified with exact remaining steps.

## Validation evidence

Validated at commit `e15f552` on branch `linux-support` (Ubuntu 24.04.3 LTS, WSL2 kernel
`5.15.167.4-microsoft-standard-WSL2`, Node 24.24.0, cargo 1.101.0, uv 0.14.0, headless
`Xvfb :99` 1280×1024). No Chrome/Chromium, no firewall backend, no microphones, TV or
Cast hardware were available in this environment.

### Automated suites

| Command | Windows 11 (this repo worktree) | Ubuntu 24.04 (WSL2) |
| --- | --- | --- |
| `uv run pytest -q` | `134 passed, 2 deselected, 1 warning` | `134 passed, 2 deselected, 1 warning` |
| `node --test tests/web/*.test.mjs` | `tests 35, pass 35, fail 0` | `tests 35, pass 35, fail 0` |
| `cargo test --release --lib` (`desktop/src-tauri`) | `10 passed; 0 failed` (3 Linux-only tests `cfg`-gated out) | `13 passed; 0 failed` |

New tests added for the Linux branches: `tests/test_sidecar_build.py` (driver, host
binary names, archive writer), `tests/test_update_manifest.py` (fragment/merge/verify),
`tests/test_firewall.py` Linux backend detection/commands/pkexec (plus existing Windows
cases kept), `tests/test_resources.py` non-`.exe` layout, `tests/test_app.py` setup
firewall payload, `tests/web/setup-firewall.test.mjs`, `tests/web/update-logic.test.mjs`
(self-update gating). Rust unit tests live in `desktop/src-tauri/src/lib.rs`.

### Linux sidecar build and frozen runtime

```text
$ uv run python scripts/fetch_ffmpeg.py --dest build/ffmpeg
Downloading https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-linux64-lgpl.tar.xz
Downloading https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/checksums.sha256
Checksum verified for ffmpeg-master-latest-linux64-lgpl.tar.xz
FFmpeg ready in build/ffmpeg: LICENSE.txt, ffmpeg, ffprobe

$ FFMPEG_BIN_DIR="$PWD/build/ffmpeg" bash scripts/build-sidecar.sh
Staged FFmpeg: …/packaging/ffmpeg/ffmpeg, …/packaging/ffmpeg/ffprobe
…
67668 INFO: Build complete! The results are available in: …/packaging/dist
AppImage archive ready at …/desktop/src-tauri/resources/singsong-server.tar.gz
Sidecar ready at …/desktop/src-tauri/resources/singsong-server
```

Direct frozen run with an alternate data directory and port (no X, no desktop):

```text
$ packaging/dist/singsong-server/singsong-server --data-dir ~/ss-val/direct-data --port 8799
GET /api/health -> 200 {"app":"singsong","server_version":"0.1.0","setup_complete":false}
data dir contents: state.json
_internal/ffmpeg/ffmpeg  -version -> ffmpeg version N-130772-g8f210b5753-20261225
_internal/ffmpeg/ffprobe -version -> ffprobe version N-130772-g8f210b5753-20261225
_internal/singsong/web: display.html host.html index.html
_internal/cast/receiver: display-core.js display.css fonts
dist size: 743M
SIGTERM -> "Waiting for application shutdown." / "Application shutdown complete." / "Finished server process"
```

### Linux desktop build (deb + AppImage)

```text
$ cd desktop && npm run build && npx tauri build      # signing key from ~/.tauri/singsong.key
Finished `release` profile [optimized] target(s) in 12.73s
Built application at: …/desktop/src-tauri/target/release/singsong
Bundling SingSong_0.1.0_amd64.deb (…/bundle/deb/SingSong_0.1.0_amd64.deb)
Bundling SingSong_0.1.0_amd64.AppImage (…/bundle/appimage/SingSong_0.1.0_amd64.AppImage)

bundle/appimage: SingSong_0.1.0_amd64.AppImage        386,591,224 bytes
                 SingSong_0.1.0_amd64.AppImage.sig        440 bytes
bundle/deb:      SingSong_0.1.0_amd64.deb             308,215,226 bytes
                 SingSong_0.1.0_amd64.deb.sig             432 bytes
```

### .deb metadata, install and window

```text
$ dpkg-deb -I SingSong_0.1.0_amd64.deb
 Package: sing-song
 Version: 0.1.0
 Architecture: amd64
 Maintainer: Douglas Halse
 Section: sound
 Priority: optional
 Depends: libayatana-appindicator3-1, libwebkit2gtk-4.1-0, libgtk-3-0
 Description: Private LAN karaoke host
  SingSong hosts private karaoke parties on a local network: …

$ dpkg-deb --fsys-tarfile … | tar -xO usr/share/applications/SingSong.desktop
[Desktop Entry]
Categories=AudioVideo;Audio;Music;
Comment=Private LAN karaoke host
Exec=singsong
StartupWMClass=singsong
Icon=singsong
Name=SingSong
Terminal=false
Type=Application

$ dpkg -i SingSong_0.1.0_amd64.deb
Setting up sing-song (0.1.0) ...
$ which singsong -> /usr/bin/singsong    (hicolor icons 32–512 + SingSong.desktop installed)
```

Installed `sing-song` launched under `Xvfb :99` with `XDG_DATA_HOME=~/ss-val/xdg-deb8`,
a stub `google-chrome`/`xdg-open` first on PATH, driving the real buttons with xdotool:

```text
window 2097155 760x660
GET /api/health -> {"app":"singsong","server_version":"0.1.0","setup_complete":false}
data root: ~/ss-val/xdg-deb8/SingSongData  (chrome-profile/ logs/ runtime/ state.json)
runtime exe: runtime/0.1.0/singsong-server/singsong-server (executable)
click "Open host window":
  chrome --app=http://localhost:8765/host --user-data-dir=/home/halse/ss-val/xdg-deb8/SingSongData/chrome-profile --no-first-run --no-default-browser-check
click "Open setup":
  chrome --app=http://localhost:8765/start --user-data-dir=/home/halse/ss-val/xdg-deb8/SingSongData/chrome-profile --no-first-run --no-default-browser-check
click "Open data folder" / "Open logs":
  xdg-open /home/halse/ss-val/xdg-deb8/SingSongData
  xdg-open /home/halse/ss-val/xdg-deb8/SingSongData/logs
second launch while running: exits; first control center stays alive (single instance)
click "Quit SingSong": app exits, /api/health refused (health_down), 0 leftover processes
  server.log: "Waiting for application shutdown." / "Application shutdown complete." / "Finished server process [5746]"
screenshots: control center rendered (Midnight Minimal); Updates panel text
  "This SingSong was installed from a .deb package. In-app install only supports the
   AppImage: download the latest .deb or AppImage from GitHub Releases and install it
   with your package manager (sudo apt install ./SingSong_<version>_amd64.deb)."
  and an enabled Check for updates button only (no install button); launch check error
  shown gracefully because no release exists yet:
  "Update check failed: Could not fetch a valid release JSON from the remote"
Show diagnostics:
  SingSong 0.1.0
  Platform: Linux (Ubuntu 24.04.3 LTS)
  Server running: true
  Server version: 0.1.0
  Setup complete: false
  Party busy: false
  Now playing: none
  Queue length: 0
  (Chrome, sidecar path, self-update line, data/log paths follow in the scrollable block)
```

Clean-environment launch of the installed package:

```text
$ env -i HOME=$HOME DISPLAY=:99 XDG_DATA_HOME=… PATH=/usr/bin:/bin /usr/bin/singsong
window 2097155; /api/health -> 200 {"app":"singsong","server_version":"0.1.0","setup_complete":false}
sidecar process PATH: PATH=/usr/bin:/bin
host has no ffmpeg in /usr/bin
```

### AppImage window, actions and quit

```text
$ APPIMAGE=~/ss-val/SingSong.AppImage ./SingSong.AppImage --appimage-extract-and-run
window 2097155; GET /api/health -> {"app":"singsong","server_version":"0.1.0","setup_complete":false}
runtime exe: runtime/0.1.0/singsong-server/singsong-server (executable)
runtime ffmpeg  -> ffmpeg version N-130772-g8f210b5753-20261225
runtime ffprobe -> ffprobe version N-130772-g8f210b5753-20261225
click "Open host window" / "Open setup":
  chrome --app=http://localhost:8765/host  --user-data-dir=/home/halse/ss-val/xdg-app8/SingSongData/chrome-profile --no-first-run --no-default-browser-check
  chrome --app=http://localhost:8765/start --user-data-dir=/home/halse/ss-val/xdg-app8/SingSongData/chrome-profile --no-first-run --no-default-browser-check
click "Open data folder" / "Open logs":
  xdg-open /home/halse/ss-val/xdg-app8/SingSongData
  xdg-open /home/halse/ss-val/xdg-app8/SingSongData/logs
second launch: exits; first stays alive
click "Quit SingSong": app exits, health_down, 0 leftover processes, clean uvicorn shutdown
Updates panel (AppImage, APPIMAGE set): "Updates come from GitHub Releases." (self-update
  branch active — no .deb notice) + the same graceful launch-check failure text
```

### Autostart entry

```text
toggle "Start SingSong at login" on  -> ~/.config/autostart/SingSong.desktop present:
  [Desktop Entry]
  Type=Application
  Version=1.0
  Name=SingSong
  Comment=SingSong startup script
  Exec=/usr/bin/singsong --hidden
  StartupNotify=false
  Terminal=false
toggle off -> file removed (absent)
```

### Windows regression check after the shared changes

```text
$ powershell -ExecutionPolicy Bypass -File scripts/build-sidecar.ps1      # delegates to scripts/build_sidecar.py
67668 INFO: Build complete! The results are available in: …\packaging\dist
Sidecar ready at C:\…\desktop\src-tauri\resources\singsong-server

$ cd desktop && npm run build && npx tauri build                          # with the Tauri signing key
Finished `release` profile [optimized] target(s) in 30.71s
Finished 1 bundle at:        …\target\release\bundle\nsis\SingSong_0.1.0_x64-setup.exe (193.04 MiB)
Finished 1 updater signature at: …\target\release\bundle\nsis\SingSong_0.1.0_x64-setup.exe.sig (436 bytes)
target\release\resources\singsong-server  (staged by tauri.windows.conf.json resources glob)

$ cd desktop/src-tauri && cargo test --release --lib
test result: ok. 10 passed; 0 failed
```

The Windows `tauri.conf.json` no longer carries the resources glob; it lives in
`tauri.windows.conf.json`, and the build above confirms Tauri merges the Windows config
file (resources staged and packed into the NSIS installer) and still emits NSIS + `.sig`.

### Combined updater manifest tooling (local rehearsal, no tag/release)

- `tests/test_update_manifest.py` passes on Windows and Linux (fragment validation, merge
  version/notes rules, duplicate/missing platform errors, asset/signature verification).
- Local rehearsal on Ubuntu 24.04 with the real artifacts of this build (Windows
  `SingSong_0.1.0_x64-setup.exe.sig` 436 bytes, Linux `SingSong_0.1.0_amd64.AppImage.sig`
  440 bytes, `release-notes.py 0.1.0` notes):

  ```text
  Wrote fragment for windows-x86_64 to …/manifest-windows.json
  Wrote fragment for linux-x86_64   to …/manifest-linux.json
  Wrote combined manifest 0.1.0 with platforms: linux-x86_64, windows-x86_64
  Manifest 0.1.0 OK for platforms: linux-x86_64, windows-x86_64
  latest.json: version 0.1.0 | pub_date 2026-12-26T14:22:43Z | notes 122 chars
    linux-x86_64   -> https://github.com/DouglasHalse/singsong/releases/download/v0.1.0/SingSong_0.1.0_amd64.AppImage      | sig_len 440
    windows-x86_64 -> https://github.com/DouglasHalse/singsong/releases/download/v0.1.0/SingSong_0.1.0_x64-setup.exe      | sig_len 436
  verify with a tampered linux signature:
    ERROR: linux-x86_64: manifest signature does not match SingSong_0.1.0_amd64.AppImage.sig   (exit 1)
  ```

- The real workflow has not run on GitHub Actions yet; the operator tags `v0.1.0` on
  `main` after this card merges.

### Handed to Douglas (not verified in this environment)

- Tray icon visibility, close-to-tray, tray Quit and single-instance focusing in a real
  desktop session (needs an AppIndicator/StatusNotifier host; GNOME AppIndicator extension).
- Real Chrome/Chromium windows from the control center (the argv and profile path were
  verified with a stub binary; no browser is installed in the WSL environment), YouTube
  Premium sign-in, microphone permissions in that window, snap-Chromium profile caveat.
- A real `ufw`/`firewalld` rule via Setup/pkexec and phone reachability of port 8765.
- AppImage in-app update end to end from a signed GitHub Release (needs a published
  v0.1.0 and a later vN+1) and the first GitHub Actions release run on `ubuntu-22.04`.

## v0.1.1 — AppImage child environment and snap Chromium (card T15)

The first v0.1.0 AppImage run on Douglas's Ubuntu 24.04 machine showed the AppImage
environment leaking into every external process (`realpath`, `nautilus`, `xdg-mime` and
snap's `desktop-launch` crashed on AppDir libraries and GTK data paths) and snap Chromium
refusing `~/.local/share/SingSongData/chrome-profile` (`SingletonLock: Permission denied`).

### Fix

- `sanitized_command()` in `desktop/src-tauri/src/lib.rs` builds every external child
  (`xdg-open`, the Chrome window, the extracted sidecar, `kill`) with the AppImage runtime
  environment scrubbed by `sanitize_child_env()`: `LD_LIBRARY_PATH`, `LD_PRELOAD`,
  `APPIMAGE`, `OWD`, `APPDIR`, the GTK/GIO/GSettings paths, `GTK_THEME`, `PYTHONHOME` and
  `PYTHONDONTWRITEBYTECODE` are removed, and the AppDir entries that AppRun injects into
  `PATH`, `XDG_DATA_DIRS`, `PYTHONPATH`, `PERLLIB`, `QT_PLUGIN_PATH` and
  `GST_PLUGIN_SYSTEM_PATH*` are filtered out (host entries kept, including `/snap/bin`).
  The control center's own environment is untouched (`APPIMAGE`/`APPDIR` still drive the
  AppImage self-update), and runs without `APPDIR` (`.deb`, source) are unchanged.
- Chrome selection on Linux ranks native Google Chrome, then native Chromium, then
  `/snap/bin/chromium`; PATH results under `/snap` are never treated as native.
- Snap Chromium is detected by path (`/snap/...`) or by Canonical's transitional
  `/usr/bin/chromium-browser` wrapper content, and gets its profile at
  `$HOME/snap/chromium/common/SingSongData/chrome-profile`; native Chrome/Chromium keeps
  `<data root>/chrome-profile`.
- `DesktopStatus.chrome_profile`, the diagnostics `Chrome profile:` line and the control
  center footer report the effective profile directory.

### Validation (Ubuntu 24.04.3 LTS WSL2, Xvfb :99, rebuilt 0.1.1 AppImage)

- Offline suites: `uv run pytest -q` → `134 passed, 2 deselected`; `node --test
  tests/web/*.test.mjs` → `35 pass, 0 fail`; `cargo test --release --lib` → 24 passed on
  Linux, 20 passed on Windows 11; `uv run python scripts/check-version.py 0.1.1` →
  `Version files match 0.1.1`; `uv run python scripts/release-notes.py 0.1.1` prints the
  `[0.1.1]` section. Same Python/JS counts on both platforms.
- New Rust tests: `sanitize_child_env_removes_appimage_pollution`,
  `sanitize_child_env_keeps_entries_outside_the_mount`,
  `sanitize_child_env_drops_list_vars_that_only_pointed_into_the_mount`,
  `sanitize_child_env_leaves_non_appimage_runs_untouched`,
  `linux_command_carries_the_sanitized_environment`,
  `chrome_candidates_linux_ranks_native_before_snap`,
  `chrome_candidates_linux_prefers_native_chrome_over_snap`,
  `chrome_candidates_linux_never_rank_snap_paths_as_native`,
  `chrome_candidates_linux_keeps_non_snap_path_results`,
  `chrome_is_snap_detects_snap_paths_and_transitional_wrapper`,
  `chrome_profile_dir_uses_snap_common_for_snap_chromium`,
  `snap_chrome_help_names_the_snap_profile_and_chrome_fallback`, plus the extended
  `chrome_help_warns_about_snap_chromium` (kept, now asserts the snap profile path and the
  `google-chrome-stable` fallback).
- End-to-end on the rebuilt `SingSong_0.1.1_amd64.AppImage`, extracted to
  `/tmp/.mount_SingSoNmBmEb` (no FUSE in WSL) and started with the AppRun/GTK-hook
  environment exported as the FUSE mount leaves it (`APPDIR`, `APPIMAGE`, `OWD`,
  `LD_LIBRARY_PATH`, `GTK_*`, `GDK_PIXBUF_MODULE_FILE`, `GSETTINGS_SCHEMA_DIR`,
  `GI_TYPELIB_PATH`, `GIO_MODULE_DIR`, `XDG_DATA_DIRS`, `PYTHONHOME`, `PYTHONPATH`, …);
  stub `google-chrome` / `xdg-open` / snap `chromium` binaries on PATH recorded argv and
  full environment. The app process itself still carried the pollution:

  ```text
  parent app env: APPDIR=/tmp/.mount_SingSoNmBmEb  GTK_THEME=Adwaita:light
    PYTHONHOME=/tmp/.mount_SingSoNmBmEb/usr/  PYTHONPATH=/tmp/.mount_SingSoNmBmEb/usr/share/pyshared/:
    XDG_DATA_DIRS=/tmp/.mount_SingSoNmBmEb/usr/share/:/tmp/.mount_SingSoNmBmEb/usr/share:/usr/share:/...
    PATH=/tmp/.mount_SingSoNmBmEb/usr/bin/:/tmp/.mount_SingSoNmBmEb/usr/sbin/:...:/usr/bin:/bin
  ```

  Children were clean — stub Chrome (native path) recorded:

  ```text
  ARGV: --app=http://localhost:8765/host --user-data-dir=/home/halse/ss-t15/xdg-native/SingSongData/chrome-profile --no-first-run --no-default-browser-check
  DISPLAY=:99  HOME=/home/halse  LANG=C.UTF-8  XDG_DATA_HOME=/home/halse/ss-t15/xdg-native
  PATH=/home/halse/ss-t15/bin:/usr/local/bin:/usr/bin:/bin
  XDG_DATA_DIRS=/usr/share:/usr/share
  ```

  No `APPDIR`, `APPIMAGE`, `OWD`, `LD_LIBRARY_PATH`, `GTK_*`, `PYTHONHOME`, `PYTHONPATH`,
  `PERLLIB`, `QT_PLUGIN_PATH` or `GST_PLUGIN_SYSTEM_PATH*` in the Chrome, `xdg-open` or
  sidecar environments; `xdg-open` was called for the data dir and `logs/` with the same
  clean environment. Extracted sidecar environment (its own `LD_LIBRARY_PATH` is
  PyInstaller's `_internal`):

  ```text
  PATH=/home/halse/ss-t15/bin:/usr/local/bin:/usr/bin:/bin
  DISPLAY=:99  HOME=/home/halse  XDG_DATA_HOME=/home/halse/ss-t15/xdg-native  XDG_DATA_DIRS=/usr/share:/usr/share
  LD_LIBRARY_PATH=/home/halse/ss-t15/xdg-native/SingSongData/runtime/0.1.1/singsong-server/_internal
  ```

  Sidecar and ffmpeg with the sanitized environment:

  ```text
  GET /api/health -> {"app":"singsong","server_version":"0.1.1","setup_complete":false}
  runtime exe: ~/ss-t15/xdg-native/SingSongData/runtime/0.1.1/singsong-server/singsong-server (executable)
  _internal/ffmpeg/ffmpeg  -> ffmpeg version N-130956-g65a7c554fe-20261226
  _internal/ffmpeg/ffprobe -> ffprobe version N-130956-g65a7c554fe-20261226
  Quit: "Waiting for application shutdown." / "Application shutdown complete." / "Finished server process [35478]"
  health after quit: health_down; leftover processes: 0
  ```

  Diagnostics on the native run: `Chrome profile: /home/halse/ss-t15/xdg-native/SingSongData/chrome-profile`.

- Snap Chromium case: PATH without `google-chrome`, `/usr/bin/chromium-browser` holding the
  transitional wrapper (`exec /snap/bin/chromium "$@"`) and `/snap/bin/chromium` as a
  logging stub (both created as root in the throwaway WSL environment, removed afterwards):

  ```text
  diagnostics: Chrome: /usr/bin/chromium-browser
               Chrome note: Chromium is installed as a snap. SingSong keeps its browser profile under
                            ~/snap/chromium/common/SingSongData/chrome-profile ...
  snap stub ARGV: --app=http://localhost:8765/host --user-data-dir=/home/halse/snap/chromium/common/SingSongData/chrome-profile --no-first-run --no-default-browser-check
  ~/snap/chromium/common/SingSongData/chrome-profile exists after launch (created recursively)
  snap stub env: clean (no APPDIR/LD_LIBRARY_PATH/GTK_*/PYTHONHOME; PATH=/home/halse/ss-t15/bin-snap:/usr/local/bin:/usr/bin:/bin;
                 XDG_DATA_DIRS=/usr/share:/usr/share)
  ```

- Not verified here: a real snap-confined Chromium window on a desktop session with snapd
  (the WSL environment has no snapd or browser) and an in-app update from a published
  v0.1.0 to v0.1.1 (the operator tags `v0.1.1` after this PR merges). The local validation
  build is unsigned (the updater private key password is not available in WSL non-interactively);
  signing happens in the GitHub Actions release job.
