from fastapi.testclient import TestClient
import asyncio
import json
import socket
import time
import urllib.error
import urllib.request

import pytest

from singsong import __version__
from singsong.app import create_app
from singsong.config import Settings
from singsong.events import EventHub
from singsong.firewall import firewall_command
from singsong.models import (
    LyricLine,
    LyricsDoc,
    Phase,
    Playback,
    SearchResult,
    Tier,
)
from singsong.room import RoomStore
from singsong.setup import SetupStore
from singsong.support import ShellContext, YOUTUBE_SIGNIN_URL
from singsong.youtube import YouTubeError
from singsong.ytmusic import YouTubeMusicError


class FakePrep:
    def __init__(self):
        self.kicks = 0

    def kick(self):
        self.kicks += 1


class FakeYouTube:
    def __init__(self, fail=False):
        self.fail = fail
        self.queries = []

    def search(self, query, limit=8):
        self.queries.append(query)
        if self.fail:
            raise YouTubeError("search blocked")
        return [
            SearchResult(
                video_id="origAAAAAAA",
                title="Creep",
                channel="Radiohead",
                duration_sec=239,
                thumbnail_url="https://i.ytimg.com/vi/origAAAAAAA/mqdefault.jpg",
            )
        ]

    def lookup(self, video_id):
        self.queries.append(("lookup", video_id))
        if self.fail:
            raise YouTubeError("lookup blocked")
        return SearchResult(
            video_id=video_id,
            title="Creep",
            channel="Radiohead",
            duration_sec=239,
            thumbnail_url=f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg",
        )


class FakeYouTubeMusic:
    def __init__(self, rows=None, fail=False):
        self.rows = list(rows or [])
        self.fail = fail
        self.queries = []

    def search_songs(self, query, limit=8):
        self.queries.append(query)
        if self.fail:
            raise YouTubeMusicError("music search blocked")
        return self.rows[:limit]


class FakeRemoverStatus:
    def __init__(self, available=True, reason=None, llm=False, asr=None):
        self.available = available
        self.reason = reason
        self.llm = llm
        # An available remover stands in with its speech runtime installed unless a test says not.
        self.asr = bool(available) if asr is None else asr


class FakeRemover:
    def __init__(self, available=True, reason=None, llm=False, asr=None):
        self.status_value = FakeRemoverStatus(
            available=available, reason=reason, llm=llm, asr=asr
        )
        self.generate_calls = []
        self.refreshed = 0

    def status(self):
        return self.status_value

    def refresh(self):
        self.refreshed += 1


class FakeInstaller:
    def __init__(self, installable=True, status=None):
        self.installable_value = installable
        self.status_value = status or {
            "state": "idle",
            "percent": 0,
            "stage": "",
            "error": None,
        }
        self.starts = []
        self.speech_only_starts = []
        self.synced = 0

    def sync_sources(self):
        self.synced += 1
        return False

    def installable(self):
        return self.installable_value

    def status(self):
        return dict(self.status_value)

    def start(self, on_done=None, *, speech_only=False):
        self.starts.append(on_done)
        self.speech_only_starts.append(speech_only)
        self.status_value = {
            "state": "installing",
            "percent": 5,
            "stage": "Starting…",
            "error": None,
        }
        return True

    def generate(self, item, *, lyrics_known, on_progress=None):
        raise AssertionError("generate should not run in app tests")


class FakeFirewall:
    def __init__(self):
        self.calls = []

    def __call__(self, port):
        self.calls.append(port)
        return True


class FakeFirewallInfo:
    def __init__(self):
        self.calls = []

    def __call__(self, port):
        self.calls.append(port)
        return {
            "platform": "win32",
            "backend": "netsh",
            "active": True,
            "allowed": None,
            "command": " ".join(firewall_command(port)),
            "auto": True,
            "guidance": "Windows asks for permission with a UAC prompt.",
        }


class FakeFolderOpener:
    def __init__(self):
        self.paths = []

    def __call__(self, path):
        self.paths.append(path)


class FakeAutostart:
    def __init__(self, supported=True, enabled=False):
        self.supported = supported
        self.enabled = enabled
        self.calls = []

    def state(self):
        return {"supported": self.supported, "enabled": self.enabled}

    def enable(self):
        self.calls.append("enable")
        if not self.supported:
            raise ValueError("Start at login is only available in the installed desktop app.")
        self.enabled = True

    def disable(self):
        self.calls.append("disable")
        if not self.supported:
            raise ValueError("Start at login is only available in the installed desktop app.")
        self.enabled = False


def song_json(video_id, title="Creep", artist="Radiohead"):
    return {
        "video_id": video_id,
        "title": title,
        "artist": artist,
        "duration_sec": 200,
        "thumbnail_url": f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg",
    }


def music_song(video_id, title, channel, duration):
    return SearchResult(
        video_id=video_id,
        title=title,
        channel=channel,
        duration_sec=duration,
        thumbnail_url=f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg",
        kind="song",
    )


def make_app(
    tmp_path,
    *,
    fail_search=False,
    seed_host="192.168.1.50",
    remover=None,
    install_runtime=False,
    shell=None,
    autostart=None,
    folder_opener=None,
    youtube_signin_opener=None,
    youtube_verify=None,
    youtube_window_closer=None,
    ytmusic=None,
    lyrics_levels=None,
    mic_monitor=None,
):
    ids = iter([f"s{i}" for i in range(1, 30)])
    store = RoomStore(
        tmp_path / "state.json",
        room_code="ABCD",
        id_factory=lambda: next(ids),
    )
    setup = SetupStore(tmp_path / "config.json")
    if seed_host:
        setup.update(advertise_host=seed_host)
    prep = FakePrep()
    youtube = FakeYouTube(fail=fail_search)
    ytmusic = ytmusic or FakeYouTubeMusic()
    firewall = FakeFirewall()
    firewall_info = FakeFirewallInfo()
    settings = Settings(data_dir=tmp_path, port=8765)
    if remover is None:
        remover = FakeRemover()
    app = create_app(
        settings,
        store=store,
        hub=EventHub(),
        prep=prep,
        youtube=youtube,
        ytmusic=ytmusic,
        setup_store=setup,
        firewall_requester=firewall,
        firewall_info=firewall_info,
        remover=remover,
        remover_installer=FakeInstaller(),
        shell=shell,
        autostart=autostart,
        folder_opener=folder_opener,
        youtube_signin_opener=youtube_signin_opener,
        youtube_verify=youtube_verify,
        youtube_window_closer=youtube_window_closer,
        lyrics_levels=lyrics_levels,
        mic_monitor=mic_monitor,
    )
    return app, prep, youtube, store, setup, firewall


def test_health_endpoint_reports_app_and_setup_state(tmp_path):
    app, *rest = make_app(tmp_path)
    with TestClient(app) as client:
        response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {
        "app": "singsong",
        "server_version": __version__,
        "setup_complete": False,
        "setup_needed": True,
    }


class FakeMicMonitor:
    def __init__(self, active=True, mode="pipewire", latency=20.0):
        self.active = active
        self.mode = mode
        self.latency = latency
        self.calls = []
        self.stops = 0

    def apply(self, labels, gains=None, mutes=None):
        self.calls.append((list(labels), list(gains or []), list(mutes or [])))
        return self.active

    def latency_ms(self):
        return self.latency

    def stop(self):
        self.stops += 1


def test_mic_monitor_endpoint_reports_pipewire_mode_and_levels(tmp_path):
    monitor = FakeMicMonitor()
    app, *rest = make_app(tmp_path, mic_monitor=monitor)
    with TestClient(app) as client:
        response = client.post(
            "/api/mics/monitor",
            json={
                "mics": [{"label": "Logitech USB Microphone Mono"}],
                "gains": [0.5],
                "mutes": [True],
            },
        )
        assert response.status_code == 200
        assert response.json() == {"mode": "pipewire", "latency_ms": 20.0}
        assert monitor.calls == [(["Logitech USB Microphone Mono"], [0.5], [True])]

        cleared = client.delete("/api/mics/monitor")
        assert cleared.json() == {"mode": "browser", "latency_ms": None}
        assert monitor.stops == 1
    assert monitor.stops == 2


def test_mic_monitor_endpoint_falls_back_to_browser_mode(tmp_path):
    monitor = FakeMicMonitor(active=False)
    app, *rest = make_app(tmp_path, mic_monitor=monitor)
    with TestClient(app) as client:
        response = client.post("/api/mics/monitor", json={"mics": [{"label": "Unknown"}]})
    assert response.json() == {"mode": "browser", "latency_ms": None}


def test_mic_monitor_endpoint_reports_the_monitor_mode(tmp_path):
    app, *rest = make_app(tmp_path, mic_monitor=FakeMicMonitor(mode="wasapi", latency=64.0))
    with TestClient(app) as client:
        response = client.post("/api/mics/monitor", json={"mics": [{"label": "Mic"}]})
    assert response.json() == {"mode": "wasapi", "latency_ms": 64.0}


def test_mic_monitor_endpoint_rejects_more_than_two_mics(tmp_path):
    app, *rest = make_app(tmp_path, mic_monitor=FakeMicMonitor())
    with TestClient(app) as client:
        response = client.post(
            "/api/mics/monitor",
            json={"mics": [{"label": "a"}, {"label": "b"}, {"label": "c"}]},
        )
    assert response.status_code == 422


def test_room_endpoint_has_qr_svg_and_guest_url(tmp_path):
    app, *rest = make_app(tmp_path)
    with TestClient(app) as client:
        response = client.get("/api/room")
    assert response.status_code == 200
    body = response.json()
    assert body["room_code"] == "ABCD"
    assert body["guest_url"] == "http://192.168.1.50:8765/?room=ABCD"
    assert body["qr_svg"].lstrip().startswith("<svg")
    assert body["state"]["room_code"] == "ABCD"
    assert body["setup_complete"] is False
    assert body["setup_needed"] is True
    assert body["server_version"] == __version__
    assert body["mic_device_ids"] == []


def test_setup_endpoint_returns_defaults_and_join_info(tmp_path):
    app, *rest = make_app(tmp_path)
    with TestClient(app) as client:
        response = client.get("/api/setup")
    assert response.status_code == 200
    body = response.json()
    assert body["config"]["setup_complete"] is False
    assert body["missing"] == ["youtube", "microphones", "network"]
    assert body["setup_needed"] is True
    assert body["room_code"] == "ABCD"
    assert body["guest_url"] == "http://192.168.1.50:8765/?room=ABCD"
    assert body["qr_svg"].lstrip().startswith("<svg")
    assert isinstance(body["detected_ip"], str)
    assert isinstance(body["candidate_ips"], list) and body["candidate_ips"]


def test_setup_needed_clears_on_complete_and_returns_when_a_step_is_missing(tmp_path):
    app, *rest = make_app(tmp_path)
    with TestClient(app) as client:
        client.patch(
            "/api/setup",
            json={
                "youtube_confirmed": True,
                "mic_device_ids": ["mic-1"],
                "network_confirmed": True,
            },
        )
        assert client.get("/api/setup").json()["setup_needed"] is True
        done = client.post("/api/setup/complete")
        assert done.status_code == 200
        assert done.json()["setup_needed"] is False
        assert client.get("/api/health").json()["setup_needed"] is False
        assert client.get("/api/room").json()["setup_needed"] is False

        changed = client.patch("/api/setup", json={"advertise_host": "10.0.0.9"})
        assert changed.status_code == 200
        assert changed.json()["config"]["network_confirmed"] is False
        assert changed.json()["setup_needed"] is True
        assert client.get("/api/room").json()["setup_needed"] is True


def test_patch_setup_persists_and_changes_guest_url(tmp_path):
    app, *rest = make_app(tmp_path)
    with TestClient(app) as client:
        response = client.patch(
            "/api/setup",
            json={
                "youtube_confirmed": True,
                "network_confirmed": True,
                "mic_device_ids": ["mic-1", "mic-2"],
                "advertise_host": "10.0.0.7",
            },
        )
        assert response.status_code == 200
        body = response.json()
        assert body["guest_url"] == "http://10.0.0.7:8765/?room=ABCD"
        assert body["display_url"] == "http://10.0.0.7:8765/display?room=ABCD"
        assert body["config"]["mic_device_ids"] == ["mic-1", "mic-2"]
        assert body["missing"] == []

        auto = client.patch("/api/setup", json={"advertise_host": None})
        assert auto.status_code == 200
        assert auto.json()["config"]["advertise_host"] is None
        assert auto.json()["config"]["network_confirmed"] is False
        assert auto.json()["missing"] == ["network"]
        assert auto.json()["guest_url"].startswith("http://")
        assert auto.json()["display_url"].startswith("http://")
        assert auto.json()["display_url"].endswith("/display?room=ABCD")
    assert SetupStore(tmp_path / "config.json").config.advertise_host is None


def test_patch_setup_rejects_more_than_two_mics(tmp_path):
    app, *rest = make_app(tmp_path)
    with TestClient(app) as client:
        response = client.patch(
            "/api/setup",
            json={"mic_device_ids": ["a", "b", "c"]},
        )
    assert response.status_code == 422


def test_complete_requires_steps_then_updates_health(tmp_path):
    app, *rest = make_app(tmp_path)
    with TestClient(app) as client:
        blocked = client.post("/api/setup/complete")
        assert blocked.status_code == 409
        assert blocked.json()["detail"]["missing"] == ["youtube", "microphones", "network"]

        client.patch(
            "/api/setup",
            json={
                "youtube_confirmed": True,
                "mic_device_ids": ["mic-1"],
                "network_confirmed": True,
            },
        )
        done = client.post("/api/setup/complete")
        assert done.status_code == 200
        assert done.json()["config"]["setup_complete"] is True
        assert client.get("/api/health").json()["setup_complete"] is True


