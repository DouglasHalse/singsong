# Settings dialog

The host page's single settings surface: the **Settings** button in the host header
(`#setup-open`, highlighted while setup is needed) opens `#host-popup` as a two-column dialog —
a category rail on the left, one scrollable pane per category on the right. The mic pill
(`#mic-pill`) opens it straight on **Microphones**; the setup-needed session gate opens it on
**Get started**. Everything that changes behaviour still lives in `config.json` through
`/api/setup` — this dialog only reorganizes the controls.

Implementation: `singsong/web/static/js/host-popup.js` (exports `SETTINGS_TABS`, the view helpers
and `HostPopup`), `singsong/web/static/app.css` (`.popup`, `.settings-nav`, `.settings-card`,
`.check-item`).

## Categories

| Category (`data-tab`) | Pane (`data-pane`) | Contents |
|---|---|---|
| `get-started` | Get started | Shown only while `setup_needed` is true (missing steps or `setup_complete` false). Four-step checklist (`#step-youtube`, `#step-remover`, `#step-mics`, `#step-network`) with a numbered marker that turns into a check when done, a remaining-steps count on the rail item (`#nav-get-started-count`), and `#finish-setup` / `#finish-status`. Step 1 is YouTube Premium with a reactive Google button (`#youtube-signin-step` → `Waiting for Google sign-in…` → `#youtube-step-signed` `Signed in as <email>`; the manual `#youtube-confirm-step` only appears when the payload reports `youtube_verify: false`); step 2 is the vocal remover: `RECOMMENDED` pill `#remover-step-pill`, copy `#remover-step-copy` (“SingSong can create instrumental versions of any song. Requires a one-time ~8 GB download.”), `#remover-step-install` (`Install vocal remover` / `Retry install` / `Install speech model`), `#remover-step-search` (`Use instrumental search instead`), `#remover-step-playback` (`Open Playback`), status/error lines `#remover-step-status` / `#remover-step-error`, and the shared install progress bar (`#remover-step-progress`, `#remover-step-bar`, `#remover-step-fill`, `#remover-step-stage`); the skipped state shows the `#remover-step-warning` disclaimer. Steps 3 and 4 jump to Microphones (`#mic-jump`) and Guests (`#guests-jump`). |
| `playback` | Playback | Backing track (`#backing-options` radios — Vocal remover first and the default, `#state-backing` chip) with the nested `#remover-location` (Local/Remote processing, remote server URL/token, Host processing share block), `#lyrics-source` (Generated lyrics: Qwen3-ASR first and the default, with its inline speech-model download progress note `#lyrics-source-asr-note` and a **Retry download** button `#lyrics-source-asr-retry` shown only after a failed download; LLM refine with its LLM URL/model/test fields; Raw Whisper transcript; and the **Force generated lyrics** checkbox `#lyrics-force`, off by default, and the **web lyrics** checkbox `#lyrics-web`, on by default), `#backing-install`; then the YouTube Premium card (`#youtube-card`, `#state-youtube`, copy + the same reactive control: `#youtube-signin`, `#youtube-signed`, fallback `#youtube-confirm`). Default pane when setup is complete. |
| `microphones` | Microphones | `#mic-intro` (hidden once microphones are saved), `#mic-tab` (permission, Mic 1 / optional Mic 2 selects, test, save), `#mic-live-card` (`#mic-enable`, gain/mute rows, meters) and `#mic-delay-card` **Delay test** (`#mic-delay-run` **Play test tone**, `#mic-delay-status`, `#mic-delay-monitor` `Monitor delay 64 ms (WASAPI)`, `#mic-delay-results` rows `Mic 1` · `187 ms` or `No response`). |
| `guests` | Guests | `#room-join` (room code `#popup-room-code`, guest URL `#popup-guest-url`, QR `#popup-qr`) and `#network-card` (`#state-network`, `#host-select`, `#host-custom`, `#host-save`, `#firewall-open`, `#network-confirm`, firewall status/command) and `#guest-control-card` (`#guest-control-toggle` **Let any guest control the playing song and remove any waiting song** → `PATCH /api/setup { guest_control }`, status line `#guest-control-status`). |
| `display` | Display | **Remote display** (`#remote-display-card`): the address `#display-url` (`info.display_url`, `http://<host>:<port>/display?room=<room_code>`) to open in a TV or another device's browser on the same Wi-Fi, **Copy link** (`#copy-display-url`) and `#display-url-status`. The **Cast display** card (`#step-cast`, Cast receiver App ID, `#cast-save`) stays in the DOM but hidden — Cast is not supported yet; remove the `hidden` attribute to show it again. |
| `appearance` | Appearance | `#theme-card`: the **Theme** picker `#theme-options` with one `label.theme-option` tile per theme (swatch preview + `input[type="radio"][name="theme"]`), values `midnight` (default), `stage-lights`, `neon-arcade`, `green-room`, `vinyl-lounge`; the selected tile carries `is-selected`. Picking a theme PATCHes `/api/setup { theme }`; `#theme-status` only shows a save error. |
| `app` | App | Status (`#app-tab`), Files, Maintenance (`#clear-audio` **Clear audio cache - <size>**, `#clear-prep` **Clear processing cache - <size>**, `#show-diagnostics` — reads **Close diagnostics** while `#diagnostics` is open and hides it again — and `#diagnostics`; the sizes come from `/api/app` `caches.audio` / `caches.prep` and refresh after clearing), Startup (`#autostart-toggle`), About (link to the GitHub repository) + `Quit SingSong` (`#quit-app`). Loaded from `/api/app` when the pane is shown. |

