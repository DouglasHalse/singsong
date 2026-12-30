"""Neural vocal-remover backend for the vocal-remover backing mode.

The neural karaoke feature runs in its own uv project (`<repo>/neural_karaoke`, or the copy
the app installs under `<data_dir>/neural_karaoke`): its audio-separator/torch environment
cannot be installed in the app's own environment (audio-separator needs numpy>=2, the app
pins numpy<2 via audio-offset-finder). This module runs its `run.py` as a subprocess for a
queued song:

- `--instrumental-only` when synced lyrics are already known (separation only);
- otherwise the full pipeline (separation + Whisper transcript + LLM prediction);
- the app fetches the song audio into its cache first and passes it as `--audio`, so the
  CLI does not run its own yt-dlp download (the CLI still falls back to `--video-id`
  downloading when used standalone);
- `--progress-stdout` streams `@@progress {"stage": ..., "fraction": 0..1}` lines; the
  fraction is the progress within that stage and `StageProgress` weights the stages into
  the 0-100% song progress shown while preparing (`singsong/progress.py`);
- the instrumental WAV is encoded to `<data_dir>/backing/<video_id>.mp3` and
  served at `/media/backing/<video_id>.mp3`; the WAV stems are deleted afterwards.
"""

from __future__ import annotations

import json
import logging
import os
import re
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping

from .models import LyricsDoc, SongItem
from .progress import (
    RUN_FULL,
    RUN_INSTRUMENTAL_ONLY,
    STAGE_DECODE,
    STAGE_ENCODE,
    STAGE_FETCH,
    STAGE_PREDICT,
    STAGE_QWEN,
    STAGE_SEPARATE,
    STAGE_TRANSCRIBE,
    STAGE_WEB,
    PrepTimings,
    StageProgress,
)
from .setup import REMOVER_LOCATION_REMOTE

logger = logging.getLogger(__name__)

BACKING_MEDIA_PREFIX = "/media/backing/"
MEDIA_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{11}\.mp3$")
PROGRESS_PREFIX = "@@progress "
# Longest silence from the CLI while it is computing. Its progress printer repeats the last
# line every 10 s while stages work silently (model loads, web lookup, LLM request), so a
# longer silence means the CLI process is stuck.
IDLE_TIMEOUT_SEC = 240.0
ENV_REMOVER_PYTHON = "SINGSONG_NEURAL_KARAOKE_PYTHON"
ENV_REMOVER_DIR = "SINGSONG_NEURAL_KARAOKE_DIR"
LYRICS_SOURCE_RAW_WHISPER = "raw_whisper"
LYRICS_SOURCE_LLM_REFINE = "llm_refine"
LYRICS_SOURCE_QWEN = "qwen_asr"
ASR_MODEL_DIRNAME = "qwen3-asr"
ASR_MODEL_FILENAME = "Qwen3-ASR-1.7B-Q8_0.gguf"
ASR_MMPROJ_FILENAME = "mmproj-Qwen3-ASR-1.7B-Q8_0.gguf"
ASR_SIGNATURE = "qwen3-asr-1.7b-q8"
ENV_ASR_BASE_URL = "SINGSONG_ASR_BASE_URL"
REMOVER_PROJECT_DIRNAME = "neural_karaoke"
REMOVER_SOURCE_MODULES = (
    "__init__.py",
    "models.py",
    "quality.py",
    "vocal_detect.py",
    "neural_karaoke.py",
    "neural_sync.py",
    "web_lyrics.py",
    "youtube.py",
)
_WAV_STEMS = ("source.wav", "vocals.wav", "instrumental.wav")


class BackingRemovalError(RuntimeError):
    pass


@dataclass(frozen=True)
class RemoverStatus:
    available: bool
    reason: str | None = None
    llm: bool = False
    asr: bool = False


@dataclass(frozen=True)
class BackingRemoval:
    instrumental_audio: str
    lyrics: LyricsDoc | None
    seconds: float
    model: str | None = None
    device: str | None = None


