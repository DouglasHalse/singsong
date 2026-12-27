from __future__ import annotations

import os
import sys
from pathlib import Path

JS_RUNTIME_DIRNAME = "jsrt"
ENV_JS_RUNTIME_PATH = "SINGSONG_JS_RUNTIME_PATH"
_JS_RUNTIME_BINARIES = ("qjs.exe", "qjs")


def resource_root() -> Path:
    if hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


def resource_path(*parts: str) -> Path:
    return resource_root().joinpath(*parts)


def bundled_ffmpeg_dir() -> Path | None:
    directory = resource_path("ffmpeg")
    if (directory / "ffmpeg.exe").exists() or (directory / "ffmpeg").exists():
        return directory
    return None


def configure_bundled_ffmpeg() -> Path | None:
    directory = bundled_ffmpeg_dir()
    if directory is None:
        return None
    current = os.environ.get("PATH", "")
    entry = str(directory)
    if entry not in current.split(os.pathsep):
        os.environ["PATH"] = entry + (os.pathsep + current if current else "")
    return directory


def bundled_js_runtime() -> Path | None:
    """QuickJS binary shipped in the sidecar for yt-dlp's YouTube challenge solver."""
    directory = resource_path(JS_RUNTIME_DIRNAME)
    for name in _JS_RUNTIME_BINARIES:
        candidate = directory / name
        if candidate.is_file():
            return candidate
    return None


def configure_bundled_js_runtime() -> Path | None:
    runtime = bundled_js_runtime()
    if runtime is None:
        return None
    # Read by `singsong.youtube` and inherited by the vocal remover subprocess.
    os.environ.setdefault(ENV_JS_RUNTIME_PATH, str(runtime))
    return runtime
