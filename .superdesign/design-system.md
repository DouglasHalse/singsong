# SingSong — Design System (shipped baseline: current functional UI)

**Phase of this file.** It documents the UI that ships today (plan Tasks 1–21) — the baseline context Task 22
step 2 asks for. Douglas chose the **Midnight Minimal** direction on 2026-12-26; that system is
`.superdesign/design-systems/midnight-minimal.md` (single source for the design-update task once Task 22
step 7 copies it over this file; final design approval is pending — `docs/design/README.md`). Nothing under
`singsong/`, `desktop/` or `cast/` implements Midnight Minimal yet.

**Primary target context bundle (TV host, 16:9):** `.superdesign/contexts/tv-host.md`.

**Sources** (line numbers below point at these files at `singsong-build` commit `864819c`; app code unchanged
since `5f4a47f`; token dump in `.superdesign/init/theme.md`):

- `singsong/web/static/app.css` — guest phone, TV host, setup page (221 lines)
- `cast/receiver/display.css` — `/display` and the Cast web receiver (58 lines)
- `desktop/src/styles.css` — Tauri control center (68 lines, imported by `desktop/src/main.js:7` via Vite)

Vanilla HTML + CSS + ES modules. No framework, no Tailwind, no CSS build step (only the desktop app runs
Vite). The three stylesheets repeat the same `:root` tokens instead of sharing one file.

## 1. Product context and surfaces

| Surface | Route / file | Viewport | Job |
|---|---|---|---|
| TV host screen | `/host` — `singsong/web/host.html` + `js/host.js` | 1920×1080, full screen, no scrollbars | Lobby QR, preparing progress, no-lyrics prompt, or the current song's lyrics + queue; host controls in the top bar |
| Guest phone ("controller") | `/` — `singsong/web/index.html` + `js/guest.js` | 390×844 | Search YouTube, confirm artist/title in a bottom sheet, add to queue, remove waiting songs, see what is playing |
| Setup / settings | `/start` — `singsong/web/start.html` + `js/setup.js` | desktop browser (max-width 1120px) | YouTube Premium check, mic selection + meters, guest network/QR check, optional Cast App ID |
| TV display + Cast receiver | `/display` — `display.html` + `js/display.js`; `cast/receiver/index.html` + `receiver.js` | 1920×1080 TV | Mirror lobby QR, preparing/prompt, lyrics and queue for the room; no host controls; clock-driven (`display-core.js`) |
| Desktop control center | `desktop/index.html` + `src/main.js` (Tauri 2, Vite) | 760×660 window | Start/stop sidecar, open host/setup windows, updates, autostart, diagnostics, about |

## 2. Aesthetic — dark stage / late-night control room

- Near-black ink page `#090b12` with one soft radial wash: `body { background: radial-gradient(1200px 700px at
  15% -10%, #1b2440 0, var(--bg) 55%) fixed }` (app.css:20; same on display.css:16; smaller
  `900px 520px` on desktop/src/styles.css:18).
- Elevated surfaces are flat panels (`--panel #131827`, `--panel2 #1b2134`) with 1px hairline borders
  (`--line rgba(255,255,255,0.09)`). No glass, no gradients on surfaces except the body wash, the preparing
  bar and the mic meter.
- One warm amber accent `--accent #ffb35c`: eyebrows, primary button fill, room code, guest URL, focus ring,
  lyric glow, desktop progress bar. Everything else is ink, text white and muted blue-grey.
- Two translucent chrome strips: top bar `rgba(9, 11, 18, 0.72)` (app.css:96), queue rail
  `rgba(6, 8, 14, 0.72)` (app.css:144) / `0.75` on display (display.css:40). Overlays use blurred dark
  scrims: drawer `rgba(3, 5, 10, 0.65)` + `backdrop-filter: blur(6px)` (app.css:151), session gate
  `rgba(4, 6, 12, 0.78)` + `blur(8px)` (app.css:208).
- System fonts only — no webfont is linked or `@font-face`d anywhere in `singsong/web`, `cast/receiver`,
  `desktop/src` or `desktop/index.html`.
