import { parseSongMetadata } from "./shared.js";

const POLL_MS = 350;
const MAX_POLLS = 12;

// Rows for the lyrics-level probe: the same artist/title split the add sheet shows, so the
// pill matches what queueing the row will look up.
export function levelRowsFor(results) {
  return (results || []).map((result) => {
    const parsed = parseSongMetadata(result.title, result.channel);
    return {
      video_id: result.video_id,
      artist: parsed.artist || "",
      title: parsed.title || "",
      duration_sec: Math.max(0, Math.round(Number(result.duration_sec) || 0)),
    };
  });
}

// Follows the lyrics-level answers for one search result list. Every row starts as
// "checking"; `levels` (video_id -> pill state) is updated in place and `onChange` fires
// after each round. Pending rows keep polling; a rate-limited answer swaps them to
// "unknown" (Not checked), shows the toast once, and comes back after the retry window.
export function trackLyricsLevels({ room, results, onChange, onToast }) {
  const levels = new Map((results || []).map((result) => [result.video_id, "checking"]));
  const rows = levelRowsFor(results);
  let stopped = false;
  let timer = null;
  let polls = 0;
  let limitedShown = false;

  const clearTimer = () => {
    if (timer) {
      clearTimeout(timer);
      timer = null;
    }
  };

  function stop() {
    stopped = true;
    clearTimer();
  }

  function finish() {
    let changed = false;
    for (const [videoId, level] of levels) {
      if (level === "checking") {
        levels.set(videoId, "");
        changed = true;
      }
    }
    if (changed) onChange(levels);
  }

  async function poll() {
    if (stopped) return;
    polls += 1;
    let data;
    try {
      const response = await fetch("/api/search/levels", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ room, rows }),
      });
      if (!response.ok) throw new Error("lyrics levels request failed");
      data = await response.json();
    } catch {
      if (stopped) return;
      stop();
      finish();
      return;
    }
    if (stopped) return;
    for (const [videoId, level] of Object.entries(data.levels || {})) {
      if (levels.has(videoId)) levels.set(videoId, level);
    }
    const pending = (Array.isArray(data.pending) ? data.pending : []).filter((id) =>
      levels.has(id),
    );
    if (data.rate_limited) {
      for (const videoId of pending) levels.set(videoId, "unknown");
      onChange(levels);
      if (onToast && !limitedShown) {
        limitedShown = true;
        const seconds = Math.max(1, Math.round(Number(data.retry_after) || 0));
        onToast(`Lyrics search is rate limited — retrying in ${seconds} s`, "warn");
      }
      const waitMs = Math.max(1, Number(data.retry_after) || 0) * 1000 + 250;
      clearTimer();
      timer = setTimeout(() => {
        timer = null;
        void poll();
      }, waitMs);
      return;
    }
    for (const videoId of pending) {
      if (levels.get(videoId) === "unknown") levels.set(videoId, "checking");
    }
    onChange(levels);
    if (!pending.length) return;
    if (polls > MAX_POLLS) {
      finish();
      return;
    }
    clearTimer();
    timer = setTimeout(() => {
      timer = null;
      void poll();
    }, POLL_MS);
  }

  void poll();
  return { levels, stop };
}
