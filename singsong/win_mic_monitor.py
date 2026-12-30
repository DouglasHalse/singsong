"""Native low-latency microphone monitoring on Windows (WASAPI through PortAudio).

Chrome's Web Audio monitor adds the browser's capture buffering (~200 ms on the reference
laptop) between a microphone and the speakers. On Windows the sidecar therefore runs the
monitor itself: per microphone one WASAPI duplex stream (capture endpoint of that microphone
to the default render endpoint) whose callback copies the input straight to the output with
gain and mute applied. That leaves only WASAPI's two stream buffers in the path (~22 ms per
direction on the dev PC — the shared-mode engine clamps its buffer to 22 ms whatever duration
is asked for; an earlier two-stream bridge added a ~20 ms drift-absorbing ring on top).

WASAPI shared mode locks each endpoint to its own mix-format sample rate. When the microphone
and the output default disagree (the dev PC's default pair is 48 kHz in / 96 kHz out) the
input side asks WASAPI to resample (``WasapiSettings(auto_convert=True)``) so one duplex
stream can carry both. If a duplex stream cannot be opened for some device pair, the channel
falls back to two half-duplex streams bridged by a ring buffer that resamples between the rates
and absorbs clock drift.

Chrome's ``audioinput`` labels are the WASAPI endpoint names (``Microphone (Logitech USB
Microphone)``), which is what PortAudio reports. If a microphone disappears its stream closes
and the monitor stays silent; a watchdog re-opens it when the same endpoint returns.
"""

from __future__ import annotations

import logging
import sys
import threading
from dataclasses import dataclass
from typing import Any

import numpy as np

from .mic_monitor import MAX_MICS, _gain_at, _mute_at

logger = logging.getLogger(__name__)

BLOCK_SEC = 0.010
DUPLEX_BLOCK_SEC = 0.005
TARGET_FILL_SEC = 0.020
RING_SEC = 0.200
POLL_SEC = 0.75


@dataclass
class _Channel:
    label: str
    device_index: int
    device_name: str
    in_stream: Any
    out_stream: Any
    ring: np.ndarray | None
    in_rate: int
    out_rate: int
    stream: Any = None
    gain: float = 1.0
    muted: bool = False
    alive: bool = True
    write: int = 0
    read: float = 0.0


def _duplex(channel: _Channel, indata, outdata, frames: int, time_info, status) -> None:
    factor = 0.0 if channel.muted else channel.gain
    if factor == 0.0:
        outdata[:] = 0.0
    else:
        outdata[:] = indata[:, :1] * factor


def _feed(channel: _Channel, indata, frames: int, time_info, status) -> None:
    factor = 0.0 if channel.muted else channel.gain
    data = indata[:, 0] * factor
    size = channel.ring.size
    start = channel.write % size
    first = min(frames, size - start)
    channel.ring[start:start + first] = data[:first]
    if first < frames:
        channel.ring[:frames - first] = data[first:]
    channel.write += frames


def _drain(channel: _Channel, outdata, frames: int, time_info, status) -> None:
    size = channel.ring.size
    step = channel.in_rate / channel.out_rate
    need = frames * step
    written = channel.write
    read = channel.read
    target = channel.in_rate * TARGET_FILL_SEC
    if written - read < need + 1:
        outdata[:] = 0.0
        channel.read = max(0.0, written - target)
        return
    if written - read > need + target * 2:
        read = written - need - target
        channel.read = read
    positions = read + np.arange(frames, dtype=np.float64) * step
    base = np.floor(positions).astype(np.int64)
    frac = (positions - base).astype(np.float32)
    lo = base % size
    hi = (base + 1) % size
    mono = channel.ring[lo] * (1.0 - frac) + channel.ring[hi] * frac
    outdata[:] = mono[:, None]
    channel.read = read + need


def _wasapi_index(sd) -> int | None:
    for index, host in enumerate(sd.query_hostapis()):
        if "WASAPI" in str(host.get("name", "")):
            return index
    return None


