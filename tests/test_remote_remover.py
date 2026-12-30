import json

import httpx
import pytest

from singsong.backing_remover import BackingRemovalError
from singsong.models import SongInput, SongItem
from singsong.remote_remover import RemoteBackingRemover, check_remote_remover


def make_item(video_id="wi1zMj-RXlU", title="Twenty Years", artist="Bad Suns", duration=161):
    return SongItem(
        **SongInput(
            video_id=video_id,
            title=title,
            artist=artist,
            duration_sec=duration,
            thumbnail_url="x",
        ).model_dump(),
        id="song-1",
    )


class FakeWorker:
    """In-memory stand-in for singsong.remover_server behind httpx.MockTransport."""

    def __init__(self, *, health=None, lyrics=None, error=None, polls_before_done=2, token=None):
        self.health = health or {
            "app": "singsong-remover",
            "server_version": "9.9.9",
            "status": "ready",
            "reason": None,
            "llm": True,
        }
        self.lyrics = lyrics
        self.error = error
        self.polls_before_done = polls_before_done
        self.token = token
        self.requests = []
        self.jobs = {}
        self.audio = b""
        self.mp3 = b"ID3fake-mp3-bytes"

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append((request.method, request.url.path))
        if self.token is not None and request.headers.get("authorization") != f"Bearer {self.token}":
            return httpx.Response(401, json={"detail": "Invalid or missing remover token."})
        path = request.url.path
        if path == "/api/health":
            return httpx.Response(200, json=self.health)
        if request.method == "POST" and path == "/api/jobs":
            body = json.loads(request.content)
            job_id = f"job{len(self.jobs) + 1}"
            self.jobs[job_id] = {
                "state": "awaiting_audio",
                "progress": 0,
                "stage": "",
                "polls": 0,
                "spec": body,
                "error": None,
            }
            return httpx.Response(201, json={"id": job_id, "state": "awaiting_audio"})
        parts = path.split("/")
        if request.method == "PUT" and len(parts) == 5 and parts[1] == "api" and parts[2] == "jobs":
            job = self.jobs[parts[3]]
            self.audio = request.content
            if self.error:
                job["state"] = "error"
                job["error"] = self.error
            else:
                job["state"] = "running"
            return httpx.Response(200, json={"id": parts[3], "state": job["state"]})
        if request.method == "GET" and len(parts) >= 4 and parts[1] == "api" and parts[2] == "jobs":
            job = self.jobs.get(parts[3])
            if job is None:
                return httpx.Response(404, json={"detail": "Unknown job."})
            if len(parts) == 4:
                if job["state"] == "running":
                    job["polls"] += 1
                    job["progress"] = min(90, job["polls"] * 40)
                    job["stage"] = "separate"
                    if job["polls"] > self.polls_before_done:
                        job["state"] = "done"
                        job["progress"] = 100
                        job["stage"] = ""
                return httpx.Response(
                    200,
                    json={
                        "id": parts[3],
                        "state": job["state"],
                        "progress": job["progress"],
                        "stage": job["stage"],
                        "error": job["error"],
                    },
                )
            if job["state"] != "done":
                return httpx.Response(409, json={"detail": f"Job is {job['state']}."})
            if parts[4] == "result":
                return httpx.Response(
                    200,
                    json={
                        "lyrics": self.lyrics,
                        "seconds": 7.5,
                        "model": "vocals_mel_band_roformer.ckpt",
                        "device": "cuda",
                    },
                )
            if parts[4] == "audio":
                return httpx.Response(
                    200, content=self.mp3, headers={"Content-Type": "audio/mpeg"}
                )
        return httpx.Response(404, json={"detail": "not found"})

    def client_factory(self, **kwargs):
        return httpx.Client(transport=httpx.MockTransport(self.handler), **kwargs)