- The only bright solids: white `.qr-card` / `.disp-qr` and the white `.toast` pill.

## 3. Color tokens

Defined in `:root` of app.css:1-15 (display.css:1-13, desktop/src/styles.css:1-14 omit some):

| Token | Value | Defined | Used for |
|---|---|---|---|
| `--bg` | `#090b12` | app.css:2, display.css:2, desktop:2 | page background |
| `--bg2` | `#0e1220` | app.css:3 | secondary background token (no rule references it — dead token) |
| `--panel` | `#131827` | app.css:4, display.css:3, desktop:3 | cards, panels, rails, drawer, sheet |
| `--panel2` | `#1b2134` | app.css:5, display.css:4, desktop:4 | buttons, inputs, nested rows, meter track bg, `.q-index` |
| `--text` | `#f5f7fb` | app.css:6, display.css:5, desktop:5 | primary text |
| `--muted` | `#96a0b5` | app.css:7, display.css:6, desktop:6 | secondary text, artist lines, hints, prev/next lyrics |
| `--line` | `rgba(255, 255, 255, 0.09)` | app.css:8, display.css:7, desktop:7 | every hairline border |
| `--accent` | `#ffb35c` | app.css:9, display.css:8, desktop:8 | eyebrow, primary button, room code, URLs, focus ring, progress, slider accent |
| `--accent-ink` | `#211405` | app.css:10 (desktop hard-codes `#211405` at desktop:51) | text on accent fills |
| `--ok` | `#4ade80` | app.css:11, display.css:9, desktop:9 | success, verified tier, meter start, Done chips |
| `--warn` | `#fbbf24` | desktop:10 | desktop `.warn`, warning banner (app.css uses the literal `#fbbf24` for the meter mid-stop and tier-unverified) |
| `--bad` | `#fb7185` | app.css:12, display.css:10, desktop:11 | errors, no-lyrics tier, meter end |
| `--font` | `ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif` | app.css:13, display.css:11, desktop:12 (desktop stack omits `-apple-system`) | all text |
| `--mono` | `ui-monospace, SFMono-Regular, Menlo, Consolas, monospace` | app.css:14, display.css:12, desktop:13 | room chip/code, guest URL, version pill, `<code>`, `<pre>` |

Literal colors used without a token:

| Value | Where | app.css |
|---|---|---|
| `#1b2440` | body glow origin | 20 |
| `#232b43` | `.btn:hover` background (desktop:49 `button:hover`) | 49 |
| `rgba(255,255,255,0.16)` | `.btn:hover` border | 49 |
| `#ffc37e` | `.btn.primary:hover` (desktop:52) | 53 |
| `#6f7a90` | input placeholder | 65 |
| `#fff` / `#111` | toast background / text | 69 |
| `#fff` | `.lyric-current` text | 134 |
| `#e8ecf5` | `.lyrics-plain` text | 135 |
| `#000` | `.video-frame` and `.result img` background | 138, 177 |
| `rgba(251,113,133,0.35)` | `.prompt-card` border (desktop:39 `.error` border) | 124 |
| `#ff8d6b` | preparing bar gradient end | 120 |
| `#0a0d17` | meter / desktop progress / `<pre>` background | 161, desktop:62, desktop:67 |
| `rgba(255,255,255,0.2)` | `.result:hover` border | 176 |

### 3.1 Tier palette

Classes app.css:80-85 (= display.css:48-53); labels in `singsong/web/static/js/shared.js:1-27` and the same
map copied in `cast/receiver/display-core.js:4-30`. Consumed as `--tier` by `.badge` / `.q-badge`
(app.css:73-79): `border: 1px solid color-mix(in srgb, var(--tier) 50%, transparent)`, `color: var(--tier)`,
`background: color-mix(in srgb, var(--tier) 12%, transparent)`, radius 999px, padding 5px 10px, 0.76rem/800.

