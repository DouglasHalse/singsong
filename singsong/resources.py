from __future__ import annotations

import os
import sys
from pathlib import Path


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
