import json
import subprocess

import pytest

from singsong.mic_monitor import LOOPBACK_LATENCY_MS, NODE_PREFIX, NativeMicMonitor


class FakeProc:
    def __init__(self, cmd):
        self.cmd = list(cmd)
        self.alive = True
        self.terminated = 0
        self.killed = 0

    def terminate(self):
        self.terminated += 1
        self.alive = False

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self.killed += 1
        self.alive = False

    def poll(self):
        return None if self.alive else 1


def node(node_id, name, description="", media_class="Audio/Source", nick=""):
    return {
        "type": "PipeWire:Interface:Node",
        "id": node_id,
        "info": {
            "props": {
                "node.name": name,
                "node.description": description,
                "node.nick": nick,
                "media.class": media_class,
            }
        },
    }


class FakePipeWire:
    def __init__(self, sources=None, dump_error=None):
        self.sources = list(sources or [])
        self.dump_error = dump_error
        self.spawned = []
        self.level_calls = []
        self.next_id = 200

    def which(self, name):
        return f"/usr/bin/{name}"

    def popen(self, cmd, **kwargs):
        proc = FakeProc(cmd)
        self.spawned.append(proc)
        return proc

    def run(self, args):
        if args == ["pw-dump"]:
            if self.dump_error:
                raise self.dump_error
            nodes = list(self.sources)
            for proc in self.spawned:
                if proc.alive:
                    name = proc.cmd[proc.cmd.index("-n") + 1]
                    nodes.append(node(self.next_id, f"output.{name}", media_class="Stream/Output/Audio"))
                    self.next_id += 1
            return json.dumps(nodes)
        if args[:1] == ["pw-cli"]:
            self.level_calls.append(args)
            return ""
        raise AssertionError(f"unexpected command {args}")


def make_monitor(tmp_path, pipewire, platform="linux", env_ready=True):
    runtime = tmp_path / "runtime"
    runtime.mkdir(exist_ok=True)
    if env_ready:
        (runtime / "pipewire-0").write_text("")
    return NativeMicMonitor(
        platform=platform,
        which=pipewire.which,
        run=pipewire.run,
        popen=pipewire.popen,
    ), runtime


@pytest.fixture(autouse=True)
def _runtime_dir(tmp_path, monkeypatch):
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(runtime))
    monkeypatch.delenv("PIPEWIRE_REMOTE", raising=False)
    (runtime / "pipewire-0").write_text("")


LOGITECH = node(
    53,
    "alsa_input.usb-Logitech_USB_Microphone-00.mono-fallback",
    description="Logitech USB Microphone Mono",
    nick="USB Microphone",
)
BUILTIN = node(75, "alsa_input.pci-0000_00_1f.3.analog-stereo", description="Built-in Audio Analog Stereo")

RODE_A = node(60, "alsa_input.usb-Rode_NT-USB_Mini-00.mono-fallback", description="Rode NT-USB Mini Mono")
RODE_B = node(61, "alsa_input.usb-Rode_NT-USB_Mini-01.mono-fallback", description="Rode NT-USB Mini Mono")


def test_unavailable_on_windows_and_spawns_nothing(tmp_path):
    pipewire = FakePipeWire([LOGITECH])
    monitor = NativeMicMonitor(platform="win32", which=pipewire.which, run=pipewire.run, popen=pipewire.popen)
    assert monitor.available() is False
    assert monitor.apply(["Logitech USB Microphone Mono"]) is False
    assert pipewire.spawned == []


def test_unavailable_without_pipewire_tools_or_socket(tmp_path):
    pipewire = FakePipeWire([LOGITECH])
    monitor = NativeMicMonitor(
        platform="linux",
        which=lambda name: None if name == "pw-loopback" else f"/usr/bin/{name}",
        run=pipewire.run,
        popen=pipewire.popen,
    )
    assert monitor.available() is False

    monitor_no_socket = NativeMicMonitor(
        platform="linux", which=pipewire.which, run=pipewire.run, popen=pipewire.popen
    )
    (tmp_path / "runtime" / "pipewire-0").unlink()
    assert monitor_no_socket.available() is False
    (tmp_path / "runtime" / "pipewire-0").write_text("")
    assert monitor_no_socket.available() is True


