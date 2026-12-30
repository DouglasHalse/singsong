"""SingSong remover server: run the neural vocal remover for other SingSong hosts.

Run on the strong PC (for example a gaming PC on the same Tailscale tailnet):

    uv run python -m singsong.remover_server --data-dir "%LOCALAPPDATA%\\SingSongData" --port 8790

The server wraps the same `NeuralBackingRemover` the app uses locally: jobs are queued and
processed one at a time (the CLI is GPU/CPU heavy), progress comes from the pipeline's
`@@progress` lines, and results are served back as an MP3 plus a small JSON result. The
app-side client is `singsong/remote_remover.py` (Setup -> Backing track -> Vocal remover ->
Another PC). Expose this port only on the tailnet (bind its Tailscale address or put Caddy
in front of 127.0.0.1); `--token` (or SINGSONG_REMOVER_TOKEN) adds a bearer-token check.
"""

from __future__ import annotations

import hmac
import logging
import os
import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import __version__
from .backing_remover import (
    LYRICS_SOURCE_LLM_REFINE,
    BackingRemoval,
    NeuralBackingRemover,
    RemoverStatus,
    backing_audio_name,
)
from .models import SongInput, SongItem
from .remote_remover import REMOTE_APP_NAME
from .resources import configure_bundled_ffmpeg, configure_bundled_js_runtime

logger = logging.getLogger(__name__)

MAX_AUDIO_BYTES = 256 * 1024 * 1024
TERMINAL_STATES = {"done", "error"}
DEFAULT_JOB_TIMEOUT_SEC = 1800.0
# The host client's overall timeout for a remote job defaults to the same remover timeout, so
# the worker stops its own job first and the host receives that reason instead of inventing a
# generic timeout.
JOB_DEADLINE_MARGIN_SEC = 30.0


class JobRequest(BaseModel):
    video_id: str = Field(pattern=r"^[A-Za-z0-9_-]{11}$")
    artist: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=300)
    duration_sec: int = Field(ge=1, le=4 * 60 * 60)
    lyrics_known: bool = False
    lyrics_source: str = Field(default=LYRICS_SOURCE_LLM_REFINE, pattern=r"^(llm_refine|raw_whisper|qwen_asr)$")
    web_lyrics: bool = False


@dataclass
class _WorkerSettings:
    data_dir: Path
    models_dir: Path
    audio_cache_dir: Path
    remover_timeout_sec: float = 1800.0


@dataclass
class _Job:
    id: str
    spec: dict[str, Any]
    state: str = "awaiting_audio"
    progress: int = 0
    stage: str = ""
    error: str | None = None
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    result: dict[str, Any] | None = None
    audio_path: Path | None = None
    result_audio: Path | None = None

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "state": self.state,
            "progress": self.progress,
            "stage": self.stage,
            "error": self.error,
            "video_id": self.spec.get("video_id"),
            "artist": self.spec.get("artist"),
            "title": self.spec.get("title"),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