def _inputs(sd, host_index: int) -> list[tuple[int, str]]:
    devices: list[tuple[int, str]] = []
    for index, device in enumerate(sd.query_devices()):
        if device.get("hostapi") != host_index or device.get("max_input_channels", 0) <= 0:
            continue
        name = str(device.get("name") or "")
        if name:
            devices.append((index, name))
    return devices


def _output_spec(sd, host: dict) -> tuple[int, int, int] | None:
    index = host.get("default_output_device")
    if index is None or int(index) < 0:
        return None
    device = sd.query_devices(int(index))
    channels = 2 if int(device.get("max_output_channels", 0)) >= 2 else 1
    rate = int(round(float(device.get("default_samplerate") or 48000)))
    return int(index), rate, channels


def _stream_active(stream) -> bool:
    try:
        return bool(stream.active)
    except Exception:
        return False


def _close_stream(stream) -> None:
    if stream is None:
        return
    try:
        stream.stop()
    except Exception:
        pass
    try:
        stream.close()
    except Exception:
        pass


def _close_channel(channel: _Channel) -> None:
    _close_stream(channel.stream)
    _close_stream(channel.in_stream)
    _close_stream(channel.out_stream)


def _channel_active(channel: _Channel) -> bool:
    if channel.stream is not None:
        return _stream_active(channel.stream)
    return _stream_active(channel.in_stream) and _stream_active(channel.out_stream)


def _stream_latencies(stream) -> tuple[float, float] | None:
    try:
        pair = stream.latency
    except Exception:
        return None
    if not isinstance(pair, (tuple, list)) or len(pair) < 2:
        return None
    try:
        input_latency = float(pair[0])
        output_latency = float(pair[1])
    except (TypeError, ValueError):
        return None
    if input_latency < 0 or output_latency < 0:
        return None
    return input_latency, output_latency


