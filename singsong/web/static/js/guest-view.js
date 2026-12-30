import { esc, formatDuration, initials, PHASE_LABEL, prepLabel, queueSummary, TIER_META } from "./shared.js";

export { initials };

export const ICON = {
  plus: '<svg viewBox="0 0 12 12" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><path d="M6 2.2v7.6M2.2 6h7.6"/></svg>',
  check: '<svg viewBox="0 0 12 12" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m2.2 6.3 2.4 2.4 5.2-5.5"/></svg>',
  repeat: '<svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.9 6.4A5.5 5.5 0 0 1 13 5"/><path d="M13.1 2.2V5H10.3"/><path d="M13.1 9.6A5.5 5.5 0 0 1 3 11"/><path d="M2.9 13.8V11h2.8"/></svg>',
  skip: '<svg viewBox="0 0 16 16" width="16" height="16" fill="currentColor" aria-hidden="true"><path d="M3.2 2.8v10.4L10.4 8 3.2 2.8Z"/><rect x="11.4" y="2.8" width="1.9" height="10.4" rx="0.9"/></svg>',
  back: '<svg viewBox="0 0 16 16" width="15" height="15" fill="currentColor" aria-hidden="true"><path d="M4 3.2h1.8v9.6H4z"/><path d="M12.4 3.2v9.6L6.1 8z"/></svg>',
  play: '<svg class="tp-play" viewBox="0 0 16 16" width="15" height="15" fill="currentColor" aria-hidden="true"><path d="M5.2 3.2v9.6L12.6 8z"/></svg>',
  pause: '<svg class="tp-pause" viewBox="0 0 16 16" width="15" height="15" fill="currentColor" aria-hidden="true"><rect x="4.2" y="3.2" width="2.6" height="9.6" rx="1"/><rect x="9.2" y="3.2" width="2.6" height="9.6" rx="1"/></svg>',
  next: '<svg viewBox="0 0 16 16" width="15" height="15" fill="currentColor" aria-hidden="true"><path d="M3.6 3.2v9.6L9.9 8z"/><path d="M10.2 3.2H12v9.6h-1.8z"/></svg>',
  trash: '<svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.6 8.5h5.8l.6-8.5M6.7 7v3.4M9.3 7v3.4"/></svg>',
  chevronsLeft: '<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7.6 3.6 3.2 8l4.4 4.4M12.4 3.6 8 8l4.4 4.4"/></svg>',
};

// The first-open name prompt shows once: only while no name is saved and the phone has not answered it.
export function needsNamePrompt(name, asked) {
  return !String(name || "").trim() && !asked;
}

// Picking a video row warns that audio tracks sync best, until the guest ticks "Don't show this again".
export function videoNoticeNeeded(result, ack) {
  return (result?.kind || "video") === "video" && String(ack || "") !== "1";
}

// Join URL for this room on the origin the guest is already using (same shape as the QR link).
export function joinUrl(origin, room) {
  const base = String(origin || "").replace(/\/+$/, "");
  return `${base}/?room=${encodeURIComponent(String(room || "").trim())}`;
}

export function clampPercent(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return 0;
  return Math.max(0, Math.min(100, Math.round(number)));
}

