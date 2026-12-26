# Changelog

## [0.1.1]

- Linux AppImage: external processes started by the control center (`xdg-open`, the Chromium window, the bundled server and `kill`) no longer inherit the AppImage runtime environment (`APPDIR`, `APPIMAGE`, `LD_LIBRARY_PATH`, `LD_PRELOAD`, GTK/GIO/GSettings paths, `GTK_THEME`, and the AppImage entries in `PATH`/`XDG_DATA_DIRS`), which crashed host file managers and dialogs with library version and symbol errors.
- Linux: native Google Chrome and native Chromium now rank above snap Chromium when picking the karaoke window browser.
- Linux: snap Chromium is supported with a snap-writable profile under `~/snap/chromium/common/SingSongData/chrome-profile` instead of failing on the unreachable `~/.local/share` profile.
- Control center diagnostics now report the effective Chrome profile directory.
- Release workflow fixes from the v0.1.0 run: nested artifacts from the platform build jobs are collected before publishing, and the workflow actions run on Node 24.

## [0.1.0]

- Initial private release: local karaoke host, YouTube playback, synced lyrics, two-mic mixing, phone queue, Cast display.
- Windows NSIS installer and Linux AppImage/.deb packages (same features; signed in-app updates on Windows and Linux AppImage, combined multi-platform `latest.json`).
