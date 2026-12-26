# Theme — SingSong (current functional UI)

Vanilla HTML + CSS + ES modules. No framework, no Tailwind, no CSS build step. Three stylesheets:
`singsong/web/static/app.css` (guest, host, setup), `cast/receiver/display.css` (TV `/display` + Cast
receiver), `desktop/src/styles.css` (Tauri control center). All three duplicate the same `:root` tokens.

## Part 1 — Compact token summary

### Color tokens (`:root` in `app.css` / `display.css` / `desktop/src/styles.css`)

| Token | Value | Used for |
|---|---|---|
| `--bg` | `#090b12` | deep ink page background |
| `--bg2` | `#0e1220` | secondary background (app.css only) |
| `--panel` | `#131827` | cards, panels, sheets, drawer |
| `--panel2` | `#1b2134` | buttons, inputs, nested rows, q-index |
| `--text` | `#f5f7fb` | primary text |
| `--muted` | `#96a0b5` | secondary text, artist lines, hints |
| `--line` | `rgba(255, 255, 255, 0.09)` | hairline borders everywhere |
| `--accent` | `#ffb35c` | amber accent: eyebrows, primary button fill, room code, focus ring, progress |
| `--accent-ink` | `#211405` | text on accent (app.css + desktop) |
| `--ok` | `#4ade80` | success, "verified" tier |
| `--warn` | `#fbbf24` | desktop only |
| `--bad` | `#fb7185` | errors, "no lyrics" tier |
| `--font` | `ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif` | everything |
| `--mono` | `ui-monospace, SFMono-Regular, Menlo, Consolas, monospace` | room code, URL, version pill, diagnostics |

Derived colors without tokens: body radial glow `#1b2440` at `15% -10%`; button hover `#232b43`;
card border hover `rgba(255,255,255,0.16)`; input placeholder `#6f7a90`; accent hover `#ffc37e`;
meter gradient `linear-gradient(90deg, #4ade80, #fbbf24 75%, #fb7185)`; prep bar `linear-gradient(90deg, var(--accent), #ff8d6b)`.

Page background: `radial-gradient(1200px 700px at 15% -10%, #1b2440 0, var(--bg) 55%) fixed`
(900px 520px on desktop).

### Tier palette (badges and left borders)

| Tier key | Class | `--tier` | Label / short |
|---|---|---|---|
| `instrumental_verified` | `.tier-verified` | `#4ade80` | `Instrumental · verified sync` / `Verified` |
| `instrumental_unverified` | `.tier-unverified` | `#fbbf24` | `Instrumental · sync unverified` / `Instrumental` |
| `vocal_synced` | `.tier-vocal` | `#60a5fa` | `Original vocals · synced lyrics` / `Vocals` |
| `plain_lyrics` | `.tier-plain` | `#c4b5fd` | `Lyrics only · no timings` / `Text only` |
| `no_lyrics` | `.tier-none` | `var(--bad)` `#fb7185` | `No lyrics · skip suggested` / `No lyrics` |
| (preparing) | `.tier-wait` | `#94a3b8` | phase label from `PHASE_LABEL` |

Badge rendering: `border: 1px solid color-mix(in srgb, var(--tier) 50%, transparent); color: var(--tier); background: color-mix(in srgb, var(--tier) 12%, transparent); border-radius: 999px; padding: 5px 10px; font-size: .76rem; font-weight: 800;`

### Type scale

| Element | Size | Weight / spacing |
|---|---|---|
| `.eyebrow` | 0.72rem, uppercase | 800, letter-spacing 0.14em, color `--accent` |
| `h2` (app) | 1.15rem | -0.01em |
| `.small` | 0.86rem | — |
| `.brand` | 1.3rem | 900, -0.03em |
| `.lobby-copy h1`, `.prep-title` | clamp(2.2rem, 5vw, 5rem) | 900, -0.045em, line-height ~1 |
| `.prompt-card h2` | clamp(1.6rem, 3vw, 2.6rem) | -0.03em |
| `.lyric-prev` / `.lyric-next` | clamp(1.3rem, 2.5vw, 2.5rem) | 650, line-height 1.16, opacity .55 / .8 |
| `.lyric-current` | clamp(2.2rem, 5.2vw, 5.6rem) | 900, -0.035em, line-height 1.06, text-shadow `0 0 70px rgba(255,179,92,0.22)` |
| `.lyrics-plain` | clamp(1.15rem, 2vw, 2rem) | 600, line-height 1.5 |
| `.disp-current` | clamp(2.6rem, 6.2vw, 7rem) | 900, -0.035em |
| `.disp-prev` / `.disp-next` | clamp(1.5rem, 3vw, 3rem) | 650 |
| `.disp-join h1` / `.disp-center h1` | clamp(2.5rem, 6vw, 6rem) | 900, -0.045em |
| desktop `h1` | 2rem | -0.04em |

