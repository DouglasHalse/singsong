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

test("scrub previews the lyric view and seek holds it on the target while YouTube catches up", async () => {
  const seeks = [];
  let mediaTime = 4.2;
  globalThis.window.YT = {
    PlayerState: { PLAYING: 1, ENDED: 0 },
    Player: function FakeYoutubePlayer(id, options) {
      this.playVideo = () => {};
      this.loadVideoById = () => {};
      this.pauseVideo = () => {};
      this.stopVideo = () => {};
      this.getDuration = () => 214;
      this.seekTo = (seconds, allowSeekAhead) => seeks.push([seconds, allowSeekAhead]);
      this.getPlayerState = () => 1;
      this.getCurrentTime = () => mediaTime;
      queueMicrotask(() => options.events.onReady());
    },
  };
  try {
    const player = new HostPlayer({});
    const painted = [];
    player._paintLyrics = (idx, time) => painted.push([idx, Math.round(time * 10) / 10]);
    const item = generatedItem({
      id: "song-seek",
      tier: "vocal_synced",
      playback: "original",
      instrumental_audio: null,
      duration_sec: 214,
      lyrics: {
        source: "lrclib",
        synced: true,
        timing: "line",
        lines: [
          { start_sec: 5, end_sec: 9, text: "first line" },
          { start_sec: 60, end_sec: 64, text: "second line" },
          { start_sec: 120, end_sec: 125, text: "third line" },
        ],
      },
    });
    await player.setSong(item);
    await new Promise((resolve) => setTimeout(resolve, 0));
    assert.equal(player.mode, "youtube");
    assert.equal(player.durationSec(), 214);

    // A drag previews the line under the pointer without seeking the player.
    player.scrub(130);
    assert.deepEqual(painted.at(-1), [2, 130]);
    assert.deepEqual(seeks, []);
    player._raf();
    assert.deepEqual(painted.at(-1), [2, 130]);
    assert.equal(player._scrubTime, 130);

    // Release: one seek, and the lyric view stays on the target while the player still
    // reports the old position.
    player.seek(130);
    assert.deepEqual(seeks, [[130, true]]);
    assert.equal(player._scrubTime, null);
    assert.ok(Math.abs(player.positionSec() - 130) < 0.5);
    player._raf();
    assert.equal(player.lastLine, 2);
    assert.ok(Math.abs(player.positionSec() - 130) < 0.5);

    // Once the media time is near the target the hold clears and the clock syncs normally.
    mediaTime = 131.5;
    player._seekHoldUntil = 0;
    player._raf();
    assert.equal(player._seekHold, null);
    assert.ok(Math.abs(player.positionSec() - 131.5) < 0.35);
    assert.equal(player.lastLine, 2);
    player.stop();
  } finally {
    delete globalThis.window.YT;
  }
});

test("seek moves the local audio element and timeline times clamp to the media duration", async () => {
  const player = new HostPlayer({});
  player._paintLyrics = () => {};
  const item = generatedItem({
    id: "song-local-seek",
    duration_sec: 180,
    lyrics: {
      source: "neural-karaoke",
      synced: true,
      lines: [
        { start_sec: 10, text: "a" },
        { start_sec: 60, text: "b" },
        { start_sec: 120, text: "c" },
      ],
    },
  });
  await player.setSong(item);
  assert.equal(player.mode, "local");
  // Without a media duration the queued song's duration stands in.
  assert.equal(player.durationSec(), 180);
  const previousDuration = audio.duration;
  audio.duration = 175;
  try {
    assert.equal(player.durationSec(), 175);
    audio.currentTime = 3;
    player.scrub(90);
    assert.equal(player._scrubTime, 90);
    assert.equal(player.lastLine, 1);
    assert.equal(audio.currentTime, 3); // the media element is left alone during a drag

    player.seek(90);
    assert.equal(audio.currentTime, 90);
    assert.ok(Math.abs(player.positionSec() - 90) < 0.5);
    assert.equal(player.lastLine, 1);

    player.seek(1000);
    assert.equal(audio.currentTime, 175);
    player.seek(-4);
    assert.equal(audio.currentTime, 0);
    assert.equal(player.positionSec() >= 0, true);
  } finally {
    audio.duration = previousDuration;
  }
  player.stop();
});

