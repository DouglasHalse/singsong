#!/usr/bin/env python3
import json
import re
import sys
import tomllib
from pathlib import Path


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: check-version.py <version-without-v>")
    version = sys.argv[1].lstrip("v")
    found = {}
    found["pyproject.toml"] = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    init = Path("singsong/__init__.py").read_text(encoding="utf-8")
    found["singsong/__init__.py"] = re.search(r'__version__ = "([^"]+)"', init).group(1)
    found["desktop/package.json"] = json.loads(Path("desktop/package.json").read_text(encoding="utf-8"))["version"]
    found["desktop/src-tauri/tauri.conf.json"] = json.loads(
        Path("desktop/src-tauri/tauri.conf.json").read_text(encoding="utf-8")
    )["version"]
    cargo = Path("desktop/src-tauri/Cargo.toml").read_text(encoding="utf-8")
    found["desktop/src-tauri/Cargo.toml"] = re.search(r'^version = "([^"]+)"', cargo, re.M).group(1)
    mismatched = {path: value for path, value in found.items() if value != version}
    if mismatched:
        raise SystemExit(f"Version files do not match tag {version}: {mismatched}")
    print(f"Version files match {version}")


if __name__ == "__main__":
    main()