def backing_audio_name(video_id: str) -> str:
    return f"{video_id}.mp3"


def backing_audio_url(video_id: str) -> str:
    return f"{BACKING_MEDIA_PREFIX}{backing_audio_name(video_id)}"


def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def remover_venv_python(project_dir: Path) -> Path | None:
    venv = project_dir / ".venv"
    for candidate in (venv / "Scripts" / "python.exe", venv / "bin" / "python"):
        if candidate.is_file():
            return candidate
    return None


def runtime_remover_dir(data_dir: Path) -> Path:
    """Where the app installs the neural karaoke project: `<data_dir>/neural_karaoke`."""
    return Path(data_dir) / REMOVER_PROJECT_DIRNAME


def llama_runtime_dir(data_dir: Path) -> Path:
    """llama.cpp `llama-server` and its DLLs (installed by the app): `<data_dir>/tools/llama`."""
    return Path(data_dir) / "tools" / "llama"


def llama_server_name(platform_name: str | None = None) -> str:
    return "llama-server.exe" if (platform_name or sys.platform) == "win32" else "llama-server"


def asr_model_dir(models_dir: Path) -> Path:
    return Path(models_dir) / ASR_MODEL_DIRNAME


def asr_runtime_paths(
    data_dir: Path, models_dir: Path | None = None, *, platform_name: str | None = None
) -> tuple[Path, Path, Path] | None:
    """(llama-server binary, Qwen3-ASR model, projector) when the speech runtime is installed."""
    models = Path(models_dir) if models_dir is not None else Path(data_dir) / "models"
    binary = llama_runtime_dir(data_dir) / llama_server_name(platform_name)
    model = asr_model_dir(models) / ASR_MODEL_FILENAME
    mmproj = asr_model_dir(models) / ASR_MMPROJ_FILENAME
    if binary.is_file() and model.is_file() and mmproj.is_file():
        return binary, model, mmproj
    return None


def default_remover_paths(
    root: Path | None = None, *, runtime_dir: Path | None = None
) -> tuple[Path | None, Path]:
    """Interpreter and CLI of the neural karaoke project.

    Precedence: `SINGSONG_NEURAL_KARAOKE_DIR` / `SINGSONG_NEURAL_KARAOKE_PYTHON` overrides,
    then a source checkout (`<root>/neural_karaoke`), then the app-installed copy under
    `<runtime_dir>/neural_karaoke`.
    """
    root = Path(root) if root is not None else repo_root()
    repo_project = root / REMOVER_PROJECT_DIRNAME
    override_python = os.environ.get(ENV_REMOVER_PYTHON, "").strip()
    override_dir = os.environ.get(ENV_REMOVER_DIR, "").strip()
    candidates: list[tuple[Path | None, Path]] = []
    if override_dir:
        project = Path(override_dir).expanduser()
        python = (
            Path(override_python).expanduser()
            if override_python
            else remover_venv_python(project)
        )
        candidates.append((python, project / "run.py"))
    elif override_python:
        candidates.append((Path(override_python).expanduser(), repo_project / "run.py"))
    # A stale override must not hide a usable checkout or app-installed runtime.
    candidates.append((remover_venv_python(repo_project), repo_project / "run.py"))
    if runtime_dir is not None:
        installed = runtime_remover_dir(runtime_dir)
        candidates.append((remover_venv_python(installed), installed / "run.py"))
    for python, script in candidates:
        if python is not None and python.is_file() and script.is_file():
            return python, script
    python, script = candidates[0]
    if python is not None and not python.is_file():
        python = None
    return python, script


def parse_progress(payload: str) -> tuple[float | None, str, str | None]:
    """`{"fraction": 0.42, "stage": "separate"}` -> `(0.42, "separate", None)`.

    `fraction` is the fraction *within* `stage`; `device` is present on the CLI's first line.
    Returns `(None, "", None)` when malformed.
    """
    try:
        data = json.loads(payload)
        fraction = float(data["fraction"])
    except (ValueError, KeyError, TypeError):
        return None, "", None
    stage = data.get("stage")
    device = data.get("device")
    return (
        max(0.0, min(1.0, fraction)),
        stage if isinstance(stage, str) else "",
        device if isinstance(device, str) and device else None,
    )


