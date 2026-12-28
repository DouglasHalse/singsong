export const TIER_META = {
  instrumental_verified: {
    label: "Instrumental · verified sync",
    short: "Verified",
    cls: "tier-verified",
  },
  instrumental_unverified: {
    label: "Original vocals · instrumental unverified",
    short: "Unverified",
    cls: "tier-unverified",
  },
  instrumental_generated: {
    label: "Neural instrumental · synced lyrics",
    short: "Neural",
    cls: "tier-generated",
  },
  neural_synced: {
    label: "Neural synced lyrics",
    short: "Neural sync",
    cls: "tier-generated",
  },
  vocal_synced: {
    label: "Original vocals · synced lyrics",
    short: "Vocals",
    cls: "tier-vocal",
  },
  plain_lyrics: {
    label: "Lyrics only · no timings",
    short: "Text only",
    cls: "tier-plain",
  },
  no_lyrics: {
    label: "No lyrics · skip suggested",
    short: "No lyrics",
    cls: "tier-none",
  },
};

export const PHASE_LABEL = {
  queued: "Waiting",
  finding_lyrics: "Finding lyrics…",
  finding_instrumental: "Finding instrumental…",
  separating_vocals: "Removing vocals…",
  aligning: "Checking sync…",
  ready: "Ready",
};

export function initials(name) {
  return String(name || "?").trim().slice(0, 1).toUpperCase() || "?";
}

// Waiting-queue summary used by the guest meta, the host rail header and the TV footer.
export function queueSummary(queue) {
  const items = Array.isArray(queue) ? queue : [];
  if (items.length === 0) return "";
  const totalSec = items.reduce((sum, item) => sum + Math.max(0, Number(item.duration_sec) || 0), 0);
  const minutes = Math.max(1, Math.round(totalSec / 60));
  return `${items.length} ${items.length === 1 ? "song" : "songs"} · ~${minutes} min`;
}

// navigator.clipboard needs a secure context; LAN pages run over plain http, so fall back to execCommand.
export async function writeClipboard(text) {
  if (navigator.clipboard && window.isSecureContext) {
    await navigator.clipboard.writeText(text);
    return;
  }
  const field = document.createElement("textarea");
  field.value = text;
  field.setAttribute("readonly", "");
  field.style.position = "fixed";
  field.style.opacity = "0";
  document.body.appendChild(field);
  field.select();
  const ok = document.execCommand("copy");
  field.remove();
  if (!ok) throw new Error("copy failed");
}

export function marqueeMetrics(textWidth, availableWidth) {
  if (
    !Number.isFinite(textWidth) ||
    !Number.isFinite(availableWidth) ||
    availableWidth <= 0
  ) {
    return null;
  }
  const distance = Math.ceil(textWidth - availableWidth);
  if (distance <= 1) return null;
  const durationSec = Math.max(4, Math.min(18, distance / 32));
  return { distance, durationSec: Math.round(durationSec * 10) / 10 };
}

export function setupMarquees(root) {
  if (!root?.querySelectorAll) return;
  root.querySelectorAll(".marquee-text").forEach((el) => {
    const box = el.parentElement;
    if (!box) return;
    el.classList.remove("is-scrolling");
    el.style.removeProperty("--marquee-distance");
    el.style.removeProperty("--marquee-duration");
    const plan = marqueeMetrics(el.scrollWidth, box.clientWidth);
    if (!plan) return;
    el.style.setProperty("--marquee-distance", `${plan.distance}px`);
    el.style.setProperty("--marquee-duration", `${plan.durationSec}s`);
    el.classList.add("is-scrolling");
  });
}

export function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[ch]));
}

export function formatDuration(totalSec) {
  const s = Math.max(0, Math.round(Number(totalSec) || 0));
  const m = Math.floor(s / 60);
  return `${m}:${String(s % 60).padStart(2, "0")}`;
}

// Snapshots arrive over both the SSE stream and action responses; a cached song can be
// prepared before POST /api/queue's response is parsed, so drop older snapshots.
export function isStaleState(current, next) {
  const currentRev = Number(current?.revision);
  const nextRev = Number(next?.revision);
  return Number.isFinite(currentRev) && Number.isFinite(nextRev) && nextRev < currentRev;
}

export function itemStatus(item) {
  if (item?.phase === "ready" && item.tier && TIER_META[item.tier]) {
    return TIER_META[item.tier];
  }
  // While a song is being prepared its badge is the 0-100% progress, not a tier.
  const progress = Number(item?.progress);
  if (item?.phase && item.phase !== "ready" && item.phase !== "queued" && Number.isFinite(progress)) {
    const pct = Math.max(0, Math.min(100, Math.round(progress)));
    return { label: `Processing · ${pct}%`, short: `${pct}%`, cls: "tier-wait" };
  }
  const label = PHASE_LABEL[item?.phase] || item?.phase || "Waiting";
  return { label, short: label, cls: "tier-wait" };
}

