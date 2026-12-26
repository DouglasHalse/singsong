# TV host context bundle — 16:9 karaoke host screen (`/host`)

Primary target for the Superdesign exploration (plan Task 22): the TV-facing surface the room looks at.
Source: `singsong/web/host.html`, `singsong/web/static/app.css`, `singsong/web/static/js/host.js`,
`player.js`, `lyrics-view.js`, `cast-sender.js`. Line references are against these files at
`singsong-build` commit `864819c` (app code unchanged since `5f4a47f`). The design system this target
ships with is `.superdesign/design-system.md`; token and component details live there.

## 1. Viewport and aspect ratio

| Item | Value | Source |
|---|---|---|
| Reference viewport | 1920×1080, 16:9, full screen, no browser chrome | task target; `.host-body { overflow: hidden; height: 100vh; }` app.css:88 |
| Root font size | browser default 16px (`rem` base, no `html { font-size }` override) | app.css:18 |
| ≤ 900px | single column: 56px top, stage, side, queue | `@media (max-width: 900px)` app.css:212-221 |

Grid boxes at 1920×1080 (computed from `.host-shell` app.css:89-93):

| Region | Size @1920×1080 | Notes |
|---|---|---|
| `.host-top` (top bar) | 1920 × 64 (5.9% of height) | `padding: 0 24px`, `gap: 18px` (app.css:94-97) |
| `.stage` (left column, row 2) | 1382.4 × 778.4 (72% of width) | `padding: 24px 28px` → content box 1326.4 × 730.4 (app.css:106) |
| `.side` (right column, row 2) | 537.6 × 778.4 (28vw) | `padding: 20px 24px 20px 0` → inner 513.6 wide; `.video-frame` 16:9 → 513.6 × 288.9 (app.css:137-138) |
| `.queue-rail` (full width, row 3) | 1920 × 237.6 (22vh, min 132px) | `padding: 12px 24px 18px`, cards `flex: 0 0 min(320px, 30vw)` = 320px, `min-width: 240px`, `overflow-x: auto` (app.css:144-146) |

Row 2 takes the remaining 778.4px: `grid-template-rows: 64px minmax(0, 1fr) minmax(132px, 22vh)`.

## 2. Safe areas

The shipped CSS defines no overscan / safe-area token. Measured clearance of primary content from the screen
edge:

- top bar content: 24px left/right (app.css:95), vertically centred in the 64px row;
- stage content: 28px from the left edge, 24px below the top bar (app.css:106);
- queue rail cards: 24px left/right, 18px from the bottom edge (app.css:144) — the tightest edge margin;
- QR card: `width: min(38vh, 360px)` = 360px, `padding: 14px` white border around the code (app.css:109);
- lobby grid gap `clamp(24px, 4vw, 56px)` = 56px at 1920 (app.css:108).

Design rule for a TV redesign (a constraint for new work, not a shipped value): broadcast overscan is
commonly 5% per side — 96px horizontal, 54px vertical at 1920×1080. Keep lyrics, titles, QR, room code,
URL and host controls inside that inset; backgrounds and glow may bleed to the edge. Never place primary
text closer to an edge than the 24/28px paddings the build already uses.

## 3. Typography resolved at 1920×1080

`--font` = `ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif`
(app.css:13); `--mono` = `ui-monospace, SFMono-Regular, Menlo, Consolas, monospace` (app.css:14). No webfont
is loaded on any page. 1rem = 16px; every TV `clamp()` resolves to its upper bound at 1920 (5.2vw = 99.8px >
5.6rem = 89.6px).

