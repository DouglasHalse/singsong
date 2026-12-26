# Components — SingSong (shared UI primitives)

No component framework: every "component" is either a CSS primitive class in `singsong/web/static/app.css`
(or `cast/receiver/display.css` / `desktop/src/styles.css` for those surfaces) or a pure markup function in
a plain ES module. Shared helpers live in `singsong/web/static/js/shared.js`.

Conventions used by all markup: `esc()` for interpolation, tier status via `itemStatus(item)` returning
`{ label, short, cls }`, classes `tier-verified|tier-unverified|tier-vocal|tier-plain|tier-none|tier-wait`
set the `--tier` custom property consumed by `.badge` / `.q-badge` and the 4px left border of queue cards.

---

## Button — `.btn`

Source: `singsong/web/static/app.css` (lines 34–56). Variants: `.primary` (amber fill, ink text), `.ghost`
(transparent), `.tiny` (small). Also used on `<a>` elements (`text-decoration: none`).

```css
.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  text-decoration: none;
  border: 1px solid var(--line);
  background: var(--panel2);
  color: var(--text);
  border-radius: 12px;
  padding: 10px 16px;
  font-weight: 700;
  line-height: 1;
  white-space: nowrap;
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
```

Desktop control center has its own plain `button` / `button.primary` rules in `desktop/src/styles.css`.

## Input / Select — `input[type="text"|"search"]`, `select`, `label`

Source: `singsong/web/static/app.css` (lines 57–65).

```css
input[type="text"], input[type="search"], select {
  width: 100%;
  background: var(--panel2);
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 12px 14px;
  font-size: 1rem;
}
input::placeholder { color: #6f7a90; }
label { display: flex; flex-direction: column; gap: 6px; font-size: 0.82rem; color: var(--muted); }
```

## Badge / tier chip — `.badge`, `.q-badge`

Source: `singsong/web/static/app.css` (lines 73–85); duplicated in `cast/receiver/display.css` (lines 47–53).
Markup helper: `itemStatus()` + `TIER_META` in `shared.js`.

```css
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
```

Usage: `<span class="badge tier-verified">Instrumental · verified sync</span>`.

## Panel — `.panel`, `.now-card`, `.now-strip`

Source: `singsong/web/static/app.css` (lines 140–143, 168–171).

```css
.panel { background: var(--panel); border: 1px solid var(--line); border-radius: 18px; padding: 18px; }
.now-card { background: var(--panel); border: 1px solid var(--line); border-radius: 16px; padding: 16px; display: flex; flex-direction: column; gap: 6px; align-items: flex-start; }
.now-title { font-weight: 800; font-size: 1.15rem; line-height: 1.2; }
.now-artist { color: var(--muted); font-size: 0.9rem; }
.now-badge { margin-top: 6px; }
.now-strip { display: flex; justify-content: space-between; align-items: center; gap: 12px; background: var(--panel); border: 1px solid var(--line); border-radius: 16px; padding: 12px 14px; }
```

## Toast — `.toast`

Source: `singsong/web/static/app.css` (lines 67–72). Present on host (`#toast`) and guest (`#guest-toast`).

```css
.toast {
  position: fixed; left: 50%; bottom: 24px; transform: translateX(-50%); z-index: 50;
  background: #fff; color: #111; border-radius: 999px; padding: 10px 16px;
  font-weight: 700; box-shadow: 0 12px 40px rgba(0, 0, 0, 0.45);
  max-width: min(92vw, 640px); text-align: center;
}
```

Host markup: `<div class="toast" id="toast" hidden></div>`.

## Meter — `.meter`

Source: `singsong/web/static/app.css` (lines 161–162); used in mic drawer and setup page.

```css
.meter { grid-column: 1 / -1; height: 8px; border-radius: 999px; background: #0a0d17; overflow: hidden; border: 1px solid var(--line); }
.meter span { display: block; width: 0; height: 100%; background: linear-gradient(90deg, #4ade80, #fbbf24 75%, #fb7185); transition: width 0.06s linear; }
```

Markup: `<div class="meter"><span data-meter="0"></span></div>`.

## Queue card — `.q-card` (host rail) and `.disp-q-card` (display footer)

Source: `singsong/web/static/app.css` (lines 146–150); display twin in `cast/receiver/display.css` (lines 42–46).