def test_apply_spawns_loopback_for_matching_source_and_sets_levels(tmp_path):
    pipewire = FakePipeWire([BUILTIN, LOGITECH])
    monitor, _ = make_monitor(tmp_path, pipewire)

    assert monitor.apply(["Logitech USB Microphone Mono"], [0.5], [False]) is True

    assert len(pipewire.spawned) == 1
    assert pipewire.spawned[0].cmd == [
        "/usr/bin/pw-loopback",
        "-n",
        f"{NODE_PREFIX}-0",
        "-l",
        str(LOOPBACK_LATENCY_MS),
        "-i",
        "node.dont-fallback=true node.linger=true",
        "-C",
        "alsa_input.usb-Logitech_USB_Microphone-00.mono-fallback",
    ]
    assert pipewire.level_calls == [
        ["pw-cli", "set-param", "200", "Props", json.dumps({"volume": 0.5, "mute": False})]
    ]
    assert monitor.status() == {"active": True, "mode": "pipewire"}


def test_unknown_label_falls_back_to_browser_and_stops_existing(tmp_path):
    pipewire = FakePipeWire([LOGITECH])
    monitor, _ = make_monitor(tmp_path, pipewire)
    assert monitor.apply(["Logitech USB Microphone Mono"]) is True
    first = pipewire.spawned[0]

    assert monitor.apply(["Some Other Mic"]) is False
    assert first.terminated == 1
    assert monitor.status() == {"active": False, "mode": "browser"}
    assert len(pipewire.spawned) == 1


def test_label_match_is_case_insensitive_on_description(tmp_path):
    pipewire = FakePipeWire([LOGITECH])
    monitor, _ = make_monitor(tmp_path, pipewire)
    assert monitor.apply(["logitech usb microphone mono"]) is True
    assert pipewire.spawned[0].cmd[-1] == "alsa_input.usb-Logitech_USB_Microphone-00.mono-fallback"


def test_two_mics_with_same_label_map_to_sources_in_name_order(tmp_path):
    pipewire = FakePipeWire([RODE_B, RODE_A])
    monitor, _ = make_monitor(tmp_path, pipewire)

    assert monitor.apply(["Rode NT-USB Mini Mono", "Rode NT-USB Mini Mono"], [1.0, 0.5], [False, True]) is True

    assert [proc.cmd[-1] for proc in pipewire.spawned] == [
        "alsa_input.usb-Rode_NT-USB_Mini-00.mono-fallback",
        "alsa_input.usb-Rode_NT-USB_Mini-01.mono-fallback",
    ]
    assert [proc.cmd[proc.cmd.index("-n") + 1] for proc in pipewire.spawned] == [
        f"{NODE_PREFIX}-0",
        f"{NODE_PREFIX}-1",
    ]
    assert json.loads(pipewire.level_calls[1][-1]) == {"volume": 0.5, "mute": True}


def test_same_mics_update_levels_without_restarting(tmp_path):
    pipewire = FakePipeWire([LOGITECH, BUILTIN])
    monitor, _ = make_monitor(tmp_path, pipewire)
    assert monitor.apply(["Logitech USB Microphone Mono"], [1.0], [False]) is True
    first = pipewire.spawned[0]

    assert monitor.apply(["Logitech USB Microphone Mono"], [0.25], [True]) is True
    assert len(pipewire.spawned) == 1
    assert first.terminated == 0
    assert json.loads(pipewire.level_calls[-1][-1]) == {"volume": 0.25, "mute": True}


def test_switching_microphone_replaces_running_loopbacks(tmp_path):
    pipewire = FakePipeWire([LOGITECH, BUILTIN])
    monitor, _ = make_monitor(tmp_path, pipewire)
    monitor.apply(["Logitech USB Microphone Mono"])
    first = pipewire.spawned[0]

    assert monitor.apply(["Built-in Audio Analog Stereo"]) is True
    assert first.terminated == 1
    assert len(pipewire.spawned) == 2
    assert pipewire.spawned[1].cmd[-1] == "alsa_input.pci-0000_00_1f.3.analog-stereo"


def test_gain_is_clamped_and_invalid_values_keep_previous_level(tmp_path):
    pipewire = FakePipeWire([LOGITECH])
    monitor, _ = make_monitor(tmp_path, pipewire)
    assert monitor.apply(["Logitech USB Microphone Mono"], [5.0], [False]) is True
    assert json.loads(pipewire.level_calls[-1][-1])["volume"] == 2.0

    assert monitor.apply(["Logitech USB Microphone Mono"], [float("nan")], [False]) is True
    assert json.loads(pipewire.level_calls[-1][-1])["volume"] == 2.0


def test_set_levels_without_channels_is_a_no_op(tmp_path):
    pipewire = FakePipeWire([LOGITECH])
    monitor, _ = make_monitor(tmp_path, pipewire)
    assert monitor.set_levels([0.5], [False]) is False
    assert pipewire.level_calls == []