def make_remote(tmp_path, worker, *, url="singsong.example.com", token=None, audio=None):
    if audio is None:
        audio = tmp_path / "cache" / "wi1zMj-RXlU.webm"
        audio.parent.mkdir(parents=True, exist_ok=True)
        audio.write_bytes(b"webm-audio")
    found = {}

    def fetcher(video_id):
        found["video_id"] = video_id
        return audio

    remover = RemoteBackingRemover(
        url_getter=lambda: url,
        token_getter=(lambda: token) if token is not None else None,
        data_dir=tmp_path / "data",
        audio_fetcher=fetcher,
        poll_interval_sec=0.0,
        client_factory=worker.client_factory,
    )
    return remover, found


def test_status_requires_a_configured_url(tmp_path):
    worker = FakeWorker()
    remover, _ = make_remote(tmp_path, worker, url=None)
    status = remover.status()
    assert status.available is False
    assert "URL is not set" in status.reason

    remover, _ = make_remote(tmp_path, worker, url="singsong.example.com")
    assert remover.status().available is True
    assert remover.url() == "https://singsong.example.com"
    assert remover.cache_signature() == "remote:https://singsong.example.com"


def test_generate_uploads_runs_and_downloads_the_remote_result(tmp_path):
    worker = FakeWorker()
    remover, found = make_remote(tmp_path, worker, token="sekret")
    worker.token = "sekret"
    progress = []
    removal = remover.generate(
        make_item(),
        lyrics_known=True,
        lyrics_source="raw_whisper",
        on_progress=lambda pct, stage: progress.append((pct, stage)),
    )

    assert found["video_id"] == "wi1zMj-RXlU"
    assert worker.audio == b"webm-audio"
    job = worker.jobs["job1"]
    assert job["spec"] == {
        "video_id": "wi1zMj-RXlU",
        "artist": "Bad Suns",
        "title": "Twenty Years",
        "duration_sec": 161,
        "lyrics_known": True,
        "lyrics_source": "raw_whisper",
        "web_lyrics": False,
    }
    assert [path for method, path in worker.requests] == [
        "/api/jobs",
        "/api/jobs/job1/audio",
        "/api/jobs/job1",
        "/api/jobs/job1",
        "/api/jobs/job1",
        "/api/jobs/job1/result",
        "/api/jobs/job1/audio",
    ]
    assert progress == [
        (0, "fetch"),
        (0, "upload"),
        (0, "wait"),
        (40, "separate"),
        (80, "separate"),
        (100, ""),
    ]
    assert removal.instrumental_audio == "/media/backing/wi1zMj-RXlU.mp3"
    assert removal.lyrics is None
    assert removal.model == "vocals_mel_band_roformer.ckpt"
    assert removal.device == "cuda"
    assert (tmp_path / "data" / "backing" / "wi1zMj-RXlU.mp3").read_bytes() == worker.mp3
    assert not list((tmp_path / "data" / "backing").glob("*.tmp"))


def test_generate_parses_generated_lyrics_from_the_result(tmp_path):
    lyrics = {
        "source": "neural-karaoke",
        "synced": True,
        "duration_sec": 161.0,
        "timing": "line",
        "lines": [
            {"start_sec": 1.0 + i * 5.0, "end_sec": 4.0 + i * 5.0, "text": f"line {i}"}
            for i in range(9)
        ],
    }
    worker = FakeWorker(lyrics=lyrics)
    remover, _ = make_remote(tmp_path, worker)
    removal = remover.generate(make_item(), lyrics_known=False)
    assert removal.lyrics is not None
    assert removal.lyrics.source == "neural-karaoke"
    assert len(removal.lyrics.lines) == 9


def test_generate_reports_remote_job_errors(tmp_path):
    worker = FakeWorker(error="vocal remover failed: CUDA error: no kernel image")
    remover, _ = make_remote(tmp_path, worker)
    with pytest.raises(BackingRemovalError, match="remote vocal remover failed: vocal remover failed"):
        remover.generate(make_item(), lyrics_known=True)


