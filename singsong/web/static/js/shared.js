export const TIER_META = {
  instrumental_verified: {
    label: "Instrumental · verified sync",
    short: "Verified",
    cls: "tier-verified",
  },
  instrumental_unverified: {
    label: "Instrumental · sync unverified",
    short: "Instrumental",
    cls: "tier-unverified",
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
  aligning: "Checking sync…",
  ready: "Ready",
};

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

export function itemStatus(item) {
  if (item?.phase === "ready" && item.tier && TIER_META[item.tier]) {
    return TIER_META[item.tier];
  }
  const label = PHASE_LABEL[item?.phase] || item?.phase || "Waiting";
  return { label, short: label, cls: "tier-wait" };
}

export function parseSongMetadata(videoTitle, channel) {
  const stripBrackets = (s) => s.replace(/[([【（][^)\]】）]*[)\]】）]/g, " ");
  const stripNoise = (s) =>
    s.replace(
      /\s+(?:official\s+)?(?:music\s+)?(?:video|lyric\s+video|lyrics|audio|visuali[sz]er|hd|4k|remaster(?:ed)?)\b.*$/i,
      " ",
    );
  let title = stripBrackets(String(videoTitle || "")).replace(/\s+/g, " ").trim();
  title = stripNoise(title).replace(/\s*[-–—]\s*$/, "").trim();
  const match = title.match(/^(.+?)\s+[-–—]\s+(.+)$/);
  if (match) {
    return { artist: match[1].trim(), title: match[2].trim() };
  }
  const artist = String(channel || "")
    .replace(/\s*-\s*Topic\s*$/i, "")
    .replace(/\s*VEVO\s*$/i, "")
    .trim();
  return { artist, title: title || String(videoTitle || "").trim() };
}