| Element (selector) | Rule | Resolved @1920 | app.css |
|---|---|---|---|
| current lyric `.lyric-current` | `clamp(2.2rem, 5.2vw, 5.6rem)`, 900, -0.035em, lh 1.06 | 89.6px | 134 |
| previous / next lyric `.lyric-prev`, `.lyric-next` | `clamp(1.3rem, 2.5vw, 2.5rem)`, 650, lh 1.16 | 40px | 131-133 |
| lobby h1 `.lobby-copy h1`, preparing title `.prep-title` | `clamp(2.2rem, 5vw, 5rem)`, 900, -0.045em | 80px | 112, 117 |
| no-lyrics line `.lyrics-none` | `clamp(1.5rem, 3vw, 2.8rem)`, 700 | 44.8px | 136 |
| prompt card h2 `.prompt-card h2` | `clamp(1.6rem, 3vw, 2.6rem)` | 41.6px | 125 |
| unsynced lyrics `.lyrics-plain` | `clamp(1.15rem, 2vw, 2rem)`, 600, lh 1.5 | 32px | 135 |
| preparing artist `.prep-artist` | `clamp(1.05rem, 1.8vw, 1.5rem)` | 24px | 118 |
| guest URL `.lobby-url` | `clamp(0.95rem, 1.4vw, 1.35rem)`, mono | 21.6px | 113 |
| brand `.brand` | 1.3rem, 900, -0.03em | 20.8px | 98 |
| now-card title `.now-title` | 1.15rem, 800 | 18.4px | 141 |
| preparing phase `.prep-phase` | 1.05rem, 700 | 16.8px | 122 |
| track line `.track` | 0.95rem, 700 | 15.2px | 129 |
| queue title `.q-title` | 0.92rem, 750 | 14.7px | 149 |
| now-card artist `.now-artist` | 0.9rem | 14.4px | 142 |
| join hint `.join-hint`, step pills `.steps span` | 0.86rem | 13.8px | 104, 115 |
| queue artist `.q-artist`, queue index `.q-index` | 0.8rem | 12.8px | 150, 147 |
| room chip `.room-chip` | 0.78rem, mono | 12.5px | 99-103 |
| tier badge `.badge` | 0.76rem, 800 | 12.2px | 73-79 |
| eyebrow `.eyebrow` (uppercase, 0.14em) | 0.72rem, 800 | 11.5px | 29 |

Legibility facts (measured from the CSS, not targets):

- The lyric stage is the only text sized for a room: 89.6px current against 40px neighbours (2.24× larger).
- The host chrome is phone-sized: badges 12.2px, eyebrow 11.5px, room chip 12.5px, queue artist 12.8px,
  now-card artist 14.4px, track 15.2px. On a 1920-wide TV at 3-4 m these are the baseline's TV weakness.
- Hierarchy in the lyric stack leans on opacity: `.lyric-prev` 0.55, `.lyric-next` 0.8 (app.css:132-133), both
  `--muted`; the current line is `#fff` with `text-shadow: 0 0 70px rgba(255,179,92,0.22)` (app.css:134).
- Design targets for the redesign (not shipped values): no TV text under 22-24px, secondary lyric lines
  ≥ 38px, current lyric ≥ 68px, and carry hierarchy in size/weight/position, not opacity alone.

## 4. Current layout structure

Shell built once in `host.js:21-50`; `#stage`, `#queue-rail`, `#now-card`, `#video-frame` are re-filled per
state.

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
<div class="session-gate" id="session-gate">…gate-card…</div>
<div class="drawer" id="mic-drawer" hidden></div>
<div class="toast" id="toast" hidden></div>
```

Regions:

1. **Top bar** — wordmark + room chip (`.brand`, `.room-chip`), join hint (guest URL without scheme,
   `host.js:327`), right-aligned action buttons (`.top-actions`, `gap: 8px`). Hairline bottom border, panel
   tint `rgba(9, 11, 18, 0.72)` (app.css:96).
2. **Stage** — one `.screen` section at a time (`.lobby-screen` | `.prep-screen` | `.prompt-screen` |
   `.player-screen`), always `flex: 1`, centred vertically by the screen type (app.css:107-136).
3. **Side rail** — `.video-frame` (16:9 black YouTube iframe, hairline border, radius 16px) + `.now-card`
   ("Now singing" eyebrow, title, artist, tier badge). Hidden entirely in lobby / preparing / prompt
   (`host.js:258-268`).
4. **Queue rail** — horizontal strip of `.q-card` (index numeral, title, artist, tier badge, 4px tier left
   border) or the `.q-empty` line; boundary is a 1px top hairline over `rgba(6, 8, 14, 0.72)` (app.css:144).
5. **Overlays** outside the grid — `.session-gate` (z 35, blurred backdrop), `.drawer` (z 40, right-hand
   520px mic panel), `.toast` (z 50, bottom-centre white pill).

## 5. Content states the host screen must support

State selection is `render()` in `host.js:238-278`. `stageKey` (`host.js:245-256`) decides when `#stage` is
re-rendered: `lobby` | `preparing:<id>:<phase>` | `prompt:<id>` | `player:<id>`.

