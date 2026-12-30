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
| `get-started` | Get started | Shown only while `setup_needed` is true (missing steps or `setup_complete` false). Three-step checklist (`#step-youtube`, `#step-mics`, `#step-network`) with a numbered marker that turns into a check when done, a remaining-steps count on the rail item (`#nav-get-started-count`), `#setup-banner`, and `#finish-setup` / `#finish-status`. Step 1 confirms YouTube Premium inline (`#youtube-confirm-step`); steps 2 and 3 jump to Microphones (`#mic-jump`) and Guests (`#guests-jump`). |
| `playback` | Playback | Backing track (`#backing-options` radios — Vocal remover first and the default, `#state-backing` chip) with the nested `#remover-location` (Local/Remote processing, remote server URL/token, Host processing share block), `#lyrics-source` (Generated lyrics: Qwen3-ASR first and the default, with its inline speech-model download progress note `#lyrics-source-asr-note` and a **Retry download** button `#lyrics-source-asr-retry` shown only after a failed download; LLM refine with its LLM URL/model/test fields; Raw Whisper transcript; and the **Force generated lyrics** checkbox `#lyrics-force`, off by default, and the **web lyrics** checkbox `#lyrics-web`, on by default), `#backing-install`; then the YouTube Premium card (`#youtube-card`, `#state-youtube`, copy + `Open YouTube` + `#youtube-confirm`). Default pane when setup is complete. |
| `microphones` | Microphones | `#mic-intro` (hidden once microphones are saved), `#mic-tab` (permission, Mic 1 / optional Mic 2 selects, test, save) and `#mic-live-card` (`#mic-enable`, gain/mute rows, meters). |
| `guests` | Guests | `#room-join` (room code `#popup-room-code`, guest URL `#popup-guest-url`, QR `#popup-qr`) and `#network-card` (`#state-network`, `#host-select`, `#host-custom`, `#host-save`, `#firewall-open`, `#network-confirm`, firewall status/command) and `#guest-control-card` (`#guest-control-toggle` **Let any guest skip the playing song and remove any waiting song** → `PATCH /api/setup { guest_control }`, status line `#guest-control-status`). |
| `display` | Display | **Remote display** (`#remote-display-card`): the address `#display-url` (`info.display_url`, `http://<host>:<port>/display?room=<room_code>`) to open in a TV or another device's browser on the same Wi-Fi, **Copy link** (`#copy-display-url`) and `#display-url-status`. The **Cast display** card (`#step-cast`, Cast receiver App ID, `#cast-save`) stays in the DOM but hidden — Cast is not supported yet; remove the `hidden` attribute to show it again. |
| `app` | App | Status (`#app-tab`), Files, Maintenance (`#clear-audio` **Clear audio cache - <size>**, `#clear-prep` **Clear processing cache - <size>**, `#show-diagnostics` — reads **Close diagnostics** while `#diagnostics` is open and hides it again — and `#diagnostics`; the sizes come from `/api/app` `caches.audio` / `caches.prep` and refresh after clearing), Startup (`#autostart-toggle`), About (link to the GitHub repository) + `Quit SingSong` (`#quit-app`). Loaded from `/api/app` when the pane is shown. |

## State rules

- **Get started visibility**: the rail item and pane exist only while `setup_needed` is true. The
  badge shows the missing-step count (`missing.length`) and is hidden when nothing is missing.
- **Opening**: `popup.open()` picks **Get started** when setup is needed and **Playback** otherwise,
  applied again from the first payload (`pendingAuto`); `popup.open("microphones")` selects that
  category directly. Clicking a rail item selects it explicitly.
- **Finishing**: after `POST /api/setup/complete` returns `setup_needed: false`, the Get started
  rail item hides and the dialog switches to **Playback**.
- **Banner**: `setupBannerText(config, missing)` → `Setup steps remaining: <labels>.` while steps
  are missing, `Everything is ready. Press Finish setup.` when only completion is left, and `""`
  once complete (the banner element hides).
- **Display address**: `display_url` comes from the server (`/api/setup`), derived from the same `advertise_host` / detected IP as `guest_url`, so changing the guest address updates both. The Copy link button copies it with `navigator.clipboard` and reports success/failure in `#display-url-status`.
- **Collapse on configuration**: YouTube Premium's descriptive copy (`#youtube-copy`,
  `#youtube-step-copy`) hides and both confirm buttons read `Confirmed` (disabled) once
  `youtube_confirmed`; `#mic-intro` hides once `mic_device_ids` is non-empty and the Microphones
  card chip reads `Done`; `#cast-setup-ref` hides once `cast_app_id` is set; the setup banner is
  empty for a completed setup.
- **Live updates**: every PATCH/POST response is the full `/api/setup` payload, re-rendered in
  place (`applyPayload`); the host is notified through `onSetupChange` (§4.5 of
  `docs/host-screen-spec.md` still applies).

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

- `tests/web/host-popup.test.mjs` — `setupBannerText`, remover/lyrics views, markup helpers.
- `tests/web/host-popup-dom.test.mjs` — category shell, Get started visibility/count/completion
  hand-off, collapse-on-configured copy, previews, remote/host processing pills.
- `tests/web/layout-guards.test.mjs` — sidebar grid and the ≤760px horizontal rail.
