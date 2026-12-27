import importlib.util
import subprocess
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_script(filename):
    spec = importlib.util.spec_from_file_location(
        filename.replace("-", "_").replace(".py", ""), ROOT / "scripts" / filename
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build_sidecar = load_script("build_sidecar.py")
fetch_ffmpeg = load_script("fetch_ffmpeg.py")
fetch_js_runtime = load_script("fetch_js_runtime.py")


def test_sidecar_binary_name_matches_host_platform():
    assert build_sidecar.platform_binary_name("singsong-server", "win32") == "singsong-server.exe"
    assert build_sidecar.platform_binary_name("singsong-server", "linux") == "singsong-server"
    assert build_sidecar.platform_binary_name("ffmpeg", "win32") == "ffmpeg.exe"
    assert build_sidecar.platform_binary_name("ffmpeg", "darwin") == "ffmpeg"


def test_resolve_ffmpeg_bin_dir_prefers_explicit_then_env(tmp_path, monkeypatch):
    explicit = tmp_path / "explicit"
    explicit.mkdir()
    (explicit / "ffmpeg").write_bytes(b"")
    env_dir = tmp_path / "env"
    env_dir.mkdir()
    (env_dir / "ffmpeg").write_bytes(b"")
    monkeypatch.setenv("FFMPEG_BIN_DIR", str(env_dir))
    assert build_sidecar.resolve_ffmpeg_bin_dir(str(explicit), platform_name="linux") == explicit
    assert build_sidecar.resolve_ffmpeg_bin_dir(None, platform_name="linux") == env_dir
    monkeypatch.delenv("FFMPEG_BIN_DIR")
    monkeypatch.setattr(build_sidecar.shutil, "which", lambda name: str(explicit / name))
    assert build_sidecar.resolve_ffmpeg_bin_dir(None, platform_name="linux") == explicit


def test_resolve_ffmpeg_bin_dir_reports_missing_tool(monkeypatch):
    monkeypatch.delenv("FFMPEG_BIN_DIR", raising=False)
    monkeypatch.setattr(build_sidecar.shutil, "which", lambda name: None)
    try:
        build_sidecar.resolve_ffmpeg_bin_dir(None, platform_name="linux")
    except SystemExit as exc:
        assert "FFMPEG_BIN_DIR" in str(exc)
    else:
        raise AssertionError("expected SystemExit")


def test_stage_ffmpeg_copies_linux_binaries_and_license(tmp_path, monkeypatch):
    source = tmp_path / "bin"
    source.mkdir()
    (source / "ffmpeg").write_bytes(b"elf-ffmpeg")
    (source / "ffprobe").write_bytes(b"elf-ffprobe")
    (source / "LICENSE.md").write_text("LGPL", encoding="utf-8")
    staged_dir = tmp_path / "packaging-ffmpeg"
    monkeypatch.setattr(build_sidecar, "FFMPEG_DIR", staged_dir)
    staged = build_sidecar.stage_ffmpeg(source, platform_name="linux")
    assert [path.name for path in staged] == ["ffmpeg", "ffprobe"]
    assert (staged_dir / "ffmpeg").read_bytes() == b"elf-ffmpeg"
    assert (staged_dir / "ffprobe").read_bytes() == b"elf-ffprobe"
    assert (staged_dir / "LICENSE.md").read_text(encoding="utf-8") == "LGPL"


def test_stage_ffmpeg_rejects_incomplete_directory(tmp_path, monkeypatch):
    source = tmp_path / "bin"
    source.mkdir()
    (source / "ffmpeg").write_bytes(b"")
    monkeypatch.setattr(build_sidecar, "FFMPEG_DIR", tmp_path / "packaging-ffmpeg")
    try:
        build_sidecar.stage_ffmpeg(source, platform_name="linux")
    except SystemExit as exc:
        assert "ffprobe" in str(exc)
    else:
        raise AssertionError("expected SystemExit")


def test_checksum_manifest_lookup():
    text = "abc123  ffmpeg-master-latest-win64-lgpl.zip\nDEF456 *ffmpeg-master-latest-linux64-lgpl.tar.xz\n"
    assert (
        fetch_ffmpeg.checksum_from_manifest(text, "ffmpeg-master-latest-win64-lgpl.zip")
        == "abc123"
    )
    assert (
        fetch_ffmpeg.checksum_from_manifest(text, "ffmpeg-master-latest-linux64-lgpl.tar.xz")
        == "def456"
    )
    assert fetch_ffmpeg.checksum_from_manifest(text, "other.zip") is None


def test_fetch_ffmpeg_asset_and_binary_names_per_platform():
    assert fetch_ffmpeg.platform_key("win32") == "win32"
    assert fetch_ffmpeg.platform_key("linux") == "linux"
    assert fetch_ffmpeg.binary_names("win32") == ("ffmpeg.exe", "ffprobe.exe")
    assert fetch_ffmpeg.binary_names("linux") == ("ffmpeg", "ffprobe")
    assert "linux64-lgpl" in fetch_ffmpeg.ASSETS["linux"]
    assert "win64-lgpl" in fetch_ffmpeg.ASSETS["win32"]


def test_extract_archive_reads_zip_and_tar_xz(tmp_path):
    zip_path = tmp_path / "bundle.zip"
    with zipfile.ZipFile(zip_path, "w") as bundle:
        bundle.writestr("ffmpeg-build/bin/ffmpeg.exe", b"MZ")
        bundle.writestr("ffmpeg-build/bin/ffprobe.exe", b"MZ2")
        bundle.writestr("ffmpeg-build/LICENSE.md", b"LGPL")
        bundle.writestr("ffmpeg-build/readme.txt", b"ignore")
    zip_out = tmp_path / "zip-out"
    zip_out.mkdir()
    extracted = fetch_ffmpeg.extract_archive(
        zip_path, zip_out, {"ffmpeg.exe", "ffprobe.exe"}
    )
    assert sorted(path.name for path in extracted) == ["LICENSE.md", "ffmpeg.exe", "ffprobe.exe"]

    tar_path = tmp_path / "bundle.tar.xz"
    source = tmp_path / "src" / "ffmpeg-build"
    source.mkdir(parents=True)
    (source / "ffmpeg").write_bytes(b"ELF")
    (source / "ffprobe").write_bytes(b"ELF2")
    (source / "LICENSE.md").write_bytes(b"LGPL")
    with tarfile.open(tar_path, "w:xz") as bundle:
        bundle.add(source, arcname="ffmpeg-build")
    tar_out = tmp_path / "tar-out"
    tar_out.mkdir()
    extracted_tar = fetch_ffmpeg.extract_archive(tar_path, tar_out, {"ffmpeg", "ffprobe"})
    assert sorted(path.name for path in extracted_tar) == ["LICENSE.md", "ffmpeg", "ffprobe"]


def test_write_linux_archive_packs_sidecar_directory(tmp_path):
    import tarfile

    resources = tmp_path / "resources"
    source = resources / "singsong-server"
    (source / "_internal" / "ffmpeg").mkdir(parents=True)
    (source / "singsong-server").write_bytes(b"#!/bin/sh\n")
    (source / "_internal" / "libexample.so.1").write_bytes(b"elf")
    (source / "_internal" / "ffmpeg" / "ffmpeg").write_bytes(b"ffmpeg-elf")
    archive = build_sidecar.write_linux_archive(source)
    assert archive == resources / "singsong-server.tar.gz"
    assert archive.is_file()
    with tarfile.open(archive, "r:gz") as bundle:
        names = sorted(bundle.getnames())
        assert "singsong-server/singsong-server" in names
        assert "singsong-server/_internal/libexample.so.1" in names
        assert "singsong-server/_internal/ffmpeg/ffmpeg" in names
        extracted = tmp_path / "out"
        extracted.mkdir()
        bundle.extractall(extracted, filter="data")
    assert (extracted / "singsong-server" / "_internal" / "libexample.so.1").read_bytes() == b"elf"
    again = build_sidecar.write_linux_archive(source)
    assert again.read_bytes() == archive.read_bytes(), "archive should be reproducible"


def test_build_sidecar_script_compiles():
    import py_compile
    import sys

    for script in ("build_sidecar.py", "fetch_ffmpeg.py", "fetch_js_runtime.py"):
        py_compile.compile(str(ROOT / "scripts" / script), doraise=True)
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "build_sidecar.py"), "--help"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "--ffmpeg-bin-dir" in result.stdout
    assert "--js-runtime-bin-dir" in result.stdout
    js_result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "fetch_js_runtime.py"), "--help"],
        capture_output=True,
        text=True,
    )
    assert js_result.returncode == 0, js_result.stderr
    assert "--dest" in js_result.stdout


