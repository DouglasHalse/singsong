import test from "node:test";
import assert from "node:assert/strict";
import {
  AudioMix,
  MIC_KEYS,
  MIX_KEYS,
  MIX_STORAGE_KEY,
  SONG_KEYS,
  clampMixLevel,
  loadMixLevels,
  normalizeMixLevels,
  saveMixLevels,
} from "../../singsong/web/static/js/mix.js";

function memoryStorage(initial = null) {
  const data = new Map();
  if (initial !== null) data.set(MIX_STORAGE_KEY, initial);
  return {
    data,
    getItem: (key) => (data.has(key) ? data.get(key) : null),
    setItem: (key, value) => data.set(key, String(value)),
  };
}

const FULL = { master: 1, song: 1, mic1: 1, mic2: 1 };

test("mix levels default to full volume and clamp into 0..1", () => {
  assert.deepEqual(SONG_KEYS, ["master", "song"]);
  assert.deepEqual(MIC_KEYS, ["mic1", "mic2"]);
  assert.deepEqual(MIX_KEYS, ["master", "song", "mic1", "mic2"]);
  assert.deepEqual(normalizeMixLevels(null), FULL);
  assert.deepEqual(normalizeMixLevels({ song: 0.4 }), { ...FULL, song: 0.4 });
  assert.deepEqual(normalizeMixLevels({ master: "0.5", mic1: 9, mic2: -3, song: 0.2 }), {
    master: 0.5,
    song: 0.2,
    mic1: 1,
    mic2: 0,
  });
  assert.equal(clampMixLevel(Number.NaN), 1);
  assert.equal(clampMixLevel(0.25), 0.25);
});

test("set clamps, persists and notifies; unknown keys and junk values are ignored", () => {
  const storage = memoryStorage();
  const changes = [];
  const mix = new AudioMix({ storage, onChange: (levels) => changes.push(levels) });

  mix.set("song", 0.35);
  assert.equal(mix.levels.song, 0.35);
  assert.equal(JSON.parse(storage.getItem(MIX_STORAGE_KEY)).song, 0.35);
  assert.deepEqual(changes, [{ ...FULL, song: 0.35 }]);

  // Same value -> no write, no notification.
  mix.set("song", 0.35);
  assert.equal(changes.length, 1);

  mix.set("bass", 0.5);
  mix.set("mic2", "not a number");
  mix.set("mic2", 7); // clamps to 1, which is already the level
  assert.equal(mix.levels.mic2, 1);
  assert.equal(changes.length, 1);
  mix.set("mic1", 0.4);
  mix.set("master", -0.5);
  assert.equal(mix.levels.master, 0);
  assert.equal(mix.levels.mic1, 0.4);
  assert.equal(changes.length, 3);
  assert.equal(mix.levels.bass, undefined);
});

test("master scales the song gain and each microphone gain", () => {
  const mix = new AudioMix({ storage: memoryStorage() });
  assert.equal(mix.songGain(), 1);
  assert.deepEqual(mix.micGains(), [1, 1]);
  mix.set("master", 0.5);
  mix.set("song", 0.5);
  mix.set("mic1", 0.5);
  mix.set("mic2", 0.8);
  assert.equal(mix.songGain(), 0.25);
  assert.deepEqual(mix.micGains(), [0.25, 0.4]);
  mix.set("master", 0);
  assert.equal(mix.songGain(), 0);
  assert.deepEqual(mix.micGains(), [0, 0]);
});

test("saved levels are loaded back and corrupt storage falls back to full volume", () => {
  const storage = memoryStorage();
  saveMixLevels({ master: 0.8, song: 0.6, mic1: 0.4, mic2: 0.9 }, storage);
  assert.deepEqual(loadMixLevels(storage), { master: 0.8, song: 0.6, mic1: 0.4, mic2: 0.9 });

  const corrupt = memoryStorage("{not json");
  assert.deepEqual(loadMixLevels(corrupt), FULL);
  assert.deepEqual(new AudioMix({ storage: corrupt }).levels, FULL);

  // Without a usable storage the mix still works, in memory.
  const thrower = {
    getItem() {
      throw new Error("denied");
    },
    setItem() {
      throw new Error("denied");
    },
  };
  const mix = new AudioMix({ storage: thrower });
  assert.deepEqual(mix.levels, FULL);
  assert.doesNotThrow(() => mix.set("master", 0.5));
  assert.equal(mix.levels.master, 0.5);
  assert.deepEqual(loadMixLevels(null), FULL);
});
