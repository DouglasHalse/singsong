import test from "node:test";
import assert from "node:assert/strict";
import { MIC_CONSTRAINTS, MicMixer, micConstraints } from "../../singsong/web/static/js/mics.js";

class FakeParam {
  constructor(value) {
    this.value = value;
  }
}

class FakeNode {
  constructor() {
    this.connect = (target) => target;
    this.disconnect = () => {};
  }
}

class FakeContext {
  constructor() {
    this.state = "running";
    this.destination = {};
  }
  async resume() {
    this.state = "running";
  }
  createMediaStreamSource(stream) {
    const node = new FakeNode();
    node.stream = stream;
    return node;
  }
  createBiquadFilter() {
    const node = new FakeNode();
    node.type = "";
    node.frequency = new FakeParam(0);
    return node;
  }
  createDynamicsCompressor() {
    const node = new FakeNode();
    node.threshold = new FakeParam(0);
    node.knee = new FakeParam(0);
    node.ratio = new FakeParam(0);
    node.attack = new FakeParam(0);
    node.release = new FakeParam(0);
    return node;
  }
  createGain() {
    const node = new FakeNode();
    node.gain = new FakeParam(1);
    return node;
  }
  createAnalyser() {
    const node = new FakeNode();
    node.fftSize = 256;
    node.getByteTimeDomainData = (samples) => samples.fill(128);
    return node;
  }
  async close() {}
}

test("micConstraints disables DSP and pins the selected device", () => {
  assert.equal(MIC_CONSTRAINTS.echoCancellation, false);
  assert.deepEqual(micConstraints("mic-1"), {
    audio: {
      echoCancellation: false,
      noiseSuppression: false,
      autoGainControl: false,
      channelCount: 1,
      deviceId: { exact: "mic-1" },
    },
  });
});

test("start builds one channel and gain/mute/stop control it", async () => {
  const tracks = [{ stopped: false, stop() { this.stopped = true; } }];
  const seen = [];
  const mixer = new MicMixer({
    AudioContextClass: FakeContext,
    getUserMedia: async (constraints) => {
      seen.push(constraints);
      return { getTracks: () => tracks };
    },
  });
  await mixer.start(["mic-1"]);
  assert.equal(mixer.channels.length, 1);
  assert.deepEqual(seen, [micConstraints("mic-1")]);

  mixer.setGain(0, 0.5);
  assert.equal(mixer.channels[0].gain.gain.value, 0.5);
  mixer.setMuted(0, true);
  assert.equal(mixer.channels[0].gain.gain.value, 0);
  mixer.setMuted(0, false);
  assert.equal(mixer.channels[0].gain.gain.value, 0.5);

  mixer.stop();
  assert.equal(tracks[0].stopped, true);
  assert.equal(mixer.channels.length, 0);
});

test("a failed second microphone rolls back the first", async () => {
  let calls = 0;
  let stopped = false;
  const mixer = new MicMixer({
    AudioContextClass: FakeContext,
    getUserMedia: async () => {
      calls += 1;
      if (calls === 2) throw new Error("mic two unavailable");
      return { getTracks: () => [{ stop: () => { stopped = true; } }] };
    },
  });
  await assert.rejects(() => mixer.start(["mic-1", "mic-2"]), /mic two unavailable/);
  assert.equal(stopped, true);
  assert.equal(mixer.channels.length, 0);
});

test("monitor output runs through a gain node the server can silence", async () => {
  const mixer = new MicMixer({
    AudioContextClass: FakeContext,
    getUserMedia: async () => ({
      getTracks: () => [{ stop() {} }],
      getAudioTracks: () => [{ label: "Logitech USB Microphone Mono" }],
    }),
  });
  await mixer.start(["mic-1"]);
  assert.equal(mixer.channels[0].label, "Logitech USB Microphone Mono");
  assert.equal(mixer.channels[0].out.gain.value, 1);
  mixer.setMonitorOutput(false);
  assert.equal(mixer.channels[0].out.gain.value, 0);
  mixer.setMonitorOutput(true);
  assert.equal(mixer.channels[0].out.gain.value, 1);
});

