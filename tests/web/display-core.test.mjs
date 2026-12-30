import test from "node:test";
import assert from "node:assert/strict";
import {
  activeWordIndex,
  clockOffsetFromPong,
  createDisplaySurface,
  currentLineIndex,
  displayMarkup,
  estimateServerOffset,
  isPlaybackStale,
  itemStatus,
  joinRailMarkup,
  lyricFrame,
  lyricTimeSec,
  lyricsMarkup,
  playbackTimeSec,
  prepPhaseLabel,
  prepProgress,
  prepStageLabel,
  progressStructureKey,
  qualityBadgeView,
  qualityBarMarkup,
  queueHeadMarkup,
  queueMarkup,
  queueStructureKey,
  queueSummaryText,
  setupPeekLines,
  stageStructureKey,
  stripWordTiming,
  structureKey,
  timelineMarkup,
  timelineTickIndex,
  timelineTicks,
  updatePreparingView,
  updateQueueView,
} from "../../cast/receiver/display-core.js";

function snapshot(overrides = {}) {
  return {
    v: 1,
    room_code: "ABCD",
    guest_url: "http://192.168.1.50:8765/?room=ABCD",
    qr_svg: "<svg><path d='x'/></svg>",
    mode: "player",
    queue: [],
    now: {
      id: "s1",
      title: "Creep",
      artist: "Radiohead",
      phase: "ready",
      tier: "instrumental_verified",
      skip_suggested: false,
      duration_sec: 30,
      shift_sec: 5,
      playback: "instrumental",
      instrumental_video_id: "instBBBBBBB",
      lyrics: {
        source: "betterlyrics",
        synced: true,
        lines: [
          { start_sec: 0, text: "first" },
          { start_sec: 10, text: "second" },
          { start_sec: 20, text: "third" },
        ],
        plain_text: null,
      },
    },
    playback: { song_id: "s1", playing: true, position_sec: 7, at_ms: 1000 },
    ...overrides,
  };
}

test("playbackTimeSec advances only while playing", () => {
  const playing = snapshot();
  assert.equal(playbackTimeSec(playing, 3000), 9);
  const paused = snapshot({
    playback: { song_id: "s1", playing: false, position_sec: 7, at_ms: 1000 },
  });
  assert.equal(playbackTimeSec(paused, 9000), 7);
  assert.equal(playbackTimeSec(snapshot({ playback: null }), 3000), null);
});

test("playbackTimeSec freezes when the host heartbeat is stale", () => {
  const s = snapshot();
  assert.equal(isPlaybackStale(s, 6000), false);
  assert.equal(isPlaybackStale(s, 6001), true);
  assert.equal(playbackTimeSec(s, 9000), 7);
  const paused = snapshot({
    playback: { song_id: "s1", playing: false, position_sec: 7, at_ms: 1000 },
  });
  assert.equal(isPlaybackStale(paused, 90000), false);
});

test("lyric time applies shift and finds the active line", () => {
  const s = snapshot();
  assert.equal(lyricTimeSec(s, 3000), 4);
  assert.equal(currentLineIndex(s, 3000), 0);
  const line1 = snapshot({
    playback: { song_id: "s1", playing: true, position_sec: 16, at_ms: 15500 },
  });
  assert.equal(currentLineIndex(line1, 16000), 1);
  const line2 = snapshot({
    playback: { song_id: "s1", playing: true, position_sec: 26, at_ms: 15500 },
  });
  assert.equal(currentLineIndex(line2, 16000), 2);
  const before = snapshot({
    playback: { song_id: "s1", playing: false, position_sec: 2, at_ms: 15500 },
  });
  assert.equal(currentLineIndex(before, 16000), -1);
});

test("clockOffsetFromPong estimates host-minus-receiver offset", () => {
  assert.equal(clockOffsetFromPong(1000, 1100, 5000), -3950);
});

test("estimateServerOffset picks the lowest-RTT sample", () => {
  const offset = estimateServerOffset([
    { t0: 0, t1: 100, serverMs: 5000 },
    { t0: 200, t1: 210, serverMs: 5260 },
  ]);
  assert.equal(offset, 5055);
  assert.equal(estimateServerOffset([]), 0);
});

test("preparing title/artist and the player header are single peek lines", () => {
  const preparing = snapshot({
    mode: "preparing",
    now: { ...snapshot().now, phase: "separating_vocals", progress: 42, tier: null, lyrics: null },
  });
  const prepHtml = displayMarkup(preparing, -1);
  assert.ok(prepHtml.includes('<h1 class="peek-line"><span class="peek-text">Creep</span></h1>'));
  assert.ok(prepHtml.includes('<div class="disp-sub peek-line"><span class="peek-text">Radiohead</span></div>'));

  const playing = displayMarkup(snapshot(), 0, { timeSec: 0 });
  assert.ok(
    playing.includes('<span class="disp-track peek-line"><span class="peek-text">Creep · Radiohead</span></span>'),
  );
});

test("display setupPeekLines scrolls only the overflowing lines", () => {
  const make = (scrollWidth, clientWidth) => {
    const classes = new Set();
    const props = new Map();
    return {
      scrollWidth,
      clientWidth,
      classList: {
        add: (name) => classes.add(name),
        remove: (name) => classes.delete(name),
        contains: (name) => classes.has(name),
      },
      style: {
        setProperty: (name, value) => props.set(name, value),
        removeProperty: (name) => props.delete(name),
        getPropertyValue: (name) => props.get(name) || "",
      },
    };
  };
  const overflowing = make(1500, 900);
  const fitting = make(300, 900);
  setupPeekLines({ querySelectorAll: () => [overflowing, fitting] });
  assert.equal(overflowing.classList.contains("is-scrolling"), true);
  assert.equal(overflowing.style.getPropertyValue("--peek-distance"), "600px");
  assert.equal(overflowing.style.getPropertyValue("--peek-duration"), "18s");
  assert.equal(fitting.classList.contains("is-scrolling"), false);
});