export function backingStatus(item) {
  // Mirrors the player source: an instrumental video, a generated vocal-removed file, or the original video.
  let source = "original";
  if (item?.playback === "instrumental" && item?.instrumental_video_id) source = "instrumental";
  if (item?.playback === "generated" && item?.instrumental_audio) source = "generated";
  const backing = item?.backing || null;
  const canInstrumental =
    source !== "original" ||
    Boolean(backing && (backing.instrumental_video_id || backing.instrumental_audio));
  return {
    source,
    canInstrumental,
  };
}

function backingOptionMarkup(value, label, active) {
  return `<button type="button" class="backing-opt${active ? " is-active" : ""}" data-action="set-backing" data-source="${value}" aria-pressed="${active}">${label}</button>`;
}

export function backingMarkup(item) {
  const status = backingStatus(item);
  if (!status.canInstrumental) {
    return `<span class="backing" data-backing="original"><span class="backing-label">Backing: <strong>Original</strong></span></span>`;
  }
  const instrumental = status.source !== "original";
  return `<span class="backing" data-backing="${status.source}"><span class="backing-label">Backing:</span><span class="backing-switch" role="group" aria-label="Backing track">${backingOptionMarkup("instrumental", "Instrumental", instrumental)}${backingOptionMarkup("original", "Original", !instrumental)}</span></span>`;
}

const CHANNEL_DECORATIONS = [
  /\s*[-–—]\s*topic\s*$/i,
  /vevo\s*$/i,
  /(?:\s*[-–—]\s*|\s+)official(?:\s+(?:artist\s+)?(?:channel|music))?\s*$/i,
  /\s+ch(?:annel)?(?:\.\s*|\s+).*$/i,
  /\s+hololive(?:\s+(?:english|en|id|jp|dev_is))?\s*$/i,
];

export function cleanArtistName(value) {
  let name = String(value || "").replace(/\s+/g, " ").trim();
  let previous;
  do {
    previous = name;
    for (const pattern of CHANNEL_DECORATIONS) {
      name = name.replace(pattern, "");
    }
    name = name.replace(/\s*[-–—]\s*$/, "").trim();
  } while (name !== previous);
  return name;
}

function artistTokens(value) {
  return String(value || "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, " ")
    .split(/\s+/)
    .filter((token) => token.length >= 2 || /^\d+$/.test(token));
}

function tokenSimilarity(sideTokens, channelTokens) {
  if (!sideTokens.length || !channelTokens.length) return 0;
  if (sideTokens.join("") === channelTokens.join("")) return 1;
  const channel = new Set(channelTokens);
  const matched = sideTokens.filter((token) => channel.has(token)).length;
  if (!matched) return 0;
  const recall = matched / sideTokens.length;
  const precision = matched / new Set(channelTokens).size;
  return (2 * recall * precision) / (recall + precision);
}

export function parseSongMetadata(videoTitle, channel) {
  const stripBrackets = (s) => s.replace(/[([【（][^)\]】）]*[)\]】）]/g, " ");
  const stripNoise = (s) =>
    s.replace(
      /\s+(?:official\s+)?(?:music\s+)?(?:video|lyric\s+video|lyrics|audio|visuali[sz]er|hd|4k|remaster(?:ed)?)\b.*$/i,
      " ",
    );
  const stripQuotes = (s) => s.replace(/^["“]+|["”]+$/g, "").trim();
  let title = stripBrackets(String(videoTitle || "")).replace(/\s+/g, " ").trim();
  title = stripNoise(title).replace(/\s*[-–—]\s*$/, "").trim();
  const channelArtist = cleanArtistName(channel);
  const match = title.match(/^(.+?)\s+[-–—]\s+(.+)$/);
  if (match) {
    const left = match[1].trim();
    const right = stripQuotes(match[2].trim());
    const channelTokens = artistTokens(channelArtist);
    const leftScore = tokenSimilarity(artistTokens(left), channelTokens);
    const rightScore = tokenSimilarity(artistTokens(right), channelTokens);
    // "Song - Artist" videos name the artist on the right; the channel confirms it.
    if (rightScore >= 0.5 && rightScore > leftScore) {
      return { artist: channelArtist || right, title: left };
    }
    return { artist: cleanArtistName(left), title: right || match[2].trim() };
  }
  return { artist: channelArtist, title: stripQuotes(title) || String(videoTitle || "").trim() };
}
