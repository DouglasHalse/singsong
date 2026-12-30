# Host screen consolidation — implementation spec

Status: implementation spec for card **t_6ee02593** (inventory + layout). It is the contract for
**t_f45fa82a** (retire the Control Center and Setup windows, consolidate into the host screen) and
**t_0e97d45a** (automatic update check + header version widget); **t_bf3095da** verifies the result,
captures screenshots and opens the draft PR.

The host screen (`/host`, `singsong/web/host.html` + `static/js/host.js`) becomes the app's main and
only screen. The Tauri Control Center window and the `/start` Setup window are retired; every Control
Center and Setup capability moves onto the host screen or into one **Settings dialog** opened
from the host header. The Settings button is highlighted while setup is needed; a version widget in the
header is highlighted while an update is available (checked automatically).

File references are against `main` at `cd22104` (v0.2.0) unless noted.

---

## 1. Current architecture

| Surface | Where | How it opens | Role |
|---|---|---|---|
| **Control Center** | Tauri `main` window, 760×660 (`desktop/src-tauri/tauri.conf.json`, `desktop/index.html`, `desktop/src/main.js`, `desktop/src/styles.css`, `desktop/src/update-logic.js`) | Shown on every launch (`--hidden` hides it for autostart) | Starts/supervises the bundled Python sidecar (`singsong-server --data-dir <root> --port 8765`), shows Server/Setup/Party tiles, opens the host window (`open_host` → Chrome `--app=http://localhost:8765/host`), opens Setup (`open_setup` → Chrome `--app=http://localhost:8765/start`), updates (Tauri updater plugin), autostart toggle, cache clearing, diagnostics, open data/logs, quit, about. Tray: Open SingSong / Start party / Open setup / Quit SingSong. Single instance focuses `main`. Close hides to tray. |
| **Setup window** | Web page `/start` (`singsong/web/start.html`, `static/js/setup.js`, `static/js/setup-helpers.js`, `static/js/mics.js`) in a dedicated Chrome app window | Control Center "Set up SingSong"/"Open setup", tray "Open setup", host header `Setup` link (`host.js:35`), mic drawer "Change microphones in Setup" (`mic-panel.js:76`), source-run launcher (`singsong/launch.py:44`) | YouTube Premium confirm, mic permission/select/test/save, guest address + firewall + phone confirm, backing track mode, Cast App ID, Finish setup, join info (room, guest URL, QR). |
| **Host screen** | Web page `/host` (`singsong/web/host.html`, `static/js/host.js`, `host-view.js`, `player.js`, `mic-panel.js`, `cast-sender.js`, `shared.js`) in a dedicated Chrome app window (`--app=...`, profile `<data root>/chrome-profile`, `?v=<version>`) | Control Center "Start party"/"Open host window", tray "Start party", `launch.py` when setup is complete | Lobby QR, preparing, no-lyrics prompt, player with synced lyrics, queue rail, session gate ("Start the party / Enable sound & microphones"), header controls (mic pill, Pause/Resume, Skip, Cast display, Setup link, Microphones button → right drawer), toast. |

Window/routing code:

- `desktop/src-tauri/src/lib.rs`: `spawn_server` (611–635), `open_in_chrome` (686–705), `desktop_status`
  (714–804), `open_host`/`open_setup`/`open_data_dir`/`open_logs`/`stop_server`/`start_server`/`quit_app`/
  `clear_cache`/`diagnostics` commands (806–901), builder + plugins + single instance + invoke handler (903–928),
  setup: sidecar spawn, tray menu, `--hidden` (929–993), RunEvent::Exit stops the child (996–1001).
- `singsong/app.py`: `GET /start` (469–472), `GET /host` (474–477), `setup_payload` (109–130), `/api/health`
  (261–267), `/api/room` (269–282), `/api/setup` GET/PATCH (284–316), `/api/setup/complete` (318–328),
  `/api/setup/firewall` (330–338), `require_local` (66–71).
- `singsong/setup.py`: `SetupConfig` (12–19), `missing_setup_steps` (22–30), `SetupStore` (33–74).
- `singsong/launch.py`: `target_path` returns `/host` only when `setup_complete` (43–45).
- `desktop/src-tauri/capabilities/default.json`: window `main`; permissions `core:default`,
  `core:window:allow-hide/show/set-focus`, `updater:default`, `process:allow-restart`, `autostart:default`.
- `desktop/src-tauri/tauri.conf.json`: one window `main` 760×660; updater plugin endpoint
  `https://github.com/DouglasHalse/singsong/releases/latest/download/latest.json`.

---

## 2. Target architecture

**D1 — The host screen is the app's only screen.** The host page stays a Chrome app window opened by the
Tauri shell (`open_in_chrome("/host")`, dedicated profile). Chrome remains required: YouTube Premium
sign-in in an embedded webview is blocked/unsupported and Cast + microphone permission live in that
profile. The host page is served by the sidecar at `http://localhost:8765/host`.

**D2 — The Tauri app becomes a tray-resident shell with no startup window.** Launch flow:
1. Spawn the bundled sidecar (existing `spawn_server`, now with shell-context arguments — §6.4).
2. Start two threads: (a) a **launcher** thread that waits for `GET /api/health` (200, `app == "singsong"`,
   up to 60 s) and then opens the host screen in Chrome (unless `--hidden`); (b) an **exit monitor** that
   treats a clean sidecar exit (code 0) as "quit requested → exit the app", and a non-zero/unknown exit as
   a server failure → show the fallback error window (§7).
3. Tray menu: **`Open SingSong`** (reopens the host screen; also retries after a fallback error) and
   **`Quit SingSong`**. `Start party` and `Open setup` are removed: the host screen *is* the party screen
   and setup lives in its popup.
4. A second launch (single-instance) opens the host screen again instead of focusing a Tauri window.
5. `--hidden` (autostart at login) starts tray-only without opening the host screen.

