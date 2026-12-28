import { backingMarkup, esc, initials, itemStatus, PHASE_LABEL, queueSummary } from "./shared.js";

const COPY_ICON =
  '<svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="5.5" y="5.5" width="7.5" height="7.5" rx="1.6"/><path d="M3 10.5V4.6A1.6 1.6 0 0 1 4.6 3h5.9"/></svg>';

export function playerHeadMarkup(now) {
  const meta = itemStatus(now);
  return `<span class="badge ${meta.cls}">${esc(meta.label)}</span><span class="track">${esc(now.title)} · ${esc(now.artist)}</span>${backingMarkup(now)}`;
}

export function nowCardMarkup(now) {
  const meta = itemStatus(now);
  const singer = String(now.singer || "").trim();
  return `<div class="now-eyebrow-row">
      <div class="eyebrow">Now singing</div>
      <span class="live-meta"><i class="live-dot"></i>Live</span>
      <span class="eq" aria-hidden="true"><i></i><i></i><i></i></span>
    </div>
    <div class="now-title">${esc(now.title)}</div>
    <div class="now-artist">${esc(now.artist)}</div>
    ${singer ? `<div class="now-who"><span class="avatar sm">${esc(initials(singer))}</span>${esc(singer)}</div>` : ""}
    <div class="now-badge badge ${meta.cls}">${esc(meta.label)}</div>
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
        <div class="q-tags">${active ? `<span class="q-now">Now</span>` : ""}<div class="q-badge badge ${meta.cls}">${esc(meta.short)}</div></div>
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
    : `<div class="q-empty">Queue is empty — scan the QR code to add songs.</div>`;
  return `<div class="rail-head"><h2>Up next</h2><span class="rail-meta" id="rail-meta">${esc(queueSummary(queue))}</span></div>
      <div class="rail-cards">${cards}</div>
      ${recentChipsMarkup(history)}`;
}