| State | Trigger | Stage | Side rail | Top bar | Queue rail |
|---|---|---|---|---|---|
| **Session gate** | page load until "Enable sound & microphones" is clicked (`host.js:41-48`, 94-108) | overlay over everything: `.gate-card` — eyebrow "SingSong host", h2 "Start the party", muted copy, primary button | behind overlay | behind overlay | behind overlay |
| **Idle / attract (lobby)** | `state.now_playing` is null (`host.js:245`) | `.lobby-screen`: white `.qr-card` left (`roomInfo.qr_svg`), copy right — eyebrow "SingSong host", h1 "Scan to add a song", `.lobby-url` guest URL, muted room note, three `.steps` pills | hidden | `Skip` hidden, `Pause / Resume` hidden; `Cast display` only when `cast_app_id` is configured, `Setup`, `Microphones` | `.q-empty` line (or cards if guests already queued) |
| **Preparing** | `now_playing.phase !== "ready"` (`host.js:247-249`) | `.prep-screen`: eyebrow "Preparing song", `.prep-title` (max 20ch, `text-wrap: balance`), `.prep-artist`, `.prep-bar` (8px track, 38% segment, `prep-slide`), `.prep-phase` label, ghost "Skip this song" | hidden | `Skip` shown, `Pause` hidden | cards; the in-flight song carries the `.tier-wait` badge (phase label) |
| **No-lyrics prompt** | `now.phase === "ready"`, `now.tier === "no_lyrics"`, not forced (`host.js:250-252`) | `.prompt-screen`: centred `.prompt-card` with pink 1px border `rgba(251,113,133,0.35)` — eyebrow "No lyrics found", h2 title, muted copy, primary "Skip song" + ghost "Play anyway" | hidden | `Skip` shown, `Pause` hidden | cards |
| **Now playing (player)** | otherwise (`host.js:253-256`) | `.player-screen`: `.player-head` = tier badge + `.track` (`Title · Artist`); `#lyrics` stack from `lyricsMarkup()` (`lyrics-view.js:27-39`) | visible: `.video-frame` + `.now-card` | `Pause / Resume`, `Skip`, `Cast display` (label flips to `Stop casting` when connected, `host.js:332`), `Setup`, `Microphones` | cards |
| **Queue non-empty** | `state.queue.length > 0` (`host.js:161-171`) | — | — | — | `.q-card` per item: `.q-index` numeral, `.q-title`, `.q-artist`, `.q-badge` short label, 4px left border in the tier colour |
| **Mic drawer** | "Microphones" click (`host.js:77`) | — | — | — | overlay `.drawer` → `.drawer-card` 520px: heading "Microphones", `.mic-row` per mic (label, gain range 0-1.5, Mute checkbox, `.meter`), primary enable/restart button, ghost "Change microphones in Setup" |
| **Toast** | `showToast()` (`host.js:110-118`, 3.5 s) | — | — | — | fixed bottom-centre white pill, `#111` text |

Synced-lyrics content contract (`player.js:149-171`, `lyrics-view.js:27-39`):

- `lyrics.synced === true` → `lines[] = { start_sec, text }`; the active line is the last one with
  `start_sec <= playbackTime - shift_sec`; before the first line the current slot shows `♪`; prev/next are
  empty at the ends. Prev/next are single-line (`white-space: nowrap` + ellipsis), current wraps with
  `text-wrap: balance` and `overflow-wrap: anywhere`.
- `lyrics.synced === false` → whole `plain_text` in a scrollable `.lyrics-plain` (`overflow-y: auto`).
- no lyrics document → `.lyrics-none`: "No lyrics for this song. Sing from memory."

Line templates (`lyrics-view.js:38`):

```html
<div class="lyric-prev">…</div><div class="lyric-current">…</div><div class="lyric-next">…</div>
```

Mirrored on `/display` + Cast receiver (`cast/receiver/display-core.js:164-199`, `display.css`): same four
modes (`lobby`, `preparing`, `prompt`, `player`), a `.disp-stale` pill "Waiting for the host…" when playback
snapshots are older than `DISPLAY_STALE_MS` = 5000 ms (`display-core.js:2,68-72`), and larger lyric clamps
(`.disp-current` resolves to 112px at 1920, `display.css:36`). Any new visual language must cover both
surfaces.

## 6. Transitions and motion that exist today

- Stage swaps replace `#stage` `innerHTML` when `stageKey` changes (`host.js:270-273`) — instant, no fade or
  slide between lobby → preparing → prompt → player.
- Lyric line changes replace `#lyrics` `innerHTML` from the `requestAnimationFrame` loop when the active
  index changes (`player.js:149-171`) — instant text swap.
- The three stylesheets contain exactly four transition/animation declarations:
  - `.btn`: `background .15s ease, border-color .15s ease, transform .05s ease` (app.css:47); `:active`
    `translateY(1px)` (app.css:50);
  - `.prep-bar span`: `prep-slide 1.2s ease-in-out infinite alternate`, `translateX(0 → 165%)`
    (app.css:120-121);
  - `.meter span`: `width 0.06s linear` (app.css:162);
  - desktop `.progress span`: `width 0.12s linear` (desktop/src/styles.css:63).
