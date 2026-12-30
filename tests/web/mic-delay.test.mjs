import test from "node:test";
import assert from "node:assert/strict";
import {
  DELAY_TONE,
  detectBurstOffsetMs,
  median,
  measureMicDelays,
} from "../../singsong/web/static/js/mic-delay.js";

// A ramped tone burst placed at onsetMs on a quiet noise floor, the way a mic hears the
// speaker tone.
function burstAt({ sampleRate = 48000, onsetMs = 0, seconds = 0.6, amplitude = 0.12, noise = 0.004, seed = 7 }) {
  const samples = new Float32Array(Math.round(seconds * sampleRate));
  let state = seed >>> 0;
  const random = () => {
    state = (state * 1664525 + 1013904223) >>> 0;
    return (state / 4294967296) * 2 - 1;
  };
  for (let i = 0; i < samples.length; i += 1) samples[i] = random() * noise;
  const onset = onsetMs / 1000;
  const duration = DELAY_TONE.durationMs / 1000;
  const ramp = DELAY_TONE.rampMs / 1000;
  const first = Math.max(0, Math.floor(onset * sampleRate));
  const last = Math.min(samples.length, Math.ceil((onset + duration) * sampleRate) + 1);
  for (let i = first; i < last; i += 1) {
    const t = i / sampleRate - onset;
    if (t < 0 || t > duration) continue;
    const envelope = t < ramp ? t / ramp : t > duration - ramp ? (duration - t) / ramp : 1;
    samples[i] += amplitude * envelope * Math.sin((2 * Math.PI * DELAY_TONE.frequency * i) / sampleRate);
  }
  return samples;
}

test("detectBurstOffsetMs finds the burst leading edge to within a millisecond", () => {
  for (const onsetMs of [12.5, 88, 182.4, 333]) {
    const samples = burstAt({ onsetMs });
    const offset = detectBurstOffsetMs(samples, { sampleRate: 48000 });
    assert.ok(offset != null, `no detection at ${onsetMs} ms`);
    // The 50 % magnitude crossing lands on the middle of the ramp-up.
    assert.ok(
      Math.abs(offset - (onsetMs + DELAY_TONE.rampMs / 2)) <= 1,
      `onset ${onsetMs} ms -> ${offset} ms`,
    );
  }
  const at44100 = burstAt({ sampleRate: 44100, onsetMs: 185 });
  const offset = detectBurstOffsetMs(at44100, { sampleRate: 44100 });
  assert.ok(Math.abs(offset - (185 + DELAY_TONE.rampMs / 2)) <= 1.5, `44.1 kHz -> ${offset} ms`);
});

test("detectBurstOffsetMs ignores silence, noise and a steady tone", () => {
  assert.equal(detectBurstOffsetMs(new Float32Array(48000), { sampleRate: 48000 }), null);
  const noise = burstAt({ onsetMs: -1000, amplitude: 0, noise: 0.02 });
  assert.equal(detectBurstOffsetMs(noise, { sampleRate: 48000 }), null);
  const steady = Float32Array.from(
    { length: 48000 },
    (_, i) => 0.1 * Math.sin((2 * Math.PI * DELAY_TONE.frequency * i) / 48000),
  );
  assert.equal(detectBurstOffsetMs(steady, { sampleRate: 48000 }), null);
});

test("median handles odd and even counts", () => {
  assert.equal(median([5, 1, 3]), 3);
  assert.equal(median([4, 1, 3, 2]), 2.5);
  assert.equal(median([7]), 7);
});

class FakeParam {
  constructor(value) {
    this.value = value;
    this.events = [];
  }
  setValueAtTime(value, time) {
    this.events.push({ type: "set", value, time });
  }
  linearRampToValueAtTime(value, time) {
    this.events.push({ type: "ramp", value, time });
  }
}

