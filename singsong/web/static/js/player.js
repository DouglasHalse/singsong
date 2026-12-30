import { PlaybackClock } from "./clock.js";
import {
  activeLineIndex,
  activeWordIndex,
  lyricsMarkup,
  lyricsStructureKey,
  playerVideoId,
  positionLyricsView,
  updateLyricsView,
} from "./lyrics-view.js";

let ytApiPromise = null;

// After seekTo the YouTube player keeps reporting the old position for a moment; the lyric
// clock holds the seek target for up to this long so the view does not snap back.
const SEEK_HOLD_MS = 1500;

function loadYouTubeApi() {
  if (window.YT?.Player) return Promise.resolve();
  if (ytApiPromise) return ytApiPromise;
  ytApiPromise = new Promise((resolve, reject) => {
    const previous = window.onYouTubeIframeAPIReady;
    window.onYouTubeIframeAPIReady = () => {
      if (typeof previous === "function") previous();
      resolve();
    };
    const script = document.createElement("script");
    script.src = "https://www.youtube.com/iframe_api";
    script.onerror = () => reject(new Error("YouTube IFrame API failed to load"));
    document.head.appendChild(script);
  });
  return ytApiPromise;
}

function generatedAudioSrc(item) {
  return item?.playback === "generated" && item?.instrumental_audio
    ? item.instrumental_audio
    : null;
}

export class HostPlayer {
  constructor({ onEnded, onInstrumentalError, onFatalError }) {
    this.onEnded = onEnded;
    this.onInstrumentalError = onInstrumentalError;
    this.onFatalError = onFatalError;
    this.player = null;
    this.ready = false;
    this.pendingVideoId = null;
    this.item = null;
    this.videoKey = null;
    this.errorKey = null;
    this.lastLine = -2;
    this.lastWord = -2;
    this.lyricsBox = null;
    this.lyricsKey = null;
    this._lyricsObserver = null;
    this.mode = "youtube"; // "youtube" or "local" (generated vocal-removed backing)
    this.audio = null;
    this.volume = 1;
    this.clock = new PlaybackClock();
    this._scrubTime = null;
    this._seekHold = null;
    this._seekHoldUntil = 0;
    this._raf = this._raf.bind(this);
    requestAnimationFrame(this._raf);
  }

  _audioElement() {
    if (this.audio) return this.audio;
    const element = document.getElementById("local-audio");
    if (!element) return null;
    element.addEventListener("ended", () => {
      if (this.mode === "local" && this.item) this.onEnded?.();
    });
    element.addEventListener("error", () => {
      if (this.mode !== "local" || !this.item || this.errorKey === this.videoKey) return;
      this.errorKey = this.videoKey;
      this.onInstrumentalError?.();
    });
    this.audio = element;
    element.volume = this.volume;
    return element;
  }

  // Song fader (0..1) from the host mix: applied to both the YouTube player and the local
  // <audio> element, and re-applied whenever either starts playing.
  setVolume(fraction) {
    const value = Number(fraction);
    if (!Number.isFinite(value)) return;
    const next = Math.max(0, Math.min(1, value));
    if (next === this.volume) return;
    this.volume = next;
    this._applyVolume();
  }

  _applyVolume() {
    try {
      this.player?.setVolume?.(Math.round(this.volume * 100));
    } catch {}
    if (this.audio) {
      try {
        this.audio.volume = this.volume;
      } catch {}
    }
  }

  _stopLocal() {
    const element = this.audio;
    if (!element) return;
    try {
      element.pause();
      element.removeAttribute("src");
      element.load();
    } catch {}
  }

  async _playLocal(item, src) {
    const key = `${item.id}:generated:${src}`;
    if (key === this.videoKey) {
      this._refreshLyrics();
      return;
    }
    const songChanged = this.item?.id !== item.id;
    this.mode = "local";
    this.item = item;
    this.videoKey = key;
    this.errorKey = null;
    this.clock.reset(0);
    this._scrubTime = null;
    this._seekHold = null;
    if (songChanged) {
      this.lastLine = -2;
      this.lastWord = -2;
      this._paintLyrics(-1, 0, { animate: false });
    }
    try {
      this.player?.pauseVideo?.();
    } catch {}
    const element = this._audioElement();
    if (!element) {
      this.onInstrumentalError?.();
      return;
    }
    if (element.getAttribute("src") !== src) element.src = src;
    try {
      element.currentTime = 0;
    } catch {}
    try {
      await element.play();
    } catch {}
  }