def test_resolve_js_runtime_bin_dir_prefers_explicit_then_env(tmp_path, monkeypatch):
    explicit = tmp_path / "explicit"
    explicit.mkdir()
    (explicit / "qjs").write_bytes(b"")
    env_dir = tmp_path / "env"
    env_dir.mkdir()
    (env_dir / "qjs").write_bytes(b"")
    monkeypatch.setenv("JS_RUNTIME_BIN_DIR", str(env_dir))
    assert build_sidecar.resolve_js_runtime_bin_dir(str(explicit), platform_name="linux") == explicit
    assert build_sidecar.resolve_js_runtime_bin_dir(None, platform_name="linux") == env_dir
    monkeypatch.delenv("JS_RUNTIME_BIN_DIR")
    monkeypatch.setattr(build_sidecar.shutil, "which", lambda name: str(explicit / name))
    assert build_sidecar.resolve_js_runtime_bin_dir(None, platform_name="linux") == explicit


def test_resolve_js_runtime_bin_dir_reports_missing_tool(monkeypatch):
    monkeypatch.delenv("JS_RUNTIME_BIN_DIR", raising=False)
    monkeypatch.setattr(build_sidecar.shutil, "which", lambda name: None)
    try:
        build_sidecar.resolve_js_runtime_bin_dir(None, platform_name="linux")
    except SystemExit as exc:
        assert "fetch_js_runtime.py" in str(exc)
    else:
        raise AssertionError("expected SystemExit")