def create_remover_server(
    *,
    data_dir: Path,
    models_dir: Path | None = None,
    audio_cache_dir: Path | None = None,
    remover: Any | None = None,
    token: str | None = None,
    max_jobs: int = 20,
    remover_timeout_sec: float = 1800.0,
    job_timeout_sec: float | None = None,
    llm_getter: Any | None = None,
) -> FastAPI:
    data_dir = Path(data_dir)
    settings = _WorkerSettings(
        data_dir=data_dir,
        models_dir=Path(models_dir) if models_dir is not None else data_dir / "models",
        audio_cache_dir=Path(audio_cache_dir) if audio_cache_dir is not None else data_dir / "audio_cache",
        remover_timeout_sec=remover_timeout_sec,
    )
    if remover is None:
        remover = NeuralBackingRemover.autodetect(settings)
    if job_timeout_sec is not None:
        resolved_job_timeout = float(job_timeout_sec)
    else:
        own_timeout = getattr(remover, "timeout_sec", None)
        if isinstance(own_timeout, (int, float)) and own_timeout > JOB_DEADLINE_MARGIN_SEC:
            resolved_job_timeout = float(own_timeout) - JOB_DEADLINE_MARGIN_SEC
        else:
            resolved_job_timeout = DEFAULT_JOB_TIMEOUT_SEC
    jobs_dir = data_dir / "jobs"
    jobs_dir.mkdir(parents=True, exist_ok=True)
    jobs: dict[str, _Job] = {}
    lock = threading.Lock()
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="remover-job")
    expected_token = (token or "").strip() or None

    app = FastAPI(title="SingSong remover server")
    app.state.jobs = jobs
    app.state.executor = executor
    app.state.job_timeout_sec = resolved_job_timeout

    def require_token(authorization: str | None = Header(default=None)) -> None:
        if expected_token is None:
            return
        supplied = ""
        if authorization and authorization.lower().startswith("bearer "):
            supplied = authorization[7:].strip()
        if not hmac.compare_digest(supplied, expected_token):
            raise HTTPException(status_code=401, detail="Invalid or missing remover token.")

    def llm_configured() -> bool:
        if llm_getter is not None:
            try:
                return bool(llm_getter())
            except Exception:
                return False
        base = os.environ.get("SINGSONG_LLM_BASE_URL", "").strip()
        model = os.environ.get("SINGSONG_LLM_MODEL", "").strip()
        return bool(base and model)

    def _prune_locked() -> None:
        if len(jobs) <= max_jobs:
            return
        finished = sorted(
            (job for job in jobs.values() if job.state in TERMINAL_STATES),
            key=lambda job: job.created_at,
        )
        for job in finished:
            if len(jobs) <= max_jobs:
                break
            jobs.pop(job.id, None)
            shutil.rmtree(jobs_dir / job.id, ignore_errors=True)

    def _set_progress(job_id: str, pct: int, stage: str = "") -> None:
        with lock:
            job = jobs.get(job_id)
            if job is None or job.state != "running":
                return
            job.progress = max(0, min(100, int(pct)))
            job.stage = stage if isinstance(stage, str) else ""
            job.updated_at = time.time()

    def _run_job(job_id: str, audio_path: Path) -> None:
        with lock:
            job = jobs.get(job_id)
            if job is None:
                return
            job.state = "running"
            job.updated_at = time.time()
            spec = dict(job.spec)
        deadline_hit = threading.Event()

        def fail(reason: str) -> None:
            with lock:
                current = jobs.get(job_id)
                if current is None or current.state != "running":
                    return
                current.state = "error"
                current.error = reason[:500]
                current.stage = ""
                current.updated_at = time.time()
            logger.warning("remover job %s failed: %s", job_id, reason)

        try:
            status: RemoverStatus = remover.status()
            if not status.available:
                raise RuntimeError(f"vocal remover unavailable: {status.reason or 'not configured'}")
            item = SongItem(
                **SongInput(
                    video_id=spec["video_id"],
                    title=spec["title"],
                    artist=spec["artist"],
                    duration_sec=int(spec["duration_sec"]),
                    thumbnail_url="",
                ).model_dump(),
                id=job_id,
            )

            def on_deadline() -> None:
                deadline_hit.set()
                fail(f"vocal remover did not finish within {resolved_job_timeout:.0f}s and was stopped")
                cancel = getattr(remover, "cancel", None)
                if callable(cancel):
                    try:
                        cancel(item.video_id)
                    except Exception:
                        logger.warning("could not cancel remover job %s", job_id, exc_info=True)

            timer = threading.Timer(resolved_job_timeout, on_deadline)
            timer.daemon = True
            timer.start()
            try:
                removal: BackingRemoval = remover.generate(
                    item,
                    lyrics_known=bool(spec.get("lyrics_known")),
                    lyrics_source=str(spec.get("lyrics_source") or LYRICS_SOURCE_LLM_REFINE),
                    web_lyrics=bool(spec.get("web_lyrics")),
                    on_progress=lambda pct, stage: _set_progress(job_id, pct, stage),
                    audio_path=audio_path,
                )
            finally:
                timer.cancel()
            if deadline_hit.is_set():
                return
            source = Path(remover.backing_dir) / backing_audio_name(item.video_id)
            result_audio = jobs_dir / job_id / "result.mp3"
            if not source.is_file():
                raise RuntimeError("vocal remover produced no instrumental file")
            shutil.copy2(source, result_audio)
            result = {
                "lyrics": removal.lyrics.model_dump(mode="json") if removal.lyrics is not None else None,
                "seconds": removal.seconds,
                "model": removal.model,
                "device": removal.device,
            }
            with lock:
                job = jobs.get(job_id)
                if job is None or job.state != "running":
                    return
                job.state = "done"
                job.progress = 100
                job.stage = ""
                job.result = result
                job.result_audio = result_audio
                job.updated_at = time.time()
            logger.info(
                "remover job %s done for %r in %.1fs (device %s, model %s)",
                job_id,
                spec.get("title"),
                removal.seconds,
                removal.device,
                removal.model,
            )
        except Exception as exc:
            fail(str(exc)[:500] or exc.__class__.__name__)

    def _job_or_404(job_id: str) -> _Job:
        with lock:
            job = jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Unknown job.")
        return job

    @app.get("/api/health", dependencies=[Depends(require_token)])
    def health() -> dict[str, Any]:
        status = remover.status()
        return {
            "app": REMOTE_APP_NAME,
            "server_version": __version__,
            "status": "ready" if status.available else "missing",
            "reason": status.reason,
            "llm": llm_configured(),
        }

    @app.post("/api/jobs", status_code=201, dependencies=[Depends(require_token)])
    def create_job(payload: JobRequest) -> dict[str, Any]:
        job_id = uuid.uuid4().hex[:16]
        job = _Job(id=job_id, spec=payload.model_dump())
        with lock:
            jobs[job_id] = job
            _prune_locked()
        (jobs_dir / job_id).mkdir(parents=True, exist_ok=True)
        return {"id": job_id, "state": job.state}

    @app.put("/api/jobs/{job_id}/audio", dependencies=[Depends(require_token)])
    async def upload_audio(job_id: str, request: Request) -> dict[str, Any]:
        job = _job_or_404(job_id)
        with lock:
            if job.state != "awaiting_audio":
                raise HTTPException(status_code=409, detail="Job already has audio.")
            job.updated_at = time.time()
        job_dir = jobs_dir / job_id
        job_dir.mkdir(parents=True, exist_ok=True)
        audio_path = job_dir / "input.audio"
        size = 0
        with audio_path.open("wb") as handle:
            async for chunk in request.stream():
                if not chunk:
                    continue
                size += len(chunk)
                if size > MAX_AUDIO_BYTES:
                    handle.close()
                    audio_path.unlink(missing_ok=True)
                    raise HTTPException(status_code=413, detail="Audio upload is too large.")
                handle.write(chunk)
        if size == 0:
            audio_path.unlink(missing_ok=True)
            raise HTTPException(status_code=400, detail="Empty audio upload.")
        with lock:
            job = jobs.get(job_id)
            if job is None:
                return {"id": job_id, "state": "gone"}
            job.audio_path = audio_path
            job.state = "queued"
            job.updated_at = time.time()
        executor.submit(_run_job, job_id, audio_path)
        return {"id": job_id, "state": "queued"}

    @app.get("/api/jobs/{job_id}", dependencies=[Depends(require_token)])
    def get_job(job_id: str) -> dict[str, Any]:
        with lock:
            job = jobs.get(job_id)
            if job is None:
                raise HTTPException(status_code=404, detail="Unknown job.")
            return job.public()

    @app.get("/api/jobs/{job_id}/result", dependencies=[Depends(require_token)])
    def get_result(job_id: str) -> dict[str, Any]:
        job = _job_or_404(job_id)
        with lock:
            if job.state != "done" or job.result is None:
                raise HTTPException(status_code=409, detail=f"Job is {job.state}.")
            return dict(job.result)

    @app.get("/api/jobs/{job_id}/audio", dependencies=[Depends(require_token)])
    def get_audio(job_id: str) -> FileResponse:
        job = _job_or_404(job_id)
        with lock:
            if job.state != "done" or job.result_audio is None or not Path(job.result_audio).is_file():
                raise HTTPException(status_code=409, detail=f"Job is {job.state}.")
            path = Path(job.result_audio)
            video_id = str(job.spec.get("video_id") or job_id)
        return FileResponse(path, media_type="audio/mpeg", filename=f"{video_id}.mp3")

    @app.delete("/api/jobs/{job_id}", dependencies=[Depends(require_token)])
    def delete_job(job_id: str) -> dict[str, Any]:
        with lock:
            job = jobs.pop(job_id, None)
        if job is None:
            raise HTTPException(status_code=404, detail="Unknown job.")
        if job.state == "running":
            cancel = getattr(remover, "cancel", None)
            video_id = str(job.spec.get("video_id") or "")
            if callable(cancel) and video_id:
                try:
                    cancel(video_id)
                except Exception:
                    logger.warning("could not cancel remover job %s", job_id, exc_info=True)
        shutil.rmtree(jobs_dir / job_id, ignore_errors=True)
        return {"id": job_id, "state": "deleted"}

    return app


