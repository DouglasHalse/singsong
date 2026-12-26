# Layouts — SingSong shells

Each surface is a standalone HTML page with its own shell. There is no shared React layout; the shared
parts are the CSS grid rules in `app.css` and the shell markup emitted by the page's ES module.

---

## 1. TV host shell — `singsong/web/host.html` + `singsong/web/static/js/host.js`

`host.html` (full file):

```html
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>SingSong — host</title>
  <link rel="stylesheet" href="/static/app.css">
</head>
<body class="host-body">
  <div id="app"></div>
  <script type="module" src="/static/js/host.js"></script>
</body>
</html>
```

Shell built in `host.js` (lines 21–50) — this is the persistent chrome around every host state:

```html
<div class="host-shell">
  <header class="host-top">
    <div class="brand">SingSong <span class="room-chip" id="room-chip"></span></div>
    <div class="join-hint" id="join-hint"></div>
    <div class="top-actions">
      <button class="btn ghost" id="host-pause" hidden>Pause / Resume</button>
      <button class="btn ghost" id="host-skip" hidden>Skip</button>
      <button class="btn ghost" id="cast-open" hidden>Cast display</button>
      <a class="btn ghost" href="/start?edit=1" target="_blank" rel="noopener">Setup</a>
      <button class="btn ghost" id="mic-open">Microphones</button>
    </div>
  </header>
  <main class="stage" id="stage"></main>
  <aside class="side">
    <div class="video-frame hidden" id="video-frame"><div id="yt-player"></div></div>
    <div class="now-card" id="now-card" hidden></div>
  </aside>
  <section class="queue-rail" id="queue-rail"></section>
</div>
<div class="session-gate" id="session-gate">
  <div class="gate-card">
    <div class="eyebrow">SingSong host</div>
    <h2>Start the party</h2>
    <p class="muted">One click unlocks audio playback and starts the saved microphones for this session.</p>
    <button class="btn primary" id="session-start">Enable sound &amp; microphones</button>
  </div>
</div>
<div class="drawer" id="mic-drawer" hidden></div>
<div class="toast" id="toast" hidden></div>
```

Host CSS grid (`app.css` lines 87–153):

```css
.host-body { overflow: hidden; height: 100vh; }
.host-shell {
  height: 100vh; display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(280px, 28vw);
  grid-template-rows: 64px minmax(0, 1fr) minmax(132px, 22vh);
}
.host-top { grid-column: 1 / 3; display: flex; align-items: center; gap: 18px; padding: 0 24px; border-bottom: 1px solid var(--line); background: rgba(9, 11, 18, 0.72); min-width: 0; }
.stage { grid-column: 1; grid-row: 2; min-width: 0; min-height: 0; padding: 24px 28px; display: flex; overflow: hidden; }
.screen { flex: 1; min-width: 0; min-height: 0; display: flex; flex-direction: column; }
.side { grid-column: 2; grid-row: 2; min-height: 0; padding: 20px 24px 20px 0; display: flex; flex-direction: column; gap: 14px; overflow: hidden; }
.video-frame { width: 100%; aspect-ratio: 16 / 9; background: #000; border: 1px solid var(--line); border-radius: 16px; overflow: hidden; flex: 0 0 auto; }
.queue-rail { grid-column: 1 / 3; grid-row: 3; display: flex; align-items: center; gap: 12px; padding: 12px 24px 18px; overflow-x: auto; border-top: 1px solid var(--line); background: rgba(6, 8, 14, 0.72); min-width: 0; }
.drawer { position: fixed; inset: 0; z-index: 40; background: rgba(3, 5, 10, 0.65); backdrop-filter: blur(6px); display: flex; justify-content: flex-end; }
.drawer-card { width: min(520px, 100vw); height: 100%; overflow-y: auto; background: var(--panel); border-left: 1px solid var(--line); padding: 24px; display: flex; flex-direction: column; gap: 16px; }
.session-gate { position: fixed; inset: 0; z-index: 35; display: flex; align-items: center; justify-content: center; padding: 24px; background: rgba(4, 6, 12, 0.78); backdrop-filter: blur(8px); }
.gate-card { display: flex; flex-direction: column; align-items: flex-start; gap: 12px; max-width: 560px; padding: 32px; background: var(--panel); border: 1px solid var(--line); border-radius: 24px; }
```

