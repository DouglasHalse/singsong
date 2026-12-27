import { backingMarkup, esc, itemStatus } from "./shared.js";

export function playerHeadMarkup(now) {
  const meta = itemStatus(now);
  return `<span class="badge ${meta.cls}">${esc(meta.label)}</span><span class="track">${esc(now.title)} · ${esc(now.artist)}</span>${backingMarkup(now)}`;
}

export function nowCardMarkup(now) {
  const meta = itemStatus(now);
  return `<div class="eyebrow">Now singing</div>
    <div class="now-title">${esc(now.title)}</div>
    <div class="now-artist">${esc(now.artist)}</div>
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