### Spacing and layout

- 4px base; gaps used: 6, 8, 10, 12, 14, 16, 18, 24 px.
- Host grid: columns `minmax(0, 1fr) minmax(280px, 28vw)`; rows `64px minmax(0, 1fr) minmax(132px, 22vh)`.
- Host top bar: padding `0 24px`, gap 18px. Stage: padding `24px 28px`. Side: `20px 24px 20px 0`. Queue rail: `12px 24px 18px`.
- Guest page: `.guest-wrap` max-width 720px, padding `18px 16px 140px`.
- Setup page: `.setup-wrap` max-width 1120px, padding `24px 20px 80px`; grid `minmax(0, 1fr) 320px`, gap 18px.
- Desktop: `.shell` max-width 720px, padding `26px 24px 22px`, gap 18px; tiles 3 columns gap 10px.
- Display: `.disp-stage` padding `clamp(24px, 4vh, 48px) clamp(24px, 4vw, 56px)`; queue footer min-height 96px.

### Radii

`9px` (.btn.tiny) · `10px` (qr svg, result img, pre) · `12px` (btn, inputs, desktop button) · `14px` (q-card, mic-row) · `16px` (video-frame, now-card, guest panel, result, g-card, desktop tile/panel/update-panel, setup aside qr) · `18px` (guest `.panel`) · `24px` (qr-card, prompt-card, sheet top, gate-card) · `999px` (pills, badges, progress, prep-bar).

### Shadows

- `.qr-card`: `0 30px 80px rgba(0,0,0,0.35)`
- `.toast`: `0 12px 40px rgba(0,0,0,0.45)`
- `.sheet`: `0 -24px 70px rgba(0,0,0,0.55)`
- `.lyric-current`: `text-shadow: 0 0 70px rgba(255,179,92,0.22)`

### Motion

- `.btn` transition: `background .15s ease, border-color .15s ease, transform .05s ease`; active `translateY(1px)`.
- `@keyframes prep-slide` 1.2s ease-in-out infinite alternate (`translateX(0)` → `translateX(165%)`).
- Meter bar width transition `0.06s linear`; desktop progress bar width `0.12s linear`.
- Focus ring: `outline: 2px solid var(--accent); outline-offset: 2px`.

### Breakpoints

- `@media (max-width: 900px)`: host shell collapses to one column (top / stage / side / queue); lobby screen becomes one column; setup grid one column, aside static; display lobby one column, QR `min(36vh, 300px)`.

## Part 2 — Raw source dumps

### `singsong/web/static/app.css`