Stage states injected into `#stage` by `renderStage()` in `host.js` (lines 173–228):

- **lobby** (`lobbyHtml()`): `<section class="screen lobby-screen">` — white QR card (`.qr-card` with `roomInfo.qr_svg`) left, copy right: eyebrow "SingSong host", `<h1>Scan to add a song</h1>`, `.lobby-url` guest URL in mono accent, muted paragraph with room code, `.steps` pills `1 · Scan the code`, `2 · Search a song`, `3 · Join the queue`.
- **preparing** (`preparingHtml(now)`): `<section class="screen prep-screen">` — eyebrow "Preparing song", `.prep-title` = song title (clamp 2.2–5rem), `.prep-artist`, `.prep-bar` animated amber bar, `.prep-phase` = `PHASE_LABEL[now.phase]` ("Finding lyrics…" / "Finding instrumental…" / "Checking sync…"), ghost "Skip this song" button.
- **prompt** (`promptHtml(now)`): `prompt-screen` centered `.prompt-card` with pink-tinted border — eyebrow "No lyrics found", h2 title, muted copy, actions: primary "Skip song", ghost "Play anyway".
- **player** (`renderStage` default branch): `<section class="screen player-screen">` — `.player-head` with tier badge + `.track` (`Title · Artist`), then `<div id="lyrics" class="lyrics"></div>` filled by `HostPlayer` → `lyricsMarkup(item, idx)` (prev / current / next lines).

Side panel in player mode: `.video-frame` (16:9 black, holds `#yt-player` YouTube iframe) + `.now-card` ("Now singing" eyebrow, `.now-title`, `.now-artist`, tier badge). In lobby/preparing/prompt: both hidden.

Queue rail: `.q-card` items (see components.md), or `.q-empty` text when the queue is empty.

---

## 2. Guest phone shell — `singsong/web/index.html`

Full file (57 lines):

```html
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>SingSong — join</title>
  <link rel="stylesheet" href="/static/app.css">
</head>
<body class="guest-body">
  <div class="guest-wrap">
    <header class="guest-header">
      <div>
        <div class="eyebrow">SingSong</div>
        <h1 id="room-title">Join the party</h1>
      </div>
      <div class="room-pill" id="room-pill"></div>
    </header>

    <div class="panel" id="no-room" hidden>
      <div class="eyebrow">No room</div>
      <p class="muted">Scan the QR code on the TV to join the party.</p>
    </div>

    <div id="app" hidden>
      <div class="now-strip" id="now-strip" hidden></div>

      <form class="search-row" id="search-form" autocomplete="off">
        <input id="search-input" type="search" placeholder="Search a song or artist" minlength="2" maxlength="200" aria-label="Search a song or artist">
        <button class="btn primary" id="search-btn">Search</button>
      </form>
      <div id="search-status" class="muted small"></div>
      <div id="search-results" class="result-list"></div>

      <section class="queue-section">
        <h2>Up next</h2>
        <div id="queue-list" class="queue-list"></div>
      </section>
    </div>

    <form class="sheet" id="confirm-sheet" hidden>
      <div class="sheet-head">
        <div>
          <div class="eyebrow">Add to queue</div>
          <h2 id="confirm-heading"></h2>
        </div>
        <button type="button" class="btn ghost" id="confirm-cancel">Cancel</button>
      </div>
      <label>Artist<input id="confirm-artist" type="text" required maxlength="200"></label>
      <label>Song title<input id="confirm-title" type="text" required maxlength="300"></label>
      <button class="btn primary" type="submit">Add to queue</button>
    </form>

    <div class="toast" id="guest-toast" hidden></div>
  </div>
  <script type="module" src="/static/js/guest.js"></script>
</body>
</html>
```