test("structureKey changes on queue/mode but not playback-only changes", () => {
  const s = snapshot();
  assert.equal(
    structureKey(s),
    structureKey(
      snapshot({
        playback: { song_id: "s1", playing: true, position_sec: 99, at_ms: 1000 },
      }),
    ),
  );
  const withQueue = snapshot({
    queue: [{ id: "q1", title: "Next", artist: "X", phase: "aligning", tier: null }],
  });
  assert.notEqual(structureKey(s), structureKey(withQueue));
  assert.notEqual(structureKey(s), structureKey(snapshot({ mode: "lobby" })));
});

test("displayMarkup renders lobby, preparing, prompt, player, queue and escapes", () => {
  const lobby = snapshot({ mode: "lobby", now: null, playback: null });
  const lobbyHtml = displayMarkup(lobby, -1);
  assert.ok(lobbyHtml.includes("http://192.168.1.50:8765/?room=ABCD"));
  assert.ok(lobbyHtml.includes("<svg"));
  assert.ok(lobbyHtml.includes("Queue is empty"));

  const preparing = snapshot({
    mode: "preparing",
    now: { ...snapshot().now, phase: "aligning", tier: null, lyrics: null },
  });
  assert.ok(displayMarkup(preparing, -1).includes("Preparing song"));

  const prompt = snapshot({
    mode: "prompt",
    now: {
      id: "s1",
      title: "X",
      artist: "Y",
      phase: "ready",
      tier: "no_lyrics",
      shift_sec: 0,
      lyrics: null,
    },
  });
  assert.ok(displayMarkup(prompt, -1).includes("No lyrics found"));

  const player = snapshot({
    now: {
      ...snapshot().now,
      lyrics: {
        synced: true,
        lines: [{ text: "<b>first" }, { text: "second" }, { text: "third" }],
        plain_text: null,
      },
    },
    queue: [{ id: "q1", title: "Next <song>", artist: "A", phase: "aligning", tier: null }],
  });
  const html = displayMarkup(player, 0);
  assert.ok(html.includes("&lt;b&gt;first"));
  assert.ok(html.includes("second"));
  assert.ok(html.includes("Next &lt;song&gt;"));
  assert.ok(html.includes('<span class="disp-q-title"><span class="marquee-text">Next &lt;song&gt;</span></span>'));
  assert.ok(html.includes("Checking sync"));
});

test("player display shows the join QR rail beside the lyrics", () => {
  const html = displayMarkup(snapshot(), 0);
  assert.ok(html.includes('<div class="disp-player-body">'));
  assert.ok(html.includes('<aside class="disp-side">'));
  assert.ok(html.includes('<div class="disp-join-qr"><svg><path d=\'x\'/></svg></div>'));
  assert.ok(html.includes('<div class="disp-join-url">192.168.1.50:8765/?room=ABCD</div>'));
  assert.ok(html.includes('<div class="disp-join-room">Room ABCD</div>'));
  assert.ok(html.includes("Join the queue"));
  // The rail sits after the lyrics box inside the player body, not above it.
  assert.ok(
    html.indexOf('id="disp-lyrics"') < html.indexOf('<aside class="disp-side">'),
  );
  assert.ok(
    html.indexOf('<aside class="disp-side">') < html.indexOf("</section>"),
  );
});

test("join rail escapes the guest URL and ignores a non-SVG qr payload", () => {
  const html = joinRailMarkup({
    qr_svg: "<script>alert(1)</script>",
    guest_url: 'http://192.168.1.50:8765/?room=AB"CD',
    room_code: "AB<CD",
  });
  assert.ok(html.includes("192.168.1.50:8765/?room=AB&quot;CD"));
  assert.ok(html.includes("Room AB&lt;CD"));
  assert.ok(!html.includes("<script"));
  assert.ok(html.includes('<div class="disp-join-qr"></div>'));
  const noRoom = joinRailMarkup({
    qr_svg: "<svg></svg>",
    guest_url: "http://h:8765/?room=X",
    room_code: "",
  });
  assert.ok(!noRoom.includes("disp-join-room"));
});

test("join rail is omitted without QR or URL and never replaces the lobby QR", () => {
  assert.equal(joinRailMarkup({ qr_svg: "", guest_url: "", room_code: "ABCD" }), "");
  assert.equal(joinRailMarkup(null), "");
  const lobby = displayMarkup(snapshot({ mode: "lobby", now: null, playback: null }), -1);
  assert.ok(lobby.includes('<div class="disp-qr">'));
  assert.ok(!lobby.includes("disp-side"));
  const preparing = displayMarkup(
    snapshot({
      mode: "preparing",
      now: { ...snapshot().now, phase: "aligning", tier: null, lyrics: null },
    }),
    -1,
  );
  // Preparing and prompt keep the join rail beside the text so the QR stays scannable while
  // a song is being prepared.
  assert.ok(preparing.includes('<aside class="disp-side">'));
  assert.ok(preparing.includes('<div class="disp-join-qr"><svg'));
  assert.ok(preparing.includes('<div class="disp-join-room">Room ABCD</div>'));
  const prompt = displayMarkup(
    snapshot({
      mode: "prompt",
      now: { ...snapshot().now, phase: "ready", tier: "no_lyrics", lyrics: null },
    }),
    -1,
  );
  assert.ok(prompt.includes('<aside class="disp-side">'));
  const noQr = displayMarkup(
    snapshot({
      mode: "preparing",
      qr_svg: "",
      guest_url: "",
      now: { ...snapshot().now, phase: "aligning", tier: null, lyrics: null },
    }),
    -1,
  );
  assert.ok(!noQr.includes("disp-side"));
});

