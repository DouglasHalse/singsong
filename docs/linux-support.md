# Linux support — parity checklist and platform notes

Card T13 brings SingSong on Linux x86_64 to the same product level as the Windows v1.
This page is the working checklist for every deliverable and every platform-specific
branch; the validation evidence at the bottom distinguishes what was verified on Linux
hardware/VM from what is handed over.

## Supported targets

- **Linux x86_64**, Ubuntu 22.04+ or Debian 12+ (glibc 2.35 or newer). The release
  workflow builds on `ubuntu-22.04`, so the produced AppImage/.deb run on any distro with
  at least that glibc.
- **Validation environment:** Ubuntu 24.04.3 LTS (`x86_64`) under WSL2, headless X
  display (`Xvfb :99`), no physical microphones/TV/Cast device. GUI rows that need a
  visible desktop session are marked unverified below.
- **Windows is unchanged:** Windows 11 x86_64, NSIS per-user installer, `%LOCALAPPDATA%`
  data root. Any shared change keeps the Windows code path and tests intact.

## Audit summary — platform assumptions in the Windows v1 code

| File | Windows assumption found | Linux branch added |
| --- | --- | --- |
| `desktop/src-tauri/src/lib.rs` | `singsong-server.exe` hardcoded; `CREATE_NO_WINDOW`; `PROGRAMFILES`/`%LOCALAPPDATA%` Chrome lookup; `child.kill()`; `explorer`; no updater capability check | `consts::EXE_SUFFIX` sidecar name; `#[cfg(windows)]` creation flags; PATH + absolute Chrome candidates for `google-chrome`, `google-chrome-stable`, `chromium`, `chromium-browser`, `/opt/google/chrome/chrome`, `/snap/bin/chromium`; SIGTERM then kill; `xdg-open`; AppImage vs package-managed update capability; OS label + diagnostics; tray build failure is non-fatal |
| `desktop/src-tauri/tauri.conf.json` | `targets: ["nsis"]`, Windows icons only | `tauri.linux.conf.json` overrides targets to `["deb", "appimage"]`, adds PNG icon, deb metadata, AppImage desktop entry; base config keeps NSIS for Windows |
| `desktop/src/main.js`, `desktop/src/update-logic.js` | assumes the updater can always install | `can_self_update` from `desktop_status`; disabled install button + package upgrade instructions on `.deb`; platform-aware update/log messages |
| `singsong/firewall.py` | `netsh` + UAC only | Linux detection (`ufw`, `firewalld`, generic iptables fallback), copyable commands, `pkexec` attempt when available, structured result; Windows code unchanged |
| `singsong/resources.py` | looks for `ffmpeg.exe` or `ffmpeg` | already platform-agnostic; tests now cover the non-`.exe` (Linux) layout |
| `singsong/launch.py` | Windows `creationflags` branch only | POSIX branch already works (`webbrowser.open`); docs and `scripts/install.sh` describe the Linux source-run path |
| `packaging/singsong-server.spec` | `packaging/ffmpeg/` Windows binaries | same spec works on Linux when `packaging/ffmpeg/` holds Linux ELF `ffmpeg`/`ffprobe`; spec anchored to `SPECPATH` |
| `scripts/build-sidecar.ps1` | copies `ffmpeg.exe`/`ffprobe.exe` | shared `scripts/build_sidecar.py` driver + `scripts/build-sidecar.sh`; the PowerShell script delegates to the same driver |
| `.github/workflows/release.yml` | single Windows job + tauri-action single-platform `latest.json` | Linux job (ubuntu-22.04) + Windows job upload artifacts/fragments; a final publish job merges both platform entries into one `latest.json` and creates the release once |
| `singsong/web/static/js/setup.js`, `singsong/web/start.html`, `singsong/app.py` | firewall status text mentions Windows UAC only | shows detected backend state and a copyable command; Windows wording kept for Windows |

## Parity checklist

### Packaging and sidecar

