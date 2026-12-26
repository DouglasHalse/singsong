"""Install the neural karaoke runtime from inside the app.

The packaged sidecar cannot carry torch/audio-separator (numpy conflict, several GB), so the
app stages the bundled `neural_karaoke` project (plus the `singsong` modules its CLI imports)
under `<data_dir>/neural_karaoke`, fetches the `uv` package manager when the machine has none
and runs `uv sync --frozen` there. `backing_remover.default_remover_paths` then picks the
installed environment up without any repository checkout or environment variable.
"""

from __future__ import annotations

import hashlib
import logging
import math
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
    REMOVER_PROJECT_DIRNAME,
    REMOVER_SOURCE_MODULES,
    remover_venv_python,
    runtime_remover_dir,
)
from .resources import resource_path

logger = logging.getLogger(__name__)

UV_VERSION = "0.14.0"
UV_RELEASES_URL = f"https://github.com/astral-sh/uv/releases/download/{UV_VERSION}"
INSTALL_TIMEOUT_SEC = 2400.0
PROJECT_FILES = ("run.py", "pyproject.toml", "uv.lock")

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
        return "Downloading packages (large one-time download)…"
    if "install" in low:
        return "Installing packages…"
    if "audit" in low or "bytecode" in low or "virtual environment" in low:
        return "Finishing…"
    return "Installing packages (large one-time download)…"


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
    ) -> None:
        self.data_dir = Path(data_dir)
        self.source_root = Path(source_root) if source_root is not None else None
        self._find_uv = find_uv
        self._download = download or _download_file
        self._popen = popen
        self._platform = platform_name or sys.platform
        self._timeout = install_timeout_sec
        self._lock = threading.Lock()
        self._progress = InstallProgress()
        self._thread: threading.Thread | None = None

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

    def start(self, on_done: Callable[[], None] | None = None) -> bool:
        """Begin installing in the background; False when an install is already running."""
        with self._lock:
            if self._progress.state == "installing":
                return False
            self._progress = InstallProgress(state="installing", percent=0, stage="Starting…")
        thread = threading.Thread(
            target=self._run, args=(on_done,), name="remover-install", daemon=True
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

    def _run(self, on_done: Callable[[], None] | None) -> None:
        try:
            self.install()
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

    def install(self) -> None:
        """Run a full install synchronously; raises RemoverInstallError."""
        self._update(2, "Preparing files…")
        self._stage_files()
        self._update(8, "Locating uv…")
        uv = self._ensure_uv()
        self._update(15, "Installing packages (large one-time download)…")
        self._uv_sync(uv)
        if remover_venv_python(self.project_dir) is None:
            raise RemoverInstallError("uv sync finished but the virtual environment is missing")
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
        self._update(9, "Downloading uv…")
        with tempfile.TemporaryDirectory(prefix="singsong-uv-") as tmp_name:
            tmp = Path(tmp_name)
            archive = tmp / asset

            def report(done: int, total: int | None) -> None:
                if total:
                    self._update(9 + int(6 * min(1.0, done / total)), "Downloading uv…")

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
                creep = 15 + int(75 * (1 - math.exp(-elapsed / 240.0)))
                self._update(min(90, max(self._percent(), creep)), _stage_from_line(text))
        try:
            returncode = process.wait()
        except Exception as exc:
            raise RemoverInstallError(f"uv sync did not finish: {exc}") from exc
        tail = " | ".join(lines[-4:])[:300]
        if returncode != 0:
            raise RemoverInstallError(f"uv sync failed ({returncode}): {tail}")
        self._update(95, "Verifying…")

    def _percent(self) -> int:
        with self._lock:
            return self._progress.percent