// Plain-language status for a card: the prep sub-state while preparing; a ready song
// only carries its tier class (left border colour), never a text line.
export function cardStatus(item) {
  if (item?.phase === "ready" && item.tier && TIER_META[item.tier]) {
    return { label: "", cls: TIER_META[item.tier].cls, ready: true };
  }
  if (item?.phase && item.phase !== "ready" && item.phase !== "queued") {
    return { label: prepLabel(item) || "Preparing…", cls: "tier-wait", ready: false };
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
  if (!status.label) return "";
  return `<div class="g-tier ${status.cls}">${esc(status.label)}</div>`;
}

export function nowCardMarkup(now, opts = {}) {
  const status = cardStatus(now);
  const mine = Boolean(opts.mine);
  const swipeable = opts.swipeable ?? mine;
  const playing = opts.playing !== false;
  const controls = status.ready && swipeable;
  const card = `<article class="g-card now ${status.cls}" data-song-id="${esc(now.id)}">
    <div class="g-num g-live"><span class="eq${playing ? "" : " is-paused"}" aria-hidden="true"><i></i><i></i><i></i></span></div>
    <div class="g-main">
      <div class="g-title">${esc(now.title)}</div>
      <div class="g-sub">${subLine(now.artist, now.singer, mine)}</div>
      ${tierMarkup(status)}
      ${progressRowMarkup(now)}
    </div>
    ${swipeable ? swipeHint() : "<span></span>"}
    ${controls ? transportRowMarkup(playing) : ""}
  </article>`;
  if (!swipeable) return card;
  return swipeWrap(
    card,
    `<button class="swipe-action skip" type="button" data-skip-now="${esc(now.id)}" tabindex="-1">${ICON.skip}<span>Skip</span></button>`,
    " now-swipe",
  );
}

// Same Back / Play-Pause / Skip group as the host header, in the Now singing card.
function transportRowMarkup(playing) {
  const label = playing ? "Pause" : "Play";
  return `<div class="transport g-transport" role="group" aria-label="Playback controls">
      <button class="transport-btn" type="button" data-transport="back" title="Restart song (press again for the previous song)" aria-label="Restart song or play the previous song">${ICON.back}</button>
      <button class="transport-btn play" type="button" data-transport="toggle" title="${label}" aria-label="${label}" data-playing="${playing ? "true" : "false"}">${ICON.play}${ICON.pause}</button>
      <button class="transport-btn" type="button" data-transport="skip" title="Skip song" aria-label="Skip song">${ICON.next}</button>
    </div>`;
}

export function queueCardMarkup(item, index, opts = {}) {
  const status = cardStatus(item);
  const mine = Boolean(opts.mine);
  const removable = opts.removable ?? mine;
  const card = `<article class="g-card ${status.cls}${mine ? " mine" : ""}" data-song-id="${esc(item.id)}">
    <div class="g-num">${index + 1}</div>
    <div class="g-main">
      <div class="g-title">${esc(item.title)}</div>
      <div class="g-sub">${subLine(item.artist, item.singer, mine)}</div>
      ${tierMarkup(status)}
      ${progressRowMarkup(item)}
    </div>
    ${removable ? swipeHint() : "<span></span>"}
  </article>`;
  if (!removable) return card;
  return swipeWrap(
    card,
    `<button class="swipe-action remove" type="button" data-remove="${esc(item.id)}" tabindex="-1">${ICON.trash}<span>Remove</span></button>`,
  );
}

function swipeHint() {
  return `<span class="swipe-hint" aria-hidden="true">${ICON.chevronsLeft}</span>`;
}

function swipeWrap(card, action, extraClass = "") {
  return `<div class="swipe-row${extraClass}" data-swipe><div class="swipe-actions">${action}</div>${card}</div>`;
}

export function historyChipMarkup(item) {
  return `<button class="again" type="button" data-sing-again="${esc(item.video_id)}">
    <img src="${esc(item.thumbnail_url)}" alt="" loading="lazy">
    <span class="again-txt"><span class="again-title">${esc(item.title)}</span><span class="again-sub">${esc(item.artist)}</span></span>
    <span class="again-go">${ICON.repeat}</span>
  </button>`;
}

export function queueSummaryText(state) {
  return queueSummary(state?.queue || []);
}

export function resultState(result, state) {
  if (!result) return "";
  if (state?.now_playing?.video_id === result.video_id) return "now";
  if ((state?.queue || []).some((item) => item.video_id === result.video_id)) return "queued";
  return "";
}

// Search-result lyrics pills. Levels come from the LRCLIB probe (word/line/plain/none);
// "generated" marks a miss the host's vocal remover will transcribe after queueing,
// "checking" is a probe in flight and "unknown" means LRCLIB is rate limiting the check.
const LYRICS_PILLS = {
  word: {
    cls: "tier-verified",
    label: "Word sync",
    tip: "LRCLIB word-level timing — best for karaoke",
  },
  line: { cls: "tier-vocal", label: "Synced", tip: "LRCLIB line-timed lyrics" },
  plain: {
    cls: "tier-plain",
    label: "Text only",
    tip: "Plain lyrics — SingSong can add timings after queueing",
  },
  none: { cls: "tier-none", label: "No lyrics", tip: "No matching LRCLIB record for this row" },
  generated: {
    cls: "tier-generated",
    label: "Generated lyrics",
    tip: "No LRCLIB record — lyrics generated from the audio after queueing",
  },
  checking: {
    cls: "tier-wait",
    label: "Checking",
    tip: "Looking up lyrics in LRCLIB",
    dot: true,
  },
  unknown: { cls: "tier-wait", label: "Not checked", tip: "Lyrics check paused", unknown: true },
};

export function lyricsPillMarkup(level) {
  const meta = LYRICS_PILLS[level];
  if (!meta) return "";
  const dot = meta.dot ? '<span class="res-lp-dot" aria-hidden="true"></span>' : "";
  const cls = `res-lp ${meta.cls}${meta.unknown ? " is-unknown" : ""}`;
  return `<span class="${cls}" title="${esc(meta.tip)}">${dot}${meta.label}</span>`;
}

export function resultRowMarkup(result, state, lyricsLevel = "") {
  const st = resultState(result, state);
  const kind = result.kind === "song"
    ? '<span class="res-kind" title="Official audio track">Audio</span>'
    : '<span class="res-kind is-video" title="YouTube video upload">Video</span>';
  const lyricsPill = lyricsPillMarkup(lyricsLevel);
  const channel = result.channel
    ? `<span class="res-channel">${esc(result.channel)}</span>`
    : "";
  const trailing = st === "now"
    ? `<span class="res-state tier-verified">${ICON.check}Now singing</span>`
    : st === "queued"
      ? '<span class="res-state tier-wait">In queue</span>'
      : `<span class="res-add">${ICON.plus}</span>`;
  const attrs = st ? " disabled" : ` data-result="${esc(result.video_id)}"`;
  return `<button type="button" class="res${st ? " is-set" : ""}"${attrs}>
    <img src="${esc(result.thumbnail_url)}" alt="" loading="lazy">
    <span class="res-txt"><span class="res-title">${esc(result.title)}</span><span class="res-meta">${kind}${lyricsPill}<span class="res-dur">${formatDuration(result.duration_sec)}</span></span>${channel}</span>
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
