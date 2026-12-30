from __future__ import annotations

import asyncio
import json
import logging
import mimetypes
import os
import shutil
import sys
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from . import __version__
from .align import AudioAligner
from .backing_remover import (
    MEDIA_NAME_RE,
    BackingRemoverChoice,
    NeuralBackingRemover,
)
from .config import Settings
from .events import EventHub
from .firewall import firewall_command, firewall_status, request_firewall_rule
from .llm import check_llm_connection
from .lrclib import LrclibGate
from .lyrics import LyricsService
from .lyrics_levels import (
    MAX_LEVEL_ROWS,
    LyricsLevelService,
    LyricsLevelStore,
    presentation_levels,
)
from .metadata import parse_video_song
from .mic_monitor import MicMonitor, NativeMicMonitor
from .models import Phase, RoomState, SearchResult, SongInput, Tier
from .network import candidate_lan_ips, detect_lan_ip
from .prep import BACKING_VOCAL_REMOVER, PrepCache, PrepManager
from .quality import PREP_VERSION
from .remote_remover import RemoteBackingRemover, check_remote_remover
from .remover_install import RemoverInstaller, remover_venv_python
from .remover_share import SharedRemoverServer
from .qr import display_url, guest_url, make_qr_svg
from .resources import resource_path
from .room import DuplicateSongError, RoomStore
from .setup import (
    SetupStore,
    asr_required,
    missing_setup_steps,
    remover_step_ready,
    setup_needed,
)
from .support import (
    YOUTUBE_SIGNIN_URL,
    AutostartManager,
    ShellContext,
    close_youtube_signin_window,
    diagnostics_text,
    directory_size,
    open_chrome_window,
    open_folder,
    os_name,
    platform_label,
    sidecar_label,
    youtube_account_from_profile,
)
from .vocal_detect import VocalCache, WhisperVocalDetector, prefetch_vocal_detector_model
from .youtube import YouTubeError, YouTubeGateway, extract_video_id
from .ytmusic import (
    YouTubeMusicError,
    YouTubeMusicGateway,
    match_official_audio,
    merge_search_results,
)

logger = logging.getLogger(__name__)

SEARCH_TIMEOUT_SEC = 20.0
SEARCH_CACHE_TTL_SEC = 45.0
SEARCH_CACHE_MAX = 32

# Windows' mimetypes registry maps .js to text/plain; browsers refuse ES modules served that way.
mimetypes.add_type("text/javascript", ".js")


class QueueRequest(BaseModel):
    room: str
    song: SongInput
    singer: str = Field(default="", max_length=60)
    device: str = Field(default="", max_length=64)
    index: int | None = Field(default=None, ge=0)


class SkipRequest(BaseModel):
    room: str
    device: str = Field(default="", max_length=64)
    song_id: str | None = None


class TransportRequest(BaseModel):
    room: str
    device: str = Field(default="", max_length=64)
    song_id: str | None = None
    action: Literal["pause", "play", "back"]


class TransportAck(BaseModel):
    id: int = Field(ge=0)


class SearchLevelRow(BaseModel):
    video_id: str = Field(min_length=1, max_length=32)
    artist: str = Field(default="", max_length=200)
    title: str = Field(default="", max_length=300)
    duration_sec: int = Field(default=0, ge=0, le=4 * 60 * 60)


class SearchLevelsRequest(BaseModel):
    room: str
    rows: list[SearchLevelRow] = Field(default_factory=list, max_length=MAX_LEVEL_ROWS)


class SetupUpdate(BaseModel):
    youtube_confirmed: bool | None = None
    network_confirmed: bool | None = None
    mic_device_ids: list[str] | None = Field(default=None, max_length=2)
    advertise_host: str | None = None
    guest_control: bool | None = None
    theme: str | None = None
    cast_app_id: str | None = None
    backing_mode: str | None = None
    lyrics_source: str | None = None
    force_generated_lyrics: bool | None = None
    web_lyrics: bool | None = None
    llm_base_url: str | None = None
    llm_model: str | None = None
    remover_location: str | None = None
    remover_remote_url: str | None = None
    remover_remote_token: str | None = None
    remover_share: bool | None = None
    remover_share_port: int | None = None
    remover_share_token: str | None = None


class MicMonitorMic(BaseModel):
    label: str = Field(default="", max_length=200)


class MicMonitorRequest(BaseModel):
    mics: list[MicMonitorMic] = Field(default_factory=list, max_length=2)
    gains: list[float] = Field(default_factory=list, max_length=2)
    mutes: list[bool] = Field(default_factory=list, max_length=2)


class PlaybackReport(BaseModel):
    song_id: str | None = None
    playing: bool = False
    position_sec: float = Field(default=0.0, ge=0)


class LlmTestRequest(BaseModel):
    base_url: str | None = None
    model: str | None = None


class RemoteRemoverTestRequest(BaseModel):
    url: str | None = None
    token: str | None = None


class UpdateInstallRequest(BaseModel):
    version: str | None = None


class UpdateReportRequest(BaseModel):
    state: str
    version: str | None = None
    downloaded: int | None = None
    total: int | None = None
    error: str | None = None


class FolderRequest(BaseModel):
    kind: str


class CacheRequest(BaseModel):
    kind: str


class AutostartRequest(BaseModel):
    enabled: bool


LOCAL_CLIENTS = {"127.0.0.1", "::1", "::ffff:127.0.0.1", "testclient"}


def default_mic_monitor() -> MicMonitor:
    if sys.platform == "win32":
        from .win_mic_monitor import WindowsMicMonitor

        return WindowsMicMonitor()
    return NativeMicMonitor()


def require_local(request: Request) -> None:
    if request.client is None or request.client.host not in LOCAL_CLIENTS:
        raise HTTPException(
            status_code=403,
            detail="Setup and host controls are only available on the host PC.",
        )