- [ ] `scripts/build-sidecar.sh` (and shared `scripts/build_sidecar.py`) builds the Linux PyInstaller sidecar into `packaging/dist/singsong-server/singsong-server` + `_internal/`; `scripts/build-sidecar.ps1` still works on Windows through the same driver.
- [ ] `singsong/web`, `cast/receiver` and `ffmpeg/` resolve when frozen on Linux (`sys._MEIPASS`).
- [ ] Linux FFmpeg/FFprobe come from an LGPL build (BtbN `ffmpeg-master-latest-linux64-lgpl.tar.xz`, pinned sha256 checked when available) and are bundled inside the sidecar; never a Windows `.exe`, never `/usr/bin/ffmpeg` from the host.
- [ ] `ffmpeg -version` and `ffprobe -version` resolve inside the frozen bundle (subprocess PATH configured from the bundle).
- [ ] Frozen sidecar answers `GET http://127.0.0.1:<port>/api/health` 200 with `server_version`; alternate `--data-dir`/`--port` work.
- [ ] Sidecar executable name test: host platform name (`.exe` on Windows, none on Linux) is not hardcoded in shared code.
- [ ] FFmpeg license text/notice updated (`THIRD_PARTY_NOTICES.md`) for the Linux build.

### Tauri control center on Linux

- [ ] Sidecar discovery: `resources/singsong-server/singsong-server` (installed resource dir, bundled resource dir, `CARGO_MANIFEST_DIR` dev path); Windows keeps `singsong-server.exe`.
- [ ] Spawn: no Windows-only creation flags on Unix; logs to `<data>/logs/server.log`.
- [ ] Stop: SIGTERM, wait up to 5 s, then kill; Quit/restart leaves no orphan `singsong-server`.
- [ ] Data root: `$XDG_DATA_HOME/SingSongData` or `~/.local/share/SingSongData` (never the AppImage/install dir); keeps `%LOCALAPPDATA%\SingSongData` on Windows; creates `logs/` and `chrome-profile/`.
- [ ] Chrome discovery: PATH (`google-chrome`, `google-chrome-stable`, `chromium`, `chromium-browser`) + `/usr/bin/...`, `/opt/google/chrome/chrome`, `/snap/bin/chromium`; actionable error if missing.
- [ ] Chrome launch: `--app=http://localhost:<port>/host` / `/start`, `--user-data-dir=<data_root>/chrome-profile`, `--no-first-run`, `--no-default-browser-check`.
- [ ] Open logs / open data uses `xdg-open` (files and directories).
- [ ] Tray + hide-to-tray + tray Quit; tray build failure is non-fatal (no tray host); `libayatana-appindicator3` documented.
- [ ] Single instance focuses the existing control center.
- [ ] Autostart registers/removes an XDG `.desktop` entry; docs explain removing it after deleting the AppImage.
- [ ] Updater: AppImage runs (`APPIMAGE` env set) can install updates; non-AppImage runs (`.deb`) report `can_self_update = false` with package upgrade instructions and a disabled install action; busy-party gate, release notes, signature verification, error reporting unchanged.
- [ ] Diagnostics/About: platform + distro label, data root, logs, Chrome path, sidecar path, app/server versions, server status, last error, self-update capability; Linux notices for WebKitGTK/AppIndicator/FFmpeg; AI-authorship disclosure kept.
- [ ] Rust unit tests for sidecar binary name, data-root suffix, Chrome candidate builder; `cargo test` passes on Linux and Windows.

### Linux bundle

- [ ] `desktop/src-tauri/tauri.linux.conf.json` merges targets `["deb", "appimage"]`, icon, resources, `createUpdaterArtifacts`, deb metadata (category/description/maintainer license/depends), AppImage desktop entry/name/icon/categories/terminal=false.
- [ ] Local Linux build produces `SingSong_<version>_amd64.AppImage` (+ `.AppImage.sig`) and `SingSong_<version>_amd64.deb` (+ desktop entry/icon).
- [ ] AppImage launches under Xvfb, control center window opens, sidecar starts, `/api/health` 200 from the bundled sidecar.
- [ ] `.deb` installs cleanly with `dpkg -i`, desktop menu entry + icon present, installed binary launches.
- [ ] Both work without host Python, uv, Node, Rust or FFmpeg installed (WSL host has none of uv/rust/ffmpeg on PATH when running the packaged app).

