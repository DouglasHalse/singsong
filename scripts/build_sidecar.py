#!/usr/bin/env python3
"""Build the PyInstaller sidecar for the current platform and stage it for the Tauri bundle."""

from __future__ import annotations

import argparse
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGING = ROOT / "packaging"
SPEC = PACKAGING / "singsong-server.spec"
FFMPEG_DIR = PACKAGING / "ffmpeg"
JS_RUNTIME_DIR = PACKAGING / "jsrt"
DIST_DIR = PACKAGING / "dist" / "singsong-server"
DEST = ROOT / "desktop" / "src-tauri" / "resources" / "singsong-server"


def platform_binary_name(tool: str, platform_name: str | None = None) -> str:
    name = platform_name or sys.platform
    suffix = ".exe" if name == "win32" else ""
    return f"{tool}{suffix}"


def resolve_ffmpeg_bin_dir(explicit: str | None = None, *, platform_name: str | None = None) -> Path:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    env_dir = os.environ.get("FFMPEG_BIN_DIR")
    if env_dir:
        candidates.append(Path(env_dir))
    for candidate in candidates:
        if (candidate / platform_binary_name("ffmpeg", platform_name)).exists():
            return candidate.resolve()
    found = shutil.which("ffmpeg")
    if found:
        return Path(found).resolve().parent
    raise SystemExit(
        "ffmpeg was not found. Set FFMPEG_BIN_DIR to a directory containing ffmpeg and ffprobe "
        "(or run scripts/fetch_ffmpeg.py)."
    )


def stage_ffmpeg(source_dir: Path, *, platform_name: str | None = None) -> list[Path]:
    if FFMPEG_DIR.exists():
        shutil.rmtree(FFMPEG_DIR)
    FFMPEG_DIR.mkdir(parents=True, exist_ok=True)
    staged: list[Path] = []
    for tool in ("ffmpeg", "ffprobe"):
        name = platform_binary_name(tool, platform_name)
        source = source_dir / name
        if not source.exists():
            raise SystemExit(f"{name} is missing from {source_dir}")
        target = FFMPEG_DIR / name
        shutil.copy2(source, target)
        if os.name != "nt":
            target.chmod(target.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        staged.append(target)
    for notice in sorted(source_dir.glob("LICENSE*")):
        shutil.copy2(notice, FFMPEG_DIR / notice.name)
    return staged


def resolve_js_runtime_bin_dir(explicit: str | None = None, *, platform_name: str | None = None) -> Path:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    env_dir = os.environ.get("JS_RUNTIME_BIN_DIR")
    if env_dir:
        candidates.append(Path(env_dir))
    for candidate in candidates:
        if (candidate / platform_binary_name("qjs", platform_name)).exists():
            return candidate.resolve()
    found = shutil.which("qjs")
    if found:
        return Path(found).resolve().parent
    raise SystemExit(
        "QuickJS was not found. Run scripts/fetch_js_runtime.py or set JS_RUNTIME_BIN_DIR to a "
        "directory containing qjs."
    )


def stage_js_runtime(source_dir: Path, *, platform_name: str | None = None) -> list[Path]:
    if JS_RUNTIME_DIR.exists():
        shutil.rmtree(JS_RUNTIME_DIR)
    JS_RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    name = platform_binary_name("qjs", platform_name)
    source = source_dir / name
    if not source.exists():
        raise SystemExit(f"{name} is missing from {source_dir}")
    target = JS_RUNTIME_DIR / name
    shutil.copy2(source, target)
    if os.name != "nt":
        target.chmod(target.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    staged = [target]
    for notice in sorted(source_dir.glob("LICENSE*")):
        shutil.copy2(notice, JS_RUNTIME_DIR / notice.name)
    return staged


def run_pyinstaller() -> None:
    import importlib.util

    if importlib.util.find_spec("PyInstaller") is None:
        raise SystemExit(
            "PyInstaller is not available in this Python. Run the build via the wrapper "
            "script (scripts/build-sidecar.sh or scripts/build-sidecar.ps1), which installs "
            "the dev dependencies with uv."
        )
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--distpath",
        str(PACKAGING / "dist"),
        "--workpath",
        str(ROOT / "build" / "pyinstaller"),
        str(SPEC),
    ]
    print("Running:", " ".join(cmd))
    result = subprocess.run(cmd, cwd=ROOT)
    if result.returncode != 0:
        raise SystemExit(result.returncode)


def ensure_bundled_executables() -> None:
    if os.name == "nt":
        return
    for relative in (("ffmpeg", "ffmpeg"), ("ffmpeg", "ffprobe"), ("jsrt", "qjs")):
        binary = DIST_DIR / "_internal" / relative[0] / relative[1]
        if binary.exists():
            binary.chmod(binary.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def stage_sidecar() -> Path:
    executable = DIST_DIR / platform_binary_name("singsong-server")
    if not executable.exists():
        raise SystemExit(f"PyInstaller did not produce {executable}")
    if DEST.exists():
        shutil.rmtree(DEST)
    DEST.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(DIST_DIR, DEST, symlinks=True)
    if os.name != "nt":
        staged = DEST / executable.name
        staged.chmod(staged.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        write_linux_archive()
    return DEST


def write_linux_archive(dest: Path | None = None) -> Path:
    """Pack the staged sidecar directory for the AppImage bundle.

    Tauri's AppImage bundler runs linuxdeploy, which treats every ELF file under
    usr/lib as a shared library to patch and fails on PyInstaller's hashed
    _internal libraries. The AppImage therefore carries this archive and the app
    unpacks it into its data directory on first launch.
    """
    import gzip
    import tarfile

    source = dest or DEST
    bundle_dir = source.parent
    archive_path = bundle_dir / "singsong-server.tar.gz"
    if archive_path.exists():
        archive_path.unlink()
    with archive_path.open("wb") as raw, gzip.GzipFile(
        filename="", mode="wb", fileobj=raw, mtime=0, compresslevel=6
    ) as compressed, tarfile.open(fileobj=compressed, mode="w") as bundle:
        for path in sorted(source.rglob("*")):
            arcname = Path("singsong-server") / path.relative_to(source)
            info = bundle.gettarinfo(str(path), arcname=str(arcname))
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            info.mtime = 0
            if info.isreg():
                with path.open("rb") as handle:
                    bundle.addfile(info, handle)
            else:
                bundle.addfile(info)
    return archive_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffmpeg-bin-dir", default=None, help="Directory with ffmpeg and ffprobe")
    parser.add_argument(
        "--js-runtime-bin-dir", default=None, help="Directory with the QuickJS qjs binary"
    )
    parser.add_argument(
        "--skip-pyinstaller",
        action="store_true",
        help="Reuse the existing packaging/dist output and only re-stage it",
    )
    args = parser.parse_args()
    source = resolve_ffmpeg_bin_dir(args.ffmpeg_bin_dir)
    staged = stage_ffmpeg(source)
    print("Staged FFmpeg:", ", ".join(str(path) for path in staged))
    js_runtime = resolve_js_runtime_bin_dir(args.js_runtime_bin_dir)
    staged_js = stage_js_runtime(js_runtime)
    print("Staged QuickJS:", ", ".join(str(path) for path in staged_js))
    if not args.skip_pyinstaller:
        run_pyinstaller()
    ensure_bundled_executables()
    dest = stage_sidecar()
    if os.name != "nt":
        print(f"AppImage archive ready at {dest.parent / 'singsong-server.tar.gz'}")
    print(f"Sidecar ready at {dest}")


if __name__ == "__main__":
    main()