test("channels started while native monitoring owns the output stay silent in the browser", async () => {
  const mixer = new MicMixer({
    AudioContextClass: FakeContext,
    getUserMedia: async () => ({ getTracks: () => [{ stop() {} }] }),
  });
  mixer.setMonitorOutput(false);
  await mixer.start(["mic-1"]);
  assert.equal(mixer.channels[0].out.gain.value, 0);
  assert.equal(mixer.channels[0].label, "");
});


test("enumerateInputs lists the audio inputs without opening a stream", async () => {
  const originalNavigator = Object.getOwnPropertyDescriptor(globalThis, "navigator");
  Object.defineProperty(globalThis, "navigator", {
    configurable: true,
    value: {
      mediaDevices: {
        enumerateDevices: async () => [
          { kind: "audioinput", deviceId: "mic-1", label: "Logitech USB Microphone" },
          { kind: "audiooutput", deviceId: "spk-1", label: "Speakers" },
          { kind: "audioinput", deviceId: "mic-2", label: "" },
        ],
      },
    },
  });
  const opened = [];
  const mixer = new MicMixer({
    AudioContextClass: FakeContext,
    getUserMedia: async (constraints) => {
      opened.push(constraints);
      return { getTracks: () => [{ stop() {} }] };
    },
  });
  try {
    assert.deepEqual(await mixer.enumerateInputs(), [
      { deviceId: "mic-1", label: "Logitech USB Microphone" },
      { deviceId: "mic-2", label: "Microphone 2" },
    ]);
    assert.deepEqual(opened, []);
    assert.deepEqual(await mixer.listInputs(), [
      { deviceId: "mic-1", label: "Logitech USB Microphone" },
      { deviceId: "mic-2", label: "Microphone 2" },
    ]);
    assert.deepEqual(opened, [{ audio: true }]);
  } finally {
    if (originalNavigator) Object.defineProperty(globalThis, "navigator", originalNavigator);
  }
});

test("the mic mix level scales each channel's monitor output and keeps the native silence", async () => {
  const mixer = new MicMixer({
    AudioContextClass: FakeContext,
    getUserMedia: async () => ({ getTracks: () => [{ stop() {} }] }),
  });
  await mixer.start(["mic-1", "mic-2"]);
  assert.equal(mixer.channels.length, 2);
  // A channel starts at full level; the fader applies to running channels.
  assert.equal(mixer.channels[0].out.gain.value, 1);
  mixer.setOutputLevel(0, 0.5);
  assert.equal(mixer.channels[0].out.gain.value, 0.5);
  assert.equal(mixer.channels[1].out.gain.value, 1);
  assert.equal(mixer.channels[0].gain.gain.value, 1);

  mixer.setOutputLevel(0, 0.25);
  mixer.setOutputLevel(1, 0.75);
  assert.equal(mixer.channels[0].out.gain.value, 0.25);
  assert.equal(mixer.channels[1].out.gain.value, 0.75);
  // The per-mic user gain and the meter tap stay independent of the fader.
  mixer.setGain(0, 0.5);
  assert.equal(mixer.channels[0].gain.gain.value, 0.5);
  assert.equal(mixer.channels[0].out.gain.value, 0.25);

  // Native monitoring silences the browser output regardless of the faders.
  mixer.setMonitorOutput(false);
  assert.equal(mixer.channels[0].out.gain.value, 0);
  assert.equal(mixer.channels[1].out.gain.value, 0);
  mixer.setOutputLevel(0, 0.5);
  assert.equal(mixer.channels[0].out.gain.value, 0);
  mixer.setMonitorOutput(true);
  assert.equal(mixer.channels[0].out.gain.value, 0.5);
  assert.equal(mixer.channels[1].out.gain.value, 0.75);

  mixer.setOutputLevel(0, 4);
  assert.equal(mixer.channels[0].out.gain.value, 1);
  mixer.setOutputLevel(0, -1);
  assert.equal(mixer.channels[0].out.gain.value, 0);
  mixer.setOutputLevel(5, 0.5);
});
