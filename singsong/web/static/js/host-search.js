import { formatDuration, parseSongMetadata } from "./shared.js";
import {
  isYouTubeLink,
  recentSearchesMarkup,
  resultRowMarkup,
  videoNoticeNeeded,
} from "./guest-view.js";
import { hostSearchMarkup } from "./host-view.js";
import { trackLyricsLevels } from "./search-levels.js";

const SEARCH_TIMEOUT_MS = 15000;
const RECENT_SEARCH_LIMIT = 5;
const KEY_VIDEO_ACK = "singsong:video-ack";

function readStore(key) {
  try {
    return localStorage.getItem(key) || "";
  } catch {
    return "";
  }
}
function writeStore(key, value) {
  try {
    localStorage.setItem(key, value);
  } catch {
    // Private browsing can refuse storage; the dialog still works without remembering.
  }
}
function readList(key) {
  try {
    const parsed = JSON.parse(localStorage.getItem(key) || "[]");
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}
function writeList(key, list) {
  try {
    localStorage.setItem(key, JSON.stringify(list));
  } catch {
    // ignore
  }
}

// Same routing as the guest search overlay: a YouTube link resolves through /api/lookup.
export function searchRequestUrl(room, query) {
  const encodedRoom = encodeURIComponent(room);
  const text = String(query || "").trim();
  return isYouTubeLink(text)
    ? `/api/lookup?room=${encodedRoom}&url=${encodeURIComponent(text)}`
    : `/api/search?room=${encodedRoom}&q=${encodeURIComponent(text)}`;
}

export function queuePayload({ room, result, title, artist, singer }) {
  return {
    room,
    singer: String(singer || "").trim().slice(0, 20),
    device: "",
    song: {
      video_id: result.video_id,
      title,
      artist,
      duration_sec: result.duration_sec,
      thumbnail_url: result.thumbnail_url,
      kind: result.kind || "video",
    },
  };
}

export function mountHostSearch(container, { getRoom, getState, onState, showToast }) {
  container.innerHTML = hostSearchMarkup();
  const $ = (selector) => container.querySelector(selector);
  const searchBackdrop = $("#host-search-dialog");
  const addBackdrop = $("#host-add-dialog");
  const videoBackdrop = $("#host-video-dialog");
  const input = $("#host-search-input");

  let open = false;
  let lastResults = [];
  let lyricsLevels = new Map();
  let lyricsTracker = null;
  let selected = null;
  let pendingVideo = null;
  let searchAbort = null;
  let searchSeq = 0;
  let resultsKey = "";

  const keyRecent = () => `singsong:recent:${getRoom()}`;

  function setStatus(text) {
    $("#host-search-status").textContent = text;
  }

  function recentSearches() {
    return readList(keyRecent()).filter((query) => typeof query === "string" && query.trim());
  }
  function rememberRecentSearch(query) {
    const recent = [query, ...recentSearches().filter((value) => value !== query)].slice(
      0,
      RECENT_SEARCH_LIMIT,
    );
    writeList(keyRecent(), recent);
    renderRecentSearches();
  }
  function renderRecentSearches() {
    const searches = recentSearches();
    const box = $("#host-recent-searches");
    if (searches.length === 0) {
      box.hidden = true;
      $("#host-recent-chips").innerHTML = "";
      return;
    }
    box.hidden = false;
    $("#host-recent-chips").innerHTML = recentSearchesMarkup(searches);
  }

  function resultSignature() {
    const state = getState();
    return [
      ...lastResults.map((result) => result.video_id),
      state?.now_playing?.video_id || "",
      ...(state?.queue || []).map((item) => item.video_id),
    ].join("|");
  }
  function renderResults() {
    $("#host-search-results").innerHTML = lastResults
      .map((result) =>
        resultRowMarkup(result, getState(), lyricsLevels.get(result.video_id) || ""),
      )
      .join("");
    resultsKey = resultSignature();
  }

  function stopLyricsLevels() {
    if (lyricsTracker) {
      lyricsTracker.stop();
      lyricsTracker = null;
    }
  }

  // Start pills as "checking" right away, then follow the level answers for this result list.
  function startLyricsLevels(seq) {
    stopLyricsLevels();
    lyricsLevels = new Map(lastResults.map((result) => [result.video_id, "checking"]));
    if (!lastResults.length) return;
    lyricsTracker = trackLyricsLevels({
      room: getRoom(),
      results: lastResults,
      onChange: (levels) => {
        if (seq !== searchSeq || !open) return;
        lyricsLevels = levels;
        renderResults();
      },
      onToast: (message, tone) => showToast(message, null, tone),
    });
  }

  async function doSearch(rawQuery) {
    const query = String(rawQuery || "").trim();
    if (query.length < 2) return;
    if (searchAbort) searchAbort.abort();
    stopLyricsLevels();
    const controller = new AbortController();
    searchAbort = controller;
    const seq = ++searchSeq;
    let timedOut = false;
    const timer = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, SEARCH_TIMEOUT_MS);
    setStatus("Searching…");
    try {
      const response = await fetch(searchRequestUrl(getRoom(), query), {
        signal: controller.signal,
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || "Search failed.");
      if (seq !== searchSeq) return;
      lastResults = data.results || [];
      if (!isYouTubeLink(query)) rememberRecentSearch(query);
      startLyricsLevels(seq);
      renderResults();
      setStatus(lastResults.length ? "" : "No results. Try another spelling.");
    } catch (error) {
      if (seq !== searchSeq) return;
      if (error.name === "AbortError") {
        if (!timedOut) return;
        lastResults = [];
        lyricsLevels = new Map();
        $("#host-search-results").innerHTML = "";
        setStatus("Search timed out — try again.");
        return;
      }
      lastResults = [];
      lyricsLevels = new Map();
      $("#host-search-results").innerHTML = "";
      setStatus(error.message || "Search failed.");
    } finally {
      clearTimeout(timer);
      if (searchAbort === controller) searchAbort = null;
    }
  }

  function closeAdd() {
    selected = null;
    addBackdrop.hidden = true;
  }

  function closeVideoNotice() {
    pendingVideo = null;
    videoBackdrop.hidden = true;
  }

  function openSearch() {
    open = true;
    searchBackdrop.hidden = false;
    input.value = "";
    lastResults = [];
    stopLyricsLevels();
    lyricsLevels = new Map();
    resultsKey = "";
    $("#host-search-results").innerHTML = "";
    setStatus("");
    renderRecentSearches();
    input.focus();
  }

  function closeSearch() {
    open = false;
    searchSeq += 1;
    if (searchAbort) {
      searchAbort.abort();
      searchAbort = null;
    }
    stopLyricsLevels();
    lyricsLevels = new Map();
    searchBackdrop.hidden = true;
    closeAdd();
    closeVideoNotice();
    setStatus("");
    lastResults = [];
    resultsKey = "";
    $("#host-search-results").innerHTML = "";
  }

  function openAdd(result) {
    selected = result;
    const parsed = parseSongMetadata(result.title, result.channel);
    $("#host-add-heading").textContent = result.title;
    $("#host-add-sub").textContent = `${result.channel} · ${formatDuration(result.duration_sec)}`;
    $("#host-add-thumb").src = result.thumbnail_url;
    $("#host-add-artist").value = parsed.artist;
    $("#host-add-title").value = parsed.title;
    $("#host-add-singer").value = "";
    $("#host-add-fields").hidden = true;
    $("#host-add-edit").textContent = "Edit title & artist";
    const submit = $("#host-add-submit");
    submit.disabled = false;
    submit.textContent = "Add to queue";
    addBackdrop.hidden = false;
  }

  function openVideoNotice(result) {
    pendingVideo = result;
    $("#host-video-ack").checked = false;
    videoBackdrop.hidden = false;
  }

  function continueFromVideoNotice() {
    if ($("#host-video-ack").checked) writeStore(KEY_VIDEO_ACK, "1");
    const result = pendingVideo;
    pendingVideo = null;
    videoBackdrop.hidden = true;
    if (result) openAdd(result);
  }

  function toggleEditFields() {
    const fields = $("#host-add-fields");
    fields.hidden = !fields.hidden;
    $("#host-add-edit").textContent = fields.hidden ? "Edit title & artist" : "Done editing";
  }

  async function submitAdd(event) {
    event.preventDefault();
    if (!selected) return;
    const artist = $("#host-add-artist").value.trim();
    const title = $("#host-add-title").value.trim();
    if (!artist || !title) {
      showToast("Artist and title are required.");
      return;
    }
    const result = selected;
    const button = $("#host-add-submit");
    button.disabled = true;
    button.textContent = "Adding…";
    try {
      const response = await fetch("/api/queue", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(
          queuePayload({
            room: getRoom(),
            result,
            title,
            artist,
            singer: $("#host-add-singer").value,
          }),
        ),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || "Could not add the song.");
      closeSearch();
      onState(data);
      showToast(`Queued ${title}`);
    } catch (error) {
      button.disabled = false;
      button.textContent = "Add to queue";
      showToast(error.message || "Could not add the song.");
    }
  }

  $("#host-search-form").addEventListener("submit", (event) => {
    event.preventDefault();
    doSearch(input.value);
  });
  $("#host-search-close").addEventListener("click", closeSearch);
  searchBackdrop.addEventListener("click", (event) => {
    if (event.target === searchBackdrop) closeSearch();
  });
  $("#host-search-results").addEventListener("click", (event) => {
    const button = event.target.closest("[data-result]");
    if (!button) return;
    const result = lastResults.find((item) => item.video_id === button.dataset.result);
    if (!result) return;
    if (videoNoticeNeeded(result, readStore(KEY_VIDEO_ACK))) openVideoNotice(result);
    else openAdd(result);
  });
  $("#host-recent-chips").addEventListener("click", (event) => {
    const button = event.target.closest("[data-search]");
    if (!button) return;
    const query = button.dataset.search;
    input.value = query;
    doSearch(query);
  });
  $("#host-add-form").addEventListener("submit", submitAdd);
  $("#host-add-cancel").addEventListener("click", closeAdd);
  $("#host-add-edit").addEventListener("click", toggleEditFields);
  addBackdrop.addEventListener("click", (event) => {
    if (event.target === addBackdrop) closeAdd();
  });
  $("#host-video-form").addEventListener("submit", (event) => {
    event.preventDefault();
    continueFromVideoNotice();
  });
  $("#host-video-back").addEventListener("click", closeVideoNotice);
  videoBackdrop.addEventListener("click", (event) => {
    if (event.target === videoBackdrop) closeVideoNotice();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || !open) return;
    if (!videoBackdrop.hidden) closeVideoNotice();
    else if (!addBackdrop.hidden) closeAdd();
    else closeSearch();
  });

  // Guest and host state changes can move a song between the queue and now playing.
  function sync() {
    if (!open || lastResults.length === 0) return;
    if (resultSignature() === resultsKey) return;
    renderResults();
  }

  return { open: openSearch, close: closeSearch, sync };
}
