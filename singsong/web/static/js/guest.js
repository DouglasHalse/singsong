import { esc, formatDuration, itemStatus, parseSongMetadata } from "./shared.js";

const $ = (selector) => document.querySelector(selector);
const room = new URLSearchParams(location.search).get("room") || "";

let state = null;
let lastResults = [];
let selectedResult = null;
let searchAbort = null;
let toastTimer = 0;

function toast(message) {
  const node = $("#guest-toast");
  node.textContent = message;
  node.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    node.hidden = true;
  }, 3200);
}

function renderState() {
  if (!state) return;
  const now = state.now_playing;
  const strip = $("#now-strip");
  strip.hidden = !now;
  if (now) {
    const meta = itemStatus(now);
    strip.innerHTML = `<div><div class="eyebrow">Now</div><div class="now-title">${esc(now.title)}</div><div class="small muted">${esc(now.artist)}</div></div><span class="q-badge badge ${meta.cls}">${esc(meta.short)}</span>`;
  }

  const queue = state.queue || [];
  const list = $("#queue-list");
  if (queue.length === 0) {
    list.innerHTML = `<p class="muted small">Queue is empty. Add the first song.</p>`;
    return;
  }
  list.innerHTML = queue
    .map((item) => {
      const meta = itemStatus(item);
      return `<article class="g-card ${meta.cls}">
        <div>
          <div class="g-title">${esc(item.title)}</div>
          <div class="small muted">${esc(item.artist)} · ${formatDuration(item.duration_sec)}</div>
        </div>
        <div class="g-actions">
          <span class="q-badge badge ${meta.cls}">${esc(meta.short)}</span>
          <button class="btn tiny" data-remove="${esc(item.id)}">Remove</button>
        </div>
      </article>`;
    })
    .join("");
}

function renderResults(results) {
  if (results.length === 0) {
    $("#search-results").innerHTML = `<p class="muted">No results. Try another spelling.</p>`;
    return;
  }
  $("#search-results").innerHTML = results
    .map(
      (result, index) => `<button type="button" class="result" data-result="${index}">
        <img src="${esc(result.thumbnail_url)}" alt="" loading="lazy">
        <span>
          <span class="result-title">${esc(result.title)}</span>
          <span class="result-sub">${esc(result.channel)} · ${formatDuration(result.duration_sec)}</span>
        </span>
      </button>`,
    )
    .join("");
}

async function doSearch(query) {
  if (searchAbort) searchAbort.abort();
  searchAbort = new AbortController();
  $("#search-btn").disabled = true;
  $("#search-status").textContent = "Searching…";
  try {
    const url = `/api/search?room=${encodeURIComponent(room)}&q=${encodeURIComponent(query)}`;
    const response = await fetch(url, { signal: searchAbort.signal });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "Search failed.");
    lastResults = data.results || [];
    renderResults(lastResults);
    $("#search-status").textContent = lastResults.length ? "" : "No results.";
  } catch (error) {
    if (error.name === "AbortError") return;
    lastResults = [];
    $("#search-results").innerHTML = "";
    $("#search-status").textContent = error.message || "Search failed.";
  } finally {
    $("#search-btn").disabled = false;
  }
}

function openConfirm(result) {
  selectedResult = result;
  const parsed = parseSongMetadata(result.title, result.channel);
  $("#confirm-heading").textContent = result.title;
  $("#confirm-artist").value = parsed.artist;
  $("#confirm-title").value = parsed.title;
  $("#confirm-sheet").hidden = false;
  $("#confirm-artist").focus();
}

function closeConfirm() {
  selectedResult = null;
  $("#confirm-sheet").hidden = true;
}

async function addSelected(event) {
  event.preventDefault();
  if (!selectedResult) return;
  const artist = $("#confirm-artist").value.trim();
  const title = $("#confirm-title").value.trim();
  if (!artist || !title) {
    toast("Artist and title are required.");
    return;
  }
  const result = selectedResult;
  closeConfirm();
  $("#search-status").textContent = "Adding…";
  try {
    const response = await fetch("/api/queue", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        room,
        song: {
          video_id: result.video_id,
          title,
          artist,
          duration_sec: result.duration_sec,
          thumbnail_url: result.thumbnail_url,
        },
      }),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "Could not add the song.");
    state = data;
    renderState();
    lastResults = [];
    $("#search-results").innerHTML = "";
    $("#search-input").value = "";
    $("#search-status").textContent = "";
    toast("Added — the host is preparing it.");
  } catch (error) {
    $("#search-status").textContent = "";
    toast(error.message || "Could not add the song.");
  }
}

async function removeSong(id) {
  try {
    const response = await fetch(
      `/api/queue/${encodeURIComponent(id)}?room=${encodeURIComponent(room)}`,
      { method: "DELETE" },
    );
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "Could not remove the song.");
    state = data;
    renderState();
  } catch (error) {
    toast(error.message || "Could not remove the song.");
  }
}

function boot() {
  if (!room) {
    $("#no-room").hidden = false;
    return;
  }
  $("#room-pill").textContent = `Room ${room}`;
  $("#room-title").textContent = "Pick a song";
  $("#app").hidden = false;

  $("#search-form").addEventListener("submit", (event) => {
    event.preventDefault();
    const query = $("#search-input").value.trim();
    if (query.length >= 2) doSearch(query);
  });
  $("#search-results").addEventListener("click", (event) => {
    const button = event.target.closest("[data-result]");
    if (!button) return;
    const result = lastResults[Number(button.dataset.result)];
    if (result) openConfirm(result);
  });
  $("#confirm-sheet").addEventListener("submit", addSelected);
  $("#confirm-cancel").addEventListener("click", closeConfirm);
  $("#queue-list").addEventListener("click", (event) => {
    const button = event.target.closest("[data-remove]");
    if (button) removeSong(button.dataset.remove);
  });

  const events = new EventSource(`/api/events?room=${encodeURIComponent(room)}`);
  events.addEventListener("state", (event) => {
    state = JSON.parse(event.data);
    renderState();
  });
}

boot();