| Tier key | Class | `--tier` | Full label | Short label |
|---|---|---|---|---|
| `instrumental_verified` | `.tier-verified` | `var(--ok)` `#4ade80` | `Instrumental · verified sync` | `Verified` |
| `instrumental_unverified` | `.tier-unverified` | `#fbbf24` | `Instrumental · sync unverified` | `Instrumental` |
| `vocal_synced` | `.tier-vocal` | `#60a5fa` | `Original vocals · synced lyrics` | `Vocals` |
| `plain_lyrics` | `.tier-plain` | `#c4b5fd` | `Lyrics only · no timings` | `Text only` |
| `no_lyrics` | `.tier-none` | `var(--bad)` `#fb7185` | `No lyrics · skip suggested` | `No lyrics` |
| (not ready) | `.tier-wait` | `#94a3b8` | phase label from `PHASE_LABEL[]` (`shared.js:29-35`) | same |

`itemStatus(item)` (`shared.js:53-59`) returns `TIER_META[tier]` only when `phase === "ready"`, otherwise the
phase label with `.tier-wait`. Queue cards also paint `border-left: 4px solid var(--tier, var(--muted))`
(app.css:146, display.css:42, app.css:183 guest).

### 3.2 Contrast ratios (computed, WCAG 2.x relative luminance)

| Foreground on background | Ratio | Verdict |
|---|---|---|
| `--text #f5f7fb` on `--bg #090b12` | 18.33 | AAA |
| `--text` on `--panel #131827` | 16.49 | AAA |
| `--text` on `--panel2 #1b2134` | 14.90 | AAA |
| `--text` on `.btn:hover #232b43` | 13.07 | AAA |
| `--muted #96a0b5` on `--bg` | 7.48 | AAA |
| `--muted` on `--panel` | 6.73 | AA |
| `--muted` on `--panel2` | 6.08 | AA |
| `--accent #ffb35c` on `--bg` | 11.10 | AAA |
| `--accent` on `--panel` | 9.98 | AAA |
| `--accent` on `--panel2` | 9.02 | AAA |
| `--accent-ink #211405` on `--accent` | 10.16 | AAA |
| `--accent-ink` on `--accent` hover `#ffc37e` | 11.45 | AAA |
| `.lyric-current #fff` on `--bg` | 19.66 | AAA |
| `.lyrics-plain #e8ecf5` on `--bg` | 16.61 | AAA |
| `.toast` `#111` on `#fff` | 18.88 | AAA |
| placeholder `#6f7a90` on `--panel2` | 3.70 | fails AA (placeholder only) |
| `.tier-verified #4ade80` on `--panel` | 10.15 | AAA |
| `.tier-unverified #fbbf24` on `--panel` | 10.59 | AAA |
| `.tier-vocal #60a5fa` on `--panel` | 6.95 | AA |
| `.tier-plain #c4b5fd` on `--panel` | 9.58 | AAA |
| `.tier-none #fb7185` on `--panel` | 6.57 | AA |
| `.tier-wait #94a3b8` on `--panel` | 6.90 | AA |
| tier text on its own 12% tint over `--panel` | 5.54–8.33 | AA/AAA |

## 4. Typography

- Family: one system sans stack (`--font`, app.css:13) for every text node; `--mono` for room chip/code,
  guest URL, setup room code, version pill, `<code>`, `<pre>`. No webfonts.
- Base: `body { -webkit-font-smoothing: antialiased }` (app.css:23), no line-height reset; `h1, h2, h3, p {
  margin: 0 }` (app.css:27).
- Headline style: heavy weights (800–900) with tight negative tracking — `h1`/`.prep-title`/`.lobby-copy h1`
  use `-0.045em`, `.brand`/`.lyric-current`/`.gate-card h2` `-0.03em` to `-0.035em`.
- Kicker style `.eyebrow`: uppercase, 0.72rem, 800, `letter-spacing: 0.14em`, `--accent` (app.css:29).
- Buttons: weight 700, `line-height: 1` (app.css:44-45).

Scale (selector → rule → resolved px at 1920 wide; `clamp()` upper bounds win at 1920):

