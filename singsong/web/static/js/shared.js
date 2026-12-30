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

// Sub-state inside a preparing phase (SongItem.prep_stage); the phase label is the fallback.
export const STAGE_LABEL = {
  fetch: "Downloading audio…",
  upload: "Uploading audio…",
  wait: "Waiting for the remote PC…",
  decode: "Preparing audio…",
  separate: "Removing vocals…",
  transcribe: "Transcribing lyrics…",
  web: "Searching lyrics online…",
  qwen: "Transcribing lyrics…",
  predict: "Refining lyrics…",
  encode: "Encoding backing track…",
  timing: "Checking lyric timing…",
  sync: "Syncing lyrics…",
};

// Colour themes. Midnight is the palette in app.css :root; every other id has a
// :root[data-theme="<id>"] block in app.css and cast/receiver/display.css, and the colours
// here mirror that block's --ss-bg / --ss-surface / --ss-accent / --ss-text for the swatches.
export const THEMES = [
  { id: "midnight", label: "Midnight", bg: "#090B0F", surface: "#12151B", accent: "#E8EBEF", text: "#F2F4F7" },
  { id: "stage-lights", label: "Stage Lights", bg: "#120906", surface: "#1D0F09", accent: "#FFB347", text: "#FFF4E6" },
  { id: "neon-arcade", label: "Neon Arcade", bg: "#06081A", surface: "#10153A", accent: "#22E1FF", text: "#F2F6FF" },
  { id: "green-room", label: "Green Room", bg: "#07130E", surface: "#0D2118", accent: "#45D68A", text: "#F1F8F2" },
  { id: "vinyl-lounge", label: "Vinyl Lounge", bg: "#F4EADB", surface: "#FBF4E8", accent: "#7B1E2B", text: "#2B1B14" },
];
export const DEFAULT_THEME = "midnight";

export function themeFor(value) {
  return THEMES.find((theme) => theme.id === value) || THEMES[0];
}

// Switches the palette on <html>; the stylesheets key their token overrides on :root[data-theme].
export function applyTheme(value) {
  const theme = themeFor(value);
  const root = globalThis.document?.documentElement;
  if (root?.dataset && root.dataset.theme !== theme.id) root.dataset.theme = theme.id;
  const meta = globalThis.document?.querySelector?.('meta[name="theme-color"]');
  if (meta?.setAttribute) meta.setAttribute("content", theme.bg);
  return theme.id;
}

// What a preparing song is doing right now: its sub-state when known, else its phase.
export function prepLabel(item) {
  return STAGE_LABEL[item?.prep_stage] || PHASE_LABEL[item?.phase] || item?.phase || "Waiting";
}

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

