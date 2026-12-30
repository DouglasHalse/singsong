export const MIC_CONSTRAINTS = Object.freeze({
  echoCancellation: false,
  noiseSuppression: false,
  autoGainControl: false,
  channelCount: 1,
});

export function micConstraints(deviceId) {
  const audio = { ...MIC_CONSTRAINTS };
  if (deviceId) audio.deviceId = { exact: deviceId };
  return { audio };
}

export class MicMixer {
  constructor({
    AudioContextClass = window.AudioContext || window.webkitAudioContext,
    getUserMedia = (constraints) => navigator.mediaDevices.getUserMedia(constraints),
  } = {}) {
    this.AudioContextClass = AudioContextClass;
    this.getUserMedia = getUserMedia;
    this.ctx = null;
    this.channels = [];
    // When the server monitors natively (PipeWire loopback) the browser path stays silent
    // but keeps running: the Web Audio graph only renders what reaches the destination, so
    // the microphone chain still feeds its analyser for the level meters.
    this.monitorOutput = true;
  }

  async enumerateInputs() {
    const devices = await navigator.mediaDevices.enumerateDevices();
    return devices
      .filter((device) => device.kind === "audioinput")
      .map((device, index) => ({
        deviceId: device.deviceId,
        label: device.label || `Microphone ${index + 1}`,
      }));
  }

  async listInputs() {
    const probe = await this.getUserMedia({ audio: true });
    for (const track of probe.getTracks()) track.stop();
    return this.enumerateInputs();
  }

  async start(deviceIds) {
    this.stop();
    if (!this.ctx) this.ctx = new this.AudioContextClass({ latencyHint: "interactive" });
    if (this.ctx.state === "suspended") await this.ctx.resume();
    try {
      for (const deviceId of deviceIds.filter(Boolean)) {
        const stream = await this.getUserMedia(micConstraints(deviceId));
        const source = this.ctx.createMediaStreamSource(stream);
        const highpass = this.ctx.createBiquadFilter();
        highpass.type = "highpass";
        highpass.frequency.value = 80;
        const compressor = this.ctx.createDynamicsCompressor();
        compressor.threshold.value = -24;
        compressor.knee.value = 24;
        compressor.ratio.value = 3;
        compressor.attack.value = 0.003;
        compressor.release.value = 0.25;
        const gain = this.ctx.createGain();
        const out = this.ctx.createGain();
        out.gain.value = this.monitorOutput ? 1 : 0;
        out.connect(this.ctx.destination);
        const analyser = this.ctx.createAnalyser();
        analyser.fftSize = 256;
        source.connect(highpass).connect(compressor).connect(gain);
        gain.connect(out);
        gain.connect(analyser);
        const track = stream.getAudioTracks?.()?.[0];
        this.channels.push({
          stream,
          source,
          gain,
          out,
          analyser,
          label: track?.label || "",
          userGain: 1,
          muted: false,
          outputLevel: 1,
        });
      }
    } catch (error) {
      this.stop();
      throw error;
    }
  }

  _applyGain(channel) {
    channel.gain.gain.value = channel.muted ? 0 : channel.userGain;
  }

  setGain(index, value) {
    const channel = this.channels[index];
    if (!channel) return;
    channel.userGain = Math.max(0, Math.min(2, Number(value) || 0));
    this._applyGain(channel);
  }

  setMuted(index, muted) {
    const channel = this.channels[index];
    if (!channel) return;
    channel.muted = Boolean(muted);
    this._applyGain(channel);
  }

  // Per-channel monitor level from the host mix (0..1), applied after the meter tap.
  setOutputLevel(index, value) {
    const channel = this.channels[index];
    if (!channel) return;
    const number = Number(value);
    channel.outputLevel = Number.isFinite(number) ? Math.max(0, Math.min(1, number)) : 1;
    this._applyOutput(channel);
  }

  _applyOutput(channel) {
    if (channel.out) channel.out.gain.value = this.monitorOutput ? channel.outputLevel : 0;
  }

  setMonitorOutput(enabled) {
    this.monitorOutput = Boolean(enabled);
    for (const channel of this.channels) this._applyOutput(channel);
  }

  level(index) {
    const channel = this.channels[index];
    if (!channel) return 0;
    const samples = new Uint8Array(channel.analyser.fftSize);
    channel.analyser.getByteTimeDomainData(samples);
    let sum = 0;
    for (const sample of samples) {
      const x = (sample - 128) / 128;
      sum += x * x;
    }
    return Math.min(1, Math.sqrt(sum / samples.length) * 3);
  }

  stop() {
    for (const channel of this.channels) {
      for (const track of channel.stream.getTracks()) track.stop();
      try {
        channel.source.disconnect();
        channel.gain.disconnect();
        channel.out?.disconnect();
      } catch {}
    }
    this.channels = [];
  }

  async close() {
    this.stop();
    if (this.ctx) await this.ctx.close();
    this.ctx = null;
  }
}