def build_parser() -> Any:
    import argparse

    parser = argparse.ArgumentParser(
        prog="singsong-remover-server",
        description="Serve SingSong's vocal remover to other hosts on the tailnet.",
    )
    parser.add_argument("--data-dir", type=Path, default=Path("data/remover-server"))
    parser.add_argument("--models-dir", type=Path, default=None, help="default: <data-dir>/models")
    parser.add_argument("--audio-cache", type=Path, default=None, help="default: <data-dir>/audio_cache")
    parser.add_argument("--host", default="127.0.0.1", help="bind address (use the Tailscale IP or 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8790)
    parser.add_argument("--token", default=None, help="bearer token (default: SINGSONG_REMOVER_TOKEN)")
    parser.add_argument("--max-jobs", type=int, default=20)
    parser.add_argument("--remover-timeout-sec", type=float, default=1800.0)
    parser.add_argument("--ffmpeg-dir", default=None, help="directory with ffmpeg to prepend to PATH")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    configure_bundled_ffmpeg()
    configure_bundled_js_runtime()
    if args.ffmpeg_dir:
        entry = str(Path(args.ffmpeg_dir).expanduser().resolve())
        current = os.environ.get("PATH", "")
        if entry not in current.split(os.pathsep):
            os.environ["PATH"] = entry + (os.pathsep + current if current else "")
    token = args.token or os.environ.get("SINGSONG_REMOVER_TOKEN")
    app = create_remover_server(
        data_dir=args.data_dir,
        models_dir=args.models_dir,
        audio_cache_dir=args.audio_cache,
        token=token,
        max_jobs=args.max_jobs,
        remover_timeout_sec=args.remover_timeout_sec,
    )
    config = uvicorn.Config(app, host=args.host, port=args.port, log_level="info")
    server = uvicorn.Server(config)
    app.state.uvicorn_server = server
    server.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
