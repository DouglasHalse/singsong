import os
import sys
from pathlib import Path

import singsong.resources as resources


def test_resource_root_is_repo_in_source_tree():
    assert resources.resource_root() == Path(resources.__file__).resolve().parents[1]
    assert resources.resource_path("singsong", "web").name == "web"


def test_resource_root_honours_pyinstaller_meipass(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert resources.resource_path("cast", "receiver") == tmp_path / "cast" / "receiver"


def test_configure_bundled_ffmpeg_prepends_to_path_once(tmp_path, monkeypatch):
    (tmp_path / "ffmpeg.exe").write_bytes(b"")
    monkeypatch.setattr(resources, "resource_path", lambda *parts: tmp_path)
    monkeypatch.setenv("PATH", "/usr/bin")
    assert resources.configure_bundled_ffmpeg() == tmp_path
    assert resources.configure_bundled_ffmpeg() == tmp_path
    entries = os.environ["PATH"].split(os.pathsep)
    assert entries[0] == str(tmp_path)
    assert entries.count(str(tmp_path)) == 1
