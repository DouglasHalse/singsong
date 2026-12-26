#!/usr/bin/env python3
"""Download an LGPL FFmpeg/FFprobe build for the current platform and extract the two binaries."""

from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

RELEASE_BASE = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest"
ASSETS = {
    "win32": "ffmpeg-master-latest-win64-lgpl.zip",
    "linux": "ffmpeg-master-latest-linux64-lgpl.tar.xz",
}
LICENSE_NAMES = {"license.md", "license.txt", "license"}


def platform_key(platform_name: str | None = None) -> str:
    name = platform_name or sys.platform
    if name == "win32":
        return "win32"
    if name.startswith("linux"):
        return "linux"
    raise SystemExit(f"Unsupported platform for the bundled FFmpeg download: {name}")


def binary_names(platform_name: str | None = None) -> tuple[str, str]:
    suffix = ".exe" if platform_key(platform_name) == "win32" else ""
    return f"ffmpeg{suffix}", f"ffprobe{suffix}"


def checksum_from_manifest(text: str, asset: str) -> str | None:
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[-1].lstrip("*") == asset:
            return parts[0].lower()
    return None


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(url: str, dest: Path) -> None:
    print(f"Downloading {url}")
    with urllib.request.urlopen(url, timeout=300) as response, dest.open("wb") as out:
        shutil.copyfileobj(response, out)


def extract_archive(archive: Path, dest: Path, wanted: set[str]) -> list[Path]:
    found: dict[str, Path] = {}

    def keep(name: str) -> bool:
        leaf = Path(name).name
        return leaf in wanted or leaf.lower() in LICENSE_NAMES

    if archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive) as bundle:
            for info in bundle.infolist():
                if info.is_dir() or not keep(info.filename):
                    continue
                leaf = Path(info.filename).name
                if leaf in found:
                    continue
                target = dest / leaf
                with bundle.open(info) as source, target.open("wb") as out:
                    shutil.copyfileobj(source, out)
                found[leaf] = target
    else:
        with tarfile.open(archive, "r:xz") as bundle:
            for member in bundle.getmembers():
                if not member.isfile() or not keep(member.name):
                    continue
                leaf = Path(member.name).name
                if leaf in found:
                    continue
                target = dest / leaf
                source = bundle.extractfile(member)
                if source is None:
                    continue
                with source, target.open("wb") as out:
                    shutil.copyfileobj(source, out)
                found[leaf] = target
    return sorted(found.values())


def fetch(dest: Path, *, platform_name: str | None = None, force: bool = False) -> Path:
    key = platform_key(platform_name)
    asset = ASSETS[key]
    ffmpeg_name, ffprobe_name = binary_names(platform_name)
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    if not force and (dest / ffmpeg_name).exists() and (dest / ffprobe_name).exists():
        print(f"Reusing FFmpeg already extracted in {dest}")
        return dest

    archive = dest / asset
    download(f"{RELEASE_BASE}/{asset}", archive)
    manifest_path = dest / "checksums.sha256"
    try:
        download(f"{RELEASE_BASE}/checksums.sha256", manifest_path)
    except OSError as exc:
        print(f"WARNING: could not download checksums.sha256 ({exc}); skipping checksum check")
    else:
        expected = checksum_from_manifest(manifest_path.read_text(encoding="utf-8"), asset)
        if expected is None:
            print("WARNING: checksums.sha256 has no entry for this asset; skipping checksum check")
        else:
            actual = sha256_file(archive)
            if actual != expected:
                raise SystemExit(
                    f"Checksum mismatch for {asset}: expected {expected}, got {actual}"
                )
            print(f"Checksum verified for {asset}")

    extracted = extract_archive(archive, dest, {ffmpeg_name, ffprobe_name})
    for path in extracted:
        if path.name in {ffmpeg_name, ffprobe_name} and key != "win32":
            path.chmod(0o755)
    missing = [name for name in (ffmpeg_name, ffprobe_name) if not (dest / name).exists()]
    if missing:
        raise SystemExit(f"FFmpeg archive did not contain {missing}; extracted: {extracted}")
    archive.unlink()
    print(f"FFmpeg ready in {dest}: {', '.join(path.name for path in extracted)}")
    return dest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", default="build/ffmpeg", help="Directory for ffmpeg/ffprobe")
    parser.add_argument("--force", action="store_true", help="Download again even if present")
    args = parser.parse_args()
    dest = fetch(Path(args.dest), force=args.force).resolve()
    print(f"FFMPEG_BIN_DIR={dest}")


if __name__ == "__main__":
    main()
