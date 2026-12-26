# Changelog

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
