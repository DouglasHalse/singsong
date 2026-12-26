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

export function lyricsMarkup(item, idx, timeSec) {
  const doc = item?.lyrics;
  if (!doc) {
    return `<div class="lyrics-none">No lyrics for this song. Sing from memory.</div>`;
  }
  if (!doc.synced) {
    return `<div class="lyrics-plain">${esc(doc.plain_text || "").replace(/\n/g, "<br>")}</div>`;
  }
  const lines = doc.lines || [];
  const current = idx >= 0 && idx < lines.length ? lines[idx] : null;
  const next = idx + 1 < lines.length ? lines[idx + 1] : null;
  const words = Array.isArray(current?.words) && current.words.length > 0 ? current.words : null;
  const currentMarkup = words
    ? `<div class="lyric-current has-words">${wordMarkup(words, timeSec)}</div>`
    : `<div class="lyric-current">${esc(current ? current.text : "♪")}</div>`;
  return `<div class="lyric-prev">${esc(idx > 0 ? lines[idx - 1].text : "")}</div>${currentMarkup}<div class="lyric-next">${esc(next ? next.text : "")}</div>`;
}
