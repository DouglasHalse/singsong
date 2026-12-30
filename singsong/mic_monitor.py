"""Native low-latency microphone monitoring through PipeWire.

Chrome's Web Audio capture pipeline measured ~200 ms round-trip for the host-page mic
monitor on the reference laptop, against ~15 ms for the PipeWire/ALSA path itself. On a
PipeWire host the monitor is therefore routed natively: one ``pw-loopback`` per microphone
(source -> default sink) with gain and mute applied to the loopback playback node through
its ``Props`` param. The host page keeps capturing the microphones (meters, gain UI) but
stops outputting them to the speakers while the native monitor is running. If a microphone
disappears the loopback stays silent and waiting for it, instead of following the default
source (which is how WirePlumber would otherwise route it).

Chrome's audioinput labels are the PipeWire source descriptions (``node.description``);
microphones of the same model share a label and map to matching sources in node-name order.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from typing import Callable, Protocol

logger = logging.getLogger(__name__)

LOOPBACK_LATENCY_MS = 10
NODE_PREFIX = "singsong-mic"
REQUIRED_TOOLS = ("pw-loopback", "pw-dump", "pw-cli")
MAX_MICS = 2
NODE_WAIT_SEC = 1.5
GAIN_MAX = 2.0
# When a microphone disappears WirePlumber re-links a capture stream whose target is gone to
# the default source (the built-in mic) -> acoustic feedback howl. dont-fallback makes the
# stream wait for its mic instead, and linger keeps that stream alive for the mic to return.
CAPTURE_PROPS = "node.dont-fallback=true node.linger=true"


@dataclass
class _Channel:
    label: str
    source: str
    process: subprocess.Popen
    node_name: str
    gain: float = 1.0
    muted: bool = False


class MicMonitor(Protocol):
    """What the host page's /api/mics/monitor needs from a platform monitor."""

    mode: str

    def apply(
        self, labels: list[str], gains: list[float] | None = None, mutes: list[bool] | None = None
    ) -> bool: ...

    def latency_ms(self) -> float | None: ...

    def stop(self) -> None: ...