```css
.q-card { flex: 0 0 min(320px, 30vw); min-width: 240px; display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 10px; align-items: center; padding: 11px 12px; background: var(--panel); border: 1px solid var(--line); border-left: 4px solid var(--tier, var(--muted)); border-radius: 14px; }
.q-index { width: 26px; height: 26px; border-radius: 999px; display: grid; place-items: center; background: var(--panel2); color: var(--muted); font-weight: 800; font-size: 0.8rem; }
.q-main { min-width: 0; display: flex; flex-direction: column; gap: 3px; }
.q-title { font-weight: 750; font-size: 0.92rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.q-artist { color: var(--muted); font-size: 0.8rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
```

Markup (`renderQueue()` in `singsong/web/static/js/host.js`):

```js
function renderQueue() {
  const rail = $("#queue-rail");
  const queue = state?.queue || [];
  if (queue.length === 0) {
    rail.innerHTML = `<div class="q-empty">Queue is empty — scan the QR code to add songs.</div>`;
    return;
  }
  rail.innerHTML = queue
    .map((item, index) => {
      const meta = itemStatus(item);
      return `<article class="q-card ${meta.cls}">
        <div class="q-index">${index + 1}</div>
        <div class="q-main"><div class="q-title">${esc(item.title)}</div><div class="q-artist">${esc(item.artist)}</div></div>
        <div class="q-badge badge ${meta.cls}">${esc(meta.short)}</div>
      </article>`;
    })
    .join("");
}
```

## Lyrics view — `lyricsMarkup()` (host) / `lyricsMarkup()` (display)

Source: `singsong/web/static/js/lyrics-view.js` (full file, 39 lines) and `cast/receiver/display-core.js`
(`lyricsMarkup`, lines 152–162). Renders previous / current / next lines for synced lyrics, a scrollable
plain-text block for unsynced lyrics, or a "no lyrics" note.

```js
export function lyricsMarkup(item, idx) {
  const doc = item?.lyrics;
  if (!doc) {
    return `<div class="lyrics-none">No lyrics for this song. Sing from memory.</div>`;
  }
  if (!doc.synced) {
    return `<div class="lyrics-plain">${esc(doc.plain_text || "").replace(/\n/g, "<br>")}</div>`;
  }
  const lines = doc.lines || [];
  const current = idx >= 0 && idx < lines.length ? lines[idx] : null;
  const next = idx + 1 < lines.length ? lines[idx + 1] : null;
  return `<div class="lyric-prev">${esc(idx > 0 ? lines[idx - 1].text : "")}</div><div class="lyric-current">${esc(current ? current.text : "♪")}</div><div class="lyric-next">${esc(next ? next.text : "")}</div>`;
}
```

Host lyric CSS (`app.css` lines 130–136):

```css
.lyrics { flex: 1; min-height: 0; display: flex; flex-direction: column; justify-content: center; gap: clamp(14px, 2.4vh, 28px); overflow: hidden; padding-right: 8px; }
.lyric-prev, .lyric-next { color: var(--muted); font-size: clamp(1.3rem, 2.5vw, 2.5rem); line-height: 1.16; font-weight: 650; min-height: 1.2em; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.lyric-prev { opacity: 0.55; }
.lyric-next { opacity: 0.8; }
.lyric-current { color: #fff; font-size: clamp(2.2rem, 5.2vw, 5.6rem); line-height: 1.06; font-weight: 900; letter-spacing: -0.035em; text-wrap: balance; text-shadow: 0 0 70px rgba(255, 179, 92, 0.22); overflow-wrap: anywhere; }
.lyrics-plain { overflow-y: auto; padding-right: 12px; color: #e8ecf5; font-size: clamp(1.15rem, 2vw, 2rem); line-height: 1.5; font-weight: 600; }
.lyrics-none { color: var(--muted); font-size: clamp(1.5rem, 3vw, 2.8rem); font-weight: 700; }
```

Display lyric CSS (`display.css` lines 32–38) uses `disp-` prefixed equivalents with larger clamps
(`.disp-current` clamp(2.6rem, 6.2vw, 7rem)).

## Search result row — `.result`

Source: `guest.js` `renderResults()` + `app.css` lines 175–180.

