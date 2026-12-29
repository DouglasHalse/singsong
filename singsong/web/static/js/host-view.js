import { backingMarkup, esc, initials, itemStatus, PHASE_LABEL, qualityBadgeView, queueSummary } from "./shared.js";

const COPY_ICON =
  '<svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="5.5" y="5.5" width="7.5" height="7.5" rx="1.6"/><path d="M3 10.5V4.6A1.6 1.6 0 0 1 4.6 3h5.9"/></svg>';

const SEARCH_ICON =
  '<svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><circle cx="7" cy="7" r="4.4"/><path d="m10.3 10.3 2.9 2.9"/></svg>';

function qualityDot(cls) {
  return `<span class="qbdot ${esc(cls)}"></span>`;
}

// Host now card: three-row stack badge (Backing / Lyrics / Sync) that opens the summary popover.
export function qualityStackMarkup(item) {
  const view = qualityBadgeView(item);
  if (!view) return "";
  const row = (label, axis) =>
    `<span class="qbadge-row"><span class="qbadge-label">${label}</span><span class="qbadge-val">${qualityDot(axis.dot)}<span class="qbadge-text">${esc(axis.value)}</span></span></span>`;
  return `<button class="qbadge qbadge-stack" type="button" data-action="quality-badge" data-qbadge="${esc(item.id)}" aria-haspopup="dialog" aria-expanded="false" title="Quality summary">${row("Backing", view.backing)}${row("Lyrics", view.lyrics)}${row("Sync", view.sync)}</button>`;
}

// Player header and queue cards: one-line dot strip of the same three values.
export function qualityCompactMarkup(item, { queue = false } = {}) {
  const view = qualityBadgeView(item);
  if (!view) return "";
  const part = (axis) => `<span class="qbadge-cpart">${qualityDot(axis.dot)}<span>${esc(axis.value)}</span></span>`;
  const cls = queue ? " qbadge-queue" : "";
  return `<button class="qbadge qbadge-compact${cls}" type="button" data-action="quality-badge" data-qbadge="${esc(item.id)}" aria-haspopup="dialog" aria-expanded="false" title="Quality summary">${part(view.backing)}<span class="qbadge-csep">·</span>${part(view.lyrics)}<span class="qbadge-csep">·</span>${part(view.sync)}</button>`;
}

export function qualityBadgePopoverMarkup(item) {
  const view = qualityBadgeView(item);
  if (!view) return "";
  const row = (kind, axis) =>
    `<div class="qbadge-prow">${qualityDot(axis.dot)}<div><div class="qbadge-phead"><span class="qbadge-kind">${kind}</span><span>${esc(axis.title)}</span></div><div class="qbadge-pbody">${esc(axis.sentence)}</div></div></div>`;
  return row("Backing", view.backing) + row("Lyrics", view.lyrics) + row("Sync", view.sync);
}

export function playerHeadMarkup(now) {
  const meta = itemStatus(now);
  const badge = qualityCompactMarkup(now) || `<span class="badge ${meta.cls}">${esc(meta.label)}</span>`;
  return `${badge}<span class="track">${esc(now.title)} · ${esc(now.artist)}</span>`;
}

// One tick per lyric line that has text, timed in the lyric document's own clock. The hover
// card previews the line text; untimed lyrics produce no ticks.
export function lyricTicks(now) {
  const lines = Array.isArray(now?.lyrics?.lines) ? now.lyrics.lines : [];
  const ticks = [];
  for (const line of lines) {
    const start = Number(line?.start_sec);
    const text = String(line?.text ?? "").replace(/\s+/g, " ").trim();
    if (!Number.isFinite(start) || start < 0 || !text) continue;
    ticks.push({ start, text });
  }
  return ticks;
}

// Subtle seek rail under the lyrics; host-timeline.js lays the ticks out against the
// player's duration and drives the scrub preview.
export function timelineMarkup(now) {
  const ticks = lyricTicks(now)
    .map((tick) => `<i class="tl-tick" data-start="${tick.start}" data-text="${esc(tick.text)}"></i>`)
    .join("");
  return `<div class="tl tl-rail" id="timeline">
      <div class="tl-bar" role="slider" tabindex="0" aria-label="Seek in song" aria-valuemin="0" aria-valuemax="0" aria-valuenow="0" aria-valuetext="0:00">
        <div class="tl-base"></div>
        <div class="tl-fill"></div>
        <div class="tl-ticks" aria-hidden="true">${ticks}</div>
        <div class="tl-hover" aria-hidden="true"></div>
        <div class="tl-knob" aria-hidden="true"></div>
        <div class="tl-card" aria-hidden="true"><span class="tl-card-time"></span><span class="tl-card-line"></span></div>
      </div>
    </div>`;
}