**D3 — All user-facing controls live on the host screen** (§4): header (Settings button, version widget,
mic pill, Pause/Resume, Skip, Cast display) plus **one modal Settings dialog** with sidebar categories —
**Get started** (only while setup is needed), **Playback**, **Microphones**, **Guests**, **Display**,
**App** (the Control Center's settings/support/quit moves into App so there is still only one dialog).
The dialog is opened from the header **Settings** button (and from the mic pill for the Microphones
category). `docs/settings.md` describes the categorized dialog.

**D4 — The sidecar exposes the few capabilities the web page needs beyond its existing API** (localhost
only, §6): `/api/app`, `/api/youtube/signin`, `/api/youtube/status`, `/api/support/open-folder`, `/api/support/clear-cache`, `/api/support/autostart`,
`/api/support/diagnostics`, `/api/app/quit`, plus derived `setup_needed` on existing payloads. The page is
plain static JS (no Rust IPC); everything works identically in the packaged app (Windows NSIS, Linux
AppImage/.deb) and in a source run (`python -m singsong`).

**D5 — Update check runs in the host page, automatically, without Tauri.** The version widget polls the
public GitHub Releases API from the browser (CORS `*`, verified), compares semantically with the running
version and highlights itself when a newer release exists (§5.2). The action opens the GitHub release
page. The Tauri updater plugin and the signed in-app installer are retired with the Control Center
(§11 explains the regression and the optional follow-up).

**D6 — `/start` is removed.** `singsong/web/start.html` and `static/js/setup.js` are deleted; its UI moves
into the popup (markup ported, ids kept where §4 lists them). The host header's Setup link is replaced by
the Settings button. `launch.py` and the tray never open `/start`; `/host` is opened regardless of setup
state (the host page shows the setup-needed gate variant, §4.4).

**D7 — Design language unchanged: Midnight Minimal** (`.superdesign/design-system.md`). New surfaces use
the existing `--ss-*` tokens: glass panels, 1px hairlines, soft-white primary, desaturated tier hues. Both
"needs attention" highlights (Settings button, version widget) share one `.attention` style based on
`--ss-warn` (§5).

---

## 3. Capability inventory and destinations

Every existing control/indicator in the Control Center and Setup is listed with its destination.
"Popup"/"Settings" always means the single **Settings dialog** (§4.2), categories `Get started` (while setup is needed) / `Playback` / `Microphones` / `Guests` / `Display` / `App`.

### 3.1 Control Center window (`desktop/index.html`, `desktop/src/main.js`, `lib.rs`)

| # | Control / indicator (source) | Destination |
|---|---|---|
| C1 | App version pill `#app-version` (`index.html:15`, `main.js:23`) | Header **version widget** `#version-widget` (default pill `v<version>`), §4.1/§5.2 |
| C2 | "SingSong / Control center" heading (`index.html:12-13`) | Retired — the host screen is the app; its brand (`.brand` + room chip) identifies the app |
| C3 | Server tile `#server-state` "Running · vX" / "Not running" (`index.html:19`, `main.js:25-29`) | Settings → App → **Status** row `Server`: `Running · v<server_version>` (`/api/app`). "Not running" = existing host boot error "Could not reach the SingSong server." (`host.js:388`) |
| C4 | Setup tile `#setup-state` Complete/Needed (`index.html:20`, `main.js:31-33`) | **Settings button highlight** (§5.1) + Get started checklist |
| C5 | Party tile `#party-state` + `#party-sub` waiting count (`index.html:21`, `main.js:35-42`) | Already on the host screen: stage (lobby/preparing/prompt/player), now card, queue rail. Tile retired |
| C6 | Chrome warning `#chrome-warning` (`index.html:24`, `main.js:46-50`; text from `chrome_help`, `lib.rs:270-299`) | **Fallback error window** shown by the Tauri shell when the host window cannot open (Chrome missing/failed), §7; Chrome path + note also shown in Settings → App → Files |
| C7 | Server error `#server-error` (`index.html:25`, `main.js:13-17,51,60-64`; `server_error` from `last_error`) | **Fallback error window** (kind `server`) at launch; mid-run loss = host boot error (existing) |
| C8 | Primary `#primary-action` "Set up SingSong"/"Start party" (`index.html:28`, `main.js:53-56`) | Retired — launching opens the host screen; Settings button opens the dialog; session gate starts the party |
| C9 | "Open host window" `#open-host` (`index.html:29`) | Retired — host is the app; tray `Open SingSong` reopens it |
| C10 | "Open setup" `#open-setup` (`index.html:30`) | Header **Settings** button `#setup-open` → Settings dialog |
| C11 | "Open data folder" (`index.html:33`, `main.js:195`, `lib.rs:816-819`) | Settings → App → Files → `#open-data` (`POST /api/support/open-folder {"kind":"data"}`) |
| C12 | "Open logs" (`index.html:34`, `main.js:196`, `lib.rs:821-824`) | Settings → App → Files → `#open-logs` (`{"kind":"logs"}`) |
| C13 | "Refresh" (`index.html:35`, `main.js:207`) | Retired — host state is SSE-live; Settings → App re-fetches `/api/app` every time it is shown |
| C14 | "Quit SingSong" (`index.html:36`, `main.js:197`, `lib.rs:846-850`) | Settings → App → `#quit-app` (confirm → `POST /api/app/quit`, §6.2) and tray `Quit SingSong` |
| C15 | Updates panel heading + `#update-status` + `#update-notes` (`index.html:39-45`, `main.js:79-106`) | **Version widget** + **update card** `#update-card` (§4.3, §5.2): status line, release notes |
| C16 | `#check-updates` "Check for updates" (`index.html:42`, `main.js:209`) | Update card → `#update-check` "Check now" (§4.3) |
| C17 | `#update-progress` + `#update-progress-bar` (`index.html:46`, `main.js:107-117`) | Retired with the in-app installer (§11) |
| C18 | `#install-update` "Download & install" (`index.html:47`, `main.js:147-189`) | Replaced by update card primary action `#update-action` "Download v<latest>" → opens the GitHub release page in a new tab (§4.3). Signed in-app install retired (§11) |
| C19 | `#update-error` (`index.html:48`, `main.js:85-87,138-144,181-187`) | Silent on the widget; shown only inside the open update card as "Couldn't check for updates." (§5.2) |
| C20 | Auto update check at launch (5 s) and every 6 h (`main.js:211-214`) | Version widget auto-check: 3 s after mount, then every 6 h, plus on `online` (§5.2) |
| C21 | `#autostart-toggle` "Start SingSong at login (minimized to tray)" (`index.html:53`, `main.js:222-236`) | Settings → App → Startup → `#autostart-toggle` (`GET /api/app.autostart`, `POST /api/support/autostart`, §6.2) |
| C22 | `#clear-audio` "Clear audio cache" (`index.html:55`, `main.js:238-246`, `lib.rs:852-864`) | Settings → App → Maintenance → `#clear-audio` (same confirm copy; `POST /api/support/clear-cache {"kind":"audio"}`) |
| C23 | `#clear-prep` "Clear prep cache" (`index.html:56`, `main.js:248-256`) | Settings → App → Maintenance → `#clear-prep` (`{"kind":"prep"}`) |
| C24 | `#show-diagnostics` + `#diagnostics` pre (`index.html:57,59`, `main.js:258-267`, `lib.rs:866-901`) | Settings → App → Maintenance → `#show-diagnostics` + `#diagnostics` (`GET /api/support/diagnostics`) |
| C25 | About paragraph — AI authorship disclosure (`index.html:62-65`) | Settings → App → About (same text verbatim) |
| C26 | Footer `#data-path`, `#chrome-profile-path` (`index.html:67-69`, `main.js:44-45`) | Settings → App → Files (`#app-data-path`, `#app-logs-path`, `#app-chrome-profile`) |
| C27 | Close window → hide to tray (`main.js:216-220`) | Retired — no Control Center window; closing the host window only closes that window, the tray shell and server keep running |
| C28 | Tray menu: `Open SingSong`, `Start party`, `Open setup`, `Quit SingSong`; left click shows main (`lib.rs:940-982`) | Tray menu: `Open SingSong` (open/reopen host window), `Quit SingSong`. `Start party` and `Open setup` retired; left click opens the host window |
| C29 | Single instance focuses `main` (`lib.rs:911-916`) | Single instance opens/reopens the host window (§7) |
| C30 | `--hidden` hides `main` (`lib.rs:987-991`) | `--hidden` skips opening the host window (tray only) (§7) |
| C31 | Sidecar spawn/stop + clean exit (`lib.rs:611-635, 903-1001`) | Kept in the shell, plus context args and exit monitor (§7) |

### 3.2 Setup window (`singsong/web/start.html`, `static/js/setup.js`)

| # | Control / indicator (source) | Destination |
|---|---|---|
| S1 | Header "SingSong / Setup" (`start.html:11-15`) | Settings dialog itself (sidebar categories; no separate page) |
| S2 | Room pill `#setup-room` "Room XXXX" (`start.html:16`, `setup.js:67`) | Host header room chip (already there) + Settings → Guests join info `#popup-room-code` |
| S3 | Banner `#setup-banner` (`start.html:19`, `setup.js:71-75`) | Dropped — the Get started checklist shows progress itself (numbered markers turn into checks, rail badge counts missing steps) |
| S4 | `#step-youtube` header + `#state-youtube` Done/Pending (`start.html:23-26`, `setup.js:32-36,77`) | Get started `#step-youtube` row; YouTube Premium controls live in Settings → Playback (`#youtube-card`, `#state-youtube`, `#youtube-confirm`), with an inline `#youtube-confirm-step` in the guide |
| S5 | YouTube copy (`start.html:28`) | Same card |
| S6 | `Open YouTube` link → https://www.youtube.com, new tab (`start.html:30`) | Reactive **Sign in with Google** button (`#youtube-signin`, `#youtube-signin-step`) → `POST /api/youtube/signin`: the sidecar opens Google's YouTube sign-in page (`accounts.google.com/ServiceLogin?service=youtube…`) as an app-style Chrome window of the SingSong profile (`--app`, `--user-data-dir`); when no Chrome path/profile is known (source run) `started: false` and the page opens the URL with `window.open`. Pressing it sets `youtubeWaiting`: the button stays in place, disabled, with a spinner and `Waiting for Google sign-in…`; the `GET /api/youtube/status` poll flips it to S7 once the profile reports a signed-in session. Errors show in `#youtube-error` / `#youtube-step-error` and release the button. |
| S7 | `#youtube-confirm` "I'm signed in" / "Confirmed" (`start.html:31`, `setup.js:80-81,180-182`) | Confirmed state: the controls and copy are replaced by `#youtube-signed` / `#youtube-step-signed` — `✓ Signed in as <email>` (`#youtube-signed-email`, from `config.youtube_account_email`), or `Signed in to YouTube` when the account lookup came back empty. `#youtube-confirm` / `#youtube-confirm-step` (`I'm signed in` → `PATCH /api/setup {youtube_confirmed:true}`) are hidden unless the payload has `youtube_verify: false` (source runs; see D1) |
| S8 | `#step-mics` header + `#state-mics` Done/Pending (`start.html:35-38`, `setup.js:78`) | Get started `#step-mics` row: `#mic-step-status` ("N microphones saved." / "No microphones saved yet.") + `#mic-jump` button "Set up microphones" → switches to Microphones; the step's done state is the row's check marker (`#state-mics` is the chip on the Microphones card) |
| S9 | Microphone copy (`start.html:40`) | Microphones `#mic-intro` copy (merged with the old drawer copy; hidden once microphones are saved) |
| S10 | `#mic-permission` "Enable microphone access" + errors/status (`start.html:41`, `setup.js:184-196`) | Settings → Microphones `#mic-permission` + `#mic-select-status` / `#mic-select-error` (same messages) |
| S11 | `#mic-controls` Mic 1 `#mic-select-0` / Mic 2 `#mic-select-1` selects (`start.html:42-45`, `setup.js:38-52,107-114`) | Settings → Microphones `.mic-selects` (same ids; shown after permission is granted; saved ids preselected) |
| S12 | `#mic-test` "Test selected mics" (`start.html:46`, `setup.js:198-212`) | Settings → Microphones `#mic-test`; starts the shared host mixer with the selected devices (test = the live rows show meters), same messages |
| S13 | `#mic-save` "Save microphones" (`start.html:47`, `setup.js:214-229`) | Settings → Microphones `#mic-save` → `PATCH /api/setup {mic_device_ids}`; host pill/devices update live (§4.5) |
| S14 | Setup meters `#setup-meter-0/1` (`start.html:49-50`, `setup.js:280-287`) | Settings → Microphones live meter bars `[data-meter="0"]` / `[data-meter="1"]` (one shared `MicMixer`, §5.3) |
| S15 | `#mic-status` / `#mic-error` (`start.html:52-53`) | Split: device selection → `#mic-select-status` / `#mic-select-error`; live mix → `#mic-live-status` / `#mic-live-error` |
| S16 | `#step-network` header + `#state-network` (`start.html:56-59`, `setup.js:79`) | Get started `#step-network` row + Settings → Guests `#network-card` with `#state-network` |
| S17 | Network copy (`start.html:61`) | Same card |
| S18 | `#host-select` Guest address select (`start.html:63`, `setup.js:96-104`) | Same id/behavior in `#step-network` |
| S19 | `#host-custom` custom address input (`start.html:64`) | Same id in `#step-network` |
| S20 | `#host-save` "Use this address" (`start.html:66`, `setup.js:231-239`) | Same id; success message updated: "Guest address updated. The QR code and lobby now use this address." |
| S21 | `#firewall-open` "Open firewall for guests" (`start.html:67`, `setup.js:241-249`) | Same id (`POST /api/setup/firewall`) |
| S22 | `#network-confirm` "I've checked from a phone" / "Checked" (`start.html:68`, `setup.js:82-85,251-253`) | Same id → `PATCH /api/setup {network_confirmed:true}` |
| S23 | `#network-status`, `#firewall-status`, `#firewall-command` + `#firewall-command-text` (`start.html:71-73`) | Same ids inside `#step-network` |
| S24 | `#step-backing` header + `#state-backing` (`start.html:76-79`, `setup.js:154-156`) | Settings → Playback `#step-backing` card + `#state-backing` |
| S25 | Backing copy (`start.html:81`) | Same card |
| S26 | Backing radios `#backing-option-search`/`#backing-search`, `#backing-option-remover`/`#backing-remover` (disabled + `.is-disabled` when unavailable) (`start.html:82-91`, `setup.js:139-152,172-178`) | Same ids in `#step-backing`; `PATCH {backing_mode}` (server requeue behavior unchanged) |
| S27 | `#backing-status` (`start.html:92`, `setup.js:157-169`) | Same id, same four texts |
| S28 | `#step-cast` header + `#state-cast` Configured/Off (`start.html:95-98`, `setup.js:87-89`) | Settings → Display `#step-cast` card + `#state-cast` |
| S29 | Cast copy naming `docs/cast-setup.md` (`start.html:100`) | Same card; copy now says the App ID can be saved in this popup and the host header `Cast display` button appears immediately |
| S30 | `#cast-app-id` input (`start.html:101`, `setup.js:86`) | Same id |
| S31 | `#cast-save` "Save Cast App ID" (`start.html:103`, `setup.js:266-274`) | Same id; status copy: "Cast App ID saved. The Cast display button is now available." / "Cast App ID cleared." — host updates live, no reload (§4.5) |
| S32 | `#cast-status` (`start.html:105`) | Same id |
| S33 | `#finish-setup` "Finish setup" + `#finish-status` (`start.html:108-111`, `setup.js:91-92,255-264`) | Get started footer `.setup-finish`: `#finish-setup` visible while `setup_needed` (disabled while `missing.length > 0`), `#finish-status`. Success copy: "Setup complete." |
| S34 | `#open-tv` "Open TV display" (`start.html:110`, `setup.js:276-278`) | Retired — the host screen is already the party display; `/display` is reachable via `Cast display` |
| S35 | Join info aside: `#room-code`, `#aside-url`, `#aside-qr`, note (`start.html:115-123`, `setup.js:68-70`) | Settings → Guests, `#room-join`: "Join info" block `#popup-room-code`, `#popup-guest-url` (mono), `#popup-qr` (white `.qr-card`, 160 px), same note. (The lobby still shows the full-size QR when idle.) |

### 3.3 Existing host-screen controls

| Control | Destination |
|---|---|
| Session gate `#session-gate` / `#session-start` (`host.js:47-54,104-118`) | Kept; gains a setup-needed variant (§4.4) |
| Mic pill `#mic-pill` (`host.js:31`, `renderMicPill` 164–171) | Kept as live status, becomes a **button** that opens Settings on the Microphones category; pill hidden while no mics are saved |
| `Pause / Resume` `#host-pause`, `Skip` `#host-skip`, `Cast display` `#cast-open` | Unchanged (ids, visibility rules, labels) |
| `Setup` link → `/start?edit=1` (`host.js:35`) | Replaced by the **Setup** button `#setup-open` (+ highlight) |
| `Microphones` button `#mic-open` + right drawer `#mic-drawer` (`host.js:36,55`, `mic-panel.js`) | Replaced by the Settings → Microphones category; drawer and `mic-panel.js` deleted |
| Stage/queue/now-card/toast/lyrics | Unchanged |

---

## 4. Host screen layout

### 4.1 Header (`header.host-top`)

Order, left → right (1920×1080 top bar, 68 px, unchanged paddings):

```
[SingSong • K7QP]  [join hint ................]  [Mics 1 + 2 live] [Pause / Resume] [Skip] [Cast display] [Settings] [v0.2.0]
```

```html
<header class="host-top">
  <div class="brand">SingSong <span class="room-chip" id="room-chip"></span></div>
  <div class="join-hint" id="join-hint"></div>
  <div class="top-actions">
    <button class="mic-pill off" id="mic-pill" type="button" hidden><i></i><span id="mic-pill-text"></span></button>
    <button class="btn ghost" id="host-pause" hidden>Pause / Resume</button>
    <button class="btn ghost" id="host-skip" hidden>Skip</button>
    <button class="btn ghost" id="cast-open" hidden>Cast display</button>
    <button class="btn ghost" id="setup-open" type="button" aria-haspopup="dialog"
            aria-controls="host-popup" aria-expanded="false">Settings</button>
    <span class="version-wrap">
      <button class="version-widget" id="version-widget" type="button" aria-haspopup="dialog"
              aria-expanded="false" title="SingSong version">v—</button>
      <!-- update-widget.js renders #update-card here (hidden until the widget is clicked) -->
    </span>
  </div>
</header>
```

- `#setup-open` — the **only** Settings entry point in the header; text label `Settings`; clicking opens
  `#host-popup` on Get started when setup is needed and on Playback otherwise. `aria-expanded` reflects the popup state.
- `#version-widget` — rightmost; pill styled like a host-top button with mono text
  (`font-family: var(--ss-font-mono)`, `padding: 13px 17px`, `font-size: clamp(0.84rem, 0.84vw, 1rem)`,
  `border-radius: var(--ss-radius-pill)`, `color: var(--ss-muted)`, `background: var(--ss-glass)`,
  `border: 1px solid var(--ss-line)`). Text: `v<current>` (e.g. `v0.2.0`), or `v—` before the version is
  known. Click toggles the update card (§4.3). Highlight when an update is available (§5.2).
- `#mic-pill` — now a `<button class="mic-pill">`; clicking opens the dialog on the Microphones category.
  Same text rules as today (`Mic 1` / `Mics 1 + 2`, `… live` when active; `.off` when not active).
- `#mic-open` (Microphones button) and the `<a … href="/start?edit=1">Setup</a>` link are removed.

### 4.2 The Settings dialog (`#host-popup`)

> Redesigned into categorized **Settings** (sidebar rail + one pane per category). `docs/settings.md`
> is the authoritative description of the categories, state rules, collapse rules, layout and tests;
> this section is the condensed contract.

**Trigger affordance:** the header **Settings** button (`#setup-open`) — highlighted when setup is
needed (§5.1). Secondary entries into the same dialog: the mic pill `#mic-pill` (Microphones
category), the setup-needed session gate button (§4.4, opens on Get started), and `#mic-jump` /
`#guests-jump` inside the Get started checklist.

**Shell:** one centered modal over a dimmed blurred backdrop, `.popup-backdrop` (fixed inset 0,
z-index 40, `rgba(3,5,10,0.65)` + `blur(6px)`, `fade-in` 0.22 s) containing
`.popup.settings-popup` (raised glass L2: `--ss-glass-strong`, `backdrop-filter: blur(22px)`, 1px
`--ss-line-strong`, `border-radius: 22px`, shadow `0 24px 70px rgba(0,0,0,0.55)`, width
`min(980px, 94vw)`, height `min(86vh, 760px)`, grid `216px minmax(0, 1fr)` — `.settings-nav`
category rail + scrollable `.popup-body`; `popup-in` fade + 12 px rise 0.22 s). Closes on
`#popup-close` (bottom of the rail), Escape, or a click on the backdrop outside `.popup`; focus moves
into the dialog and returns to the trigger on close. Opening never resets the host stage or playback.
At ≤760px the rail collapses into a horizontal top bar.

```html
<div class="popup-backdrop" id="host-popup" hidden>
  <section class="popup settings-popup" role="dialog" aria-modal="true" aria-label="Settings">
    <aside class="settings-nav">
      <div class="settings-brand"><div class="eyebrow">SingSong</div><div class="settings-title">Settings</div></div>
      <nav class="settings-tabs" role="tablist" aria-orientation="vertical">
        <button class="nav-item tab" role="tab" data-tab="get-started" aria-selected="false" hidden>Get started <span class="nav-count" id="nav-get-started-count" hidden></span></button>
        <button class="nav-item tab" role="tab" data-tab="playback" aria-selected="true">Playback</button>
        <button class="nav-item tab" role="tab" data-tab="microphones" aria-selected="false">Microphones</button>
        <button class="nav-item tab" role="tab" data-tab="guests" aria-selected="false">Guests</button>
        <button class="nav-item tab" role="tab" data-tab="display" aria-selected="false">Display</button>
        <button class="nav-item tab" role="tab" data-tab="app" aria-selected="false">App</button>
      </nav>
      <button class="btn ghost tiny settings-close" id="popup-close" type="button">Close</button>
    </aside>
    <div class="popup-body">
      <section class="tab-pane" id="pane-get-started" data-pane="get-started" hidden>…</section>
      <section class="tab-pane" id="pane-playback" data-pane="playback">…</section>
      <section class="tab-pane" id="pane-microphones" data-pane="microphones" hidden>…</section>
      <section class="tab-pane" id="pane-guests" data-pane="guests" hidden>…</section>
      <section class="tab-pane" id="pane-display" data-pane="display" hidden>…</section>
      <section class="tab-pane" id="pane-app" data-pane="app" hidden>…</section>
    </div>
  </section>
</div>
```

Only the selected pane is visible (`.tab-pane[hidden]`); each pane has a `.pane-head` (eyebrow + h2)
and `.settings-card` groups with `.card-head` titles and `.step-state` chips. Typography inside the
dialog: pane `h2` 1.6rem, card `h3` 1.05rem, body copy `.small` 0.92rem line 1.5, labels 0.82rem,
buttons per `.btn` (`min-height: 44px`).

**Get started** (default when setup is needed; the rail item and pane exist only while
`setup_needed` is true):

1. `.pane-head` (`First run` / `Get started`) — no subtitle or remaining-steps banner; the checklist
   rows and the rail badge show progress.
2. `.check-list` of `.check-item` rows (`#step-youtube`, `#step-remover`, `#step-mics`, `#step-network`) with a
   numbered `.check-index` that becomes a ✓ in `--ss-ok` when the step is done:
   - YouTube Premium — copy (`#youtube-step-copy`, hidden once confirmed), reactive
     `#youtube-signin-step` (`Sign in with Google` → disabled spinner `Waiting for Google sign-in…`),
     then `#youtube-step-signed` (`✓ Signed in as <email>` / `Signed in to YouTube`); ghost
     `#youtube-confirm-step` `I'm signed in` only when `youtube_verify` is false; `#youtube-step-error`.
   - Vocal remover — `RECOMMENDED` pill (`#remover-step-pill`), `#remover-step-copy` "SingSong can
     create instrumental versions of any song. Requires a one-time ~8 GB download.", the
     instrumental-search disclaimer `#remover-step-warning` (shown when `backing_mode` is
     `instrumental_search`), `#remover-step-status` / `#remover-step-error`, `#remover-step-install`,
     `#remover-step-search` (`Use instrumental search instead` → `backing_mode: instrumental_search`),
     `#remover-step-playback` (`Open Playback`), and the shared install progress block
     (`#remover-step-progress` / `#remover-step-stage`). States and copy: `docs/settings.md`
     "State rules" (`removerStepView`).
   - Microphones — `#mic-step-status` ("N microphones saved." / "No microphones saved yet."),
     `#mic-jump` `Set up microphones` → select the Microphones pane.
   - Phones and network — `#guests-jump` `Open guests` → select the Guests pane (the QR, guest
     address, firewall and `#network-confirm` live there).
3. `.setup-finish`: `#finish-setup` `Finish setup` (visible while `setup_needed`, disabled while
   `missing` is non-empty → `POST /api/setup/complete`; success hides the category and switches the
   dialog to Playback) and `#finish-status`.

**Playback** (default when setup is complete):

1. `.pane-head` (`Karaoke` / `Playback`).
2. `#step-backing.settings-card` — `#state-backing` chip; `.backing-options` with
   `#backing-option-search`/`#backing-search` and `#backing-option-remover`/`#backing-remover`
   (labels/copy as `start.html:82-91`, radio rows lay the input beside the text); `#backing-status`;
   `#remover-location` (Local/Remote processing, remote fields + status pill, Host processing share
   block); `#lyrics-source` (Generated lyrics + LLM fields, Save/Test, warning); `#backing-install`
   (`#backing-install-btn`, progress).
3. `#youtube-card.settings-card` — `#state-youtube` chip, `#youtube-copy` (hidden once confirmed),
   same reactive control as the Get started step (`#youtube-signin`, `#youtube-signed` with
   `#youtube-signed-email`, `#youtube-error`) and the ghost `#youtube-confirm` when `youtube_verify`
   is false.

**Microphones** (one shared `MicMixer` for test and live, §5.3):

1. `.pane-head` (`Audio` / `Microphones`), `#mic-intro` (intro copy; hidden once microphones are
   saved).
2. `#mic-tab.settings-card` — `#state-mics` chip; `#mic-permission` `Enable microphone access`;
   `#mic-select-status` ("Choose Mic 1 and optional Mic 2, then test the selected mics." / "No
   microphone inputs were found." / saved-count text before permission is granted);
   `.mic-selects[hidden until enumerated]` with `Mic 1` `#mic-select-0` and `Mic 2 (optional)`
   `#mic-select-1`, `#mic-test` `Test selected mics`, `#mic-save` `Save microphones`;
   `#mic-select-error`. Messages as today: "Choose a microphone for Mic 1." / "Could not start the
   selected microphones." / "Microphones saved." / "Testing — speak into each mic and watch its
   meter."
3. `#mic-live-card.settings-card` — `#mic-enable` (`Enable microphones` / `Restart microphones`);
   one `.mic-row` per configured mic (`Mic 1`; `Mic 2` only when two are saved) with
   `input[type=range][data-gain="i"]` (min 0, max 1.5, step 0.05, value 1),
   `input[type=checkbox][data-mute="i"]` `Mute`, `.meter > span[data-meter="i"]`; `#mic-live-status`
   ("Microphones active (N)." / "Not started for this session."), `#mic-live-error`.

**Guests**:

1. `.pane-head` (`Room` / `Guests`).
2. `#room-join.settings-card` — **join info** `.popup-join`: `Room` `#popup-room-code`, `Guest URL`
   `#popup-guest-url` (mono, `#ss-accent-2`), white QR card `#popup-qr` (160 px wide,
   `border-radius: 16px`, `padding: 10px`), note `The QR updates when the guest address changes.
   Phones must be on the same Wi-Fi as this PC.`
3. `#network-card.settings-card` — `#state-network` chip; copy; `.setup-network` with
   `Guest address` `#host-select`, `Custom address (optional)` `#host-custom`, and `.step-actions`:
   `#host-save` `Use this address`, `#firewall-open` `Open firewall for guests`,
   `#network-confirm` (`I've checked from a phone` / `Checked`, disabled when done);
   `#network-status`, `#firewall-status`, `#firewall-command`
   (`Firewall command: <code id="firewall-command-text">`).

**Display**:

1. `.pane-head` (`Output` / `Display`).
2. `#remote-display-card.settings-card` — **Remote display** card: copy "Open this address in
   the browser of a TV or another device on the same Wi-Fi. It shows the lobby QR, queue, and
   lyrics; audio and microphones stay on this device."; `.display-url-row` with
   `<code id="display-url">` (`display_url` from `/api/setup`,
   `http://<host>:<port>/display?room=<room_code>`) and `#copy-display-url` `Copy link` → copies
   the address and writes the result to `#display-url-status`.
3. `#step-cast.settings-card` (hidden for now — Cast is not supported yet; the card and its
   handlers stay in the DOM, the `hidden` attribute keeps it off screen) — `#state-cast`
   (`Configured` / `Off`); copy "Cast the lobby QR,
   queue, and lyrics to a Chromecast. Audio stays on this laptop."; `#cast-setup-ref` (setup
   instructions reference, hidden once configured); `Cast receiver App ID` `#cast-app-id`;
   `#cast-save` `Save Cast App ID`; `#cast-status`.

**App** (the retired Control Center's settings/support surface; loaded from `GET /api/app` each
time the pane is shown):

1. `.pane-head` (`SingSong` / `App`).
2. `#app-tab.settings-card` **Status** `.app-status` rows: `Server` → `#app-server`
   (`Running · v<server_version>`); `App` → `#app-version` (`v<app_version>`); `Platform` →
   `#app-platform` (`Windows`, or `Linux (Ubuntu 24.04.3 LTS)` from `platform` + `os_name`).
3. `#app-files.settings-card` **Files** rows: `Data folder` `#app-data-path` + `#open-data` `Open
   data folder`; `Logs` `#app-logs-path` + `#open-logs` `Open logs`; `Chrome` `#app-chrome-path`;
   `Chrome profile` `#app-chrome-profile` + `#app-chrome-note` (`.small.muted`, shown when
   `chrome_note` is set).
4. `#app-maintenance.settings-card` **Maintenance** `.step-actions`: `#clear-audio` `Clear audio
   cache` (confirm text unchanged: "Delete the cached analysis audio? Songs will analyze again when
   needed."), `#clear-prep` `Clear prep cache` ("Delete prepared-song results? Queued songs will be
   prepared again."), `#show-diagnostics` `Show diagnostics`; `<pre id="diagnostics" hidden>`.
5. `#app-startup.settings-card` **Startup** `label.check-row`: `<input type="checkbox"
   id="autostart-toggle"> Start SingSong at login (minimized to tray)`; `#autostart-hint.small.muted`
   when `autostart.supported` is false: "Start at login is only available in the installed desktop
   app." (checkbox disabled in that case).
6. `#app-about.settings-card` **About** `.about` — the AI-authorship paragraph from
   `desktop/index.html:62-65`, verbatim (including `THIRD_PARTY_NOTICES.md` reference); `#quit-app`
   `Quit SingSong` → `window.confirm("Quit SingSong? The party server will stop.")` →
   `POST /api/app/quit`; on success set the overlay text to "SingSong has quit — you can close this
   window." over the stage (the page will lose its server moments later). `#app-error`.

### 4.3 Update card (`#update-card`)

Anchored popover for the version widget — not a modal: `position: absolute; top: calc(100% + 8px);
right: 0;` inside a `position: relative` wrapper around `#version-widget` (`.version-wrap`), width 380 px,
`--ss-glass-strong` + blur(22px), 1px `--ss-line-strong`, 16 px radius, `0 24px 70px rgba(0,0,0,0.55)`,
`padding: 16px 18px`, flex column gap 10px. Opened by clicking `#version-widget`; closes on outside click,
Escape, or a second click. Contents:

- `#update-title` — bold title line from the state (§5.2), e.g. `Update available: v0.3.0` /
  `SingSong v0.2.0 is up to date.` / `Couldn't check for updates.` / `Checking for updates…`.
- `#update-meta.small.muted` — secondary line: `Checked <HH:MM>` after a successful check, current label
  otherwise.
- `#update-notes.update-notes` — release notes, `white-space: pre-wrap`, `max-height: 200px`,
  `overflow-y: auto`, `esc()`-escaped plain text (never rendered as HTML/markdown); hidden when empty.
- actions row: `#update-check.btn.ghost` `Check now` (disabled while checking) and
  `#update-action.btn.primary` `Download v<latest>` (only in the `available` state; opens `release_url`
  via `window.open(url, "_blank", "noopener")`).

### 4.4 Session gate variants (`#session-gate`)

The gate stays the first-click audio/mic unlock. Text/state depends on `setup_needed`:

- **`setup_needed === true`** (at boot, or when it flips while the gate is still up): eyebrow `SingSong
  host`, h2 `Set up SingSong`, copy "Confirm YouTube Premium, install the vocal remover, choose your
  microphones, and check that phones can join on the same Wi-Fi.", button `#session-start` label
  `Open setup`. Clicking opens the Settings dialog on Get started; the gate stays (it does not set
  `sessionStarted`).
- **`setup_needed === false`**: unchanged today's copy — h2 `Start the party`, "One click unlocks audio
  playback and starts the saved microphones for this session.", button `Enable sound & microphones`;
  clicking runs the existing `startSession()` (dismisses gate, enables the saved mics, starts playback
  reporting + wake lock).

If setup needed → done while the gate is visible (e.g. user finished setup through the popup), the gate
re-renders to the start variant. If mics fail to start on `startSession()`, keep the existing toast
(`Microphones need attention — open Microphones.`).

### 4.5 Live state propagation (no reloads)

Popup PATCH/POST responses are the full `/api/setup` payload (`config`, `missing`, `setup_needed`,
`guest_url`, `qr_svg`, `display_url`, `room_code`, `firewall`, `vocal_remover`, `detected_ip`, `candidate_ips`). The popup
re-renders from it and reports changes to the host:

- `setup_needed` → update the Settings button highlight and the gate variant.
- `config.mic_device_ids` → `roomInfo.mic_device_ids`, mic pill count, Microphones pane live rows.
- `config.cast_app_id` → `roomInfo.cast_app_id`: when set and no `CastSender` exists, create it and show
  `#cast-open` (same logic as `boot()`); when cleared, hide `#cast-open` and disconnect if connected.
- `guest_url` / `qr_svg` / `room_code` → update `roomInfo`, `#join-hint` text (URL without scheme), the
  Guests join block, and if the stage is showing the lobby, re-render the lobby so the QR/URL reflect the
  new address.
- Saving microphones while the mixer is running restarts it with the saved devices (§5.3).

---

## 5. State rules

### 5.1 "Setup is needed"

**Exact condition** (server-derived, single source of truth):

```
setup_needed = (not config.setup_complete)
               or bool(missing_setup_steps(config, remover_ready=...))

missing_setup_steps(config, *, remover_ready):
  "youtube"        if not config.youtube_confirmed
  "vocal_remover"  if not remover_ready
  "microphones"    if config.mic_device_ids == []
  "network"        if not config.network_confirmed

remover_step_ready(config, local_available, asr_ready):
  True  if config.backing_mode == "instrumental_search"
  config.remover_remote_url  if config.remover_location == "remote"
  False if not local_available
  asr_ready  if asr_required(config)   # qwen_asr + Local processing, or Host processing
  True  otherwise
```

Equivalently, setup is **not** needed iff `config.setup_complete is True` **and**
`youtube_confirmed is True` **and** the vocal remover step is ready **and**
`len(mic_device_ids) >= 1` **and** `network_confirmed is True`.

- Implemented as `setup_needed(config, *, remover_ready=False) -> bool` and
  `remover_step_ready(...)` in `singsong/setup.py`; `app.py` supplies `local_available` /
  `asr_ready` from the local remover status.
- Included in `GET /api/health` (`setup_needed`), `GET /api/room` (`setup_needed`, plus
  `server_version`), and the `/api/setup` payload (GET, PATCH, complete).
- `cast_app_id` and `advertise_host` do **not** by themselves make setup needed; `backing_mode`
  only through the vocal remover step (instrumental search satisfies it). Note the
  server already resets `network_confirmed = false` when `advertise_host` changes via PATCH
  (`app.py:296-303`); that makes `network` missing again → `setup_needed` becomes true until
  `network_confirmed` is confirmed again (highlight returns without a restart; no extra server change).
- **Not** part of the condition (documented so nobody guesses): browser microphone permission (not
  persisted server-side), whether saved devices are currently plugged in, Chrome presence, server
  running, Cast configuration.

**No banner or subtitle** in the Get started pane: the checklist itself carries progress — each
row's numbered `.check-index` turns into a ✓ when done, the rail item's `#nav-get-started-count`
counts the missing steps, and `#finish-setup` stays disabled while `missing.length > 0`. When
`setup_complete && missing.length === 0` the category disappears from the sidebar (the dialog
switches to Playback).

**Host screen behaviour:** `let setupNeeded = Boolean(roomInfo.setup_needed)` in `host.js`:
- `applySetupNeeded()` toggles `.attention` on `#setup-open`, sets `data-setup-needed="true|false"` and
  `title` (`Setup needed` when true, `""` when false), and switches the gate variant (§4.4).
- Sources of updates: boot value from `/api/room`; every popup PATCH/POST response
  (`payload.setup_needed`); a `GET /api/health` poll every 5 s (compare `setup_needed`, apply only on
  change; ignore request failures). Completing setup (`POST /api/setup/complete`) or re-confirming a step
  clears the highlight immediately from the PATCH/POST response — no restart.

**Visual highlight** (shared `.attention` treatment, used here and by the version widget):

```css
.host-top .btn.attention,
.version-widget.attention {
  color: var(--ss-warn);
  background: rgba(214, 195, 139, 0.10);
  border-color: color-mix(in srgb, var(--ss-warn) 45%, transparent);
}
.host-top .btn.attention:hover,
.version-widget.attention:hover { color: var(--ss-text); }
.host-top .btn.attention::before,
.version-widget.attention::before {
  content: "";
  flex: 0 0 auto;
  width: 8px;
  height: 8px;
  border-radius: var(--ss-radius-pill);
  background: var(--ss-warn);
  box-shadow: 0 0 18px rgba(214, 195, 139, 0.5);
}
.host-top .btn.attention::before { margin-right: 9px; }
.version-widget.attention::before { margin-right: 8px; }
```

So the Settings button reads `● Settings` with the desaturated warn tint + dot, and returns to the normal ghost
look when setup is complete. No animation is required (Midnight Minimal: nothing bounces); the highlight
must survive `prefers-reduced-motion`.

### 5.2 Version widget and update states

**Data sources**
- `current`: `roomInfo.server_version` from `GET /api/room` (falls back to `/api/health.server_version`,
  then the `?v=` URL parameter that the shell appends). `singsong.__version__` is the single version
  source and equals the desktop app version in every release (`scripts/check-version.py`).
- `latest`: `GET https://api.github.com/repos/DouglasHalse/singsong/releases/latest` with headers
  `{ "Accept": "application/vnd.github+json" }`, no `Authorization`, no token. Public endpoint CORS
  `Access-Control-Allow-Origin: *` (verified). Response fields used: `tag_name` (strip leading `v`),
  `body` (release notes), `html_url` (release page), `published_at`, `draft`/`prerelease` (ignore if
  either is true). Rate limit without a token is 60 req/h per IP — far above 1 + manual checks.
- Version comparison: `compareVersions(a, b)` follows semver precedence: dot-separated numeric cores
  (`v` prefix stripped, missing parts 0, non-numeric parts 0), then a `-prerelease` suffix compared by
  its dot-separated identifiers (numeric numerically, numeric below alphanumeric, fewer identifiers
  below more) so a prerelease sorts below its release (`0.6.0-rc.2 < 0.6.0`); `+build` metadata is
  ignored. Returns -1/0/1; an unparseable version never counts as newer.

**Schedule** (owned by `update-widget.js`, never blocking render)
- First check 3 s after the widget mounts (`setTimeout`), skipped while `current` is unknown.
- Then every 6 h (`setInterval`).
- On `window` `online` when the last check failed or is older than 6 h.
- Manual: `#update-check` "Check now" always allowed (ignored while a check is in flight).
- Fetch timeout 8 s (`AbortController`). Every failure (offline, DNS, TLS, non-200, 403 rate-limit,
  invalid JSON, `parseRelease` returns null) is swallowed silently: no dialog, no toast, no
  `console.error`; the widget state becomes `error` (see table).

**State table** (`status` ∈ `idle | checking | ok | error`, `release` = last successful parse):

| Level | When | Version widget (`#version-widget`) | Update card (`#update-card`) |
|---|---|---|---|
| `unknown` | no successful check yet (idle), or last check failed and no prior `release` | `v<current>` (or `v—`), normal muted pill, no `.attention` | title `Couldn't check for updates.`; `#update-check` enabled; no action button |
| `checking` | a check is in flight | unchanged pill, no `.attention` | title `Checking for updates…`; `#update-check` disabled |
| `up_to_date` | last check ok and `compareVersions(latest, current) <= 0` | `v<current>`, normal muted pill, no `.attention` | title `SingSong v<current> is up to date.`; meta `Checked <HH:MM>`; `#update-check` |
| `available` | last check ok and `compareVersions(latest, current) > 0` | `v<current>` with `.attention` (warn tint + 8 px dot) and `title="Update v<latest> available"`, `data-update-available="true"` | title `Update available: v<latest>`; meta `Checked <HH:MM>`; `#update-notes` notes; primary `#update-action` `Download v<latest>` → opens `release_url` in a new tab; `#update-check` |

Failure rules: a failed check after `available` keeps `available` (never downgrade an announced update);
a failed check after `up_to_date`/`unknown` goes to `unknown` (no highlight). `available` is the only
level that highlights anything. Highlight clears only when a later successful check reports the latest
release is not newer (or the app is updated to it).

**Module contract** (`singsong/web/static/js/update-widget.js`, new; unit-tested in
`tests/web/update-widget.test.mjs` with `node --test`, pure parts exported):

```js
export function compareVersions(a, b)            // → -1 | 0 | 1 (unparseable → 0)
export function parseRelease(payload)            // → { version, notes, url, publishedAt } | null
export function updateView({ status, current, release, checkedAt }) // → {
                                                 //   level, highlight, pillLabel, title, meta,
                                                 //   notes, actionLabel, actionUrl }
export async function checkLatestRelease({ current, fetchImpl = fetch, timeoutMs = 8000 })
                                                 // → { status: "ok" | "error", release: {...} | null }  (never throws)
export function mountVersionWidget(root, { current, fetchImpl, checkDelayMs = 3000,
                                            intervalMs = 6 * 3600 * 1000 } = {})
                                                 // renders the pill into #version-widget, creates/binds #update-card,
                                                 // returns { checkNow, destroy, getState }
```

`host.js` mounts it once after boot: `const health = roomInfo.server_version; mountVersionWidget($("#version-widget"), { current: roomInfo.server_version });`

### 5.3 Microphone state model (one mixer)

The host page owns **one** `MicMixer` instance (created inside the popup module) for both testing and
live mixing:

- `Idle`: no channels. `#mic-enable` label `Enable microphones`; status `Not started for this session.`
- `Test`: `#mic-test` starts the mixer with the two selected (possibly unsaved) device ids; channels flow
  to the output and feed the meters; status `Testing — speak into each mic and watch its meter.`
- `Live`: `#mic-enable` (or the session gate's `startSession()`) starts the saved devices; status
  `Microphones active (N).`; the host mic pill reflects live/active (`Mic 1` / `Mics 1 + 2` + ` live`).
- `Save` (`#mic-save`): `PATCH /api/setup {mic_device_ids:[…]}`, requires Mic 1; on success the saved
  list updates everywhere; if the mixer was running, restart it with the saved devices (so a test
  selection becomes the live selection) and mark active.
- Gain sliders and mute checkboxes apply to the running mixer channels; they are inert while no mixer is
  running (same as today's `mic-panel.js:85-98`). Meters animate whenever the mixer has channels.
- Errors: `#mic-select-error` for permission/selection/test/save failures; `#mic-live-error` for
  enable/restart failures (`Could not start microphones. Check browser permission or reconnect the USB
  mics.`).

---

## 6. Backend contract (`singsong/`)

### 6.1 Derived fields on existing endpoints

- `GET /api/health` → add `"setup_needed": bool`. (Still open, not local-only; existing keys unchanged.)
- `GET /api/room` → add `"setup_needed": bool` and `"server_version": __version__`.
- `/api/setup` payload (GET/PATCH/complete) → add `"setup_needed": bool`. Everything else unchanged.

### 6.2 New endpoints

All new endpoints call `require_local(request)` (403 for non-local). JSON bodies are pydantic models in
`app.py` (like `SetupUpdate`).

| Endpoint | Request | Response | Behaviour |
|---|---|---|---|
| `GET /api/app` | — | `{app_version, platform, os_name, desktop_shell, data_dir, logs_dir, chrome_path, chrome_note, chrome_profile, autostart: {supported, enabled}}` | `app_version` = `__version__`; `platform` is `Windows`, `Linux` or `macOS`; `os_name` = Linux `PRETTY_NAME` (else null); `desktop_shell` = true when spawned by the Tauri shell; `data_dir`/`logs_dir` from `Settings`; `chrome_*` from shell context (null when absent); `autostart` from the autostart manager |
| `POST /api/youtube/signin` | — | `{started: bool, url}` | Opens Google's YouTube sign-in page (`YOUTUBE_SIGNIN_URL`: `accounts.google.com/ServiceLogin?service=youtube&continue=https://www.youtube.com/`) in an app-style Chrome window of the SingSong profile (`open_chrome_window`: `--app=<url> --user-data-dir=<profile> --disable-blink-features=AutomationControlled --test-type --no-first-run --no-default-browser-check`, detached). `started: false` when the sidecar has no Chrome path/profile (source run) or Chrome failed to start — the page then opens `url` itself (`window.open`) |
| `GET /api/youtube/status` | — | `/api/setup` payload (includes `config.youtube_account_email` / `youtube_account_name` and `youtube_verify`) | Verifies the YouTube sign-in against the running SingSong Chrome profile: `devtools_cookies` (`DevToolsActivePort` → browser DevTools WebSocket → `Storage.getCookies`), `youtube_cookies_signed_in` (`.youtube.com` `LOGIN_INFO` + a SAPISID cookie), then `innertube_account` (`account/accounts_list` with SAPISIDHASH authorization; `accountByline` is the email). When signed in and not yet confirmed, sets `youtube_confirmed`, `youtube_account_email`, `youtube_account_name` on the setup store first (account fields empty when the lookup fails) and calls the window closer (`close_youtube_signin_window`: DevTools HTTP `/json/list` → `/json/close/<id>` for page targets on Google/YouTube origins) so the sign-in window closes itself. Without remote debugging / Chrome not running it leaves the config untouched |
| `POST /api/support/open-folder` | `{"kind":"data"}` or `{"kind":"logs"}` | `{"ok": true}`; 400 unknown kind | Creates the folder if missing, then opens it with the OS opener (`os.startfile` on Windows, `open` on macOS, `xdg-open` on Linux), detached, errors → 500 with message |
| `POST /api/support/clear-cache` | `{"kind":"audio"}` or `{"kind":"prep"}` | `{"ok": true}`; 400 unknown kind | Removes `settings.audio_cache_dir` / `settings.prep_cache_dir` if present (same semantics as `lib.rs::clear_cache`); leaves `vocal_cache/` and `models/` |
| `POST /api/support/autostart` | `{"enabled": bool}` | `{"supported": bool, "enabled": bool}`; 400 when unsupported | Enable/disable the OS login entry (§6.3); returns the resulting state |
| `GET /api/support/diagnostics` | — | `{"text": "<lines>"}` | Plain text, one fact per line (§6.5) |
| `POST /api/app/quit` | — | `{"quitting": true}` | Local only. Schedules a graceful uvicorn shutdown (`app.state.uvicorn_server.should_exit = True` via `loop.call_later(0.2, …)`; no-op when the server object is absent, e.g. tests). The Tauri exit monitor then exits the app (§7) |

New module `singsong/support.py` holds: `ShellContext` dataclass (`app_exe`, `chrome_path`,
`chrome_profile`, `chrome_note`), `platform_label()`, `os_name()`, `open_folder(path)`,
`open_chrome_window(chrome_path, chrome_profile, url)`, `YOUTUBE_SIGNIN_URL`,
`devtools_active_port(profile)`, `devtools_websocket_url(profile)`, `youtube_cookies_signed_in(cookies)`,
`youtube_account_from_profile(profile)`, `close_youtube_signin_window(profile)`,
`AutostartManager`, and diagnostics text assembly. `create_app(...)` gains injectable keyword parameters
`shell: ShellContext | None = None`, `autostart=None`, `folder_opener=None`, `youtube_signin_opener=None`, `youtube_verify=None`, `youtube_window_closer=None` (defaults wire the real
implementations) so tests can substitute fakes, matching the existing `firewall_requester`/`remover`
pattern. `singsong/__main__.py` adds CLI flags `--app-exe`, `--chrome-path`, `--chrome-profile`,
`--chrome-note`, builds `ShellContext`, passes it to `create_app`, and runs uvicorn via
`server = uvicorn.Server(config); app.state.uvicorn_server = server; server.run()`.

### 6.3 Autostart manager

`AutostartManager(app_exe: str | None, platform: str = sys.platform, home: Path | None = None)`;
`supported = bool(app_exe) and platform in {"win32", "linux"}` (false in a source run and on macOS).

- **Windows**: `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`, value name `SingSong`, data
  `"<app_exe>" --hidden` (quoted path + `--hidden`), via stdlib `winreg`. `enabled` = value exists;
  `disable` deletes it (`FileNotFoundError` tolerated).
- **Linux**: `$XDG_CONFIG_HOME/autostart/SingSong.desktop` (default `~/.config/autostart/SingSong.desktop`),
  content:
  ```
  [Desktop Entry]
  Type=Application
  Version=1.0
  Name=SingSong
  Comment=SingSong startup script
  Exec=<app_exe> --hidden
  StartupNotify=false
  Terminal=false
  ```
  `<app_exe> --hidden` wrapped in `"` when the path contains a space. `enabled` = file exists;
  `disable` removes it.
- `enable/disable` when unsupported raise a `ValueError` the route maps to 400.

### 6.4 Shell context passed at sidecar spawn

`lib.rs::spawn_server` adds after `--port 8765`:
`--app-exe <current_exe()>  --chrome-path <chrome path>` (only when Chrome is found) and
`--chrome-profile <chrome_profile_dir>` and `--chrome-note <chrome_help text>` (only when non-empty,
Linux snap note). No `--app-version` (single version source). The existing testable pure functions in
`lib.rs` stay; a small pure helper building the argument vector is unit-tested.

### 6.5 Diagnostics text (`GET /api/support/diagnostics`)

```
SingSong <app_version>
Server version: <server_version>
Platform: <Windows|Linux|macOS>[(<os_name>)]
Desktop shell: yes|no
Setup complete: <true|false>
Setup needed: <true|false>
Party busy: <true|false>
Now playing: <title|none>
Queue length: <n>
Chrome: <chrome_path|not found>
Chrome note: <chrome_note|none>
Chrome profile: <chrome_profile|not found>
Sidecar: <sys.executable when frozen else "source run">
Data: <data_dir>
Logs: <logs_dir>
```

`Party busy` = `now_playing is not None or len(queue) > 0` (same rule the old `desktop_status` derived
from `/api/room`); `Now playing` = `now_playing.title` or `none`.

### 6.6 Removed routes

- `GET /start` and `singsong/web/start.html` — deleted (`singsong/app.py:469-472`). Local requests get
  404; update the two tests that assert `/start` (see §9).

---

## 7. Desktop shell (Tauri) changes (`desktop/src-tauri/`)

**`tauri.conf.json`**: `app.windows: []` (no startup window). Remove `plugins.updater`; keep
`bundle.createUpdaterArtifacts: true` so releases keep producing `.sig` files and `latest.json`
(`docs/release.md` unchanged).

**`Cargo.toml`**: remove `tauri-plugin-updater`, `tauri-plugin-process`, `tauri-plugin-autostart`; add
`"blocking"` to the `reqwest` features (used by the launcher health poll).

**`capabilities/default.json`**: `"windows": ["fallback"]`, `"permissions": ["core:default"]`.

**`src/lib.rs`**:
- Remove: `DesktopStatus`, `desktop_status`, `open_setup`, `open_data_dir`, `open_logs`, `stop_server`,
  `start_server`, `clear_cache`, `diagnostics`, `show_main`, `update_support`/`current_update_support`
  (and their tests), the `open_host` IPC command (becomes an internal fn), the updater/process/autostart
  plugins from the builder, and the `Start party`/`Open setup` tray items.
- Keep/rename: `open_host` → `open_host_window(app) -> Result<(), String>`: `chrome_path()` missing →
  `Err(chrome_help(None))`; else `open_in_chrome(app, "/host")`; on success close the `fallback` window
  if it exists.
- `spawn_server`: add the context args (§6.4).
- `setup()`:
  1. spawn sidecar → `ServerState` (unchanged error capture).
  2. tray (same builder; menu `Open SingSong` → `open_host_window(app)`, `Quit SingSong` → `stop_child` +
     `app.exit(0)`; left click → `open_host_window`; non-fatal if no tray host).
  3. **launcher thread**: if `last_error` is `Some(e)` → show fallback (kind `server`, message `e`).
     Else poll `http://127.0.0.1:8765/api/health` with `reqwest::blocking` (250 ms interval, 60 s
     timeout) for `200` + `"app":"singsong"`; timeout → fallback (kind `server`, "SingSong's local
     server did not start within 60 s." + logs path). On success: if `--hidden` in args, stop here;
     otherwise `open_host_window(app)` and on `Err(message)` → fallback (kind `chrome`, message).
  4. **exit monitor thread**: every 500 ms `try_wait` on the child (if still in state). `Ok(Some(status))`
     with `status.success()` → `app.exit(0)` (clean `/api/app/quit`); `Ok(Some(status))` non-zero or
     `Err` → fallback (kind `server`, "The SingSong server stopped unexpectedly." + logs path, with
     Retry). A Tauri-initiated quit takes the child out of the state first, so the monitor never fires
     for tray/IPC quits.
- **Fallback window** (`show_fallback_window(app, kind, message)`): if it exists, close and recreate;
  `WebviewWindowBuilder::new(app, "fallback", WebviewUrl::App("index.html".into())).title("SingSong")
  .inner_size(640.0, 460.0).resizable(false).initialization_script(script)` where `script` sets
  `window.__SINGSONG_BOOT_ERROR__ = { kind, message, logsDir }` (JSON via `serde_json`).
- IPC commands kept (used by the fallback page): `quit_app` (`stop_child` + `app.exit(0)`), `retry_host`
  (restarts the sidecar if `child` is None — `start_server` logic — then waits briefly for health and
  calls `open_host_window`; returns `Result<(), String>`; on success Rust closes the fallback window).
- Single-instance callback: `open_host_window(app)` (plus close fallback on success); when that fails
  and no fallback exists, show it.
- `RunEvent::Exit` keeps `stop_child`.

**`desktop/index.html` + `desktop/src/main.js` + `desktop/src/styles.css`** become the fallback page:
- `index.html`: minimal shell `<main class="fallback" id="fallback"></main>` + `/src/main.js`.
- `main.js`: reads `window.__SINGSONG_BOOT_ERROR__ ?? { kind: "server", message: "SingSong could not
  start." }`; renders eyebrow `SingSong`, h1 `Google Chrome is required` (kind `chrome`) or `SingSong
  could not start` (kind `server`), the message paragraph, `Logs: <code>logsDir</code>`, a primary
  `Retry` button (`invoke("retry_host")`, showing a returned error string inline) and `Quit SingSong`
  (`invoke("quit_app")`). No other UI.
- `styles.css`: keep the `:root` `--ss-*` token block + font faces (so `tests/web/design-tokens.test.mjs`
  stays green) + fallback-card rules.
- Delete `desktop/src/update-logic.js` (and `tests/web/update-logic.test.mjs`).
- `desktop/package.json`: drop `@tauri-apps/plugin-updater`, `@tauri-apps/plugin-process`,
  `@tauri-apps/plugin-autostart`; keep `@tauri-apps/api`, vite, tauri CLI (regenerate
  `package-lock.json`).

---

## 8. Code to delete or reroute

| Path | Action | Notes |
|---|---|---|
| `singsong/web/start.html` | **delete** | Setup UI lives in `#host-popup` (`host-popup.js`) |
| `singsong/web/static/js/setup.js` | **delete** | Logic ported into `host-popup.js` |
| `singsong/web/static/js/mic-panel.js` | **delete** | Replaced by the Settings → Microphones category (one shared `MicMixer`) |
| `desktop/src/update-logic.js` | **delete** | In-app install gating retired; new logic in `update-widget.js` |
| `tests/web/update-logic.test.mjs` | **delete** | Replaced by `tests/web/update-widget.test.mjs` |
| `singsong/web/static/js/host-popup.js` | **new** | Settings dialog (Get started, Playback, Microphones, Guests, Display, App panes); exports `HostPopup` |
| `singsong/web/static/js/update-widget.js` | **new** (t_0e97d45a) | Version widget + update card + checker (§5.2) |
| `singsong/support.py` | **new** | `ShellContext`, diagnostics, folder opener, `AutostartManager` |
| `singsong/setup.py` | change | add `setup_needed(config)` |
| `singsong/app.py` | change | remove `/start`; add `setup_needed` to health/room/setup payloads; add `/api/app`, `/api/support/*`, `/api/app/quit`; `server_version` in `/api/room` |
| `singsong/__main__.py` | change | new CLI flags, `uvicorn.Server` on `app.state` |
| `singsong/launch.py` | change | `target_path` always `/host` |
| `singsong/web/static/js/host.js` | change | header (Settings button, version widget slot, mic pill button), popup + update widget mount, `setupNeeded` state, gate variants, live mic/cast/QR updates |
| `singsong/web/static/app.css` | change | add `.popup*`, `.settings-nav`, `.nav-item`, `.settings-card`, `.check-item`, `.version-widget`, `.version-wrap`, `.update-card`, `.update-notes`, `.attention`, `.app-status`, fallback overlay; delete `.drawer*` and `.setup-body`/`.setup-wrap`/`.setup-grid`/`.setup-main`/`.setup-aside`/`.setup-meter-row` page rules; keep `.step-state`, `.step-actions`, `.setup-network`, `.backing-options`, `.backing-option`, `.mic-controls`, `.mic-row`, `.mic-label`, `.inline-check`, `.meter`, `.qr-card`, `.lobby-url` |
| `desktop/src-tauri/src/lib.rs` | change | §7 (remove Control Center commands/plugins/tray items; launcher + exit monitor + fallback window; spawn args) |
| `desktop/src-tauri/tauri.conf.json` | change | `windows: []`; drop `plugins.updater` |
| `desktop/src-tauri/capabilities/default.json` | change | window `fallback`, `core:default` |
| `desktop/src-tauri/Cargo.toml` | change | §7 |
| `desktop/index.html`, `desktop/src/main.js`, `desktop/src/styles.css`, `desktop/package.json` | change | fallback page (§7) |
| `scripts/install.sh` | change | line 52 text `/start or /host` → `/host` |
| `README.md`, `docs/release.md`, `docs/cast-setup.md`, `docs/neural-karaoke-poc.md` | change | §10 |
| `.superdesign/design-system.md` §10 surface notes | change (optional) | mention the popup + header widgets if the design-update pass wants it |

Every remaining reference to `/start`, the Control Center window, or its IPC commands is covered above or
in a historical record that stays untouched (`docs/linux-support.md`, `docs/design/README.md`,
`docs/validation-notes.md`; `CHANGELOG.md` gets the normal release entry at release time). Checked with
`grep -rn "/start\|open_setup\|open_host\|open-setup\|open-host\|quit_app\|desktop_status"` over
`*.py *.js *.html *.rs *.sh *.json *.md`.

---

## 9. Tests and verification

**Python** (`uv run pytest -q`):
- `tests/test_setup.py`: `setup_needed` — true when `setup_complete=False` even with all three confirmed;
  true when a confirmation is missing even with `setup_complete=True` (e.g. after `advertise_host`
  change); false only when complete + youtube + ≥1 mic + network confirmed; `mic_device_ids=[]` → true.
- `tests/test_app.py`: update `test_setup_and_host_endpoints_are_local_only` (`/start` local → 404;
  remote `/host` still 403; new endpoints remote → 403); update `test_pages_use_versioned_assets_and_no_store`
  (drop `/start`); assert `setup_needed` on `/api/health`, `/api/room`, `/api/setup` and `server_version`
  on `/api/room`; new tests for `/api/app`, `/api/support/open-folder` (fake opener, unknown kind 400),
  `/api/support/clear-cache` (dirs removed, vocal_cache untouched), `/api/support/autostart` (fake
  manager; unsupported → 400), `/api/support/diagnostics` (line format), `/api/app/quit` (`quitting`
  true, no server object = no-op).
- `tests/test_support.py` (new): `AutostartManager` Linux file write/read/remove under a tmp home (with
  and without spaces in the path), `autostart_entry` formatting, Windows branch through an injected
  registry adapter, unsupported cases.
- `tests/test_launch.py`: `target_path` always `/host` (even `setup_complete=False`/`None`);
  `ensure_and_open` opens `/host`.
- `tests/web/update-widget.test.mjs` (new): `compareVersions` (`0.10.0 > 0.9.0`, `v` prefix, prerelease
  ordering, build suffixes, equal, unparseable), `parseRelease` (valid / draft / missing fields / garbage), `updateView` for all
  four levels incl. `highlight` true only for `available`, `checkLatestRelease` with a fake fetch (200
  valid, 404, 403 rate-limit, network throw, invalid JSON, timeout) always resolves `{status:"error",
  release:null}` without throwing.
- `tests/web/design-tokens.test.mjs`: unchanged (desktop `styles.css` keeps the `:root` tokens).
- `tests/web/*.test.mjs` overall (`node --test tests/web/*.test.mjs`) green.

**Rust** (`cargo test --release --lib` in `desktop/src-tauri`): existing pure-function tests stay; add
one for the sidecar argument builder (context flags present/absent); remove tests of deleted helpers
(`update_support*`).

**Build checks**: `cd desktop && npm install && npm run build && cd src-tauri && cargo check`.

**Manual/QA (t_bf3095da)**: run the sidecar (`uv run python -m singsong`) + host page at 1920×1080;
verify: launch shows only the host screen; gate setup variant with empty config; Settings button highlighted
with `setup_needed` and clears live after Finish setup (and after YouTube/mic/network confirmations);
settings categories and every migrated control (including `Clear audio cache`, diagnostics, autostart toggle,
Quit with the quit overlay); mic test/save/enable/gain/mute/meters; cast App ID save shows `Cast display`
without reload; header version widget in normal, update-available (simulate by stubbing the GitHub
response or a fake `current`), and offline states; auto check fires after load without blocking; no
`/start` references left. Screenshots: (a) host normal, (b) Settings button highlighted, (c) settings open,
(d) version widget normal, (e) version widget highlighted — stored off-repo and embedded in the draft PR
description.

---

## 10. Documentation to update (implementation PR)

- `README.md`: install steps (launch opens the host screen directly; Setup lives in the host header
  popup), "Later runs", "Using it" host header controls (`Pause / Resume`, `Skip`, `Cast display`,
  `Settings`, `Microphones` pill, version widget), "Changing setup later", "Updating" (automatic check,
  version widget + release page; in-app install removed), Linux notes (tray: Open SingSong / Quit;
  autostart file name; open logs/data via Settings → App), dev commands (`tauri dev` runs the tray shell),
  privacy/data section (clear caches in Settings → App), test counts.
- `docs/release.md`: "Verify an update" steps now check the header version widget / update card and the
  release-page download instead of the control center panel; `.deb` note unchanged in substance.
- `docs/cast-setup.md` line 44: open the host screen → `Settings` → `Display` (no `/start?edit=1`).
- `docs/neural-karaoke-poc.md` line 70: `Setup (/start)` → host screen `Settings` → `Playback` → `Backing track`.
- `docs/validation-notes.md`: add a new section for this consolidation when the implementation lands.
- `CHANGELOG.md`: unreleased/release entry when the version is cut.

---

## 11. Decisions, limits, follow-ups

- **In-app signed updates retired (C17/C18).** The release workflow, signing key, `createUpdaterArtifacts`
  and the combined `latest.json` stay unchanged, but the host page runs in Chrome and cannot invoke
  `tauri-plugin-updater` (`downloadAndInstall`). The update card's `Download` opens the GitHub release
  page instead. Follow-up option if one-click install is wanted again: the shell can register a
  single-instance `--install-update` handoff (the sidecar spawns `<app-exe> --install-update`; the running
  shell sees it in its single-instance callback and runs `app.updater()?.check()` +
  `download_and_install` + `restart`). That would also need the updater plugin re-added and its
  `plugins.updater` config restored — deliberately out of scope here.
- **Shell exits when the sidecar exits cleanly** (code 0 = quit requested via `POST /api/app/quit`).
  Non-zero exit shows the fallback window with Retry. A crash with a non-zero status therefore surfaces
  a window instead of silently dying.
- **Host screen stays in Chrome** (D1): moving `/host` into the Tauri webview was rejected — YouTube
  Premium sign-in is blocked/unsupported in embedded webviews, and Cast + microphone permission belong
  to the dedicated Chrome profile. `open_in_chrome`'s argv is `--app=http://localhost:8765/host?v=<version>`
  + `--user-data-dir=<profile>` + `--remote-debugging-port=0` + `--disable-blink-features=AutomationControlled`
  + `--test-type`.
- **`--disable-blink-features=AutomationControlled` keeps Google sign-in working**: Chromium sets
  `navigator.webdriver = true` whenever remote debugging is enabled, and Google's sign-in gate
  answers such a browser with `/v3/signin/rejected` — "This browser or app may not be secure. Try
  using a different browser." The flag keeps the debug port while `navigator.webdriver` stays
  false (verified on Ubuntu snap Chromium 159: plain `--remote-debugging-port=0` → rejected;
  with the flag → identifier page answers normally). `open_chrome_window` carries it too for
  when the sign-in window starts the browser itself.
- **`--test-type` keeps the host window free of Chrome's bad-flag infobar**:
  `--disable-blink-features` is on Chrome's `kBadFlags` list (`bad_flags_prompt.cc`), so without
  it the window shows "You are using an unsupported command-line flag … Stability and security
  will suffer." `AddInfoBarsIfNecessary` returns before `ShowBadFlagsPrompt` when `--test-type`
  is on the startup command line (same switch Selenium adds for this reason), so no bar is shown.
- **The sign-in window closes itself once the session is verified**:
  `close_youtube_signin_window` lists the host browser's page targets over the DevTools HTTP
  endpoint (`/json/list`) and closes the Google/YouTube ones (`/json/close/<id>`) right after
  `youtube_status` confirms, so a finished sign-in lands back on the Settings dialog showing
  `Signed in as <email>` instead of leaving the YouTube front page open. The host page
  (`localhost:8765/host`) and non-page targets are left alone; a browser that is unreachable or
  holds no such window is a no-op.
- **YouTube sign-in is verified over the DevTools endpoint** (`--remote-debugging-port=0`): Chrome
  writes the random loopback port it picked to `<profile>/DevToolsActivePort`; the sidecar connects
  to `ws://127.0.0.1:<port>/devtools/browser/<id>` and calls `Storage.getCookies`. A session counts
  as signed in with `.youtube.com` `LOGIN_INFO` plus `SAPISID` / `__Secure-3PAPISID` /
  `__Secure-1PAPISID` (yt-dlp's rule, `youtube_cookies_signed_in`). `innertube_account` then posts
  `account/accounts_list` to YouTube with SAPISIDHASH auth and the profile's cookie jar to read the
  selected account (`accountByline` = email, `accountName` = name); `GET /api/youtube/status`
  confirms `youtube_confirmed` and stores `youtube_account_email` / `youtube_account_name`
  server-side. Cookie values are never logged or stored. Trade-off: a local process running as the
  same user can connect to that loopback port and read the profile's cookies; web pages cannot (the
  DevTools endpoint rejects non-local Host headers and cross-origin WebSockets). The seeded profile's
  cookie DB cannot be read from disk while Chrome runs (exclusive lock), so this is the only way to
  see the live session. The setup payload reports `youtube_verify` (`shell.chrome_profile` present);
  when it is false (source runs, older shells) the popup does not poll and the **I'm signed in**
  buttons remain as the manual path.
- **The host window closing does not quit SingSong**: the tray shell and server keep running (a party
  with Cast keeps going); reopen with tray `Open SingSong`. `Quit SingSong` is in Settings → App and the
  tray.
- **Busy-party guard** (`updateBlockedReason`) has no remaining consumer after C18 and is removed with
  `update-logic.js`.
- `docs/linux-support.md` and `docs/design/README.md` are historical validation/design records and are not
  rewritten by the consolidation.