| Selector | Rule | @1920 | app.css |
|---|---|---|---|
| `.lobby-copy h1`, `.prep-title` | `clamp(2.2rem, 5vw, 5rem)`, 900, lh 1 / 1.02 | 80px | 112, 117 |
| `.lyric-current` | `clamp(2.2rem, 5.2vw, 5.6rem)`, 900, lh 1.06 | 89.6px | 134 |
| `.lyric-prev`, `.lyric-next` | `clamp(1.3rem, 2.5vw, 2.5rem)`, 650, lh 1.16 | 40px | 131 |
| `.lyrics-none` | `clamp(1.5rem, 3vw, 2.8rem)`, 700 | 44.8px | 136 |
| `.prompt-card h2` | `clamp(1.6rem, 3vw, 2.6rem)` | 41.6px | 125 |
| `.lyrics-plain` | `clamp(1.15rem, 2vw, 2rem)`, 600, lh 1.5 | 32px | 135 |
| `.prep-phase` | 1.05rem, 700 | 16.8px | 122 |
| `.brand` | 1.3rem, 900, -0.03em | 20.8px | 98 |
| `h2` (app default) | 1.15rem, -0.01em | 18.4px | 28 |
| `.now-title` | 1.15rem, 800, lh 1.2 | 18.4px | 141 |
| `.track` | 0.95rem, 700 | 15.2px | 129 |
| `.q-empty` | 0.95rem | 15.2px | 145 |
| `.q-title` | 0.92rem, 750 | 14.7px | 149 |
| `.now-artist` | 0.9rem | 14.4px | 142 |
| `.small` | 0.86rem | 13.8px | 31 |
| `.join-hint`, `.steps span` | 0.86rem | 13.8px | 104, 115 |
| `.q-artist`, `.mic-label`(.88rem) | 0.8rem / 0.88rem | 12.8 / 14.1px | 150, 157 |
| `.room-chip` | 0.78rem mono, 0.08em | 12.5px | 99-103 |
| `.badge` | 0.76rem, 800 | 12.2px | 75 |
| `.step-state` | 0.75rem, 800 | 12.0px | 198 |
| `.eyebrow` | 0.72rem, 800, 0.14em | 11.5px | 29 |
| `.drawer-head h2` | 1.5rem, -0.02em | 24px | 154 |
| `.step-head h2` | 1.25rem, -0.02em | 20px | 197 |
| `.guest-header h1` | `clamp(1.6rem, 5vw, 2.2rem)`, -0.04em | 35.2px | 167 |
| `.gate-card h2` | `clamp(1.5rem, 3vw, 2.2rem)`, -0.03em | 35.2px | 210 |
| `.disp-current` (display.css) | `clamp(2.6rem, 6.2vw, 7rem)`, 900 | 112px | display.css:36 |
| `.disp-prev`, `.disp-next` | `clamp(1.5rem, 3vw, 3rem)`, 650 | 48px | display.css:33 |
| `.disp-join h1`, `.disp-center h1` | `clamp(2.5rem, 6vw, 6rem)`, 900 | 96px | display.css:23, 27 |
| desktop `h1` | 2rem, -0.04em | 32px | desktop:28 |
| desktop `.tile-value` | 0.95rem, 750 | 15.2px | desktop:33 |
| desktop `.tile-label` | 0.75rem, 700, uppercase, 0.1em | 12px | desktop:32 |

## 5. Spacing and layout

- 4px-based scale; the spacing literals used (gaps and paddings) are 3, 4, 6, 8, 10, 12, 14, 16, 18, 20, 24,
  26, 28, 32px (e.g. `.btn` padding `10px 16px` app.css:43, `.host-top` gap 18px:95, `.screen`/
  `.queue-section` gaps 10-14px).
- No spacing tokens/variables — every value is a literal.