test("setVolume applies the song level to the local audio element and the YouTube player", async () => {
  const volumes = [];
  globalThis.window.YT = {
    PlayerState: { PLAYING: 1, ENDED: 0 },
    Player: function FakeYoutubePlayer(id, options) {
      this.playVideo = () => {};
      this.loadVideoById = () => {};
      this.pauseVideo = () => {};
      this.stopVideo = () => {};
      this.setVolume = (value) => volumes.push(value);
      this.getPlayerState = () => 1;
      this.getCurrentTime = () => 4.2;
      queueMicrotask(() => options.events.onReady());
    },
  };
  try {
    const player = new HostPlayer({});
    player._paintLyrics = () => {};

    // The level chosen before the element exists is applied when it starts.
    player.setVolume(0.4);
    await player.setSong(generatedItem({ id: "song-volume" }));
    assert.equal(player.mode, "local");
    assert.equal(audio.volume, 0.4);
    player.setVolume(0.75);
    assert.equal(audio.volume, 0.75);

    await player.setSong(
      generatedItem({
        id: "song-volume",
        tier: "vocal_synced",
        playback: "original",
        instrumental_audio: null,
      }),
    );
    await new Promise((resolve) => setTimeout(resolve, 0));
    assert.equal(player.mode, "youtube");
    assert.deepEqual(volumes, [75]);
    player.setVolume(0.5);
    player.setVolume(0);
    assert.deepEqual(volumes, [75, 50, 0]);
    // An unchanged level (e.g. a mic fader move) does not touch the player.
    player.setVolume(0);
    assert.deepEqual(volumes, [75, 50, 0]);

    player.setVolume(2);
    assert.equal(player.volume, 1);
    assert.deepEqual(volumes, [75, 50, 0, 100]);
    player.setVolume("nope");
    assert.equal(player.volume, 1);
    player.stop();
  } finally {
    delete globalThis.window.YT;
  }
});

test("setPlaying pauses and resumes the local audio element and the YouTube player", async () => {
  const player = new HostPlayer({});
  player._paintLyrics = () => {};
  await player.setSong(generatedItem({ id: "song-set-playing" }));
  assert.equal(player.mode, "local");
  assert.equal(audio.paused, false);
  player.setPlaying(false);
  assert.equal(audio.paused, true);
  assert.equal(player.playbackState().playing, false);
  player.setPlaying(true);
  assert.equal(audio.paused, false);
  assert.equal(player.playbackState().playing, true);
  player.stop();

  let ytState = 1;
  globalThis.window.YT = {
    PlayerState: { PLAYING: 1, PAUSED: 2, ENDED: 0 },
    Player: function FakeYoutubePlayer(id, options) {
      this.playVideo = () => {
        ytState = 1;
      };
      this.loadVideoById = () => {};
      this.pauseVideo = () => {
        ytState = 2;
      };
      this.stopVideo = () => {
        ytState = 2;
      };
      this.getPlayerState = () => ytState;
      this.getCurrentTime = () => 2.0;
      queueMicrotask(() => options.events.onReady());
    },
  };
  try {
    const video = new HostPlayer({});
    video._paintLyrics = () => {};
    await video.setSong(
      generatedItem({
        id: "song-video-set",
        tier: "vocal_synced",
        playback: "original",
        instrumental_audio: null,
      }),
    );
    await new Promise((resolve) => setTimeout(resolve, 0));
    assert.equal(video.mode, "youtube");
    video.setPlaying(false);
    assert.equal(video.playbackState().playing, false);
    video.setPlaying(true);
    assert.equal(video.playbackState().playing, true);
    video.stop();
  } finally {
    delete globalThis.window.YT;
  }
});
