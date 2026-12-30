import numpy as np
import pytest

from singsong.win_mic_monitor import TARGET_FILL_SEC, WindowsMicMonitor, _Channel, _drain, _feed


class FakeStream:
    def __init__(self, kind, **kwargs):
        self.kind = kind
        self.kwargs = kwargs
        self.callback = kwargs.get("callback")
        self.active = False
        self.closed = False
        self.started = 0
        self.latency = 0.022

    def start(self):
        self.started += 1
        self.active = True

    def stop(self):
        self.active = False

    def close(self):
        self.active = False
        self.closed = True


class FakeSD:
    """sounddevice stand-in: one WASAPI host plus two MME decoys that must be ignored."""

    def __init__(
        self,
        inputs=(("Microphone (Webcam)", 48000), ("Microphone (Logitech USB Microphone)", 44100)),
        output=("Speakers (Realtek USB Audio)", 96000),
    ):
        self.streams = []
        self.devices = [
            {"name": "Microphone (MME decoy)", "hostapi": 0, "max_input_channels": 2,
             "max_output_channels": 0, "default_samplerate": 44100.0},
            {"name": "Speakers (MME decoy)", "hostapi": 0, "max_input_channels": 0,
             "max_output_channels": 2, "default_samplerate": 44100.0},
        ]
        for name, rate in inputs:
            self.devices.append({"name": name, "hostapi": 1, "max_input_channels": 1,
                                 "max_output_channels": 0, "default_samplerate": float(rate)})
        self.devices.append({"name": output[0], "hostapi": 1, "max_input_channels": 0,
                             "max_output_channels": 2, "default_samplerate": float(output[1])})
        self.output_index = len(self.devices) - 1
        self.hostapis = [
            {"name": "MME", "default_input_device": 0, "default_output_device": 1},
            {"name": "Windows WASAPI", "default_input_device": 2, "default_output_device": self.output_index},
        ]

    def query_hostapis(self):
        return self.hostapis

    def query_devices(self, device=None):
        if device is None:
            return [dict(item) for item in self.devices]
        return dict(self.devices[device])

    def _stream(self, kind, kwargs):
        stream = FakeStream(kind, **kwargs)
        self.streams.append(stream)
        return stream

    def InputStream(self, **kwargs):
        return self._stream("in", kwargs)

    def OutputStream(self, **kwargs):
        return self._stream("out", kwargs)


def make_monitor(fake, **kwargs):
    return WindowsMicMonitor(platform="win32", sd_module=fake, poll_sec=3600, **kwargs)


def test_monitor_is_unavailable_off_windows():
    fake = FakeSD()
    monitor = WindowsMicMonitor(platform="linux", sd_module=fake, poll_sec=3600)
    assert monitor.available() is False
    assert monitor.apply(["Microphone (Webcam)"]) is False
    assert fake.streams == []


def test_monitor_needs_a_wasapi_host():
    fake = FakeSD()
    fake.hostapis = [{"name": "MME", "default_input_device": 0, "default_output_device": 1}]
    monitor = make_monitor(fake)
    assert monitor.available() is False
    assert monitor.apply(["Microphone (Webcam)"]) is False


def test_monitor_is_unavailable_when_sounddevice_cannot_enumerate():
    class BrokenSD:
        def query_hostapis(self):
            raise RuntimeError("no PortAudio")

    monitor = WindowsMicMonitor(platform="win32", sd_module=BrokenSD(), poll_sec=3600)
    assert monitor.available() is False
    assert monitor.apply(["Microphone (Logitech USB Microphone)"]) is False