| Shell | Rule | app.css |
|---|---|---|
| Host grid | `grid-template-columns: minmax(0, 1fr) minmax(280px, 28vw)`; rows `64px minmax(0, 1fr) minmax(132px, 22vh)`; `height: 100vh` | 89-93 |
| Host top bar | `gap: 18px; padding: 0 24px`; `.top-actions` `margin-left: auto; gap: 8px` | 94-105 |
| Host stage | `padding: 24px 28px`, flex column `.screen { flex: 1 }` | 106-107 |
| Lobby | grid `auto minmax(0, 1fr)`, `gap: clamp(24px, 4vw, 56px)`, centred; `.lobby-copy` gap 14px, max-width 760px | 108-115 |
| Preparing | `justify-content: center; gap: 14px; max-width: 1000px`; title `max-width: 20ch`; bar `width: min(560px, 80%)` | 116-122 |
| Prompt | centred; card max-width 720px, padding `clamp(24px, 4vw, 40px)` | 123-126 |
| Player | `.player-screen` gap 12px; `.lyrics` centred flex column, `gap: clamp(14px, 2.4vh, 28px)` | 127-136 |
| Side rail | `padding: 20px 24px 20px 0; gap: 14px` | 137-143 |
| Queue rail | `gap: 12px; padding: 12px 24px 18px; overflow-x: auto` | 144-150 |
| Mic drawer | fixed inset 0, card `width: min(520px, 100vw)`, `padding: 24px; gap: 16px` | 151-162 |
| Guest page | `.guest-wrap` max-width 720px, `padding: 18px 16px 140px`, gap 16px; `#app` gap 14px | 165-169 |
| Guest rows | `.result` grid `112px minmax(0, 1fr)`, padding 10px, gap 12px; thumb 112×63, radius 10px | 175-178 |
| Bottom sheet | fixed bottom, `border-radius: 24px 24px 0 0`, `padding: 18px 16px calc(20px + env(safe-area-inset-bottom))`, `max-height: 88vh` | 186 |
| Setup page | `.setup-wrap` max-width 1120px, `padding: 24px 20px 80px`, gap 18px; grid `minmax(0, 1fr) 320px`, gap 18px; aside sticky top 16px | 191-194 |
| Display | `.display-shell` grid rows `minmax(0, 1fr) auto`, `height: 100vh`; `.disp-stage` padding `clamp(24px, 4vh, 48px) clamp(24px, 4vw, 56px)`; `.disp-lobby` grid `auto minmax(0, 1fr)`, gap `clamp(28px, 5vw, 72px)`; `.disp-lyrics` gap `clamp(16px, 3vh, 32px)`; `.disp-queue` `min-height: 96px; padding: 14px 24px 20px` | display.css:17-46 |
| Desktop | `.shell` max-width 720px, `padding: 26px 24px 22px`, gap 18px; `.tiles` 3 columns gap 10px | desktop:25, 30 |

Breakpoint: a single `@media (max-width: 900px)` on app.css:212-221 (host collapses to one column: 56px top,
stage 16px padding, side, queue; lobby one column; setup one column, aside static) and display.css:55-58
(lobby one column, QR `min(36vh, 300px)`). Nothing between 900px and 1920px, nothing for >1920px, and the
desktop window has no media query.

## 6. Radii and borders

All borders are 1px `var(--line)`; no 2px/3px borders except the queue-card tier edge.

| Radius | Selectors | app.css / display.css / desktop |
|---|---|---|
| 9px | `.btn.tiny` | 55 |
| 10px | `.qr-card svg`, `.result img`, desktop `pre` | 110, 177, desktop:67 |
| 12px | `.btn`, text/search inputs & selects, desktop `button`, desktop `.warning`/`.error` | 42, 61, desktop:44, desktop:37 |
| 14px | `.q-card`, `.mic-row`, `.disp-q-card` | 146, 156, display.css:42 |
| 16px | `.video-frame`, `.now-card`, `.now-strip`, `.result`, `.g-card`, `.setup-aside .qr-card`, desktop `.tile`/`.update-panel`/`.panel` | 138, 140, 170, 175, 183, 205, desktop:31/56/64 |
| 18px | `.panel` (guest) | 168 |
| 24px | `.qr-card`, `.prompt-card`, `.sheet` (top corners), `.gate-card`, `.disp-qr` | 109, 124, 186, 209, display.css:20 |
| 999px | `.toast`, `.badge`/`.q-badge`, `.room-chip`/`.room-pill`, `.steps span`, `.step-state`, `.prep-bar`, `.meter`, `.q-index`, `.version`, `.disp-stale`, desktop `.progress` | 69, 74, 101, 115, 198, 119, 161, 147, desktop:29, display.css:39, desktop:62 |