- No `prefers-reduced-motion` rule exists in `singsong/web`, `cast/receiver` or `desktop/src`.
- Missing transitions a redesign must specify: stage-state change, lyric line advance, queue add/remove,
  Cast connect/disconnect label change, gate dismiss.

## 7. Content the host screen shows

- **Top bar**: wordmark `SingSong`, room chip (`room_code`, e.g. `K7QP`), join hint = guest URL without
  scheme (`192.168.1.50:8765/?room=K7QP`), buttons in order `Pause / Resume`, `Skip`, `Cast display` /
  `Stop casting`, `Setup`, `Microphones`.
- **Lobby**: eyebrow `SingSong host`; h1 `Scan to add a song`; guest URL; `Room K7QP. Open the link on your
  phone on the same Wi-Fi, choose a song, and tap Add to queue.`; steps `1 · Scan the code`,
  `2 · Search a song`, `3 · Join the queue`.
- **Preparing**: eyebrow `Preparing song`; title; artist; phase label (`Waiting`, `Finding lyrics…`,
  `Finding instrumental…`, `Checking sync…` — `shared.js:29-35`); `Skip this song`.
- **No-lyrics prompt**: eyebrow `No lyrics found`; title; `We could not find lyrics for this song. Skip it,
  or play it as a sing-from-memory track.`; `Skip song` / `Play anyway`.
- **Player**: badge label from `TIER_META` (`shared.js:1-27`) such as `Instrumental · verified sync`; track
  `Title · Artist`; now-card eyebrow `Now singing` + title + artist + same badge.
- **Queue card**: index, title, artist, short badge (`Verified`, `Instrumental`, `Vocals`, `Text only`,
  `No lyrics`, or the phase label while waiting — `itemStatus()`, `shared.js:53-59`).
- **Empty queue**: `Queue is empty — scan the QR code to add songs.`

Sample state used for the round-1 mockups (keep it for comparability): `Wonderwall` — `Oasis`, badge
`Instrumental · verified sync`, lyrics prev/current/next `Today is gonna be the day` / `That they're gonna
throw it back to you` / `By now you should've somehow`; queue `Don't Stop Me Now`/Queen/Verified,
`Sweet Caroline`/Neil Diamond/Instrumental, `Take On Me`/a-ha/Vocals; `Cast display`; `Pause / Resume`,
`Skip`, `Setup`, `Microphones`. The round-1 concepts added a `Mics 1 + 2 live` status chip — the shipped top
bar has no mic indicator (mic state only lives inside the drawer), so that chip is a concept addition, not
existing content.

## 8. Context bundle passed to Superdesign

Every source file is under the skill's ~900-line per-file threshold, so all are passed whole (no line
ranges); the six source files total 948 lines:

| # | `--context-file` | Lines | Role |
|---|---|---|---|
| 1 | `.superdesign/design-system.md` | see file | shipped-UI tokens, type, components |
| 2 | `.superdesign/contexts/tv-host.md` | this file | target context: viewport, states, copy |
| 3 | `singsong/web/host.html` | 13 | page shell |
| 4 | `singsong/web/static/app.css` | 221 | every host rule incl. `.host-shell` grid, lyric type |
| 5 | `singsong/web/static/js/host.js` | 353 | shell markup, stage state machine, queue rail, gate, toast |
| 6 | `singsong/web/static/js/player.js` | 172 | `HostPlayer`: YouTube iframe, rAF lyric clock |
| 7 | `singsong/web/static/js/lyrics-view.js` | 39 | `lyricsMarkup()` — the 3-line lyric DOM |
| 8 | `singsong/web/static/js/cast-sender.js` | 150 | Cast button connect/disconnect state |

Read only when a task touches those parts: `singsong/web/static/js/mic-panel.js` (drawer markup),
`singsong/web/static/js/shared.js` (`TIER_META`, `PHASE_LABEL`, `itemStatus`), `clock.js`.

## 9. Baseline gaps this redesign should fix

1. Host meta text resolves to 11.5–15.2px on a 1920 TV (see §3) — unreadable at sofa distance.
2. No overscan / safe-area margin; queue cards sit 18px from the bottom edge.
3. No transition between stage states or lyric lines (instant `innerHTML` swaps).
4. No `prefers-reduced-motion` handling.
5. Lyric hierarchy leans on opacity (`.lyric-prev` 0.55 / `.lyric-next` 0.8).
6. One flat theme, system fonts only, one accent (`#ffb35c`) on every surface.
7. Top bar has no microphone indicator; mic state is only visible inside the drawer.
