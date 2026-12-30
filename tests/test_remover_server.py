import threading
import time
from pathlib import Path

from fastapi.testclient import TestClient

from singsong.backing_remover import BackingRemoval, RemoverStatus
from singsong.models import LyricLine, LyricsDoc
from singsong.remover_server import (
    DEFAULT_JOB_TIMEOUT_SEC,
    REMOTE_APP_NAME,
    create_remover_server,
)


def generated_lyrics():
    return LyricsDoc(
        source="neural-karaoke",
        synced=True,
        duration_sec=161.0,
        timing="line",
        lines=[
            LyricLine(start_sec=1.0 + i * 5.0, end_sec=4.0 + i * 5.0, text=f"line {i}")
            for i in range(9)
        ],
    )


class FakeServerRemover:
    def __init__(
        self, *, available=True, reason=None, error=None, lyrics=None, wait=None, timeout_sec=None
    ):
        self.available = available
        self.reason = reason
        self.error = error
        self.lyrics = lyrics
        self.wait = wait
        self.timeout_sec = timeout_sec
        self.calls = []
        self.cancelled = []
        self.backing_dir = Path(".")

    def status(self):
        return RemoverStatus(available=self.available, reason=self.reason, llm=False)

    def cancel(self, video_id):
        self.cancelled.append(video_id)
        return True

    def generate(
        self,
        item,
        *,
        lyrics_known,
        lyrics_source="llm_refine",
        on_progress=None,
        audio_path=None,
        web_lyrics=False,
    ):
        self.calls.append(
            {
                "video_id": item.video_id,
                "title": item.title,
                "artist": item.artist,
                "lyrics_known": lyrics_known,
                "lyrics_source": lyrics_source,
                "web_lyrics": web_lyrics,
                "audio_path": audio_path,
                "audio_bytes": Path(audio_path).read_bytes() if audio_path else None,
            }
        )
        if on_progress is not None:
            on_progress(20, "separate")
            on_progress(100, "encode")
        if self.wait is not None:
            self.wait.wait(timeout=5)
        if self.error is not None:
            raise self.error
        self.backing_dir.mkdir(parents=True, exist_ok=True)
        (self.backing_dir / f"{item.video_id}.mp3").write_bytes(b"ID3-server-mp3")
        return BackingRemoval(
            instrumental_audio=f"/media/backing/{item.video_id}.mp3",
            lyrics=self.lyrics,
            seconds=2.5,
            model="vocals_mel_band_roformer.ckpt",
            device="cuda",
        )


def make_server(
    tmp_path, *, token=None, max_jobs=20, llm_getter=None, job_timeout_sec=None, **remover_kwargs
):
    remover = FakeServerRemover(**remover_kwargs)
    remover.backing_dir = tmp_path / "data" / "backing"
    app = create_remover_server(
        data_dir=tmp_path / "data",
        remover=remover,
        token=token,
        max_jobs=max_jobs,
        job_timeout_sec=job_timeout_sec,
        llm_getter=llm_getter,
    )
    return app, remover


SPEC = {
    "video_id": "wi1zMj-RXlU",
    "artist": "Bad Suns",
    "title": "Twenty Years",
    "duration_sec": 161,
    "lyrics_known": False,
    "lyrics_source": "raw_whisper",
}


def create_job(client, spec=None, headers=None):
    response = client.post("/api/jobs", json=spec or SPEC, headers=headers or {})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def upload_audio(client, job_id, data=b"webm-audio-bytes", headers=None):
    return client.put(
        f"/api/jobs/{job_id}/audio",
        content=data,
        headers={"Content-Type": "application/octet-stream", **(headers or {})},
    )


def wait_for_state(client, job_id, states=("done", "error"), timeout=5.0, headers=None):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = client.get(f"/api/jobs/{job_id}", headers=headers or {})
        assert response.status_code == 200, response.text
        job = response.json()
        if job["state"] in states:
            return job
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} never reached {states}: {job}")


def test_health_reports_ready_and_missing(tmp_path):
    app, _ = make_server(tmp_path, llm_getter=lambda: True)
    with TestClient(app) as client:
        body = client.get("/api/health").json()
    assert body["app"] == REMOTE_APP_NAME
    assert body["status"] == "ready"
    assert body["reason"] is None
    assert body["llm"] is True
    assert body["server_version"]

    app, _ = make_server(
        tmp_path / "b",
        available=False,
        reason="Vocal remover is not installed yet.",
        llm_getter=lambda: False,
    )
    with TestClient(app) as client:
        body = client.get("/api/health").json()
    assert body["status"] == "missing"
    assert body["reason"] == "Vocal remover is not installed yet."
    assert body["llm"] is False


def test_health_reports_llm_from_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("SINGSONG_LLM_BASE_URL", "http://127.0.0.1:8081/v1")
    monkeypatch.setenv("SINGSONG_LLM_MODEL", "Qwen4")
    app, _ = make_server(tmp_path)
    with TestClient(app) as client:
        assert client.get("/api/health").json()["llm"] is True