def test_stage_js_runtime_copies_binary_and_license(tmp_path, monkeypatch):
    source = tmp_path / "bin"
    source.mkdir()
    (source / "qjs").write_bytes(b"elf-qjs")
    (source / "LICENSE.txt").write_text("MIT", encoding="utf-8")
    staged_dir = tmp_path / "packaging-jsrt"
    monkeypatch.setattr(build_sidecar, "JS_RUNTIME_DIR", staged_dir)
    staged = build_sidecar.stage_js_runtime(source, platform_name="linux")
    assert [path.name for path in staged] == ["qjs"]
    assert (staged_dir / "qjs").read_bytes() == b"elf-qjs"
    assert (staged_dir / "LICENSE.txt").read_text(encoding="utf-8") == "MIT"


def test_stage_js_runtime_rejects_a_missing_binary(tmp_path, monkeypatch):
    source = tmp_path / "bin"
    source.mkdir()
    monkeypatch.setattr(build_sidecar, "JS_RUNTIME_DIR", tmp_path / "packaging-jsrt")
    try:
        build_sidecar.stage_js_runtime(source, platform_name="linux")
    except SystemExit as exc:
        assert "qjs" in str(exc)
    else:
        raise AssertionError("expected SystemExit")


def test_fetch_js_runtime_asset_and_binary_names_per_platform():
    assert fetch_js_runtime.platform_key("win32") == "win32"
    assert fetch_js_runtime.platform_key("linux") == "linux"
    assert fetch_js_runtime.binary_name("win32") == "qjs.exe"
    assert fetch_js_runtime.binary_name("linux") == "qjs"
    for key in ("win32", "linux"):
        assert fetch_js_runtime.ASSETS[key] in fetch_js_runtime.SHA256


def test_fetch_js_runtime_reuses_an_existing_binary_without_downloading(tmp_path, monkeypatch):
    existing = tmp_path / "qjs"
    existing.write_bytes(b"present")

    def fail_download(url, dest):
        raise AssertionError("should not download")

    monkeypatch.setattr(fetch_js_runtime, "download", fail_download)
    assert fetch_js_runtime.fetch(tmp_path, platform_name="linux") == existing


def test_fetch_js_runtime_rejects_a_corrupted_download(tmp_path, monkeypatch):
    def fake_download(url, dest):
        dest.write_bytes(b"tampered")

    monkeypatch.setattr(fetch_js_runtime, "download", fake_download)
    try:
        fetch_js_runtime.fetch(tmp_path, platform_name="linux")
    except SystemExit as exc:
        assert "Checksum mismatch" in str(exc)
    else:
        raise AssertionError("expected SystemExit")
    assert not (tmp_path / "qjs").exists()
    assert not list(tmp_path.glob("*.download"))
