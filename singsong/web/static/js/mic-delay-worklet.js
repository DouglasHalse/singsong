// AudioWorklet side of the microphone delay test. Keeps the most recent seconds of raw mic
// audio in a ring indexed by the AudioContext frame clock, so the page can pull the slice
// around each played tone and time its arrival on that same clock.
class MicDelayCaptureProcessor extends AudioWorkletProcessor {
  constructor(options) {
    super(options);
    const ringSeconds = options?.processorOptions?.ringSeconds ?? 1.5;
    this.ringLength = Math.max(4096, Math.round(sampleRate * ringSeconds));
    this.ring = new Float32Array(this.ringLength);
    this.port.onmessage = (event) => {
      const data = event.data || {};
      if (data.type === "grab") this.grab(data);
    };
  }

  process(inputs) {
    const channel = inputs[0] && inputs[0][0];
    const length = channel ? channel.length : 128;
    const start = currentFrame;
    for (let i = 0; i < length; i += 1) {
      const frame = start + i;
      this.ring[frame % this.ringLength] = channel ? channel[i] : 0;
    }
    return true;
  }

  grab({ id, from, to }) {
    const start = Math.floor(from);
    const count = Math.max(0, Math.min(this.ringLength, Math.floor(to) - start));
    const samples = new Float32Array(count);
    const ok = count > 0 && start >= 0 && start + count <= currentFrame;
    if (ok) {
      for (let i = 0; i < count; i += 1) {
        samples[i] = this.ring[(start + i) % this.ringLength];
      }
    }
    this.port.postMessage({ id, ok, samples: samples.buffer }, [samples.buffer]);
  }
}

registerProcessor("mic-delay-capture", MicDelayCaptureProcessor);