def test_job_flow_uploads_runs_and_returns_audio_and_result(tmp_path):
    app, remover = make_server(tmp_path, lyrics=generated_lyrics())
    with TestClient(app) as client:
        job_id = create_job(client)
        assert client.get(f"/api/jobs/{job_id}").json()["state"] == "awaiting_audio"
        assert client.get(f"/api/jobs/{job_id}/result").status_code == 409
        assert client.get(f"/api/jobs/{job_id}/audio").status_code == 409

        response = upload_audio(client, job_id)
        assert response.status_code == 200
        assert response.json() == {"id": job_id, "state": "queued"}

        job = wait_for_state(client, job_id)
        assert job["state"] == "done"
        assert job["progress"] == 100
        assert job["stage"] == ""
        assert job["error"] is None
        assert job["video_id"] == "wi1zMj-RXlU"
        assert job["title"] == "Twenty Years"

        result = client.get(f"/api/jobs/{job_id}/result").json()
        assert result["model"] == "vocals_mel_band_roformer.ckpt"
        assert result["device"] == "cuda"
        assert result["seconds"] == 2.5
        assert result["lyrics"]["source"] == "neural-karaoke"
        assert len(result["lyrics"]["lines"]) == 9

        audio = client.get(f"/api/jobs/{job_id}/audio")
        assert audio.status_code == 200
        assert audio.headers["content-type"] == "audio/mpeg"
        assert audio.content == b"ID3-server-mp3"
        assert "wi1zMj-RXlU" in audio.headers.get("content-disposition", "")

    assert len(remover.calls) == 1
    call = remover.calls[0]
    assert call["video_id"] == "wi1zMj-RXlU"
    assert call["title"] == "Twenty Years"
    assert call["artist"] == "Bad Suns"
    assert call["lyrics_known"] is False
    assert call["lyrics_source"] == "raw_whisper"
    assert call["audio_bytes"] == b"webm-audio-bytes"
    assert Path(call["audio_path"]).name == "input.audio"


def test_job_error_is_reported_and_results_stay_locked(tmp_path):
    app, _ = make_server(tmp_path, error=RuntimeError("vocal remover failed: CUDA error"))
    with TestClient(app) as client:
        job_id = create_job(client)
        upload_audio(client, job_id)
        job = wait_for_state(client, job_id)
        assert job["state"] == "error"
        assert "vocal remover failed: CUDA error" in job["error"]
        assert job["stage"] == ""
        assert client.get(f"/api/jobs/{job_id}/result").status_code == 409
        assert client.get(f"/api/jobs/{job_id}/audio").status_code == 409


def test_unavailable_remover_fails_the_job(tmp_path):
    app, _ = make_server(tmp_path, available=False, reason="missing env")
    with TestClient(app) as client:
        job_id = create_job(client)
        upload_audio(client, job_id)
        job = wait_for_state(client, job_id)
        assert job["state"] == "error"
        assert "missing env" in job["error"]


def test_token_is_required_when_configured(tmp_path):
    app, _ = make_server(tmp_path, token="sekret")
    auth = {"Authorization": "Bearer sekret"}
    with TestClient(app) as client:
        assert client.get("/api/health").status_code == 401
        assert client.get("/api/health", headers={"Authorization": "Bearer nope"}).status_code == 401
        assert client.get("/api/health", headers=auth).status_code == 200
        assert client.post("/api/jobs", json=SPEC).status_code == 401
        job_id = create_job(client, headers=auth)
        assert upload_audio(client, job_id, headers=auth).status_code == 200
        assert wait_for_state(client, job_id, headers=auth)["state"] == "done"
        assert client.get(f"/api/jobs/{job_id}", headers=auth).json()["state"] == "done"


def test_upload_rules(tmp_path):
    app, _ = make_server(tmp_path)
    with TestClient(app) as client:
        job_id = create_job(client)
        empty = upload_audio(client, job_id, data=b"")
        assert empty.status_code == 400
        assert upload_audio(client, job_id).status_code == 200
        again = upload_audio(client, job_id)
        assert again.status_code == 409
        wait_for_state(client, job_id)


def test_unknown_jobs_and_invalid_payloads(tmp_path):
    app, _ = make_server(tmp_path)
    with TestClient(app) as client:
        assert client.get("/api/jobs/nope").status_code == 404
        assert upload_audio(client, "nope").status_code == 404
        assert client.get("/api/jobs/nope/result").status_code == 404
        assert client.get("/api/jobs/nope/audio").status_code == 404
        assert client.delete("/api/jobs/nope").status_code == 404
        bad = client.post("/api/jobs", json={**SPEC, "video_id": "short"})
        assert bad.status_code == 422
        bad_source = client.post("/api/jobs", json={**SPEC, "lyrics_source": "poetry"})
        assert bad_source.status_code == 422