def test_firewall_endpoint_calls_requester(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        response = client.post("/api/setup/firewall")
    assert response.status_code == 200
    body = response.json()
    assert body["started"] is True
    assert "netsh" in body["command"] and "localport=8765" in body["command"]
    assert body["backend"] == "netsh"
    assert firewall.calls == [8765]


def test_setup_payload_includes_platform_firewall_info(tmp_path):
    store = RoomStore(tmp_path / "state.json", room_code="ABCD")
    setup = SetupStore(tmp_path / "config.json")
    linux_info = {
        "platform": "linux",
        "backend": "ufw",
        "active": True,
        "allowed": False,
        "command": "sudo ufw allow 8765/tcp",
        "auto": True,
        "guidance": "ufw is active and does not allow TCP 8765 yet.",
    }
    calls = []

    def info(port):
        calls.append(port)
        return linux_info

    def requester(port):
        calls.append(("request", port))
        return True

    app = create_app(
        Settings(data_dir=tmp_path, port=8765),
        store=store,
        hub=EventHub(),
        prep=FakePrep(),
        youtube=FakeYouTube(),
        setup_store=setup,
        firewall_requester=requester,
        firewall_info=info,
    )
    with TestClient(app) as client:
        setup_body = client.get("/api/setup").json()
        firewall_body = client.post("/api/setup/firewall").json()
    assert setup_body["firewall"] == linux_info
    assert firewall_body["started"] is True
    assert firewall_body["backend"] == "ufw"
    assert firewall_body["command"] == "sudo ufw allow 8765/tcp"
    assert firewall_body["guidance"] == linux_info["guidance"]
    assert ("request", 8765) in calls


def test_setup_and_host_endpoints_are_local_only(tmp_path):
    app, *rest = make_app(tmp_path)
    with TestClient(app, client=("192.168.1.20", 50000)) as remote:
        assert remote.get("/api/setup").status_code == 403
        assert remote.patch("/api/setup", json={"youtube_confirmed": True}).status_code == 403
        assert remote.post("/api/setup/complete").status_code == 403
        assert remote.post("/api/setup/firewall").status_code == 403
        assert remote.post("/api/llm/test", json={}).status_code == 403
        assert remote.post("/api/host/advance?room=ABCD").status_code == 403
        assert remote.post("/api/host/previous?room=ABCD").status_code == 403
        assert remote.post("/api/host/transport/ack?room=ABCD", json={"id": 1}).status_code == 403
        assert remote.post("/api/host/backing?room=ABCD&source=instrumental").status_code == 403
        assert remote.post("/api/host/fallback?room=ABCD").status_code == 403
        assert remote.delete("/api/host/queue/anything?room=ABCD").status_code == 403
        assert remote.get("/api/room").status_code == 403
        assert remote.get("/api/state", params={"room": "ABCD"}).status_code == 403
        assert remote.get("/host").status_code == 403
        assert remote.get("/api/app").status_code == 403
        assert remote.post("/api/support/open-folder", json={"kind": "data"}).status_code == 403
        assert remote.post("/api/support/clear-cache", json={"kind": "audio"}).status_code == 403
        assert remote.post("/api/support/autostart", json={"enabled": True}).status_code == 403
        assert remote.get("/api/support/diagnostics").status_code == 403
        assert remote.post("/api/app/quit").status_code == 403
        assert remote.get("/api/search", params={"room": "ABCD", "q": "Creep"}).status_code == 200
    with TestClient(app) as local:
        assert local.get("/start").status_code == 404


def test_queue_add_promotes_first_queues_second_and_kicks_prep(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        baseline = prep.kicks
        first = client.post(
            "/api/queue",
            json={"room": "ABCD", "song": song_json("origAAAAAAA")},
        )
        assert first.status_code == 201
        body = first.json()
        assert body["now_playing"]["video_id"] == "origAAAAAAA"
        assert body["queue"] == []
        assert prep.kicks == baseline + 1

        second = client.post(
            "/api/queue",
            json={"room": "ABCD", "song": song_json("origBBBBBBB", title="Other")},
        )
        assert second.status_code == 201
        assert [item["video_id"] for item in second.json()["queue"]] == ["origBBBBBBB"]
        assert prep.kicks == baseline + 2

        duplicate = client.post(
            "/api/queue",
            json={"room": "ABCD", "song": song_json("origAAAAAAA")},
        )
        assert duplicate.status_code == 409


def test_remove_queued_only(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        first = client.post(
            "/api/queue", json={"room": "ABCD", "song": song_json("origAAAAAAA")}
        ).json()
        second = client.post(
            "/api/queue",
            json={"room": "ABCD", "song": song_json("origBBBBBBB", title="Other")},
        ).json()
        waiting_id = second["queue"][0]["id"]
        current_id = first["now_playing"]["id"]

        removed = client.delete(f"/api/queue/{waiting_id}?room=ABCD")
        assert removed.status_code == 200 and removed.json()["queue"] == []
        missing = client.delete(f"/api/queue/{current_id}?room=ABCD")
        assert missing.status_code == 404


def test_advance_promotes_next_and_kicks(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        client.post("/api/queue", json={"room": "ABCD", "song": song_json("origAAAAAAA")})
        client.post(
            "/api/queue",
            json={"room": "ABCD", "song": song_json("origBBBBBBB", title="Other")},
        )
        before = prep.kicks
        response = client.post("/api/host/advance?room=ABCD")
        assert response.status_code == 200
        body = response.json()
        assert body["now_playing"]["video_id"] == "origBBBBBBB"
        assert body["queue"] == []
        assert prep.kicks == before + 1


def test_host_previous_replays_last_played_song_and_keeps_guest_payloads_lean(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        first = client.post(
            "/api/queue",
            json={"room": "ABCD", "singer": "Alex", "song": song_json("origAAAAAAA")},
        ).json()
        assert "played" not in first
        client.post(
            "/api/queue",
            json={"room": "ABCD", "singer": "Jordan", "song": song_json("origBBBBBBB", title="Other")},
        )
        client.post(
            "/api/queue",
            json={"room": "ABCD", "song": song_json("origCCCCCCC", title="Third")},
        )
        store.update_song(
            first["now_playing"]["id"],
            phase=Phase.READY,
            tier=Tier.VOCAL_SYNCED,
            playback=Playback.ORIGINAL,
            lyrics=LyricsDoc(
                source="test",
                synced=True,
                lines=[LyricLine(start_sec=1.0, text="hello")],
            ),
        )
        client.post("/api/host/advance?room=ABCD")
        client.post("/api/host/advance?room=ABCD")
        before = prep.kicks
        response = client.post("/api/host/previous?room=ABCD")
        assert response.status_code == 200
        body = response.json()
        assert body["went_back"] is True
        assert body["now_playing"]["video_id"] == "origBBBBBBB"
        assert [item["video_id"] for item in body["queue"]] == ["origCCCCCCC"]
        assert [item["video_id"] for item in body["played"]] == ["origAAAAAAA"]
        assert [entry["video_id"] for entry in body["history"]] == ["origAAAAAAA"]
        assert prep.kicks == before + 1

        older = client.post("/api/host/previous?room=ABCD").json()
        assert older["went_back"] is True
        assert older["now_playing"]["video_id"] == "origAAAAAAA"
        assert older["now_playing"]["lyrics"]["lines"][0]["text"] == "hello"
        assert [item["video_id"] for item in older["queue"]] == ["origBBBBBBB", "origCCCCCCC"]


def test_host_previous_without_history_is_a_noop(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        added = client.post(
            "/api/queue", json={"room": "ABCD", "song": song_json("origAAAAAAA")}
        ).json()
        before = prep.kicks
        body = client.post("/api/host/previous?room=ABCD").json()
        assert body["went_back"] is False
        assert body["now_playing"]["id"] == added["now_playing"]["id"]
        assert body["played"] == []
        assert prep.kicks == before
        assert client.post("/api/host/previous?room=NOPE").status_code == 403


def test_guest_playing_flag_flips_only_when_play_pause_changes(tmp_path):
    ids = iter([f"s{i}" for i in range(1, 10)])
    store = RoomStore(
        tmp_path / "state.json", room_code="ABCD", id_factory=lambda: next(ids)
    )
    hub = EventHub()
    app = create_app(
        Settings(data_dir=tmp_path, port=8765),
        store=store,
        hub=hub,
        prep=FakePrep(),
        youtube=FakeYouTube(),
        setup_store=SetupStore(tmp_path / "config.json"),
        firewall_requester=FakeFirewall(),
        firewall_info=FakeFirewallInfo(),
    )
    queue = hub.subscribe()

    def drain():
        messages = []
        while True:
            try:
                messages.append(json.loads(queue.get_nowait()))
            except asyncio.QueueEmpty:
                return messages

    with TestClient(app) as client:
        added = client.post(
            "/api/queue", json={"room": "ABCD", "song": song_json("origAAAAAAA")}
        ).json()
        assert added["playing"] is False
        song_id = added["now_playing"]["id"]
        drain()

        client.post(
            "/api/host/playback?room=ABCD",
            json={"song_id": song_id, "playing": True, "position_sec": 1.5},
        )
        assert [message["playing"] for message in drain()] == [True]
        # Heartbeat ticks with the same play state do not spam guests.
        client.post(
            "/api/host/playback?room=ABCD",
            json={"song_id": song_id, "playing": True, "position_sec": 1.75},
        )
        assert drain() == []
        client.post(
            "/api/host/playback?room=ABCD",
            json={"song_id": song_id, "playing": False, "position_sec": 2.0},
        )
        assert [message["playing"] for message in drain()] == [False]
        client.post(
            "/api/host/playback?room=ABCD",
            json={"song_id": song_id, "playing": False, "position_sec": 2.25},
        )
        assert drain() == []
        # A report for another song leaves the guest now card stopped.
        client.post(
            "/api/host/playback?room=ABCD",
            json={"song_id": "other", "playing": True, "position_sec": 3.0},
        )
        assert drain() == []
        queued = client.post(
            "/api/queue", json={"room": "ABCD", "song": song_json("origBBBBBBB", title="Other")}
        ).json()
        assert queued["playing"] is False


def test_fallback_switches_instrumental_to_original(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        added = client.post(
            "/api/queue", json={"room": "ABCD", "song": song_json("origAAAAAAA")}
        ).json()
        now_id = added["now_playing"]["id"]
        store.update_song(
            now_id,
            phase=Phase.READY,
            tier=Tier.INSTRUMENTAL_VERIFIED,
            playback=Playback.INSTRUMENTAL,
            instrumental_video_id="instBBBBBBB",
            shift_sec=4.2,
            lyrics=LyricsDoc(
                source="test",
                synced=True,
                lines=[LyricLine(start_sec=1.0, text="hello")],
            ),
        )
        response = client.post("/api/host/fallback?room=ABCD")
        assert response.status_code == 200
        now = response.json()["now_playing"]
        assert now["playback"] == "original"
        assert now["instrumental_video_id"] is None
        assert now["shift_sec"] == 0
        assert now["alignment"] is None
        assert now["tier"] == "vocal_synced"
        assert now["lyrics"]["synced"] is True
        assert now["skip_suggested"] is False
        assert now["note"] == "Using the original video."


def test_fallback_without_now_playing_is_rejected(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        response = client.post("/api/host/fallback?room=ABCD")
        assert response.status_code == 409
        backing = client.post(
            "/api/host/backing", params={"room": "ABCD", "source": "instrumental"}
        )
        assert backing.status_code == 409


def test_host_backing_toggles_between_original_and_instrumental(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        added = client.post(
            "/api/queue", json={"room": "ABCD", "song": song_json("origAAAAAAA")}
        ).json()
        now_id = added["now_playing"]["id"]
        store.update_song(
            now_id,
            phase=Phase.READY,
            tier=Tier.INSTRUMENTAL_VERIFIED,
            playback=Playback.INSTRUMENTAL,
            instrumental_video_id="instBBBBBBB",
            shift_sec=4.2,
            lyrics=LyricsDoc(
                source="test",
                synced=True,
                lines=[LyricLine(start_sec=1.0, text="hello")],
            ),
        )
        original = client.post(
            "/api/host/backing", params={"room": "ABCD", "source": "original"}
        )
        assert original.status_code == 200
        now = original.json()["now_playing"]
        assert now["playback"] == "original"
        assert now["tier"] == "vocal_synced"
        assert now["instrumental_video_id"] is None
        assert now["shift_sec"] == 0
        assert now["backing"]["playback"] == "instrumental"
        assert now["backing"]["instrumental_video_id"] == "instBBBBBBB"

        restored = client.post(
            "/api/host/backing", params={"room": "ABCD", "source": "instrumental"}
        )
        assert restored.status_code == 200
        now = restored.json()["now_playing"]
        assert now["playback"] == "instrumental"
        assert now["tier"] == "instrumental_verified"
        assert now["instrumental_video_id"] == "instBBBBBBB"
        assert now["shift_sec"] == 4.2
        assert now["note"] is None


def test_host_backing_restores_generated_audio(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        added = client.post(
            "/api/queue", json={"room": "ABCD", "song": song_json("origAAAAAAA")}
        ).json()
        now_id = added["now_playing"]["id"]
        store.update_song(
            now_id,
            phase=Phase.READY,
            tier=Tier.INSTRUMENTAL_GENERATED,
            playback=Playback.GENERATED,
            instrumental_audio="/media/backing/origAAAAAAA.mp3",
            lyrics=LyricsDoc(
                source="neural-karaoke",
                synced=True,
                lines=[LyricLine(start_sec=1.0, text="hello")],
            ),
        )
        client.post("/api/host/backing", params={"room": "ABCD", "source": "original"})
        restored = client.post(
            "/api/host/backing", params={"room": "ABCD", "source": "instrumental"}
        )
        assert restored.status_code == 200
        now = restored.json()["now_playing"]
        assert now["playback"] == "generated"
        assert now["tier"] == "instrumental_generated"
        assert now["instrumental_audio"] == "/media/backing/origAAAAAAA.mp3"
        assert now["lyrics"]["synced"] is True


def test_host_backing_without_an_instrumental_is_rejected(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        added = client.post(
            "/api/queue", json={"room": "ABCD", "song": song_json("origAAAAAAA")}
        ).json()
        store.update_song(
            added["now_playing"]["id"],
            phase=Phase.READY,
            tier=Tier.VOCAL_SYNCED,
            playback=Playback.ORIGINAL,
            lyrics=LyricsDoc(
                source="test",
                synced=True,
                lines=[LyricLine(start_sec=1.0, text="hello")],
            ),
        )
        response = client.post(
            "/api/host/backing", params={"room": "ABCD", "source": "instrumental"}
        )
        assert response.status_code == 409
        assert "instrumental backing" in response.json()["detail"]


def test_search_uses_gateway(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        response = client.get("/api/search", params={"room": "ABCD", "q": "Creep"})
    assert response.status_code == 200
    results = response.json()["results"]
    assert results[0]["video_id"] == "origAAAAAAA"
    assert youtube.queries == ["Creep"]


def test_search_short_query_is_rejected(tmp_path):
    app, *rest = make_app(tmp_path)
    with TestClient(app) as client:
        response = client.get("/api/search", params={"room": "ABCD", "q": "x"})
    assert response.status_code == 422


def test_search_reuses_recent_results_for_same_query(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        first = client.get("/api/search", params={"room": "ABCD", "q": "Creep"})
        second = client.get("/api/search", params={"room": "ABCD", "q": "  creep "})
        other = client.get("/api/search", params={"room": "ABCD", "q": "Other"})
    assert first.status_code == 200 and second.status_code == 200 and other.status_code == 200
    assert first.json() == second.json()
    assert youtube.queries == ["Creep", "Other"]


def test_search_timeout_returns_504(tmp_path, monkeypatch):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)

    def slow_search(query, limit=8):
        time.sleep(0.3)
        return []

    youtube.search = slow_search
    monkeypatch.setattr("singsong.app.SEARCH_TIMEOUT_SEC", 0.05)
    with TestClient(app) as client:
        response = client.get("/api/search", params={"room": "ABCD", "q": "Creep"})
    assert response.status_code == 504
    assert "timed out" in response.json()["detail"].lower()


def test_pages_use_versioned_assets_and_no_store(tmp_path):
    app, *rest = make_app(tmp_path)
    with TestClient(app) as client:
        for path in ("/", "/host", "/display"):
            response = client.get(path)
            assert response.status_code == 200
            assert f"/static/{__version__}/" in response.text
            assert response.headers["cache-control"] == "no-store"
        assert client.get("/start").status_code == 404
        assert client.get(f"/static/{__version__}/js/guest.js").status_code == 200
        assert client.get(f"/static/{__version__}/cast/display-core.js").status_code == 200
        assert client.get("/static/js/guest.js").status_code == 200


def test_app_endpoint_reports_versions_paths_and_shell_context(tmp_path):
    shell = ShellContext(
        app_exe="C:/Apps/SingSong/SingSong.exe",
        chrome_path="C:/Chrome/chrome.exe",
        chrome_profile="C:/Data/chrome-profile",
        chrome_note="snap note",
    )
    autostart = FakeAutostart(supported=True, enabled=False)
    app, *rest = make_app(tmp_path, shell=shell, autostart=autostart)
    with TestClient(app) as client:
        response = client.get("/api/app")
    assert response.status_code == 200
    body = response.json()
    assert body["app_version"] == __version__
    assert body["platform"] in {"Windows", "Linux", "macOS"}
    assert "os_name" in body
    assert body["desktop_shell"] is True
    assert body["data_dir"] == str(tmp_path.resolve())
    assert body["logs_dir"] == str((tmp_path / "logs").resolve())
    assert body["chrome_path"] == "C:/Chrome/chrome.exe"
    assert body["chrome_note"] == "snap note"
    assert body["chrome_profile"] == "C:/Data/chrome-profile"
    assert body["autostart"] == {"supported": True, "enabled": False}
    assert body["caches"] == {"audio": 0, "prep": 0}


def test_app_endpoint_reports_cache_sizes_and_clearing_resets_them(tmp_path):
    app, *rest = make_app(tmp_path)
    audio = tmp_path / "audio_cache"
    prep = tmp_path / "prep_cache"
    audio.mkdir()
    (audio / "clip.webm").write_bytes(b"x" * 1536)
    (prep / "nested").mkdir(parents=True)
    (prep / "nested" / "entry.json").write_bytes(b"y" * 100)
    with TestClient(app) as client:
        assert client.get("/api/app").json()["caches"] == {"audio": 1536, "prep": 100}
        cleared = client.post("/api/support/clear-cache", json={"kind": "prep"})
        assert cleared.status_code == 200
        assert client.get("/api/app").json()["caches"] == {"audio": 1536, "prep": 0}


def test_app_endpoint_source_run_has_no_shell_context(tmp_path):
    app, *rest = make_app(tmp_path)
    with TestClient(app) as client:
        body = client.get("/api/app").json()
    assert body["desktop_shell"] is False
    assert body["chrome_path"] is None
    assert body["chrome_note"] is None
    assert body["chrome_profile"] is None
    assert body["autostart"] == {"supported": False, "enabled": False}


def test_support_open_folder_calls_opener_and_validates_kind(tmp_path):
    opener = FakeFolderOpener()
    app, *rest = make_app(tmp_path, folder_opener=opener)
    with TestClient(app) as client:
        data = client.post("/api/support/open-folder", json={"kind": "data"})
        assert data.status_code == 200
        assert data.json() == {"ok": True}
        assert opener.paths == [tmp_path]
        logs = client.post("/api/support/open-folder", json={"kind": "logs"})
        assert logs.status_code == 200
        assert opener.paths == [tmp_path, tmp_path / "logs"]
        assert client.post("/api/support/open-folder", json={"kind": "nope"}).status_code == 400


def test_support_open_folder_maps_os_errors_to_500(tmp_path):
    def failing(path):
        raise OSError("no file manager")

    app, *rest = make_app(tmp_path, folder_opener=failing)
    with TestClient(app) as client:
        response = client.post("/api/support/open-folder", json={"kind": "data"})
    assert response.status_code == 500
    assert "no file manager" in response.json()["detail"]


def test_youtube_signin_opens_the_google_signin_window_in_the_singsong_profile(tmp_path):
    opened = []

    def opener(url):
        opened.append(url)
        return True

    app, *rest = make_app(tmp_path, youtube_signin_opener=opener)
    with TestClient(app) as client:
        response = client.post("/api/youtube/signin")
    assert response.status_code == 200
    assert response.json() == {"started": True, "url": YOUTUBE_SIGNIN_URL}
    assert opened == [YOUTUBE_SIGNIN_URL]
    assert YOUTUBE_SIGNIN_URL.startswith("https://accounts.google.com/ServiceLogin?service=youtube")


def test_youtube_signin_reports_when_the_page_must_open_the_window_itself(tmp_path):
    app, *rest = make_app(tmp_path, youtube_signin_opener=lambda url: False)
    with TestClient(app) as client:
        response = client.post("/api/youtube/signin")
    assert response.status_code == 200
    assert response.json() == {"started": False, "url": YOUTUBE_SIGNIN_URL}


def test_youtube_status_confirms_sign_in_and_stores_the_account(tmp_path):
    calls = []
    app, *rest = make_app(
        tmp_path,
        youtube_verify=lambda: calls.append(1) or {"email": "singer@gmail.com", "name": "Douglas"},
    )
    with TestClient(app) as client:
        before = client.get("/api/setup").json()
        assert before["config"]["youtube_confirmed"] is False
        assert before["config"]["youtube_account_email"] == ""
        assert "youtube" in before["missing"]

        response = client.get("/api/youtube/status")
        assert response.status_code == 200
        body = response.json()
        assert body["config"]["youtube_confirmed"] is True
        assert body["config"]["youtube_account_email"] == "singer@gmail.com"
        assert body["config"]["youtube_account_name"] == "Douglas"
        assert "youtube" not in body["missing"]
        assert calls == [1]

        # Once confirmed, the verifier is not consulted again.
        assert client.get("/api/youtube/status").status_code == 200
        assert calls == [1]


def test_youtube_status_confirms_when_the_profile_session_has_no_account_details(tmp_path):
    app, *rest = make_app(tmp_path, youtube_verify=lambda: {})
    with TestClient(app) as client:
        response = client.get("/api/youtube/status")
    assert response.status_code == 200
    body = response.json()
    assert body["config"]["youtube_confirmed"] is True
    assert body["config"]["youtube_account_email"] == ""


def test_youtube_status_closes_the_signin_window_once_confirmed(tmp_path):
    closed = []
    app, *rest = make_app(
        tmp_path,
        youtube_verify=lambda: {"email": "singer@gmail.com"},
        youtube_window_closer=lambda: closed.append(1),
    )
    with TestClient(app) as client:
        assert client.get("/api/setup").status_code == 200
        assert closed == []
        assert client.get("/api/youtube/status").status_code == 200
        assert closed == [1]
        assert client.get("/api/youtube/status").status_code == 200
        assert closed == [1]


def test_youtube_status_leaves_the_signin_window_open_while_signed_out(tmp_path):
    closed = []
    app, *rest = make_app(
        tmp_path,
        youtube_verify=lambda: None,
        youtube_window_closer=lambda: closed.append(1),
    )
    with TestClient(app) as client:
        assert client.get("/api/youtube/status").status_code == 200
    assert closed == []


def test_youtube_status_leaves_setup_pending_when_not_signed_in(tmp_path):
    app, *rest = make_app(tmp_path, youtube_verify=lambda: None)
    with TestClient(app) as client:
        response = client.get("/api/youtube/status")
    assert response.status_code == 200
    body = response.json()
    assert body["config"]["youtube_confirmed"] is False
    assert "youtube" in body["missing"]


def test_setup_payload_reports_whether_sign_in_can_be_verified(tmp_path):
    app, *rest = make_app(tmp_path)
    with TestClient(app) as client:
        assert client.get("/api/setup").json()["youtube_verify"] is False

    shell = ShellContext(chrome_path="C:/Chrome/chrome.exe", chrome_profile=f"{tmp_path}/chrome")
    app, *rest = make_app(tmp_path / "with-shell", shell=shell)
    with TestClient(app) as client:
        assert client.get("/api/setup").json()["youtube_verify"] is True


def test_support_clear_cache_removes_requested_cache_and_keeps_vocal_cache(tmp_path):
    app, *rest = make_app(tmp_path)
    for name in ("audio_cache", "prep_cache", "vocal_cache", "models"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "marker.bin").write_bytes(b"x")
    with TestClient(app) as client:
        audio = client.post("/api/support/clear-cache", json={"kind": "audio"})
        assert audio.status_code == 200
        assert audio.json() == {"ok": True}
        assert not (tmp_path / "audio_cache").exists()
        assert (tmp_path / "prep_cache").exists()
        assert (tmp_path / "vocal_cache" / "marker.bin").exists()
        prep = client.post("/api/support/clear-cache", json={"kind": "prep"})
        assert prep.status_code == 200
        assert not (tmp_path / "prep_cache").exists()
        assert (tmp_path / "vocal_cache" / "marker.bin").exists()
        assert (tmp_path / "models" / "marker.bin").exists()
        assert client.post("/api/support/clear-cache", json={"kind": "models"}).status_code == 400


def test_support_autostart_toggles_and_rejects_unsupported(tmp_path):
    autostart = FakeAutostart(supported=True)
    app, *rest = make_app(tmp_path, autostart=autostart)
    with TestClient(app) as client:
        on = client.post("/api/support/autostart", json={"enabled": True})
        assert on.status_code == 200
        assert on.json() == {"supported": True, "enabled": True}
        off = client.post("/api/support/autostart", json={"enabled": False})
        assert off.status_code == 200
        assert off.json() == {"supported": True, "enabled": False}
    assert autostart.calls == ["enable", "disable"]

    unsupported = FakeAutostart(supported=False)
    app2, *rest2 = make_app(tmp_path / "u", autostart=unsupported)
    with TestClient(app2) as client:
        response = client.post("/api/support/autostart", json={"enabled": True})
    assert response.status_code == 400


def test_support_diagnostics_lists_status_facts(tmp_path):
    shell = ShellContext(
        app_exe="C:/Apps/SingSong/SingSong.exe",
        chrome_path="/usr/bin/google-chrome",
        chrome_profile="/p/chrome",
    )
    app, *rest = make_app(tmp_path, shell=shell, autostart=FakeAutostart(supported=True))
    with TestClient(app) as client:
        response = client.get("/api/support/diagnostics")
    assert response.status_code == 200
    lines = response.json()["text"].splitlines()
    assert lines[0] == f"SingSong {__version__}"
    assert f"Server version: {__version__}" in lines
    assert any(line.startswith("Platform: ") for line in lines)
    assert "Desktop shell: yes" in lines
    assert "Setup complete: False" in lines
    assert "Setup needed: True" in lines
    assert "Party busy: False" in lines
    assert "Now playing: none" in lines
    assert "Queue length: 0" in lines
    assert "Chrome: /usr/bin/google-chrome" in lines
    assert "Chrome note: none" in lines
    assert "Chrome profile: /p/chrome" in lines
    assert any(line.startswith("Sidecar: ") for line in lines)
    assert f"Data: {tmp_path.resolve()}" in lines
    assert f"Logs: {(tmp_path / 'logs').resolve()}" in lines


def test_quit_endpoint_flags_uvicorn_server_and_is_noop_without_one(tmp_path):
    app, *rest = make_app(tmp_path)
    with TestClient(app) as client:
        response = client.post("/api/app/quit")
        assert response.status_code == 200
        assert response.json() == {"quitting": True}
    assert app.state.shutdown_requested is True

    class FakeServer:
        should_exit = False

    app2, *rest2 = make_app(tmp_path / "b")
    server = FakeServer()
    app2.state.uvicorn_server = server
    with TestClient(app2) as client:
        assert client.post("/api/app/quit").json() == {"quitting": True}
        time.sleep(0.4)
    assert server.should_exit is True
    assert app2.state.shutdown_requested is True


def test_search_puts_official_song_rows_first_and_collapses_matching_videos(tmp_path):
    music = FakeYouTubeMusic([music_song("songAAAAAAA", "Creep", "Radiohead", 239)])
    app, prep, youtube, store, setup, firewall = make_app(tmp_path, ytmusic=music)

    def videos(query, limit=8):
        youtube.queries.append(query)
        return [
            SearchResult(
                video_id="origAAAAAAA",
                title="Radiohead - Creep (Official Video)",
                channel="Radiohead",
                duration_sec=246,
                thumbnail_url="https://i.ytimg.com/vi/origAAAAAAA/mqdefault.jpg",
            ),
            SearchResult(
                video_id="liveBBBBBBB",
                title="Radiohead - Creep (Live at Glastonbury)",
                channel="Radiohead",
                duration_sec=291,
                thumbnail_url="https://i.ytimg.com/vi/liveBBBBBBB/mqdefault.jpg",
            ),
        ]

    youtube.search = videos
    with TestClient(app) as client:
        response = client.get("/api/search", params={"room": "ABCD", "q": "Creep Radiohead"})
    assert response.status_code == 200
    rows = response.json()["results"]
    assert [(row["video_id"], row["kind"]) for row in rows] == [
        ("songAAAAAAA", "song"),
        ("liveBBBBBBB", "video"),
    ]
    assert music.queries == ["Creep Radiohead"]


def test_search_keeps_video_results_when_the_music_search_fails(tmp_path):
    music = FakeYouTubeMusic(fail=True)
    app, *rest = make_app(tmp_path, ytmusic=music)
    with TestClient(app) as client:
        response = client.get("/api/search", params={"room": "ABCD", "q": "Creep"})
    assert response.status_code == 200
    assert response.json()["results"][0]["video_id"] == "origAAAAAAA"
    assert music.queries == ["Creep"]


def test_search_returns_song_rows_when_youtube_search_fails(tmp_path):
    music = FakeYouTubeMusic([music_song("songAAAAAAA", "Creep", "Radiohead", 239)])
    app, *rest = make_app(tmp_path, fail_search=True, ytmusic=music)
    with TestClient(app) as client:
        response = client.get("/api/search", params={"room": "ABCD", "q": "Creep"})
    assert response.status_code == 200
    rows = response.json()["results"]
    assert [(row["video_id"], row["kind"]) for row in rows] == [("songAAAAAAA", "song")]


def test_search_fails_when_both_catalogues_fail(tmp_path):
    app, *rest = make_app(tmp_path, fail_search=True, ytmusic=FakeYouTubeMusic(fail=True))
    with TestClient(app) as client:
        response = client.get("/api/search", params={"room": "ABCD", "q": "Creep"})
    assert response.status_code == 502


def test_lookup_prefers_the_official_song_track_for_a_music_video_link(tmp_path):
    music = FakeYouTubeMusic([music_song("songAAAAAAA", "Creep", "Radiohead", 239)])
    app, prep, youtube, store, setup, firewall = make_app(tmp_path, ytmusic=music)

    def lookup(video_id):
        youtube.queries.append(("lookup", video_id))
        return SearchResult(
            video_id=video_id,
            title="Radiohead - Creep (Official Video)",
            channel="Radiohead",
            duration_sec=246,
            thumbnail_url="https://i.ytimg.com/vi/origAAAAAAA/mqdefault.jpg",
        )

    youtube.lookup = lookup
    with TestClient(app) as client:
        response = client.get(
            "/api/lookup", params={"room": "ABCD", "url": "https://youtu.be/origAAAAAAA"}
        )
    assert response.status_code == 200
    row = response.json()["results"][0]
    assert (row["video_id"], row["kind"], row["title"], row["duration_sec"]) == (
        "songAAAAAAA",
        "song",
        "Creep",
        239,
    )
    assert music.queries == ["Radiohead Creep"]


def test_lookup_keeps_a_live_video_link(tmp_path):
    music = FakeYouTubeMusic([music_song("songAAAAAAA", "Creep", "Radiohead", 239)])
    app, prep, youtube, store, setup, firewall = make_app(tmp_path, ytmusic=music)

    def lookup(video_id):
        youtube.queries.append(("lookup", video_id))
        return SearchResult(
            video_id=video_id,
            title="Radiohead - Creep (Live at Glastonbury)",
            channel="Radiohead",
            duration_sec=291,
            thumbnail_url="https://i.ytimg.com/vi/origAAAAAAA/mqdefault.jpg",
        )

    youtube.lookup = lookup
    with TestClient(app) as client:
        response = client.get(
            "/api/lookup", params={"room": "ABCD", "url": "https://youtu.be/origAAAAAAA"}
        )
    assert response.status_code == 200
    row = response.json()["results"][0]
    assert (row["video_id"], row["kind"]) == ("origAAAAAAA", "video")


def test_lookup_keeps_the_video_when_the_music_search_fails(tmp_path):
    music = FakeYouTubeMusic(fail=True)
    app, prep, youtube, store, setup, firewall = make_app(tmp_path, ytmusic=music)
    with TestClient(app) as client:
        response = client.get("/api/lookup", params={"room": "ABCD", "url": "origAAAAAAA"})
    assert response.status_code == 200
    row = response.json()["results"][0]
    assert (row["video_id"], row["kind"]) == ("origAAAAAAA", "video")
    assert music.queries == ["Radiohead Creep"]


def test_queue_keeps_the_song_kind(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    payload = {**song_json("songAAAAAAA"), "kind": "song"}
    with TestClient(app) as client:
        response = client.post("/api/queue", json={"room": "ABCD", "song": payload})
    assert response.status_code == 201
    body = response.json()
    assert body["now_playing"]["kind"] == "song"
    assert store.state.now_playing is not None and store.state.now_playing.kind == "song"


def test_search_gateway_error_returns_502(tmp_path):
    app, *rest = make_app(tmp_path, fail_search=True)
    with TestClient(app) as client:
        response = client.get("/api/search", params={"room": "ABCD", "q": "Creep"})
    assert response.status_code == 502


def test_unknown_room_is_rejected(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        state = client.get("/api/state", params={"room": "ZZZZ"})
        queue = client.post(
            "/api/queue",
            json={"room": "ZZZZ", "song": song_json("origAAAAAAA")},
        )
    assert state.status_code == 403
    assert queue.status_code == 403


def test_cast_app_id_can_be_saved_and_is_exposed_to_host(tmp_path):
    app, *rest = make_app(tmp_path)
    with TestClient(app) as client:
        assert client.get("/api/room").json()["cast_app_id"] is None
        patched = client.patch("/api/setup", json={"cast_app_id": "ABC123"})
        assert patched.status_code == 200
        assert patched.json()["config"]["cast_app_id"] == "ABC123"
        assert client.get("/api/room").json()["cast_app_id"] == "ABC123"
        cleared = client.patch("/api/setup", json={"cast_app_id": None})
        assert cleared.status_code == 200
        assert cleared.json()["config"]["cast_app_id"] is None


def test_setup_payload_reports_vocal_remover_availability(tmp_path):
    remover = FakeRemover(available=False, reason="Vocal remover is not installed yet.", llm=True)
    app, *rest = make_app(tmp_path, remover=remover)
    with TestClient(app) as client:
        body = client.get("/api/setup").json()
    assert body["config"]["backing_mode"] == "vocal_remover"
    assert body["vocal_remover"] == {
        "available": False,
        "reason": "Vocal remover is not installed yet.",
        "llm": True,
        "installable": True,
        "install": {"state": "idle", "percent": 0, "stage": "", "error": None},
        "asr": {"ready": False, "installable": False},
        "local": {"available": False, "reason": "Vocal remover is not installed yet."},
        "remote": {"configured": False, "url": None},
        "share": {
            "enabled": False,
            "running": False,
            "port": 8790,
            "url": "http://192.168.1.50:8790",
            "token": False,
            "error": None,
        },
    }

    app2, *rest2 = make_app(tmp_path / "b")
    with TestClient(app2) as client:
        body2 = client.get("/api/setup").json()
    assert body2["vocal_remover"] == {
        "available": True,
        "reason": None,
        "llm": False,
        "installable": False,
        "install": {"state": "idle", "percent": 0, "stage": "", "error": None},
        "asr": {"ready": True, "installable": False},
        "local": {"available": True, "reason": None},
        "remote": {"configured": False, "url": None},
        "share": {
            "enabled": False,
            "running": False,
            "port": 8790,
            "url": "http://192.168.1.50:8790",
            "token": False,
            "error": None,
        },
    }


def test_vocal_remover_step_gates_setup_until_installed_skipped_or_remote(tmp_path):
    remover = FakeRemover(available=False, reason="Vocal remover is not installed yet.")
    app, *rest = make_app(tmp_path, remover=remover)
    with TestClient(app) as client:
        client.patch(
            "/api/setup",
            json={
                "youtube_confirmed": True,
                "mic_device_ids": ["mic-1"],
                "network_confirmed": True,
            },
        )
        body = client.get("/api/setup").json()
        assert body["missing"] == ["vocal_remover"]
        assert body["setup_needed"] is True
        blocked = client.post("/api/setup/complete")
        assert blocked.status_code == 409
        assert blocked.json()["detail"]["missing"] == ["vocal_remover"]

        skipped = client.patch("/api/setup", json={"backing_mode": "instrumental_search"})
        assert skipped.status_code == 200
        assert skipped.json()["missing"] == []
        completed = client.post("/api/setup/complete")
        assert completed.status_code == 200
        assert completed.json()["setup_needed"] is False
        assert client.get("/api/health").json()["setup_needed"] is False


def test_vocal_remover_step_needs_the_speech_runtime_for_qwen_asr_and_accepts_remote(tmp_path):
    remover = FakeRemover(available=True, asr=False)
    app, *rest = make_app(tmp_path, remover=remover)
    with TestClient(app) as client:
        client.patch(
            "/api/setup",
            json={
                "youtube_confirmed": True,
                "mic_device_ids": ["mic-1"],
                "network_confirmed": True,
            },
        )
        assert client.get("/api/setup").json()["missing"] == ["vocal_remover"]
        remover.status_value.asr = True
        assert client.get("/api/setup").json()["missing"] == []

        remover.status_value.available = False
        remover.status_value.asr = False
        remote = client.patch(
            "/api/setup",
            json={
                "remover_location": "remote",
                "remover_remote_url": "http://worker.example:8790",
            },
        )
        assert remote.status_code == 200
        assert remote.json()["missing"] == []


def test_setup_payload_llm_flag_reflects_the_llm_env_behind_the_inline_warning(tmp_path):
    from singsong.backing_remover import NeuralBackingRemover

    def real_remover(folder, env):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "python.exe").write_bytes(b"")
        (folder / "run.py").write_text("# cli", encoding="utf-8")
        return NeuralBackingRemover(
            python=folder / "python.exe",
            script=folder / "run.py",
            data_dir=folder / "data",
            models_dir=folder / "models",
            audio_cache_dir=folder / "cache",
            env=env,
            root=folder,
        )

    app, *rest = make_app(
        tmp_path / "no-llm", remover=real_remover(tmp_path / "no-llm-remover", {})
    )
    with TestClient(app) as client:
        body = client.get("/api/setup").json()
    assert body["config"]["lyrics_source"] == "qwen_asr"
    assert body["vocal_remover"]["available"] is True
    assert body["vocal_remover"]["llm"] is False

    app2, *rest2 = make_app(
        tmp_path / "llm",
        remover=real_remover(
            tmp_path / "llm-remover",
            {
                "SINGSONG_LLM_BASE_URL": "http://127.0.0.1:8081/v1",
                "SINGSONG_LLM_MODEL": "Qwen4",
            },
        ),
    )
    with TestClient(app2) as client:
        body2 = client.get("/api/setup").json()
    assert body2["config"]["lyrics_source"] == "qwen_asr"
    assert body2["vocal_remover"]["llm"] is True


def test_setup_payload_llm_flag_tracks_saved_llm_settings(tmp_path, monkeypatch):
    from singsong.backing_remover import NeuralBackingRemover

    folder = tmp_path / "remover"
    folder.mkdir()
    (folder / "python.exe").write_bytes(b"")
    (folder / "run.py").write_text("# cli", encoding="utf-8")

    def fake_autodetect(settings, *, llm_base_url=None, llm_model=None, audio_fetcher=None):
        return NeuralBackingRemover(
            python=folder / "python.exe",
            script=folder / "run.py",
            data_dir=settings.data_dir,
            models_dir=settings.models_dir,
            audio_cache_dir=settings.audio_cache_dir,
            env={},
            root=folder,
            llm_base_url=llm_base_url,
            llm_model=llm_model,
            audio_fetcher=audio_fetcher,
        )

    monkeypatch.setattr(NeuralBackingRemover, "autodetect", staticmethod(fake_autodetect))
    monkeypatch.delenv("SINGSONG_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("SINGSONG_LLM_MODEL", raising=False)
    app = create_app(
        Settings(data_dir=tmp_path / "data", port=8765),
        setup_store=SetupStore(tmp_path / "config.json"),
        prep=FakePrep(),
        remover_installer=FakeInstaller(),
    )
    with TestClient(app) as client:
        assert client.get("/api/setup").json()["vocal_remover"]["llm"] is False
        patched = client.patch(
            "/api/setup",
            json={
                "llm_base_url": "http://127.0.0.1:8081/v1",
                "llm_model": "Qwen4",
            },
        )
        assert patched.status_code == 200
        assert patched.json()["vocal_remover"]["llm"] is True
        cleared = client.patch(
            "/api/setup", json={"llm_base_url": None, "llm_model": None}
        )
        assert cleared.status_code == 200
        assert cleared.json()["vocal_remover"]["llm"] is False


def test_remover_install_endpoint_starts_install_and_reports_progress(tmp_path):
    remover = FakeRemover(available=False, reason="Vocal remover is not installed yet.")
    installer = FakeInstaller()
    app = create_app(
        Settings(data_dir=tmp_path, port=8765),
        setup_store=SetupStore(tmp_path / "config.json"),
        prep=FakePrep(),
        remover=remover,
        remover_installer=installer,
    )
    with TestClient(app) as client:
        response = client.post("/api/remover/install")
        assert response.status_code == 200
        body = response.json()
        assert body["vocal_remover"]["install"]["state"] == "installing"
        assert body["vocal_remover"]["install"]["percent"] == 5
        assert installer.starts == [remover.refresh]

        again = client.post("/api/remover/install")
        assert again.status_code == 200
        assert len(installer.starts) == 2


def test_remover_install_endpoint_requires_installable_build_and_missing_remover(tmp_path):
    remover = FakeRemover(available=False, reason="Vocal remover is not installed yet.")
    installer = FakeInstaller(installable=False)
    app = create_app(
        Settings(data_dir=tmp_path, port=8765),
        store=RoomStore(tmp_path / "state.json", room_code="ABCD"),
        setup_store=SetupStore(tmp_path / "config.json"),
        prep=FakePrep(),
        remover=remover,
        remover_installer=installer,
    )
    with TestClient(app) as client:
        response = client.post("/api/remover/install")
    assert response.status_code == 409
    assert installer.starts == []


def test_remover_install_endpoint_is_a_noop_when_already_available(tmp_path):
    remover = FakeRemover(available=True)
    installer = FakeInstaller()
    app = create_app(
        Settings(data_dir=tmp_path, port=8765),
        store=RoomStore(tmp_path / "state.json", room_code="ABCD"),
        setup_store=SetupStore(tmp_path / "config.json"),
        prep=FakePrep(),
        remover=remover,
        remover_installer=installer,
    )
    with TestClient(app) as client:
        response = client.post("/api/remover/install")
    assert response.status_code == 200
    assert response.json()["vocal_remover"]["available"] is True
    assert installer.starts == []


def test_patch_backing_mode_requeues_waiting_songs_and_kicks_prep(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        assert client.get("/api/setup").json()["config"]["backing_mode"] == "vocal_remover"
        first = client.post(
            "/api/queue", json={"room": "ABCD", "song": song_json("origAAAAAAA")}
        ).json()
        second = client.post(
            "/api/queue",
            json={"room": "ABCD", "song": song_json("origBBBBBBB", title="Other")},
        ).json()
        now_id = first["now_playing"]["id"]
        queued_id = second["queue"][0]["id"]
        store.update_song(
            now_id, phase=Phase.READY, tier=Tier.VOCAL_SYNCED, playback=Playback.ORIGINAL, progress=100
        )
        store.update_song(
            queued_id, phase=Phase.READY, tier=Tier.VOCAL_SYNCED, playback=Playback.ORIGINAL, progress=100
        )
        before = prep.kicks

        patched = client.patch("/api/setup", json={"backing_mode": "instrumental_search"})
        assert patched.status_code == 200
        assert patched.json()["config"]["backing_mode"] == "instrumental_search"
        assert prep.kicks == before + 1
        assert store.state.now_playing.tier is Tier.VOCAL_SYNCED  # playing song untouched
        requeued = store.find_song(queued_id)
        assert requeued is not None
        assert requeued.phase is Phase.QUEUED
        assert requeued.tier is None and requeued.progress == 0

        # Saving the same mode again neither requeues nor kicks.
        again = client.patch("/api/setup", json={"backing_mode": "instrumental_search"})
        assert again.status_code == 200
        assert prep.kicks == before + 1

        # An unknown backing mode is rejected.
        bad = client.patch("/api/setup", json={"backing_mode": "sing-along"})
        assert bad.status_code == 422


def test_patch_lyrics_source_requeues_waiting_songs_and_rejects_unknown(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        assert client.get("/api/setup").json()["config"]["lyrics_source"] == "qwen_asr"
        first = client.post(
            "/api/queue", json={"room": "ABCD", "song": song_json("origAAAAAAA")}
        ).json()
        second = client.post(
            "/api/queue",
            json={"room": "ABCD", "song": song_json("origBBBBBBB", title="Other")},
        ).json()
        now_id = first["now_playing"]["id"]
        queued_id = second["queue"][0]["id"]
        store.update_song(
            now_id, phase=Phase.READY, tier=Tier.INSTRUMENTAL_GENERATED, playback=Playback.GENERATED, progress=100
        )
        store.update_song(
            queued_id, phase=Phase.READY, tier=Tier.INSTRUMENTAL_GENERATED, playback=Playback.GENERATED, progress=100
        )
        before = prep.kicks

        patched = client.patch("/api/setup", json={"lyrics_source": "raw_whisper"})
        assert patched.status_code == 200
        assert patched.json()["config"]["lyrics_source"] == "raw_whisper"
        assert prep.kicks == before + 1
        assert store.state.now_playing.tier is Tier.INSTRUMENTAL_GENERATED  # playing song untouched
        requeued = store.find_song(queued_id)
        assert requeued is not None
        assert requeued.phase is Phase.QUEUED
        assert requeued.tier is None and requeued.progress == 0

        # Saving the same lyrics source again neither requeues nor kicks.
        again = client.patch("/api/setup", json={"lyrics_source": "raw_whisper"})
        assert again.status_code == 200
        assert prep.kicks == before + 1

        # An unknown lyrics source is rejected.
        bad = client.patch("/api/setup", json={"lyrics_source": "whisper-plus"})
        assert bad.status_code == 422


def test_patch_llm_settings_requeues_waiting_songs_and_allows_clearing(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        first = client.post(
            "/api/queue", json={"room": "ABCD", "song": song_json("origAAAAAAA")}
        ).json()
        second = client.post(
            "/api/queue",
            json={"room": "ABCD", "song": song_json("origBBBBBBB", title="Other")},
        ).json()
        now_id = first["now_playing"]["id"]
        queued_id = second["queue"][0]["id"]
        store.update_song(
            now_id, phase=Phase.READY, tier=Tier.INSTRUMENTAL_GENERATED, playback=Playback.GENERATED, progress=100
        )
        store.update_song(
            queued_id, phase=Phase.READY, tier=Tier.INSTRUMENTAL_GENERATED, playback=Playback.GENERATED, progress=100
        )
        before = prep.kicks

        patched = client.patch(
            "/api/setup",
            json={
                "llm_base_url": "  http://127.0.0.1:8081/v1  ",
                "llm_model": "Qwen4",
            },
        )
        assert patched.status_code == 200
        config = patched.json()["config"]
        assert config["llm_base_url"] == "http://127.0.0.1:8081/v1"
        assert config["llm_model"] == "Qwen4"
        assert prep.kicks == before + 1
        assert store.state.now_playing.tier is Tier.INSTRUMENTAL_GENERATED  # playing song untouched
        requeued = store.find_song(queued_id)
        assert requeued is not None
        assert requeued.phase is Phase.QUEUED
        assert requeued.tier is None and requeued.progress == 0

        # Saving the same LLM settings again neither requeues nor kicks.
        again = client.patch(
            "/api/setup",
            json={
                "llm_base_url": "http://127.0.0.1:8081/v1",
                "llm_model": "Qwen4",
            },
        )
        assert again.status_code == 200
        assert prep.kicks == before + 1

        cleared = client.patch(
            "/api/setup", json={"llm_base_url": None, "llm_model": None}
        )
        assert cleared.status_code == 200
        assert cleared.json()["config"]["llm_base_url"] is None
        assert cleared.json()["config"]["llm_model"] is None
        assert prep.kicks == before + 2


def test_llm_test_endpoint_uses_typed_values_over_saved_and_env(tmp_path, monkeypatch):
    from singsong.llm import LlmConnectionResult

    monkeypatch.setenv("SINGSONG_LLM_BASE_URL", "http://env/v1")
    monkeypatch.setenv("SINGSONG_LLM_MODEL", "env-model")
    monkeypatch.setenv("SINGSONG_LLM_API_KEY", "secret")
    monkeypatch.setenv("SINGSONG_LLM_DISABLE_THINKING", "1")
    calls = []

    def fake_probe(base_url, model, **kwargs):
        calls.append({"base_url": base_url, "model": model, **kwargs})
        return LlmConnectionResult(
            ok=True, message=f"Connection ready — {model} responded in 0.0 s.", latency_ms=12
        )

    monkeypatch.setattr("singsong.app.check_llm_connection", fake_probe)
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        typed = client.post(
            "/api/llm/test",
            json={"base_url": " http://typed/v1 ", "model": " typed-model "},
        )
        assert typed.status_code == 200
        assert typed.json() == {
            "ok": True,
            "message": "Connection ready — typed-model responded in 0.0 s.",
            "latency_ms": 12,
        }
        assert calls[0] == {
            "base_url": "http://typed/v1",
            "model": "typed-model",
            "api_key": "secret",
            "disable_thinking": True,
        }

        client.patch(
            "/api/setup",
            json={"llm_base_url": "http://saved/v1", "llm_model": "saved-model"},
        )
        saved = client.post("/api/llm/test", json={})
        assert saved.json()["ok"] is True
        assert calls[1]["base_url"] == "http://saved/v1"
        assert calls[1]["model"] == "saved-model"

        client.patch("/api/setup", json={"llm_base_url": None, "llm_model": None})
        env_only = client.post("/api/llm/test", json={"base_url": None, "model": ""})
        assert env_only.json()["ok"] is True
        assert calls[2]["base_url"] == "http://env/v1"
        assert calls[2]["model"] == "env-model"


def test_llm_test_endpoint_reports_missing_pair_without_calling_out(tmp_path, monkeypatch):
    monkeypatch.delenv("SINGSONG_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("SINGSONG_LLM_MODEL", raising=False)
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        body = client.post("/api/llm/test", json={}).json()
    assert body == {
        "ok": False,
        "message": "Enter both the LLM URL and model name, then test again.",
        "latency_ms": None,
    }


def test_llm_test_endpoint_runs_a_real_probe_against_a_local_stub(tmp_path, monkeypatch):
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    monkeypatch.delenv("SINGSONG_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("SINGSONG_LLM_MODEL", raising=False)
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length)
            seen.append({"path": self.path, "body": body})
            payload = b'{"choices": [{"message": {"content": "OK"}}]}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    try:
        app, prep, youtube, store, setup, firewall = make_app(tmp_path)
        with TestClient(app) as client:
            body = client.post(
                "/api/llm/test",
                json={"base_url": f"http://127.0.0.1:{port}/v1", "model": "Qwen4"},
            ).json()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    assert body["ok"] is True
    assert body["message"].startswith("Connection ready — Qwen4 responded in ")
    assert body["latency_ms"] is not None and body["latency_ms"] >= 0
    assert seen and seen[0]["path"] == "/v1/chat/completions"
    assert b'"model":"Qwen4"' in seen[0]["body"]


def test_backing_media_route_serves_mp3_with_ranges_and_rejects_bad_names(tmp_path):
    app, *rest = make_app(tmp_path)
    backing = tmp_path / "backing"
    backing.mkdir()
    (backing / "wi1zMj-RXlU.mp3").write_bytes(b"ID3fake-mp3-bytes")
    with TestClient(app) as client:
        response = client.get("/media/backing/wi1zMj-RXlU.mp3")
        assert response.status_code == 200
        assert response.headers["content-type"] == "audio/mpeg"
        assert response.headers["accept-ranges"] == "bytes"
        assert response.content == b"ID3fake-mp3-bytes"

        ranged = client.get("/media/backing/wi1zMj-RXlU.mp3", headers={"Range": "bytes=3-6"})
        assert ranged.status_code == 206
        assert ranged.content == b"fake"

        assert client.get("/media/backing/other.mp3").status_code == 404
        assert client.get("/media/backing/wi1zMj-RXlU.wav").status_code == 404
        assert client.get("/media/backing/not-a-video.mp3").status_code == 404
    with TestClient(app, client=("192.168.1.20", 50000)) as remote:
        assert remote.get("/media/backing/wi1zMj-RXlU.mp3").status_code == 403


def test_fallback_switches_generated_instrumental_to_original(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        added = client.post(
            "/api/queue", json={"room": "ABCD", "song": song_json("origAAAAAAA")}
        ).json()
        now_id = added["now_playing"]["id"]
        store.update_song(
            now_id,
            phase=Phase.READY,
            tier=Tier.INSTRUMENTAL_GENERATED,
            playback=Playback.GENERATED,
            instrumental_audio="/media/backing/origAAAAAAA.mp3",
            lyrics=LyricsDoc(
                source="neural-karaoke",
                synced=True,
                lines=[LyricLine(start_sec=1.0, text="hello")],
            ),
        )
        response = client.post("/api/host/fallback?room=ABCD")
        assert response.status_code == 200
        now = response.json()["now_playing"]
        assert now["playback"] == "original"
        assert now["instrumental_audio"] is None
        assert now["tier"] == "vocal_synced"
        assert now["lyrics"]["synced"] is True


def test_display_snapshot_carries_progress(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        added = client.post(
            "/api/queue", json={"room": "ABCD", "song": song_json("origAAAAAAA")}
        ).json()
        client.post(
            "/api/queue",
            json={"room": "ABCD", "song": song_json("origBBBBBBB", title="Other")},
        )
        now_id = added["now_playing"]["id"]
        store.update_song(
            now_id, phase=Phase.SEPARATING_VOCALS, progress=42, prep_stage="transcribe"
        )
        snapshot = client.get("/api/display", params={"room": "ABCD"}).json()
    assert snapshot["now"]["progress"] == 42
    assert snapshot["now"]["phase"] == "separating_vocals"
    assert snapshot["now"]["prep_stage"] == "transcribe"
    assert snapshot["queue"][0]["progress"] == 0
    assert snapshot["queue"][0]["prep_stage"] is None


def test_display_snapshot_carries_singers_queue_durations_and_last_sang(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        client.post(
            "/api/queue",
            json={"room": "ABCD", "singer": "Alex", "song": song_json("origAAAAAAA")},
        )
        client.post(
            "/api/queue",
            json={"room": "ABCD", "singer": "Jordan", "song": song_json("origBBBBBBB", title="Other")},
        )
        first = client.get("/api/display", params={"room": "ABCD"}).json()
        assert first["now"]["singer"] == "Alex"
        assert first["queue"][0]["singer"] == "Jordan"
        assert first["queue"][0]["duration_sec"] == 200
        assert first["just_sang"] is None

        client.post("/api/host/advance?room=ABCD")
        second = client.get("/api/display", params={"room": "ABCD"}).json()
        assert second["now"]["singer"] == "Jordan"
        assert second["queue"] == []
        assert second["just_sang"] == {"title": "Creep", "artist": "Radiohead", "singer": "Alex"}


def test_host_remove_takes_any_waiting_song_and_returns_restore_info(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        client.post(
            "/api/queue",
            json={"room": "ABCD", "singer": "Alex", "device": "device-1", "song": song_json("origAAAAAAA")},
        )
        second = client.post(
            "/api/queue",
            json={"room": "ABCD", "singer": "Jordan", "device": "device-2", "song": song_json("origBBBBBBB", title="Other")},
        ).json()
        client.post(
            "/api/queue",
            json={"room": "ABCD", "singer": "Maya", "device": "device-3", "song": song_json("origCCCCCCC", title="Third")},
        )
        target = second["queue"][0]["id"]
        before = prep.kicks
        removed = client.delete(f"/api/host/queue/{target}?room=ABCD")
        assert removed.status_code == 200
        body = removed.json()
        assert body["index"] == 0
        assert body["removed"] == {
            "video_id": "origBBBBBBB",
            "title": "Other",
            "artist": "Radiohead",
            "duration_sec": 200,
            "thumbnail_url": "https://i.ytimg.com/vi/origBBBBBBB/mqdefault.jpg",
            "singer": "Jordan",
        }
        assert [item["title"] for item in body["queue"]] == ["Third"]
        assert store.owner_of(target) == ""
        assert prep.kicks == before + 1

        now_id = body["now_playing"]["id"]
        assert client.delete(f"/api/host/queue/{now_id}?room=ABCD").status_code == 404
        assert client.delete("/api/host/queue/missing?room=ABCD").status_code == 404

        restored = client.post(
            "/api/queue",
            json={
                "room": "ABCD",
                "song": {k: body["removed"][k] for k in ("video_id", "title", "artist", "duration_sec", "thumbnail_url")},
                "singer": body["removed"]["singer"],
                "index": body["index"],
                "device": "",
            },
        )
        assert restored.status_code == 201
        assert [item["title"] for item in restored.json()["queue"]] == ["Other", "Third"]


def test_remote_remover_settings_patch_payload_and_requeue(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        first = client.post(
            "/api/queue", json={"room": "ABCD", "song": song_json("origAAAAAAA")}
        ).json()
        second = client.post(
            "/api/queue",
            json={"room": "ABCD", "song": song_json("origBBBBBBB", title="Other")},
        ).json()
        now_id = first["now_playing"]["id"]
        queued_id = second["queue"][0]["id"]
        store.update_song(
            now_id, phase=Phase.READY, tier=Tier.VOCAL_SYNCED, playback=Playback.ORIGINAL, progress=100
        )
        store.update_song(
            queued_id, phase=Phase.READY, tier=Tier.VOCAL_SYNCED, playback=Playback.ORIGINAL, progress=100
        )
        before = prep.kicks

        patched = client.patch(
            "/api/setup",
            json={
                "backing_mode": "vocal_remover",
                "remover_location": "remote",
                "remover_remote_url": " singsong.douglashalse.com/ ",
                "remover_remote_token": " sekret ",
            },
        )
        assert patched.status_code == 200
        body = patched.json()
        assert body["config"]["remover_location"] == "remote"
        assert body["config"]["remover_remote_url"] == "https://singsong.douglashalse.com"
        assert body["config"]["remover_remote_token"] == "sekret"
        assert body["vocal_remover"]["remote"] == {
            "configured": True,
            "url": "https://singsong.douglashalse.com",
        }
        assert prep.kicks == before + 1
        assert store.state.now_playing.tier is Tier.VOCAL_SYNCED  # playing song untouched
        requeued = store.find_song(queued_id)
        assert requeued is not None and requeued.phase is Phase.QUEUED
        assert requeued.tier is None and requeued.progress == 0

        # Saving the same values again neither requeues nor kicks.
        again = client.patch(
            "/api/setup",
            json={
                "remover_location": "remote",
                "remover_remote_url": "https://singsong.douglashalse.com",
                "remover_remote_token": "sekret",
            },
        )
        assert again.status_code == 200
        assert prep.kicks == before + 1

        # Back to local processing, clearing the remote URL and token.
        cleared = client.patch(
            "/api/setup",
            json={"remover_location": "local", "remover_remote_url": None, "remover_remote_token": None},
        )
        assert cleared.status_code == 200
        assert cleared.json()["config"]["remover_location"] == "local"
        assert cleared.json()["config"]["remover_remote_url"] is None
        assert cleared.json()["config"]["remover_remote_token"] is None
        assert cleared.json()["vocal_remover"]["remote"] == {"configured": False, "url": None}
        assert prep.kicks == before + 2

        bad_url = client.patch("/api/setup", json={"remover_remote_url": "ftp://singsong.example.com"})
        assert bad_url.status_code == 422
        bad_location = client.patch("/api/setup", json={"remover_location": "cloud"})
        assert bad_location.status_code == 422
        null_location = client.patch("/api/setup", json={"remover_location": None})
        assert null_location.status_code == 422


def test_remote_remover_test_endpoint_probes_typed_or_saved_values(tmp_path, monkeypatch):
    calls = []

    def fake_check(url, token=None, **kwargs):
        calls.append((url, token))
        return {"ok": True, "message": "Remote vocal remover ready (0.3.0; no LLM configured)."}

    monkeypatch.setattr("singsong.app.check_remote_remover", fake_check)
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        typed = client.post(
            "/api/remover/remote/test", json={"url": " singsong.example.com ", "token": " tok "}
        )
        assert typed.status_code == 200
        assert typed.json()["ok"] is True
        assert calls[-1] == ("singsong.example.com", "tok")

        setup.update(remover_remote_url="saved.example.com", remover_remote_token="saved-token")
        saved = client.post("/api/remover/remote/test", json={})
        assert saved.status_code == 200
        assert calls[-1] == ("https://saved.example.com", "saved-token")

        empty = client.post("/api/remover/remote/test", json={})
        assert empty.status_code == 200
        setup.update(remover_remote_url=None, remover_remote_token=None)
        cleared = client.post("/api/remover/remote/test", json={})
        assert cleared.status_code == 200
        assert calls[-1] == (None, None)


def test_create_app_wraps_the_local_and_remote_removers_in_a_choice(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    setup = SetupStore(tmp_path / "config.json")
    setup.update(
        backing_mode="vocal_remover",
        remover_location="remote",
        remover_remote_url="singsong.example.com",
    )
    app = create_app(
        Settings(data_dir=data_dir, port=8765),
        setup_store=setup,
        prep=FakePrep(),
        remover_installer=FakeInstaller(),
        youtube=FakeYouTube(),
    )
    with TestClient(app) as client:
        body = client.get("/api/setup").json()
    assert body["vocal_remover"]["available"] is True
    assert body["vocal_remover"]["reason"] is None
    assert body["vocal_remover"]["remote"] == {
        "configured": True,
        "url": "https://singsong.example.com",
    }
    assert "available" in body["vocal_remover"]["local"]


def test_update_endpoints_need_the_desktop_shell(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        assert client.get("/api/update").json() == {
            "state": "idle",
            "version": None,
            "downloaded": 0,
            "total": 0,
            "error": None,
            "shell": False,
            "current": __version__,
        }
        refused = client.post("/api/update/install", json={})
        assert refused.status_code == 409
        assert "desktop app" in refused.json()["detail"]
        assert client.post("/api/update/report", json={"state": "idle"}).status_code == 200
    with TestClient(app, client=("192.168.1.20", 50000)) as remote:
        assert remote.get("/api/update").status_code == 403
        assert remote.post("/api/update/install", json={}).status_code == 403
        assert remote.post("/api/update/report", json={"state": "idle"}).status_code == 403


def test_update_bridge_roundtrip_with_desktop_shell(tmp_path, monkeypatch):
    monkeypatch.setenv("APPIMAGE", "/home/douglas/Applications/SingSong.AppImage")
    shell = ShellContext(app_exe="/home/douglas/Applications/SingSong.AppImage")
    app, prep, youtube, store, setup, firewall = make_app(tmp_path, shell=shell)
    with TestClient(app) as client:
        status = client.get("/api/update").json()
        assert status["shell"] is True
        assert status["state"] == "idle"

        started = client.post("/api/update/install", json={"version": "0.3.2"}).json()
        assert started["state"] == "requested"
        assert started["version"] == "0.3.2"
        assert started["downloaded"] == 0 and started["total"] == 0
        # Clicking again while a request is active does not restart the sequence.
        assert client.post("/api/update/install", json={"version": "0.3.2"}).json()["state"] == "requested"

        downloading = client.post(
            "/api/update/report",
            json={"state": "downloading", "version": "0.3.2", "downloaded": 1000, "total": 4000},
        ).json()
        assert downloading["state"] == "downloading"
        assert downloading["downloaded"] == 1000 and downloading["total"] == 4000
        assert downloading["error"] is None

        installing = client.post("/api/update/report", json={"state": "installing"}).json()
        assert installing["state"] == "installing"
        restarting = client.post("/api/update/report", json={"state": "restarting"}).json()
        assert restarting["state"] == "restarting"
        assert client.get("/api/update").json()["state"] == "restarting"
        # An active request is never re-queued by another install click.
        assert client.post("/api/update/install", json={}).json()["state"] == "restarting"
        # Another report without counters keeps the last progress numbers.
        assert client.post("/api/update/report", json={"state": "downloading"}).json()["downloaded"] == 1000


def test_update_report_errors_and_reset(tmp_path, monkeypatch):
    monkeypatch.setenv("APPIMAGE", "/opt/singsong/SingSong.AppImage")
    shell = ShellContext(app_exe="/opt/singsong/singsong")
    app, prep, youtube, store, setup, firewall = make_app(tmp_path, shell=shell)
    with TestClient(app) as client:
        client.post("/api/update/install", json={"version": "0.3.2"})
        failed = client.post(
            "/api/update/report",
            json={"state": "error", "error": "signature verification failed"},
        ).json()
        assert failed["state"] == "error"
        assert failed["error"] == "signature verification failed"
        # After a failure a new install request is accepted again.
        retry = client.post("/api/update/install", json={"version": "0.3.2"}).json()
        assert retry["state"] == "requested"
        assert retry["error"] is None

        default_error = client.post("/api/update/report", json={"state": "error", "error": ""}).json()
        assert default_error["error"] == "The update failed."
        idle = client.post("/api/update/report", json={"state": "idle"}).json()
        assert idle["state"] == "idle"
        assert idle["error"] is None and idle["version"] is None
        assert idle["downloaded"] == 0 and idle["total"] == 0

        assert client.post("/api/update/report", json={"state": "flying"}).status_code == 422


def test_update_install_accepts_an_empty_body(tmp_path, monkeypatch):
    monkeypatch.setenv("APPIMAGE", "/opt/singsong/SingSong.AppImage")
    shell = ShellContext(app_exe="/opt/singsong/singsong")
    app, prep, youtube, store, setup, firewall = make_app(tmp_path, shell=shell)
    with TestClient(app) as client:
        body = client.post("/api/update/install").json()
        assert body["state"] == "requested"
        assert body["version"] is None


def test_update_install_needs_an_appimage_on_linux(tmp_path, monkeypatch):
    import sys

    shell = ShellContext(app_exe="/usr/bin/singsong")
    app, prep, youtube, store, setup, firewall = make_app(tmp_path, shell=shell)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.delenv("APPIMAGE", raising=False)
    with TestClient(app) as client:
        assert client.get("/api/update").json()["shell"] is False
        refused = client.post("/api/update/install", json={})
        assert refused.status_code == 409
    monkeypatch.setenv("APPIMAGE", "/home/douglas/Applications/SingSong.AppImage")
    with TestClient(app) as client:
        assert client.get("/api/update").json()["shell"] is True
        assert client.post("/api/update/install", json={}).json()["state"] == "requested"


def test_update_install_detects_the_appimage_mount_point(tmp_path, monkeypatch):
    import sys

    # The desktop shell strips APPIMAGE from the sidecar environment; the AppImage mount
    # point in --app-exe is what identifies an AppImage install.
    shell = ShellContext(app_exe="/tmp/.mount_SingSoAbCdEf/usr/bin/singsong")
    app, prep, youtube, store, setup, firewall = make_app(tmp_path, shell=shell)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.delenv("APPIMAGE", raising=False)
    with TestClient(app) as client:
        assert client.get("/api/update").json()["shell"] is True
        assert client.post("/api/update/install", json={}).json()["state"] == "requested"


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def get_json(url, headers=None):
    request = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(request, timeout=5) as response:
        return response.status, json.loads(response.read())


def test_share_remover_serves_the_worker_api_for_other_hosts(tmp_path):
    port = free_port()
    app, *rest = make_app(tmp_path)
    with TestClient(app) as client:
        response = client.patch(
            "/api/setup",
            json={"remover_share": True, "remover_share_port": port, "remover_share_token": "sekrit"},
        )
        assert response.status_code == 200
        share = response.json()["vocal_remover"]["share"]
        assert share["enabled"] is True
        assert share["running"] is True and share["error"] is None
        assert share["url"] == f"http://192.168.1.50:{port}"
        assert share["token"] is True
        with pytest.raises(urllib.error.HTTPError) as denied:
            get_json(f"http://127.0.0.1:{port}/api/health")
        assert denied.value.code == 401
        status, health = get_json(
            f"http://127.0.0.1:{port}/api/health", {"Authorization": "Bearer sekrit"}
        )
        assert status == 200
        assert health["app"] == "singsong-remover"
        assert health["status"] == "ready"
        off = client.patch("/api/setup", json={"remover_share": False})
        assert off.json()["vocal_remover"]["share"]["running"] is False
    with pytest.raises(OSError):
        get_json(f"http://127.0.0.1:{port}/api/health", {"Authorization": "Bearer sekrit"})


def test_share_remover_reports_a_port_conflict(tmp_path):
    busy = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    busy.bind(("0.0.0.0", 0))
    busy.listen(1)
    port = busy.getsockname()[1]
    try:
        app, *rest = make_app(tmp_path)
        with TestClient(app) as client:
            response = client.patch(
                "/api/setup", json={"remover_share": True, "remover_share_port": port}
            )
            share = response.json()["vocal_remover"]["share"]
            assert share["enabled"] is True
            assert share["running"] is False
            assert share["error"] == f"Port {port} is already in use."
    finally:
        busy.close()


def test_share_remover_needs_the_local_vocal_remover(tmp_path):
    app, *rest = make_app(
        tmp_path, remover=FakeRemover(available=False, reason="Vocal remover is not installed yet.")
    )
    with TestClient(app) as client:
        response = client.patch(
            "/api/setup", json={"remover_share": True, "remover_share_port": free_port()}
        )
        share = response.json()["vocal_remover"]["share"]
        assert share["enabled"] is True
        assert share["running"] is False
        assert share["error"] == "Install the vocal remover on this PC first."


def test_share_remover_starts_from_saved_config_and_stops_with_the_app(tmp_path):
    port = free_port()
    setup = SetupStore(tmp_path / "config.json")
    setup.update(remover_share=True, remover_share_port=port)
    app, *rest = make_app(tmp_path)
    with TestClient(app) as client:
        share = client.get("/api/setup").json()["vocal_remover"]["share"]
        assert share["running"] is True
        status, health = get_json(f"http://127.0.0.1:{port}/api/health")
        assert status == 200 and health["status"] == "ready"
    with pytest.raises(OSError):
        get_json(f"http://127.0.0.1:{port}/api/health")


def test_share_remover_validates_the_port_and_opens_its_firewall_port(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        bad = client.patch("/api/setup", json={"remover_share": True, "remover_share_port": 70000})
        assert bad.status_code == 422
        assert "remover_share_port" in bad.json()["detail"]
        opened = client.post("/api/remover/share/firewall")
        assert opened.status_code == 200
        assert opened.json()["port"] == 8790
        assert opened.json()["started"] is True
        assert firewall.calls[-1] == 8790
    remote = TestClient(app, client=("192.168.1.20", 50000))
    with remote:
        assert remote.patch("/api/setup", json={"remover_share": True}).status_code == 403
        assert remote.post("/api/remover/share/firewall").status_code == 403


def test_queue_records_singer_and_advance_adds_history(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        added = client.post(
            "/api/queue",
            json={
                "room": "ABCD",
                "singer": "Alex",
                "device": "device-1",
                "song": song_json("origAAAAAAA"),
            },
        ).json()
        assert added["now_playing"]["singer"] == "Alex"
        client.post(
            "/api/queue",
            json={
                "room": "ABCD",
                "singer": "Jordan",
                "device": "device-2",
                "song": song_json("origBBBBBBB", title="Other"),
            },
        )
        advanced = client.post("/api/host/advance?room=ABCD").json()
    assert advanced["now_playing"]["singer"] == "Jordan"
    assert [entry["video_id"] for entry in advanced["history"]] == ["origAAAAAAA"]
    assert advanced["history"][0]["singer"] == "Alex"
    assert "added_by" not in added["now_playing"]
    assert "device-1" not in json.dumps(advanced)


def test_remove_waiting_song_only_by_owning_device(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        client.post(
            "/api/queue",
            json={"room": "ABCD", "device": "device-1", "song": song_json("origAAAAAAA")},
        )
        second = client.post(
            "/api/queue",
            json={
                "room": "ABCD",
                "device": "device-2",
                "song": song_json("origBBBBBBB", title="Other"),
            },
        ).json()
        waiting_id = second["queue"][0]["id"]

        other = client.delete(f"/api/queue/{waiting_id}?room=ABCD&device=device-1")
        assert other.status_code == 403
        assert "phone" in other.json()["detail"].lower()
        anonymous = client.delete(f"/api/queue/{waiting_id}?room=ABCD")
        assert anonymous.status_code == 403
        own = client.delete(f"/api/queue/{waiting_id}?room=ABCD&device=device-2")
        assert own.status_code == 200 and own.json()["queue"] == []


def test_restore_removed_song_at_index(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        client.post(
            "/api/queue", json={"room": "ABCD", "song": song_json("origAAAAAAA")}
        )
        client.post(
            "/api/queue",
            json={
                "room": "ABCD",
                "singer": "Jordan",
                "device": "device-2",
                "song": song_json("origBBBBBBB", title="Other"),
            },
        )
        client.post(
            "/api/queue",
            json={"room": "ABCD", "song": song_json("origCCCCCCC", title="Third")},
        )
        state = client.get("/api/state", params={"room": "ABCD"}).json()
        removed_id = state["queue"][0]["id"]
        removed = client.delete(f"/api/queue/{removed_id}?room=ABCD&device=device-2").json()
        assert [item["video_id"] for item in removed["queue"]] == ["origCCCCCCC"]
        restored = client.post(
            "/api/queue",
            json={
                "room": "ABCD",
                "index": 0,
                "singer": "Jordan",
                "device": "device-2",
                "song": song_json("origBBBBBBB", title="Other"),
            },
        )
        assert restored.status_code == 201
        body = restored.json()
    assert [item["video_id"] for item in body["queue"]] == [
        "origBBBBBBB",
        "origCCCCCCC",
    ]
    assert body["queue"][0]["singer"] == "Jordan"


def test_lookup_endpoint_resolves_youtube_links(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        ok = client.get(
            "/api/lookup", params={"room": "ABCD", "url": "https://youtu.be/origAAAAAAA"}
        )
        bad = client.get(
            "/api/lookup",
            params={"room": "ABCD", "url": "https://example.com/watch?v=origAAAAAAA"},
        )
    assert ok.status_code == 200
    body = ok.json()
    assert [item["video_id"] for item in body["results"]] == ["origAAAAAAA"]
    assert ("lookup", "origAAAAAAA") in youtube.queries
    assert bad.status_code == 400


def test_lookup_endpoint_reports_gateway_failure(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path, fail_search=True)
    with TestClient(app) as client:
        response = client.get(
            "/api/lookup", params={"room": "ABCD", "url": "origAAAAAAA"}
        )
    assert response.status_code == 502


def test_guest_can_skip_own_song_and_response_carries_guest_control_flag(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        first = client.post(
            "/api/queue",
            json={
                "room": "ABCD",
                "device": "device-1",
                "singer": "Alex",
                "song": song_json("origAAAAAAA"),
            },
        ).json()
        assert first["guest_control"] is False
        client.post(
            "/api/queue",
            json={
                "room": "ABCD",
                "device": "device-2",
                "singer": "Jordan",
                "song": song_json("origBBBBBBB", title="Other"),
            },
        )
        now_id = first["now_playing"]["id"]
        other = client.post(
            "/api/queue/skip", json={"room": "ABCD", "device": "device-2", "song_id": now_id}
        )
        assert other.status_code == 403
        anonymous = client.post("/api/queue/skip", json={"room": "ABCD", "song_id": now_id})
        assert anonymous.status_code == 403
        stale = client.post(
            "/api/queue/skip", json={"room": "ABCD", "device": "device-1", "song_id": "wrong"}
        )
        assert stale.status_code == 409
        skipped = client.post(
            "/api/queue/skip", json={"room": "ABCD", "device": "device-1", "song_id": now_id}
        )
        assert skipped.status_code == 200
        body = skipped.json()
        assert body["now_playing"]["video_id"] == "origBBBBBBB"
        assert [entry["video_id"] for entry in body["history"]] == ["origAAAAAAA"]
        assert body["guest_control"] is False
        second_skip = client.post(
            "/api/queue/skip", json={"room": "ABCD", "device": "device-2"}
        )
        assert second_skip.status_code == 200
        assert second_skip.json()["now_playing"] is None
        nothing = client.post("/api/queue/skip", json={"room": "ABCD", "device": "device-1"})
        assert nothing.status_code == 409


def test_guest_control_setting_allows_any_guest_to_skip_and_remove(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        client.post(
            "/api/queue",
            json={"room": "ABCD", "device": "device-1", "song": song_json("origAAAAAAA")},
        )
        waiting = client.post(
            "/api/queue",
            json={
                "room": "ABCD",
                "device": "device-2",
                "song": song_json("origBBBBBBB", title="Other"),
            },
        ).json()
        waiting_id = waiting["queue"][0]["id"]
        denied = client.delete(f"/api/queue/{waiting_id}?room=ABCD&device=device-3")
        assert denied.status_code == 403

        patched = client.patch("/api/setup", json={"guest_control": True})
        assert patched.status_code == 200
        assert patched.json()["config"]["guest_control"] is True

        removed = client.delete(f"/api/queue/{waiting_id}?room=ABCD&device=device-3")
        assert removed.status_code == 200
        assert removed.json()["queue"] == []
        assert removed.json()["guest_control"] is True

        client.post(
            "/api/queue",
            json={"room": "ABCD", "device": "device-2", "song": song_json("origCCCCCCC", title="Third")},
        )
        skipped = client.post("/api/queue/skip", json={"room": "ABCD", "device": "device-3"})
        assert skipped.status_code == 200
        assert skipped.json()["now_playing"]["video_id"] == "origCCCCCCC"

        patched_off = client.patch("/api/setup", json={"guest_control": False})
        assert patched_off.status_code == 200
        assert patched_off.json()["config"]["guest_control"] is False
        refused = client.post("/api/queue/skip", json={"room": "ABCD", "device": "device-3"})
        assert refused.status_code == 403


def test_guest_transport_requests_reach_the_host_stream_and_clear_on_ack(tmp_path):
    store = RoomStore(tmp_path / "state.json", room_code="ABCD")
    hub = EventHub()
    app = create_app(
        Settings(data_dir=tmp_path, port=8765),
        store=store,
        hub=hub,
        prep=FakePrep(),
        youtube=FakeYouTube(),
        setup_store=SetupStore(tmp_path / "config.json"),
        firewall_requester=FakeFirewall(),
        firewall_info=FakeFirewallInfo(),
    )
    queue = hub.subscribe()

    def drain():
        messages = []
        while True:
            try:
                messages.append(json.loads(queue.get_nowait()))
            except asyncio.QueueEmpty:
                return messages

    with TestClient(app) as client:
        first = client.post(
            "/api/queue",
            json={"room": "ABCD", "device": "device-1", "song": song_json("origAAAAAAA")},
        ).json()
        now_id = first["now_playing"]["id"]
        client.post(
            "/api/queue",
            json={
                "room": "ABCD",
                "device": "device-2",
                "song": song_json("origBBBBBBB", title="Other"),
            },
        )
        drain()

        denied = client.post(
            "/api/queue/transport",
            json={"room": "ABCD", "device": "device-2", "song_id": now_id, "action": "pause"},
        )
        assert denied.status_code == 403
        anonymous = client.post(
            "/api/queue/transport",
            json={"room": "ABCD", "song_id": now_id, "action": "pause"},
        )
        assert anonymous.status_code == 403
        stale = client.post(
            "/api/queue/transport",
            json={"room": "ABCD", "device": "device-1", "song_id": "gone", "action": "pause"},
        )
        assert stale.status_code == 409
        bad = client.post(
            "/api/queue/transport",
            json={"room": "ABCD", "device": "device-1", "action": "skip"},
        )
        assert bad.status_code == 422
        assert drain() == []

        paused = client.post(
            "/api/queue/transport",
            json={"room": "ABCD", "device": "device-1", "song_id": now_id, "action": "pause"},
        )
        assert paused.status_code == 200
        request = paused.json()["transport"]
        assert request["action"] == "pause"
        assert request["song_id"] == now_id
        assert [message.get("transport", {}).get("action") for message in drain()] == ["pause"]

        back = client.post(
            "/api/queue/transport",
            json={"room": "ABCD", "device": "device-1", "action": "back"},
        ).json()
        assert back["transport"]["id"] == request["id"] + 1
        assert back["transport"]["action"] == "back"
        drain()

        # A late ack for an older request leaves the newer one pending.
        client.post("/api/host/transport/ack?room=ABCD", json={"id": request["id"]})
        play = client.post(
            "/api/queue/transport", json={"room": "ABCD", "device": "device-1", "action": "play"}
        ).json()
        assert play["transport"]["id"] == request["id"] + 2
        drain()
        acked = client.post("/api/host/transport/ack?room=ABCD", json={"id": request["id"] + 2})
        assert acked.status_code == 200
        # The host's next playback report broadcasts the guest payload without the acked request.
        client.post(
            "/api/host/playback?room=ABCD",
            json={"song_id": now_id, "playing": True, "position_sec": 4.0},
        )
        assert [message["playing"] for message in drain()] == [True]
        assert "transport" not in client.get("/api/room").json()["state"]

        # Queue control opens the same transport requests to every guest.
        client.patch("/api/setup", json={"guest_control": True})
        drain()
        other = client.post(
            "/api/queue/transport",
            json={"room": "ABCD", "device": "device-2", "action": "back"},
        )
        assert other.status_code == 200
        assert other.json()["transport"]["action"] == "back"
        drain()

        for _ in range(2):
            client.post("/api/queue/skip", json={"room": "ABCD", "device": "device-1"})
        nothing = client.post(
            "/api/queue/transport", json={"room": "ABCD", "device": "device-1", "action": "pause"}
        )
        assert nothing.status_code == 409


def test_guest_controls_follow_the_restored_song_after_back(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        first = client.post(
            "/api/queue",
            json={"room": "ABCD", "device": "device-1", "song": song_json("origAAAAAAA")},
        ).json()
        client.post(
            "/api/queue",
            json={"room": "ABCD", "device": "device-2", "song": song_json("origBBBBBBB", title="Other")},
        )
        now_id = first["now_playing"]["id"]
        client.post("/api/host/advance?room=ABCD")
        back = client.post("/api/host/previous?room=ABCD").json()
        assert back["went_back"] is True
        assert back["now_playing"]["id"] == now_id
        restored = client.post(
            "/api/queue/transport",
            json={"room": "ABCD", "device": "device-1", "song_id": now_id, "action": "pause"},
        )
        assert restored.status_code == 200
        interrupted_id = back["queue"][0]["id"]
        refused = client.delete(f"/api/queue/{interrupted_id}?room=ABCD&device=device-1")
        assert refused.status_code == 403
        removed = client.delete(f"/api/queue/{interrupted_id}?room=ABCD&device=device-2")
        assert removed.status_code == 200


def test_theme_reaches_room_guest_state_and_display_without_touching_prep(tmp_path):
    ids = iter([f"s{i}" for i in range(1, 10)])
    store = RoomStore(
        tmp_path / "state.json", room_code="ABCD", id_factory=lambda: next(ids)
    )
    setup = SetupStore(tmp_path / "config.json")
    hub = EventHub()
    prep = FakePrep()
    app = create_app(
        Settings(data_dir=tmp_path, port=8765),
        store=store,
        hub=hub,
        prep=prep,
        youtube=FakeYouTube(),
        setup_store=setup,
        firewall_requester=FakeFirewall(),
        firewall_info=FakeFirewallInfo(),
    )
    queue = hub.subscribe()

    def drain():
        messages = []
        while True:
            try:
                messages.append(json.loads(queue.get_nowait()))
            except asyncio.QueueEmpty:
                return messages

    with TestClient(app) as client:
        assert client.get("/api/room").json()["theme"] == "midnight"
        added = client.post(
            "/api/queue", json={"room": "ABCD", "song": song_json("origAAAAAAA")}
        ).json()
        assert added["theme"] == "midnight"
        snapshot = client.get("/api/display", params={"room": "ABCD"}).json()
        assert snapshot["theme"] == "midnight"
        drain()
        kicks = prep.kicks

        patched = client.patch("/api/setup", json={"theme": "stage-lights"})
        assert patched.status_code == 200
        assert patched.json()["config"]["theme"] == "stage-lights"
        assert setup.config.theme == "stage-lights"
        assert [message["theme"] for message in drain()] == ["stage-lights"]
        assert prep.kicks == kicks
        assert client.get("/api/room").json()["theme"] == "stage-lights"
        assert (
            client.get("/api/display", params={"room": "ABCD"}).json()["theme"]
            == "stage-lights"
        )
        later = client.post(
            "/api/queue",
            json={"room": "ABCD", "song": song_json("origBBBBBBB", title="Other")},
        ).json()
        assert later["theme"] == "stage-lights"

        bad = client.patch("/api/setup", json={"theme": "synthwave"})
        assert bad.status_code == 422
        assert setup.config.theme == "stage-lights"
        null_theme = client.patch("/api/setup", json={"theme": None})
        assert null_theme.status_code == 422


def test_remover_install_endpoint_fetches_only_the_speech_runtime(tmp_path):
    class SpeechInstaller(FakeInstaller):
        def __init__(self):
            super().__init__()
            self.ready = False

        def speech_runtime_ready(self):
            return self.ready

    remover = FakeRemover(available=True, asr=False)
    installer = SpeechInstaller()
    app = create_app(
        Settings(data_dir=tmp_path, port=8765),
        setup_store=SetupStore(tmp_path / "config.json"),
        prep=FakePrep(),
        remover=remover,
        remover_installer=installer,
    )
    with TestClient(app) as client:
        response = client.post("/api/remover/install")
        assert response.status_code == 200
        body = response.json()
        assert body["vocal_remover"]["asr"]["installable"] is True
        assert body["vocal_remover"]["install"]["state"] == "installing"
        assert installer.starts == [remover.refresh]
        assert installer.speech_only_starts == [True]

        installer.ready = True
        installer.status_value = {"state": "idle", "percent": 0, "stage": "", "error": None}
        again = client.post("/api/remover/install")
        assert again.status_code == 200
    assert len(installer.starts) == 1


def test_vocal_detector_prefetch_only_starts_for_the_real_detector(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from singsong import app as app_module

    calls = []

    def fake_prefetch(models_dir):
        calls.append(models_dir)
        return "thread"

    monkeypatch.setattr(app_module, "prefetch_vocal_detector_model", fake_prefetch)
    settings = SimpleNamespace(models_dir=tmp_path / "models")
    assert app_module.prefetch_vocal_detector_model_if_needed(settings, object()) is False
    assert calls == []
    assert app_module.prefetch_vocal_detector_model_if_needed(settings, None) is True
    assert calls == [tmp_path / "models"]


def test_autostart_speech_runtime_fetches_when_the_default_engine_needs_it(tmp_path, monkeypatch):
    from singsong.app import autostart_speech_runtime
    from singsong.setup import SetupConfig

    monkeypatch.delenv("SINGSONG_LLM_BASE_URL", raising=False)
    python = tmp_path / "python.exe"
    python.write_bytes(b"")

    class Remover:
        def __init__(self, *, available=True):
            self.python = python
            self.available = available

        def status(self):
            return FakeRemoverStatus(available=self.available)

        def refresh(self):
            pass

    class Installer:
        def __init__(self, *, ready=False, installable=True, state="idle"):
            self.ready = ready
            self.installable_value = installable
            self.state_value = state
            self.starts = []

        def speech_runtime_ready(self):
            return self.ready

        def installable(self):
            return self.installable_value

        def status(self):
            return {"state": self.state_value, "percent": 0, "stage": "", "error": None}

        def start(self, on_done=None, *, speech_only=False):
            self.starts.append((on_done, speech_only))
            return True

    class VenvInstaller(Installer):
        def __init__(self):
            super().__init__()
            self.project_dir = tmp_path / "neural_karaoke"

    remover = Remover()
    config = SetupConfig()
    assert config.lyrics_source == "qwen_asr"
    installer = Installer()
    assert autostart_speech_runtime(installer, remover, config) is True
    assert installer.starts == [(remover.refresh, True)]

    assert autostart_speech_runtime(Installer(ready=True), remover, config) is False
    assert autostart_speech_runtime(Installer(installable=False), remover, config) is False
    assert autostart_speech_runtime(Installer(state="installing"), remover, config) is False
    assert autostart_speech_runtime(installer, Remover(available=False), config) is False
    assert autostart_speech_runtime(None, remover, config) is False
    # A data folder without an installed remover environment (dev checkouts, tests) never fetches.
    assert autostart_speech_runtime(VenvInstaller(), remover, config) is False

    quiet = SetupConfig(lyrics_source="raw_whisper")
    assert autostart_speech_runtime(Installer(), remover, quiet) is False
    shared = SetupConfig(lyrics_source="raw_whisper", remover_share=True)
    assert autostart_speech_runtime(Installer(), remover, shared) is True

    remote = SetupConfig(remover_location="remote", remover_remote_url="https://worker.example.com")
    assert autostart_speech_runtime(Installer(), remover, remote) is False


def test_patch_setup_starts_the_speech_runtime_when_it_becomes_needed(tmp_path):
    python = tmp_path / "python.exe"
    python.write_bytes(b"")

    class LocalRemover(FakeRemover):
        def __init__(self):
            super().__init__(available=True)
            self.python = python

    class SpeechInstaller(FakeInstaller):
        def __init__(self):
            super().__init__()
            self.ready = False

        def speech_runtime_ready(self):
            return self.ready

    remote_dir = tmp_path / "remote"
    remote_dir.mkdir()
    setup_remote = SetupStore(remote_dir / "config.json")
    setup_remote.update(remover_location="remote", remover_remote_url="http://worker.example:8790")
    remover = LocalRemover()
    installer = SpeechInstaller()
    app = create_app(
        Settings(data_dir=remote_dir, port=8765),
        setup_store=setup_remote,
        prep=FakePrep(),
        remover=remover,
        remover_installer=installer,
    )
    with TestClient(app) as client:
        assert installer.speech_only_starts == []
        patched = client.patch("/api/setup", json={"remover_location": "local"})
        assert patched.status_code == 200
        assert installer.starts == [remover.refresh]
        assert installer.speech_only_starts == [True]
        assert patched.json()["vocal_remover"]["install"]["state"] == "installing"
        installer.ready = True
        installer.status_value = {"state": "idle", "percent": 0, "stage": "", "error": None}
        again = client.patch("/api/setup", json={"remover_location": "local"})
        assert again.status_code == 200
        assert installer.speech_only_starts == [True]

    local_dir = tmp_path / "local"
    local_dir.mkdir()
    setup_local = SetupStore(local_dir / "config.json")
    setup_local.update(lyrics_source="raw_whisper")
    remover_b = LocalRemover()
    installer_b = SpeechInstaller()
    app_b = create_app(
        Settings(data_dir=local_dir, port=8765),
        setup_store=setup_local,
        prep=FakePrep(),
        remover=remover_b,
        remover_installer=installer_b,
    )
    with TestClient(app_b) as client:
        assert installer_b.speech_only_starts == []
        patched = client.patch("/api/setup", json={"lyrics_source": "qwen_asr"})
        assert patched.status_code == 200
        assert installer_b.speech_only_starts == [True]


def test_patch_force_generated_lyrics_requeues_waiting_songs(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        payload = client.get("/api/setup").json()
        assert payload["config"]["force_generated_lyrics"] is False
        first = client.post(
            "/api/queue", json={"room": "ABCD", "song": song_json("origAAAAAAA")}
        ).json()
        second = client.post(
            "/api/queue",
            json={"room": "ABCD", "song": song_json("origBBBBBBB", title="Other")},
        ).json()
        now_id = first["now_playing"]["id"]
        queued_id = second["queue"][0]["id"]
        store.update_song(
            now_id, phase=Phase.READY, tier=Tier.INSTRUMENTAL_GENERATED, playback=Playback.GENERATED, progress=100
        )
        store.update_song(
            queued_id, phase=Phase.READY, tier=Tier.INSTRUMENTAL_GENERATED, playback=Playback.GENERATED, progress=100
        )
        before = prep.kicks

        patched = client.patch("/api/setup", json={"force_generated_lyrics": True})
        assert patched.status_code == 200
        assert patched.json()["config"]["force_generated_lyrics"] is True
        assert prep.kicks == before + 1
        assert store.state.now_playing.tier is Tier.INSTRUMENTAL_GENERATED
        requeued = store.find_song(queued_id)
        assert requeued is not None
        assert requeued.phase is Phase.QUEUED
        assert requeued.tier is None and requeued.progress == 0

        again = client.patch("/api/setup", json={"force_generated_lyrics": True})
        assert again.status_code == 200
        assert prep.kicks == before + 1

        bad = client.patch("/api/setup", json={"force_generated_lyrics": None})
        assert bad.status_code == 422



def test_search_levels_endpoint_resolves_rows_through_the_probe_service(tmp_path):
    class FakeLevels:
        def __init__(self):
            self.calls = []

        def resolve(self, rows):
            self.calls.append(rows)
            return {
                "levels": {rows[0].video_id: "line", rows[1].video_id: "none"},
                "pending": [],
                "rate_limited": False,
                "retry_after": None,
            }

    levels = FakeLevels()
    app, *rest = make_app(tmp_path, lyrics_levels=levels)
    with TestClient(app) as client:
        response = client.post(
            "/api/search/levels",
            json={
                "room": "ABCD",
                "rows": [
                    {
                        "video_id": "origAAAAAAA",
                        "artist": "Queen",
                        "title": "Bohemian Rhapsody",
                        "duration_sec": 355,
                    },
                    {"video_id": "instBBBBBBB", "artist": "", "title": "", "duration_sec": 0},
                ],
            },
        )
    assert response.status_code == 200
    # The default test remover is available and backing mode is vocal_remover, so the LRCLIB
    # miss reads as generated lyrics; the matched row keeps its provider level.
    assert response.json() == {
        "levels": {"origAAAAAAA": "line", "instBBBBBBB": "generated"},
        "pending": [],
        "rate_limited": False,
        "retry_after": None,
    }
    assert len(levels.calls) == 1
    assert [row.artist for row in levels.calls[0]] == ["Queen", ""]
    assert levels.calls[0][0].duration_sec == 355


def test_search_levels_keeps_no_lyrics_when_the_remover_will_not_run(tmp_path):
    class FakeLevels:
        def resolve(self, rows):
            return {
                "levels": {row.video_id: "none" for row in rows},
                "pending": [],
                "rate_limited": False,
                "retry_after": None,
            }

    def ask(app):
        with TestClient(app) as client:
            response = client.post(
                "/api/search/levels",
                json={
                    "room": "ABCD",
                    "rows": [
                        {
                            "video_id": "instBBBBBBB",
                            "artist": "Band",
                            "title": "Song",
                            "duration_sec": 200,
                        }
                    ],
                },
            )
        assert response.status_code == 200
        return response.json()["levels"]

    instrumental_dir = tmp_path / "instrumental"
    instrumental_dir.mkdir()
    app, *rest = make_app(instrumental_dir, lyrics_levels=FakeLevels())
    rest[3].update(backing_mode="instrumental_search")
    assert ask(app) == {"instBBBBBBB": "none"}

    missing_dir = tmp_path / "missing"
    missing_dir.mkdir()
    app, *rest = make_app(
        missing_dir,
        remover=FakeRemover(available=False, reason="Vocal remover is not installed yet."),
        lyrics_levels=FakeLevels(),
    )
    assert ask(app) == {"instBBBBBBB": "none"}

    ready_dir = tmp_path / "ready"
    ready_dir.mkdir()
    app, *rest = make_app(ready_dir, lyrics_levels=FakeLevels())
    assert ask(app) == {"instBBBBBBB": "generated"}


def test_search_levels_rejects_unknown_rooms_and_oversized_batches(tmp_path):
    class FakeLevels:
        def resolve(self, rows):
            raise AssertionError("must not resolve")

    app, *rest = make_app(tmp_path, lyrics_levels=FakeLevels())
    with TestClient(app) as client:
        bad_room = client.post("/api/search/levels", json={"room": "NOPE", "rows": []})
        too_many = client.post(
            "/api/search/levels",
            json={
                "room": "ABCD",
                "rows": [
                    {"video_id": "v", "artist": "", "title": "", "duration_sec": 1}
                ]
                * 13,
            },
        )
    assert bad_room.status_code == 403
    assert too_many.status_code == 422


def test_patch_web_lyrics_requeues_waiting_songs(tmp_path):
    app, prep, youtube, store, setup, firewall = make_app(tmp_path)
    with TestClient(app) as client:
        payload = client.get("/api/setup").json()
        assert payload["config"]["web_lyrics"] is True
        first = client.post("/api/queue", json={"room": "ABCD", "song": song_json("origAAAAAAA")}).json()
        second = client.post(
            "/api/queue", json={"room": "ABCD", "song": song_json("origBBBBBBB", title="Other")}
        ).json()
        now_id = first["now_playing"]["id"]
        queued_id = second["queue"][0]["id"]
        store.update_song(
            now_id, phase=Phase.READY, tier=Tier.INSTRUMENTAL_GENERATED, playback=Playback.GENERATED, progress=100
        )
        store.update_song(
            queued_id, phase=Phase.READY, tier=Tier.INSTRUMENTAL_GENERATED, playback=Playback.GENERATED, progress=100
        )
        before = prep.kicks
        patched = client.patch("/api/setup", json={"web_lyrics": False})
        assert patched.status_code == 200
        assert patched.json()["config"]["web_lyrics"] is False
        assert prep.kicks == before + 1
        requeued = store.find_song(queued_id)
        assert requeued is not None and requeued.phase is Phase.QUEUED
        again = client.patch("/api/setup", json={"web_lyrics": False})
        assert again.status_code == 200
        assert prep.kicks == before + 1