def prefetch_vocal_detector_model_if_needed(settings, vocal_detector) -> bool:
    """Start the tiny vocal-detector model download for apps that use the real detector."""
    if vocal_detector is not None:
        return False
    try:
        return prefetch_vocal_detector_model(settings.models_dir) is not None
    except Exception:
        logger.warning("could not start the vocal detector model prefetch", exc_info=True)
        return False


def autostart_speech_runtime(installer, local_remover, config) -> bool:
    """Fetch the Qwen3-ASR speech runtime in the background for an installed vocal remover.

    Installs that predate the speech runtime (or that switch the engine on later) need no
    button press. Only real installs qualify: the remover environment must already exist in the
    data folder, the runtime must be missing, and the running engine or shared processing must
    want it.
    """
    if installer is None:
        return False
    ready = getattr(installer, "speech_runtime_ready", None)
    if not callable(ready) or ready():
        return False
    if not asr_required(config):
        return False
    project_dir = getattr(installer, "project_dir", None)
    if project_dir is not None and remover_venv_python(project_dir) is None:
        return False
    python = getattr(local_remover, "python", None)
    if python is None or not Path(python).is_file():
        return False
    if not local_remover.status().available:
        return False
    if installer.status().get("state") == "installing":
        return False
    if not installer.installable():
        return False
    return bool(installer.start(on_done=local_remover.refresh, speech_only=True))


