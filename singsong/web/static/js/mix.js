// Output mix: Master scales the song and the microphone monitor, Song sets the playback level
// and each configured microphone has its own level fader. The song (YouTube iframe or the local
// audio element) and the mics (Web Audio / server-side monitor) are separate paths, so the
// master is a multiplier applied to each path rather than one shared gain node.
export const SONG_KEYS = ["master", "song"];
export const MIC_KEYS = ["mic1", "mic2"];
export const MIX_KEYS = [...SONG_KEYS, ...MIC_KEYS];
export const MIX_STORAGE_KEY = "singsong:mix";

export function clampMixLevel(value, fallback = 1) {
  const number = Number(value);
  if (!Number.isFinite(number)) return fallback;
  return Math.max(0, Math.min(1, number));
}

export function normalizeMixLevels(raw) {
  const source = raw && typeof raw === "object" ? raw : {};
  const levels = {};
  for (const key of MIX_KEYS) {
    levels[key] = source[key] === undefined ? 1 : clampMixLevel(source[key]);
  }
  return levels;
}

function defaultStorage() {
  try {
    return globalThis.localStorage || null;
  } catch {
    return null;
  }
}

export function loadMixLevels(storage = defaultStorage()) {
  if (!storage) return normalizeMixLevels(null);
  try {
    return normalizeMixLevels(JSON.parse(storage.getItem(MIX_STORAGE_KEY) || "null"));
  } catch {
    return normalizeMixLevels(null);
  }
}

export function saveMixLevels(levels, storage = defaultStorage()) {
  if (!storage) return;
  try {
    storage.setItem(MIX_STORAGE_KEY, JSON.stringify(levels));
  } catch {}
}

export class AudioMix {
  constructor({ storage, onChange = () => {} } = {}) {
    this.storage = storage === undefined ? defaultStorage() : storage;
    this.onChange = onChange;
    this.levels = loadMixLevels(this.storage);
  }

  // Gain handed to the song player.
  songGain() {
    return this.levels.master * this.levels.song;
  }

  // Monitor gain per microphone slot (master × that microphone's level), index 0 = Mic 1.
  micGains() {
    return MIC_KEYS.map((key) => this.levels.master * this.levels[key]);
  }

  set(key, value) {
    if (!MIX_KEYS.includes(key)) return;
    const number = Number(value);
    if (!Number.isFinite(number)) return;
    const next = clampMixLevel(number, this.levels[key]);
    if (next === this.levels[key]) return;
    this.levels = { ...this.levels, [key]: next };
    saveMixLevels(this.levels, this.storage);
    this.onChange({ ...this.levels });
  }
}
