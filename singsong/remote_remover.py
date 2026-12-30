"""Run the neural vocal remover on a remote SingSong remover server.

A strong PC on the same network (for example a gaming PC on the same Tailscale tailnet)
runs `python -m singsong.remover_server`; this module is the app-side client. The protocol
is small on purpose (no multipart dependency, no websockets):

    POST {url}/api/jobs                 JSON job spec -> {"id": ..., "state": "awaiting_audio"}
    PUT  {url}/api/jobs/{id}/audio      raw audio bytes (the app's prefetched audio file)
    GET  {url}/api/jobs/{id}            {"state": awaiting_audio|queued|running|done|error,
                                         "progress": 0-100, "error": ...}
    GET  {url}/api/jobs/{id}/result     {"lyrics": ..., "seconds": ..., "model": ..., "device": ...}
    GET  {url}/api/jobs/{id}/audio      the instrumental MP3
    GET  {url}/api/health               {"app": "singsong-remover", "status": "ready", ...}

`RemoteBackingRemover` has the same surface as the local `NeuralBackingRemover`, so
`BackingRemoverChoice` can switch between them and PrepManager does not care where the
separation ran.
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from typing import Any, Callable

import httpx

from .backing_remover import (
    LYRICS_SOURCE_LLM_REFINE,
    BackingRemoval,
    BackingRemovalError,
    RemoverStatus,
    backing_audio_name,
    backing_audio_url,
)
from .models import LyricsDoc, SongItem
from .progress import STAGE_FETCH, STAGE_UPLOAD, STAGE_WAIT
from .setup import normalize_remote_url

logger = logging.getLogger(__name__)

REMOTE_APP_NAME = "singsong-remover"
DEFAULT_POLL_INTERVAL_SEC = 1.5
DEFAULT_HTTP_TIMEOUT_SEC = 60.0
DEFAULT_CHECK_TIMEOUT_SEC = 8.0


def _auth_headers(token: str | None) -> dict[str, str]:
    token = (token or "").strip()
    return {"Authorization": f"Bearer {token}"} if token else {}


def check_remote_remover(
    url: str | None,
    token: str | None = None,
    *,
    timeout: float = DEFAULT_CHECK_TIMEOUT_SEC,
    client_factory: Callable[..., httpx.Client] | None = None,
) -> dict[str, Any]:
    """Probe `{url}/api/health` for the Setup remote-processing connection status."""
    try:
        normalized = normalize_remote_url(url)
    except ValueError as exc:
        return {"ok": False, "message": str(exc)}
    if not normalized:
        return {"ok": False, "message": "Enter the server URL first."}
    factory = client_factory or httpx.Client
    try:
        response = None
        with factory(timeout=timeout, follow_redirects=True) as client:
            response = client.get(f"{normalized}/api/health", headers=_auth_headers(token))
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 401:
            return {"ok": False, "message": f"{normalized} refused the request: check the token (HTTP 401)."}
        return {"ok": False, "message": f"{normalized} answered HTTP {exc.response.status_code}."}
    except Exception as exc:
        return {"ok": False, "message": f"Could not reach {normalized}: {exc}"}
    if not isinstance(data, dict) or data.get("app") != REMOTE_APP_NAME:
        return {"ok": False, "message": f"{normalized} answered, but it is not a SingSong remover server."}
    if data.get("status") != "ready":
        reason = data.get("reason") or "the remover environment is missing"
        return {"ok": False, "message": f"Remote server is not ready: {reason}."}
    version = data.get("server_version") or data.get("version") or None
    llm = bool(data.get("llm"))
    llm_label = "LLM lyrics enabled" if llm else "no LLM configured (raw Whisper lyrics)"
    return {
        "ok": True,
        "message": f"Remote vocal remover ready ({version or 'unknown version'}; {llm_label}).",
        "version": version,
        "llm": llm,
    }


class RemoteBackingRemover:
    """Client for a remote SingSong remover server (see module docstring)."""

    def __init__(
        self,
        *,
        url_getter: Callable[[], str | None],
        token_getter: Callable[[], str | None] | None = None,
        data_dir: Path,
        audio_fetcher: Callable[[str], Path] | None = None,
        poll_interval_sec: float = DEFAULT_POLL_INTERVAL_SEC,
        http_timeout_sec: float = DEFAULT_HTTP_TIMEOUT_SEC,
        overall_timeout_sec: float = 1800.0,
        client_factory: Callable[..., httpx.Client] | None = None,
    ) -> None:
        self._url_getter = url_getter
        self._token_getter = token_getter or (lambda: None)
        self.data_dir = Path(data_dir)
        self._audio_fetcher = audio_fetcher
        self._poll_interval_sec = poll_interval_sec
        self._http_timeout_sec = http_timeout_sec
        self._overall_timeout_sec = overall_timeout_sec
        self._client_factory = client_factory or httpx.Client

    @property
    def backing_dir(self) -> Path:
        return self.data_dir / "backing"

    def url(self) -> str | None:
        try:
            return normalize_remote_url(self._url_getter())
        except ValueError:
            return None

    def token(self) -> str | None:
        return (self._token_getter() or "").strip() or None

    def cache_signature(self) -> str:
        return f"remote:{self.url() or ''}"

    def status(self) -> RemoverStatus:
        url = self.url()
        if not url:
            return RemoverStatus(available=False, reason="Remote vocal remover URL is not set.")
        # Reachability is checked at generate time (and by the Setup Test connection button);
        # status() stays offline so /api/setup never waits on the network. The worker's own
        # runtime decides whether qwen_asr or an LLM is available there.
        return RemoverStatus(available=True, reason=None, llm=True, asr=True)

    def _client(self) -> httpx.Client:
        return self._client_factory(
            timeout=self._http_timeout_sec,
            follow_redirects=True,
            headers=_auth_headers(self.token()),
        )

    def generate(
        self,
        item: SongItem,
        *,
        lyrics_known: bool,
        lyrics_source: str = LYRICS_SOURCE_LLM_REFINE,
        on_progress: Callable[[int, str], None] | None = None,
        web_lyrics: bool = False,
    ) -> BackingRemoval:
        url = self.url()
        if not url:
            raise BackingRemovalError("Remote vocal remover URL is not set.")
        if self._audio_fetcher is None:
            raise BackingRemovalError("no audio fetcher configured for remote processing")
        last_event: list[tuple[int, str] | None] = [None]

        def emit(percent: int, stage: str) -> None:
            if on_progress is None:
                return
            event = (percent, stage)
            if event == last_event[0]:
                return
            last_event[0] = event
            on_progress(percent, stage)

        emit(0, STAGE_FETCH)
        try:
            audio_path = Path(self._audio_fetcher(item.video_id))
        except Exception as exc:
            raise BackingRemovalError(f"could not fetch audio for {item.video_id}: {exc}") from exc
        if not audio_path.is_file():
            raise BackingRemovalError(f"audio file is missing: {audio_path}")
        emit(0, STAGE_UPLOAD)

        started = time.monotonic()
        try:
            with self._client() as client:
                response = client.post(
                    f"{url}/api/jobs",
                    json={
                        "video_id": item.video_id,
                        "artist": item.artist,
                        "title": item.title,
                        "duration_sec": item.duration_sec,
                        "lyrics_known": bool(lyrics_known),
                        "lyrics_source": lyrics_source,
                        "web_lyrics": bool(web_lyrics),
                    },
                )
                self._raise_for_status(response, url)
                job_id = str(response.json().get("id") or "")
                if not job_id:
                    raise BackingRemovalError("remote vocal remover returned no job id")
                with audio_path.open("rb") as handle:
                    response = client.put(
                        f"{url}/api/jobs/{job_id}/audio",
                        content=handle,
                        headers={"Content-Type": "application/octet-stream"},
                    )
                self._raise_for_status(response, url)
                emit(0, STAGE_WAIT)

                deadline = started + self._overall_timeout_sec
                while True:
                    response = client.get(f"{url}/api/jobs/{job_id}")
                    self._raise_for_status(response, url)
                    job = response.json()
                    state = str(job.get("state") or "")
                    raw_progress = job.get("progress")
                    progress: int | None = None
                    if isinstance(raw_progress, (int, float)) and not isinstance(raw_progress, bool):
                        progress = max(0, min(100, int(round(float(raw_progress)))))
                    stage = str(job.get("stage") or "")
                    if state == "running":
                        emit(progress if progress is not None else 0, stage)
                    elif state in {"awaiting_audio", "queued"}:
                        emit(0, STAGE_WAIT)
                    if state == "done":
                        if progress is not None:
                            emit(progress, stage)
                        break
                    if state == "error":
                        raise BackingRemovalError(
                            f"remote vocal remover failed: {job.get('error') or 'unknown error'}"
                        )
                    if time.monotonic() > deadline:
                        raise BackingRemovalError("remote vocal remover did not finish in time")
                    time.sleep(self._poll_interval_sec)

                response = client.get(f"{url}/api/jobs/{job_id}/result")
                self._raise_for_status(response, url)
                result = response.json()
                response = client.get(f"{url}/api/jobs/{job_id}/audio")
                self._raise_for_status(response, url)
                audio_bytes = response.content
        except BackingRemovalError:
            raise
        except httpx.HTTPError as exc:
            raise BackingRemovalError(f"remote vocal remover request failed: {exc}") from exc

        if not audio_bytes:
            raise BackingRemovalError("remote vocal remover returned an empty instrumental")
        target = self.backing_dir / backing_audio_name(item.video_id)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".tmp")
        try:
            tmp.write_bytes(audio_bytes)
            os.replace(tmp, target)
        finally:
            tmp.unlink(missing_ok=True)

        lyrics: LyricsDoc | None = None
        raw_lyrics = result.get("lyrics") if isinstance(result, dict) else None
        if isinstance(raw_lyrics, dict):
            try:
                lyrics = LyricsDoc.model_validate(raw_lyrics)
            except Exception:
                logger.warning("remote vocal remover returned an invalid lyrics doc for %s", item.video_id)
                lyrics = None
        return BackingRemoval(
            instrumental_audio=backing_audio_url(item.video_id),
            lyrics=lyrics,
            seconds=round(time.monotonic() - started, 2),
            model=result.get("model") if isinstance(result, dict) else None,
            device=result.get("device") if isinstance(result, dict) else None,
        )

    @staticmethod
    def _raise_for_status(response: httpx.Response, url: str) -> None:
        if response.status_code == 401:
            raise BackingRemovalError(f"remote vocal remover at {url} refused the request (HTTP 401: check the token)")
        if response.status_code >= 400:
            raise BackingRemovalError(
                f"remote vocal remover at {url} answered HTTP {response.status_code}: {response.text[:200]}"
            )
