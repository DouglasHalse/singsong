import test from "node:test";
import assert from "node:assert/strict";
import {
  activeWordIndex,
  clockOffsetFromPong,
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
  stripWordTiming,
  structureKey,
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
      shift_sec: 5,
      lyrics: {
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
  assert.ok(!preparing.includes("disp-side"));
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
});
