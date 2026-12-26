"""Neural vocal-remover backend for the vocal-remover backing mode.

The neural karaoke PoC runs in its own uv project (`poc/neural_karaoke`): its
audio-separator/torch environment cannot be installed in the app's environment
(audio-separator needs numpy>=2, the app pins numpy<2 via audio-offset-finder).
This module runs `poc/neural_karaoke/run.py` as a subprocess for a queued song:

- `--instrumental-only` when synced lyrics are already known (separation only);
- otherwise the full pipeline (separation + Whisper transcript + LLM prediction);
- `--progress-stdout` streams `@@progress {"fraction": ..., "stage": ...}` lines
  that become the 0-100% song progress shown while preparing;
- the instrumental WAV is encoded to `<data_dir>/backing/<video_id>.mp3` and
  served at `/media/backing/<video_id>.mp3`; the WAV stems are deleted afterwards.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping

from .models import LyricsDoc, SongItem

logger = logging.getLogger(__name__)

BACKING_MEDIA_PREFIX = "/media/backing/"
MEDIA_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{11}\.mp3$")
PROGRESS_PREFIX = "@@progress "
ENV_REMOVER_PYTHON = "SINGSONG_NEURAL_KARAOKE_PYTHON"
ENV_REMOVER_DIR = "SINGSONG_NEURAL_KARAOKE_DIR"
_WAV_STEMS = ("source.wav", "vocals.wav", "instrumental.wav")


class BackingRemovalError(RuntimeError):
    pass


@dataclass(frozen=True)
class RemoverStatus:
    available: bool
    reason: str | None = None
    llm: bool = False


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


def default_poc_paths(root: Path | None = None) -> tuple[Path | None, Path]:
    """PoC interpreter and CLI: env overrides, else `<root>/poc/neural_karaoke`."""
    root = Path(root) if root is not None else repo_root()
    poc_dir = root / "poc" / "neural_karaoke"
    override_dir = os.environ.get(ENV_REMOVER_DIR, "").strip()
    if override_dir:
        poc_dir = Path(override_dir).expanduser()
    script = poc_dir / "run.py"
    override = os.environ.get(ENV_REMOVER_PYTHON, "").strip()
    if override:
        python: Path | None = Path(override).expanduser()
    else:
        venv = poc_dir / ".venv"
        candidates = [venv / "Scripts" / "python.exe", venv / "bin" / "python"]
        python = next((path for path in candidates if path.is_file()), None)
    return (python if python is not None and python.is_file() else None), script


def parse_progress_percent(payload: str) -> int | None:
    """`{"fraction": 0.42, "stage": "separate"}` -> 42 (None when malformed)."""
    try:
        data = json.loads(payload)
        fraction = float(data["fraction"])
    except (ValueError, KeyError, TypeError):
        return None
    return max(0, min(100, int(round(fraction * 100))))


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


class NeuralBackingRemover:
    """Runs the neural karaoke PoC CLI for a queued song."""

    def __init__(
        self,
        *,
        python: Path | None,
        script: Path,
        data_dir: Path,
        models_dir: Path,
        audio_cache_dir: Path,
        timeout_sec: float = 300.0,
        env: Mapping[str, str] | None = None,
        popen: Callable[..., Any] = subprocess.Popen,
        encode: Callable[[Path, Path], None] | None = None,
        root: Path | None = None,
    ) -> None:
        self.python = Path(python) if python is not None else None
        self.script = Path(script)
        self.data_dir = Path(data_dir)
        self.models_dir = Path(models_dir)
        self.audio_cache_dir = Path(audio_cache_dir)
        self.timeout_sec = timeout_sec
        self._env = dict(env) if env is not None else None
        self._popen = popen
        self._encode = encode or _encode_mp3
        self._root = Path(root) if root is not None else repo_root()

    @classmethod
    def autodetect(cls, settings: Any) -> "NeuralBackingRemover":
        python, script = default_poc_paths()
        return cls(
            python=python,
            script=script,
            data_dir=settings.data_dir,
            models_dir=settings.models_dir,
            audio_cache_dir=settings.audio_cache_dir,
            timeout_sec=getattr(settings, "remover_timeout_sec", 300.0),
        )

    @property
    def backing_dir(self) -> Path:
        return self.data_dir / "backing"

    def _environment(self) -> dict[str, str]:
        env = dict(os.environ if self._env is None else self._env)
        env.setdefault("PYTHONIOENCODING", "utf-8")
        return env

    def status(self) -> RemoverStatus:
        if self.python is None or not self.python.is_file():
            return RemoverStatus(
                available=False,
                reason=(
                    "Neural karaoke environment not found: run "
                    "`uv sync --project poc/neural_karaoke` in a repo checkout and set "
                    f"{ENV_REMOVER_DIR} to that poc/neural_karaoke folder (or set "
                    f"{ENV_REMOVER_PYTHON} to its venv python)."
                ),
            )
        if not self.script.is_file():
            return RemoverStatus(
                available=False,
                reason=(
                    f"Neural karaoke CLI missing: {self.script} "
                    f"({ENV_REMOVER_DIR} must point at the poc/neural_karaoke folder)."
                ),
            )
        env = self._environment()
        llm = bool(env.get("SINGSONG_LLM_BASE_URL") and env.get("SINGSONG_LLM_MODEL"))
        return RemoverStatus(available=True, reason=None, llm=llm)

    def command(self, item: SongItem, work_dir: Path, *, lyrics_known: bool) -> list[str]:
        assert self.python is not None
        cmd = [
            str(self.python),
            str(self.script),
            "--video-id",
            item.video_id,
            "--artist",
            item.artist,
            "--title",
            item.title,
            "--duration",
            str(item.duration_sec),
            "--out",
            str(work_dir),
            "--models-dir",
            str(self.models_dir),
            "--audio-cache",
            str(self.audio_cache_dir),
            "--progress-stdout",
        ]
        if lyrics_known:
            cmd.append("--instrumental-only")
        return cmd

    def generate(
        self,
        item: SongItem,
        *,
        lyrics_known: bool,
        on_progress: Callable[[int], None] | None = None,
    ) -> BackingRemoval:
        if self.python is None or not self.python.is_file():
            raise BackingRemovalError("vocal remover environment is not available")
        work_dir = self.backing_dir / item.video_id
        work_dir.mkdir(parents=True, exist_ok=True)
        started = time.monotonic()
        stderr_path = work_dir / "remover.stderr.log"
        cmd = self.command(item, work_dir, lyrics_known=lyrics_known)
        with open(stderr_path, "w", encoding="utf-8") as stderr_file:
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
            )
            timer = threading.Timer(self.timeout_sec, _kill_process, args=(process,))
            timer.start()
            try:
                stream = process.stdout
                if stream is not None:
                    for line in stream:
                        if line.startswith(PROGRESS_PREFIX):
                            percent = parse_progress_percent(line[len(PROGRESS_PREFIX):].strip())
                            if percent is not None and on_progress is not None:
                                on_progress(percent)
                returncode = process.wait()
            finally:
                timer.cancel()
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
        try:
            self._encode(instrumental_wav, tmp)
            os.replace(tmp, target)
        finally:
            tmp.unlink(missing_ok=True)

        for name in _WAV_STEMS:
            (work_dir / name).unlink(missing_ok=True)

        lyrics: LyricsDoc | None = None
        raw_lyrics = report.get("lyrics")
        if isinstance(raw_lyrics, dict):
            try:
                lyrics = LyricsDoc.model_validate(raw_lyrics)
            except Exception:
                logger.warning("vocal remover returned an invalid lyrics doc for %s", item.video_id)
                lyrics = None
        return BackingRemoval(
            instrumental_audio=backing_audio_url(item.video_id),
            lyrics=lyrics,
            seconds=round(time.monotonic() - started, 2),
            model=report.get("separation", {}).get("model"),
            device=report.get("device", {}).get("device"),
        )