def test_apply_matches_label_and_opens_streams_at_each_device_rate():
    fake = FakeSD()
    monitor = make_monitor(fake)

    assert monitor.apply(["Microphone (Logitech USB Microphone)"], [0.5], [False]) is True

    assert [stream.kind for stream in fake.streams] == ["in", "out"]
    in_stream, out_stream = fake.streams
    assert in_stream.kwargs["device"] == 3  # WASAPI input, not the MME decoys
    assert in_stream.kwargs["samplerate"] == 44100
    assert in_stream.kwargs["blocksize"] == 441
    assert in_stream.kwargs["channels"] == 1
    assert in_stream.kwargs["dtype"] == "float32"
    assert out_stream.kwargs["device"] == 4  # default WASAPI output
    assert out_stream.kwargs["samplerate"] == 96000
    assert out_stream.kwargs["blocksize"] == 960
    assert out_stream.kwargs["channels"] == 2
    assert in_stream.started == 1 and out_stream.started == 1
    assert monitor.status() == {"active": True, "mode": "wasapi"}
    monitor.stop()


def test_label_match_is_case_insensitive_and_substring_tolerant():
    fake = FakeSD(inputs=(("Microphone (2- Logitech USB Microphone)", 48000),), output=("Out", 48000))
    monitor = make_monitor(fake)

    assert monitor.apply(["microphone (2- logitech usb microphone)"]) is True
    assert monitor.apply(["Logitech USB Microphone"]) is True
    assert len(fake.streams) == 2  # same device re-used, no reopen
    monitor.stop()


def test_unknown_label_stops_streams_and_reports_browser():
    fake = FakeSD()
    monitor = make_monitor(fake)
    assert monitor.apply(["Microphone (Webcam)"]) is True
    first = list(fake.streams)

    assert monitor.apply(["Some Other Mic"]) is False
    assert all(stream.closed for stream in first)
    assert monitor.status() == {"active": False, "mode": "browser"}


def test_same_mics_update_levels_without_reopening_streams():
    fake = FakeSD(inputs=(("Microphone (Webcam)", 48000),), output=("Out", 48000))
    monitor = make_monitor(fake)
    assert monitor.apply(["Microphone (Webcam)"], [1.0], [False]) is True

    assert monitor.apply(["Microphone (Webcam)"], [0.25], [True]) is True
    assert len(fake.streams) == 2
    assert monitor._channels[0].gain == 0.25
    assert monitor._channels[0].muted is True
    monitor.stop()


def test_callbacks_apply_gain_mute_and_bridge_the_two_rates():
    fake = FakeSD(inputs=(("Microphone (Webcam)", 48000),), output=("Out", 96000))
    monitor = make_monitor(fake)
    assert monitor.apply(["Microphone (Webcam)"], [0.5], [False]) is True
    in_stream, out_stream = fake.streams

    tone = np.full((480, 1), 0.4, dtype=np.float32)
    out = np.zeros((960, 2), dtype=np.float32)
    blocks = []
    for _ in range(6):
        in_stream.callback(tone, 480, None, None)
        out_stream.callback(out, 960, None, None)
        blocks.append(out.copy())
    assert blocks[0].max() == 0.0  # first output block underruns while the ring primes
    assert np.allclose(blocks[-1], 0.2, atol=0.02)  # 0.4 * gain, both channels

    assert monitor.apply(["Microphone (Webcam)"], [0.5], [True]) is True
    for _ in range(4):
        in_stream.callback(tone, 480, None, None)
        out_stream.callback(out, 960, None, None)
    assert np.all(out == 0.0)
    monitor.stop()


def test_drain_resamples_rates_both_ways():
    up = _Channel(label="x", device_index=0, device_name="x", in_stream=None, out_stream=None,
                  ring=np.zeros(4096, dtype=np.float32), in_rate=48000, out_rate=96000)
    ramp = np.linspace(0.0, 1.0, 480, dtype=np.float32)
    _feed(up, ramp.reshape(-1, 1), 480, None, None)
    out = np.zeros((240, 1), dtype=np.float32)
    _drain(up, out, 240, None, None)
    expected = np.interp(np.arange(240) * 0.5, np.arange(480), ramp)
    assert np.allclose(out[:, 0], expected, atol=1e-4)

    down = _Channel(label="y", device_index=0, device_name="y", in_stream=None, out_stream=None,
                    ring=np.zeros(4096, dtype=np.float32), in_rate=96000, out_rate=48000)
    signal = np.linspace(0.0, 1.0, 1440, dtype=np.float32)
    for block in range(3):
        _feed(down, signal[block * 480:(block + 1) * 480].reshape(-1, 1), 480, None, None)
    out = np.zeros((480, 1), dtype=np.float32)
    _drain(down, out, 480, None, None)
    assert np.allclose(out[:, 0], signal[0:960:2], atol=1e-4)


