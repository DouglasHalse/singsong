from fastapi.testclient import TestClient

from singsong.app import create_app
from singsong.config import Settings
from singsong.events import EventHub
from singsong.models import LyricLine, LyricsDoc, Phase, Playback, SearchResult, Tier
from singsong.room import RoomStore
from singsong.setup import SetupStore


class FakePrep:
    def __init__(self):
        self.kicks = 0

    def kick(self):
        self.kicks += 1


class FakeYouTube:
    def search(self, query, limit=8):
        return [
            SearchResult(
                video_id="origAAAAAAA",
                title="Creep",
                channel="Radiohead",
                duration_sec=200,
                thumbnail_url="x",
            )
        ]


def make_app(tmp_path):
    ids = iter([f"s{i}" for i in range(1, 20)])
    store = RoomStore(
        tmp_path / "state.json", room_code="ABCD", id_factory=lambda: next(ids)
    )
    setup = SetupStore(tmp_path / "config.json")
    setup.update(advertise_host="192.168.1.50")
    settings = Settings(data_dir=tmp_path, port=8765)
    app = create_app(
        settings,
        store=store,
        hub=EventHub(),
        prep=FakePrep(),
        youtube=FakeYouTube(),
        setup_store=setup,
        firewall_requester=lambda port: True,
    )
    return app, store


def song_json(video_id="origAAAAAAA", title="Creep"):
    return {
        "video_id": video_id,
        "title": title,
        "artist": "Radiohead",
        "duration_sec": 200,
        "thumbnail_url": "x",
    }


def synced_lyrics():
    return LyricsDoc(
        source="test",
        synced=True,
        duration_sec=200.0,
        lines=[
            LyricLine(start_sec=5.0 + i * 10.0, text=f"line {i}") for i in range(10)
        ],
    )


def add_song(client, store):
    state = client.post(
        "/api/queue", json={"room": "ABCD", "song": song_json()}
    ).json()
    return state["now_playing"]["id"], store


def test_display_snapshot_lobby_and_lan_access(tmp_path):
    app, store = make_app(tmp_path)
    with TestClient(app) as client:
        response = client.get("/api/display", params={"room": "ABCD"})
    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "lobby"
    assert body["room_code"] == "ABCD"
    assert body["guest_url"] == "http://192.168.1.50:8765/?room=ABCD"
    assert body["qr_svg"].lstrip().startswith("<svg")
    assert body["now"] is None
    assert body["playback"] is None
    assert body["queue"] == []

    with TestClient(app, client=("192.168.1.20", 50000)) as remote:
        assert remote.get("/api/display", params={"room": "ABCD"}).status_code == 200
        assert remote.get("/api/display", params={"room": "ZZZZ"}).status_code == 403
        page = remote.get("/display")
        assert page.status_code == 200
        assert page.headers["content-type"].startswith("text/html")


def test_playback_report_updates_display_snapshot(tmp_path):
    app, store = make_app(tmp_path)
    with TestClient(app) as client:
        song_id, store = add_song(client, store)
        store.update_song(
            song_id,
            phase=Phase.READY,
            tier=Tier.INSTRUMENTAL_VERIFIED,
            playback=Playback.INSTRUMENTAL,
            instrumental_video_id="instBBBBBBB",
            shift_sec=4.2,
            lyrics=synced_lyrics(),
        )
        report = client.post(
            "/api/host/playback?room=ABCD",
            json={"song_id": song_id, "playing": True, "position_sec": 42.5},
        )
        assert report.status_code == 200
        body = client.get("/api/display", params={"room": "ABCD"}).json()
    assert body["mode"] == "player"
    assert body["now"]["id"] == song_id
    assert body["now"]["tier"] == "instrumental_verified"
    assert body["now"]["playback"] == "instrumental"
    assert body["now"]["instrumental_video_id"] == "instBBBBBBB"
    assert body["now"]["instrumental_audio"] is None
    assert body["now"]["duration_sec"] == 200
    assert body["now"]["shift_sec"] == 4.2
    assert body["now"]["lyrics"]["synced"] is True
    playback = body["playback"]
    assert playback["song_id"] == song_id
    assert playback["playing"] is True
    assert playback["position_sec"] == 42.5
    assert isinstance(playback["at_ms"], int)
    assert playback["at_ms"] > 1_600_000_000_000


def test_playback_for_another_song_is_ignored(tmp_path):
    app, store = make_app(tmp_path)
    with TestClient(app) as client:
        song_id, store = add_song(client, store)
        client.post(
            "/api/host/playback?room=ABCD",
            json={"song_id": "different", "playing": True, "position_sec": 10},
        )
        body = client.get("/api/display", params={"room": "ABCD"}).json()
    assert body["now"]["id"] == song_id
    assert body["playback"] is None


def test_display_modes_preparing_prompt_and_play_anyway(tmp_path):
    app, store = make_app(tmp_path)
    with TestClient(app) as client:
        song_id, store = add_song(client, store)
        assert (
            client.get("/api/display", params={"room": "ABCD"}).json()["mode"]
            == "preparing"
        )
        store.update_song(
            song_id,
            phase=Phase.READY,
            tier=Tier.NO_LYRICS,
            playback=Playback.ORIGINAL,
            skip_suggested=True,
            lyrics=None,
        )
        assert (
            client.get("/api/display", params={"room": "ABCD"}).json()["mode"]
            == "prompt"
        )
        client.post(
            "/api/host/playback?room=ABCD",
            json={"song_id": song_id, "playing": True, "position_sec": 0},
        )
        body = client.get("/api/display", params={"room": "ABCD"}).json()
    assert body["mode"] == "player"
    assert body["now"]["tier"] == "no_lyrics"
    assert body["now"]["lyrics"] is None


def test_display_queue_shows_phases_and_tiers(tmp_path):
    app, store = make_app(tmp_path)
    with TestClient(app) as client:
        client.post(
            "/api/queue", json={"room": "ABCD", "song": song_json("origAAAAAAA")}
        )
        second = client.post(
            "/api/queue",
            json={"room": "ABCD", "song": song_json("origBBBBBBB", title="Second")},
        ).json()
        second_id = second["queue"][0]["id"]
        store.update_song(second_id, phase=Phase.ALIGNING)
        body = client.get("/api/display", params={"room": "ABCD"}).json()
    item = body["queue"][0]
    assert item["id"] == second_id
    assert item["title"] == "Second"
    assert item["phase"] == "aligning"
    assert item["tier"] is None
    assert "lyrics" not in item


def test_time_endpoint_and_playback_report_local_only(tmp_path):
    app, store = make_app(tmp_path)
    with TestClient(app) as client:
        now_ms = client.get("/api/time").json()["now_ms"]
        assert isinstance(now_ms, int) and now_ms > 1_600_000_000_000
    with TestClient(app, client=("192.168.1.20", 50000)) as remote:
        assert remote.get("/api/time").status_code == 200
        denied = remote.post(
            "/api/host/playback?room=ABCD",
            json={"song_id": None, "playing": False, "position_sec": 0},
        )
        assert denied.status_code == 403
