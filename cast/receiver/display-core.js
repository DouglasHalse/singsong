export const DISPLAY_NAMESPACE = "urn:x-cast:com.douglashalse.singsong";
export const DISPLAY_STALE_MS = 5000;

const TIER_META = {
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

const PHASE_LABEL = {
  queued: "Waiting",
  finding_lyrics: "Finding lyrics…",
  finding_instrumental: "Finding instrumental…",
  aligning: "Checking sync…",
  ready: "Ready",
};

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[ch]));
}

export function itemStatus(item) {
  if (item?.phase === "ready" && item.tier && TIER_META[item.tier]) {
    return TIER_META[item.tier];
  }
  const label = PHASE_LABEL[item?.phase] || item?.phase || "Waiting";
  return { label, short: label, cls: "tier-wait" };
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

export function currentLineIndex(snapshot, hostNowMs) {
  const time = lyricTimeSec(snapshot, hostNowMs);
  if (time === null) return -1;
  return activeLineIndex(snapshot?.now?.lyrics?.lines, time);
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

export function structureKey(snapshot) {
  const now = snapshot?.now;
  const queue = (snapshot?.queue || [])
    .map((item) => `${item.id}:${item.phase}:${item.tier || ""}`)
    .join(",");
  const lyricCount = now?.lyrics?.lines?.length || 0;
  return [
    snapshot?.mode || "lobby",
    snapshot?.room_code || "",
    snapshot?.guest_url || "",
    now?.id || "",
    now?.phase || "",
    now?.tier || "",
    now?.lyrics?.synced ? "s" : "u",
    lyricCount,
    queue,
  ].join("|");
}

function queueMarkup(queue) {
  if (!queue || queue.length === 0) {
    return `<div class="disp-empty">Queue is empty — scan the QR code to add songs.</div>`;
  }
  return queue
    .map((item, index) => {
      const meta = itemStatus(item);
      return `<article class="disp-q-card ${meta.cls}">
        <span class="disp-q-index">${index + 1}</span>
        <span class="disp-q-main"><span class="disp-q-title">${esc(item.title)}</span><span class="disp-q-artist">${esc(item.artist)}</span></span>
        <span class="disp-q-badge badge ${meta.cls}">${esc(meta.short)}</span>
      </article>`;
    })
    .join("");
}

export function lyricsMarkup(snapshot, lineIdx) {
  const doc = snapshot?.now?.lyrics;
  if (!doc) return `<div class="disp-no-lyrics">No lyrics for this song</div>`;
  if (!doc.synced) {
    return `<div class="disp-plain">${esc(doc.plain_text || "").replace(/\n/g, "<br>")}</div>`;
  }
  const lines = doc.lines || [];
  const current = lineIdx >= 0 && lineIdx < lines.length ? lines[lineIdx] : null;
  const next = lineIdx + 1 < lines.length ? lines[lineIdx + 1] : null;
  return `<div class="disp-prev">${esc(lineIdx > 0 ? lines[lineIdx - 1].text : "")}</div><div class="disp-current">${esc(current ? current.text : "♪")}</div><div class="disp-next">${esc(next ? next.text : "")}</div>`;
}

export function displayMarkup(snapshot, lineIdx = -1, { stale = false } = {}) {
  const mode = snapshot?.mode || "lobby";
  const now = snapshot?.now;
  const meta = itemStatus(now);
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
    stage = `<section class="disp-stage disp-center">
      <div class="disp-eyebrow">Preparing song</div>
      <h1>${esc(now?.title || "")}</h1>
      <div class="disp-sub">${esc(now?.artist || "")}</div>
      <div class="disp-phase">${esc(meta.label)}</div>
    </section>`;
  } else if (mode === "prompt") {
    stage = `<section class="disp-stage disp-center">
      <div class="disp-eyebrow">No lyrics found</div>
      <h1>${esc(now?.title || "")}</h1>
      <div class="disp-sub">The host will skip it or play it from memory.</div>
    </section>`;
  } else {
    stage = `<section class="disp-stage disp-player">
      <div class="disp-meta"><span class="badge ${meta.cls}">${esc(meta.label)}</span><span class="disp-track">${esc(now?.title || "")} · ${esc(now?.artist || "")}</span></div>
      <div id="disp-lyrics" class="disp-lyrics">${lyricsMarkup(snapshot, lineIdx)}</div>
    </section>`;
  }
  return `<div class="display-shell${stale ? " stale" : ""}">${stale ? `<div class="disp-stale">Waiting for the host…</div>` : ""}${stage}<footer class="disp-queue">${queueMarkup(snapshot?.queue || [])}</footer></div>`;
}
