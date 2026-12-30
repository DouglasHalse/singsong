import test from "node:test";
import assert from "node:assert/strict";
import {
  AudioMix,
  MIX_KEYS,
  MIX_STORAGE_KEY,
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

test("mix levels default to full volume and clamp into 0..1", () => {
  assert.deepEqual(MIX_KEYS, ["master", "song", "mic"]);
  assert.deepEqual(normalizeMixLevels(null), { master: 1, song: 1, mic: 1 });
  assert.deepEqual(normalizeMixLevels({ song: 0.4 }), { master: 1, song: 0.4, mic: 1 });
  assert.deepEqual(normalizeMixLevels({ master: "0.5", mic: 9, song: -3 }), {
    master: 0.5,
    song: 0,
    mic: 1,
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
  assert.deepEqual(changes, [{ master: 1, song: 0.35, mic: 1 }]);

  // Same value -> no write, no notification.
  mix.set("song", 0.35);
  assert.equal(changes.length, 1);

  mix.set("bass", 0.5);
  mix.set("mic", "not a number");
  mix.set("mic", 7); // clamps to 1, which is already the level
  assert.equal(mix.levels.mic, 1);
  assert.equal(changes.length, 1);
  mix.set("master", -0.5);
  assert.equal(mix.levels.master, 0);
  assert.equal(changes.length, 2);
  assert.equal(mix.levels.bass, undefined);
});

test("master scales both the song and the mic gain", () => {
  const mix = new AudioMix({ storage: memoryStorage() });
  assert.equal(mix.songGain(), 1);
  assert.equal(mix.micGain(), 1);
  mix.set("master", 0.5);
  mix.set("song", 0.5);
  mix.set("mic", 0.5);
  assert.equal(mix.songGain(), 0.25);
  assert.equal(mix.micGain(), 0.25);
  mix.set("master", 0);
  assert.equal(mix.songGain(), 0);
  assert.equal(mix.micGain(), 0);
});

test("saved levels are loaded back and corrupt storage falls back to full volume", () => {
  const storage = memoryStorage();
  saveMixLevels({ master: 0.8, song: 0.6, mic: 0.4 }, storage);
  assert.deepEqual(loadMixLevels(storage), { master: 0.8, song: 0.6, mic: 0.4 });

  const corrupt = memoryStorage("{not json");
  assert.deepEqual(loadMixLevels(corrupt), { master: 1, song: 1, mic: 1 });
  assert.deepEqual(new AudioMix({ storage: corrupt }).levels, { master: 1, song: 1, mic: 1 });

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
  assert.deepEqual(mix.levels, { master: 1, song: 1, mic: 1 });
  assert.doesNotThrow(() => mix.set("master", 0.5));
  assert.equal(mix.levels.master, 0.5);
  assert.deepEqual(loadMixLevels(null), { master: 1, song: 1, mic: 1 });
});
