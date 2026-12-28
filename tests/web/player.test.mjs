import test from "node:test";
import assert from "node:assert/strict";

// Minimal DOM for player.js: only the local <audio> element and a lyrics box placeholder.
function makeAudio() {
  const el = {
    src: null,
    paused: true,
    ended: false,
    currentTime: 0,
    _listeners: {},
    addEventListener(type, fn) {
      (this._listeners[type] ||= []).push(fn);
    },
    emit(type) {
      for (const fn of this._listeners[type] || []) fn();
    },
    play() {
      this.paused = false;
      return Promise.resolve();
    },
    pause() {
      this.paused = true;
    },
    load() {},
    getAttribute(name) {
      return name === "src" ? this.src : null;
    },
    removeAttribute(name) {
      if (name === "src") {
        this.src = null;
        this.currentTime = 0;
      }
    },
  };
  return el;
}

const audio = makeAudio();
globalThis.window = {};
globalThis.document = {
  getElementById(id) {
    return id === "local-audio" ? audio : null;
  },
};
globalThis.requestAnimationFrame = () => 0;

const { HostPlayer } = await import("../../singsong/web/static/js/player.js");

function generatedItem(overrides = {}) {
  return {
    id: "song-1",
    video_id: "vidAAAAAAAA",
    phase: "ready",
    tier: "instrumental_generated",
    playback: "generated",
    instrumental_audio: "/media/backing/vidAAAAAAAA.mp3",
    instrumental_video_id: null,
    shift_sec: 0,
    lyrics: {
      source: "neural-karaoke",
      synced: true,
      lines: [
        { start_sec: 1.0, end_sec: 2.5, text: "first line" },
        { start_sec: 3.0, end_sec: 4.5, text: "second line" },
      ],
    },
    ...overrides,
  };
}

test("generated backing plays through the local audio element and drives the lyric clock", async () => {
  const events = { ended: 0, instrumentalError: 0, fatal: 0 };
  const player = new HostPlayer({
    onEnded: () => events.ended++,
    onInstrumentalError: () => events.instrumentalError++,
    onFatalError: () => events.fatal++,
  });
  const painted = [];
  player._paintLyrics = (idx) => painted.push(idx);

  await player.setSong(generatedItem());
  assert.equal(player.mode, "local");
  assert.equal(audio.src, "/media/backing/vidAAAAAAAA.mp3");
  assert.equal(audio.paused, false);
  assert.deepEqual(player.playbackState(), { playing: true, positionSec: 0 });

  audio.currentTime = 2.0;
  assert.deepEqual(player.playbackState(), { playing: true, positionSec: 2.0 });
  player._raf();
  assert.equal(player.lastLine, 0);

  audio.currentTime = 3.2;
  player._raf();
  assert.equal(player.lastLine, 1);

  player.togglePause();
  assert.equal(audio.paused, true);
  assert.equal(player.playbackState().playing, false);
  player.togglePause();
  assert.equal(audio.paused, false);

  audio.emit("ended");
  assert.equal(events.ended, 1);

  // A local audio error falls back to the original video, once per source.
  audio.emit("error");
  audio.emit("error");
  assert.equal(events.instrumentalError, 1);

  player.stop();
  assert.equal(player.mode, "youtube");
  assert.equal(audio.paused, true);
  assert.equal(audio.src, null);
});

test("switching from a generated backing to the original video stops the audio element", async () => {
  const played = [];
  globalThis.window.YT = {
    PlayerState: { PLAYING: 1, ENDED: 0 },
    Player: function FakeYoutubePlayer(id, options) {
      this.options = options;
      this.playVideo = () => played.push("play");
      this.loadVideoById = () => played.push("load");
      this.pauseVideo = () => played.push("pause");
      this.stopVideo = () => played.push("stop");
      this.getPlayerState = () => 1;
      this.getCurrentTime = () => 4.2;
      queueMicrotask(() => options.events.onReady());
    },
  };
  const events = { ended: 0, instrumentalError: 0, fatal: 0 };
  const player = new HostPlayer({
    onEnded: () => events.ended++,
    onInstrumentalError: () => events.instrumentalError++,
    onFatalError: () => events.fatal++,
  });
  player._paintLyrics = () => {};

  await player.setSong(generatedItem({ id: "song-1" }));
  assert.equal(player.mode, "local");
  audio.paused = false;
  audio.currentTime = 5;

  await player.setSong(
    generatedItem({
      id: "song-1",
      tier: "vocal_synced",
      playback: "original",
      instrumental_audio: null,
    }),
  );
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.equal(player.mode, "youtube");
  assert.equal(audio.paused, true);
  assert.equal(audio.src, null);
  assert.equal(player.ready, true);
  assert.deepEqual(player.playbackState(), { playing: true, positionSec: 4.2 });

  // YouTube errors still route to the right callbacks.
  player.errorKey = null;
  player._handleError();
  assert.equal(events.fatal, 1);
  player.stop();
  delete globalThis.window.YT;
});

test("lyrics repaint into a rebuilt stage box when the same song keeps playing", async () => {
  const originalGet = globalThis.document.getElementById;
  let box = { innerHTML: "", querySelector: () => null };
  globalThis.document.getElementById = (id) => {
    if (id === "lyrics") return box;
    return originalGet(id);
  };
  try {
    const player = new HostPlayer({});
    const item = generatedItem({ id: "song-repaint" });
    audio.paused = true;
    audio.currentTime = 0;
    await player.setSong(item);
    assert.match(box.innerHTML, /first line/);

    // A stage rebuild swaps in an empty #lyrics while the song keeps playing.
    box = { innerHTML: "", querySelector: () => null };
    await player.setSong(item);
    assert.match(box.innerHTML, /first line/);
    assert.match(box.innerHTML, /second line/);
    assert.equal(audio.src, "/media/backing/vidAAAAAAAA.mp3");
  } finally {
    globalThis.document.getElementById = originalGet;
  }
});

test("restart seeks the local audio and the YouTube player back to the start", async () => {
  const seeks = [];
  globalThis.window.YT = {
    PlayerState: { PLAYING: 1, ENDED: 0 },
    Player: function FakeYoutubePlayer(id, options) {
      this.playVideo = () => {};
      this.loadVideoById = () => {};
      this.pauseVideo = () => {};
      this.stopVideo = () => {};
      this.seekTo = (seconds, allowSeekAhead) => seeks.push([seconds, allowSeekAhead]);
      this.getPlayerState = () => 1;
      this.getCurrentTime = () => 4.2;
      queueMicrotask(() => options.events.onReady());
    },
  };
  try {
    const local = new HostPlayer({});
    local._paintLyrics = () => {};
    await local.setSong(generatedItem({ id: "song-restart" }));
    audio.currentTime = 9.5;
    local.restart();
    assert.equal(audio.currentTime, 0);
    assert.equal(local.clock.time(), 0);
    local.stop();

    const video = new HostPlayer({});
    video._paintLyrics = () => {};
    await video.setSong(
      generatedItem({
        id: "song-video",
        tier: "vocal_synced",
        playback: "original",
        instrumental_audio: null,
      }),
    );
    await new Promise((resolve) => setTimeout(resolve, 0));
    assert.equal(video.mode, "youtube");
    video.restart();
    assert.deepEqual(seeks, [[0, true]]);
    video.stop();
  } finally {
    delete globalThis.window.YT;
  }
});