def test_generate_requires_a_url_and_audio(tmp_path):
    worker = FakeWorker()
    remover, _ = make_remote(tmp_path, worker, url=None)
    with pytest.raises(BackingRemovalError, match="URL is not set"):
        remover.generate(make_item(), lyrics_known=True)

    remover, _ = make_remote(tmp_path, worker)
    remover._audio_fetcher = None
    with pytest.raises(BackingRemovalError, match="no audio fetcher"):
        remover.generate(make_item(), lyrics_known=True)

    missing = tmp_path / "missing.webm"
    remover, _ = make_remote(tmp_path, worker, audio=missing)
    with pytest.raises(BackingRemovalError, match="audio file is missing"):
        remover.generate(make_item(), lyrics_known=True)


def test_generate_reports_auth_failures(tmp_path):
    worker = FakeWorker(token="right-token")
    remover, _ = make_remote(tmp_path, worker, token="wrong-token")
    with pytest.raises(BackingRemovalError, match="HTTP 401"):
        remover.generate(make_item(), lyrics_known=True)


def test_generate_wraps_connection_errors(tmp_path):
    worker = FakeWorker()

    def refuse(request):
        raise httpx.ConnectError("connection refused", request=request)

    def factory(**kwargs):
        return httpx.Client(transport=httpx.MockTransport(refuse), **kwargs)

    audio = tmp_path / "cache" / "wi1zMj-RXlU.webm"
    audio.parent.mkdir(parents=True, exist_ok=True)
    audio.write_bytes(b"webm")
    remover = RemoteBackingRemover(
        url_getter=lambda: "https://singsong.example.com",
        data_dir=tmp_path / "data",
        audio_fetcher=lambda video_id: audio,
        poll_interval_sec=0.0,
        client_factory=factory,
    )
    with pytest.raises(BackingRemovalError, match="remote vocal remover request failed"):
        remover.generate(make_item(), lyrics_known=True)


def test_check_remote_remover_reports_ready_and_failure_modes():
    worker = FakeWorker(token="sekret")
    ok = check_remote_remover(
        "singsong.example.com",
        "sekret",
        client_factory=worker.client_factory,
    )
    assert ok["ok"] is True
    assert "Remote vocal remover ready" in ok["message"]
    assert "9.9.9" in ok["message"]
    assert ok["version"] == "9.9.9"
    assert ok["llm"] is True

    wrong_app = check_remote_remover(
        "https://x.example",
        client_factory=lambda **kwargs: httpx.Client(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json={"app": "something-else"})
            ),
            **kwargs,
        ),
    )
    assert wrong_app["ok"] is False
    assert "not a SingSong remover server" in wrong_app["message"]

    not_ready = check_remote_remover(
        "https://x.example",
        client_factory=lambda **kwargs: httpx.Client(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    200, json={"app": "singsong-remover", "status": "missing", "reason": "not installed"}
                )
            ),
            **kwargs,
        ),
    )
    assert not_ready["ok"] is False
    assert "not ready" in not_ready["message"]
    assert "not installed" in not_ready["message"]

    def refuse(request):
        raise httpx.ConnectError("connection refused", request=request)

    unreachable = check_remote_remover(
        "https://x.example",
        client_factory=lambda **kwargs: httpx.Client(transport=httpx.MockTransport(refuse), **kwargs),
    )
    assert unreachable["ok"] is False
    assert "Could not reach https://x.example" in unreachable["message"]

    assert check_remote_remover(None)["ok"] is False
    assert "URL" in check_remote_remover(None)["message"]
    assert check_remote_remover("ftp://x.example")["ok"] is False

    unauthorized = check_remote_remover(
        "https://x.example",
        "tok",
        client_factory=lambda **kwargs: httpx.Client(
            transport=httpx.MockTransport(lambda request: httpx.Response(401, json={"detail": "nope"})),
            **kwargs,
        ),
    )
    assert unauthorized["ok"] is False
    assert "401" in unauthorized["message"]


def test_generate_sends_the_web_lyrics_flag(tmp_path):
    worker = FakeWorker()
    remover, _ = make_remote(tmp_path, worker)
    remover.generate(make_item(), lyrics_known=False, web_lyrics=True)
    assert worker.jobs["job1"]["spec"]["web_lyrics"] is True
