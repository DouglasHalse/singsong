# Pages — component dependency trees

Each page is an HTML file + one ES module entry; imports are ES module `import` statements or the
`<link>` / `<script>` tags in the HTML. Static mounts: `/static` → `singsong/web/static`,
`/cast-assets` → `cast/receiver`.

## /host — TV host screen (1920×1080 target)

Entry: `singsong/web/host.html`
Dependencies:
- `singsong/web/static/app.css`
- `singsong/web/static/js/host.js`
  - `singsong/web/static/js/shared.js` (esc, TIER_META, PHASE_LABEL, itemStatus)
  - `singsong/web/static/js/player.js` (HostPlayer: YouTube IFrame player + lyric painting)
    - `singsong/web/static/js/clock.js` (PlaybackClock)
    - `singsong/web/static/js/lyrics-view.js` (activeLineIndex, playerVideoId, lyricsMarkup)
      - `singsong/web/static/js/shared.js`
  - `singsong/web/static/js/mic-panel.js` (MicPanel drawer)
    - `singsong/web/static/js/mics.js` (MicMixer, WebAudio gain/monitor)
  - `singsong/web/static/js/cast-sender.js` (CastSender)
    - `/cast-assets/display-core.js` → `cast/receiver/display-core.js`

Render branch: `renderStage(mode, now)` in `host.js` lines 209–228 (lobby / preparing / prompt / player).
Player stage markup is lines 223–227; `#lyrics` is filled by `HostPlayer._paintLyrics` via
`lyricsMarkup()` (`lyrics-view.js` line 27). Shell markup lives in `host.js` lines 21–50.

## / — Guest phone page (390×844 target, `?room=CODE`)

Entry: `singsong/web/index.html`
Dependencies:
- `singsong/web/static/app.css`
- `singsong/web/static/js/guest.js`
  - `singsong/web/static/js/shared.js` (esc, formatDuration, itemStatus, parseSongMetadata)

Markup: static HTML shell in `index.html`; dynamic regions filled by `renderState()` (now strip, queue
list) and `renderResults()` (search results) in `guest.js`, plus the fixed bottom `#confirm-sheet` form.

## /start — Setup wizard (desktop browser page)

Entry: `singsong/web/start.html`
Dependencies:
- `singsong/web/static/app.css`
- `singsong/web/static/js/setup.js`
  - `singsong/web/static/js/mics.js` (MicMixer for mic permission/test meters)
  - `singsong/web/static/js/shared.js` (esc)

Markup: fully static in `start.html`; `setup.js` toggles step states (`.step-state` / `.done`), populates
selects, QR card, room code, and the guest URL in the sticky aside.

## /display — Browser TV display fallback (`?room=CODE`)

Entry: `singsong/web/display.html`
Dependencies:
- `cast/receiver/display.css` (served as `/cast-assets/display.css`)
- `singsong/web/static/js/display.js`
  - `cast/receiver/display-core.js` (displayMarkup, lyricsMarkup, currentLineIndex, isPlaybackStale, structureKey, estimateServerOffset)
    - `cast/receiver/display.css` classes only (markup strings)

## Cast Custom Web Receiver

Entry: `cast/receiver/index.html`
Dependencies:
- `cast/receiver/display.css`
- `cast/receiver/receiver.js`
  - `cast/receiver/display-core.js` (DISPLAY_NAMESPACE, displayMarkup, lyricsMarkup, currentLineIndex, isPlaybackStale, structureKey)
- external: `https://www.gstatic.com/cast/sdk/libs/caf_receiver/v3/cast_receiver_framework.js`

## Desktop control center (Tauri 2, Vite, window 760×660)

Entry: `desktop/index.html`
Dependencies:
- `desktop/src/main.js`
  - `desktop/src/update-logic.js` (canInstallUpdate, formatBytes, progressPercent)
  - `desktop/src/styles.css`
  - `@tauri-apps/api/core` (invoke)
  - `@tauri-apps/api/window`
  - `@tauri-apps/plugin-autostart`
  - `@tauri-apps/plugin-updater`
  - `@tauri-apps/plugin-process`

Markup: fully static in `desktop/index.html`; `main.js` updates status tiles, toasts, update panel and
diagnostics `<pre>`.