function wordSnapshot(overrides = {}) {
  const base = snapshot(overrides);
  base.now.lyrics = {
    synced: true,
    timing: "word",
    lines: [
      {
        start_sec: 0,
        text: "first words",
        words: [
          { start_sec: 0, text: "first " },
          { start_sec: 2.5, text: "words" },
        ],
      },
      {
        start_sec: 10,
        text: "second <line>",
        words: [
          { start_sec: 10, text: "second " },
          { start_sec: 11, text: "<line>" },
        ],
      },
      { start_sec: 20, text: "third line only" },
    ],
    plain_text: null,
  };
  return base;
}

test("activeWordIndex and lyricFrame track the active word", () => {
  const words = wordSnapshot().now.lyrics.lines[0].words;
  assert.equal(activeWordIndex(words, -1), -1);
  assert.equal(activeWordIndex(words, 0), 0);
  assert.equal(activeWordIndex(words, 2.49), 0);
  assert.equal(activeWordIndex(words, 2.5), 1);
  assert.equal(activeWordIndex(words, 99), 1);
  assert.equal(activeWordIndex(null, 5), -1);
  assert.equal(activeWordIndex(words, Number.NaN), -1);

  // shift_sec 5; position 7 at at_ms 1000; hostNow 3000 -> position 9 -> lyric time 4.
  const s = wordSnapshot();
  let frame = lyricFrame(s, 3000);
  assert.equal(frame.timeSec, 4);
  assert.equal(frame.lineIdx, 0);
  assert.equal(frame.wordIdx, 1);

  const later = wordSnapshot({
    playback: { song_id: "s1", playing: true, position_sec: 16, at_ms: 15500 },
  });
  frame = lyricFrame(later, 16000);
  assert.equal(frame.lineIdx, 1);
  assert.equal(frame.wordIdx, 1);

  const lineOnly = snapshot();
  frame = lyricFrame(lineOnly, 3000);
  assert.equal(frame.lineIdx, 0);
  assert.equal(frame.wordIdx, -1);
});

test("lyricsMarkup highlights active and past words and escapes tokens", () => {
  const s = wordSnapshot();
  // hostNow 0 with paused playback at position 12 - shift 5 = 7... use paused report instead.
  const paused = wordSnapshot({
    playback: { song_id: "s1", playing: false, position_sec: 17, at_ms: 1000 },
  });
  const html = lyricsMarkup(paused, 1, 12);
  assert.ok(html.includes('<div class="lyrics-track" data-active-line="1">'));
  assert.ok(html.includes('<div class="lyrics-line past" data-line="0">'));
  assert.ok(html.includes('class="lyrics-line active" data-line="1"'));
  assert.ok(html.includes('<span class="lyric-word past">second </span>'));
  assert.ok(html.includes('<span class="lyric-word active">&lt;line&gt;</span>'));
  assert.ok(html.includes('<div class="lyrics-line" data-line="2">third line only</div>'));
  assert.ok(!html.includes("lyric-word active\">second"));
  // Line-only lines are plain rows in the same track.
  assert.ok(
    lyricsMarkup(s, 2, 20).includes(
      '<div class="lyrics-line active" data-line="2">third line only</div>',
    ),
  );
});

test("displayMarkup passes timeSec through for word highlighting", () => {
  const paused = wordSnapshot({
    playback: { song_id: "s1", playing: false, position_sec: 5, at_ms: 1000 },
  });
  const html = displayMarkup(paused, 0, { timeSec: 0 });
  assert.ok(html.includes('<span class="lyric-word active">first </span>'));
  assert.ok(html.includes('<span class="lyric-word">words</span>'));
});

test("stripWordTiming removes only word tokens for Cast payloads", () => {
  const s = wordSnapshot();
  const stripped = stripWordTiming(s);
  assert.notEqual(stripped, s);
  assert.equal(stripped.now.lyrics.timing, "line");
  assert.ok(stripped.now.lyrics.lines.every((line) => !("words" in line)));
  assert.deepEqual(stripped.now.lyrics.lines[1], { start_sec: 10, text: "second <line>" });
  assert.equal(stripped.mode, "player");
  assert.equal(stripped.playback.position_sec, 7);
  // The original snapshot keeps its word timing (the /display page still uses it).
  assert.equal(s.now.lyrics.timing, "word");
  assert.equal(s.now.lyrics.lines[0].words.length, 2);
  // Snapshots without words pass through untouched.
  const lineOnly = snapshot();
  assert.equal(stripWordTiming(lineOnly), lineOnly);
  assert.equal(stripWordTiming(null), null);
});

test("itemStatus labels an unverified instrumental as playing the original", () => {
  const meta = itemStatus({ phase: "ready", tier: "instrumental_unverified" });
  assert.equal(meta.cls, "tier-unverified");
  assert.equal(meta.short, "Unverified");
  assert.match(meta.label, /^Original vocals · instrumental unverified$/);
  assert.doesNotMatch(meta.label, /^Instrumental/);
});

test("structureKey changes when word timing arrives", () => {
  const lineOnly = snapshot();
  const withWords = wordSnapshot();
  assert.equal(lineOnly.now.lyrics.timing, undefined);
  assert.notEqual(structureKey(lineOnly), structureKey(withWords));
  // Even a line-timed doc with the same lines but declared timing re-keys the structure.
  const declared = snapshot();
  declared.now.lyrics.timing = "line";
  assert.notEqual(structureKey(lineOnly), structureKey(declared));
});