def test_missing_microphone_silences_and_recovers_when_it_returns():
    fake = FakeSD(inputs=(("Microphone (Webcam)", 48000), ("Microphone (Logitech USB Microphone)", 48000)),
                  output=("Out", 48000))
    monitor = make_monitor(fake)
    assert monitor.apply(["Microphone (Logitech USB Microphone)"], [0.5], [False]) is True
    first_in, first_out = fake.streams
    index = monitor._channels[0].device_index

    fake.devices[index]["name"] = "Microphone (Something Else)"  # unplugged, index taken by another device
    monitor._watchdog_tick()
    assert first_in.closed and first_out.closed
    assert monitor.status() == {"active": False, "mode": "browser"}

    count = len(fake.streams)
    monitor._watchdog_tick()
    assert len(fake.streams) == count  # nothing to reopen while it stays away

    fake.devices.append({"name": "Microphone (Logitech USB Microphone)", "hostapi": 1,
                         "max_input_channels": 1, "max_output_channels": 0,
                         "default_samplerate": 48000.0})
    monitor._watchdog_tick()
    assert len(fake.streams) == count + 2
    assert monitor.status() == {"active": True, "mode": "wasapi"}
    recovered = monitor._channels[0]
    assert recovered.device_index == len(fake.devices) - 1
    assert recovered.gain == 0.5 and recovered.muted is False
    monitor.stop()


def test_stop_closes_streams_and_reports_browser():
    fake = FakeSD()
    monitor = make_monitor(fake)
    assert monitor.apply(["Microphone (Webcam)"]) is True
    monitor.stop()
    assert all(stream.closed for stream in fake.streams)
    assert monitor.status() == {"active": False, "mode": "browser"}


def test_latency_ms_adds_both_stream_latencies_and_the_ring_fill():
    fake = FakeSD()
    monitor = make_monitor(fake)
    assert monitor.latency_ms() is None

    assert monitor.apply(["Microphone (Webcam)"]) is True
    assert monitor.latency_ms() == pytest.approx((0.022 + 0.022 + TARGET_FILL_SEC) * 1000)

    monitor.stop()
    assert monitor.latency_ms() is None


class FakeDuplexStream:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.callback = kwargs.get("callback")
        self.active = False
        self.closed = False
        self.started = 0
        self.latency = (0.022, 0.027)

    def start(self):
        self.started += 1
        self.active = True

    def stop(self):
        self.active = False

    def close(self):
        self.active = False
        self.closed = True


class FakeWasapiSettings:
    def __init__(self, exclusive=False, auto_convert=False, explicit_sample_format=False):
        self.exclusive = exclusive
        self.auto_convert = auto_convert
        self.explicit_sample_format = explicit_sample_format


class DuplexFakeSD(FakeSD):
    """FakeSD plus the sounddevice duplex API used for the direct mic -> output stream."""

    WasapiSettings = FakeWasapiSettings

    def Stream(self, **kwargs):
        stream = FakeDuplexStream(**kwargs)
        self.streams.append(stream)
        return stream


