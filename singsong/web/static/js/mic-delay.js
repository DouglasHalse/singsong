// Round-trip delay between the speakers and each microphone: play short tone bursts out of
// the default output and find when each mic hears them, all on the AudioContext clock.
// The caller silences microphone monitoring while this runs so the tone does not loop back.

export const DELAY_TONE = Object.freeze({
  frequency: 1000,
  durationMs: 60,
  rampMs: 4,
  amplitude: 0.3,
  beeps: 3,
  leadMs: 250,
  spacingMs: 700,
  captureBeforeMs: 60,
  captureAfterMs: 550,
  waitMarginMs: 120,
  windowMs: 10,
  maxDurationMs: 200,
  minLevel: 0.003,
  ringSeconds: 1.5,
});

const WORKLET_NAME = "mic-delay-capture";
const WORKLET_URL = new URL("./mic-delay-worklet.js", import.meta.url).href;
const loadedWorklets = new WeakMap();

function loadWorklet(ctx) {
  let pending = loadedWorklets.get(ctx);
  if (!pending) {
    pending = ctx.audioWorklet.addModule(WORKLET_URL).catch((error) => {
      loadedWorklets.delete(ctx);
      throw error;
    });
    loadedWorklets.set(ctx, pending);
  }
  return pending;
}

export function median(values) {
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

// Offset in ms from samples[0] to the leading edge of a tone burst: a sliding window's
// magnitude at the tone frequency is compared against half its peak, and the crossing is
// moved back by half a window. Returns null when no burst stands out above minLevel or the
// magnitude never drops back (steady tone, not a burst).
export function detectBurstOffsetMs(samples, {
  sampleRate,
  toneHz = DELAY_TONE.frequency,
  windowMs = DELAY_TONE.windowMs,
  maxDurationMs = DELAY_TONE.maxDurationMs,
  minLevel = DELAY_TONE.minLevel,
} = {}) {
  const size = Math.max(1, Math.round((windowMs / 1000) * sampleRate));
  if (!samples || samples.length < size) return null;
  const cos = new Float64Array(size);
  const sin = new Float64Array(size);
  const step = (2 * Math.PI * toneHz) / sampleRate;
  for (let i = 0; i < size; i += 1) {
    cos[i] = Math.cos(step * i);
    sin[i] = Math.sin(step * i);
  }
  const last = samples.length - size;
  const magnitudes = new Float32Array(last + 1);
  let peak = 0;
  for (let k = 0; k <= last; k += 1) {
    let re = 0;
    let im = 0;
    for (let i = 0; i < size; i += 1) {
      const x = samples[k + i];
      re += x * cos[i];
      im += x * sin[i];
    }
    const magnitude = Math.sqrt(re * re + im * im);
    magnitudes[k] = magnitude;
    if (magnitude > peak) peak = magnitude;
  }
  if (peak <= 0 || (2 * peak) / size < minLevel) return null;
  const threshold = peak * 0.5;
  let start = 0;
  while (start <= last && magnitudes[start] < threshold) start += 1;
  if (start > last) return null;
  let end = start;
  const limit = Math.min(last, start + Math.round((maxDurationMs / 1000) * sampleRate));
  while (end <= limit && magnitudes[end] >= threshold) end += 1;
  if (end > limit) return null;
  return ((start + size / 2) * 1000) / sampleRate;
}

function waitForContextTime(ctx, target) {
  return new Promise((resolve) => {
    const tick = () => {
      const remaining = target - ctx.currentTime;
      if (remaining <= 0) {
        resolve();
        return;
      }
      setTimeout(tick, Math.max(10, Math.min(50, remaining * 1000)));
    };
    tick();
  });
}

let grabId = 0;

class Capture {
  constructor(ctx, source, ringSeconds, NodeClass) {
    this.source = source;
    this.node = new NodeClass(ctx, WORKLET_NAME, {
      numberOfInputs: 1,
      numberOfOutputs: 1,
      channelCount: 1,
      channelCountMode: "explicit",
      channelInterpretation: "speakers",
      processorOptions: { ringSeconds },
    });
    this.sink = ctx.createGain();
    this.sink.gain.value = 0;
    this.pending = new Map();
    this.node.port.onmessage = (event) => {
      const data = event.data || {};
      const resolve = this.pending.get(data.id);
      if (!resolve) return;
      this.pending.delete(data.id);
      resolve({ ok: Boolean(data.ok), samples: new Float32Array(data.samples || []) });
    };
    source.connect(this.node);
    this.node.connect(this.sink);
    this.sink.connect(ctx.destination);
  }

  grab(from, to) {
    const id = (grabId += 1);
    return new Promise((resolve) => {
      this.pending.set(id, resolve);
      this.node.port.postMessage({ type: "grab", id, from, to });
    });
  }

  dispose() {
    try {
      this.source.disconnect(this.node);
    } catch {}
    try {
      this.node.disconnect();
      this.sink.disconnect();
    } catch {}
  }
}

export async function measureMicDelays(ctx, sources, options = {}) {
  const tone = { ...DELAY_TONE, ...(options.tone || {}) };
  const NodeClass = options.AudioWorkletNode || globalThis.AudioWorkletNode;
  if (!NodeClass || !ctx.audioWorklet || typeof ctx.audioWorklet.addModule !== "function") {
    throw new Error("Audio worklets are not supported.");
  }
  const wait = options.wait || waitForContextTime;
  await loadWorklet(ctx);
  const sampleRate = ctx.sampleRate;
  const captures = sources.map((source) => new Capture(ctx, source, tone.ringSeconds, NodeClass));
  const osc = ctx.createOscillator();
  osc.type = "sine";
  osc.frequency.value = tone.frequency;
  const envelope = ctx.createGain();
  envelope.gain.value = 0;
  osc.connect(envelope);
  envelope.connect(ctx.destination);
  const ramp = Math.min(tone.rampMs / 1000, tone.durationMs / 4000);
  const duration = tone.durationMs / 1000;
  const base = ctx.currentTime + tone.leadMs / 1000;
  const starts = [];
  for (let k = 0; k < tone.beeps; k += 1) {
    const t0 = base + (k * tone.spacingMs) / 1000;
    starts.push(t0);
    envelope.gain.setValueAtTime(0, t0);
    envelope.gain.linearRampToValueAtTime(tone.amplitude, t0 + ramp);
    envelope.gain.setValueAtTime(tone.amplitude, t0 + duration - ramp);
    envelope.gain.linearRampToValueAtTime(0, t0 + duration);
  }
  osc.start(base);
  osc.stop(starts[starts.length - 1] + duration + 0.05);
  const delays = captures.map(() => []);
  try {
    for (const t0 of starts) {
      await wait(ctx, t0 + tone.captureAfterMs / 1000 + tone.waitMarginMs / 1000);
      const from = Math.floor((t0 - tone.captureBeforeMs / 1000) * sampleRate);
      const to = Math.ceil((t0 + tone.captureAfterMs / 1000) * sampleRate);
      for (let index = 0; index < captures.length; index += 1) {
        const slice = await grabSlice(captures[index], from, to, ctx, wait);
        if (!slice.ok) continue;
        const offsetMs = detectBurstOffsetMs(slice.samples, {
          sampleRate,
          toneHz: tone.frequency,
          windowMs: tone.windowMs,
          maxDurationMs: tone.maxDurationMs,
          minLevel: tone.minLevel,
        });
        if (offsetMs == null) continue;
        // The 50 % magnitude crossing sits on the middle of the ramp-up; report from its start.
        const delay =
          (from / sampleRate) * 1000 + offsetMs - t0 * 1000 - tone.rampMs / 2;
        if (delay >= -5 && delay <= tone.captureAfterMs + 20) delays[index].push(delay);
      }
    }
  } finally {
    for (const capture of captures) capture.dispose();
    try {
      osc.disconnect();
      envelope.disconnect();
    } catch {}
  }
  const needed = Math.max(2, Math.ceil(starts.length / 2));
  return delays.map((values) => (values.length >= needed ? median(values) : null));
}

async function grabSlice(capture, from, to, ctx, wait) {
  for (let attempt = 0; attempt < 5; attempt += 1) {
    const result = await capture.grab(from, to);
    if (result.ok) return result;
    await wait(ctx, ctx.currentTime + 0.05);
  }
  return { ok: false, samples: new Float32Array(0) };
}