def _encode_mp3(source: Path, destination: Path) -> None:
    try:
        completed = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-nostdin",
                "-v",
                "error",
                "-i",
                str(source),
                "-codec:a",
                "libmp3lame",
                "-q:a",
                "2",
                "-f",
                "mp3",
                str(destination),
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=300,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        detail = getattr(exc, "stderr", "") or ""
        raise BackingRemovalError(
            f"could not encode instrumental to MP3: {exc} {detail[:200]}".strip()
        ) from exc


def _kill_process(process: subprocess.Popen) -> None:
    pid = getattr(process, "pid", None)
    if os.name == "posix" and isinstance(pid, int):
        try:
            os.killpg(os.getpgid(pid), signal.SIGKILL)
            return
        except OSError:
            pass
    elif os.name == "nt" and isinstance(pid, int):
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        process.kill()
    except OSError:
        pass


def _tail(path: Path, limit: int = 400) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return " ".join(text[-limit:].split())


def _reason_with_tail(reason: str, path: Path) -> str:
    tail = _tail(path)
    return f"{reason}: {tail}" if tail else reason


class NeuralBackingRemover:
    """Runs the neural karaoke CLI for a queued song."""

    def __init__(
        self,
        *,
        python: Path | None,
        script: Path,
        data_dir: Path,
        models_dir: Path,
        audio_cache_dir: Path,
        timeout_sec: float = 300.0,
        idle_timeout_sec: float = IDLE_TIMEOUT_SEC,
        env: Mapping[str, str] | None = None,
        popen: Callable[..., Any] = subprocess.Popen,
        encode: Callable[[Path, Path], None] | None = None,
        root: Path | None = None,
        llm_base_url: Callable[[], str | None] | None = None,
        llm_model: Callable[[], str | None] | None = None,
        audio_fetcher: Callable[[str], Path] | None = None,
    ) -> None:
        self.python = Path(python) if python is not None else None
        self.script = Path(script)
        self.data_dir = Path(data_dir)
        self.models_dir = Path(models_dir)
        self.audio_cache_dir = Path(audio_cache_dir)
        self.timeout_sec = timeout_sec
        self.idle_timeout_sec = float(idle_timeout_sec)
        self._env = dict(env) if env is not None else None
        self._popen = popen
        self._encode = encode or _encode_mp3
        self._root = Path(root) if root is not None else repo_root()
        self._llm_base_url = llm_base_url
        self._llm_model = llm_model
        self._audio_fetcher = audio_fetcher
        self._timings = PrepTimings(Path(data_dir) / "prep_timings.json")
        self._video_locks: dict[str, threading.Lock] = {}
        self._video_locks_guard = threading.Lock()
        self._active: dict[str, Any] = {}
        self._active_guard = threading.Lock()

    def _video_lock(self, video_id: str) -> threading.Lock:
        with self._video_locks_guard:
            lock = self._video_locks.get(video_id)
            if lock is None:
                lock = self._video_locks[video_id] = threading.Lock()
            return lock

    def cancel(self, video_id: str) -> bool:
        """Stop the CLI subprocess running for `video_id`, if one is active."""
        with self._active_guard:
            process = self._active.get(video_id)
        if process is None:
            return False
        _kill_process(process)
        return True

    @classmethod
    def autodetect(
        cls,
        settings: Any,
        *,
        llm_base_url: Callable[[], str | None] | None = None,
        llm_model: Callable[[], str | None] | None = None,
        audio_fetcher: Callable[[str], Path] | None = None,
    ) -> "NeuralBackingRemover":
        python, script = default_remover_paths(runtime_dir=getattr(settings, "data_dir", None))
        return cls(
            python=python,
            script=script,
            data_dir=settings.data_dir,
            models_dir=settings.models_dir,
            audio_cache_dir=settings.audio_cache_dir,
            timeout_sec=getattr(settings, "remover_timeout_sec", 1800.0),
            llm_base_url=llm_base_url,
            llm_model=llm_model,
            audio_fetcher=audio_fetcher,
        )

    def refresh(self) -> None:
        """Re-resolve interpreter and CLI after the runtime was installed into the data dir."""
        self.python, self.script = default_remover_paths(self._root, runtime_dir=self.data_dir)

    @property
    def backing_dir(self) -> Path:
        return self.data_dir / "backing"

    def _environment(self) -> dict[str, str]:
        env = dict(os.environ if self._env is None else self._env)
        # Inherited python variables would shadow the remover venv's own packages.
        for name in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"):
            env.pop(name, None)
        env.setdefault("PYTHONIOENCODING", "utf-8")
        return env

    def _llm_settings(self) -> tuple[str | None, str | None]:
        """In-app Setup values win; SINGSONG_LLM_BASE_URL / SINGSONG_LLM_MODEL stay the dev fallback."""
        env = self._environment()

        def pick(resolver: Callable[[], str | None] | None, env_name: str) -> str | None:
            value = resolver() if resolver is not None else None
            text = str(value).strip() if value is not None else ""
            if not text:
                text = str(env.get(env_name) or "").strip()
            return text or None

        return (
            pick(self._llm_base_url, "SINGSONG_LLM_BASE_URL"),
            pick(self._llm_model, "SINGSONG_LLM_MODEL"),
        )

    def llm_signature(self) -> str:
        base_url, model = self._llm_settings()
        return f"{base_url or ''}|{model or ''}" if base_url and model else ""

    def _asr_available(self) -> bool:
        return asr_runtime_paths(self.data_dir, self.models_dir) is not None or bool(
            self._environment().get(ENV_ASR_BASE_URL, "").strip()
        )

    def asr_signature(self) -> str:
        return ASR_SIGNATURE if self._asr_available() else ""

    def status(self) -> RemoverStatus:
        if self.python is None or not self.python.is_file():
            if not self.script.is_file():
                return RemoverStatus(available=False, reason="Vocal remover is not installed yet.")
            return RemoverStatus(
                available=False,
                reason=(
                    f"Neural karaoke environment has no interpreter for {self.script}; "
                    "reinstall the vocal remover."
                ),
            )
        if not self.script.is_file():
            return RemoverStatus(
                available=False,
                reason=(
                    f"Neural karaoke CLI missing: {self.script} "
                    f"({ENV_REMOVER_DIR} must point at the neural_karaoke folder)."
                ),
            )
        base_url, model = self._llm_settings()
        return RemoverStatus(available=True, reason=None, llm=bool(base_url and model), asr=self._asr_available())

    def command(
        self,
        item: SongItem,
        work_dir: Path,
        *,
        lyrics_known: bool,
        lyrics_source: str = LYRICS_SOURCE_LLM_REFINE,
        audio_path: Path | None = None,
        web_lyrics: bool = False,
    ) -> list[str]:
        assert self.python is not None
        # Options are glued with "=" because argparse reads a separate value that starts with
        # "-" (some YouTube ids do) as another option and exits with code 2.
        cmd = [
            str(self.python),
            str(self.script),
            f"--video-id={item.video_id}",
            f"--artist={item.artist}",
            f"--title={item.title}",
            f"--duration={item.duration_sec}",
            f"--out={work_dir}",
            f"--models-dir={self.models_dir}",
            f"--audio-cache={self.audio_cache_dir}",
            "--progress-stdout",
        ]
        if audio_path is not None:
            cmd.append(f"--audio={audio_path}")
        if lyrics_known:
            cmd.append("--instrumental-only")
        else:
            cmd.append(f"--lyrics-source={lyrics_source}")
            if lyrics_source == LYRICS_SOURCE_LLM_REFINE:
                base_url, model = self._llm_settings()
                if base_url and model:
                    cmd.extend([f"--llm-base-url={base_url}", f"--llm-model={model}"])
            elif lyrics_source == LYRICS_SOURCE_QWEN:
                paths = asr_runtime_paths(self.data_dir, self.models_dir)
                if paths is not None:
                    binary, model_path, mmproj = paths
                    cmd.extend(
                        [
                            f"--asr-bin={binary}",
                            f"--asr-model={model_path}",
                            f"--asr-mmproj={mmproj}",
                        ]
                    )
            if web_lyrics:
                cmd.append("--web-lyrics")
        return cmd

    def _plan_stages(
        self,
        *,
        lyrics_known: bool,
        lyrics_source: str,
        web_lyrics: bool,
        has_fetch: bool,
    ) -> list[str]:
        """Stages this run is expected to go through, in order."""
        stages: list[str] = [STAGE_FETCH] if has_fetch else []
        stages.extend([STAGE_DECODE, STAGE_SEPARATE])
        if not lyrics_known:
            stages.append(STAGE_TRANSCRIBE)
            if web_lyrics:
                stages.append(STAGE_WEB)
            if lyrics_source == LYRICS_SOURCE_QWEN:
                stages.append(STAGE_QWEN)
            elif lyrics_source == LYRICS_SOURCE_LLM_REFINE:
                base_url, model = self._llm_settings()
                if base_url and model:
                    stages.append(STAGE_PREDICT)
        stages.append(STAGE_ENCODE)
        return stages

    def _stage_weights(
        self, run_type: str, stages: list[str], device_kind: str | None
    ) -> dict[str, float]:
        expected = self._timings.expected_seconds(run_type, device_kind)
        # A stage measured at ~0 s (e.g. a cached audio fetch) keeps a zero weight and takes
        # no share of the bar instead of reserving the default for it.
        return {stage: max(0.0, float(expected.get(stage, 0.0))) for stage in stages}

    def generate(
        self,
        item: SongItem,
        *,
        lyrics_known: bool,
        lyrics_source: str = LYRICS_SOURCE_LLM_REFINE,
        on_progress: Callable[[int, str], None] | None = None,
        audio_path: Path | None = None,
        web_lyrics: bool = False,
    ) -> BackingRemoval:
        if self.python is None or not self.python.is_file():
            raise BackingRemovalError("vocal remover environment is not available")
        # The shared worker (Setup -> Host processing) runs on this same instance as local prep;
        # two runs for one video would share a work_dir, so serialize per video.
        with self._video_lock(item.video_id):
            return self._generate(
                item,
                lyrics_known=lyrics_known,
                lyrics_source=lyrics_source,
                on_progress=on_progress,
                audio_path=audio_path,
                web_lyrics=web_lyrics,
            )

    def _generate(
        self,
        item: SongItem,
        *,
        lyrics_known: bool,
        lyrics_source: str = LYRICS_SOURCE_LLM_REFINE,
        on_progress: Callable[[int, str], None] | None = None,
        audio_path: Path | None = None,
        web_lyrics: bool = False,
    ) -> BackingRemoval:
        work_dir = self.backing_dir / item.video_id
        work_dir.mkdir(parents=True, exist_ok=True)
        started = time.monotonic()
        run_type = RUN_INSTRUMENTAL_ONLY if lyrics_known else RUN_FULL
        has_fetch = audio_path is None and self._audio_fetcher is not None
        plan_stages = self._plan_stages(
            lyrics_known=lyrics_known,
            lyrics_source=lyrics_source,
            web_lyrics=web_lyrics,
            has_fetch=has_fetch,
        )
        device_kind = self._timings.device_kind(run_type)
        calibrated = self._timings.has_measurements(run_type)
        # Without measurements the device tier is unknown: the CLI announces it on its first
        # progress line, and so do the weights. Until then StageProgress is label-only.
        weights = self._stage_weights(run_type, plan_stages, device_kind) if calibrated else {}
        weighted = calibrated
        progress = StageProgress(weights, on_progress)
        progress.start()
        measured: dict[str, float] = {}
        try:
            if has_fetch:
                progress.begin(STAGE_FETCH)
                fetch_started = time.monotonic()
                try:
                    audio_path = Path(self._audio_fetcher(item.video_id))
                except Exception as exc:
                    raise BackingRemovalError(
                        f"could not fetch audio for {item.video_id}: {exc}"
                    ) from exc
                measured[STAGE_FETCH] = time.monotonic() - fetch_started
                progress.update(STAGE_FETCH, 1.0)
            if audio_path is not None and not audio_path.is_file():
                raise BackingRemovalError(f"audio file is missing: {audio_path}")
            stderr_path = work_dir / "remover.stderr.log"
            cmd = self.command(
                item,
                work_dir,
                lyrics_known=lyrics_known,
                lyrics_source=lyrics_source,
                audio_path=audio_path,
                web_lyrics=web_lyrics,
            )
            with open(stderr_path, "w", encoding="utf-8") as stderr_file:
                popen_options: dict[str, Any] = {}
                if os.name == "posix":
                    popen_options["start_new_session"] = True
                process = self._popen(
                    cmd,
                    cwd=str(self._root),
                    stdout=subprocess.PIPE,
                    stderr=stderr_file,
                    stdin=subprocess.DEVNULL,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    env=self._environment(),
                    **popen_options,
                )
                with self._active_guard:
                    self._active[item.video_id] = process
                timed_out = threading.Event()
                stalled = threading.Event()

                def stop_process(flag: threading.Event) -> None:
                    flag.set()
                    _kill_process(process)

                timer = threading.Timer(self.timeout_sec, stop_process, args=(timed_out,))
                timer.daemon = True
                timer.start()
                progress.begin(STAGE_DECODE)
                stage_started = time.monotonic()
                current_stage = STAGE_DECODE
                stage_times: dict[str, float] = {}
                last_activity = time.monotonic()
                stop_watchdog = threading.Event()
                poll = min(0.5, max(0.005, self.idle_timeout_sec / 4.0))

                def watch_idle() -> None:
                    while not stop_watchdog.wait(poll):
                        if time.monotonic() - last_activity > self.idle_timeout_sec:
                            stalled.set()
                            _kill_process(process)
                            return

                watchdog = threading.Thread(target=watch_idle, daemon=True)
                watchdog.start()
                try:
                    stream = process.stdout
                    if stream is not None:
                        for line in stream:
                            now = time.monotonic()
                            last_activity = now
                            if not line.startswith(PROGRESS_PREFIX):
                                continue
                            fraction, stage, device = parse_progress(
                                line[len(PROGRESS_PREFIX):].strip()
                            )
                            if device and device != device_kind:
                                device_kind = device
                            if fraction is None:
                                continue
                            if not weighted:
                                progress.configure(
                                    self._stage_weights(run_type, plan_stages, device_kind)
                                )
                                weighted = True
                            reported = stage or current_stage
                            if reported != current_stage:
                                stage_times[current_stage] = max(0.0, now - stage_started)
                                current_stage = reported
                                stage_started = now
                            progress.update(reported, fraction)
                    returncode = process.wait()
                    stage_times[current_stage] = max(0.0, time.monotonic() - stage_started)
                finally:
                    timer.cancel()
                    stop_watchdog.set()
                    with self._active_guard:
                        if self._active.get(item.video_id) is process:
                            del self._active[item.video_id]
            measured.update(stage_times)
            if stalled.is_set():
                raise BackingRemovalError(
                    _reason_with_tail(
                        f"vocal remover made no progress for {self.idle_timeout_sec:.0f}s and was stopped",
                        stderr_path,
                    )
                )
            if timed_out.is_set():
                raise BackingRemovalError(
                    _reason_with_tail(
                        f"vocal remover did not finish within {self.timeout_sec:.0f}s and was stopped",
                        stderr_path,
                    )
                )
            if returncode != 0:
                raise BackingRemovalError(
                    f"vocal remover exited with code {returncode}: {_tail(stderr_path)}"
                )

            report_path = work_dir / "report.json"
            try:
                report = json.loads(report_path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise BackingRemovalError(f"vocal remover wrote no readable report: {exc}") from exc

            instrumental_wav = work_dir / "instrumental.wav"
            if not instrumental_wav.is_file():
                reported = Path(str(report.get("separation", {}).get("instrumental_path") or ""))
                if reported.is_file():
                    instrumental_wav = reported
                else:
                    raise BackingRemovalError("vocal remover produced no instrumental stem")

            target = self.backing_dir / backing_audio_name(item.video_id)
            tmp = target.with_name(target.name + ".tmp")
            progress.begin(STAGE_ENCODE)
            encode_started = time.monotonic()
            try:
                self._encode(instrumental_wav, tmp)
                os.replace(tmp, target)
            finally:
                tmp.unlink(missing_ok=True)
            measured[STAGE_ENCODE] = time.monotonic() - encode_started
            progress.update(STAGE_ENCODE, 1.0)
            self._timings.record(
                run_type,
                device_kind or "cpu",
                {stage: measured[stage] for stage in plan_stages if stage in measured},
            )

            for name in _WAV_STEMS:
                (work_dir / name).unlink(missing_ok=True)

            lyrics: LyricsDoc | None = None
            raw_lyrics = report.get("lyrics")
            if isinstance(raw_lyrics, dict):
                try:
                    lyrics = LyricsDoc.model_validate(raw_lyrics)
                except Exception:
                    logger.warning(
                        "vocal remover returned an invalid lyrics doc for %s", item.video_id
                    )
                    lyrics = None
            return BackingRemoval(
                instrumental_audio=backing_audio_url(item.video_id),
                lyrics=lyrics,
                seconds=round(time.monotonic() - started, 2),
                model=report.get("separation", {}).get("model"),
                device=report.get("device", {}).get("device"),
            )
        finally:
            progress.close()


class BackingRemoverChoice:
    """Dispatches between the local remover and a remote remover server per Setup.

    Exposes the surface PrepManager and the setup API use: `status()`, `generate()`,
    `llm_signature()`, `refresh()` and `cache_signature()` (part of the prep cache key;
    empty for local so existing local cache entries stay valid).
    """

    def __init__(
        self,
        *,
        local: NeuralBackingRemover | None,
        remote: Any | None,
        location: Callable[[], str],
    ) -> None:
        self._local = local
        self._remote = remote
        self._location = location

    def active(self) -> Any | None:
        if self._location() == REMOVER_LOCATION_REMOTE:
            return self._remote
        return self._local

    def status(self) -> RemoverStatus:
        target = self.active()
        if target is None:
            return RemoverStatus(available=False, reason="Vocal remover is not installed yet.")
        return target.status()

    def generate(
        self,
        item: SongItem,
        *,
        lyrics_known: bool,
        lyrics_source: str = LYRICS_SOURCE_LLM_REFINE,
        on_progress: Callable[[int, str], None] | None = None,
        web_lyrics: bool = False,
    ) -> BackingRemoval:
        target = self.active()
        if target is None:
            raise BackingRemovalError("vocal remover environment is not available")
        return target.generate(
            item,
            lyrics_known=lyrics_known,
            lyrics_source=lyrics_source,
            on_progress=on_progress,
            web_lyrics=web_lyrics,
        )

    def llm_signature(self) -> str:
        target = self.active()
        resolver = getattr(target, "llm_signature", None)
        return str(resolver() or "") if callable(resolver) else ""

    def asr_signature(self) -> str:
        target = self.active()
        resolver = getattr(target, "asr_signature", None)
        return str(resolver() or "") if callable(resolver) else ""

    def cache_signature(self) -> str:
        if self._location() != REMOVER_LOCATION_REMOTE:
            return ""
        resolver = getattr(self._remote, "cache_signature", None)
        return str(resolver() or "") if callable(resolver) else "remote"

    def refresh(self) -> None:
        local_refresh = getattr(self._local, "refresh", None)
        if callable(local_refresh):
            local_refresh()
