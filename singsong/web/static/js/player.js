import { PlaybackClock } from "./clock.js";
import {
  activeLineIndex,
  activeWordIndex,
  lyricsMarkup,
  playerVideoId,
} from "./lyrics-view.js";

let ytApiPromise = null;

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
    this.clock = new PlaybackClock();
    this._raf = this._raf.bind(this);
    requestAnimationFrame(this._raf);
  }

  async setSong(item) {
    const videoId = playerVideoId(item);
    if (!videoId) return;
    const key = `${item.id}:${videoId}`;
    if (key === this.videoKey) return;
    this.item = item;
    this.videoKey = key;
    this.errorKey = null;
    this.lastLine = -2;
    this.lastWord = -2;
    this.clock.reset(0);
    this._paintLyrics(-1);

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

  _paintLyrics(idx, timeSec) {
    const box = document.getElementById("lyrics");
    if (box && this.item) box.innerHTML = lyricsMarkup(this.item, idx, timeSec);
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
  }

  stop() {
    this.item = null;
    this.videoKey = null;
    this.errorKey = null;
    this.pendingVideoId = null;
    try {
      this.player?.stopVideo?.();
    } catch {}
  }

  togglePause() {
    if (!this.player) return;
    const current = this.player.getPlayerState?.();
    if (current === window.YT?.PlayerState?.PLAYING) this.player.pauseVideo();
    else this.player.playVideo();
  }

  playbackState() {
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

  _raf() {
    requestAnimationFrame(this._raf);
    const item = this.item;
    if (!item || !this.player || !this.ready) return;
    if (typeof this.player.getCurrentTime !== "function") return;
    const t = Number(this.player.getCurrentTime()) || 0;
    const playing = this.player.getPlayerState?.() === window.YT?.PlayerState?.PLAYING;
    this.clock.sync(t, playing);

    if (!item.lyrics?.synced) {
      if (this.lastLine !== -3) {
        this.lastLine = -3;
        this.lastWord = -2;
        this._paintLyrics(-1);
      }
      return;
    }
    const lyricTime = this.clock.time() - (Number(item.shift_sec) || 0);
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
}