## State rules

- **Get started visibility**: the rail item and pane exist only while `setup_needed` is true. The
  badge shows the missing-step count (`missing.length`) and is hidden when nothing is missing.
- **Opening**: `popup.open()` picks **Get started** when setup is needed and **Playback** otherwise,
  applied again from the first payload (`pendingAuto`); `popup.open("microphones")` selects that
  category directly. Clicking a rail item selects it explicitly.
- **Finishing**: after `POST /api/setup/complete` returns `setup_needed: false`, the Get started
  rail item hides and the dialog switches to **Playback**.
- **Progress without a banner**: the pane has no subtitle or remaining-steps line; the numbered
  markers that turn into checks, the rail badge and the disabled `#finish-setup` show it.
  `#finish-status` also carries a setup-load error.
- **Vocal remover step** (`removerStepView(config, remover)`): done when the remover is usable for
  the configured mode — `backing_mode` is `instrumental_search` (state `search`: warning disclaimer
  + `Install vocal remover`), Remote processing has a saved server URL (`remote`), or the local
  install is ready (`installed`; `Installed in the SingSong data folder.`, shown in
  `#remover-step-status`). A local install only counts when the Qwen3-ASR speech runtime is ready
  too if the config needs it (`qwen_asr` with Local processing, or Host processing) — while the
  runtime is missing the step reads `The Qwen3-ASR speech model is not installed yet.` with an
  `Install speech model` button. `installing` shows the shared install progress (`vocal_remover.install`
  stage/percent, polled like the Playback install box — the progress covers both the environment
  and a speech-only download); `error` shows `Install failed: …` + `Retry install`; `unavailable`
  hides the install button and keeps only the skip; `remote-missing` offers `Open Playback`.
  `Install vocal remover` / `Retry install` / `Install speech model` post to
  `/api/remover/install` (a saved instrumental-search mode is PATCHed back to `vocal_remover`
  first); `Use instrumental search instead` PATCHes `backing_mode: instrumental_search`.
  The server's `missing` list carries `vocal_remover` from the same predicate
  (`remover_step_ready(config, local_available, asr_ready)` in `singsong/setup.py`).