test("itemStatus shows processing progress on the display while preparing", () => {
  const meta = itemStatus({ phase: "separating_vocals", progress: 37, tier: null });
  assert.equal(meta.short, "37%");
  assert.equal(meta.label, "Processing · 37%");
  assert.equal(itemStatus({ phase: "queued", progress: 0 }).short, "Waiting");
  const generated = itemStatus({ phase: "ready", tier: "instrumental_generated" });
  assert.equal(generated.cls, "tier-generated");
  assert.equal(generated.short, "Neural");
  const neuralSynced = itemStatus({ phase: "ready", tier: "neural_synced" });
  assert.equal(neuralSynced.cls, "tier-generated");
  assert.equal(neuralSynced.label, "Neural synced lyrics");
});

function preparingSnapshot(overrides = {}) {
  return {
    ...snapshot({
      mode: "preparing",
      now: {
        id: "s1",
        title: "Creep",
        artist: "Radiohead",
        phase: "separating_vocals",
        tier: null,
        shift_sec: 0,
        progress: 42,
        lyrics: null,
      },
      playback: null,
    }),
    ...overrides,
  };
}

test("preparing screen renders a determinate progress bar and the phase label", () => {
  const html = displayMarkup(preparingSnapshot(), -1);
  assert.ok(
    html.includes(
      '<div class="disp-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="42"><span class="disp-bar-fill" style="width:42%"></span></div>',
    ),
  );
  assert.ok(html.includes('<div class="disp-phase">Removing vocals… · 42%</div>'));
  assert.equal(prepProgress({ progress: 187 }), 100);
  assert.equal(prepProgress({ progress: -5 }), 0);
  assert.equal(prepProgress(null), 0);
  assert.equal(prepPhaseLabel({ phase: "queued", progress: 0 }), "Waiting · 0%");
  assert.equal(prepPhaseLabel({ phase: "aligning", progress: 45 }), "Checking sync… · 45%");
});

test("prep sub-states label the preparing screen and queue cards", () => {
  assert.equal(
    prepPhaseLabel({ phase: "separating_vocals", prep_stage: "transcribe", progress: 68 }),
    "Transcribing lyrics… · 68%",
  );
  assert.equal(
    prepPhaseLabel({ phase: "separating_vocals", prep_stage: "wait", progress: 5 }),
    "Waiting for the remote PC… · 5%",
  );
  assert.equal(prepPhaseLabel({ phase: "separating_vocals", prep_stage: "mystery", progress: 10 }), "Removing vocals… · 10%");
  assert.equal(prepStageLabel({ phase: "separating_vocals", prep_stage: "qwen" }), "Transcribing lyrics…");
  const now = { ...preparingSnapshot().now, prep_stage: "transcribe", progress: 68 };
  const withStage = preparingSnapshot({ now });
  const html = displayMarkup(withStage, -1);
  assert.ok(html.includes('<div class="disp-phase">Transcribing lyrics… · 68%</div>'));

  const queued = preparingSnapshot({
    queue: [
      { id: "q1", title: "Next", artist: "X", phase: "separating_vocals", prep_stage: "qwen", tier: null, progress: 55 },
    ],
  });
  assert.ok(queueMarkup(queued).includes('<span class="disp-q-phase">Transcribing lyrics…</span>'));
  // A sub-state change patches the phase text in place: the stage does not rebuild.
  assert.equal(stageStructureKey(withStage), stageStructureKey(preparingSnapshot()));
  assert.notEqual(progressStructureKey(withStage), progressStructureKey(preparingSnapshot()));
});

test("updateQueueView patches the queue card's prep sub-state label", () => {
  const phase = { textContent: "Removing vocals…" };
  const badge = { textContent: "55%", className: "disp-q-badge badge tier-wait" };
  const bar = { style: {} };
  const card = {
    className: "disp-q-card tier-wait",
    dataset: { id: "q1" },
    querySelector: (selector) =>
      ({
        ".disp-q-phase": phase,
        ".disp-q-badge": badge,
        ".disp-q-prog .disp-bar-mini > span": bar,
      })[selector] ?? null,
  };
  const root = { querySelectorAll: (selector) => (selector === ".disp-q-card" ? [card] : []) };
  updateQueueView(root, preparingSnapshot({
    queue: [{ id: "q1", title: "Next", artist: "X", phase: "separating_vocals", tier: null, progress: 71 }],
  }));
  assert.equal(phase.textContent, "Removing vocals…");
  updateQueueView(root, preparingSnapshot({
    queue: [
      {
        id: "q1",
        title: "Next",
        artist: "X",
        phase: "separating_vocals",
        prep_stage: "web",
        tier: null,
        progress: 80,
      },
    ],
  }));
  assert.equal(phase.textContent, "Searching lyrics online…");
  assert.equal(bar.style.width, "80%");
});

test("progress-only changes keep the stage key but move the progress key", () => {
  const before = preparingSnapshot();
  const after = preparingSnapshot({ now: { ...before.now, progress: 71 } });
  assert.equal(stageStructureKey(before), stageStructureKey(after));
  assert.notEqual(progressStructureKey(before), progressStructureKey(after));

  const queued = preparingSnapshot({
    queue: [{ id: "q1", title: "Next", artist: "X", phase: "aligning", tier: null, progress: 10 }],
  });
  const queuedLater = preparingSnapshot({
    queue: [{ id: "q1", title: "Next", artist: "X", phase: "aligning", tier: null, progress: 55 }],
  });
  assert.equal(stageStructureKey(queued), stageStructureKey(queuedLater));
  assert.notEqual(progressStructureKey(queued), progressStructureKey(queuedLater));
});

test("queue changes re-key the queue part but not the stage part", () => {
  const base = snapshot();
  const withQueue = snapshot({
    queue: [{ id: "q1", title: "Next", artist: "X", phase: "aligning", tier: null, progress: 40 }],
  });
  assert.equal(stageStructureKey(base), stageStructureKey(withQueue));
  assert.notEqual(queueStructureKey(base), queueStructureKey(withQueue));
  assert.notEqual(structureKey(base), structureKey(withQueue));
  const queueHtml = queueMarkup(withQueue);
  assert.ok(queueHtml.includes('data-id="q1"'));
  assert.ok(queueHtml.includes('<span class="disp-q-badge badge tier-wait">40%</span>'));
});