export function nowCardMarkup(now) {
  const meta = itemStatus(now);
  const singer = String(now.singer || "").trim();
  const stack = qualityStackMarkup(now);
  const badge = stack
    ? `<div class="now-badge qbadge-slot">${stack}</div>`
    : `<div class="now-badge badge ${meta.cls}">${esc(meta.label)}</div>`;
  return `<div class="now-eyebrow-row">
      <div class="eyebrow">Now singing</div>
      <span class="live-meta"><i class="live-dot"></i><span class="live-label">Live</span></span>
      <span class="eq" aria-hidden="true"><i></i><i></i><i></i></span>
    </div>
    <div class="now-title">${esc(now.title)}</div>
    <div class="now-artist">${esc(now.artist)}</div>
    ${singer ? `<div class="now-who"><span class="avatar sm">${esc(initials(singer))}</span>${esc(singer)}</div>` : ""}
    ${badge}
    ${backingMarkup(now)}`;
}

export function joinCardMarkup({ qr_svg = "", guest_url = "", room_code = "" } = {}) {
  const svg = typeof qr_svg === "string" && qr_svg.trim().startsWith("<svg") ? qr_svg : "";
  const url = String(guest_url || "").replace(/^https?:\/\//, "");
  const room = String(room_code || "").trim();
  if (!svg && !url) return "";
  return `<div class="join-qr">${svg}</div>
    <div class="join-copy">
      <div class="eyebrow">Join the queue</div>
      <div class="join-url">${esc(url)}</div>
      ${room ? `<div class="join-room">Room ${esc(room)}</div>` : ""}
    </div>`;
}

export function joinHintMarkup(guestUrl) {
  const url = String(guestUrl || "").replace(/^https?:\/\//, "");
  return `<span class="join-hint-text">${esc(url)}</span>${COPY_ICON}`;
}

const BACK_ICON =
  '<svg viewBox="0 0 16 16" width="15" height="15" fill="currentColor" aria-hidden="true"><path d="M4 3.2h1.8v9.6H4z"/><path d="M12.4 3.2v9.6L6.1 8z"/></svg>';

const PLAY_ICON =
  '<svg class="tp-play" viewBox="0 0 16 16" width="15" height="15" fill="currentColor" aria-hidden="true"><path d="M5.2 3.2v9.6L12.6 8z"/></svg>';

const PAUSE_ICON =
  '<svg class="tp-pause" viewBox="0 0 16 16" width="15" height="15" fill="currentColor" aria-hidden="true"><rect x="4.2" y="3.2" width="2.6" height="9.6" rx="1"/><rect x="9.2" y="3.2" width="2.6" height="9.6" rx="1"/></svg>';

const NEXT_ICON =
  '<svg viewBox="0 0 16 16" width="15" height="15" fill="currentColor" aria-hidden="true"><path d="M3.6 3.2v9.6L9.9 8z"/><path d="M10.2 3.2H12v9.6h-1.8z"/></svg>';

// Traditional transport controls in the host header: Back, Play/Pause and Skip forward.
export function transportMarkup() {
  return `<div class="transport" id="host-transport" hidden>
      <button class="transport-btn" id="host-back" type="button" title="Restart song (press again for the previous song)" aria-label="Restart song or play the previous song">${BACK_ICON}</button>
      <button class="transport-btn play" id="host-toggle" type="button" title="Pause" aria-label="Pause" data-playing="false">${PLAY_ICON}${PAUSE_ICON}</button>
      <button class="transport-btn" id="host-skip" type="button" title="Skip song" aria-label="Skip song">${NEXT_ICON}</button>
    </div>`;
}

function preparingItem(item) {
  const pct = Number(item?.progress);
  return Boolean(item?.phase) && item.phase !== "ready" && item.phase !== "queued" && Number.isFinite(pct);
}

function progressRowHtml(item) {
  const pct = Math.max(0, Math.min(100, Math.round(Number(item.progress) || 0)));
  return `<div class="q-prog"><span class="q-prog-label">${esc(PHASE_LABEL[item.phase] || item.phase)}</span><span class="g-bar"><span style="width:${pct}%"></span></span></div>`;
}

export function queueCardMarkup(item, index, { active = false } = {}) {
  const meta = itemStatus(item);
  const singer = String(item.singer || "").trim();
  const remove = active
    ? ""
    : `<button class="q-remove" type="button" data-remove="${esc(item.id)}" title="Remove from queue" aria-label="Remove ${esc(item.title)} from the queue">×</button>`;
  return `<article class="q-card ${meta.cls}${active ? " active" : ""}" data-id="${esc(item.id)}">
        ${remove}
        <div class="q-index">${index + 1}</div>
        <div class="q-main"><div class="q-title"><span class="marquee-text">${esc(item.title)}</span></div><div class="q-artist"><span class="marquee-text">${esc(item.artist)}</span></div>${singer ? `<div class="q-singer"><span class="avatar sm">${esc(initials(singer))}</span>${esc(singer)}</div>` : ""}${preparingItem(item) ? progressRowHtml(item) : ""}</div>
        <div class="q-tags">${active ? `<span class="q-now">Now</span>` : ""}${qualityCompactMarkup(item, { queue: true }) || `<div class="q-badge badge ${meta.cls}">${esc(meta.short)}</div>`}</div>
      </article>`;
}

export function recentChipsMarkup(history = []) {
  const items = (Array.isArray(history) ? history : []).slice(0, 5);
  if (items.length === 0) return "";
  const chips = items
    .map(
      (item) =>
        `<button class="recent-chip" type="button" data-sing-again="${esc(item.video_id)}"><span>${esc(item.title)} <span class="rc-sub">· ${esc(item.artist)}</span></span><span class="rc-act">Sing again</span></button>`,
    )
    .join("");
  return `<div class="recent-row"><span class="recent-title">Recently sang</span>${chips}</div>`;
}

export function queueRailMarkup({ now = null, queue = [], history = [] } = {}) {
  const items = now ? [now, ...queue] : queue;
  const cards = items.length
    ? items
        .map((item, index) => queueCardMarkup(item, index, { active: Boolean(now) && item.id === now.id }))
        .join("")
    : `<div class="q-empty">Queue is empty — search for a song or scan the QR code.</div>`;
  return `<div class="rail-head"><h2>Up next</h2><span class="rail-meta" id="rail-meta">${esc(queueSummary(queue))}</span><button class="rail-search" type="button" data-open-search>${SEARCH_ICON}<span>Search a song</span></button></div>
      <div class="rail-cards">${cards}</div>
      ${recentChipsMarkup(history)}`;
}

// Search, add-to-queue and video-track dialogs for the host window; host-search.js fills and drives them.
export function hostSearchMarkup() {
  return `<div class="search-backdrop" id="host-search-dialog" hidden>
    <section class="search-dialog" role="dialog" aria-modal="true" aria-label="Add a song">
      <div class="sd-head">
        <div class="eyebrow">Add a song</div>
        <button class="btn ghost tiny" id="host-search-close" type="button">Close</button>
      </div>
      <form class="sd-form" id="host-search-form" autocomplete="off">
        ${SEARCH_ICON}
        <input id="host-search-input" type="search" placeholder="Song, artist, or a YouTube link" minlength="2" maxlength="500" aria-label="Search for a song or paste a YouTube link" autocapitalize="off" spellcheck="false">
      </form>
      <div id="host-search-status" class="small muted" role="status"></div>
      <div id="host-search-results" class="res-list"></div>
      <div class="ov-recent" id="host-recent-searches" hidden>
        <span class="eyebrow">Recent searches</span>
        <div class="chip-row" id="host-recent-chips"></div>
      </div>
    </section>
  </div>
  <div class="search-backdrop add-backdrop" id="host-add-dialog" hidden>
    <form class="search-dialog add-dialog" id="host-add-form">
      <div class="sheet-head">
        <div>
          <div class="eyebrow">New request</div>
          <h2>Add to queue</h2>
        </div>
        <button type="button" class="btn ghost tiny" id="host-add-cancel">Cancel</button>
      </div>
      <div class="pick">
        <img id="host-add-thumb" alt="" src="">
        <span class="pick-txt">
          <span class="pick-title" id="host-add-heading"></span>
          <span class="small muted" id="host-add-sub"></span>
        </span>
      </div>
      <div class="sheet-row">
        <label class="sheet-name">Singer<input id="host-add-singer" type="text" maxlength="20" placeholder="Optional" aria-label="Singer"></label>
        <button type="button" class="link-btn" id="host-add-edit">Edit title &amp; artist</button>
      </div>
      <div class="edit-fields" id="host-add-fields" hidden>
        <label>Artist<input id="host-add-artist" type="text" required maxlength="200"></label>
        <label>Song title<input id="host-add-title" type="text" required maxlength="300"></label>
      </div>
      <button class="btn primary" id="host-add-submit" type="submit">Add to queue</button>
    </form>
  </div>
  <div class="search-backdrop add-backdrop" id="host-video-dialog" hidden>
    <form class="search-dialog add-dialog" id="host-video-form">
      <div class="sheet-head">
        <div>
          <div class="eyebrow">Video track</div>
          <h2>This one is a video</h2>
        </div>
      </div>
      <p class="small muted">Audio tracks usually work best on SingSong — their lyrics are timed to the official song. A video still works, but an intro or a live version can put the lyrics out of sync.</p>
      <label class="check-row"><input type="checkbox" id="host-video-ack"> Don't show this again</label>
      <div class="sheet-actions">
        <button class="btn ghost" id="host-video-back" type="button">Back</button>
        <button class="btn primary" id="host-video-continue" type="submit">Continue</button>
      </div>
    </form>
  </div>`;
}