```html
<button type="button" class="result" data-result="0">
  <img src="thumbnail_url" alt="" loading="lazy">
  <span>
    <span class="result-title">Song title</span>
    <span class="result-sub">Channel · 3:45</span>
  </span>
</button>
```

## Guest queue card — `.g-card`

Source: `guest.js` `renderState()` + `app.css` lines 183–185.

```html
<article class="g-card tier-verified">
  <div>
    <div class="g-title">Song title</div>
    <div class="small muted">Artist · 3:45</div>
  </div>
  <div class="g-actions">
    <span class="q-badge badge tier-verified">Verified</span>
    <button class="btn tiny" data-remove="song-id">Remove</button>
  </div>
</article>
```

## Bottom sheet — `.sheet` (guest add-to-queue confirmation)

Source: `singsong/web/index.html` (lines 40–51) + `app.css` lines 186–188.

```html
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
```

## Setup step card — `.panel.setup-step`

Source: `singsong/web/start.html` (lines 23–85) + `app.css` lines 191–204.

```html
<section class="panel setup-step" id="step-youtube">
  <div class="step-head">
    <div><div class="eyebrow">Step 1</div><h2>YouTube Premium</h2></div>
    <span class="step-state" id="state-youtube">Pending</span>
  </div>
  <p class="muted small">…</p>
  <div class="step-actions">
    <a class="btn ghost" href="https://www.youtube.com" target="_blank" rel="noopener">Open YouTube</a>
    <button class="btn primary" id="youtube-confirm">I'm signed in</button>
  </div>
</section>
```

State chip: `.step-state` (muted) → `.step-state.done` (green tint `color-mix`).

## Mic channel row — `.mic-row` (drawer) / `.setup-meter-row` (setup)

Source: `mic-panel.js` `meterHtml()` (lines 98–105) + `app.css` lines 155–161, 206–207.

```js
meterHtml(index, label) {
  return `<div class="mic-row">
    <span class="mic-label">${label}</span>
    <input type="range" min="0" max="1.5" step="0.05" value="1" data-gain="${index}" aria-label="${label} volume">
    <label class="inline-check"><input type="checkbox" data-mute="${index}"> Mute</label>
    <div class="meter"><span data-meter="${index}"></span></div>
  </div>`;
}
```

## QR card — `.qr-card` / `.disp-qr`

Source: `app.css` lines 109–110; `display.css` lines 20–21. QR SVG comes from the server (`qr_svg`).

```css
.qr-card { background: #fff; border-radius: 24px; padding: 14px; width: min(38vh, 360px); box-shadow: 0 30px 80px rgba(0, 0, 0, 0.35); }
.qr-card svg { display: block; width: 100%; height: auto; border-radius: 10px; }
```

## Eyebrow / muted / small / error text utilities

Source: `app.css` lines 29–32.

```css
.eyebrow { text-transform: uppercase; letter-spacing: 0.14em; font-size: 0.72rem; font-weight: 800; color: var(--accent); }
.muted { color: var(--muted); }
.small { font-size: 0.86rem; }
.error { color: var(--bad); }
```

## Shared status helpers — `shared.js`

Source: `singsong/web/static/js/shared.js` (full file, 79 lines). Copied (not imported) into
`cast/receiver/display-core.js` for the Cast receiver bundle.

```js
export const TIER_META = {
  instrumental_verified: { label: "Instrumental · verified sync", short: "Verified", cls: "tier-verified" },
  instrumental_unverified: { label: "Instrumental · sync unverified", short: "Instrumental", cls: "tier-unverified" },
  vocal_synced: { label: "Original vocals · synced lyrics", short: "Vocals", cls: "tier-vocal" },
  plain_lyrics: { label: "Lyrics only · no timings", short: "Text only", cls: "tier-plain" },
  no_lyrics: { label: "No lyrics · skip suggested", short: "No lyrics", cls: "tier-none" },
};

export const PHASE_LABEL = {
  queued: "Waiting",
  finding_lyrics: "Finding lyrics…",
  finding_instrumental: "Finding instrumental…",
  aligning: "Checking sync…",
  ready: "Ready",
};

export function itemStatus(item) {
  if (item?.phase === "ready" && item.tier && TIER_META[item.tier]) {
    return TIER_META[item.tier];
  }
  const label = PHASE_LABEL[item?.phase] || item?.phase || "Waiting";
  return { label, short: label, cls: "tier-wait" };
}
```
