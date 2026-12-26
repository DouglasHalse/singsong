export class PlaybackClock {
  constructor({ now = () => performance.now() / 1000 } = {}) {
    this._now = now;
    this._media = 0;
    this._anchorAt = now();
    this._playing = false;
  }

  sync(mediaTime, playing) {
    const at = this._now();
    if (!playing) {
      this._media = mediaTime;
      this._anchorAt = at;
      this._playing = false;
      return;
    }
    const predicted = this._playing ? this._media + (at - this._anchorAt) : mediaTime;
    if (!this._playing || Math.abs(mediaTime - predicted) > 0.35) {
      this._media = mediaTime;
      this._anchorAt = at;
    }
    this._playing = true;
  }

  time() {
    return this._playing ? this._media + (this._now() - this._anchorAt) : this._media;
  }

  reset(mediaTime = 0) {
    this._media = mediaTime;
    this._anchorAt = this._now();
    this._playing = false;
  }
}