class FakeContext {
  constructor(sampleRate = 48000) {
    this.sampleRate = sampleRate;
    this.currentTime = 0;
    this.destination = {};
    this.gains = [];
    this.oscillators = [];
    this.nodes = [];
    this.modules = [];
    this.audioWorklet = {
      addModule: async (url) => {
        this.modules.push(url);
      },
    };
  }
  createOscillator() {
    const osc = {
      type: "",
      frequency: new FakeParam(0),
      startTime: null,
      stopTime: null,
      connect() {},
      disconnect() {},
      start(time) {
        this.startTime = time;
      },
      stop(time) {
        this.stopTime = time;
      },
    };
    this.oscillators.push(osc);
    return osc;
  }
  createGain() {
    const gain = { gain: new FakeParam(1), connect() {}, disconnect() {} };
    this.gains.push(gain);
    return gain;
  }
}

// AudioWorkletNode stand-in: every grab request answers with the scheduled tone bursts heard
// after the source's configured delay, computed from the page's own envelope automation.
function makeWorkletNodeClass(ctx, delayByIndex) {
  return class FakeAudioWorkletNode {
    constructor(context, name, options) {
      this.context = context;
      this.name = name;
      this.options = options;
      this.disconnected = false;
      this.port = {
        onmessage: null,
        postMessage: (message) => this.answer(message),
      };
      context.nodes.push(this);
    }
    connect() {}
    disconnect() {
      this.disconnected = true;
    }
    answer(message) {
      const envelopes = this.context.gains.filter((gain) => gain.gain.events.length > 0);
      const events = envelopes.length ? envelopes[envelopes.length - 1].gain.events : [];
      const beeps = events.filter((e) => e.type === "set" && e.value === 0).map((e) => e.time);
      const amplitude = events.reduce((peak, e) => Math.max(peak, e.value), 0);
      const delayMs = this.source ? delayByIndex[this.source.index] : null;
      const count = message.to - message.from;
      const samples = new Float32Array(count);
      const { sampleRate } = this.context;
      if (delayMs != null) {
        const duration = DELAY_TONE.durationMs / 1000;
        const ramp = DELAY_TONE.rampMs / 1000;
        for (const t0 of beeps) {
          const onset = t0 + delayMs / 1000;
          const first = Math.max(0, Math.floor(onset * sampleRate) - message.from);
          const last = Math.min(count, Math.ceil((onset + duration) * sampleRate) - message.from + 1);
          for (let i = first; i < last; i += 1) {
            const frame = message.from + i;
            const t = frame / sampleRate - onset;
            if (t < 0 || t > duration) continue;
            const envelope = t < ramp ? t / ramp : t > duration - ramp ? (duration - t) / ramp : 1;
            samples[i] += amplitude * envelope * Math.sin((2 * Math.PI * DELAY_TONE.frequency * frame) / sampleRate);
          }
        }
      }
      queueMicrotask(() =>
        this.port.onmessage?.({ data: { id: message.id, ok: true, samples: samples.buffer } }),
      );
    }
  };
}

