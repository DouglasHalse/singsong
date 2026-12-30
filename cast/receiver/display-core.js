export const DISPLAY_NAMESPACE = "urn:x-cast:com.douglashalse.singsong";
export const DISPLAY_STALE_MS = 5000;
// Mirrors THEMES in shared.js; this bundle stays standalone for the Cast receiver.
export const THEME_IDS = ["midnight", "stage-lights", "neon-arcade", "green-room", "vinyl-lounge"];

// The host theme rides in the snapshot; display.css carries the matching :root[data-theme]
// blocks.
function applyTheme(value) {
  const id = THEME_IDS.includes(value) ? value : THEME_IDS[0];
  const root = globalThis.document?.documentElement;
  if (root?.dataset && root.dataset.theme !== id) root.dataset.theme = id;
}

const TIER_META = {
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

const PHASE_LABEL = {
  queued: "Waiting",
  finding_lyrics: "Finding lyrics…",
  finding_instrumental: "Finding instrumental…",
  separating_vocals: "Removing vocals…",
  aligning: "Checking sync…",
  ready: "Ready",
};

// Sub-state labels, mirroring STAGE_LABEL in shared.js; the Cast receiver bundles this module standalone.
const STAGE_LABEL = {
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

function marqueeMetrics(textWidth, availableWidth) {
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

// Mirrors setupPeekLines in shared.js; the Cast receiver bundles this module standalone.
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

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[ch]));
}

function initials(name) {
  return String(name || "?").trim().slice(0, 1).toUpperCase() || "?";
}

export function queueSummaryText(snapshot) {
  const queue = snapshot?.queue || [];
  if (queue.length === 0) return "";
  const totalSec = queue.reduce((sum, item) => sum + Math.max(0, Number(item.duration_sec) || 0), 0);
  const minutes = Math.max(1, Math.round(totalSec / 60));
  return `${queue.length} ${queue.length === 1 ? "song" : "songs"} · ~${minutes} min`;
}

function preparingCard(item) {
  return (
    Boolean(item?.phase) &&
    item.phase !== "ready" &&
    item.phase !== "queued" &&
    Number.isFinite(Number(item?.progress))
  );
}

function singerChipMarkup(singer) {
  const name = String(singer || "").trim();
  if (!name) return "";
  return `<span class="avatar sm">${esc(initials(name))}</span>${esc(name)}`;
}