```css
:root {
  --bg: #090b12;
  --bg2: #0e1220;
  --panel: #131827;
  --panel2: #1b2134;
  --text: #f5f7fb;
  --muted: #96a0b5;
  --line: rgba(255, 255, 255, 0.09);
  --accent: #ffb35c;
  --accent-ink: #211405;
  --ok: #4ade80;
  --bad: #fb7185;
  --font: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}
*, *::before, *::after { box-sizing: border-box; }
[hidden] { display: none !important; }
html, body { margin: 0; padding: 0; min-height: 100%; }
body {
  background: radial-gradient(1200px 700px at 15% -10%, #1b2440 0, var(--bg) 55%) fixed;
  color: var(--text);
  font-family: var(--font);
  -webkit-font-smoothing: antialiased;
}
button, input, select { font: inherit; color: inherit; }
button { cursor: pointer; }
h1, h2, h3, p { margin: 0; }
h2 { font-size: 1.15rem; letter-spacing: -0.01em; }
.eyebrow { text-transform: uppercase; letter-spacing: 0.14em; font-size: 0.72rem; font-weight: 800; color: var(--accent); }
.muted { color: var(--muted); }
.small { font-size: 0.86rem; }
.error { color: var(--bad); }
.hidden { display: none !important; }
.btn {
  display: inline-flex; align-items: center; justify-content: center; text-decoration: none;
  border: 1px solid var(--line); background: var(--panel2); color: var(--text);
  border-radius: 12px; padding: 10px 16px; font-weight: 700; line-height: 1; white-space: nowrap;
  transition: background 0.15s ease, border-color 0.15s ease, transform 0.05s ease;
}
.btn:hover { background: #232b43; border-color: rgba(255, 255, 255, 0.16); }
.btn:active { transform: translateY(1px); }
.btn:disabled { opacity: 0.45; cursor: default; }
.btn.primary { background: var(--accent); color: var(--accent-ink); border-color: transparent; }
.btn.primary:hover { background: #ffc37e; }
.btn.ghost { background: transparent; }
.btn.tiny { padding: 7px 10px; font-size: 0.78rem; border-radius: 9px; }
.btn:focus-visible, input:focus-visible, select:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
input[type="text"], input[type="search"], select {
  width: 100%; background: var(--panel2); border: 1px solid var(--line);
  border-radius: 12px; padding: 12px 14px; font-size: 1rem;
}
input::placeholder { color: #6f7a90; }
label { display: flex; flex-direction: column; gap: 6px; font-size: 0.82rem; color: var(--muted); }
.toast {
  position: fixed; left: 50%; bottom: 24px; transform: translateX(-50%); z-index: 50;
  background: #fff; color: #111; border-radius: 999px; padding: 10px 16px;
  font-weight: 700; box-shadow: 0 12px 40px rgba(0, 0, 0, 0.45);
  max-width: min(92vw, 640px); text-align: center;
}
.badge, .q-badge {
  display: inline-flex; align-items: center; border-radius: 999px; padding: 5px 10px;
  font-size: 0.76rem; font-weight: 800; white-space: nowrap;
  border: 1px solid color-mix(in srgb, var(--tier, var(--muted)) 50%, transparent);
  color: var(--tier, var(--muted));
  background: color-mix(in srgb, var(--tier, var(--muted)) 12%, transparent);
}
.tier-verified { --tier: var(--ok); }
.tier-unverified { --tier: #fbbf24; }
.tier-vocal { --tier: #60a5fa; }
.tier-plain { --tier: #c4b5fd; }
.tier-none { --tier: var(--bad); }
.tier-wait { --tier: #94a3b8; }

/* Host / TV */
.host-body { overflow: hidden; height: 100vh; }
.host-shell {
  height: 100vh; display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(280px, 28vw);
  grid-template-rows: 64px minmax(0, 1fr) minmax(132px, 22vh);
}
.host-top {
  grid-column: 1 / 3; display: flex; align-items: center; gap: 18px; padding: 0 24px;
  border-bottom: 1px solid var(--line); background: rgba(9, 11, 18, 0.72); min-width: 0;
}
.brand { font-weight: 900; letter-spacing: -0.03em; font-size: 1.3rem; display: flex; align-items: center; gap: 10px; white-space: nowrap; }
.room-chip, .room-pill {
  font-family: var(--mono); font-size: 0.78rem; letter-spacing: 0.08em;
  border: 1px solid var(--line); background: var(--panel); border-radius: 999px;
  padding: 5px 9px; color: var(--accent);
}
.join-hint { color: var(--muted); font-size: 0.86rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }
.top-actions { margin-left: auto; display: flex; gap: 8px; align-items: center; }
.stage { grid-column: 1; grid-row: 2; min-width: 0; min-height: 0; padding: 24px 28px; display: flex; overflow: hidden; }
.screen { flex: 1; min-width: 0; min-height: 0; display: flex; flex-direction: column; }
.lobby-screen { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: clamp(24px, 4vw, 56px); align-items: center; }
.qr-card { background: #fff; border-radius: 24px; padding: 14px; width: min(38vh, 360px); box-shadow: 0 30px 80px rgba(0, 0, 0, 0.35); }
.qr-card svg { display: block; width: 100%; height: auto; border-radius: 10px; }
.lobby-copy { display: flex; flex-direction: column; gap: 14px; max-width: 760px; }
.lobby-copy h1 { font-size: clamp(2.2rem, 5vw, 5rem); line-height: 1; letter-spacing: -0.045em; font-weight: 900; }
.lobby-url { font-family: var(--mono); color: var(--accent); font-size: clamp(0.95rem, 1.4vw, 1.35rem); word-break: break-all; }
.steps { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 6px; }
.steps span { border: 1px solid var(--line); border-radius: 999px; padding: 8px 12px; color: var(--muted); font-size: 0.86rem; }
.prep-screen { justify-content: center; gap: 14px; max-width: 1000px; }
.prep-title { font-size: clamp(2.2rem, 5vw, 5rem); line-height: 1.02; letter-spacing: -0.045em; font-weight: 900; max-width: 20ch; text-wrap: balance; }
.prep-artist { color: var(--muted); font-size: clamp(1.05rem, 1.8vw, 1.5rem); }
.prep-bar { height: 8px; width: min(560px, 80%); border-radius: 999px; background: var(--panel2); overflow: hidden; margin-top: 10px; }
.prep-bar span { display: block; width: 38%; height: 100%; border-radius: 999px; background: linear-gradient(90deg, var(--accent), #ff8d6b); animation: prep-slide 1.2s ease-in-out infinite alternate; }
@keyframes prep-slide { from { transform: translateX(0); } to { transform: translateX(165%); } }
.prep-phase { color: var(--text); font-weight: 700; font-size: 1.05rem; margin-bottom: 8px; }
.prompt-screen { align-items: center; justify-content: center; }
.prompt-card { max-width: 720px; background: var(--panel); border: 1px solid rgba(251, 113, 133, 0.35); border-radius: 24px; padding: clamp(24px, 4vw, 40px); display: flex; flex-direction: column; gap: 12px; text-align: center; }
.prompt-card h2 { font-size: clamp(1.6rem, 3vw, 2.6rem); letter-spacing: -0.03em; }
.prompt-card .actions { display: flex; gap: 10px; justify-content: center; margin-top: 12px; flex-wrap: wrap; }
.player-screen { gap: 12px; }
.player-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.track { color: var(--muted); font-weight: 700; font-size: 0.95rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 100%; }
.lyrics { flex: 1; min-height: 0; display: flex; flex-direction: column; justify-content: center; gap: clamp(14px, 2.4vh, 28px); overflow: hidden; padding-right: 8px; }
.lyric-prev, .lyric-next { color: var(--muted); font-size: clamp(1.3rem, 2.5vw, 2.5rem); line-height: 1.16; font-weight: 650; min-height: 1.2em; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.lyric-prev { opacity: 0.55; }
.lyric-next { opacity: 0.8; }
.lyric-current { color: #fff; font-size: clamp(2.2rem, 5.2vw, 5.6rem); line-height: 1.06; font-weight: 900; letter-spacing: -0.035em; text-wrap: balance; text-shadow: 0 0 70px rgba(255, 179, 92, 0.22); overflow-wrap: anywhere; }
.lyrics-plain { overflow-y: auto; padding-right: 12px; color: #e8ecf5; font-size: clamp(1.15rem, 2vw, 2rem); line-height: 1.5; font-weight: 600; }
.lyrics-none { color: var(--muted); font-size: clamp(1.5rem, 3vw, 2.8rem); font-weight: 700; }
.side { grid-column: 2; grid-row: 2; min-height: 0; padding: 20px 24px 20px 0; display: flex; flex-direction: column; gap: 14px; overflow: hidden; }
.video-frame { width: 100%; aspect-ratio: 16 / 9; background: #000; border: 1px solid var(--line); border-radius: 16px; overflow: hidden; flex: 0 0 auto; }
#yt-player, #yt-player iframe { width: 100%; height: 100%; display: block; border: 0; }
.now-card { background: var(--panel); border: 1px solid var(--line); border-radius: 16px; padding: 16px; display: flex; flex-direction: column; gap: 6px; align-items: flex-start; }
.now-title { font-weight: 800; font-size: 1.15rem; line-height: 1.2; }
.now-artist { color: var(--muted); font-size: 0.9rem; }
.now-badge { margin-top: 6px; }
.queue-rail { grid-column: 1 / 3; grid-row: 3; display: flex; align-items: center; gap: 12px; padding: 12px 24px 18px; overflow-x: auto; border-top: 1px solid var(--line); background: rgba(6, 8, 14, 0.72); min-width: 0; }
.q-empty { color: var(--muted); font-size: 0.95rem; }
.q-card { flex: 0 0 min(320px, 30vw); min-width: 240px; display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 10px; align-items: center; padding: 11px 12px; background: var(--panel); border: 1px solid var(--line); border-left: 4px solid var(--tier, var(--muted)); border-radius: 14px; }
.q-index { width: 26px; height: 26px; border-radius: 999px; display: grid; place-items: center; background: var(--panel2); color: var(--muted); font-weight: 800; font-size: 0.8rem; }
.q-main { min-width: 0; display: flex; flex-direction: column; gap: 3px; }
.q-title { font-weight: 750; font-size: 0.92rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.q-artist { color: var(--muted); font-size: 0.8rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.drawer { position: fixed; inset: 0; z-index: 40; background: rgba(3, 5, 10, 0.65); backdrop-filter: blur(6px); display: flex; justify-content: flex-end; }
.drawer-card { width: min(520px, 100vw); height: 100%; overflow-y: auto; background: var(--panel); border-left: 1px solid var(--line); padding: 24px; display: flex; flex-direction: column; gap: 16px; }
.drawer-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
.drawer-head h2 { font-size: 1.5rem; letter-spacing: -0.02em; }
.mic-controls { display: flex; flex-direction: column; gap: 14px; }
.mic-row { display: grid; grid-template-columns: 52px minmax(0, 1fr) auto; gap: 10px 12px; align-items: center; background: var(--panel2); border: 1px solid var(--line); border-radius: 14px; padding: 12px; }
.mic-label { font-weight: 700; font-size: 0.88rem; color: var(--text); }
.mic-row input[type="range"] { width: 100%; accent-color: var(--accent); }
.inline-check { flex-direction: row; align-items: center; gap: 6px; font-size: 0.8rem; color: var(--muted); white-space: nowrap; }
.inline-check input { accent-color: var(--accent); width: 16px; height: 16px; }
.meter { grid-column: 1 / -1; height: 8px; border-radius: 999px; background: #0a0d17; overflow: hidden; border: 1px solid var(--line); }
.meter span { display: block; width: 0; height: 100%; background: linear-gradient(90deg, #4ade80, #fbbf24 75%, #fb7185); transition: width 0.06s linear; }

/* Guest / phone */
.guest-wrap { max-width: 720px; margin: 0 auto; padding: 18px 16px 140px; display: flex; flex-direction: column; gap: 16px; }
.guest-header { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding-top: 6px; }
.guest-header h1 { font-size: clamp(1.6rem, 5vw, 2.2rem); letter-spacing: -0.04em; line-height: 1.05; margin-top: 4px; }
.panel { background: var(--panel); border: 1px solid var(--line); border-radius: 18px; padding: 18px; }
#app { display: flex; flex-direction: column; gap: 14px; }
.now-strip { display: flex; justify-content: space-between; align-items: center; gap: 12px; background: var(--panel); border: 1px solid var(--line); border-radius: 16px; padding: 12px 14px; }
.now-strip .now-title { font-size: 1rem; }
.search-row { display: flex; gap: 8px; position: sticky; top: 0; z-index: 5; padding: 6px 0; background: linear-gradient(var(--bg) 80%, transparent); }
.search-row input { flex: 1; min-width: 0; }
.result-list { display: flex; flex-direction: column; gap: 10px; }
.result { display: grid; grid-template-columns: 112px minmax(0, 1fr); gap: 12px; width: 100%; padding: 10px; background: var(--panel); border: 1px solid var(--line); border-radius: 16px; text-align: left; align-items: center; }
.result:hover { border-color: rgba(255, 255, 255, 0.2); }
.result img { width: 112px; height: 63px; object-fit: cover; border-radius: 10px; background: #000; display: block; }
.result > span { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.result-title { color: var(--text); font-weight: 750; line-height: 1.25; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.result-sub { color: var(--muted); font-size: 0.82rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.queue-section { display: flex; flex-direction: column; gap: 10px; margin-top: 4px; }
.queue-list { display: flex; flex-direction: column; gap: 10px; }
.g-card { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 10px; align-items: center; background: var(--panel); border: 1px solid var(--line); border-left: 4px solid var(--tier, var(--muted)); border-radius: 16px; padding: 12px 14px; }
.g-title { font-weight: 750; font-size: 0.95rem; line-height: 1.25; overflow-wrap: anywhere; }
.g-actions { display: flex; flex-direction: column; align-items: flex-end; gap: 6px; }
.sheet { position: fixed; left: 0; right: 0; bottom: 0; z-index: 20; display: flex; flex-direction: column; gap: 12px; background: var(--panel); border-top: 1px solid var(--line); border-radius: 24px 24px 0 0; padding: 18px 16px calc(20px + env(safe-area-inset-bottom)); box-shadow: 0 -24px 70px rgba(0, 0, 0, 0.55); max-height: 88vh; overflow-y: auto; }
.sheet-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
.sheet-head h2 { font-size: 1.05rem; font-weight: 750; line-height: 1.25; margin-top: 4px; overflow-wrap: anywhere; }

/* Setup / settings page */
.setup-wrap { max-width: 1120px; margin: 0 auto; padding: 24px 20px 80px; display: flex; flex-direction: column; gap: 18px; }
.setup-grid { display: grid; grid-template-columns: minmax(0, 1fr) 320px; gap: 18px; align-items: start; }
.setup-main { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
.setup-aside { position: sticky; top: 16px; display: flex; flex-direction: column; gap: 8px; }
.setup-step { display: flex; flex-direction: column; gap: 12px; }
.step-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
.step-head h2 { margin-top: 2px; font-size: 1.25rem; letter-spacing: -0.02em; }
.step-state { border: 1px solid var(--line); border-radius: 999px; padding: 5px 10px; font-size: 0.75rem; font-weight: 800; white-space: nowrap; color: var(--muted); }
.step-state.done { color: var(--ok); border-color: color-mix(in srgb, var(--ok) 45%, transparent); background: color-mix(in srgb, var(--ok) 10%, transparent); }
.step-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.setup-network { display: flex; flex-direction: column; gap: 10px; }
.setup-finish { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; padding-top: 4px; }
.setup-banner { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; font-weight: 650; }
.setup-room-code { font-family: var(--mono); font-size: 1.4rem; font-weight: 800; letter-spacing: 0.12em; color: var(--accent); }
.setup-aside .qr-card { width: 100%; padding: 10px; border-radius: 16px; }
.setup-meter-row { display: grid; grid-template-columns: 52px minmax(0, 1fr); gap: 10px; align-items: center; }
.setup-meter-row .meter { grid-column: auto; }
.session-gate { position: fixed; inset: 0; z-index: 35; display: flex; align-items: center; justify-content: center; padding: 24px; background: rgba(4, 6, 12, 0.78); backdrop-filter: blur(8px); }
.gate-card { display: flex; flex-direction: column; align-items: flex-start; gap: 12px; max-width: 560px; padding: 32px; background: var(--panel); border: 1px solid var(--line); border-radius: 24px; }
.gate-card h2 { font-size: clamp(1.5rem, 3vw, 2.2rem); letter-spacing: -0.03em; }

@media (max-width: 900px) {
  .host-shell { grid-template-columns: 1fr; grid-template-rows: 56px minmax(0, 1fr) auto auto; }
  .host-top { grid-column: 1; }
  .stage { grid-column: 1; grid-row: 2; padding: 16px; }
  .side { grid-column: 1; grid-row: 3; padding: 0 16px 12px; }
  .queue-rail { grid-column: 1; grid-row: 4; }
  .lobby-screen { grid-template-columns: 1fr; }
  .setup-grid { grid-template-columns: 1fr; }
  .setup-aside { position: static; }
}
```