## 7. Elevation and light

- `.qr-card` / `.disp-qr`: `box-shadow: 0 30px 80px rgba(0,0,0,0.35)` (app.css:109; display.css:20 has none).
- `.toast`: `0 12px 40px rgba(0,0,0,0.45)` (app.css:70).
- `.sheet`: `0 -24px 70px rgba(0,0,0,0.55)` (app.css:186).
- `.drawer` scrim `backdrop-filter: blur(6px)` (app.css:151), `.session-gate` scrim `blur(8px)` (app.css:208).
- Text glow: `.lyric-current` / `.disp-current` `text-shadow: 0 0 70px rgba(255, 179, 92, 0.22)` (app.css:134,
  display.css:36).
- No other box-shadows exist; panels are separated by hairline borders and background step only.

## 8. Component inventory

DOM strings live in the ES modules (template literals), CSS in the files cited. Full source:
`.superdesign/init/components.md` (primitives) and `.superdesign/init/layouts.md` (shells).

| Component | Markup source | CSS | Notes / states |
|---|---|---|---|
| Button `.btn` | `host.js:27-31`, `mic-panel.js:68-73`, `guest.js:48`, `start.html:30-90` | app.css:34-56 | variants: default (`--panel2`), `.primary` (accent fill, `--accent-ink`), `.ghost` (transparent), `.tiny` (7×10px, 0.78rem); hover `#232b43` + border 0.16; `:active translateY(1px)`; `:disabled` opacity .45; focus ring 2px `--accent` offset 2px |
| Inputs / selects | `guest.js` search, `start.html` labels, `mic-panel.js:101` range | app.css:57-66 | `--panel2` fill, 1px `--line`, radius 12px, padding `12px 14px`, 1rem; placeholder `#6f7a90`; `label` is a column flex with 6px gap, 0.82rem muted |
| Tier badge `.badge` / `.q-badge` | `host.js:167,225,235`, `guest.js:29,47`, `display-core.js:146,194` | app.css:73-85, display.css:47-53 | tier colour text + 50% border + 12% fill, 999px, 0.76rem/800 |
| Eyebrow / text utilities | everywhere | app.css:29-33 | `.eyebrow`, `.muted`, `.small`, `.error`, `.hidden` |
| Toast `.toast` | `host.js:50,110-118`, `index.html:53` | app.css:67-72 | fixed bottom-centre white pill, `#111` text, z 50, auto-hide 3.5s (host) / 3.2s (guest) |
| Panel `.panel` / `.now-card` / `.now-strip` | `start.html:19-102`, `host.js:232-235`, `guest.js:29` | app.css:168, 140-143, 170-171 | flat `--panel` card, 1px `--line` |
| Queue card `.q-card` (host) | `host.js:154-171` | app.css:146-150 | grid `auto 1fr auto`; `.q-index` 26px circle; title/artist ellipsis; 4px tier left border; fixed-basis `min(320px, 30vw)`, min 240px |
| Queue card `.disp-q-card` (display) | `display-core.js:136-150` | display.css:42-46 | same shape, `min(340px, 32vw)`, min 250px |
| Guest queue card `.g-card` | `guest.js:38-52` | app.css:183-185 | title + artist · duration, badge + `Remove` `.btn.tiny`, 4px tier edge |
| Lyrics view `.lyrics` | `host.js:224-227` → `lyrics-view.js:27-39` | app.css:130-136 | 3-line stack `.lyric-prev` / `.lyric-current` / `.lyric-next`; unsynced `.lyrics-plain`; missing `.lyrics-none` |
| Display lyrics `.disp-lyrics` | `display-core.js:152-162,195` | display.css:32-38 | same 3-line contract with `.disp-*` classes |
| Now singing `.now-card` | `host.js:230-236` | app.css:140-143 | eyebrow "Now singing", `.now-title`, `.now-artist`, `.now-badge` |
| Video frame `.video-frame` | `host.js:36,260-264` | app.css:138-139 | 16:9 black box, radius 16px, holds `#yt-player` iframe |
| Queue rail `.queue-rail` | `host.js:154-171` | app.css:144-145 | horizontal strip, `.q-empty` line when empty |
| Lobby screen | `host.js:173-184` | app.css:108-115 | `.qr-card` + `.lobby-copy` (eyebrow, h1, `.lobby-url`, muted note, `.steps` pills) |
| Preparing screen | `host.js:186-195` | app.css:116-122 | `.prep-title`, `.prep-artist`, `.prep-bar` (8px track, sliding 38% segment), `.prep-phase`, ghost skip |
| No-lyrics prompt `.prompt-card` | `host.js:197-207` | app.css:123-126 | pink 1px border, centred, primary `Skip song` + ghost `Play anyway` |
| Session gate `.session-gate` / `.gate-card` | `host.js:41-48,94-108` | app.css:208-210 | full-screen blurred overlay, z 35, primary `Enable sound & microphones` |
| Mic drawer `.drawer` | `mic-panel.js:64-105` | app.css:151-162 | right-hand 520px sheet, `.mic-row` grid `52px 1fr auto`: label, gain range 0–1.5, Mute checkbox, `.meter`; z 40 |
| Meter `.meter` | `mic-panel.js:103`, `start.html:49-50` | app.css:161-162 | 8px bar, `#0a0d17` track, green→amber→red gradient fill, width transition 0.06s |
| Search row `.search-row` | `index.html:27-30` | app.css:172-173 | sticky top, `gap: 8px`, gradient mask to `--bg` |
| Search result `.result` | `guest.js:60-70` | app.css:175-180 | 112×63 thumb, 2-line clamped title, channel · duration |
| Bottom sheet `.sheet` | `index.html:40-51` | app.css:186-188 | fixed bottom form (artist, title, `Add to queue`), top radius 24px, safe-area padding, z 20 |
| Setup step `.panel.setup-step` | `start.html:23-85` | app.css:195-207 | `.step-head` + `.step-state` (`Pending` / `Done` / `Off`; `.done` tinted `--ok`), `.step-actions`, `.setup-meter-row` |
| Join info aside | `start.html:94-102` | app.css:194, 205 | `.setup-room-code` (mono 1.4rem accent), guest URL, white `.qr-card` |
| Small status helpers | `shared.js:1-79` | — | `TIER_META`, `PHASE_LABEL`, `esc()`, `formatDuration()`, `itemStatus()`, `parseSongMetadata()` |
| Display shell | `display-core.js:164-199`, `display.html`, `cast/receiver/index.html` | display.css:17-54 | `.display-shell` → `.disp-stage` (lobby / `.disp-center` / `.disp-player`) + `.disp-queue` footer; `.disp-stale` pill; `.display-missing` fallback text |
| Control center | `desktop/index.html`, `main.js` | desktop/src/styles.css | `.shell` → `.header` (eyebrow, h1, `.version` pill), `.tiles` (3 `.tile`), `.warning`/`.error`, `.actions` rows, `.update-panel` + `.progress`, `.panel` settings/diagnostics (`pre`), `.about`, `.footer` |