def test_duplex_stream_replaces_the_bridge_when_available():
    fake = DuplexFakeSD(inputs=(("Microphone (Webcam)", 48000),), output=("Out", 96000))
    monitor = make_monitor(fake)

    assert monitor.apply(["Microphone (Webcam)"]) is True
    assert len(fake.streams) == 1
    stream = fake.streams[0]
    assert isinstance(stream, FakeDuplexStream)
    assert stream.kwargs["device"] == (2, 3)  # WASAPI input, default WASAPI output
    assert stream.kwargs["channels"] == (1, 2)
    assert stream.kwargs["samplerate"] == 96000
    assert stream.kwargs["blocksize"] == 480  # 5 ms at 96 kHz
    assert stream.kwargs["latency"] == "low"
    input_settings, output_settings = stream.kwargs["extra_settings"]
    assert input_settings.auto_convert is True and output_settings is None
    channel = monitor._channels[0]
    assert channel.stream is stream and channel.in_stream is None and channel.ring is None
    assert monitor.latency_ms() == pytest.approx(49.0)
    monitor.stop()
    assert stream.closed


def test_duplex_stream_skips_auto_convert_when_the_rates_match():
    fake = DuplexFakeSD(inputs=(("Microphone (Webcam)", 48000),), output=("Out", 48000))
    monitor = make_monitor(fake)

    assert monitor.apply(["Microphone (Webcam)"]) is True
    stream = fake.streams[0]
    assert stream.kwargs["extra_settings"] is None
    assert stream.kwargs["blocksize"] == 240  # 5 ms at 48 kHz
    assert monitor.latency_ms() == pytest.approx(49.0)
    monitor.stop()


def test_duplex_callback_applies_gain_and_mute():
    fake = DuplexFakeSD(inputs=(("Microphone (Webcam)", 48000),), output=("Out", 96000))
    monitor = make_monitor(fake)
    assert monitor.apply(["Microphone (Webcam)"], [0.5], [False]) is True
    callback = fake.streams[0].callback
    indata = np.full((480, 1), 0.4, dtype=np.float32)
    outdata = np.zeros((480, 2), dtype=np.float32)

    callback(indata, outdata, 480, None, None)
    assert np.allclose(outdata, 0.2)  # 0.4 * gain, both output channels

    assert monitor.apply(["Microphone (Webcam)"], [0.5], [True]) is True
    callback(indata, outdata, 480, None, None)
    assert np.all(outdata == 0.0)
    monitor.stop()


def test_duplex_stream_failure_falls_back_to_the_bridged_pair():
    class FailingDuplexSD(DuplexFakeSD):
        def Stream(self, **kwargs):
            raise RuntimeError("duplex not available")

    fake = FailingDuplexSD(inputs=(("Microphone (Webcam)", 48000),), output=("Out", 96000))
    monitor = make_monitor(fake)

    assert monitor.apply(["Microphone (Webcam)"]) is True
    assert [stream.kind for stream in fake.streams] == ["in", "out"]
    assert monitor._channels[0].ring is not None
    assert monitor.latency_ms() == pytest.approx((0.022 + 0.022 + TARGET_FILL_SEC) * 1000)
    monitor.stop()


def test_duplex_channel_recovers_after_its_stream_stops():
    fake = DuplexFakeSD(inputs=(("Microphone (Webcam)", 48000),), output=("Out", 96000))
    monitor = make_monitor(fake)
    assert monitor.apply(["Microphone (Webcam)"], [0.5], [False]) is True
    first = fake.streams[0]
    first.stop()

    monitor._watchdog_tick()
    assert first.closed
    assert len(fake.streams) == 2
    recovered = monitor._channels[0]
    assert recovered.stream is fake.streams[1] and fake.streams[1].active
    assert recovered.gain == 0.5
    monitor.stop()
    assert fake.streams[1].closed


def test_duplex_stream_is_closed_when_it_fails_to_start():
    class StartFailsSD(DuplexFakeSD):
        def Stream(self, **kwargs):
            stream = FakeDuplexStream(**kwargs)

            def fail():
                raise RuntimeError("device busy")

            stream.start = fail
            self.streams.append(stream)
            return stream

    fake = StartFailsSD(inputs=(("Microphone (Webcam)", 48000),), output=("Out", 96000))
    monitor = make_monitor(fake)

    assert monitor.apply(["Microphone (Webcam)"]) is True
    assert fake.streams[0].closed
    assert [stream.kind for stream in fake.streams[1:]] == ["in", "out"]
    monitor.stop()