def create_app(
    settings: Settings,
    *,
    store: RoomStore | None = None,
    hub: EventHub | None = None,
    prep=None,
    youtube=None,
    ytmusic=None,
    lyrics=None,
    aligner=None,
    cache=None,
    lyrics_levels=None,
    setup_store: SetupStore | None = None,
    firewall_requester=None,
    firewall_info=None,
    vocal_detector=None,
    vocal_cache=None,
    remover=None,
    remover_installer=None,
    shell: ShellContext | None = None,
    autostart: AutostartManager | None = None,
    folder_opener=None,
    youtube_signin_opener=None,
    youtube_verify=None,
    youtube_window_closer=None,
    mic_monitor: MicMonitor | None = None,
) -> FastAPI:
    store = store or RoomStore(settings.state_path)
    hub = hub or EventHub()
    setup_store = setup_store or SetupStore(settings.config_path)
    mic_monitor = mic_monitor or default_mic_monitor()
    firewall_requester = firewall_requester or request_firewall_rule
    firewall_info = firewall_info or firewall_status
    youtube = youtube or YouTubeGateway(
        settings.audio_cache_dir,
        cookies_from_browser=settings.cookies_from_browser,
    )
    ytmusic = ytmusic or YouTubeMusicGateway()
    local_remover = remover if remover is not None else NeuralBackingRemover.autodetect(
        settings,
        llm_base_url=lambda: setup_store.config.llm_base_url,
        llm_model=lambda: setup_store.config.llm_model,
        audio_fetcher=getattr(youtube, "fetch_audio", None),
    )
    remote_remover = RemoteBackingRemover(
        url_getter=lambda: setup_store.config.remover_remote_url,
        token_getter=lambda: setup_store.config.remover_remote_token,
        data_dir=settings.data_dir,
        audio_fetcher=getattr(youtube, "fetch_audio", None),
        overall_timeout_sec=settings.remover_timeout_sec,
    )
    if remover is None:
        remover = BackingRemoverChoice(
            local=local_remover,
            remote=remote_remover,
            location=lambda: setup_store.config.remover_location,
        )
    installer = (
        remover_installer
        if remover_installer is not None
        else RemoverInstaller(settings.data_dir, speech_runtime=True)
    )
    desktop_shell = shell is not None
    shell = shell or ShellContext()
    shared_remover = SharedRemoverServer(
        data_dir=settings.data_dir,
        remover=local_remover,
        llm_getter=lambda: bool(
            setup_store.config.llm_base_url and setup_store.config.llm_model
        ),
    )
    autostart = autostart or AutostartManager(shell.app_exe)
    # In-app update bridge: the host page requests an install, the desktop shell picks the
    # request up (it polls GET /api/update) and reports progress back to POST /api/update/report.
    UPDATE_ACTIVE_STATES = {"requested", "downloading", "installing", "restarting"}
    UPDATE_STALE_SEC = 600.0
    update_lock = threading.Lock()
    update_state: dict[str, Any] = {
        "state": "idle",
        "version": None,
        "downloaded": 0,
        "total": 0,
        "error": None,
        "updated_at": time.time(),
    }

    def _updates_installable() -> bool:
        if not desktop_shell:
            return False
        # The Tauri updater replaces AppImage files; a .deb install is upgraded with apt instead.
        # The shell strips APPIMAGE from the sidecar environment, so the AppImage mount point in
        # --app-exe ("/tmp/.mount_<id>/usr/bin/singsong") is what tells the two apart.
        if sys.platform.startswith("linux"):
            app_exe = shell.app_exe or ""
            if not (os.environ.get("APPIMAGE") or "/.mount_" in app_exe):
                return False
        return True

    def _update_snapshot() -> dict[str, Any]:
        """Caller holds update_lock."""
        state = update_state["state"]
        if state in UPDATE_ACTIVE_STATES and time.time() - update_state["updated_at"] > UPDATE_STALE_SEC:
            update_state.update(state="error", error="The update did not finish.", updated_at=time.time())
        data = dict(update_state)
        data.pop("updated_at", None)
        data["shell"] = _updates_installable()
        data["current"] = __version__
        return data
    folder_opener = folder_opener or open_folder
    youtube_signin_opener = youtube_signin_opener or (
        lambda url: open_chrome_window(shell.chrome_path, shell.chrome_profile, url)
    )
    youtube_verify = youtube_verify or (
        lambda: youtube_account_from_profile(shell.chrome_profile)
    )
    youtube_window_closer = youtube_window_closer or (
        lambda: close_youtube_signin_window(shell.chrome_profile)
    )

    def autostart_speech_runtime_if_needed() -> bool:
        if installer is None:
            return False
        try:
            return autostart_speech_runtime(installer, local_remover, setup_store.config)
        except Exception:
            logger.warning("could not start the speech runtime download", exc_info=True)
            return False

    if installer is not None:
        try:
            installer.sync_sources()
        except Exception:  # never block startup on a stale staged copy
            logger.warning("could not refresh the installed vocal remover sources", exc_info=True)
        autostart_speech_runtime_if_needed()
    display_hub = EventHub()
    playback_state: dict | None = None
    # Newest guest transport request for the host page (pause/play/back); cleared by its ack.
    transport_request: dict | None = None
    transport_seq = 0

    def current_guest() -> tuple[str, str]:
        host = setup_store.config.advertise_host or detect_lan_ip()
        url = guest_url(host, settings.port, store.state.room_code)
        return url, make_qr_svg(url)

    def current_display_url() -> str:
        host = setup_store.config.advertise_host or detect_lan_ip()
        return display_url(host, settings.port, store.state.room_code)

    def local_remover_status():
        return local_remover.status() if local_remover is not None else remover.status()

    def remover_step_ready_now(config=None) -> bool:
        status = local_remover_status()
        return remover_step_ready(
            config or setup_store.config,
            local_available=status.available,
            asr_ready=bool(getattr(status, "asr", False)),
        )

    def setup_missing(config=None) -> list[str]:
        return missing_setup_steps(
            config or setup_store.config, remover_ready=remover_step_ready_now(config)
        )

    def setup_is_needed(config=None) -> bool:
        return setup_needed(
            config or setup_store.config, remover_ready=remover_step_ready_now(config)
        )

    def setup_payload() -> dict:
        url, qr = current_guest()
        config = setup_store.config
        candidates = candidate_lan_ips()
        if config.advertise_host and config.advertise_host not in candidates:
            candidates = [config.advertise_host, *candidates]
        remover_status = remover.status()
        local_status = local_remover.status() if local_remover is not None else remover_status
        install = installer.status() if installer is not None else None
        speech_ready = getattr(installer, "speech_runtime_ready", None) if installer is not None else None
        speech_missing = callable(speech_ready) and not bool(speech_ready())
        share_status = shared_remover.status()
        share_host = config.advertise_host or detect_lan_ip()
        return {
            "config": config.model_dump(mode="json"),
            "detected_ip": detect_lan_ip(),
            "candidate_ips": candidates,
            "guest_url": url,
            "qr_svg": qr,
            "display_url": current_display_url(),
            "room_code": store.state.room_code,
            "missing": setup_missing(config),
            "setup_needed": setup_is_needed(config),
            # Whether /api/youtube/status can check the Chrome profile in this run.
            "youtube_verify": bool(shell.chrome_profile),
            "firewall": firewall_info(settings.port),
            "vocal_remover": {
                "available": remover_status.available,
                "reason": remover_status.reason,
                "llm": remover_status.llm,
                "installable": bool(
                    installer is not None and installer.installable()
                )
                and not local_status.available,
                "install": install
                or {"state": "idle", "percent": 0, "stage": "", "error": None},
                "asr": {
                    "ready": bool(getattr(remover_status, "asr", False)),
                    "installable": bool(
                        installer is not None
                        and installer.installable()
                        and local_status.available
                        and not getattr(local_status, "asr", False)
                        and config.remover_location == "local"
                    ),
                },
                "local": {
                    "available": local_status.available,
                    "reason": local_status.reason,
                },
                "remote": {
                    "configured": bool(config.remover_remote_url),
                    "url": config.remover_remote_url,
                },
                "share": {
                    "enabled": config.remover_share,
                    "running": share_status["running"],
                    "port": config.remover_share_port,
                    "url": f"http://{share_host}:{config.remover_share_port}",
                    "token": bool(config.remover_share_token),
                    "error": share_status["error"],
                },
            },
        }

    def display_snapshot() -> dict:
        url, qr = current_guest()
        now = store.state.now_playing
        playback = playback_state
        if playback is not None and (now is None or playback.get("song_id") != now.id):
            playback = None

        if now is None:
            mode = "lobby"
        elif now.phase is not Phase.READY:
            mode = "preparing"
        elif now.tier is Tier.NO_LYRICS and not (playback and playback.get("playing")):
            mode = "prompt"
        else:
            mode = "player"

        now_payload = None
        if now is not None:
            now_payload = {
                "id": now.id,
                "title": now.title,
                "artist": now.artist,
                "singer": now.singer,
                "duration_sec": now.duration_sec,
                "phase": now.phase.value,
                "tier": now.tier.value if now.tier else None,
                "playback": now.playback.value if now.playback else None,
                "instrumental_video_id": now.instrumental_video_id,
                "instrumental_audio": now.instrumental_audio,
                "skip_suggested": now.skip_suggested,
                "shift_sec": now.shift_sec,
                "progress": now.progress,
                "prep_stage": now.prep_stage,
                "lyrics": now.lyrics.model_dump(mode="json") if now.lyrics else None,
            }

        queue_payload = [
            {
                "id": item.id,
                "title": item.title,
                "artist": item.artist,
                "singer": item.singer,
                "duration_sec": item.duration_sec,
                "phase": item.phase.value,
                "tier": item.tier.value if item.tier else None,
                "progress": item.progress,
                "prep_stage": item.prep_stage,
            }
            for item in store.state.queue
        ]
        last_played = store.state.history[0] if store.state.history else None
        just_sang = (
            {
                "title": last_played.title,
                "artist": last_played.artist,
                "singer": last_played.singer,
            }
            if last_played is not None
            else None
        )
        return {
            "v": 1,
            "theme": setup_store.config.theme,
            "room_code": store.state.room_code,
            "guest_url": url,
            "qr_svg": qr,
            "mode": mode,
            "queue": queue_payload,
            "now": now_payload,
            "just_sang": just_sang,
            "playback": playback,
        }

    def guest_playing() -> bool:
        now = store.state.now_playing
        return bool(
            now is not None
            and playback_state is not None
            and playback_state.get("song_id") == now.id
            and playback_state.get("playing")
        )

    def guest_state_payload() -> dict:
        payload = store.state.model_dump(mode="json")
        # Played snapshots are host-only (the Back button's replay stack): never broadcast them.
        payload.pop("played", None)
        payload["guest_control"] = bool(setup_store.config.guest_control)
        payload["theme"] = setup_store.config.theme
        # Lets the guest page freeze its now-playing equalizer while the host has the song paused.
        payload["playing"] = guest_playing()
        if transport_request is not None:
            payload["transport"] = dict(transport_request)
        return payload

    async def broadcast(state: RoomState) -> None:
        await hub.publish(json.dumps(guest_state_payload()))
        await display_hub.publish(json.dumps(display_snapshot()))

    lyrics_level_store = LyricsLevelStore(settings.lyrics_levels_path)
    lyrics_service = lyrics
    if prep is None:
        lyrics_service = lyrics_service or LyricsService(level_store=lyrics_level_store)
        aligner_service = aligner or AudioAligner(youtube)
        prep_cache = cache or PrepCache(settings.prep_cache_dir)
        detector = vocal_detector or WhisperVocalDetector(settings.models_dir)
        prefetch_vocal_detector_model_if_needed(settings, vocal_detector)
        prep = PrepManager(
            store,
            broadcast,
            youtube,
            lyrics_service,
            aligner_service,
            prep_cache,
            timeout_sec=settings.prep_timeout_sec,
            max_attempts=settings.max_align_attempts,
            vocal_detector=detector,
            vocal_cache=vocal_cache or VocalCache(settings.vocal_cache_dir),
            vocal_timeout_sec=settings.vocal_check_timeout_sec,
            backing_mode=lambda: setup_store.config.backing_mode,
            lyrics_source=lambda: setup_store.config.lyrics_source,
            force_generated_lyrics=lambda: setup_store.config.force_generated_lyrics,
            web_lyrics=lambda: setup_store.config.web_lyrics,
            remover=remover,
            remover_timeout_sec=settings.remover_timeout_sec,
            timing_detector=detector if hasattr(detector, "transcribe_words") else None,
        )
    if lyrics_service is None:
        # Injected prep keeps its own lyrics stub; the search probe still needs a gate.
        lyrics_service = LyricsService(level_store=lyrics_level_store)
    if lyrics_levels is None:
        gate = getattr(lyrics_service, "gate", None) or LrclibGate()
        lyrics_levels = LyricsLevelService(gate, lyrics_level_store)

    def generated_lyrics_available() -> bool:
        """True when prep runs the vocal remover and will transcribe a song without lyrics."""
        if setup_store.config.backing_mode != BACKING_VOCAL_REMOVER:
            return False
        try:
            return bool(remover is not None and remover.status().available)
        except Exception:
            logger.warning("could not read the vocal remover status", exc_info=True)
            return False

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store.reset_in_progress(PREP_VERSION)
        prep.kick()
        config = setup_store.config
        if config.remover_share:
            await asyncio.to_thread(
                shared_remover.apply,
                enabled=True,
                port=config.remover_share_port,
                token=config.remover_share_token,
            )
        try:
            yield
        finally:
            await asyncio.to_thread(mic_monitor.stop)
            await asyncio.to_thread(shared_remover.shutdown)
            closer = getattr(lyrics_levels, "close", None)
            if callable(closer):
                closer()

    app = FastAPI(title="SingSong", lifespan=lifespan)
    search_cache: dict[str, tuple[float, list[dict]]] = {}
    web_dir = resource_path("singsong", "web")
    static_dir = web_dir / "static"
    cast_dir = resource_path("cast", "receiver")

    def page_response(filename: str) -> Response:
        html = (web_dir / filename).read_text(encoding="utf-8")
        prefix = f"/static/{__version__}"
        html = html.replace('"/static/', f'"{prefix}/')
        html = html.replace('"/cast-assets/', f'"{prefix}/cast/')
        return Response(
            content=html,
            media_type="text/html",
            headers={"Cache-Control": "no-store"},
        )

    def require_room(code: str) -> None:
        if code != store.state.room_code:
            raise HTTPException(status_code=403, detail="Unknown room")

    def sse_response(
        request: Request, feed: EventHub, initial: str, event_name: str
    ) -> StreamingResponse:
        def shutting_down() -> bool:
            return bool(getattr(app.state, "shutdown_requested", False))

        async def stream():
            queue = feed.subscribe()
            try:
                yield f"event: {event_name}\ndata: {initial}\n\n"
                last_keepalive = time.monotonic()
                while True:
                    try:
                        payload = await asyncio.wait_for(queue.get(), timeout=0.5)
                    except asyncio.TimeoutError:
                        if await request.is_disconnected() or shutting_down():
                            break
                        if time.monotonic() - last_keepalive >= 5.0:
                            last_keepalive = time.monotonic()
                            yield ": keep-alive\n\n"
                        continue
                    yield f"event: {event_name}\ndata: {payload}\n\n"
            finally:
                feed.unsubscribe(queue)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/health")
    def health():
        return {
            "app": "singsong",
            "server_version": __version__,
            "setup_complete": setup_store.config.setup_complete,
            "setup_needed": setup_is_needed(setup_store.config),
        }

    @app.get("/api/room")
    def room_info(request: Request):
        require_local(request)
        url, qr = current_guest()
        config = setup_store.config
        return {
            "room_code": store.state.room_code,
            "guest_url": url,
            "qr_svg": qr,
            "state": store.state.model_dump(mode="json"),
            "setup_complete": config.setup_complete,
            "setup_needed": setup_is_needed(config),
            "server_version": __version__,
            "mic_device_ids": config.mic_device_ids,
            "cast_app_id": config.cast_app_id,
            "theme": config.theme,
        }

    @app.get("/api/setup")
    def get_setup(request: Request):
        require_local(request)
        return setup_payload()

    @app.post("/api/mics/monitor")
    def set_mic_monitor(body: MicMonitorRequest, request: Request):
        require_local(request)
        active = mic_monitor.apply([mic.label for mic in body.mics], body.gains, body.mutes)
        if not active:
            return {"mode": "browser", "latency_ms": None}
        latency = mic_monitor.latency_ms()
        return {
            "mode": mic_monitor.mode,
            "latency_ms": None if latency is None else round(float(latency), 1),
        }

    @app.delete("/api/mics/monitor")
    def clear_mic_monitor(request: Request):
        require_local(request)
        mic_monitor.stop()
        return {"mode": "browser", "latency_ms": None}

    @app.patch("/api/setup")
    async def patch_setup(update: SetupUpdate, request: Request):
        require_local(request)
        changes = update.model_dump(exclude_unset=True)
        for key, value in changes.items():
            if (
                key
                not in {
                    "advertise_host",
                    "cast_app_id",
                    "llm_base_url",
                    "llm_model",
                    "remover_remote_url",
                    "remover_remote_token",
                    "remover_share_token",
                }
                and value is None
            ):
                raise HTTPException(status_code=422, detail=f"{key} cannot be null")
        previous_host = setup_store.config.advertise_host
        previous_guest_control = setup_store.config.guest_control
        previous_theme = setup_store.config.theme
        previous_mode = setup_store.config.backing_mode
        previous_source = setup_store.config.lyrics_source
        previous_force = setup_store.config.force_generated_lyrics
        previous_web = setup_store.config.web_lyrics
        previous_llm = (setup_store.config.llm_base_url, setup_store.config.llm_model)
        previous_remover = (
            setup_store.config.remover_location,
            setup_store.config.remover_remote_url,
            setup_store.config.remover_remote_token,
        )
        previous_share = (
            setup_store.config.remover_share,
            setup_store.config.remover_share_port,
            setup_store.config.remover_share_token,
        )
        if (
            "advertise_host" in changes
            and changes["advertise_host"] != previous_host
            and "network_confirmed" not in changes
        ):
            changes["network_confirmed"] = False
        try:
            setup_store.update(**changes)
        except ValidationError as exc:
            errors = exc.errors(include_url=False)
            first = errors[0] if errors else {}
            field = ".".join(str(part) for part in first.get("loc", ()) if part != "body")
            message = str(first.get("msg", "Invalid value."))
            raise HTTPException(
                status_code=422, detail=f"{field}: {message}" if field else message
            ) from exc
        if setup_store.config.theme != previous_theme:
            # The phone page and TV display carry the theme in their state payloads.
            await broadcast(store.state)
        if setup_store.config.guest_control != previous_guest_control:
            await broadcast(store.state)
        if (
            ("backing_mode" in changes and setup_store.config.backing_mode != previous_mode)
            or (
                "lyrics_source" in changes
                and setup_store.config.lyrics_source != previous_source
            )
            or (
                "force_generated_lyrics" in changes
                and setup_store.config.force_generated_lyrics != previous_force
            )
            or ("web_lyrics" in changes and setup_store.config.web_lyrics != previous_web)
            or (
                (setup_store.config.llm_base_url, setup_store.config.llm_model)
                != previous_llm
            )
            or (
                (
                    setup_store.config.remover_location,
                    setup_store.config.remover_remote_url,
                    setup_store.config.remover_remote_token,
                )
                != previous_remover
            )
        ):
            # Waiting songs carry outcomes from the old backing source, lyrics mode, LLM or
            # processing location: prepare them again.
            store.requeue_queue_outcomes()
            await broadcast(store.state)
            prep.kick()
        share_config = setup_store.config
        if (
            share_config.remover_share,
            share_config.remover_share_port,
            share_config.remover_share_token,
        ) != previous_share:
            await asyncio.to_thread(
                shared_remover.apply,
                enabled=share_config.remover_share,
                port=share_config.remover_share_port,
                token=share_config.remover_share_token,
            )
        if changes.keys() & {"lyrics_source", "remover_location", "remover_share"}:
            autostart_speech_runtime_if_needed()
        return setup_payload()

    @app.post("/api/llm/test")
    def test_llm(payload: LlmTestRequest, request: Request):
        require_local(request)
        config = setup_store.config
        base_url = (
            (payload.base_url or "").strip()
            or (config.llm_base_url or "").strip()
            or os.environ.get("SINGSONG_LLM_BASE_URL", "").strip()
        )
        model = (
            (payload.model or "").strip()
            or (config.llm_model or "").strip()
            or os.environ.get("SINGSONG_LLM_MODEL", "").strip()
        )
        disable_thinking = os.environ.get("SINGSONG_LLM_DISABLE_THINKING", "").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }
        result = check_llm_connection(
            base_url,
            model,
            api_key=os.environ.get("SINGSONG_LLM_API_KEY") or None,
            disable_thinking=disable_thinking,
        )
        return result.as_dict()

    @app.post("/api/remover/remote/test")
    def test_remote_remover(payload: RemoteRemoverTestRequest, request: Request):
        require_local(request)
        config = setup_store.config
        url = (payload.url or "").strip() or config.remover_remote_url
        token = (payload.token or "").strip() or config.remover_remote_token
        return check_remote_remover(url, token or None)

    @app.post("/api/remover/install")
    def install_remover(request: Request):
        require_local(request)
        if local_remover is not None:
            status = local_remover.status()
            speech_ready = getattr(installer, "speech_runtime_ready", None)
            speech_missing = callable(speech_ready) and not bool(speech_ready())
            needs_install = (not status.available) or (status.available and speech_missing)
            if needs_install:
                if installer is None or not installer.installable():
                    raise HTTPException(
                        status_code=409,
                        detail="The vocal remover cannot be installed automatically on this build.",
                    )
                installer.start(
                    on_done=local_remover.refresh, speech_only=bool(status.available)
                )
        return setup_payload()

    @app.post("/api/setup/complete")
    def complete_setup(request: Request):
        require_local(request)
        missing = setup_missing()
        if missing:
            raise HTTPException(
                status_code=409,
                detail={"message": "Setup is not finished.", "missing": missing},
            )
        setup_store.update(setup_complete=True)
        return setup_payload()

    @app.post("/api/setup/firewall")
    def open_firewall(request: Request):
        require_local(request)
        started = bool(firewall_requester(settings.port))
        return {
            "started": started,
            "command": " ".join(firewall_command(settings.port)),
            **firewall_info(settings.port),
        }

    @app.post("/api/remover/share/firewall")
    def open_share_firewall(request: Request):
        require_local(request)
        port = setup_store.config.remover_share_port
        started = bool(firewall_requester(port))
        return {
            "started": started,
            "port": port,
            "command": " ".join(firewall_command(port)),
            **firewall_info(port),
        }

    @app.get("/api/app")
    def app_info(request: Request):
        require_local(request)
        autostart_state = autostart.state()
        data_dir = settings.data_dir.resolve()
        return {
            "app_version": __version__,
            "platform": platform_label(),
            "os_name": os_name() if sys.platform == "linux" else None,
            "desktop_shell": desktop_shell,
            "data_dir": str(data_dir),
            "logs_dir": str(data_dir / "logs"),
            "chrome_path": shell.chrome_path,
            "chrome_note": shell.chrome_note,
            "chrome_profile": shell.chrome_profile,
            "autostart": {
                "supported": bool(autostart_state.get("supported")),
                "enabled": bool(autostart_state.get("enabled")),
            },
            "caches": {
                "audio": directory_size(settings.audio_cache_dir),
                "prep": directory_size(settings.prep_cache_dir),
            },
        }

    @app.get("/api/update")
    def update_status(request: Request):
        require_local(request)
        with update_lock:
            return _update_snapshot()

    @app.post("/api/update/install")
    def update_install(request: Request, payload: UpdateInstallRequest | None = None):
        require_local(request)
        if not _updates_installable():
            raise HTTPException(
                status_code=409,
                detail="In-app updates are only available in the packaged SingSong desktop app.",
            )
        with update_lock:
            if update_state["state"] not in UPDATE_ACTIVE_STATES:
                version = ((payload.version if payload else None) or "").strip() or None
                update_state.update(
                    state="requested",
                    version=version,
                    downloaded=0,
                    total=0,
                    error=None,
                    updated_at=time.time(),
                )
            return _update_snapshot()

    @app.post("/api/update/report")
    def update_report(report: UpdateReportRequest, request: Request):
        require_local(request)
        if report.state not in UPDATE_ACTIVE_STATES | {"idle", "error"}:
            raise HTTPException(status_code=422, detail=f"Unknown update state: {report.state}")
        with update_lock:
            update_state["state"] = report.state
            update_state["updated_at"] = time.time()
            if report.version is not None and report.version.strip():
                update_state["version"] = report.version.strip()
            if report.downloaded is not None:
                update_state["downloaded"] = max(0, int(report.downloaded))
            if report.total is not None:
                update_state["total"] = max(0, int(report.total))
            if report.state == "error":
                update_state["error"] = report.error or "The update failed."
            elif report.state == "idle":
                update_state["error"] = None
                update_state["version"] = None
                update_state["downloaded"] = 0
                update_state["total"] = 0
            else:
                update_state["error"] = None
            return _update_snapshot()

    @app.post("/api/support/open-folder")
    def support_open_folder(payload: FolderRequest, request: Request):
        require_local(request)
        folders = {
            "data": settings.data_dir,
            "logs": settings.data_dir / "logs",
        }
        path = folders.get(payload.kind)
        if path is None:
            raise HTTPException(status_code=400, detail="Unknown folder kind.")
        try:
            folder_opener(path)
        except OSError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        return {"ok": True}

    @app.post("/api/youtube/signin")
    def youtube_signin(request: Request):
        require_local(request)
        started = bool(youtube_signin_opener(YOUTUBE_SIGNIN_URL))
        return {"started": started, "url": YOUTUBE_SIGNIN_URL}

    @app.get("/api/youtube/status")
    def youtube_status(request: Request):
        require_local(request)
        if not setup_store.config.youtube_confirmed:
            account = youtube_verify()
            if account is not None:
                setup_store.update(
                    youtube_confirmed=True,
                    youtube_account_email=account.get("email") or "",
                    youtube_account_name=account.get("name") or "",
                )
                youtube_window_closer()
        return setup_payload()

    @app.post("/api/support/clear-cache")
    def support_clear_cache(payload: CacheRequest, request: Request):
        require_local(request)
        caches = {
            "audio": settings.audio_cache_dir,
            "prep": settings.prep_cache_dir,
        }
        path = caches.get(payload.kind)
        if path is None:
            raise HTTPException(status_code=400, detail="Unknown cache kind.")
        if path.exists():
            shutil.rmtree(path)
        return {"ok": True}

    @app.post("/api/support/autostart")
    def support_autostart(payload: AutostartRequest, request: Request):
        require_local(request)
        try:
            if payload.enabled:
                autostart.enable()
            else:
                autostart.disable()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        state = autostart.state()
        return {
            "supported": bool(state.get("supported")),
            "enabled": bool(state.get("enabled")),
        }

    @app.get("/api/support/diagnostics")
    def support_diagnostics(request: Request):
        require_local(request)
        config = setup_store.config
        now = store.state.now_playing
        data_dir = settings.data_dir.resolve()
        return {
            "text": diagnostics_text(
                app_version=__version__,
                server_version=__version__,
                platform=platform_label(),
                os_name_value=os_name() if sys.platform == "linux" else None,
                desktop_shell=desktop_shell,
                setup_complete=config.setup_complete,
                setup_needed=setup_is_needed(config),
                now_playing_title=now.title if now is not None else None,
                queue_length=len(store.state.queue),
                chrome_path=shell.chrome_path,
                chrome_note=shell.chrome_note,
                chrome_profile=shell.chrome_profile,
                sidecar=sidecar_label(),
                data_dir=str(data_dir),
                logs_dir=str(data_dir / "logs"),
            )
        }

    @app.post("/api/app/quit")
    async def quit_app(request: Request):
        require_local(request)
        app.state.shutdown_requested = True
        server = getattr(app.state, "uvicorn_server", None)
        if server is not None:
            loop = asyncio.get_running_loop()
            loop.call_later(0.2, lambda: setattr(server, "should_exit", True))
        return {"quitting": True}

    @app.get("/api/time")
    def server_time():
        return {"now_ms": int(time.time() * 1000)}

    @app.get("/api/display")
    def get_display(room: str = Query(...)):
        require_room(room)
        return display_snapshot()

    @app.get("/api/display/events")
    async def display_events(request: Request, room: str = Query(...)):
        require_room(room)
        return sse_response(
            request, display_hub, json.dumps(display_snapshot()), "display"
        )

    @app.post("/api/host/playback")
    async def host_playback(
        report: PlaybackReport, request: Request, room: str = Query(...)
    ):
        nonlocal playback_state
        require_local(request)
        require_room(room)
        was_playing = guest_playing()
        playback_state = {
            "song_id": report.song_id,
            "playing": report.playing,
            "position_sec": report.position_sec,
            "at_ms": int(time.time() * 1000),
        }
        await display_hub.publish(json.dumps(display_snapshot()))
        # The 4 Hz heartbeat only tells guests when play/pause flips, not every tick.
        if guest_playing() != was_playing:
            await hub.publish(json.dumps(guest_state_payload()))
        return {"ok": True}

    @app.get("/api/state")
    def get_state(request: Request, room: str = Query(...)):
        require_local(request)
        require_room(room)
        return store.state.model_dump(mode="json")

    async def prefer_official_audio(result: SearchResult) -> SearchResult:
        """Play the official song edit in place of a video of the same recording."""
        artist, title = parse_video_song(result.title, result.channel)
        if not artist or not title:
            return result
        try:
            songs = await asyncio.to_thread(ytmusic.search_songs, f"{artist} {title}", 8)
        except YouTubeMusicError as exc:
            logger.warning("official audio match failed for %s: %s", result.video_id, exc)
            return result
        match = match_official_audio(artist, title, result.duration_sec, songs)
        if match is None:
            return result
        logger.info(
            "lookup %s (%r) resolved to official song %s (%r)",
            result.video_id,
            result.title,
            match.video_id,
            match.title,
        )
        return match

    @app.get("/api/search")
    async def search(
        room: str = Query(...),
        q: str = Query(..., min_length=2, max_length=200),
    ):
        require_room(room)
        key = " ".join(q.split()).lower()
        cached = search_cache.get(key)
        if cached is not None and time.monotonic() - cached[0] < SEARCH_CACHE_TTL_SEC:
            return {"results": cached[1]}
        if cached is not None:
            search_cache.pop(key, None)
        try:
            video_result, song_result = await asyncio.wait_for(
                asyncio.gather(
                    asyncio.to_thread(youtube.search, q, 10),
                    asyncio.to_thread(ytmusic.search_songs, q, 8),
                    return_exceptions=True,
                ),
                timeout=SEARCH_TIMEOUT_SEC,
            )
        except asyncio.TimeoutError as exc:
            raise HTTPException(status_code=504, detail="Search timed out — try again.") from exc
        if isinstance(song_result, Exception):
            logger.warning("YouTube Music song search failed for %r: %s", q, song_result)
            song_result = []
        if isinstance(video_result, Exception):
            if not song_result:
                detail = (
                    str(video_result)
                    if isinstance(video_result, YouTubeError)
                    else "YouTube search failed."
                )
                raise HTTPException(status_code=502, detail=detail)
            logger.warning("YouTube search failed for %r: %s", q, video_result)
            video_result = []
        results = merge_search_results(q, song_result, video_result, limit=8)
        payload = [result.model_dump(mode="json") for result in results]
        search_cache[key] = (time.monotonic(), payload)
        while len(search_cache) > SEARCH_CACHE_MAX:
            search_cache.pop(next(iter(search_cache)))
        return {"results": payload}

    @app.get("/api/lookup")
    async def lookup(
        room: str = Query(...),
        url: str = Query(..., min_length=1, max_length=500),
    ):
        require_room(room)
        video_id = extract_video_id(url)
        if video_id is None:
            raise HTTPException(status_code=400, detail="Not a YouTube link.")
        try:
            result = await asyncio.wait_for(
                asyncio.to_thread(youtube.lookup, video_id),
                timeout=SEARCH_TIMEOUT_SEC,
            )
        except asyncio.TimeoutError as exc:
            raise HTTPException(status_code=504, detail="Lookup timed out — try again.") from exc
        except YouTubeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        result = await prefer_official_audio(result)
        return {"results": [result.model_dump(mode="json")]}

    @app.post("/api/search/levels")
    async def search_lyrics_levels(payload: SearchLevelsRequest):
        require_room(payload.room)
        result = await asyncio.to_thread(lyrics_levels.resolve, payload.rows)
        result["levels"] = presentation_levels(
            result.get("levels") or {}, generation_available=generated_lyrics_available()
        )
        return result

    @app.post("/api/queue", status_code=201)
    async def add_to_queue(request: QueueRequest):
        require_room(request.room)
        try:
            store.add_song(
                request.song,
                singer=request.singer.strip(),
                added_by=request.device.strip(),
                index=request.index,
            )
        except DuplicateSongError as exc:
            raise HTTPException(
                status_code=409, detail="That song is already in the queue."
            ) from exc
        await broadcast(store.state)
        prep.kick()
        return guest_state_payload()

    @app.delete("/api/queue/{song_id}")
    async def remove_from_queue(song_id: str, room: str = Query(...), device: str = Query(default="")):
        require_room(room)
        if not any(item.id == song_id for item in store.state.queue):
            raise HTTPException(status_code=404, detail="Song is not waiting in the queue.")
        owner = store.owner_of(song_id)
        if owner and owner != device.strip() and not setup_store.config.guest_control:
            raise HTTPException(
                status_code=403,
                detail="Only the phone that added this song can remove it.",
            )
        store.remove_queued(song_id)
        await broadcast(store.state)
        return guest_state_payload()

    @app.post("/api/queue/skip")
    async def skip_now_playing(request: SkipRequest):
        require_room(request.room)
        now = store.state.now_playing
        if now is None:
            raise HTTPException(status_code=409, detail="Nothing is playing.")
        if request.song_id is not None and request.song_id != now.id:
            raise HTTPException(status_code=409, detail="That song is no longer playing.")
        owner = store.owner_of(now.id)
        own_song = owner != "" and owner == request.device.strip()
        if not (setup_store.config.guest_control or own_song):
            raise HTTPException(status_code=403, detail="Only the host can skip this song.")
        store.advance()
        await broadcast(store.state)
        prep.kick()
        return guest_state_payload()

    @app.post("/api/queue/transport")
    async def guest_transport(request: TransportRequest):
        nonlocal transport_request, transport_seq
        require_room(request.room)
        now = store.state.now_playing
        if now is None:
            raise HTTPException(status_code=409, detail="Nothing is playing.")
        if request.song_id is not None and request.song_id != now.id:
            raise HTTPException(status_code=409, detail="That song is no longer playing.")
        owner = store.owner_of(now.id)
        own_song = owner != "" and owner == request.device.strip()
        if not (setup_store.config.guest_control or own_song):
            raise HTTPException(status_code=403, detail="Only the host can control playback.")
        transport_seq += 1
        transport_request = {
            "id": transport_seq,
            "action": request.action,
            "song_id": now.id,
            "at_ms": int(time.time() * 1000),
        }
        payload = guest_state_payload()
        await hub.publish(json.dumps(payload))
        return payload

    @app.post("/api/host/advance")
    async def host_advance(request: Request, room: str = Query(...)):
        require_local(request)
        require_room(room)
        store.advance()
        await broadcast(store.state)
        prep.kick()
        return store.state.model_dump(mode="json")

    @app.post("/api/host/previous")
    async def host_previous(request: Request, room: str = Query(...)):
        require_local(request)
        require_room(room)
        item = store.previous()
        if item is not None:
            await broadcast(store.state)
            prep.kick()
        payload = store.state.model_dump(mode="json")
        payload["went_back"] = item is not None
        return payload

    @app.post("/api/host/transport/ack")
    async def host_transport_ack(request: Request, ack: TransportAck, room: str = Query(...)):
        nonlocal transport_request
        require_local(request)
        require_room(room)
        if transport_request is not None and transport_request["id"] == ack.id:
            transport_request = None
        return {"ok": True}

    @app.delete("/api/host/queue/{song_id}")
    async def host_remove_from_queue(request: Request, song_id: str, room: str = Query(...)):
        require_local(request)
        require_room(room)
        index = next((i for i, item in enumerate(store.state.queue) if item.id == song_id), None)
        if index is None:
            raise HTTPException(status_code=404, detail="Song is not waiting in the queue.")
        item = store.state.queue[index]
        removed = {
            "video_id": item.video_id,
            "title": item.title,
            "artist": item.artist,
            "duration_sec": item.duration_sec,
            "thumbnail_url": item.thumbnail_url,
            "singer": item.singer,
        }
        store.remove_queued(song_id)
        await broadcast(store.state)
        prep.kick()
        payload = store.state.model_dump(mode="json")
        payload["removed"] = removed
        payload["index"] = index
        return payload

    @app.post("/api/host/backing")
    async def host_backing(
        request: Request,
        room: str = Query(...),
        source: Literal["original", "instrumental"] = Query(...),
    ):
        require_local(request)
        require_room(room)
        current = store.state.now_playing
        if current is None:
            raise HTTPException(status_code=409, detail="Nothing is playing.")
        updated = store.set_backing(current.id, source)
        if updated is None:
            raise HTTPException(
                status_code=409,
                detail="No instrumental backing is available for this song.",
            )
        await broadcast(store.state)
        return store.state.model_dump(mode="json")

    @app.post("/api/host/fallback")
    async def host_fallback(request: Request, room: str = Query(...)):
        return await host_backing(request, room, "original")

    @app.get("/api/events")
    async def events(request: Request, room: str = Query(...)):
        require_room(room)
        return sse_response(request, hub, json.dumps(guest_state_payload()), "state")

    @app.get("/media/backing/{name}")
    def backing_audio(name: str, request: Request):
        require_local(request)
        if not MEDIA_NAME_RE.match(name):
            raise HTTPException(status_code=404, detail="Not found")
        path = settings.data_dir / "backing" / name
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Not found")
        return FileResponse(
            path,
            media_type="audio/mpeg",
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/")
    def guest_page():
        return page_response("index.html")

    @app.get("/host")
    def host_page(request: Request):
        require_local(request)
        return page_response("host.html")

    @app.get("/display")
    def display_page():
        return page_response("display.html")

    if static_dir.is_dir():
        if cast_dir.is_dir():
            app.mount(
                f"/static/{__version__}/cast",
                StaticFiles(directory=cast_dir),
                name="cast-versioned",
            )
        app.mount(
            f"/static/{__version__}",
            StaticFiles(directory=static_dir),
            name="static-versioned",
        )
        app.mount("/static", StaticFiles(directory=static_dir), name="static")
    if cast_dir.is_dir():
        app.mount("/cast-assets", StaticFiles(directory=cast_dir), name="cast-assets")

    return app