- **Display address**: `display_url` comes from the server (`/api/setup`), derived from the same `advertise_host` / detected IP as `guest_url`, so changing the guest address updates both. The Copy link button copies it with `navigator.clipboard` and reports success/failure in `#display-url-status`.
- **Theme**: `config.theme` (default `midnight`) sets `<html data-theme="…">` through `applyTheme()` in `shared.js` on the host page (boot `/api/room`, then every setup payload) and the phone page (state payload `theme`), and through `display-core.js` on `/display` and the Cast receiver (display snapshot `theme`). The palettes live as `:root[data-theme="…"]` token blocks in `singsong/web/static/app.css` and `cast/receiver/display.css` and mirror the `THEMES` table in `shared.js` (`THEME_IDS` in `display-core.js`). A theme change broadcasts a fresh snapshot so open phone and display pages repaint without reloading; it never re-prepares songs. `setTheme()` paints the choice while the PATCH is in flight and restores the saved theme if the request fails.
- **YouTube auto-verify**: while the dialog is open, `youtube_verify` is true and `youtube_confirmed`
  is false, the popup polls `GET /api/youtube/status` every 2.5 s (`syncYouTubePoll` /
  `refreshYouTubeStatus`). The server asks the SingSong Chrome profile's DevTools endpoint for its
  cookies (`Storage.getCookies`); a `.youtube.com` `LOGIN_INFO` plus `SAPISID` (or a
  `__Secure-1PAPISID` / `__Secure-3PAPISID`) means signed in, then the account is read from
  YouTube's `account/accounts_list` (`accountByline` is the email) and stored as
  `youtube_account_email` / `youtube_account_name` alongside `youtube_confirmed`. Confirming also
  closes the Google/YouTube sign-in window SingSong opened (`close_youtube_signin_window`: the
  host browser's DevTools HTTP endpoint `/json/list` → `/json/close/<id>` for page targets on
  Google/YouTube origins), so the dialog is what's left on screen.
- **Reactive Google button** (`youtubeSignInView`): idle shows **Sign in with Google**; pressing it
  sets `youtubeWaiting` — disabled spinner button `Waiting for Google sign-in…` until the payload
  says confirmed; done hides the controls and copy and shows `#youtube-signed` /
  `#youtube-step-signed` (`✓ Signed in as` + `#youtube-signed-email`, or `Signed in to YouTube` when
  no account details were read). The ghost `I'm signed in` buttons (`#youtube-confirm`,
  `#youtube-confirm-step`) are hidden unless `youtube_verify` is false (source runs); there the
  waiting state is skipped.
- **Collapse on configuration**: YouTube Premium's descriptive copy (`#youtube-copy`,
  `#youtube-step-copy`) hides once `youtube_confirmed`; `#mic-intro` hides once `mic_device_ids` is non-empty and the Microphones
  card chip reads `Done`; `#cast-setup-ref` hides once `cast_app_id` is set; the setup banner is
  empty for a completed setup.
- **Microphone select**: the device list is read when **Enable microphone access** is pressed and
  refreshed on `devicechange` (a mic plugged in, unplugged or moved to another USB port); a pick
  already made in either select survives the re-render. A saved id the browser no longer lists
  stays selected as `Saved microphone — not connected` instead of falling back to `Off`; a pick in
  Mic 2 saves even when Mic 1 has no connected mic, the same device picked twice clears the other
  slot, and the mic test and live mix skip ids that are no longer listed.
- **Live updates**: every PATCH/POST response is the full `/api/setup` payload, re-rendered in
  place (`applyPayload`); the host is notified through `onSetupChange` (§4.5 of
  `docs/host-screen-spec.md` still applies).