  async setSong(item) {
    const localSrc = generatedAudioSrc(item);
    if (localSrc) {
      await this._playLocal(item, localSrc);
      return;
    }
    const videoId = playerVideoId(item);
    if (!videoId) return;
    if (this.mode === "local") {
      this.mode = "youtube";
      this._stopLocal();
    }
    const key = `${item.id}:${videoId}`;
    if (key === this.videoKey) {
      this._refreshLyrics();
      return;
    }
    const songChanged = this.item?.id !== item.id;
    this.item = item;
    this.videoKey = key;
    this.errorKey = null;
    this.clock.reset(0);
    this._scrubTime = null;
    this._seekHold = null;
    if (songChanged) {
      this.lastLine = -2;
      this.lastWord = -2;
      this._paintLyrics(-1, 0, { animate: false });
    }

    try {
      await loadYouTubeApi();
    } catch {
      this.onFatalError?.("YouTube player failed to load.");
      return;
    }
    if (this.videoKey !== key) return;
    if (!window.YT?.Player) {
      this.onFatalError?.("YouTube player unavailable.");
      return;
    }
    if (!this.player) {
      this.player = new window.YT.Player("yt-player", {
        videoId,
        playerVars: {
          controls: 0,
          disablekb: 1,
          playsinline: 1,
          rel: 0,
          iv_load_policy: 3,
          modestbranding: 1,
          fs: 0,
        },
        events: {
          onReady: () => {
            this.ready = true;
            this._applyVolume();
            if (this.pendingVideoId) {
              const pending = this.pendingVideoId;
              this.pendingVideoId = null;
              this.player.loadVideoById(pending);
            }
            if (this.item) this.player.playVideo();
          },
          onStateChange: (event) => {
            if (event.data === window.YT.PlayerState.ENDED && this.item) this.onEnded?.();
          },
          onError: () => this._handleError(),
        },
      });
    } else if (!this.ready) {
      this.pendingVideoId = videoId;
    } else {
      this.player.loadVideoById(videoId);
    }
  }

  _paintLyrics(idx, timeSec, { animate = true } = {}) {
    const box = document.getElementById("lyrics");
    if (!box || !this.item) return;
    const key = lyricsStructureKey(this.item);
    if (box !== this.lyricsBox || key !== this.lyricsKey) {
      this.lyricsBox = box;
      this.lyricsKey = key;
      box.innerHTML = lyricsMarkup(this.item, idx, timeSec);
      positionLyricsView(box, { animate: false });
      this._observeLyrics(box);
      return;
    }
    updateLyricsView(box, this.item, idx, timeSec, { animate });
  }

  // The stage (with its #lyrics box) can be rebuilt while the same song keeps
  // playing. setSong() then short-circuits on the matching video key, so repaint
  // the lyrics here or the fresh box stays empty until the next lyric line change.
  _refreshLyrics() {
    const box = document.getElementById("lyrics");
    if (!box || !this.item || box === this.lyricsBox) return;
    const item = this.item;
    const lyricTime = this.clock.time() - (Number(item.shift_sec) || 0);
    const idx =
      item.lyrics?.synced && Array.isArray(item.lyrics.lines)
        ? activeLineIndex(item.lyrics.lines, lyricTime)
        : -1;
    this.lastLine = idx;
    this.lastWord = -2;
    this._paintLyrics(idx, lyricTime, { animate: false });
  }

  _observeLyrics(box) {
    this._lyricsObserver?.disconnect?.();
    if (typeof ResizeObserver === "undefined") return;
    this._lyricsObserver = new ResizeObserver(() => {
      if (this.lyricsBox === box) positionLyricsView(box, { animate: false });
    });
    this._lyricsObserver.observe(box);
  }

  _handleError() {
    if (!this.item || this.errorKey === this.videoKey) return;
    this.errorKey = this.videoKey;
    if (this.item.playback === "instrumental" && this.item.instrumental_video_id) {
      this.onInstrumentalError?.();
    } else {
      this.onFatalError?.("YouTube cannot play this video.");
    }
  }

  pause() {
    try {
      this.player?.pauseVideo?.();
    } catch {}
    try {
      this.audio?.pause?.();
    } catch {}
  }

  stop() {
    this.item = null;
    this.videoKey = null;
    this.errorKey = null;
    this.pendingVideoId = null;
    this.lyricsBox = null;
    this.lyricsKey = null;
    this._scrubTime = null;
    this._seekHold = null;
    this._lyricsObserver?.disconnect?.();
    this._lyricsObserver = null;
    if (this.mode === "local") {
      this.mode = "youtube";
      this._stopLocal();
    }
    try {
      this.player?.stopVideo?.();
    } catch {}
  }

  togglePause() {
    if (this.mode === "local") {
      const element = this.audio;
      if (!element) return;
      if (element.paused) element.play().catch(() => {});
      else element.pause();
      return;
    }
    if (!this.player) return;
    const current = this.player.getPlayerState?.();
    if (current === window.YT?.PlayerState?.PLAYING) this.player.pauseVideo();
    else this.player.playVideo();
  }

  // Explicit play/pause target (remote transport requests); repeated calls are harmless.
  setPlaying(playing) {
    if (this.mode === "local") {
      const element = this.audio;
      if (!element) return;
      if (playing) element.play().catch(() => {});
      else element.pause();
      return;
    }
    try {
      if (playing) this.player?.playVideo?.();
      else this.player?.pauseVideo?.();
    } catch {}
  }

