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