class NativeMicMonitor:
    """Owns the per-microphone pw-loopback processes on a PipeWire host."""

    mode = "pipewire"

    def __init__(
        self,
        *,
        platform: str | None = None,
        which: Callable[[str], str | None] = shutil.which,
        run: Callable[[list[str]], str] | None = None,
        popen: Callable[..., subprocess.Popen] | None = None,
    ) -> None:
        self._platform = sys.platform if platform is None else platform
        self._which = which
        self._run = run or self._default_run
        self._popen = popen or subprocess.Popen
        self._lock = threading.Lock()
        self._channels: list[_Channel] = []

    @staticmethod
    def _default_run(args: list[str]) -> str:
        result = subprocess.run(args, capture_output=True, text=True, timeout=10, check=True)
        return result.stdout

    def available(self) -> bool:
        if not self._platform.startswith("linux"):
            return False
        if any(self._which(tool) is None for tool in REQUIRED_TOOLS):
            return False
        if os.environ.get("PIPEWIRE_REMOTE"):
            return True
        runtime = os.environ.get("XDG_RUNTIME_DIR")
        if not runtime:
            return False
        try:
            return any(name.startswith("pipewire-") for name in os.listdir(runtime))
        except OSError:
            return False

    def _dump_nodes(self) -> list[dict]:
        try:
            objects = json.loads(self._run(["pw-dump"]))
        except Exception:
            return []
        if not isinstance(objects, list):
            return []
        return [obj for obj in objects if str(obj.get("type", "")).endswith("Node")]

    def _sources(self) -> list[tuple[str, str, str]]:
        """(node name, description, nick) per audio source, in node-name order."""
        sources = []
        for obj in self._dump_nodes():
            props = obj.get("info", {}).get("props", {})
            if props.get("media.class") != "Audio/Source":
                continue
            name = props.get("node.name") or ""
            if not name:
                continue
            sources.append((name, props.get("node.description") or "", props.get("node.nick") or ""))
        sources.sort(key=lambda source: source[0])
        return sources

    def _resolve(self, labels: list[str], sources: list[tuple[str, str, str]]) -> list[str] | None:
        resolved: list[str] = []
        seen: dict[str, int] = {}
        for label in labels:
            occurrence = seen.get(label, 0)
            seen[label] = occurrence + 1
            candidates = [
                name for name, description, nick in sources
                if label and (label == description or label == nick or label == name)
            ]
            if not candidates:
                candidates = [
                    name for name, description, _ in sources
                    if label and label.casefold() == description.casefold()
                ]
            if occurrence >= len(candidates):
                logger.info("native mic monitor: no PipeWire source matches %r", label)
                return None
            resolved.append(candidates[occurrence])
        return resolved

    def _output_node_ids(self) -> dict[str, int]:
        ids: dict[str, int] = {}
        for obj in self._dump_nodes():
            name = obj.get("info", {}).get("props", {}).get("node.name") or ""
            if name.startswith(f"output.{NODE_PREFIX}-"):
                ids[name] = int(obj["id"])
        return ids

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
            resolved = self._resolve(labels, self._sources())
            if resolved is None:
                self._stop_locked()
                return False
            wanted = list(zip(labels, resolved))
            if [(channel.label, channel.source) for channel in self._channels] != wanted:
                self._stop_locked()
                _kill_stale_loopbacks()
                for index, (label, source) in enumerate(wanted):
                    node = f"{NODE_PREFIX}-{index}"
                    command = [
                        self._which("pw-loopback") or "pw-loopback",
                        "-n", node,
                        "-l", str(LOOPBACK_LATENCY_MS),
                        "-i", CAPTURE_PROPS,
                        "-C", source,
                    ]
                    try:
                        process = self._popen(
                            command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
                        )
                    except OSError:
                        logger.warning("could not start the PipeWire microphone loopback", exc_info=True)
                        self._stop_locked()
                        return False
                    self._channels.append(
                        _Channel(
                            label=label,
                            source=source,
                            process=process,
                            node_name=f"output.{node}",
                        )
                    )
            self._apply_levels_locked(gains or [], mutes or [])
            if any(channel.process.poll() is not None for channel in self._channels):
                logger.info("native mic monitor: pw-loopback exited, falling back to the browser monitor")
                self._stop_locked()
                return False
            return True

    def _apply_levels_locked(self, gains: list[float], mutes: list[bool]) -> None:
        for index, channel in enumerate(self._channels):
            channel.gain = _gain_at(gains, index, channel.gain)
            channel.muted = _mute_at(mutes, index, channel.muted)
        deadline = time.monotonic() + NODE_WAIT_SEC
        ids: dict[str, int] = {}
        while True:
            ids = self._output_node_ids()
            if all(channel.node_name in ids for channel in self._channels):
                break
            if time.monotonic() >= deadline:
                break
            time.sleep(0.05)
        for channel in self._channels:
            node_id = ids.get(channel.node_name)
            if node_id is None:
                logger.info("native mic monitor: loopback node %s did not appear", channel.node_name)
                continue
            payload = json.dumps({"volume": channel.gain, "mute": channel.muted})
            try:
                self._run(["pw-cli", "set-param", str(node_id), "Props", payload])
            except Exception:
                logger.warning("native mic monitor: could not set level on %s", channel.node_name, exc_info=True)

    def set_levels(self, gains: list[float], mutes: list[bool]) -> bool:
        with self._lock:
            if not self._channels:
                return False
            self._apply_levels_locked(gains, mutes)
            return True

    def latency_ms(self) -> float | None:
        """Configured loopback latency of the running monitor (pw-loopback -l 10)."""
        with self._lock:
            if not self._channels:
                return None
        return float(LOOPBACK_LATENCY_MS)

    def stop(self) -> None:
        with self._lock:
            self._stop_locked()

    def _stop_locked(self) -> None:
        channels, self._channels = self._channels, []
        for channel in channels:
            try:
                channel.process.terminate()
            except Exception:
                pass
        for channel in channels:
            try:
                channel.process.wait(timeout=1.0)
            except Exception:
                try:
                    channel.process.kill()
                except Exception:
                    pass

    def status(self) -> dict:
        with self._lock:
            active = bool(self._channels)
        return {"active": active, "mode": self.mode if active else "browser"}


def _kill_stale_loopbacks() -> None:
    """Stop loopbacks orphaned by a sidecar that died without its shutdown hook (crash, SIGKILL).

    A fresh monitor instance cannot know them, so its DELETE would leave them running and a new
    loopback with the same node name would double the monitor. Only orphaned processes (parent
    already gone) are touched, never the loopbacks of a live sidecar.
    """
    for pid in _stale_loopback_pids():
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass


def _stale_loopback_pids(proc_root: str = "/proc") -> list[int]:
    stale: list[int] = []
    try:
        entries = os.listdir(proc_root)
    except OSError:
        return stale
    for entry in entries:
        if not entry.isdigit():
            continue
        try:
            with open(os.path.join(proc_root, entry, "cmdline"), "rb") as handle:
                args = [part.decode(errors="ignore") for part in handle.read().split(b"\0") if part]
            with open(os.path.join(proc_root, entry, "stat"), "rb") as handle:
                stat = handle.read().decode(errors="ignore")
        except OSError:
            continue
        if not args or os.path.basename(args[0]) != "pw-loopback":
            continue
        if "-n" not in args:
            continue
        position = args.index("-n")
        if position + 1 >= len(args) or not args[position + 1].startswith(f"{NODE_PREFIX}-"):
            continue
        fields = stat.rsplit(")", 1)[-1].split()
        if len(fields) >= 2 and fields[1] in ("0", "1"):
            stale.append(int(entry))
    return stale


def _gain_at(gains: list[float], index: int, fallback: float) -> float:
    if index >= len(gains):
        return fallback
    try:
        value = float(gains[index])
    except (TypeError, ValueError):
        return fallback
    if value != value:  # NaN
        return fallback
    return max(0.0, min(GAIN_MAX, value))


def _mute_at(mutes: list[bool], index: int, fallback: bool) -> bool:
    if index >= len(mutes):
        return fallback
    return bool(mutes[index])