test("updatePreparingView and updateQueueView patch existing nodes in place", () => {
  const barValue = { value: "42" };
  const bar = {
    getAttribute: () => barValue.value,
    setAttribute: (_name, value) => {
      barValue.value = value;
    },
  };
  const fill = { style: {}, parentElement: bar };
  const phase = { textContent: "Removing vocals… · 42%" };
  const badge = { textContent: "40%", className: "disp-q-badge badge tier-wait" };
  const card = {
    className: "disp-q-card tier-wait",
    dataset: { id: "q1" },
    querySelector: (selector) => (selector === ".disp-q-badge" ? badge : null),
  };
  const root = {
    querySelector: (selector) => ({ ".disp-bar-fill": fill, ".disp-phase": phase })[selector] ?? null,
    querySelectorAll: (selector) => (selector === ".disp-q-card" ? [card] : []),
  };
  const base = preparingSnapshot();
  const snap = preparingSnapshot({
    now: { ...base.now, progress: 71 },
    queue: [
      { id: "q1", title: "Next", artist: "X", phase: "separating_vocals", tier: null, progress: 71 },
    ],
  });
  updatePreparingView(root, snap);
  updateQueueView(root, snap);
  assert.equal(fill.style.width, "71%");
  assert.equal(barValue.value, "71");
  assert.equal(phase.textContent, "Removing vocals… · 71%");
  assert.equal(badge.textContent, "71%");
  assert.equal(card.className, "disp-q-card tier-wait");
});

function fakeSurfaceRoot() {
  const footer = { innerHTML: "", querySelectorAll: () => [] };
  const bar = { value: "", getAttribute() { return this.value; }, setAttribute(_n, v) { this.value = v; } };
  const fill = { style: {}, parentElement: bar };
  const phase = { textContent: "" };
  const tickEls = [0, 10, 20].map((start) => {
    const classes = new Set();
    return {
      dataset: { start: String(start) },
      classes,
      classList: {
        toggle(name, force) {
          if (force) classes.add(name);
          else classes.delete(name);
        },
        contains(name) {
          return classes.has(name);
        },
      },
    };
  });
  const timelineFill = { style: {} };
  const timelineRail = {
    querySelector: (selector) => (selector === ".tl-fill" ? timelineFill : null),
    querySelectorAll: (selector) => (selector === ".tl-tick" ? tickEls : []),
  };
  const root = {
    innerHTML: "",
    classList: { removed: [], remove(name) { this.removed.push(name); } },
    querySelector: (selector) =>
      ({ ".disp-queue": footer, ".disp-bar-fill": fill, ".disp-phase": phase, ".disp-timeline": timelineRail })[selector] ?? null,
    querySelectorAll: () => [],
  };
  return { root, footer, fill, phase, timelineFill, tickEls };
}

test("display surface patches the queue and prep progress without rebuilding the stage", () => {
  const { root, footer, fill, phase } = fakeSurfaceRoot();
  const surface = createDisplaySurface(root);
  const prep = preparingSnapshot();
  surface.draw(prep, 1000);
  assert.ok(root.innerHTML.includes("Preparing song"));
  assert.ok(root.innerHTML.includes("disp-bar-fill"));
  root.innerHTML = "";

  const withQueue = preparingSnapshot({
    queue: [{ id: "q1", title: "Next", artist: "X", phase: "aligning", tier: null, progress: 12 }],
  });
  surface.draw(withQueue, 1200);
  assert.equal(root.innerHTML, "");
  assert.ok(footer.innerHTML.includes("Next"));

  surface.draw({ ...withQueue, now: { ...withQueue.now, progress: 64 } }, 1400);
  assert.equal(root.innerHTML, "");
  assert.equal(fill.style.width, "64%");
  assert.equal(phase.textContent, "Removing vocals… · 64%");

  surface.draw({ ...withQueue, now: { ...withQueue.now, phase: "aligning", progress: 45 } }, 1600);
  assert.ok(root.innerHTML.includes("Checking sync… · 45%"));
  assert.equal(root.innerHTML.includes("disp-bar-fill\" style=\"width:45%\""), true);
});

test("display surface marks a paused player without touching a running song", () => {
  const playing = snapshot({ playback: { song_id: "s1", playing: true, position_sec: 7, at_ms: 1000 } });
  const paused = snapshot({ playback: { song_id: "s1", playing: false, position_sec: 87, at_ms: 1000 } });
  assert.ok(!displayMarkup(playing, -1).includes(">Paused<"));
  assert.ok(displayMarkup(paused, -1, { paused: true }).includes('<div class="disp-stale">Paused</div>'));

  const { root } = fakeSurfaceRoot();
  const surface = createDisplaySurface(root);
  surface.draw(playing, 3000);
  assert.ok(!root.innerHTML.includes(">Paused<"));
  surface.draw(paused, 3000);
  assert.ok(root.innerHTML.includes('<div class="disp-stale">Paused</div>'));
  // A paused playback at position 0 is the gap before play starts, not a pause.
  surface.draw(snapshot({ playback: { song_id: "s1", playing: false, position_sec: 0, at_ms: 1000 } }), 3000);
  assert.ok(!root.innerHTML.includes(">Paused<"));
});

