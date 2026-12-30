"""Install the neural karaoke runtime from inside the app.

The packaged sidecar cannot carry torch/audio-separator (numpy conflict, several GB), so the
app stages the bundled `neural_karaoke` project (plus the `singsong` modules its CLI imports)
under `<data_dir>/neural_karaoke`, fetches the `uv` package manager when the machine has none
and runs `uv sync --frozen` there. `backing_remover.default_remover_paths` then picks the
installed environment up without any repository checkout or environment variable.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Literal

import httpx

from .backing_remover import (
    ASR_MODEL_FILENAME,
    ASR_MMPROJ_FILENAME,
    REMOVER_PROJECT_DIRNAME,
    REMOVER_SOURCE_MODULES,
    asr_model_dir,
    llama_runtime_dir,
    llama_server_name,
    remover_venv_python,
    runtime_remover_dir,
)
from .resources import resource_path

logger = logging.getLogger(__name__)

UV_VERSION = "0.14.0"
UV_RELEASES_URL = f"https://github.com/astral-sh/uv/releases/download/{UV_VERSION}"
INSTALL_TIMEOUT_SEC = 2400.0
PROJECT_FILES = ("run.py", "pyproject.toml", "uv.lock")
LLAMA_RELEASE = "b13598"
LLAMA_RELEASES_URL = f"https://github.com/ggml-org/llama.cpp/releases/download/{LLAMA_RELEASE}"
QWEN_ASR_REVISION = "3b2c29585c2180452ccb14d3b6b58127f352400d"
QWEN_ASR_URL_BASE = (
    f"https://huggingface.co/ggml-org/Qwen3-ASR-1.7B-GGUF/resolve/{QWEN_ASR_REVISION}"
)
# (filename, size in bytes, sha256) of the GGUF model + projector Qwen3-ASR runs with.
QWEN_ASR_FILES: tuple[tuple[str, int, str], ...] = (
    (ASR_MODEL_FILENAME, 2165035232, "cd5f5ce9d7c9c03ff47d54d7f2726e63a39e61e3001640c5d08b6e4d3aed1e6d"),
    (ASR_MMPROJ_FILENAME, 355709376, "24eaf9a96fa94fe36ed0c1de68d44cccdb3f2229ee614e5b1b5bab951bc37883"),
)
QWEN_ASR_DOWNLOAD_LABEL = "Downloading speech model (2.5 GB)…"
# faster-whisper's large-v3-turbo (mobiuslabsgmbh/faster-whisper-large-v3-turbo): the word
# clock for generated lyrics. Pre-downloaded with the speech runtime so the first song does
# not stall on a ~1.6 GB download mid-transcription.
WHISPER_MODEL_NAME = "large-v3-turbo"
WHISPER_MODEL_REPO = "mobiuslabsgmbh/faster-whisper-large-v3-turbo"
WHISPER_MODEL_BYTES = 1617884929
WHISPER_DOWNLOAD_LABEL = "Downloading transcript model (1.6 GB)…"
WHISPER_DOWNLOAD_TIMEOUT_SEC = 900.0
# Separation model files the pipeline loads (names mirror `neural_karaoke.ROFORMER_MODEL` and
# `MDX_MODEL`): Mel-Band RoFormer on CUDA, MDX-Net ONNX on CPU. Pre-downloaded with the speech
# runtime so the first song does not stall on the fetch inside audio-separator.
SEPARATION_MODEL_FILES: tuple[tuple[str, ...], ...] = (
    ("vocals_mel_band_roformer.ckpt", "vocals_mel_band_roformer.yaml"),
    ("UVR-MDX-NET-Voc_FT.onnx",),
)
SEPARATION_DOWNLOAD_LABEL = "Downloading separation model…"
SEPARATION_DOWNLOAD_TIMEOUT_SEC = 900.0
DOWNLOAD_PROGRESS_PREFIX = "@@download "  # mirrors singsong.neural_karaoke.DOWNLOAD_PROGRESS_PREFIX
# Expected wall seconds per install phase at measured speeds (~10 MB/s from the model hosts, a
# cold uv sync on this platform). The bar maps completed phase weight plus the current phase's
# fraction (bytes for downloads, elapsed time for uv sync) onto 0-99, so it moves through the
# long downloads instead of parking at a fixed percent.
PHASE_ENV_SECONDS = 420.0
SPEECH_PHASE_SECONDS: dict[str, float] = {
    "llama": 4.0,
    "speech": 252.0,  # 2.5 GB Qwen3-ASR GGUF pair
    "transcript": 162.0,  # 1.6 GB faster-whisper large-v3-turbo
    "separation": 91.0,  # 0.9 GB Mel-Band RoFormer (the CPU-tier MDX model is 67 MB)
}

DownloadFn = Callable[[str, Path, Callable[[int, int | None], None]], None]


class RemoverInstallError(RuntimeError):
    pass


def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def default_source_root() -> Path:
    """Directory that holds `neural_karaoke/` and `singsong/` for staging (bundle or checkout)."""
    bundled = resource_path("remover_src")
    if (bundled / REMOVER_PROJECT_DIRNAME / "run.py").is_file():
        return bundled
    return repo_root()


def uv_asset(platform_name: str | None = None) -> tuple[str, str]:
    """(release asset, executable member inside the archive) for this platform."""
    name = platform_name or sys.platform
    if name == "win32":
        return "uv-x86_64-pc-windows-msvc.zip", "uv.exe"
    if name.startswith("linux"):
        return "uv-x86_64-unknown-linux-gnu.tar.gz", "uv"
    raise RemoverInstallError(
        f"the vocal remover cannot be installed automatically on this platform ({name})"
    )


def llama_asset(platform_name: str | None = None) -> tuple[str, str, str]:
    """(release asset, llama-server member name, sha256) for this platform.

    The Vulkan build runs on NVIDIA/AMD/Intel GPUs and falls back to CPU inference, so one
    ~30 MB archive serves every desktop instead of a per-driver CUDA runtime matrix.
    """
    name = platform_name or sys.platform
    if name == "win32":
        return (
            "llama-b13598-bin-win-vulkan-x64.zip",
            "llama-server.exe",
            "affdf5a87f6bf6cc6ace883b0c848b80b85fc5303aa399fe3834906fee840fa6",
        )
    if name.startswith("linux"):
        return (
            "llama-b13598-bin-ubuntu-vulkan-x64.tar.gz",
            "llama-server",
            "5ef7bdaf358989e046cb9260bb35b4b2f0afcecf0e85b1a8b3cab0d3feb54843",
        )
    raise RemoverInstallError(
        f"the speech model runtime cannot be installed automatically on this platform ({name})"
    )


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _download_file(url: str, destination: Path, on_progress: Callable[[int, int | None], None]) -> None:
    with httpx.stream(
        "GET", url, follow_redirects=True, timeout=httpx.Timeout(60.0, read=120.0)
    ) as response:
        response.raise_for_status()
        total_header = response.headers.get("content-length")
        total = int(total_header) if total_header and total_header.isdigit() else None
        done = 0
        with open(destination, "wb") as handle:
            for chunk in response.iter_bytes(chunk_size=256 * 1024):
                handle.write(chunk)
                done += len(chunk)
                on_progress(done, total)


def _fetch_expected_sha256(url: str, download: DownloadFn) -> str | None:
    with tempfile.TemporaryDirectory(prefix="singsong-sha-") as tmp_name:
        target = Path(tmp_name) / "checksum"
        download(url, target, lambda _done, _total: None)
        token = target.read_text(encoding="utf-8", errors="replace").split()
    if token and len(token[0]) == 64 and all(c in "0123456789abcdefABCDEF" for c in token[0]):
        return token[0].lower()
    return None


def _stage_from_line(line: str) -> str:
    low = line.lower()
    if "python" in low:
        return "Fetching Python 3.12…"
    if "resolv" in low or "lock" in low:
        return "Resolving packages…"
    if "prepar" in low or "download" in low:
        return "Downloading packages…"
    if "install" in low:
        return "Installing packages…"
    if "audit" in low or "bytecode" in low or "virtual environment" in low:
        return "Finishing…"
    return "Installing packages…"


@dataclass
class InstallProgress:
    state: Literal["idle", "installing", "done", "error"] = "idle"
    percent: int = 0
    stage: str = ""
    error: str | None = None

    def snapshot(self) -> dict[str, Any]:
        return asdict(self)


class RemoverInstaller:
    """Stages the bundled neural karaoke project in the data dir and syncs its environment."""

    def __init__(
        self,
        data_dir: Path,
        *,
        source_root: Path | None = None,
        find_uv: Callable[[str], str | None] = shutil.which,
        download: DownloadFn | None = None,
        popen: Callable[..., Any] = subprocess.Popen,
        platform_name: str | None = None,
        install_timeout_sec: float = INSTALL_TIMEOUT_SEC,
        speech_runtime: bool = False,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.source_root = Path(source_root) if source_root is not None else None
        self._find_uv = find_uv
        self._download = download or _download_file
        self._popen = popen
        self._platform = platform_name or sys.platform
        self._timeout = install_timeout_sec
        self._speech_runtime = speech_runtime
        self._lock = threading.Lock()
        self._progress = InstallProgress()
        self._thread: threading.Thread | None = None
        self._meter_total = 0.0
        self._meter_done = 0.0
        self._phase_weight = 0.0
        self._phase_fraction = 0.0

    @property
    def project_dir(self) -> Path:
        return runtime_remover_dir(self.data_dir)

    def uv_binary(self) -> Path:
        name = "uv.exe" if self._platform == "win32" else "uv"
        return self.data_dir / "tools" / "uv" / name

    def _source_root(self) -> Path:
        if self.source_root is not None:
            return self.source_root
        return default_source_root()

    def _project_source(self) -> Path:
        return self._source_root() / REMOVER_PROJECT_DIRNAME

    def _modules_source(self) -> Path:
        return self._source_root() / "singsong"

    def status(self) -> dict[str, Any]:
        with self._lock:
            return self._progress.snapshot()

    def installable(self) -> bool:
        try:
            uv_asset(self._platform)
        except RemoverInstallError:
            return False
        project = self._project_source()
        if not all((project / name).is_file() for name in PROJECT_FILES):
            return False
        modules = self._modules_source()
        return all((modules / name).is_file() for name in REMOVER_SOURCE_MODULES)

    def sync_sources(self) -> bool:
        """Refresh the staged project and modules of an existing install from the bundle.

        An older staged copy can be missing a module the CLI imports after an app update;
        the virtual environment is left untouched. Returns True when files changed.
        """
        if not self.project_dir.is_dir():
            return False
        project = self._project_source()
        modules = self._modules_source()
        package_dir = self.project_dir / "singsong"
        pairs: list[tuple[Path, Path]] = []
        for name in PROJECT_FILES:
            if (project / name).is_file():
                pairs.append((project / name, self.project_dir / name))
        if all((modules / name).is_file() for name in REMOVER_SOURCE_MODULES):
            package_dir.mkdir(parents=True, exist_ok=True)
            for name in REMOVER_SOURCE_MODULES:
                pairs.append((modules / name, package_dir / name))
        changed = False
        for source, target in pairs:
            try:
                if target.is_file() and target.read_bytes() == source.read_bytes():
                    continue
            except OSError:
                pass
            shutil.copy2(source, target)
            changed = True
        if changed:
            for cache in package_dir.rglob("__pycache__"):
                shutil.rmtree(cache, ignore_errors=True)
        return changed

    def start(self, on_done: Callable[[], None] | None = None, *, speech_only: bool = False) -> bool:
        """Begin installing in the background; False when an install is already running.

        `speech_only` fetches just the llama.cpp runtime and Qwen3-ASR weights, for installs
        that already have the vocal remover environment.
        """
        with self._lock:
            if self._progress.state == "installing":
                return False
            self._progress = InstallProgress(state="installing", percent=0, stage="Starting…")
        thread = threading.Thread(
            target=self._run,
            args=(on_done, speech_only),
            name="remover-install",
            daemon=True,
        )
        self._thread = thread
        thread.start()
        return True

    def wait(self, timeout: float | None = None) -> None:
        thread = self._thread
        if thread is not None:
            thread.join(timeout)

    def _update(self, percent: int | None = None, stage: str | None = None) -> None:
        with self._lock:
            if percent is not None:
                self._progress.percent = max(0, min(100, int(percent)))
            if stage is not None:
                self._progress.stage = stage

    def _start_meter(self, weights: dict[str, float]) -> None:
        with self._lock:
            self._meter_total = max(1e-6, sum(weights.values()))
            self._meter_done = 0.0
            self._phase_weight = 0.0
            self._phase_fraction = 0.0

    def _begin_phase(self, weight: float, stage: str | None = None) -> None:
        with self._lock:
            self._phase_weight = max(0.0, float(weight))
            self._phase_fraction = 0.0
        self._progress_sync(stage)

    def _phase_progress(self, fraction: float, stage: str | None = None) -> None:
        with self._lock:
            self._phase_fraction = max(self._phase_fraction, max(0.0, min(1.0, float(fraction))))
        self._progress_sync(stage)

    def _finish_phase(self, stage: str | None = None) -> None:
        with self._lock:
            self._meter_done += self._phase_weight
            self._phase_weight = 0.0
            self._phase_fraction = 0.0
        self._progress_sync(stage)

    def _credit_phases(self, weights: dict[str, float]) -> None:
        with self._lock:
            self._meter_done += sum(weights.values())

    def _progress_sync(self, stage: str | None = None) -> None:
        with self._lock:
            total = self._meter_total
            completed = self._meter_done + self._phase_weight * self._phase_fraction
            if total > 0:
                percent = min(98, int(99 * completed / total))
                self._progress.percent = max(self._progress.percent, percent)
            if stage is not None:
                self._progress.stage = stage

    def _run(self, on_done: Callable[[], None] | None, speech_only: bool = False) -> None:
        try:
            self.install(speech_only=speech_only)
        except Exception as exc:  # surfaced in /api/setup
            logger.warning("vocal remover installation failed: %s", exc)
            with self._lock:
                self._progress = InstallProgress(
                    state="error",
                    percent=self._progress.percent,
                    stage="",
                    error=str(exc)[:400],
                )
            return
        with self._lock:
            self._progress = InstallProgress(state="done", percent=100, stage="Installed")
        if on_done is not None:
            try:
                on_done()
            except Exception:
                logger.exception("vocal remover install callback failed")

    def install(self, *, speech_only: bool = False) -> None:
        """Run a full install synchronously; raises RemoverInstallError.

        `speech_only` skips the Python environment and only ensures the speech runtime.
        """
        weights: dict[str, float] = {}
        if not speech_only:
            weights["env"] = PHASE_ENV_SECONDS
        if self._speech_runtime:
            weights.update(SPEECH_PHASE_SECONDS)
        self._start_meter(weights)
        if not speech_only:
            self._begin_phase(weights["env"], "Preparing files…")
            self._stage_files()
            self._phase_progress(0.01, "Locating uv…")
            uv = self._ensure_uv()
            self._phase_progress(0.04, "Installing packages…")
            self._uv_sync(uv)
            if remover_venv_python(self.project_dir) is None:
                raise RemoverInstallError("uv sync finished but the virtual environment is missing")
            self._finish_phase()
        if self._speech_runtime:
            self._ensure_speech_runtime()
        self._update(99, "Finishing…")

    def _stage_files(self) -> None:
        project = self._project_source()
        modules = self._modules_source()
        for name in PROJECT_FILES:
            if not (project / name).is_file():
                raise RemoverInstallError(f"bundled vocal remover file is missing: {name}")
        for name in REMOVER_SOURCE_MODULES:
            if not (modules / name).is_file():
                raise RemoverInstallError(f"bundled vocal remover module is missing: {name}")
        self.project_dir.mkdir(parents=True, exist_ok=True)
        for name in PROJECT_FILES:
            shutil.copy2(project / name, self.project_dir / name)
        package_dir = self.project_dir / "singsong"
        package_dir.mkdir(parents=True, exist_ok=True)
        for name in REMOVER_SOURCE_MODULES:
            shutil.copy2(modules / name, package_dir / name)

    def _ensure_uv(self) -> Path:
        found = self._find_uv("uv")
        if found and Path(found).is_file():
            return Path(found)
        existing = self.uv_binary()
        if existing.is_file():
            return existing
        asset, member = uv_asset(self._platform)
        url = f"{UV_RELEASES_URL}/{asset}"
        self._progress_sync("Downloading uv…")
        with tempfile.TemporaryDirectory(prefix="singsong-uv-") as tmp_name:
            tmp = Path(tmp_name)
            archive = tmp / asset

            def report(done: int, total: int | None) -> None:
                if total:
                    self._phase_progress(0.01 + 0.03 * min(1.0, done / total), "Downloading uv…")

            try:
                self._download(url, archive, report)
                expected = _fetch_expected_sha256(url + ".sha256", self._download)
            except Exception as exc:
                raise RemoverInstallError(f"could not download uv: {exc}") from exc
            if expected is not None and _sha256_file(archive) != expected:
                raise RemoverInstallError("the downloaded uv archive failed its checksum")
            try:
                binary = tmp / member
                if asset.endswith(".zip"):
                    with zipfile.ZipFile(archive) as archive_file:
                        name = next(
                            entry
                            for entry in archive_file.namelist()
                            if Path(entry).name == member
                        )
                        binary.write_bytes(archive_file.read(name))
                else:
                    with tarfile.open(archive) as tar_file:
                        entry = next(
                            info
                            for info in tar_file.getmembers()
                            if info.isfile() and Path(info.name).name == member
                        )
                        extracted = tar_file.extractfile(entry)
                        if extracted is None:
                            raise RemoverInstallError("uv archive has no executable")
                        binary.write_bytes(extracted.read())
            except RemoverInstallError:
                raise
            except Exception as exc:
                raise RemoverInstallError(f"could not unpack uv: {exc}") from exc
            self.uv_binary().parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(binary, self.uv_binary())
        if self._platform != "win32":
            self.uv_binary().chmod(self.uv_binary().stat().st_mode | 0o111)
        return self.uv_binary()

    def _uv_sync(self, uv: Path) -> None:
        cmd = [
            str(uv),
            "sync",
            "--project",
            str(self.project_dir),
            "--frozen",
            "--no-progress",
        ]
        env = dict(os.environ)
        env.setdefault("PYTHONIOENCODING", "utf-8")
        started = time.monotonic()
        try:
            process = self._popen(
                cmd,
                cwd=str(self.project_dir),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
            )
        except OSError as exc:
            raise RemoverInstallError(f"could not run uv: {exc}") from exc
        lines: list[str] = []
        # uv goes silent while it downloads packages: the ticker moves the bar on elapsed time
        # (uv's own phase lines only arrive at milestones), capped below the phase end.
        expected = max(60.0, self._phase_weight or PHASE_ENV_SECONDS)
        stop_ticker = threading.Event()

        def fraction(elapsed: float) -> float:
            return 0.04 + 0.90 * min(0.92, elapsed / expected)

        def tick() -> None:
            while not stop_ticker.wait(1.0):
                self._phase_progress(fraction(time.monotonic() - started))

        ticker = threading.Thread(target=tick, name="remover-uv-progress", daemon=True)
        ticker.start()
        try:
            stream = process.stdout
            if stream is not None:
                for raw in stream:
                    text = raw.strip()
                    if not text:
                        continue
                    lines.append(text)
                    elapsed = time.monotonic() - started
                    if elapsed > self._timeout:
                        try:
                            process.kill()
                        except OSError:
                            pass
                        raise RemoverInstallError("uv sync timed out")
                    self._phase_progress(fraction(elapsed), _stage_from_line(text))
        finally:
            stop_ticker.set()
        try:
            returncode = process.wait()
        except Exception as exc:
            raise RemoverInstallError(f"uv sync did not finish: {exc}") from exc
        tail = " | ".join(lines[-4:])[:300]
        if returncode != 0:
            raise RemoverInstallError(f"uv sync failed ({returncode}): {tail}")
        self._phase_progress(0.98, "Verifying…")

    def _percent(self) -> int:
        with self._lock:
            return self._progress.percent

    def llama_server_binary(self) -> Path:
        return llama_runtime_dir(self.data_dir) / llama_server_name(self._platform)

    def speech_runtime_ready(self) -> bool:
        """Speech runtime installed: llama-server, Qwen3-ASR weights and the Whisper model."""
        if not self.llama_server_binary().is_file():
            return False
        model_dir = asr_model_dir(self.data_dir / "models")
        for name, size, _sha in QWEN_ASR_FILES:
            target = model_dir / name
            if not target.is_file() or target.stat().st_size != size:
                return False
        return self.whisper_model_ready()

    def whisper_model_ready(self) -> bool:
        """faster-whisper's large-v3-turbo cache exists under `<data_dir>/models`."""
        cache = self.data_dir / "models" / f"models--{WHISPER_MODEL_REPO.replace('/', '--')}"
        try:
            snapshots = list((cache / "snapshots").glob("*/model.bin"))
        except OSError:
            return False
        for snapshot in snapshots:
            try:
                if snapshot.stat().st_size >= WHISPER_MODEL_BYTES:
                    return True
            except OSError:
                continue
        return False

    def separation_model_ready(self) -> bool:
        """A separation model exists under `<data_dir>/models` (RoFormer pair or MDX ONNX)."""
        models = self.data_dir / "models"
        for files in SEPARATION_MODEL_FILES:
            try:
                if all(
                    (models / name).is_file() and (models / name).stat().st_size > 0
                    for name in files
                ):
                    return True
            except OSError:
                continue
        return False

    def _handle_download_progress(self, text: str, total_bytes: int | None = None) -> None:
        payload = text[len(DOWNLOAD_PROGRESS_PREFIX) :].strip()
        try:
            data = json.loads(payload)
            done = int(data.get("done") or 0)
            total = int(data.get("total") or 0)
        except (ValueError, TypeError, AttributeError):
            return
        # A fixed expected size beats the child's running total: Hugging Face's aggregated bar
        # starts with the small config files and grows when model.bin joins, which would peg a
        # done/total fraction at 100% early and then drop.
        denominator = total_bytes if total_bytes else total
        if denominator > 0 and done >= 0:
            self._phase_progress(done / denominator)

    def _ensure_speech_runtime(self) -> None:
        if self.speech_runtime_ready():
            self._credit_phases(SPEECH_PHASE_SECONDS)
            return
        self._begin_phase(SPEECH_PHASE_SECONDS["llama"], "Downloading llama.cpp runtime…")
        self._ensure_llama_runtime()
        self._finish_phase()
        self._begin_phase(SPEECH_PHASE_SECONDS["speech"], QWEN_ASR_DOWNLOAD_LABEL)
        self._ensure_qwen_asr_models()
        self._finish_phase()
        self._begin_phase(SPEECH_PHASE_SECONDS["transcript"], WHISPER_DOWNLOAD_LABEL)
        self._ensure_whisper_model()
        self._finish_phase()
        self._begin_phase(SPEECH_PHASE_SECONDS["separation"], SEPARATION_DOWNLOAD_LABEL)
        self._ensure_separation_model()
        self._finish_phase()
        if not self.speech_runtime_ready():
            raise RemoverInstallError("the speech model runtime is incomplete after download")

    def _ensure_whisper_model(self) -> None:
        if self.whisper_model_ready():
            return
        python = remover_venv_python(self.project_dir)
        if python is None:
            return
        code = (
            "import os, sys; sys.path.insert(0, os.getcwd()); "
            "import faster_whisper.utils as fu; "
            "from singsong.neural_karaoke import download_progress_tqdm; "
            "fu.disabled_tqdm = download_progress_tqdm(); "
            "fu.download_model("
            f"{WHISPER_MODEL_NAME!r}, cache_dir=os.environ['SINGSONG_WHISPER_CACHE'])"
        )
        self._download_via_venv(
            [str(python), "-c", code],
            label=WHISPER_DOWNLOAD_LABEL,
            timeout_sec=WHISPER_DOWNLOAD_TIMEOUT_SEC,
            ready=self.whisper_model_ready,
            what="transcript model",
            extra_env={"SINGSONG_WHISPER_CACHE": str(self.data_dir / "models")},
            total_bytes=WHISPER_MODEL_BYTES,
        )

    def _ensure_separation_model(self) -> None:
        if self.separation_model_ready():
            return
        python = remover_venv_python(self.project_dir)
        if python is None:
            return
        self._download_via_venv(
            [
                str(python),
                str(self.project_dir / "run.py"),
                "--prefetch-separation-model",
                "--models-dir",
                str(self.data_dir / "models"),
            ],
            label=SEPARATION_DOWNLOAD_LABEL,
            timeout_sec=SEPARATION_DOWNLOAD_TIMEOUT_SEC,
            ready=self.separation_model_ready,
            what="separation model",
        )

    def _download_via_venv(
        self,
        cmd: list[str],
        *,
        label: str,
        timeout_sec: float,
        ready: Callable[[], bool],
        what: str,
        extra_env: dict[str, str] | None = None,
        total_bytes: int | None = None,
    ) -> None:
        """Run a venv child that fetches model files and may stay silent for minutes.

        A timer kills the child on timeout (line-loop counters never see a silent download);
        `@@download {"done", "total"}` lines from the child move the bar by bytes, and the
        install is failed when the child exits non-zero or `ready()` still says missing.
        """
        models_dir = self.data_dir / "models"
        models_dir.mkdir(parents=True, exist_ok=True)
        self._progress_sync(label)
        env = dict(os.environ)
        # Inherited python variables would shadow the remover venv's own packages.
        for name in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"):
            env.pop(name, None)
        env.setdefault("PYTHONIOENCODING", "utf-8")
        if extra_env:
            env.update(extra_env)
        try:
            process = self._popen(
                cmd,
                cwd=str(self.project_dir),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
            )
        except OSError as exc:
            raise RemoverInstallError(f"could not run the {what} download: {exc}") from exc
        lines: list[str] = []
        timed_out = threading.Event()

        def stop() -> None:
            timed_out.set()
            try:
                process.kill()
            except OSError:
                pass

        timer = threading.Timer(timeout_sec, stop)
        timer.daemon = True
        timer.start()
        try:
            stream = process.stdout
            if stream is not None:
                for raw in stream:
                    text = raw.strip()
                    if not text:
                        continue
                    if text.startswith(DOWNLOAD_PROGRESS_PREFIX):
                        self._handle_download_progress(text, total_bytes)
                        continue
                    if text.startswith("@@prefetch "):
                        continue
                    lines.append(text)
            returncode = process.wait()
        except Exception as exc:
            raise RemoverInstallError(f"the {what} download did not finish: {exc}") from exc
        finally:
            timer.cancel()
        if timed_out.is_set():
            raise RemoverInstallError(f"the {what} download timed out")
        if returncode != 0 or not ready():
            tail = " | ".join(lines[-4:])[:300]
            detail = f" ({returncode})" if returncode != 0 else ""
            raise RemoverInstallError(f"could not download the {what}{detail}: {tail}".rstrip(": "))

    def _ensure_llama_runtime(self) -> None:
        binary = self.llama_server_binary()
        if binary.is_file():
            return
        asset, member, expected_sha = llama_asset(self._platform)
        url = f"{LLAMA_RELEASES_URL}/{asset}"
        with tempfile.TemporaryDirectory(prefix="singsong-llama-") as tmp_name:
            tmp = Path(tmp_name)
            archive = tmp / asset

            def report(done: int, total: int | None) -> None:
                if total:
                    self._phase_progress(
                        min(1.0, done / total), "Downloading llama.cpp runtime…"
                    )

            try:
                self._download(url, archive, report)
            except Exception as exc:
                raise RemoverInstallError(f"could not download llama.cpp: {exc}") from exc
            if _sha256_file(archive) != expected_sha:
                raise RemoverInstallError("the downloaded llama.cpp runtime failed its checksum")
            target = llama_runtime_dir(self.data_dir)
            target.mkdir(parents=True, exist_ok=True)
            try:
                if asset.endswith(".zip"):
                    with zipfile.ZipFile(archive) as archive_file:
                        for info in archive_file.infolist():
                            name = Path(info.filename).name
                            if info.is_dir() or not name or name in {".", ".."}:
                                continue
                            (target / name).write_bytes(archive_file.read(info))
                else:
                    with tarfile.open(archive) as tar_file:
                        members = []
                        for info in tar_file.getmembers():
                            name = Path(info.name).name
                            if not name or name in {".", ".."}:
                                continue
                            members.append((name, info))
                        for name, info in members:
                            if not info.isfile():
                                continue
                            extracted = tar_file.extractfile(info)
                            if extracted is None:
                                continue
                            destination = target / name
                            destination.write_bytes(extracted.read())
                            destination.chmod((info.mode & 0o777) | 0o644)
                        for name, info in members:
                            destination = target / name
                            if info.issym():
                                destination.unlink(missing_ok=True)
                                try:
                                    os.symlink(info.linkname, destination)
                                except OSError:
                                    # Windows without symlink privileges: materialise the target.
                                    source = target / Path(info.linkname).name
                                    if source.is_file():
                                        shutil.copy2(source, destination)
                            elif info.islnk():
                                source = target / Path(info.linkname).name
                                if source.is_file() and not destination.exists():
                                    shutil.copy2(source, destination)
            except RemoverInstallError:
                raise
            except Exception as exc:
                raise RemoverInstallError(f"could not unpack llama.cpp: {exc}") from exc
        if not binary.is_file():
            raise RemoverInstallError(f"the llama.cpp archive has no {member} binary")
        if self._platform != "win32":
            binary.chmod(binary.stat().st_mode | 0o111)

    def _ensure_qwen_asr_models(self) -> None:
        model_dir = asr_model_dir(self.data_dir / "models")
        model_dir.mkdir(parents=True, exist_ok=True)
        pending = [
            (name, size, sha)
            for name, size, sha in QWEN_ASR_FILES
            if not ((model_dir / name).is_file() and (model_dir / name).stat().st_size == size)
        ]
        if not pending:
            return
        total_bytes = sum(size for _name, size, _sha in pending)
        done_bytes = 0
        for name, size, sha in pending:
            target = model_dir / name
            part = target.with_name(name + ".part")
            base = done_bytes

            def report(done: int, total: int | None, *, base: int = base) -> None:
                if total_bytes:
                    self._phase_progress(
                        (base + done) / total_bytes, QWEN_ASR_DOWNLOAD_LABEL
                    )

            try:
                self._download(f"{QWEN_ASR_URL_BASE}/{name}", part, report)
            except Exception as exc:
                part.unlink(missing_ok=True)
                raise RemoverInstallError(f"could not download {name}: {exc}") from exc
            if _sha256_file(part) != sha:
                part.unlink(missing_ok=True)
                raise RemoverInstallError(f"the downloaded {name} failed its checksum")
            os.replace(part, target)
            done_bytes += size
            if total_bytes:
                self._phase_progress(done_bytes / total_bytes, QWEN_ASR_DOWNLOAD_LABEL)