Layout CSS: `.guest-wrap { max-width: 720px; margin: 0 auto; padding: 18px 16px 140px; display: flex; flex-direction: column; gap: 16px; }`, `.guest-header` flex row with `.room-pill` right, `#app` flex column gap 14px, sticky `.search-row`, `.result-list`, `.queue-list`, fixed bottom `.sheet`.

---

## 3. Setup / settings shell — `singsong/web/start.html`

Full file (107 lines):

```html
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>SingSong — setup</title>
  <link rel="stylesheet" href="/static/app.css">
</head>
<body>
  <div class="setup-wrap">
    <header class="guest-header">
      <div>
        <div class="eyebrow">SingSong</div>
        <h1>Setup</h1>
      </div>
      <div class="room-pill" id="setup-room"></div>
    </header>

    <div class="panel setup-banner" id="setup-banner">Loading setup…</div>

    <div class="setup-grid">
      <main class="setup-main">
        <section class="panel setup-step" id="step-youtube">
          <div class="step-head">
            <div><div class="eyebrow">Step 1</div><h2>YouTube Premium</h2></div>
            <span class="step-state" id="state-youtube">Pending</span>
          </div>
          <p class="muted small">SingSong plays songs through YouTube's embedded player. Sign into Premium in this browser so playback is not interrupted by ads.</p>
          <div class="step-actions">
            <a class="btn ghost" href="https://www.youtube.com" target="_blank" rel="noopener">Open YouTube</a>
            <button class="btn primary" id="youtube-confirm">I'm signed in</button>
          </div>
        </section>

        <section class="panel setup-step" id="step-mics">
          <div class="step-head">
            <div><div class="eyebrow">Step 2</div><h2>Microphones</h2></div>
            <span class="step-state" id="state-mics">Pending</span>
          </div>
          <p class="muted small">Allow microphone access, choose up to two USB microphones, and test that each meter moves when you speak into it.</p>
          <button class="btn primary" id="mic-permission">Enable microphone access</button>
          <div class="mic-controls" id="mic-controls" hidden>
            <label>Mic 1<select id="mic-select-0"></select></label>
            <label>Mic 2 (optional)<select id="mic-select-1"></select></label>
            <div class="step-actions">
              <button class="btn ghost" id="mic-test">Test selected mics</button>
              <button class="btn primary" id="mic-save">Save microphones</button>
            </div>
            <div class="setup-meter-row"><span class="mic-label">Mic 1</span><div class="meter"><span id="setup-meter-0"></span></div></div>
            <div class="setup-meter-row"><span class="mic-label">Mic 2</span><div class="meter"><span id="setup-meter-1"></span></div></div>
          </div>
          <p class="small muted" id="mic-status"></p>
          <p class="small error" id="mic-error"></p>
        </section>

        <section class="panel setup-step" id="step-network">
          <div class="step-head">
            <div><div class="eyebrow">Step 3</div><h2>Phones and network</h2></div>
            <span class="step-state" id="state-network">Pending</span>
          </div>
          <p class="muted small">Guests join from the same Wi-Fi by scanning the QR code. Pick the PC's LAN address, allow the firewall if needed, and check that a phone can open the guest URL.</p>
          <div class="setup-network">
            <label>Guest address<select id="host-select"></select></label>
            <label>Custom address (optional)<input id="host-custom" type="text" maxlength="255" placeholder="192.168.1.50"></label>
            <div class="step-actions">
              <button class="btn ghost" id="host-save">Use this address</button>
              <button class="btn ghost" id="firewall-open">Open firewall for guests</button>
              <button class="btn primary" id="network-confirm">I've checked from a phone</button>
            </div>
          </div>
          <p class="small muted" id="network-status"></p>
        </section>

        <section class="panel setup-step" id="step-cast">
          <div class="step-head">
            <div><div class="eyebrow">Optional</div><h2>Cast display</h2></div>
            <span class="step-state" id="state-cast">Off</span>
          </div>
          <p class="muted small">Paste your Google Cast receiver App ID to cast the lobby QR, queue, and lyrics to a Chromecast. Audio stays on this laptop. Setup instructions: <code>docs/cast-setup.md</code>.</p>
          <label>Cast receiver App ID<input id="cast-app-id" type="text" maxlength="64" placeholder="XXXXXXXX" autocomplete="off"></label>
          <div class="step-actions">
            <button class="btn primary" id="cast-save">Save Cast App ID</button>
          </div>
          <p class="small muted" id="cast-status"></p>
        </section>

        <div class="setup-finish">
          <button class="btn primary" id="finish-setup">Finish setup</button>
          <button class="btn ghost" id="open-tv" hidden>Open TV display</button>
          <p class="small muted" id="finish-status"></p>
        </div>
      </main>

      <aside class="panel setup-aside">
        <div class="eyebrow">Join info</div>
        <p class="small muted">Room</p>
        <p class="setup-room-code" id="room-code"></p>
        <p class="small muted">Guest URL</p>
        <p class="lobby-url small" id="aside-url"></p>
        <div class="qr-card" id="aside-qr"></div>
        <p class="small muted">The QR updates when the guest address changes. Phones must be on the same Wi-Fi as this PC.</p>
      </aside>
    </div>
  </div>
  <script type="module" src="/static/js/setup.js"></script>
</body>
</html>
```