test("display equalizer animates only while the host reports the song playing", () => {
  assert.ok(displayMarkup(snapshot(), 0, { timeSec: 0 }).includes('class="disp-eq"'));
  const pausedAtStart = snapshot({
    playback: { song_id: "s1", playing: false, position_sec: 0.4, at_ms: 1000 },
  });
  assert.ok(!displayMarkup(pausedAtStart, 0, { paused: false }).includes('class="disp-eq"'));
  assert.ok(!displayMarkup(snapshot({ playback: null }), 0, { timeSec: 0 }).includes('class="disp-eq"'));

  const { root } = fakeSurfaceRoot();
  const surface = createDisplaySurface(root);
  surface.draw(snapshot({ playback: null }), 1000);
  assert.ok(!root.innerHTML.includes('class="disp-eq"'));
  surface.draw(snapshot({ playback: { song_id: "s1", playing: true, position_sec: 0.1, at_ms: 1000 } }), 1100);
  assert.ok(root.innerHTML.includes('class="disp-eq"'));
  surface.draw(snapshot({ playback: { song_id: "s1", playing: false, position_sec: 0.2, at_ms: 1000 } }), 1200);
  assert.ok(!root.innerHTML.includes('class="disp-eq"'));
});


test("queue head shows the Up next summary and the last song", () => {
  const lastSang = snapshot({ just_sang: { title: "Don't Stop Me Now", artist: "Queen", singer: "Maya" } });
  const html = queueHeadMarkup(lastSang);
  assert.ok(html.includes("Up next"));
  assert.ok(!html.includes("disp-queue-meta"));
  assert.ok(html.includes('class="disp-just-sang"'));
  assert.ok(html.includes("Just sang"));
  assert.ok(html.includes("<strong>Don&#39;t Stop Me Now</strong> · Queen"));
  assert.ok(html.includes(">M</span>Maya"));

  const withQueue = snapshot({
    queue: [
      { id: "q1", title: "A", artist: "X", singer: "Jordan", duration_sec: 201, phase: "ready", tier: "instrumental_verified", progress: 100 },
      { id: "q2", title: "B", artist: "Y", duration_sec: 244, phase: "ready", tier: "vocal_synced", progress: 100 },
    ],
  });
  assert.equal(queueSummaryText(withQueue), "2 songs · ~7 min");
  const head = queueHeadMarkup(withQueue);
  assert.ok(head.includes('class="disp-queue-meta">2 songs · ~7 min</span>'));
  assert.ok(!head.includes("disp-just-sang"));
});

test("queueMarkup shows singers and a progress row for a preparing card", () => {
  const html = queueMarkup(
    snapshot({
      queue: [
        { id: "q1", title: "Sweet Caroline", artist: "Neil Diamond", singer: "Jordan", duration_sec: 201, phase: "ready", tier: "instrumental_verified", progress: 100 },
        { id: "q2", title: "Mr. Brightside", artist: "The Killers", singer: "Alex", duration_sec: 228, phase: "separating_vocals", tier: null, progress: 64 },
      ],
    }),
  );
  assert.ok(html.includes('<span class="disp-q-singer"><span class="avatar sm">J</span>Jordan</span>'));
  assert.ok(
    html.includes(
      '<span class="disp-q-prog"><span class="disp-q-phase">Removing vocals…</span><span class="disp-bar-mini"><span style="width:64%"></span></span></span>',
    ),
  );
  assert.ok(html.includes('<span class="disp-q-badge badge tier-wait">64%</span>'));
  assert.ok(!html.includes("Verified"));
  assert.equal((html.match(/disp-q-badge/g) || []).length, 1);
  assert.equal((html.match(/disp-q-prog/g) || []).length, 1);
});

test("queueMarkup leaves ready cards without a tier badge", () => {
  const html = queueMarkup(
    snapshot({
      queue: [
        { id: "q1", title: "Take On Me", artist: "a-ha", phase: "ready", tier: "instrumental_generated", progress: 100 },
        { id: "q2", title: "Sweet Caroline", artist: "Neil Diamond", phase: "ready", tier: "plain_lyrics", progress: 100 },
        { id: "q3", title: "Wonderwall", artist: "Oasis", phase: "queued", progress: 0 },
      ],
    }),
  );
  assert.ok(html.includes('<article class="disp-q-card tier-generated" data-id="q1">'));
  assert.ok(html.includes('<article class="disp-q-card tier-plain" data-id="q2">'));
  assert.ok(!html.includes("Neural"));
  assert.ok(!html.includes("Text only"));
  assert.ok(!html.includes("disp-q-badge badge tier-generated"));
  assert.ok(html.includes('<span class="disp-q-badge badge tier-wait">Waiting</span>'));
  assert.equal((html.match(/disp-q-badge/g) || []).length, 1);
});

test("display markup puts the equalizer and singer in the meta and the head in the footer", () => {
  const playing = snapshot({
    now: { ...snapshot().now, singer: "Alex" },
    just_sang: { title: "Don't Stop Me Now", artist: "Queen", singer: "Maya" },
    queue: [
      { id: "q1", title: "Next", artist: "X", singer: "Jordan", duration_sec: 200, phase: "ready", tier: "instrumental_verified", progress: 100 },
    ],
  });
  const html = displayMarkup(playing, 0, { timeSec: 0 });
  assert.ok(html.includes('<span class="disp-eq" aria-hidden="true"><i></i><i></i><i></i></span>'));
  assert.ok(html.includes('<span class="disp-singer"><span class="avatar sm">A</span>Alex</span>'));
  assert.ok(html.includes('<div class="disp-meta-main">'));
  assert.ok(html.includes('class="disp-quality"'));
  assert.ok(!html.includes('class="badge tier-verified"'));
  assert.ok(html.includes('<footer class="disp-footer"><div class="disp-queue-head">'));
  assert.ok(html.includes('<div class="disp-queue"><article class="disp-q-card tier-verified"'));
  assert.ok(html.includes('class="disp-queue-meta">1 song · ~3 min</span>'));
  assert.ok(html.includes("Just sang"));

  assert.ok(!displayMarkup(playing, 0, { paused: true }).includes('class="disp-eq"'));
  assert.ok(!displayMarkup(snapshot(), 0, { timeSec: 0 }).includes("disp-singer"));
});