### `cast/receiver/display.css`

```css
:root {
  --bg: #090b12;
  --panel: #131827;
  --panel2: #1b2134;
  --text: #f5f7fb;
  --muted: #96a0b5;
  --line: rgba(255, 255, 255, 0.09);
  --accent: #ffb35c;
  --ok: #4ade80;
  --bad: #fb7185;
  --font: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}
*, *::before, *::after { box-sizing: border-box; }
html, body { margin: 0; height: 100%; overflow: hidden; }
body { background: radial-gradient(1200px 700px at 15% -10%, #1b2440 0, var(--bg) 55%) fixed; color: var(--text); font-family: var(--font); -webkit-font-smoothing: antialiased; }
.display-shell { height: 100vh; display: grid; grid-template-rows: minmax(0, 1fr) auto; position: relative; }
.disp-stage { min-height: 0; padding: clamp(24px, 4vh, 48px) clamp(24px, 4vw, 56px); display: flex; flex-direction: column; }
.disp-lobby { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: clamp(28px, 5vw, 72px); align-items: center; }
.disp-qr { background: #fff; padding: 14px; border-radius: 24px; width: min(46vh, 400px); }
.disp-qr svg { display: block; width: 100%; height: auto; border-radius: 10px; }
.disp-eyebrow { color: var(--accent); text-transform: uppercase; letter-spacing: 0.14em; font-size: 0.78rem; font-weight: 800; }
.disp-join h1 { margin: 10px 0; font-size: clamp(2.5rem, 6vw, 6rem); line-height: 1; letter-spacing: -0.045em; font-weight: 900; }
.disp-url { margin: 0; font-family: var(--mono); color: var(--accent); font-size: clamp(1rem, 1.8vw, 1.6rem); word-break: break-all; }
.disp-sub { margin-top: 10px; color: var(--muted); font-size: clamp(1rem, 1.6vw, 1.4rem); }
.disp-center { justify-content: center; align-items: flex-start; gap: 14px; }
.disp-center h1 { margin: 0; font-size: clamp(2.4rem, 6vw, 6rem); line-height: 1.03; letter-spacing: -0.045em; font-weight: 900; max-width: 22ch; text-wrap: balance; }
.disp-phase { font-size: clamp(1.1rem, 2vw, 1.6rem); font-weight: 700; }
.disp-player { gap: 14px; }
.disp-meta { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.disp-track { color: var(--muted); font-weight: 700; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 100%; }
.disp-lyrics { flex: 1; min-height: 0; display: flex; flex-direction: column; justify-content: center; gap: clamp(16px, 3vh, 32px); overflow: hidden; }
.disp-prev, .disp-next { color: var(--muted); font-size: clamp(1.5rem, 3vw, 3rem); line-height: 1.15; font-weight: 650; min-height: 1.2em; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.disp-prev { opacity: 0.5; }
.disp-next { opacity: 0.8; }
.disp-current { font-size: clamp(2.6rem, 6.2vw, 7rem); line-height: 1.04; font-weight: 900; letter-spacing: -0.035em; text-wrap: balance; overflow-wrap: anywhere; text-shadow: 0 0 70px rgba(255, 179, 92, 0.22); }
.disp-plain { overflow-y: auto; font-size: clamp(1.4rem, 2.6vw, 2.8rem); line-height: 1.45; font-weight: 650; }
.disp-no-lyrics { color: var(--muted); font-size: clamp(1.8rem, 3.5vw, 3.6rem); font-weight: 700; }
.disp-stale { position: absolute; top: 16px; right: 20px; z-index: 5; padding: 8px 12px; border-radius: 999px; background: var(--panel2); border: 1px solid var(--line); color: var(--accent); font-weight: 700; font-size: 0.85rem; }
.disp-queue { display: flex; align-items: center; gap: 12px; min-height: 96px; padding: 14px 24px 20px; overflow-x: auto; border-top: 1px solid var(--line); background: rgba(6, 8, 14, 0.75); }
.disp-empty { color: var(--muted); }
.disp-q-card { flex: 0 0 min(340px, 32vw); min-width: 250px; display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 10px; align-items: center; padding: 11px 12px; background: var(--panel); border: 1px solid var(--line); border-left: 4px solid var(--tier, var(--muted)); border-radius: 14px; }
.disp-q-index { width: 26px; height: 26px; border-radius: 999px; display: grid; place-items: center; background: var(--panel2); color: var(--muted); font-weight: 800; font-size: 0.8rem; }
.disp-q-main { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.disp-q-title { font-weight: 750; font-size: 0.92rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.disp-q-artist { color: var(--muted); font-size: 0.8rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.badge { display: inline-flex; align-items: center; border-radius: 999px; padding: 5px 10px; font-size: 0.76rem; font-weight: 800; white-space: nowrap; border: 1px solid color-mix(in srgb, var(--tier, var(--muted)) 50%, transparent); color: var(--tier, var(--muted)); background: color-mix(in srgb, var(--tier, var(--muted)) 12%, transparent); }
.tier-verified { --tier: var(--ok); }
.tier-unverified { --tier: #fbbf24; }
.tier-vocal { --tier: #60a5fa; }
.tier-plain { --tier: #c4b5fd; }
.tier-none { --tier: var(--bad); }
.tier-wait { --tier: #94a3b8; }
.display-missing { padding: 40px; font-size: 1.5rem; }
@media (max-width: 900px) {
  .disp-lobby { grid-template-columns: 1fr; }
  .disp-qr { width: min(36vh, 300px); }
}
```

