# Third-party notices

SingSong is a private, non-commercial personal project. It bundles and depends on the
following third-party components and services. Each remains under its own license or
terms; nothing below is original SingSong work. Full license texts for the Python and
Rust dependencies are available from their upstream projects and from the lockfiles in
<https://github.com/DouglasHalse/singsong>.

## Bundled binaries

- **FFmpeg and FFprobe** — bundled into the desktop sidecar from BtbN's LGPL builds
  (`ffmpeg-master-latest-win64-lgpl.zip` on Windows, `ffmpeg-master-latest-linux64-lgpl.tar.xz`
  on Linux, from <https://github.com/BtbN/FFmpeg-Builds/releases>; the build helper verifies
  the asset's sha256 against the release's `checksums.sha256`). FFmpeg is Copyright (c) the
  FFmpeg developers and is licensed under the GNU Lesser General Public License, version 2.1
  or later (LGPL-2.1-or-later), with the build scripts/configuration published at
  <https://github.com/BtbN/FFmpeg-Builds>; FFmpeg source is at
  <https://ffmpeg.org/download.html> and <https://github.com/FFmpeg/FFmpeg>. The release
  workflow downloads the LGPL build and the LGPL license text (`LICENSE.txt`) ships inside
  the bundled sidecar's `ffmpeg/` folder; a GPL-enabled FFmpeg build must not be bundled
  without complying with GPL redistribution obligations. FFmpeg is invoked as a separate
  executable; its license text and corresponding source are available from the links
  above and will be provided on request.

## Python dependencies

- **yt-dlp** — Unlicense (<https://github.com/yt-dlp/yt-dlp>).
- **audio-offset-finder** — Apache-2.0 (<https://github.com/bbc/audio-offset-finder>).
- **librosa** — ISC (<https://github.com/librosa/librosa>), with dependencies including
  **NumPy** and **SciPy** (BSD-3-Clause), **Numba** (BSD-2-Clause), **soundfile**
  (BSD-3-Clause), **audioread** (MIT), **click** (BSD-3-Clause).
- **FastAPI** (MIT), **Starlette** (BSD-3-Clause), **Pydantic** (MIT), **uvicorn**
  (BSD-3-Clause), **httpx** (BSD-3-Clause).
- **Segno** — BSD-3-Clause (<https://github.com/heuer/segno>).
- **faster-whisper** — MIT (<https://github.com/SYSTRAN/faster-whisper>), with
  **CTranslate2** (MIT, <https://github.com/OpenNMT/CTranslate2>), **PyAV** (BSD-3-Clause,
  <https://github.com/PyAV-Org/PyAV>), **tokenizers** (Apache-2.0,
  <https://github.com/huggingface/tokenizers>), **huggingface_hub** (Apache-2.0,
  <https://github.com/huggingface/huggingface_hub>) and **hf-xet** (Apache-2.0,
  <https://github.com/huggingface/xet-core>; development installs only — the frozen sidecar excludes it and downloads over plain HTTPS). They run the local vocal-presence check on
  instrumental candidates.
- **Whisper tiny model** — the CTranslate2 conversion of OpenAI's Whisper `tiny` weights
  (`Systran/faster-whisper-tiny` on Hugging Face, MIT; OpenAI Whisper is MIT,
  <https://github.com/openai/whisper>) is downloaded at runtime into the user's data folder
  (`models/`), not redistributed inside SingSong's installers, and runs on CPU only.

## Desktop shell

- **Tauri** and the official Tauri plugins (updater, process, single-instance,
  autostart, tray) — Apache-2.0 / MIT (<https://github.com/tauri-apps/tauri>). The
  WebView2 runtime on Windows is distributed by Microsoft under its own terms.
- **Linux desktop libraries** — the Linux `.deb` declares dependencies on distribution
  packages instead of redistributing them: **WebKitGTK 4.1** and **GTK 3** (LGPL-2.1+,
  <https://webkitgtk.org/>, <https://www.gtk.org/>), **libayatana-appindicator3**
  (LGPL-3.0, <https://github.com/AyatanaIndicators/libayatana-appindicator>) for the tray
  icon, **librsvg2** (LGPL-2.1+, <https://gitlab.gnome.org/GNOME/librsvg>) and **libxdo**
  (MIT, <https://github.com/jordansissel/xdotool>). The AppImage bundles the shared
  libraries needed to run on distributions without those packages; each library remains
  under its own license, and the AppImage format/tooling (AppImageKit, MIT) is used only
  to build the bundle. The optional autostart and single-instance features use the
  desktop environment's XDG autostart and D-Bus session services.
- **Chromium / Google Chrome** — SingSong opens the karaoke host windows in a local
  Chrome installation with a dedicated profile; Chrome is licensed under its own terms
  and is not redistributed with SingSong.
- **Google Cast SDK** — the Cast sender and Custom Web Receiver use Google Cast SDK
  assets and are subject to the Google Cast SDK Additional Developer Terms and Google
  APIs Terms of Service.

## Bundled fonts

- **Inter** and **Inter Tight** — Copyright (c) 2016 The Inter Project Authors
  (<https://github.com/rsms/inter>), licensed under the SIL Open Font License,
  Version 1.1. Latin-subset woff2 files are bundled with the web app
  (`singsong/web/static/fonts/`), the Cast receiver (`cast/receiver/fonts/`) and the
  desktop control center (`desktop/src/fonts/`); the license text ships alongside them
  as `OFL-Inter.txt`.
- **JetBrains Mono** — Copyright 2020 The JetBrains Mono Project Authors
  (<https://github.com/JetBrains/JetBrainsMono>), licensed under the SIL Open Font
  License, Version 1.1; bundled in the same three folders with `OFL-JetBrainsMono.txt`.

## Third-party services and content

- **Better Lyrics API**, **LRCLIB**, **YouTube** — SingSong queries these services at
  runtime under their own terms of service. Their availability, rate limits and content
  are outside the project's control.
- **Lyrics, songs and other media** played through SingSong remain the property of their
  copyright holders and are not distributed with SingSong.

## Responsibility

This is a private, non-commercial personal project. Users are responsible for complying
with the terms of service of any service they connect to and with applicable copyright
law when using the app.