Layout CSS: `.setup-wrap` max-width 1120px centered; `.setup-grid { display: grid; grid-template-columns: minmax(0, 1fr) 320px; gap: 18px; align-items: start; }`; `.setup-aside` sticky top 16px; collapses to one column under 900px.

---

## 4. TV display / Cast receiver shell — `cast/receiver/index.html`, `singsong/web/display.html`, `cast/receiver/display-core.js`

`cast/receiver/index.html` (full file):

```html
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>SingSong Display</title>
  <link rel="stylesheet" href="./display.css">
</head>
<body class="display-body">
  <div id="app" class="display-missing">Waiting for SingSong…</div>
  <script src="https://www.gstatic.com/cast/sdk/libs/caf_receiver/v3/cast_receiver_framework.js"></script>
  <script type="module" src="./receiver.js"></script>
</body>
</html>
```

`singsong/web/display.html` is the same shell served for `/display?room=CODE`, loading `/cast-assets/display.css` and `/static/js/display.js`.

`displayMarkup(snapshot, lineIdx, { stale })` in `cast/receiver/display-core.js` (lines 164–199) emits the whole shell:

```html
<div class="display-shell">
  <!-- when stale: <div class="disp-stale">Waiting for the host…</div> -->
  <section class="disp-stage disp-lobby">            <!-- mode=lobby -->
    <div class="disp-qr">…qr svg…</div>
    <div class="disp-join">
      <div class="disp-eyebrow">SingSong</div>
      <h1>Scan to add a song</h1>
      <p class="disp-url">https://…</p>
      <p class="disp-sub">Room ABC123 · phones on the same Wi-Fi</p>
    </div>
  </section>
  <!-- mode=preparing: .disp-stage.disp-center with eyebrow, h1 title, .disp-sub artist, .disp-phase -->
  <!-- mode=prompt: .disp-stage.disp-center with eyebrow "No lyrics found", h1 title, sub -->
  <section class="disp-stage disp-player">           <!-- mode=player -->
    <div class="disp-meta"><span class="badge tier-…">Instrumental · verified sync</span><span class="disp-track">Title · Artist</span></div>
    <div id="disp-lyrics" class="disp-lyrics">
      <div class="disp-prev">…</div><div class="disp-current">…</div><div class="disp-next">…</div>
    </div>
  </section>
  <footer class="disp-queue">
    <article class="disp-q-card tier-…"><span class="disp-q-index">1</span><span class="disp-q-main"><span class="disp-q-title">…</span><span class="disp-q-artist">…</span></span><span class="disp-q-badge badge tier-…">Verified</span></article>
  </footer>
</div>
```

