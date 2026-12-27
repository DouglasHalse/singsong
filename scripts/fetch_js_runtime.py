#!/usr/bin/env python3
"""Download the QuickJS-ng runtime that lets yt-dlp solve YouTube's JS player challenges.

yt-dlp 2026.x needs a JavaScript runtime (`js_runtimes`) to solve YouTube's n/sig player
challenges; without one, a subset of videos fails every audio download with
`HTTP Error 403: Forbidden`. The app bundles this single small binary in its sidecar and
points yt-dlp at it via `SINGSONG_JS_RUNTIME_PATH`.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
import urllib.request
from pathlib import Path

QUICKJS_VERSION = "v0.19.0"
RELEASE_BASE = f"https://github.com/quickjs-ng/quickjs/releases/download/{QUICKJS_VERSION}"
ASSETS = {
    "win32": "qjs-windows-x86_64.exe",
    "linux": "qjs-linux-x86_64",
}
SHA256 = {
    "qjs-windows-x86_64.exe": "b1315b129faab4fd7fa466946289f33446917476e86cbb5ad523124318e6628c",
    "qjs-linux-x86_64": "a3ccc5e977de30b9441a9100fa07479f2e307330d9df6cd62dec0ea7e14393cb",
}
LICENSE_TEXT = """The MIT License (MIT)

Copyright (c) 2017-2026 Fabrice Bellard
Copyright (c) 2017-2024 Charlie Gordon
Copyright (c) 2023-2026 Ben Noordhuis
Copyright (c) 2023-2026 Saúl Ibarra Corretgé

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL
THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
"""


def platform_key(platform_name: str | None = None) -> str:
    name = platform_name or sys.platform
    if name == "win32":
        return "win32"
    if name.startswith("linux"):
        return "linux"
    raise SystemExit(f"Unsupported platform for the bundled QuickJS runtime: {name}")


def binary_name(platform_name: str | None = None) -> str:
    suffix = ".exe" if platform_key(platform_name) == "win32" else ""
    return f"qjs{suffix}"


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


def fetch(dest: Path, *, platform_name: str | None = None, force: bool = False) -> Path:
    key = platform_key(platform_name)
    asset = ASSETS[key]
    name = binary_name(platform_name)
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / name
    if target.exists() and not force:
        print(f"Reusing QuickJS runtime already present at {target}")
        return target

    download_url = f"{RELEASE_BASE}/{asset}"
    temp = dest / f"{asset}.download"
    try:
        download(download_url, temp)
        actual = sha256_file(temp)
        expected = SHA256[asset]
        if actual != expected:
            raise SystemExit(f"Checksum mismatch for {asset}: expected {expected}, got {actual}")
        print(f"Checksum verified for {asset}")
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)
    if key != "win32":
        target.chmod(0o755)
    (dest / "LICENSE.txt").write_text(LICENSE_TEXT, encoding="utf-8")
    print(f"QuickJS runtime ready in {dest}: {target.name} ({QUICKJS_VERSION})")
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", default="build/jsrt", help="Directory for the qjs binary")
    parser.add_argument("--force", action="store_true", help="Download again even if present")
    args = parser.parse_args()
    target = fetch(Path(args.dest), force=args.force).resolve()
    print(f"JS_RUNTIME_BIN_DIR={target.parent}")


if __name__ == "__main__":
    main()