// Single-line title/artist fields (processing screen, lyrics header): the line itself clips and
// scrolls its tail into view when the text overflows, with the queue marquee's distance/duration.
export function setupPeekLines(root) {
  if (!root?.querySelectorAll) return;
  root.querySelectorAll(".peek-line").forEach((el) => {
    el.classList.remove("is-scrolling");
    el.style.removeProperty("--peek-distance");
    el.style.removeProperty("--peek-duration");
    const plan = marqueeMetrics(el.scrollWidth, el.clientWidth);
    if (!plan) return;
    el.style.setProperty("--peek-distance", `${plan.distance}px`);
    el.style.setProperty("--peek-duration", `${plan.durationSec}s`);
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

// "…Instrumental -3.2s": shift appended to the backing value; zero shifts stay implicit.
export function formatShift(sec) {
  const value = Number(sec);
  if (!Number.isFinite(value) || Math.abs(value) < 0.05) return "";
  return `${value < 0 ? "-" : "+"}${Math.abs(value).toFixed(1)}s`;
}

function shiftSentence(sec) {
  const value = Number(sec);
  const amount = Math.abs(value).toFixed(1);
  return `A separate YouTube instrumental, aligned ${amount} s ${value < 0 ? "earlier" : "later"}.`;
}

// The three outcomes behind a ready song: backing source, lyric text source and sync.
export function qualityBadgeView(item) {
  if (!item || item.phase !== "ready") return null;
  const lyrics = item.lyrics || null;
  const source = String(lyrics?.source || "");
  const tier = String(item.tier || "");

  let backing;
  if (item.playback === "generated" && item.instrumental_audio) {
    backing = {
      dot: "bg-generated",
      value: "Generated",
      title: "Generated",
      sentence: "Made from this song's own audio with the vocal remover.",
    };
  } else if (item.playback === "instrumental" && item.instrumental_video_id) {
    const shift = formatShift(item.shift_sec);
    backing = {
      dot: "bg-verified",
      value: shift ? `Instrumental ${shift}` : "Instrumental",
      title: shift ? `Instrumental ${shift}` : "Instrumental",
      sentence: shift
        ? shiftSentence(item.shift_sec)
        : "A separate YouTube instrumental, matched to this song.",
    };
  } else if (tier === "instrumental_unverified") {
    backing = {
      dot: "bg-unverified",
      value: "Original",
      title: "Original",
      sentence: "An instrumental candidate couldn't be verified, so the original plays.",
    };
  } else {
    backing = {
      dot: "bg-original",
      value: "Original",
      title: "Original",
      sentence: "Plays the original YouTube track.",
    };
  }

  let lyricAxis;
  if (!lyrics) {
    lyricAxis = {
      dot: "lg-none",
      value: "None",
      title: "None",
      sentence: "No lyrics were found for this song.",
    };
  } else if (source === "neural-karaoke") {
    lyricAxis = {
      dot: "lg-generated",
      value: "Generated",
      title: "Generated",
      sentence: "Transcribed from this song's audio.",
    };
  } else if (source === "web-lyrics") {
    lyricAxis = {
      dot: "lg-found",
      value: "Web",
      title: "Web",
      sentence: "Lyrics found on the web and matched to this song's audio.",
    };
  } else if (source === "neural-sync") {
    lyricAxis = {
      dot: "lg-found",
      value: "Found",
      title: "Found",
      sentence: "Lyrics from a lyrics database.",
    };
  } else {
    const provider =
      source === "betterlyrics" ? "Better Lyrics" : source === "lrclib" ? "LRCLIB" : source || "lyrics database";
    lyricAxis = {
      dot: "lg-found",
      value: "Found",
      title: "Found",
      sentence: `Lyrics from ${provider}.`,
    };
  }

  let syncAxis;
  if (!lyrics) {
    syncAxis = {
      dot: "sg-none",
      value: "None",
      title: "None",
      sentence: "No timed lyrics, so the song is skipped.",
    };
  } else if (!lyrics.synced) {
    syncAxis = {
      dot: "sg-plain",
      value: "Text only",
      title: "Text only",
      sentence: "Lyrics shown without timings.",
    };
  } else if (source === "neural-sync" || source === "web-lyrics") {
    syncAxis = {
      dot: "sg-synced",
      value: "Synced · inferred",
      title: "Synced · inferred",
      sentence: "Line timings inferred from this song's audio.",
    };
  } else if (lyrics.timing === "word") {
    syncAxis = {
      dot: "sg-synced",
      value: "Synced · word",
      title: "Synced · word",
      sentence: "Word timings matched this song.",
    };
  } else if (lyrics.timing === "syllable") {
    syncAxis = {
      dot: "sg-synced",
      value: "Synced · syllable",
      title: "Synced · syllable",
      sentence: "Syllable timings matched this song.",
    };
  } else if (source === "neural-karaoke") {
    syncAxis = {
      dot: "sg-synced",
      value: "Synced · line",
      title: "Synced · line",
      sentence: "Timings from the Whisper word clock.",
    };
  } else {
    syncAxis = {
      dot: "sg-synced",
      value: "Synced · line",
      title: "Synced · line",
      sentence: "Line timings matched this song.",
    };
  }

  return { backing, lyrics: lyricAxis, sync: syncAxis };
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