class WindowsMicMonitor:
    """Owns the WASAPI stream(s) that monitor the microphones on Windows."""

    mode = "wasapi"

    def __init__(
        self,
        *,
        platform: str | None = None,
        sd_module: Any = None,
        poll_sec: float = POLL_SEC,
    ) -> None:
        self._platform = sys.platform if platform is None else platform
        self._sd = sd_module
        self._poll_sec = poll_sec
        self._lock = threading.Lock()
        self._channels: list[_Channel] = []
        self._watch_thread: threading.Thread | None = None
        self._watch_stop: threading.Event | None = None

    def _module(self):
        if self._sd is not None:
            return self._sd
        import sounddevice

        return sounddevice

    def available(self) -> bool:
        if not self._platform.startswith("win"):
            return False
        try:
            sd = self._module()
            host_index = _wasapi_index(sd)
            if host_index is None:
                return False
            host = sd.query_hostapis()[host_index]
            if _output_spec(sd, host) is None:
                return False
            return bool(_inputs(sd, host_index))
        except Exception:
            return False

    def _resolve(
        self, labels: list[str], devices: list[tuple[int, str]]
    ) -> list[tuple[int, str]] | None:
        resolved: list[tuple[int, str]] = []
        seen: dict[str, int] = {}
        for label in labels:
            occurrence = seen.get(label, 0)
            seen[label] = occurrence + 1
            candidates = [(index, name) for index, name in devices if label and name == label]
            if not candidates:
                candidates = [
                    (index, name)
                    for index, name in devices
                    if label and label.casefold() == name.casefold()
                ]
            if not candidates:
                folded = label.casefold()
                candidates = [
                    (index, name)
                    for index, name in devices
                    if folded and (folded in name.casefold() or name.casefold() in folded)
                ]
            if occurrence >= len(candidates):
                logger.info("native mic monitor: no WASAPI input matches %r", label)
                return None
            resolved.append(candidates[occurrence])
        return resolved

    def _open_channel(self, label: str, device_index: int, device_name: str) -> _Channel:
        sd = self._module()
        host_index = _wasapi_index(sd)
        if host_index is None:
            raise RuntimeError("WASAPI host API is not available")
        host = sd.query_hostapis()[host_index]
        spec = _output_spec(sd, host)
        if spec is None:
            raise RuntimeError("no default WASAPI output device")
        out_index, out_rate, out_channels = spec
        in_device = sd.query_devices(device_index)
        in_rate = int(round(float(in_device.get("default_samplerate") or 48000)))
        channel = _Channel(
            label=label,
            device_index=device_index,
            device_name=device_name,
            in_stream=None,
            out_stream=None,
            ring=None,
            in_rate=in_rate,
            out_rate=out_rate,
        )
        duplex = self._open_duplex(sd, channel, device_index, out_index, out_rate, out_channels, in_rate)
        if duplex is not None:
            channel.stream = duplex
            return channel
        return self._open_bridged(sd, channel, device_index, out_index, out_rate, out_channels, in_rate)

    def _open_duplex(
        self,
        sd,
        channel: _Channel,
        device_index: int,
        out_index: int,
        out_rate: int,
        out_channels: int,
        in_rate: int,
    ):
        stream_factory = getattr(sd, "Stream", None)
        if stream_factory is None:
            return None
        settings_factory = getattr(sd, "WasapiSettings", None)
        extra_settings = None
        if in_rate != out_rate and settings_factory is not None:
            # The engine resamples the capture side to the render endpoint's mix rate.
            extra_settings = (settings_factory(auto_convert=True), None)
        block = max(64, int(out_rate * DUPLEX_BLOCK_SEC))
        stream = None
        try:
            stream = stream_factory(
                device=(device_index, out_index),
                channels=(1, out_channels),
                samplerate=out_rate,
                blocksize=block,
                dtype="float32",
                latency="low",
                extra_settings=extra_settings,
                callback=lambda indata, outdata, frames, time_info, status: _duplex(
                    channel, indata, outdata, frames, time_info, status
                ),
            )
            stream.start()
        except Exception:
            _close_stream(stream)
            logger.info(
                "native mic monitor: duplex stream unavailable for %r, bridging two streams",
                channel.device_name,
                exc_info=True,
            )
            return None
        return stream

    def _open_bridged(
        self,
        sd,
        channel: _Channel,
        device_index: int,
        out_index: int,
        out_rate: int,
        out_channels: int,
        in_rate: int,
    ) -> _Channel:
        in_block = max(64, int(in_rate * BLOCK_SEC))
        out_block = max(64, int(out_rate * BLOCK_SEC))
        ring = np.zeros(max(int(in_rate * RING_SEC), in_block * 4), dtype=np.float32)
        channel.ring = ring
        in_stream = out_stream = None
        try:
            in_stream = sd.InputStream(
                device=device_index,
                channels=1,
                samplerate=in_rate,
                blocksize=in_block,
                dtype="float32",
                latency="low",
                callback=lambda indata, frames, time_info, status: _feed(
                    channel, indata, frames, time_info, status
                ),
            )
            out_stream = sd.OutputStream(
                device=out_index,
                channels=out_channels,
                samplerate=out_rate,
                blocksize=out_block,
                dtype="float32",
                latency="low",
                callback=lambda outdata, frames, time_info, status: _drain(
                    channel, outdata, frames, time_info, status
                ),
            )
            channel.in_stream = in_stream
            channel.out_stream = out_stream
            in_stream.start()
            out_stream.start()
        except Exception:
            _close_stream(in_stream)
            _close_stream(out_stream)
            raise
        return channel

    def apply(
        self,
        labels: list[str],
        gains: list[float] | None = None,
        mutes: list[bool] | None = None,
    ) -> bool:
        """Start or update the native monitor; returns False when the browser must monitor."""
        with self._lock:
            labels = [str(label) for label in labels][:MAX_MICS]
            if not labels or not self.available():
                self._stop_locked()
                return False
            try:
                sd = self._module()
                host_index = _wasapi_index(sd)
                devices = _inputs(sd, host_index) if host_index is not None else []
            except Exception:
                devices = []
            resolved = self._resolve(labels, devices) if devices else None
            if resolved is None:
                self._stop_locked()
                return False
            wanted = list(zip(labels, resolved))
            current = [(channel.device_index, channel.device_name) for channel in self._channels]
            if current != [identity for _, identity in wanted] or not all(
                channel.alive for channel in self._channels
            ):
                self._stop_locked()
                for label, (index, name) in wanted:
                    try:
                        self._channels.append(self._open_channel(label, index, name))
                    except Exception:
                        logger.warning("could not start the WASAPI microphone monitor", exc_info=True)
                        self._stop_locked()
                        return False
            for position, channel in enumerate(self._channels):
                channel.label = labels[position]
                channel.gain = _gain_at(gains or [], position, channel.gain)
                channel.muted = _mute_at(mutes or [], position, channel.muted)
            self._ensure_watch_locked()
            return True

    def _ensure_watch_locked(self) -> None:
        if (
            self._watch_thread is not None
            and self._watch_thread.is_alive()
            and self._watch_stop is not None
            and not self._watch_stop.is_set()
        ):
            return
        stop_event = threading.Event()
        self._watch_stop = stop_event
        self._watch_thread = threading.Thread(
            target=self._watch, args=(stop_event,), name="singsong-wasapi-monitor", daemon=True
        )
        self._watch_thread.start()

    def _watch(self, stop_event: threading.Event) -> None:
        while not stop_event.wait(self._poll_sec):
            with self._lock:
                if stop_event.is_set() or not self._channels:
                    return
                try:
                    self._recover_locked()
                except Exception:
                    logger.debug("native mic monitor: WASAPI watchdog tick failed", exc_info=True)

    def _watchdog_tick(self) -> None:
        with self._lock:
            if self._channels:
                self._recover_locked()

    def _recover_locked(self) -> None:
        sd = self._module()
        host_index = _wasapi_index(sd)
        devices = _inputs(sd, host_index) if host_index is not None else []
        for position, channel in enumerate(list(self._channels)):
            index_name = next((name for index, name in devices if index == channel.device_index), None)
            if channel.alive and index_name == channel.device_name and _channel_active(channel):
                continue
            _close_channel(channel)
            channel.alive = False
            replacement = next((index for index, name in devices if name == channel.device_name), None)
            if replacement is None:
                continue
            try:
                fresh = self._open_channel(channel.label, replacement, channel.device_name)
            except Exception:
                logger.info("native mic monitor: could not reopen %s", channel.device_name, exc_info=True)
                continue
            fresh.gain = channel.gain
            fresh.muted = channel.muted
            self._channels[position] = fresh

    def stop(self) -> None:
        with self._lock:
            self._stop_locked()

    def latency_ms(self) -> float | None:
        """Delay of the running monitor: duplex stream latencies, or bridged buffers plus ring."""
        with self._lock:
            for channel in self._channels:
                if not channel.alive:
                    continue
                if channel.stream is not None:
                    latencies = _stream_latencies(channel.stream)
                    if latencies is not None:
                        return (latencies[0] + latencies[1]) * 1000.0
                    continue
                try:
                    input_latency = float(channel.in_stream.latency)
                    output_latency = float(channel.out_stream.latency)
                except (AttributeError, TypeError, ValueError):
                    continue
                if input_latency >= 0 and output_latency >= 0:
                    return (input_latency + output_latency + TARGET_FILL_SEC) * 1000.0
        return None

    def _stop_locked(self) -> None:
        if self._watch_stop is not None:
            self._watch_stop.set()
        self._watch_stop = None
        self._watch_thread = None
        channels, self._channels = self._channels, []
        for channel in channels:
            _close_channel(channel)

    def status(self) -> dict:
        with self._lock:
            active = bool(self._channels) and any(channel.alive for channel in self._channels)
        return {"active": active, "mode": self.mode if active else "browser"}