test("measureMicDelays reports each microphone's delay, skips silent mics and cleans up", async () => {
  const ctx = new FakeContext();
  const delays = { 0: 182.4, 1: 12, 2: null };
  const sources = [0, 1, 2].map((index) => ({
    index,
    connect(node) {
      node.source = this;
    },
    disconnect(node) {
      node.source = null;
    },
  }));
  globalThis.AudioWorkletNode = makeWorkletNodeClass(ctx, delays);
  const wait = async (context, target) => {
    context.currentTime = Math.max(context.currentTime, target);
  };
  try {
    const [mic1, mic2, mic3] = await measureMicDelays(ctx, sources, { wait });
    assert.ok(Math.abs(mic1 - 182.4) < 1.5, `mic 1 measured ${mic1}`);
    assert.ok(Math.abs(mic2 - 12) < 1.5, `mic 2 measured ${mic2}`);
    assert.equal(mic3, null);
    assert.equal(ctx.modules.length, 1);
    assert.equal(ctx.oscillators.length, 1);
    const envelope = ctx.gains.find((gain) => gain.gain.events.length > 0);
    const beepStarts = envelope.gain.events
      .filter((e) => e.type === "set" && e.value === 0)
      .map((e) => e.time);
    assert.equal(beepStarts.length, DELAY_TONE.beeps);
    assert.ok(Math.abs(ctx.oscillators[0].startTime - beepStarts[0]) < DELAY_TONE.leadMs / 1000);
    assert.ok(ctx.oscillators[0].stopTime > beepStarts[beepStarts.length - 1]);
    assert.equal(ctx.nodes.length, 3);
    assert.ok(ctx.nodes.every((node) => node.disconnected));

    const again = await measureMicDelays(ctx, sources.slice(0, 1), { wait });
    assert.ok(Math.abs(again[0] - 182.4) < 1.5, `second run measured ${again[0]}`);
    assert.equal(ctx.modules.length, 1, "the worklet module is loaded once per context");
  } finally {
    delete globalThis.AudioWorkletNode;
  }
});

test("measureMicDelays reports no response when the mic never hears the tone", async () => {
  const ctx = new FakeContext();
  globalThis.AudioWorkletNode = makeWorkletNodeClass(ctx, { 0: null });
  try {
    const result = await measureMicDelays(ctx, [{ index: 0, connect() {}, disconnect() {} }], {
      wait: async (context, target) => {
        context.currentTime = Math.max(context.currentTime, target);
      },
    });
    assert.deepEqual(result, [null]);
  } finally {
    delete globalThis.AudioWorkletNode;
  }
});

test("the capture worklet returns requested frames from its ring and flags missing ones", async () => {
  const processors = new Map();
  class FakeProcessor {
    constructor() {
      this.port = {
        onmessage: null,
        posted: [],
        postMessage(message) {
          this.posted.push(message);
        },
      };
    }
  }
  globalThis.AudioWorkletProcessor = FakeProcessor;
  globalThis.registerProcessor = (name, cls) => processors.set(name, cls);
  globalThis.sampleRate = 48000;
  globalThis.currentFrame = 0;
  try {
    await import("../../singsong/web/static/js/mic-delay-worklet.js");
    const Processor = processors.get("mic-delay-capture");
    assert.ok(Processor, "registered mic-delay-capture");
    const processor = new Processor({ processorOptions: { ringSeconds: 0.1 } });
    const ringLength = processor.ringLength;
    const feed = (start) => {
      globalThis.currentFrame = start;
      processor.process([
        [Float32Array.from({ length: 128 }, (_, i) => start + i)],
      ]);
      // The audio thread's frame counter advances past the block it just rendered.
      globalThis.currentFrame = start + 128;
    };
    const grab = (from, to) => {
      processor.port.posted.length = 0;
      processor.port.onmessage({ data: { type: "grab", id: 9, from, to } });
      return processor.port.posted[0];
    };
    feed(0);
    feed(128);
    const captured = grab(100, 140);
    assert.equal(captured.ok, true);
    assert.deepEqual(
      Array.from(new Float32Array(captured.samples)),
      Array.from({ length: 40 }, (_, i) => 100 + i),
    );
    const early = grab(200, 300);
    assert.equal(early.ok, false);

    let frame = 256;
    while (frame < ringLength + 384) {
      feed(frame);
      frame += 128;
    }
    const wrapped = grab(frame - 200, frame);
    assert.equal(wrapped.ok, true);
    assert.deepEqual(
      Array.from(new Float32Array(wrapped.samples)),
      Array.from({ length: 200 }, (_, i) => frame - 200 + i),
    );
  } finally {
    delete globalThis.AudioWorkletProcessor;
    delete globalThis.registerProcessor;
    delete globalThis.sampleRate;
    delete globalThis.currentFrame;
  }
});