- **Delay test** (`#mic-delay-card`): `#mic-delay-run` stays disabled and `#mic-delay-status` reads
  `Enable microphones first.` until the mixer has running channels (Test selected mics / Enable
  microphones). Clicking it (`HostPopup.runDelayTest`) plays 3 short 1 kHz tone bursts out of the
  default output and measures when each microphone hears them on the AudioContext clock:
  `mic-delay.js` (`measureMicDelays`) taps each running channel's source into an AudioWorklet
  (`mic-delay-worklet.js`) that keeps a 1.5 s ring indexed by `currentFrame`; the page grabs the
  slice around every scheduled beep and `detectBurstOffsetMs` finds the leading edge (10 ms sliding
  1 kHz magnitude window, 50 % of peak, minus the ramp half-width), then the median over the beeps
  is shown per mic (`187 ms`, or `No response`). Microphone monitoring is silenced for the run —
  `MicMixer.setMonitorOutput(false)` and, when the server monitors natively (PipeWire/WASAPI),
  `DELETE /api/mics/monitor` first — then restored (`syncNativeMonitor` or the previous output
  gain). A failed DELETE shows `Could not pause microphone monitoring.` without playing anything;
  an unsupported or failed measurement shows `Could not run the delay test.` Restarting the
  microphones clears the results. Pause the song for a clean reading: a playing track at 1 kHz can
  be taken for the tone.
- **Monitor delay line** (`#mic-delay-monitor`): while a native monitor is active the card also shows
  the monitor's own delay — the voice-to-speaker delay you hear while singing, separate from the
  measured speaker-to-mic round trip (which runs through Chrome's audio pipeline on both platforms
  and is roughly platform-independent). `POST /api/mics/monitor` returns `{mode, latency_ms}`:
  `WindowsMicMonitor.latency_ms()` is the sum of the duplex stream's `(input, output)` latencies
  (22 + 27 ms at the 5 ms block = 49 ms on the dev PC), or `in_stream.latency + out_stream.latency
  + TARGET_FILL_SEC` (64 ms) on the two-stream ring fallback; `NativeMicMonitor.latency_ms()` is the
  configured loopback latency (`LOOPBACK_LATENCY_MS`, 10 ms) while a loopback runs. The popup keeps
  `monitorLatencyMs` / `monitorMode` from `syncNativeMonitor` and renders
  `Monitor delay 49 ms (WASAPI)` / `Monitor delay 10 ms (PipeWire)`; a browser-monitor answer or
  `stopNativeMonitor` clears the line (there the browser monitor IS the measured path).

## Layout

- `.popup` is a grid `216px minmax(0, 1fr)` (rail + body), width `min(980px, 94vw)`, height
  `min(86vh, 760px)`; the rail (`.settings-nav`) carries the `SingSong / Settings` title, the
  category buttons (`.nav-item`, active = glass fill + `--ss-line-strong` hairline), and the
  `Close` button pinned to the bottom. Panes scroll inside `.popup-body`.
- Cards (`.settings-card`) are 2.5% white with a hairline and 16px radius, no drop shadow;
  checklist rows (`.check-item`) use a 30px numbered/check marker (`.check-index`).
- At ≤760px the rail becomes a horizontal bar above the pane content (title, scrolling category
  row, Close on the right).
- The dialog keeps the Midnight Minimal tokens; `.backing-option` rows place the radio beside its
  text (`flex-direction: row`, overriding the global column `label` layout).

## Tests

- `tests/web/host-popup.test.mjs` — `removerStepView`, remover/lyrics views, markup helpers, `themeOptionsHtml` picker markup.
- `tests/web/host-popup-dom.test.mjs` — category shell, Get started visibility/count/completion
  hand-off, collapse-on-configured copy, previews, remote/host processing pills.
- `tests/web/layout-guards.test.mjs` — sidebar grid and the ≤760px horizontal rail.
- `tests/web/design-tokens.test.mjs` — core token parity across web, Cast and desktop, plus the theme blocks: every theme overrides the same colour tokens in `app.css` and `display.css`, `THEMES` swatches mirror the stylesheet values, and the light theme switches `color-scheme`.