def test_delete_job_removes_it(tmp_path):
    app, _ = make_server(tmp_path)
    with TestClient(app) as client:
        job_id = create_job(client)
        upload_audio(client, job_id)
        wait_for_state(client, job_id)
        assert client.delete(f"/api/jobs/{job_id}").status_code == 200
        assert client.get(f"/api/jobs/{job_id}").status_code == 404
        assert not (tmp_path / "data" / "jobs" / job_id).exists()


def test_finished_jobs_are_pruned_beyond_max_jobs(tmp_path):
    app, _ = make_server(tmp_path, max_jobs=2)
    with TestClient(app) as client:
        ids = []
        for _ in range(3):
            job_id = create_job(client)
            ids.append(job_id)
            assert upload_audio(client, job_id).status_code == 200
            assert wait_for_state(client, job_id)["state"] == "done"
        assert client.get(f"/api/jobs/{ids[0]}").status_code == 404
        assert client.get(f"/api/jobs/{ids[1]}").status_code == 200
        assert client.get(f"/api/jobs/{ids[2]}").status_code == 200
        assert not (tmp_path / "data" / "jobs" / ids[0]).exists()


def test_creating_a_job_keeps_awaiting_audio_jobs_until_finished(tmp_path):
    app, _ = make_server(tmp_path, max_jobs=1)
    with TestClient(app) as client:
        first = create_job(client)
        second = create_job(client)
        # Neither has finished processing, so neither is pruned.
        assert client.get(f"/api/jobs/{first}").status_code == 200
        assert client.get(f"/api/jobs/{second}").status_code == 200


def wait_for_running(client, job_id, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["state"] == "running":
            return job
        time.sleep(0.01)
    raise AssertionError(f"job {job_id} never started running: {job}")


def test_job_deadline_fails_the_job_and_cancels_the_remover(tmp_path):
    wait = threading.Event()
    app, remover = make_server(tmp_path, wait=wait, job_timeout_sec=0.05)
    with TestClient(app) as client:
        job_id = create_job(client)
        upload_audio(client, job_id)
        job = wait_for_state(client, job_id, timeout=3.0)
        assert job["state"] == "error"
        assert "did not finish within" in job["error"]
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline and not remover.cancelled:
            time.sleep(0.01)
        assert remover.cancelled == ["wi1zMj-RXlU"]
        wait.set()


def test_job_deadline_fails_even_when_the_remover_cannot_be_cancelled(tmp_path):
    wait = threading.Event()
    app, remover = make_server(tmp_path, wait=wait, job_timeout_sec=0.05)
    remover.cancel = None
    with TestClient(app) as client:
        job_id = create_job(client)
        upload_audio(client, job_id)
        job = wait_for_state(client, job_id, timeout=3.0)
        assert job["state"] == "error"
        assert "did not finish within" in job["error"]
        wait.set()
        time.sleep(0.1)
        assert client.get(f"/api/jobs/{job_id}").json()["state"] == "error"


def test_job_timeout_resolution(tmp_path):
    app, _ = make_server(tmp_path / "a", timeout_sec=100.0)
    assert app.state.job_timeout_sec == 70.0
    app, _ = make_server(tmp_path / "b", timeout_sec=None)
    assert app.state.job_timeout_sec == DEFAULT_JOB_TIMEOUT_SEC
    app, _ = make_server(tmp_path / "c", timeout_sec=100.0, job_timeout_sec=5.0)
    assert app.state.job_timeout_sec == 5.0


def test_delete_running_job_cancels_the_remover(tmp_path):
    wait = threading.Event()
    app, remover = make_server(tmp_path, wait=wait)
    with TestClient(app) as client:
        job_id = create_job(client)
        upload_audio(client, job_id)
        wait_for_running(client, job_id)
        assert client.delete(f"/api/jobs/{job_id}").status_code == 200
        assert remover.cancelled == ["wi1zMj-RXlU"]
        assert client.get(f"/api/jobs/{job_id}").status_code == 404
        wait.set()


def test_job_request_accepts_the_qwen_asr_lyrics_source(tmp_path):
    app, remover = make_server(tmp_path)
    with TestClient(app) as client:
        job_id = create_job(client, spec={**SPEC, "lyrics_source": "qwen_asr"})
        upload_audio(client, job_id)
        job = wait_for_state(client, job_id)
        assert job["state"] == "done"
        bad = client.post("/api/jobs", json={**SPEC, "lyrics_source": "whisper-plus"})
        assert bad.status_code == 422
    assert remover.calls[-1]["lyrics_source"] == "qwen_asr"


def test_job_request_accepts_and_forwards_web_lyrics(tmp_path):
    app, remover = make_server(tmp_path)
    with TestClient(app) as client:
        job_id = create_job(client, spec={**SPEC, "lyrics_source": "qwen_asr", "web_lyrics": True})
        upload_audio(client, job_id)
        job = wait_for_state(client, job_id)
        assert job["state"] == "done"
    assert remover.calls[-1]["web_lyrics"] is True
