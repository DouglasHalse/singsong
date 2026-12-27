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


def test_bundled_ffmpeg_dir_finds_unix_binaries_without_exe_suffix(tmp_path, monkeypatch):
    (tmp_path / "ffmpeg").write_bytes(b"")
    (tmp_path / "ffprobe").write_bytes(b"")
    monkeypatch.setattr(resources, "resource_path", lambda *parts: tmp_path)
    assert resources.bundled_ffmpeg_dir() == tmp_path


def test_bundled_ffmpeg_dir_resolves_inside_pyinstaller_meipass(tmp_path, monkeypatch):
    ffmpeg = tmp_path / "ffmpeg"
    ffmpeg.mkdir()
    (ffmpeg / "ffmpeg").write_bytes(b"")
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert resources.bundled_ffmpeg_dir() == ffmpeg


def test_bundled_ffmpeg_dir_is_none_without_binaries(tmp_path, monkeypatch):
    monkeypatch.setattr(resources, "resource_path", lambda *parts: tmp_path)
    assert resources.bundled_ffmpeg_dir() is None
    assert resources.configure_bundled_ffmpeg() is None


def test_bundled_js_runtime_finds_windows_and_unix_binaries(tmp_path, monkeypatch):
    jsrt = tmp_path / "jsrt"
    jsrt.mkdir()
    monkeypatch.setattr(resources, "resource_path", lambda *parts: jsrt)
    assert resources.bundled_js_runtime() is None
    assert resources.configure_bundled_js_runtime() is None
    (jsrt / "qjs").write_bytes(b"")
    assert resources.bundled_js_runtime() == jsrt / "qjs"


def test_configure_bundled_js_runtime_sets_the_gateway_env(tmp_path, monkeypatch):
    jsrt = tmp_path / "jsrt"
    jsrt.mkdir()
    exe = jsrt / "qjs.exe"
    exe.write_bytes(b"")
    monkeypatch.setattr(resources, "resource_path", lambda *parts: jsrt)
    monkeypatch.delenv(resources.ENV_JS_RUNTIME_PATH, raising=False)
    assert resources.configure_bundled_js_runtime() == exe
    assert os.environ[resources.ENV_JS_RUNTIME_PATH] == str(exe)
    monkeypatch.setenv(resources.ENV_JS_RUNTIME_PATH, "/custom/qjs")
    assert resources.configure_bundled_js_runtime() == exe
    assert os.environ[resources.ENV_JS_RUNTIME_PATH] == "/custom/qjs"


def test_js_runtime_env_var_name_matches_youtube():
    import singsong.youtube as youtube

    assert resources.ENV_JS_RUNTIME_PATH == youtube.ENV_JS_RUNTIME_PATH
