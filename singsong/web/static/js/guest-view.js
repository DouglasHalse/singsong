import { esc, formatDuration, PHASE_LABEL, TIER_META } from "./shared.js";

export const ICON = {
  plus: '<svg viewBox="0 0 12 12" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><path d="M6 2.2v7.6M2.2 6h7.6"/></svg>',
  check: '<svg viewBox="0 0 12 12" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m2.2 6.3 2.4 2.4 5.2-5.5"/></svg>',
  repeat: '<svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.9 6.4A5.5 5.5 0 0 1 13 5"/><path d="M13.1 2.2V5H10.3"/><path d="M13.1 9.6A5.5 5.5 0 0 1 3 11"/><path d="M2.9 13.8V11h2.8"/></svg>',
};

export function initials(name) {
  return String(name || "?").trim().slice(0, 1).toUpperCase() || "?";
}

// The first-open name prompt shows once: only while no name is saved and the phone has not answered it.
export function needsNamePrompt(name, asked) {
  return !String(name || "").trim() && !asked;
}

export function clampPercent(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return 0;
  return Math.max(0, Math.min(100, Math.round(number)));
}

// Plain-language status for a card: the full tier label once prepared, the phase name while preparing.
export function cardStatus(item) {
  if (item?.phase === "ready" && item.tier && TIER_META[item.tier]) {
    const meta = TIER_META[item.tier];
    return { label: meta.label, cls: meta.cls, ready: true };
  }
  if (item?.phase && item.phase !== "ready" && item.phase !== "queued") {
    return { label: PHASE_LABEL[item.phase] || "Preparing…", cls: "tier-wait", ready: false };
  }
  return { label: PHASE_LABEL[item?.phase] || "Waiting", cls: "tier-wait", ready: false };
}

export function progressVisible(item) {
  const pct = Number(item?.progress);
  return Boolean(item?.phase) && item.phase !== "ready" && item.phase !== "queued" && Number.isFinite(pct);
}

export function progressRowMarkup(item) {
  if (!progressVisible(item)) return "";
  const pct = clampPercent(item.progress);
  return `<div class="g-prog" data-progress="${esc(item.id)}"><span class="g-bar"><span style="width:${pct}%"></span></span><span class="g-prog-label">${pct}%</span></div>`;
}

export function singerMarkup(singer, mine = false) {
  const name = String(singer || "").trim();
  if (!name) return "";
  const avatar = `<span class="avatar sm${mine ? " me" : ""}">${esc(initials(name))}</span>`;
  const you = mine ? ' <span class="you-chip">You</span>' : "";
  return `<span class="who">${avatar}${esc(name)}</span>${you}`;
}

function subLine(artist, singer, mine) {
  const who = String(singer || "").trim() ? ` <span class="sep">·</span> ${singerMarkup(singer, mine)}` : "";
  return `${esc(artist || "")}${who}`;
}

function tierMarkup(status) {
  return `<div class="g-tier ${status.cls}">${status.ready ? ICON.check : ""}${esc(status.label)}</div>`;
}

export function nowCardMarkup(now, opts = {}) {
  const status = cardStatus(now);
  return `<article class="g-card now ${status.cls}" data-song-id="${esc(now.id)}">
    <div class="g-num g-live"><span class="eq" aria-hidden="true"><i></i><i></i><i></i></span></div>
    <div class="g-main">
      <div class="g-title">${esc(now.title)}</div>
      <div class="g-sub">${subLine(now.artist, now.singer, Boolean(opts.mine))}</div>
      ${tierMarkup(status)}
      ${progressRowMarkup(now)}
    </div>
    <span></span>
  </article>`;
}

export function queueCardMarkup(item, index, opts = {}) {
  const status = cardStatus(item);
  const mine = Boolean(opts.mine);
  return `<article class="g-card ${status.cls}${mine ? " mine" : ""}" data-song-id="${esc(item.id)}">
    <div class="g-num">${index + 1}</div>
    <div class="g-main">
      <div class="g-title">${esc(item.title)}</div>
      <div class="g-sub">${subLine(item.artist, item.singer, mine)}</div>
      ${tierMarkup(status)}
      ${progressRowMarkup(item)}
    </div>
    ${mine ? `<button class="g-remove" type="button" data-remove="${esc(item.id)}">Remove</button>` : "<span></span>"}
  </article>`;
}

export function historyChipMarkup(item) {
  return `<button class="again" type="button" data-sing-again="${esc(item.video_id)}">
    <img src="${esc(item.thumbnail_url)}" alt="" loading="lazy">
    <span class="again-txt"><span class="again-title">${esc(item.title)}</span><span class="again-sub">${esc(item.artist)}</span></span>
    <span class="again-go">${ICON.repeat}</span>
  </button>`;
}

export function queueSummaryText(state) {
  const queue = state?.queue || [];
  if (queue.length === 0) return "";
  const totalSec = queue.reduce((sum, item) => sum + Math.max(0, Number(item.duration_sec) || 0), 0);
  const minutes = Math.max(1, Math.round(totalSec / 60));
  return `${queue.length} ${queue.length === 1 ? "song" : "songs"} · ~${minutes} min`;
}

export function resultState(result, state) {
  if (!result) return "";
  if (state?.now_playing?.video_id === result.video_id) return "now";
  if ((state?.queue || []).some((item) => item.video_id === result.video_id)) return "queued";
  return "";
}

export function resultRowMarkup(result, state) {
  const st = resultState(result, state);
  const trailing = st === "now"
    ? `<span class="res-state tier-verified">${ICON.check}Now singing</span>`
    : st === "queued"
      ? '<span class="res-state tier-wait">In queue</span>'
      : `<span class="res-add">${ICON.plus}</span>`;
  const attrs = st ? " disabled" : ` data-result="${esc(result.video_id)}"`;
  return `<button type="button" class="res${st ? " is-set" : ""}"${attrs}>
    <img src="${esc(result.thumbnail_url)}" alt="" loading="lazy">
    <span class="res-txt"><span class="res-title">${esc(result.title)}</span><span class="res-sub">${esc(result.channel)} · ${formatDuration(result.duration_sec)}</span></span>
    ${trailing}
  </button>`;
}

export function recentSearchesMarkup(searches) {
  return (searches || [])
    .map((query) => `<button class="tchip" type="button" data-search="${esc(query)}">${esc(query)}</button>`)
    .join("");
}

export function singerLineMarkup(name) {
  if (!name) {
    return '<label class="sheet-name">Your name<input id="sheet-name" type="text" maxlength="20" placeholder="Optional" aria-label="Your name"></label>';
  }
  return `<span class="who"><span class="avatar sm me">${esc(initials(name))}</span>Singing as <strong>${esc(name)}</strong></span>`;
}

// The guest page uses the same link shapes the server parses in extract_video_id.
export function isYouTubeLink(value) {
  const text = String(value || "").trim();
  if (!text || /\s/.test(text)) return false;
  if (/^(https?:\/\/)?(www\.|m\.|music\.)?(youtube\.com|youtube-nocookie\.com)\//i.test(text)) return true;
  return /^(https?:\/\/)?(www\.)?youtu\.be\//i.test(text);
}