### Firewall and setup page

- [ ] `singsong/firewall.py` detects `ufw` (`ufw status`) / `firewalld` (`firewall-cmd --state`, `--query-port`) quickly without hanging; generic copyable iptables guidance otherwise.
- [ ] Per-backend commands: `sudo ufw allow 8765/tcp`; `sudo firewall-cmd --permanent --add-port=8765/tcp && sudo firewall-cmd --reload`; fallback `sudo iptables -I INPUT -p tcp --dport 8765 -j ACCEPT`.
- [ ] Additions go through `pkexec` only when available; otherwise structured "needs manual action" result with the exact command, never raising.
- [ ] Windows `netsh` + UAC path unchanged.
- [ ] Python unit tests for ufw, firewalld, missing backend, pkexec failure, Linux platform, Windows unchanged.
- [ ] `/api/setup` includes firewall status (backend, active, allowed, command, auto, guidance); Setup page shows state and a copyable command; `/api/setup` + phone check remain the source of truth.
- [ ] LAN IP detection ignores loopback/link-local; candidate list/QR unchanged on Linux.

### Release workflow and combined manifest

- [ ] Linux build job on `ubuntu-22.04`: version check, Python tests, JS tests, Rust checks, LGPL Linux FFmpeg download, sidecar build, `npm ci && npm run build`, Tauri build with signing secrets producing AppImage + `.sig` + deb.
- [ ] Windows job unchanged in behavior (NSIS + `.sig`), uploads artifacts + a platform manifest fragment.
- [ ] Final publish job downloads both platforms' artifacts, runs `scripts/update-manifest.py merge`, validates both `windows-x86_64` and `linux-x86_64` entries with URLs pointing at the released assets and non-empty signatures, and publishes the release once (`gh release create`, no racing `latest.json`).
- [ ] `latest.json` is a combined manifest with both platform keys, version, notes, pub_date; never one platform overwriting the other.
- [ ] Python unit tests for fragment/merge/validation using fixtures.
- [ ] Workflow fails loudly on sidecar/build/signature/manifest failures (no `continue-on-error`); minimal permissions (`contents: write` only on the publish job).

### Docs and source-run

- [ ] README Linux section: AppImage primary + `.deb`, `chmod +x`, no host Python/FFmpeg, Chrome requirement, tray/AppIndicator note, firewall setup, data path `~/.local/share/SingSongData`, update behavior, uninstall/data retention, AI-authorship kept.
- [ ] `docs/release.md`: Linux artifacts, combined manifest verification, ubuntu-22.04 glibc floor.
- [ ] `docs/cast-setup.md`: Linux Chrome notes.
- [ ] `docs/validation-notes.md`: Linux rows (verified vs unverified).
- [ ] `scripts/install.sh`: POSIX dev setup (checks uv/ffmpeg/Chrome, `uv sync`, launch instructions); Windows scripts untouched.
- [ ] `THIRD_PARTY_NOTICES.md`: Linux FFmpeg, WebKitGTK, AppIndicator/GTK notices.

### Validation matrix

- [ ] `uv run pytest -q` on Linux and Windows; `node --test tests/web/*.test.mjs` on Linux and Windows.
- [ ] `npm run build`, `cargo test`/`cargo check`, sidecar build, AppImage + deb build on Linux — exact output recorded below.
- [ ] Frozen sidecar `/api/health` + bundled `ffmpeg -version`/`ffprobe -version`.
- [ ] AppImage under Xvfb: control center opens, sidecar starts, data root/logs created, Quit leaves no orphan, Open logs/data path works; Chrome app window test on Linux if Chrome is installable in the validation environment.
- [ ] `.deb` clean install/launch/upgrade-guidance check.
- [ ] AppImage update from a real signed GitHub Release: **not run** — v0.1.0 is tagged only after T13 merges; documented as unverified with exact remaining steps.

## Validation evidence

_To be filled during implementation (exact commands and observed output)._