test("stageStructureKey changes with the playing singer", () => {
  const base = snapshot();
  const withSinger = snapshot({ now: { ...base.now, singer: "Alex" } });
  assert.notEqual(stageStructureKey(base), stageStructureKey(withSinger));
});

test("updateQueueView also moves the mini progress bar", () => {
  const badge = { textContent: "40%", className: "disp-q-badge badge tier-wait" };
  const mini = { style: { width: "40%" } };
  const card = {
    className: "disp-q-card tier-wait",
    dataset: { id: "q1" },
    querySelector: (selector) => {
      if (selector === ".disp-q-badge") return badge;
      if (selector === ".disp-q-prog .disp-bar-mini > span") return mini;
      return null;
    },
  };
  const root = { querySelectorAll: (selector) => (selector === ".disp-q-card" ? [card] : []) };
  updateQueueView(
    root,
    snapshot({ queue: [{ id: "q1", title: "Next", artist: "X", phase: "separating_vocals", tier: null, progress: 71 }] }),
  );
  assert.equal(mini.style.width, "71%");
  assert.equal(badge.textContent, "71%");
});

test("display surface re-renders the queue head when the queue changes", () => {
  const footer = { innerHTML: "", querySelectorAll: () => [] };
  const head = { outerHTML: "" };
  const root = {
    innerHTML: "",
    classList: { remove() {} },
    querySelector: (selector) => ({ ".disp-queue": footer, ".disp-queue-head": head })[selector] ?? null,
    querySelectorAll: () => [],
  };
  const surface = createDisplaySurface(root);
  surface.draw(preparingSnapshot(), 1000);
  root.innerHTML = "";
  surface.draw(
    preparingSnapshot({
      queue: [
        { id: "q1", title: "Next", artist: "X", singer: "Jordan", duration_sec: 220, phase: "aligning", tier: null, progress: 12 },
      ],
    }),
    1200,
  );
  assert.equal(root.innerHTML, "");
  assert.ok(footer.innerHTML.includes("Next"));
  assert.ok(footer.innerHTML.includes('<span class="avatar sm">J</span>Jordan'));
  assert.ok(head.outerHTML.includes("1 song · ~4 min"));
  assert.ok(head.outerHTML.includes("Up next"));
});

test("timelineTicks times lyric lines on the media clock inside the song duration", () => {
  assert.deepEqual(timelineTicks(snapshot()), [
    { start: 5, text: "first" },
    { start: 15, text: "second" },
    { start: 25, text: "third" },
  ]);
  const base = snapshot();
  const filtered = snapshot({
    now: {
      ...base.now,
      duration_sec: 24,
      lyrics: {
        synced: true,
        lines: [
          { start_sec: 0, text: "  first   line " },
          { start_sec: 4, text: "   " },
          { start_sec: -20, text: "before zero" },
          { start_sec: 20, text: "past the end" },
          { start_sec: 18.5, text: "kept" },
        ],
        plain_text: null,
      },
    },
  });
  assert.deepEqual(timelineTicks(filtered), [
    { start: 5, text: "first line" },
    { start: 23.5, text: "kept" },
  ]);
  assert.deepEqual(
    timelineTicks(snapshot({ now: { ...base.now, lyrics: { synced: false, plain_text: "a\nb" } } })),
    [],
  );
  assert.deepEqual(timelineTicks(snapshot({ now: { ...base.now, duration_sec: 0 } })), []);
  assert.deepEqual(timelineTicks(null), []);
});

test("timelineTickIndex finds the line at or before a time", () => {
  const ticks = [{ start: 5 }, { start: 15 }, { start: 25 }];
  assert.equal(timelineTickIndex(ticks, 0), -1);
  assert.equal(timelineTickIndex(ticks, 5), 0);
  assert.equal(timelineTickIndex(ticks, 14.9), 0);
  assert.equal(timelineTickIndex(ticks, 15), 1);
  assert.equal(timelineTickIndex(ticks, 500), 2);
  assert.equal(timelineTickIndex([], 5), -1);
});

test("timelineMarkup lays ticks and the playhead against the duration", () => {
  const html = timelineMarkup(snapshot(), 17);
  assert.ok(html.includes('class="tl disp-timeline" data-duration="30"'));
  assert.ok(html.includes('<div class="tl-base"></div>'));
  assert.ok(html.includes('<div class="tl-fill" style="width:56.67%"></div>'));
  // Ticks sit on the media clock (shift 5 s): 5 s = 16.67 %, 15 s = 50 %, 25 s = 83.33 %.
  assert.ok(html.includes('class="tl-tick on" data-start="5" style="left:16.67%"'));
  assert.ok(html.includes('class="tl-tick on cur" data-start="15" style="left:50.00%"'));
  assert.ok(html.includes('class="tl-tick" data-start="25" style="left:83.33%"'));

  const before = timelineMarkup(snapshot(), 2);
  assert.ok(before.includes('<div class="tl-fill" style="width:6.67%"></div>'));
  assert.ok(before.includes('class="tl-tick" data-start="5"'));
  assert.ok(!before.includes("tl-tick on"));
  assert.ok(!before.includes("cur"));

  const plain = snapshot({
    now: { ...snapshot().now, lyrics: { synced: false, plain_text: "just words" } },
  });
  const plainHtml = timelineMarkup(plain, 6);
  assert.ok(plainHtml.includes('class="tl disp-timeline"'));
  assert.ok(!plainHtml.includes('<i class="tl-tick'));
  assert.equal(
    timelineMarkup(snapshot({ now: { ...snapshot().now, duration_sec: undefined } }), 0),
    "",
  );
  assert.equal(timelineMarkup(null, 0), "");
});