## 9. Interaction conventions

- Focus: `:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px }` on buttons, inputs,
  selects (app.css:56). The desktop app has no focus rule.
- Buttons are real `<button>` / `<a>` elements; the host top bar uses hidden ghosts and shows them per state
  (`hidden` attribute; `[hidden] { display: none !important }` app.css:17, desktop:24).
- The host screen is a live SSE client: `EventSource('/api/events?room=…')` → `state` event → `render()`
  (`host.js:339-344`); playback position is reported every 1000ms (`host.js:104-106`) and pushes the display
  snapshot to Cast (`host.js:138-144`).
- Stage re-render is keyed by `stageKey`, so typing-free state updates do not rebuild the stage
  (`host.js:270-273`); the lyric list is the only element updated per animation frame (`player.js:149-171`).
- The session gate must be dismissed by a click before audio/mics start (browser autoplay rule) — the gate
  has no keyboard shortcut beyond tabbing to its button.
- Guest phone: sticky search row; result opens the bottom sheet for metadata confirmation; `Remove` only on
  waiting songs; duplicate adds return 409 and surface as a toast text.
- Setup: steps are independent `.panel`s with their own state chip; the page is re-fetched through
  `/api/setup` and the "Finish setup" button posts `/api/setup/complete`.
- Display: clock-synced from `/api/time` (3 samples, best RTT) and driven by `/api/display/events`;
  `Waiting for the host…` appears when playback reports go stale.