  restart() {
    this._scrubTime = null;
    this._seekHold = null;
    this.clock.reset(0);
    if (this.mode === "local") {
      try {
        if (this.audio) this.audio.currentTime = 0;
      } catch {}
      return;
    }
    try {
      this.player?.seekTo?.(0, true);
    } catch {}
  }

  playbackState() {
    if (this.mode === "local") {
      const element = this.audio;
      if (!element) return { playing: false, positionSec: 0 };
      return {
        playing: !element.paused && !element.ended,
        positionSec: Math.max(0, Number(element.currentTime) || 0),
      };
    }
    if (!this.player || !this.ready) return { playing: false, positionSec: 0 };
    try {
      return {
        playing:
          this.player.getPlayerState?.() === window.YT?.PlayerState?.PLAYING,
        positionSec: Math.max(0, Number(this.player.getCurrentTime?.()) || 0),
      };
    } catch {
      return { playing: false, positionSec: 0 };
    }
  }

  // Media duration of what is actually playing (instrumental video / generated MP3), falling
  // back to the queued song's duration until the player reports one.
  durationSec() {
    if (this.mode === "local") {
      const value = Number(this.audio?.duration);
      if (Number.isFinite(value) && value > 0) return value;
    } else if (this.player && this.ready) {
      try {
        const value = Number(this.player.getDuration?.());
        if (Number.isFinite(value) && value > 0) return value;
      } catch {}
    }
    const fallback = Number(this.item?.duration_sec);
    return Number.isFinite(fallback) && fallback > 0 ? fallback : 0;
  }

  // Media position for the host timeline: the lyric clock extrapolates between player frames
  // and stays at the seek target while the player catches up.
  positionSec() {
    return Math.max(0, Number(this.clock.time()) || 0);
  }

  _clampTime(sec) {
    const value = Number(sec);
    if (!Number.isFinite(value)) return 0;
    const duration = this.durationSec();
    return Math.max(0, duration > 0 ? Math.min(value, duration) : value);
  }

  // Preview a timeline drag: move the lyric view to `sec` without touching the media.
  scrub(sec) {
    if (!this.item) return;
    const target = this._clampTime(sec);
    this._scrubTime = target;
    this._seekHold = null;
    this._paintTime(target);
  }

  // Commit a timed seek from the timeline or a keyboard step.
  seek(sec) {
    if (!this.item) return;
    const target = this._clampTime(sec);
    this._scrubTime = null;
    const playing = this.playbackState().playing;
    this.clock.reset(target);
    this.clock.sync(target, playing);
    this._seekHold = target;
    this._seekHoldUntil = performance.now() + SEEK_HOLD_MS;
    if (this.mode === "local") {
      try {
        if (this.audio) this.audio.currentTime = target;
      } catch {}
    } else {
      try {
        this.player?.seekTo?.(target, true);
      } catch {}
    }
    this._paintTime(target);
  }

  // Paint the synced lyric view for a media time, word state included.
  _paintTime(timeSec) {
    const item = this.item;
    if (!item?.lyrics?.synced || !Array.isArray(item.lyrics.lines)) return;
    const lyricTime = timeSec - (Number(item.shift_sec) || 0);
    const idx = activeLineIndex(item.lyrics.lines, lyricTime);
    const line = idx >= 0 ? item.lyrics.lines[idx] : null;
    const words = Array.isArray(line?.words) && line.words.length > 0 ? line.words : null;
    const wordIdx = words ? activeWordIndex(words, lyricTime) : -1;
    if (idx !== this.lastLine || wordIdx !== this.lastWord) {
      this.lastLine = idx;
      this.lastWord = wordIdx;
      this._paintLyrics(idx, lyricTime);
    }
  }

  _raf() {
    requestAnimationFrame(this._raf);
    const item = this.item;
    if (!item) return;
    let t = 0;
    let playing = false;
    if (this.mode === "local") {
      const element = this.audio;
      if (!element) return;
      t = Number(element.currentTime) || 0;
      playing = !element.paused && !element.ended;
    } else {
      if (!this.player || !this.ready) return;
      if (typeof this.player.getCurrentTime !== "function") return;
      t = Number(this.player.getCurrentTime()) || 0;
      playing = this.player.getPlayerState?.() === window.YT?.PlayerState?.PLAYING;
    }
    // A timeline drag owns the lyric view: keep it on the pointer and leave the media alone.
    if (this._scrubTime != null) return;
    if (this._seekHold != null) {
      // After seekTo the YouTube player reports the old time for a moment; hold the view on
      // the target (extrapolating through the clock) until the media time arrives.
      if (Math.abs(t - this._seekHold) <= 1 || performance.now() >= this._seekHoldUntil) {
        this._seekHold = null;
      } else {
        this._paintTime(this.clock.time());
        return;
      }
    }
    this.clock.sync(t, playing);

    if (!item.lyrics?.synced) {
      if (this.lastLine !== -3) {
        this.lastLine = -3;
        this.lastWord = -2;
        this._paintLyrics(-1);
      }
      return;
    }
    this._paintTime(this.clock.time());
  }
}