Layout CSS (`cast/receiver/display.css` lines 17–40): `.display-shell { height: 100vh; display: grid; grid-template-rows: minmax(0, 1fr) auto; position: relative; }`, `.disp-stage` padded and flex column, `.disp-lobby` two-column QR + copy, `.disp-queue` horizontal card rail (min-height 96px, `rgba(6,8,14,0.75)` bg, top hairline).

---

## 5. Tauri control center shell — `desktop/index.html` (760×660 window)

Full file (73 lines):

```html
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>SingSong</title>
</head>
<body>
  <main class="shell">
    <header class="header">
      <div>
        <div class="eyebrow">SingSong</div>
        <h1>Control center</h1>
      </div>
      <div class="version" id="app-version">v—</div>
    </header>

    <section class="tiles">
      <div class="tile"><div class="tile-label">Server</div><div class="tile-value" id="server-state">Checking…</div></div>
      <div class="tile"><div class="tile-label">Setup</div><div class="tile-value" id="setup-state">Checking…</div></div>
      <div class="tile"><div class="tile-label">Party</div><div class="tile-value" id="party-state">Checking…</div></div>
    </section>

    <p class="warning" id="chrome-warning" hidden>Google Chrome is required for the karaoke host window (YouTube Premium, microphones, Cast). Install Chrome and reopen SingSong.</p>
    <p class="error" id="server-error" hidden></p>

    <div class="actions">
      <button class="primary" id="primary-action" data-action="open-setup">Set up SingSong</button>
      <button data-action="open-host" id="open-host">Open host window</button>
      <button data-action="open-setup" id="open-setup">Open setup</button>
    </div>
    <div class="actions secondary">
      <button data-action="open-data">Open data folder</button>
      <button data-action="open-logs">Open logs</button>
      <button id="refresh">Refresh</button>
      <button data-action="quit">Quit SingSong</button>
    </div>

    <section class="update-panel" id="update-panel">
      <div class="update-head">
        <div><div class="eyebrow">Updates</div><h2>SingSong updates</h2></div>
        <button id="check-updates">Check for updates</button>
      </div>
      <p class="small muted" id="update-status">Updates come from GitHub Releases.</p>
      <p class="small muted update-notes" id="update-notes" hidden></p>
      <div class="progress" id="update-progress" hidden><span id="update-progress-bar"></span></div>
      <div class="actions"><button class="primary" id="install-update" hidden>Download &amp; install</button></div>
      <p class="error" id="update-error" hidden></p>
    </section>

    <section class="panel" id="settings-panel">
      <div class="eyebrow">Settings &amp; support</div>
      <label class="check-row"><input type="checkbox" id="autostart-toggle"> Start SingSong at login (minimized to tray)</label>
      <div class="actions">
        <button id="clear-audio">Clear audio cache</button>
        <button id="clear-prep">Clear prep cache</button>
        <button id="show-diagnostics">Show diagnostics</button>
      </div>
      <pre id="diagnostics" hidden></pre>
    </section>

    <section class="panel about">
      <div class="eyebrow">About</div>
      <p class="small muted">SingSong is a private karaoke host. The application code was written with Hermes Agent (Nous Research) under human direction; the human set requirements, tested the TV/mics/Cast hardware, and judged the results. Third-party libraries and services are not AI work — see <code>THIRD_PARTY_NOTICES.md</code>. Audio stays on this laptop when the TV display is cast.</p>
    </section>

    <footer class="footer">
      Data, caches, logs, and the dedicated Chrome profile live in <code id="data-path">…</code>.
    </footer>
  </main>
  <script type="module" src="/src/main.js"></script>
</body>
</html>
```

Layout CSS (`desktop/src/styles.css`): `.shell { max-width: 720px; margin: 0 auto; padding: 26px 24px 22px; display: flex; flex-direction: column; gap: 18px; }`; `.tiles` 3-column grid of `.tile` panels; `.update-panel`, `.panel` cards; `.actions` flex-wrap button rows (`.actions.secondary` ghost).
