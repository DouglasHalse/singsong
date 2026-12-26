import test from "node:test";
import assert from "node:assert/strict";
import {
  clockOffsetFromPong,
  currentLineIndex,
  displayMarkup,
  estimateServerOffset,
  isPlaybackStale,
  lyricTimeSec,
  playbackTimeSec,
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
  assert.ok(html.includes("Checking sync"));
});