test("player display renders the passive timeline under the lyrics; other screens do not", () => {
  // timeSec 12 is lyric time; the playhead is on the media clock (12 + shift 5 = 17 s of 30).
  const html = displayMarkup(snapshot(), 0, { timeSec: 12 });
  assert.ok(html.includes('class="tl disp-timeline" data-duration="30"'));
  assert.ok(html.includes('<div class="tl-fill" style="width:56.67%"></div>'));
  assert.ok(html.includes('<div class="disp-lyrics-col">'));
  const lyricsAt = html.indexOf('id="disp-lyrics"');
  const railAt = html.indexOf('class="tl disp-timeline"');
  const sideAt = html.indexOf('<aside class="disp-side">');
  assert.ok(lyricsAt >= 0 && railAt > lyricsAt && sideAt > railAt);

  const lobby = displayMarkup(snapshot({ mode: "lobby", now: null, playback: null }), -1);
  assert.ok(!lobby.includes("disp-timeline"));
  const preparing = displayMarkup(
    snapshot({
      mode: "preparing",
      now: { ...snapshot().now, phase: "aligning", tier: null, lyrics: null },
    }),
    -1,
  );
  assert.ok(!preparing.includes("disp-timeline"));
});

test("display surface moves the passive timeline and its lit ticks with the playback clock", () => {
  const { root, timelineFill, tickEls } = fakeSurfaceRoot();
  const surface = createDisplaySurface(root);
  const at = (position, hostNowMs) =>
    snapshot({
      playback: { song_id: "s1", playing: true, position_sec: position, at_ms: hostNowMs },
    });
  surface.draw(at(7, 1000), 1000); // ticks at 5 / 15 / 25 s of 30
  assert.ok(root.innerHTML.includes('class="tl disp-timeline"'));
  assert.equal(timelineFill.style.width, "23.33%");
  assert.deepEqual(tickEls.map((el) => el.classes.has("cur")), [true, false, false]);
  assert.deepEqual(tickEls.map((el) => el.classes.has("on")), [true, false, false]);

  surface.draw(at(17.5, 2000), 3000); // 17.5 + 1 s of extrapolation → 18.5 s
  assert.equal(timelineFill.style.width, "61.67%");
  assert.deepEqual(tickEls.map((el) => el.classes.has("cur")), [false, true, false]);
  assert.deepEqual(tickEls.map((el) => el.classes.has("on")), [true, true, false]);

  surface.draw(at(27, 4000), 4000);
  assert.equal(timelineFill.style.width, "90.00%");
  assert.deepEqual(tickEls.map((el) => el.classes.has("cur")), [false, false, true]);
  assert.deepEqual(tickEls.map((el) => el.classes.has("on")), [true, true, true]);
});

test("qualityBarMarkup renders a labelled horizontal bar with the three quality values", () => {
  const html = qualityBarMarkup(snapshot().now);
  assert.ok(html.includes('class="disp-quality"'));
  assert.ok(html.includes('aria-label="Song quality"'));
  for (const label of ["Backing", "Lyrics", "Sync"]) assert.ok(html.includes(`>${label}</span>`));
  assert.ok(html.includes('class="qdot bg-verified"'));
  assert.ok(html.includes("Instrumental +5.0s"));
  assert.ok(html.includes('class="qdot lg-found"'));
  assert.ok(html.includes("Found"));
  assert.ok(html.includes('class="qdot sg-synced"'));
  assert.ok(html.includes("Synced · line"));
  assert.equal((html.match(/class="cell"/g) || []).length, 3);

  const generated = qualityBadgeView({
    phase: "ready",
    tier: "instrumental_generated",
    playback: "generated",
    instrumental_audio: "/media/backing/x.mp3",
    lyrics: { source: "neural-karaoke", synced: true, timing: "line" },
  });
  assert.equal(generated.backing.value, "Generated");
  assert.equal(generated.lyrics.value, "Generated");
  assert.equal(generated.sync.value, "Synced · line");
  assert.equal(generated.lyrics.sentence, "Transcribed from this song's audio.");

  const generatedHtml = qualityBarMarkup({
    phase: "ready",
    tier: "instrumental_generated",
    playback: "generated",
    instrumental_audio: "/media/backing/x.mp3",
    lyrics: { source: "neural-karaoke", synced: true, timing: "line" },
  });
  assert.ok(generatedHtml.includes('class="qdot bg-generated"'));
  assert.ok(generatedHtml.includes('class="qdot lg-generated"'));
  assert.ok(generatedHtml.includes(">Generated</span>"));

  const web = qualityBadgeView({
    phase: "ready",
    tier: "instrumental_generated",
    playback: "generated",
    instrumental_audio: "/media/backing/x.mp3",
    lyrics: { source: "web-lyrics", synced: true, timing: "line" },
  });
  assert.equal(web.lyrics.value, "Web");
  assert.equal(web.lyrics.title, "Web");
  assert.equal(web.lyrics.sentence, "Lyrics found on the web and matched to this song's audio.");
  assert.equal(web.sync.value, "Synced · inferred");
  assert.equal(web.sync.sentence, "Line timings inferred from this song's audio.");

  const webHtml = qualityBarMarkup({
    phase: "ready",
    tier: "instrumental_generated",
    playback: "generated",
    instrumental_audio: "/media/backing/x.mp3",
    lyrics: { source: "web-lyrics", synced: true, timing: "line" },
  });
  assert.ok(webHtml.includes(">Web</span>"));
  assert.ok(webHtml.includes(">Synced · inferred</span>"));
  assert.equal(qualityBarMarkup({ phase: "separating_vocals", tier: null }), "");
  assert.equal(qualityBarMarkup(null), "");
});