export function queueHeadMarkup(snapshot) {
  const summary = queueSummaryText(snapshot);
  const last = snapshot?.just_sang;
  const justSang =
    last && last.title
      ? `<div class="disp-just-sang"><span class="label">Just sang</span><strong>${esc(last.title)}</strong>${last.artist ? ` · ${esc(last.artist)}` : ""}${last.singer ? ` <span class="ds-singer">${singerChipMarkup(last.singer)}</span>` : ""}</div>`
      : "";
  return `<div class="disp-queue-head"><div class="dh-left"><span class="disp-upnext">Up next</span>${summary ? `<span class="disp-queue-meta">${esc(summary)}</span>` : ""}</div>${justSang}</div>`;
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

// Mirrors qualityBadgeView in shared.js; the Cast receiver bundles this module standalone.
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

export function qualityBadgeView(item) {
  if (!item || item.phase !== "ready") return null;
  const lyrics = item.lyrics || null;
  const source = String(lyrics?.source || "");
  const tier = String(item.tier || "");

  let backing;
  if (item.playback === "generated" && item.instrumental_audio) {
    backing = { dot: "bg-generated", value: "Generated", title: "Generated", sentence: "Made from this song's own audio with the vocal remover." };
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
    backing = { dot: "bg-original", value: "Original", title: "Original", sentence: "Plays the original YouTube track." };
  }

  let lyricAxis;
  if (!lyrics) {
    lyricAxis = { dot: "lg-none", value: "None", title: "None", sentence: "No lyrics were found for this song." };
  } else if (source === "neural-karaoke") {
    lyricAxis = { dot: "lg-generated", value: "Generated", title: "Generated", sentence: "Transcribed from this song's audio." };
  } else if (source === "web-lyrics") {
    lyricAxis = {
      dot: "lg-found",
      value: "Web",
      title: "Web",
      sentence: "Lyrics found on the web and matched to this song's audio.",
    };
  } else if (source === "neural-sync") {
    lyricAxis = { dot: "lg-found", value: "Found", title: "Found", sentence: "Lyrics from a lyrics database." };
  } else {
    const provider =
      source === "betterlyrics" ? "Better Lyrics" : source === "lrclib" ? "LRCLIB" : source || "lyrics database";
    lyricAxis = { dot: "lg-found", value: "Found", title: "Found", sentence: `Lyrics from ${provider}.` };
  }

  let syncAxis;
  if (!lyrics) {
    syncAxis = { dot: "sg-none", value: "None", title: "None", sentence: "No timed lyrics, so the song is skipped." };
  } else if (!lyrics.synced) {
    syncAxis = { dot: "sg-plain", value: "Text only", title: "Text only", sentence: "Lyrics shown without timings." };
  } else if (source === "neural-sync" || source === "web-lyrics") {
    syncAxis = {
      dot: "sg-synced",
      value: "Synced · inferred",
      title: "Synced · inferred",
      sentence: "Line timings inferred from this song's audio.",
    };
  } else if (lyrics.timing === "word") {
    syncAxis = { dot: "sg-synced", value: "Synced · word", title: "Synced · word", sentence: "Word timings matched this song." };
  } else if (lyrics.timing === "syllable") {
    syncAxis = {
      dot: "sg-synced",
      value: "Synced · syllable",
      title: "Synced · syllable",
      sentence: "Syllable timings matched this song.",
    };
  } else if (source === "neural-karaoke") {
    syncAxis = { dot: "sg-synced", value: "Synced · line", title: "Synced · line", sentence: "Timings from the Whisper word clock." };
  } else {
    syncAxis = { dot: "sg-synced", value: "Synced · line", title: "Synced · line", sentence: "Line timings matched this song." };
  }

  return { backing, lyrics: lyricAxis, sync: syncAxis };
}

export function qualityBarMarkup(item) {
  const view = qualityBadgeView(item);
  if (!view) return "";
  const cell = (label, axis) =>
    `<span class="cell"><span class="label">${label}</span><span class="val"><span class="qdot ${esc(axis.dot)}"></span>${esc(axis.value)}</span></span>`;
  return `<div class="disp-quality" role="group" aria-label="Song quality">${cell("Backing", view.backing)}${cell("Lyrics", view.lyrics)}${cell("Sync", view.sync)}</div>`;
}

export function playbackTimeSec(snapshot, hostNowMs) {
  const playback = snapshot?.playback;
  if (!playback) return null;
  const position = Number(playback.position_sec) || 0;
  if (!playback.playing) return position;
  const elapsed = hostNowMs - (Number(playback.at_ms) || 0);
  if (!Number.isFinite(elapsed) || elapsed > DISPLAY_STALE_MS) return position;
  return position + Math.max(0, elapsed) / 1000;
}

export function isPlaybackStale(snapshot, hostNowMs) {
  const playback = snapshot?.playback;
  if (!playback || !playback.playing) return false;
  return hostNowMs - (Number(playback.at_ms) || 0) > DISPLAY_STALE_MS;
}

export function lyricTimeSec(snapshot, hostNowMs) {
  const time = playbackTimeSec(snapshot, hostNowMs);
  if (time === null) return null;
  return time - (Number(snapshot?.now?.shift_sec) || 0);
}

export function activeLineIndex(lines, timeSec) {
  if (!Array.isArray(lines) || lines.length === 0) return -1;
  let lo = 0;
  let hi = lines.length - 1;
  let ans = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (lines[mid].start_sec <= timeSec) {
      ans = mid;
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }
  return ans;
}

export function activeWordIndex(words, timeSec) {
  if (!Array.isArray(words) || words.length === 0) return -1;
  if (!Number.isFinite(timeSec)) return -1;
  let lo = 0;
  let hi = words.length - 1;
  let ans = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (words[mid].start_sec <= timeSec) {
      ans = mid;
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }
  return ans;
}

export function currentLineIndex(snapshot, hostNowMs) {
  const time = lyricTimeSec(snapshot, hostNowMs);
  if (time === null) return -1;
  return activeLineIndex(snapshot?.now?.lyrics?.lines, time);
}

export function lyricFrame(snapshot, hostNowMs) {
  const timeSec = lyricTimeSec(snapshot, hostNowMs);
  const lines = snapshot?.now?.lyrics?.lines;
  const lineIdx = timeSec === null ? -1 : activeLineIndex(lines, timeSec);
  const words = lineIdx >= 0 ? lines?.[lineIdx]?.words : null;
  const wordIdx = Array.isArray(words) && words.length > 0 ? activeWordIndex(words, timeSec) : -1;
  return { timeSec, lineIdx, wordIdx };
}

// One tick per synced lyric line that has text, timed on the media clock the host reports
// (lyric start plus the instrumental shift) and kept inside the song duration.
export function timelineTicks(snapshot) {
  const now = snapshot?.now;
  const duration = Number(now?.duration_sec) || 0;
  if (!(duration > 0)) return [];
  const shiftSec = Number(now?.shift_sec) || 0;
  const ticks = [];
  for (const line of Array.isArray(now?.lyrics?.lines) ? now.lyrics.lines : []) {
    const start = Number(line?.start_sec) + shiftSec;
    const text = String(line?.text ?? "").replace(/\s+/g, " ").trim();
    if (!Number.isFinite(start) || start < 0 || start > duration || !text) continue;
    ticks.push({ start, text });
  }
  return ticks;
}

// Index of the last tick that has started, or -1 before the first line.
export function timelineTickIndex(ticks, timeSec) {
  let lo = 0;
  let hi = ticks.length - 1;
  let ans = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (ticks[mid].start <= timeSec) {
      ans = mid;
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }
  return ans;
}

// Passive lyrics timeline under the display stage: the host scrubs the same rail; the TV only
// shows the playhead and the lit ticks.
export function timelineMarkup(snapshot, positionSec = 0) {
  const duration = Number(snapshot?.now?.duration_sec) || 0;
  if (!(duration > 0)) return "";
  const ticks = timelineTicks(snapshot);
  const position = Math.max(0, Math.min(Number(positionSec) || 0, duration));
  const active = timelineTickIndex(ticks, position);
  const marks = ticks
    .map(
      (tick, index) =>
        `<i class="tl-tick${index <= active ? " on" : ""}${index === active ? " cur" : ""}" data-start="${tick.start}" style="left:${((tick.start / duration) * 100).toFixed(2)}%"></i>`,
    )
    .join("");
  return `<div class="tl disp-timeline" data-duration="${duration}" aria-hidden="true"><div class="tl-base"></div><div class="tl-fill" style="width:${((position / duration) * 100).toFixed(2)}%"></div><div class="tl-ticks">${marks}</div></div>`;
}

export function wordMarkup(words, timeSec) {
  const active = activeWordIndex(words, timeSec);
  return words
    .map((word, index) => {
      const state = index === active ? " active" : index < active ? " past" : "";
      return `<span class="lyric-word${state}">${esc(word.text ?? "")}</span>`;
    })
    .join("");
}

export function clockOffsetFromPong(hostSentMs, hostReceivedMs, receiverMs) {
  const rtt = hostReceivedMs - hostSentMs;
  return hostSentMs + rtt / 2 - receiverMs;
}

export function estimateServerOffset(samples) {
  if (!Array.isArray(samples) || samples.length === 0) return 0;
  let best = samples[0];
  for (const sample of samples) {
    if (sample.t1 - sample.t0 < best.t1 - best.t0) best = sample;
  }
  return best.serverMs - (best.t0 + best.t1) / 2;
}

export function stageStructureKey(snapshot) {
  const now = snapshot?.now;
  const lines = now?.lyrics?.lines || [];
  const wordCount = lines.reduce((total, line) => total + (line?.words?.length || 0), 0);
  return [
    snapshot?.mode || "lobby",
    snapshot?.room_code || "",
    snapshot?.guest_url || "",
    now?.id || "",
    now?.singer || "",
    now?.phase || "",
    now?.tier || "",
    now?.playback || "",
    now?.lyrics?.source || "",
    now?.lyrics?.synced ? "s" : "u",
    now?.lyrics?.timing || "",
    now?.shift_sec ?? "",
    wordCount,
    lines.length,
  ].join("|");
}

export function queueStructureKey(snapshot) {
  return (snapshot?.queue || [])
    .map((item) => `${item.id}:${item.phase}:${item.tier || ""}`)
    .join(",");
}

// The stage key leaves the queue out: a guest adding/removing a song or a waiting song
// changing prep phase only re-renders the footer, never the stage (rebuilding the stage
// would replace #disp-lyrics and reset the lyric scroll transition mid-line).
export function structureKey(snapshot) {
  return `${stageStructureKey(snapshot)}|${queueStructureKey(snapshot)}`;
}

export function progressStructureKey(snapshot) {
  const now = snapshot?.now;
  const queue = (snapshot?.queue || [])
    .map(
      (item) =>
        `${item.id}:${item.phase}:${item.prep_stage || ""}:${item.tier || ""}:${prepProgress(item)}`,
    )
    .join(",");
  return `${now?.id || ""}:${now?.phase || ""}:${now?.prep_stage || ""}:${prepProgress(now)}|${queue}`;
}

export function prepProgress(item) {
  const value = Number(item?.progress);
  return Number.isFinite(value) ? Math.max(0, Math.min(100, Math.round(value))) : 0;
}

// What a preparing song is doing right now: its sub-state when known, else its phase.
export function prepStageLabel(item) {
  return STAGE_LABEL[item?.prep_stage] || PHASE_LABEL[item?.phase] || item?.phase || "";
}

export function prepPhaseLabel(item) {
  const pct = prepProgress(item);
  const phase = prepStageLabel(item);
  return phase ? `${phase} · ${pct}%` : `${pct}%`;
}

export function queueMarkup(snapshot) {
  const queue = snapshot?.queue || [];
  if (queue.length === 0) {
    return `<div class="disp-empty">Queue is empty — scan the QR code to add songs.</div>`;
  }
  return queue
    .map((item, index) => {
      const meta = itemStatus(item);
      const singer = String(item.singer || "").trim()
        ? `<span class="disp-q-singer">${singerChipMarkup(item.singer)}</span>`
        : "";
      const prog = preparingCard(item)
        ? `<span class="disp-q-prog"><span class="disp-q-phase">${esc(prepStageLabel(item))}</span><span class="disp-bar-mini"><span style="width:${prepProgress(item)}%"></span></span></span>`
        : "";
      // Only a song that is not ready yet gets a badge (waiting or its progress percent);
      // ready cards carry no compatibility tier text.
      const badge =
        item?.phase === "ready"
          ? ""
          : `<span class="disp-q-badge badge ${meta.cls}">${esc(meta.short)}</span>`;
      return `<article class="disp-q-card ${meta.cls}" data-id="${esc(item.id)}">
        <span class="disp-q-index">${index + 1}</span>
        <span class="disp-q-main"><span class="disp-q-title"><span class="marquee-text">${esc(item.title)}</span></span><span class="disp-q-artist"><span class="marquee-text">${esc(item.artist)}</span></span>${singer}${prog}</span>
        ${badge}
      </article>`;
    })
    .join("");
}

function displayLineMarkup(line, index, activeIdx, timeSec) {
  const classes = ["lyrics-line"];
  if (activeIdx >= 0 && index === activeIdx) classes.push("active");
  else if (activeIdx >= 0 && index < activeIdx) classes.push("past");
  const words = Array.isArray(line?.words) && line.words.length > 0 ? line.words : null;
  const content = words
    ? wordMarkup(words, index === activeIdx ? timeSec : Number.NaN)
    : esc(line?.text ?? "");
  return `<div class="${classes.join(" ")}" data-line="${index}">${content}</div>`;
}

export function lyricsMarkup(snapshot, lineIdx = -1, timeSec) {
  const doc = snapshot?.now?.lyrics;
  if (!doc) return `<div class="disp-no-lyrics">No lyrics for this song</div>`;
  if (!doc.synced) {
    return `<div class="disp-plain">${esc(doc.plain_text || "").replace(/\n/g, "<br>")}</div>`;
  }
  const lines = Array.isArray(doc.lines) ? doc.lines : [];
  const activeIdx = lineIdx >= 0 && lineIdx < lines.length ? lineIdx : -1;
  const rows =
    lines.length > 0
      ? lines.map((line, index) => displayLineMarkup(line, index, activeIdx, timeSec)).join("")
      : `<div class="lyrics-line">♪</div>`;
  return `<div class="lyrics-track" data-active-line="${activeIdx}">${rows}</div>`;
}

function applyDisplayWordStates(lineEl, words, timeSec) {
  const wordIdx =
    Array.isArray(words) && words.length > 0 ? activeWordIndex(words, timeSec) : -1;
  lineEl.querySelectorAll(".lyric-word").forEach((span, index) => {
    span.classList.toggle("active", index === wordIdx);
    span.classList.toggle("past", index < wordIdx);
  });
  lineEl.dataset.activeWord = String(wordIdx);
}

export function positionLyricsView(container, { animate = false } = {}) {
  if (!container) return;
  const track = container.querySelector(".lyrics-track");
  if (!track) return;
  const lines = Array.from(track.querySelectorAll(".lyrics-line"));
  if (lines.length === 0) return;
  const viewportHeight = container.clientHeight;
  if (!viewportHeight) return;
  const focus = Math.max(96, Math.min(viewportHeight * 0.4, viewportHeight - 96));
  const activeIdx = Number(track.dataset.activeLine ?? "-1");
  const targetLine =
    activeIdx >= 0 && activeIdx < lines.length ? lines[activeIdx] : lines[0];
  const target =
    Math.round((focus - (targetLine.offsetTop + targetLine.offsetHeight / 2)) * 100) / 100;
  if (!animate) {
    track.classList.add("no-motion");
    track.style.transform = `translateY(${target}px)`;
    if (typeof requestAnimationFrame === "function") {
      requestAnimationFrame(() => track.classList.remove("no-motion"));
    } else {
      track.classList.remove("no-motion");
    }
    return;
  }
  track.classList.remove("no-motion");
  track.style.transform = `translateY(${target}px)`;
}

export function updateLyricsView(
  container,
  snapshot,
  lineIdx = -1,
  timeSec,
  { animate = true } = {},
) {
  if (!container) return;
  const track = container.querySelector(".lyrics-track");
  if (!track) return;
  const lines = Array.from(track.querySelectorAll(".lyrics-line"));
  if (lines.length === 0) return;
  const activeIdx = lineIdx >= 0 && lineIdx < lines.length ? lineIdx : -1;
  const prevActive = Number(track.dataset.activeLine ?? "-1");
  const activeChanged = prevActive !== activeIdx;
  lines.forEach((lineEl, index) => {
    lineEl.classList.toggle("active", index === activeIdx);
    lineEl.classList.toggle("past", activeIdx >= 0 && index < activeIdx);
  });
  const doc = snapshot?.now?.lyrics;
  if (activeChanged) {
    if (prevActive >= 0 && prevActive < lines.length) {
      lines[prevActive]
        .querySelectorAll(".lyric-word")
        .forEach((span) => span.classList.remove("active", "past"));
      delete lines[prevActive].dataset.activeWord;
    }
    if (activeIdx >= 0) {
      applyDisplayWordStates(lines[activeIdx], doc?.lines?.[activeIdx]?.words, timeSec);
    }
    track.dataset.activeLine = String(activeIdx);
    positionLyricsView(container, { animate });
    return;
  }
  if (activeIdx >= 0) {
    const words = doc?.lines?.[activeIdx]?.words;
    const wordIdx =
      Array.isArray(words) && words.length > 0 ? activeWordIndex(words, timeSec) : -1;
    if (lines[activeIdx].dataset.activeWord !== String(wordIdx)) {
      applyDisplayWordStates(lines[activeIdx], words, timeSec);
    }
  }
}

export function stripWordTiming(snapshot) {
  const lyrics = snapshot?.now?.lyrics;
  if (!lyrics || !Array.isArray(lyrics.lines) || !lyrics.lines.some((line) => line?.words?.length)) {
    return snapshot;
  }
  return {
    ...snapshot,
    now: {
      ...snapshot.now,
      lyrics: {
        ...lyrics,
        timing: "line",
        lines: lyrics.lines.map(({ words: _words, ...line }) => line),
      },
    },
  };
}

export function joinRailMarkup(snapshot) {
  const svg =
    typeof snapshot?.qr_svg === "string" && snapshot.qr_svg.trim().startsWith("<svg")
      ? snapshot.qr_svg
      : "";
  const url = String(snapshot?.guest_url || "").replace(/^https?:\/\//, "");
  const room = String(snapshot?.room_code || "").trim();
  if (!svg && !url) return "";
  return `<aside class="disp-side">
      <div class="disp-join-card">
        <div class="disp-join-qr">${svg}</div>
        <div class="disp-join-copy">
          <div class="disp-eyebrow">Join the queue</div>
          <div class="disp-join-url">${esc(url)}</div>
          ${room ? `<div class="disp-join-room">Room ${esc(room)}</div>` : ""}
        </div>
      </div>
    </aside>`;
}

export function displayMarkup(snapshot, lineIdx = -1, { stale = false, paused = false, timeSec } = {}) {
  const mode = snapshot?.mode || "lobby";
  const now = snapshot?.now;
  let stage = "";
  if (mode === "lobby") {
    stage = `<section class="disp-stage disp-lobby">
      <div class="disp-qr">${snapshot?.qr_svg || ""}</div>
      <div class="disp-join">
        <div class="disp-eyebrow">SingSong</div>
        <h1>Scan to add a song</h1>
        <p class="disp-url">${esc(snapshot?.guest_url || "")}</p>
        <p class="disp-sub">Room ${esc(snapshot?.room_code || "")} · phones on the same Wi-Fi</p>
      </div>
    </section>`;
  } else if (mode === "preparing") {
    const pct = prepProgress(now);
    stage = `<section class="disp-stage disp-player disp-preparing">
      <div class="disp-player-body">
        <div class="disp-center disp-prep-main">
          <div class="disp-eyebrow">Preparing song</div>
          <h1 class="peek-line"><span class="peek-text">${esc(now?.title || "")}</span></h1>
          <div class="disp-sub peek-line"><span class="peek-text">${esc(now?.artist || "")}</span></div>
          <div class="disp-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}"><span class="disp-bar-fill" style="width:${pct}%"></span></div>
          <div class="disp-phase">${esc(prepPhaseLabel(now))}</div>
        </div>
        ${joinRailMarkup(snapshot)}
      </div>
    </section>`;
  } else if (mode === "prompt") {
    stage = `<section class="disp-stage disp-player">
      <div class="disp-player-body">
        <div class="disp-center disp-prep-main">
          <div class="disp-eyebrow">No lyrics found</div>
          <h1>${esc(now?.title || "")}</h1>
          <div class="disp-sub">The host will skip it or play it from memory.</div>
        </div>
        ${joinRailMarkup(snapshot)}
      </div>
    </section>`;
  } else {
    // Animate only while the host reports the song playing (paused, pre-start and stale hide it).
    const eq = stale || paused || !snapshot?.playback?.playing ? "" : `<span class="disp-eq" aria-hidden="true"><i></i><i></i><i></i></span>`;
    const singer = String(now?.singer || "").trim()
      ? `<span class="disp-singer">${singerChipMarkup(now.singer)}</span>`
      : "";
    // timeSec is the lyric clock; the timeline playhead is on the media clock.
    const positionSec =
      (Number.isFinite(Number(timeSec)) ? Number(timeSec) : 0) + (Number(now?.shift_sec) || 0);
    stage = `<section class="disp-stage disp-player">
      <div class="disp-meta">
        <div class="disp-meta-main">${eq}<span class="disp-track peek-line"><span class="peek-text">${esc(now?.title || "")} · ${esc(now?.artist || "")}</span></span>${singer}</div>
        ${qualityBarMarkup(now)}
      </div>
      <div class="disp-player-body">
        <div class="disp-lyrics-col">
          <div id="disp-lyrics" class="disp-lyrics">${lyricsMarkup(snapshot, lineIdx, timeSec)}</div>
          ${timelineMarkup(snapshot, positionSec)}
        </div>
        ${joinRailMarkup(snapshot)}
      </div>
    </section>`;
  }
  const notice = stale
    ? `<div class="disp-stale">Waiting for the host…</div>`
    : paused
      ? `<div class="disp-stale">Paused</div>`
      : "";
  return `<div class="display-shell${stale ? " stale" : ""}">${notice}${stage}<footer class="disp-footer">${queueHeadMarkup(snapshot)}<div class="disp-queue">${queueMarkup(snapshot)}</div></footer></div>`;
}

export function updatePreparingView(root, snapshot) {
  const now = snapshot?.now;
  if (!root || !now) return;
  const pct = prepProgress(now);
  const fill = root.querySelector(".disp-bar-fill");
  if (fill && fill.style.width !== `${pct}%`) fill.style.width = `${pct}%`;
  const bar = fill?.parentElement;
  if (bar && bar.getAttribute("aria-valuenow") !== String(pct)) {
    bar.setAttribute("aria-valuenow", String(pct));
  }
  const phase = root.querySelector(".disp-phase");
  const label = prepPhaseLabel(now);
  if (phase && phase.textContent !== label) phase.textContent = label;
}

export function updateQueueView(root, snapshot) {
  if (!root?.querySelectorAll) return;
  const items = new Map((snapshot?.queue || []).map((item) => [item.id, item]));
  root.querySelectorAll(".disp-q-card").forEach((card) => {
    const item = items.get(card.dataset?.id);
    if (!item) return;
    const meta = itemStatus(item);
    const cardClass = `disp-q-card ${meta.cls}`;
    if (card.className !== cardClass) card.className = cardClass;
    const phase = card.querySelector(".disp-q-phase");
    if (phase) {
      const label = prepStageLabel(item);
      if (phase.textContent !== label) phase.textContent = label;
    }
    const badge = card.querySelector(".disp-q-badge");
    if (!badge) return;
    if (badge.textContent !== meta.short) badge.textContent = meta.short;
    const badgeClass = `disp-q-badge badge ${meta.cls}`;
    if (badge.className !== badgeClass) badge.className = badgeClass;
    const bar = card.querySelector(".disp-q-prog .disp-bar-mini > span");
    if (bar) {
      const width = `${prepProgress(item)}%`;
      if (bar.style.width !== width) bar.style.width = width;
    }
  });
}

function songIsPaused(snapshot) {
  const playback = snapshot?.playback;
  if (snapshot?.mode !== "player" || !playback || playback.playing) return false;
  return (Number(playback.position_sec) || 0) > 0.75;
}

export function createDisplaySurface(root) {
  let lastStageKey = "";
  let lastQueueKey = "";
  let lastProgressKey = "";
  let lastLine = -2;
  let lastWord = -2;
  let timeline = { fill: null, ticks: [], active: -2 };

  function bindTimeline() {
    const rail = root.querySelector(".disp-timeline");
    const fill = rail ? rail.querySelector(".tl-fill") : null;
    const tickEls = rail ? Array.from(rail.querySelectorAll(".tl-tick")) : [];
    timeline = {
      fill,
      ticks: tickEls.map((el) => ({ start: Number(el.dataset?.start) || 0, el })),
      active: -2,
    };
  }

  function paintTimeline(snapshot, hostNowMs) {
    if (!timeline.fill) return;
    const duration = Number(snapshot?.now?.duration_sec) || 0;
    if (!(duration > 0)) return;
    const time = playbackTimeSec(snapshot, hostNowMs);
    const position = Math.max(0, Math.min(time === null ? 0 : time, duration));
    const width = `${((position / duration) * 100).toFixed(2)}%`;
    if (timeline.fill.style.width !== width) timeline.fill.style.width = width;
    const active = timelineTickIndex(timeline.ticks, position);
    if (active === timeline.active) return;
    timeline.active = active;
    timeline.ticks.forEach((tick, index) => {
      tick.el.classList.toggle("on", index <= active);
      tick.el.classList.toggle("cur", index === active);
    });
  }

  function draw(snapshot, hostNowMs) {
    if (!snapshot || !root) return;
    applyTheme(snapshot.theme);
    const stale = isPlaybackStale(snapshot, hostNowMs);
    const paused = songIsPaused(snapshot);
    const eqPlaying = !stale && Boolean(snapshot?.playback?.playing);
    const frame = lyricFrame(snapshot, hostNowMs);
    const stageKey = `${stageStructureKey(snapshot)}|${stale ? "s" : ""}${paused ? "p" : ""}${eqPlaying ? "e" : ""}`;
    if (stageKey !== lastStageKey) {
      lastStageKey = stageKey;
      lastQueueKey = queueStructureKey(snapshot);
      lastProgressKey = progressStructureKey(snapshot);
      lastLine = frame.lineIdx;
      lastWord = frame.wordIdx;
      root.classList.remove("display-missing");
      root.innerHTML = displayMarkup(snapshot, frame.lineIdx, {
        stale,
        paused,
        timeSec: frame.timeSec,
      });
      const box = root.querySelector("#disp-lyrics");
      if (box) positionLyricsView(box, { animate: false });
      setupMarquees(root);
      setupPeekLines(root);
      globalThis.document?.fonts?.ready?.then(() => {
        setupMarquees(root);
        setupPeekLines(root);
      });
      bindTimeline();
      paintTimeline(snapshot, hostNowMs);
      return;
    }
    const queueKey = queueStructureKey(snapshot);
    if (queueKey !== lastQueueKey) {
      lastQueueKey = queueKey;
      const footer = root.querySelector(".disp-queue");
      if (footer) {
        footer.innerHTML = queueMarkup(snapshot);
        setupMarquees(footer);
        globalThis.document?.fonts?.ready?.then(() => setupMarquees(footer));
      }
      const head = root.querySelector(".disp-queue-head");
      if (head) head.outerHTML = queueHeadMarkup(snapshot);
    }
    const progressKey = progressStructureKey(snapshot);
    if (progressKey !== lastProgressKey) {
      lastProgressKey = progressKey;
      if (snapshot.mode === "preparing") updatePreparingView(root, snapshot);
      updateQueueView(root, snapshot);
    }
    if (
      snapshot.mode === "player" &&
      (frame.lineIdx !== lastLine || frame.wordIdx !== lastWord)
    ) {
      const lineChanged = frame.lineIdx !== lastLine;
      lastLine = frame.lineIdx;
      lastWord = frame.wordIdx;
      const box = root.querySelector("#disp-lyrics");
      if (box) {
        updateLyricsView(box, snapshot, frame.lineIdx, frame.timeSec, {
          animate: lineChanged,
        });
      }
    }
    if (snapshot.mode === "player") paintTimeline(snapshot, hostNowMs);
  }

  return { draw };
}
