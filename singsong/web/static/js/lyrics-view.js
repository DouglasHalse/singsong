import { esc } from "./shared.js";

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

export function wordMarkup(words, timeSec) {
  const active = activeWordIndex(words, timeSec);
  return words
    .map((word, index) => {
      const state = index === active ? " active" : index < active ? " past" : "";
      return `<span class="lyric-word${state}">${esc(word.text ?? "")}</span>`;
    })
    .join("");
}

export function playerVideoId(item) {
  if (item?.playback === "instrumental" && item.instrumental_video_id) {
    return item.instrumental_video_id;
  }
  return item.video_id;
}

export function lyricsStructureKey(item) {
  const doc = item?.lyrics;
  const id = item?.id || "";
  if (!doc) return `${id}:none`;
  if (!doc.synced) return `${id}:plain:${(doc.plain_text || "").length}`;
  const lines = Array.isArray(doc.lines) ? doc.lines : [];
  const words = lines.reduce(
    (total, line) => total + (Array.isArray(line?.words) ? line.words.length : 0),
    0,
  );
  const textLength = lines.reduce((total, line) => total + String(line?.text ?? "").length, 0);
  return `${id}:synced:${doc.timing || ""}:${lines.length}:${words}:${textLength}`;
}

function lineMarkup(line, index, activeIdx, timeSec) {
  const classes = ["lyrics-line"];
  if (activeIdx >= 0 && index === activeIdx) classes.push("active");
  else if (activeIdx >= 0 && index < activeIdx) classes.push("past");
  const words = Array.isArray(line?.words) && line.words.length > 0 ? line.words : null;
  const content = words
    ? wordMarkup(words, index === activeIdx ? timeSec : Number.NaN)
    : esc(line?.text ?? "");
  return `<div class="${classes.join(" ")}" data-line="${index}">${content}</div>`;
}

export function lyricsMarkup(item, lineIdx = -1, timeSec) {
  const doc = item?.lyrics;
  if (!doc) {
    return `<div class="lyrics-none">No lyrics for this song. Sing from memory.</div>`;
  }
  if (!doc.synced) {
    return `<div class="lyrics-plain">${esc(doc.plain_text || "").replace(/\n/g, "<br>")}</div>`;
  }
  const lines = Array.isArray(doc.lines) ? doc.lines : [];
  const activeIdx = lineIdx >= 0 && lineIdx < lines.length ? lineIdx : -1;
  const rows =
    lines.length > 0
      ? lines.map((line, index) => lineMarkup(line, index, activeIdx, timeSec)).join("")
      : `<div class="lyrics-line">♪</div>`;
  return `<div class="lyrics-track" data-active-line="${activeIdx}"><div class="lyrics-spacer lyrics-spacer-top"></div>${rows}<div class="lyrics-spacer lyrics-spacer-bottom"></div></div>`;
}

function applyWordStates(lineEl, words, timeSec) {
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
  const topSpacer = track.querySelector(".lyrics-spacer-top");
  const bottomSpacer = track.querySelector(".lyrics-spacer-bottom");
  if (topSpacer) topSpacer.style.height = `${focus}px`;
  if (bottomSpacer) bottomSpacer.style.height = `${Math.max(0, viewportHeight - focus)}px`;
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
  item,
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
  const doc = item?.lyrics;
  if (activeChanged) {
    if (prevActive >= 0 && prevActive < lines.length) {
      lines[prevActive]
        .querySelectorAll(".lyric-word")
        .forEach((span) => span.classList.remove("active", "past"));
      delete lines[prevActive].dataset.activeWord;
    }
    if (activeIdx >= 0) {
      applyWordStates(lines[activeIdx], doc?.lines?.[activeIdx]?.words, timeSec);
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
      applyWordStates(lines[activeIdx], words, timeSec);
    }
  }
}