def test_pw_dump_failure_falls_back_to_browser(tmp_path):
    pipewire = FakePipeWire([LOGITECH], dump_error=subprocess.TimeoutExpired("pw-dump", 10))
    monitor, _ = make_monitor(tmp_path, pipewire)
    assert monitor.apply(["Logitech USB Microphone Mono"]) is False
    assert pipewire.spawned == []


def test_spawn_failure_rolls_back(tmp_path):
    pipewire = FakePipeWire([RODE_A, RODE_B])
    real_popen = pipewire.popen
    calls = {"n": 0}

    def flaky_popen(cmd, **kwargs):
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError("pw-loopback missing")
        return real_popen(cmd, **kwargs)

    pipewire.popen = flaky_popen
    monitor, _ = make_monitor(tmp_path, pipewire)
    assert monitor.apply(["Rode NT-USB Mini Mono", "Rode NT-USB Mini Mono"]) is False
    assert pipewire.spawned[0].terminated == 1
    assert monitor.status()["active"] is False


def test_loopback_that_exits_falls_back_to_browser(tmp_path):
    pipewire = FakePipeWire([LOGITECH])

    def dying_popen(cmd, **kwargs):
        proc = FakeProc(cmd)
        proc.alive = False
        pipewire.spawned.append(proc)
        return proc

    pipewire.popen = dying_popen
    monitor, _ = make_monitor(tmp_path, pipewire)
    assert monitor.apply(["Logitech USB Microphone Mono"]) is False
    assert monitor.status()["active"] is False


def test_stop_terminates_loopbacks_and_empty_apply_clears(tmp_path):
    pipewire = FakePipeWire([LOGITECH, BUILTIN])
    monitor, _ = make_monitor(tmp_path, pipewire)
    monitor.apply(["Logitech USB Microphone Mono", "Built-in Audio Analog Stereo"])
    assert len(pipewire.spawned) == 2

    monitor.stop()
    assert all(proc.terminated == 1 for proc in pipewire.spawned)
    assert monitor.status()["active"] is False

    monitor.apply(["Logitech USB Microphone Mono"])
    assert len(pipewire.spawned) == 3
    assert monitor.apply([]) is False
    assert pipewire.spawned[2].terminated == 1


def fake_proc_entry(root, pid, args, ppid):
    entry = root / str(pid)
    entry.mkdir(parents=True)
    (entry / "cmdline").write_bytes(b"\0".join(arg.encode() for arg in args) + b"\0")
    (entry / "stat").write_text(f"{pid} (pw-loopback) S {ppid} {pid} {pid} 0 -1 0")


def test_orphaned_loopbacks_from_a_dead_sidecar_are_swept(tmp_path):
    from singsong.mic_monitor import _stale_loopback_pids

    proc = tmp_path / "proc"
    loopback = ["/usr/bin/pw-loopback", "-n", "singsong-mic-0", "-l", "10", "-C", "alsa_input.x"]
    fake_proc_entry(proc, 4242, loopback, 1)
    fake_proc_entry(proc, 4243, loopback, 9001)  # parent alive: a live sidecar's loopback
    fake_proc_entry(proc, 4244, ["/usr/bin/pw-loopback", "-n", "other", "-C", "alsa_input.x"], 1)
    fake_proc_entry(proc, 4245, ["/usr/bin/pw-play", "/tmp/tone.wav"], 1)

    assert _stale_loopback_pids(str(proc)) == [4242]
    assert _stale_loopback_pids(str(tmp_path / "missing")) == []


def test_apply_sweeps_orphaned_loopbacks_before_spawning(tmp_path, monkeypatch):
    import signal

    from singsong import mic_monitor as module

    killed = []
    monkeypatch.setattr(module, "_stale_loopback_pids", lambda: [999999])
    monkeypatch.setattr(module.os, "kill", lambda pid, sig: killed.append((pid, sig)))
    pipewire = FakePipeWire([LOGITECH])
    monitor, _ = make_monitor(tmp_path, pipewire)

    assert monitor.apply(["Logitech USB Microphone Mono"]) is True
    assert killed == [(999999, signal.SIGTERM)]
    assert len(pipewire.spawned) == 1


def test_latency_ms_reports_the_loopback_latency_while_running(tmp_path):
    pipewire = FakePipeWire([LOGITECH])
    monitor, _ = make_monitor(tmp_path, pipewire)
    assert monitor.latency_ms() is None

    assert monitor.apply(["Logitech USB Microphone Mono"]) is True
    assert monitor.latency_ms() == float(LOOPBACK_LATENCY_MS)

    monitor.stop()
    assert monitor.latency_ms() is None