### `desktop/src/styles.css`

```css
:root {
  --bg: #090b12;
  --panel: #131827;
  --panel2: #1b2134;
  --text: #f5f7fb;
  --muted: #96a0b5;
  --line: rgba(255, 255, 255, 0.09);
  --accent: #ffb35c;
  --ok: #4ade80;
  --warn: #fbbf24;
  --bad: #fb7185;
  --font: ui-sans-serif, system-ui, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}
* { box-sizing: border-box; }
html, body { margin: 0; min-height: 100%; }
body {
  background: radial-gradient(900px 520px at 15% -10%, #1b2440 0, var(--bg) 55%);
  color: var(--text);
  font-family: var(--font);
  -webkit-font-smoothing: antialiased;
}
button { font: inherit; color: inherit; cursor: pointer; }
[hidden] { display: none !important; }
.shell { max-width: 720px; margin: 0 auto; padding: 26px 24px 22px; display: flex; flex-direction: column; gap: 18px; }
.header { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
.eyebrow { color: var(--accent); text-transform: uppercase; letter-spacing: 0.14em; font-size: 0.72rem; font-weight: 800; }
h1 { margin: 4px 0 0; font-size: 2rem; letter-spacing: -0.04em; line-height: 1; }
.version { font-family: var(--mono); font-size: 0.8rem; color: var(--muted); border: 1px solid var(--line); border-radius: 999px; padding: 5px 9px; }
.tiles { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }
.tile { background: var(--panel); border: 1px solid var(--line); border-radius: 16px; padding: 14px; min-width: 0; }
.tile-label { color: var(--muted); font-size: 0.75rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.1em; }
.tile-value { margin-top: 6px; font-size: 0.95rem; font-weight: 750; line-height: 1.25; overflow-wrap: anywhere; }
.ok { color: var(--ok); }
.warn { color: var(--warn); }
.bad { color: var(--bad); }
.warning, .error { margin: 0; padding: 12px 14px; border-radius: 12px; font-size: 0.88rem; line-height: 1.4; border: 1px solid var(--line); background: var(--panel); }
.warning { color: var(--warn); border-color: rgba(251, 191, 36, 0.35); }
.error { color: var(--bad); border-color: rgba(251, 113, 133, 0.35); }
.actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
button {
  border: 1px solid var(--line);
  background: var(--panel2);
  border-radius: 12px;
  padding: 11px 14px;
  font-weight: 700;
  line-height: 1;
}
button:hover:not(:disabled) { background: #232b43; }
button:disabled { opacity: 0.45; cursor: default; }
button.primary { background: var(--accent); color: #211405; border-color: transparent; }
button.primary:hover:not(:disabled) { background: #ffc37e; }
.actions.secondary button { background: transparent; }
.footer { color: var(--muted); font-size: 0.78rem; line-height: 1.5; }
code { font-family: var(--mono); color: var(--text); font-size: 0.78rem; overflow-wrap: anywhere; }
.update-panel { background: var(--panel); border: 1px solid var(--line); border-radius: 16px; padding: 16px; display: flex; flex-direction: column; gap: 10px; }
.update-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
h2 { margin: 3px 0 0; font-size: 1.1rem; letter-spacing: -0.02em; }
.small { font-size: 0.84rem; }
.muted { color: var(--muted); }
.update-notes { white-space: pre-wrap; max-height: 140px; overflow-y: auto; }
.progress { height: 8px; border-radius: 999px; background: #0a0d17; border: 1px solid var(--line); overflow: hidden; }
.progress span { display: block; height: 100%; width: 0; background: var(--accent); transition: width 0.12s linear; }
.panel { background: var(--panel); border: 1px solid var(--line); border-radius: 16px; padding: 16px; display: flex; flex-direction: column; gap: 10px; }
.check-row { display: flex; align-items: center; gap: 8px; font-size: 0.88rem; color: var(--text); }
.check-row input { accent-color: var(--accent); width: 16px; height: 16px; }
pre { margin: 0; padding: 12px; background: #0a0d17; border: 1px solid var(--line); border-radius: 10px; color: var(--text); font-family: var(--mono); font-size: 0.76rem; white-space: pre-wrap; max-height: 220px; overflow: auto; }
.about p { margin: 0; line-height: 1.5; }
```