## 10. Motion

Exactly four time-based rules exist in the three stylesheets:

| Rule | Value | File |
|---|---|---|
| `.btn` transition | `background .15s ease, border-color .15s ease, transform .05s ease`; `:active translateY(1px)` | app.css:47, 50 |
| `.prep-bar span` | `prep-slide 1.2s ease-in-out infinite alternate`; `@keyframes prep-slide { from translateX(0) to translateX(165%) }` | app.css:120-121 |
| `.meter span` | `transition: width 0.06s linear` (driven by rAF in `mic-panel.js:107-113`) | app.css:162 |
| desktop `.progress span` | `transition: width 0.12s linear` | desktop:63 |

Everything else is an instant DOM swap. There is no `prefers-reduced-motion` rule anywhere in the web, cast or
desktop code, and no transition on the drawer/sheet/toast open/close (`hidden` toggles only).

## 11. Gaps (factual, for the design-update brief)

1. TV meta text resolves to 11.5–15.2px at 1920 (see §4) — the main legibility gap on the host screen.
2. No safe-area / overscan rule; queue cards sit 18px from the bottom screen edge.
3. No transition between host stage states, no lyric-line transition, no sheet/drawer animations.
4. No `prefers-reduced-motion` handling.
5. Lyric hierarchy leans on opacity (`.lyric-prev` .55, `.lyric-next` .8) rather than size/weight.
6. One flat theme and one accent (`#ffb35c`) across five surfaces; system fonts only; `--bg2` is unused.
7. Input placeholder `#6f7a90` on `--panel2` is 3.70:1 (below AA).
8. Desktop focus states are the browser default (no `:focus-visible` rule).
9. The host top bar has no microphone-status indicator; mic state is only inside the drawer.
10. `app.css` has one breakpoint (900px): below it the host collapses to a phone-like single column; the
    desktop window (760×660) has no responsive rule for narrow widths.

## 12. Traceability index

| What | Where |
|---|---|
| Tokens | app.css:1-15 · display.css:1-13 · desktop/src/styles.css:1-14 |
| Tier palette | app.css:80-85 · display.css:48-53 · shared.js:1-27 · display-core.js:4-30 |
| Host grid & chrome | app.css:88-105 · host.js:21-50 |
| Host stage screens | app.css:106-136 · host.js:173-228 |
| Host state machine | host.js:238-278 (`render`), 245-256 (`stageKey`), 280-314 (`advance`/fallback) |
| Lyric rendering | player.js:149-171 · lyrics-view.js:27-39 · display-core.js:152-162 |
| Display shell | display.css:17-54 · display-core.js:164-199 · display.js:28-50 |
| Guest phone | app.css:165-188 · index.html · guest.js |
| Setup page | app.css:190-207 · start.html · setup.js |
| Desktop control center | desktop/src/styles.css · desktop/index.html · desktop/src/main.js |
| Token/component analysis | `.superdesign/init/theme.md`, `components.md`, `layouts.md`, `pages.md`, `routes.md`, `extractable-components.md` |
| TV host target context | `.superdesign/contexts/tv-host.md` |
