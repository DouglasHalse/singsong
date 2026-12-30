import hashlib
import io
import os
import time
import zipfile
from pathlib import Path

import pytest

from singsong.backing_remover import REMOVER_SOURCE_MODULES, runtime_remover_dir
from singsong.remover_install import RemoverInstallError, RemoverInstaller, llama_asset, uv_asset


def make_sources(tmp_path, *, modules=True):
    root = tmp_path / "src"
    project = root / "neural_karaoke"
    project.mkdir(parents=True)
    for name in ("run.py", "pyproject.toml", "uv.lock"):
        (project / name).write_text("# file", encoding="utf-8")
    if modules:
        package = root / "singsong"
        package.mkdir()
        for name in REMOVER_SOURCE_MODULES:
            (package / name).write_text("# module", encoding="utf-8")
    return root


class FakeProcess:
    def __init__(self, lines, returncode=0):
        self.stdout = list(lines)
        self.returncode = returncode
        self.killed = False

    def wait(self):
        return self.returncode

    def kill(self):
        self.killed = True


class Recorder:
    def __init__(self, *, lines=(), returncode=0, create_venv=False):
        self.calls = []
        self.lines = list(lines)
        self.returncode = returncode
        self.create_venv = create_venv
        self.installer = None

    def __call__(self, cmd, **kwargs):
        self.calls.append((cmd, kwargs))
        if self.create_venv and self.installer is not None:
            python = self.installer.project_dir / ".venv" / "Scripts" / "python.exe"
            python.parent.mkdir(parents=True, exist_ok=True)
            python.write_bytes(b"")
        if len(cmd) >= 3 and cmd[1] == "-c" and "download_model" in cmd[2]:
            cache_dir = Path((kwargs.get("env") or {}).get("SINGSONG_WHISPER_CACHE", ""))
            snapshot = (
                cache_dir
                / "models--mobiuslabsgmbh--faster-whisper-large-v3-turbo"
                / "snapshots"
                / "test"
                / "model.bin"
            )
            snapshot.parent.mkdir(parents=True, exist_ok=True)
            snapshot.write_bytes(b"whisper-weights")
        if "--prefetch-separation-model" in cmd:
            models = Path(cmd[cmd.index("--models-dir") + 1])
            models.mkdir(parents=True, exist_ok=True)
            (models / "vocals_mel_band_roformer.ckpt").write_bytes(b"roformer-ckpt")
            (models / "vocals_mel_band_roformer.yaml").write_bytes(b"yaml")
        return FakeProcess(self.lines, self.returncode)


def make_installer(tmp_path, recorder, uv_path=None, source_root=None, platform_name="win32", **kwargs):
    if source_root is None:
        source_root = make_sources(tmp_path)
    installer = RemoverInstaller(
        tmp_path / "data",
        source_root=source_root,
        find_uv=lambda _name: str(uv_path) if uv_path is not None else None,
        popen=recorder,
        platform_name=platform_name,
        **kwargs,
    )
    recorder.installer = installer
    return installer


def test_install_stages_project_and_syncs_frozen_with_uv(tmp_path):
    uv_path = tmp_path / "uv-bin" / "uv"
    uv_path.parent.mkdir()
    uv_path.write_bytes(b"uv")
    recorder = Recorder(lines=["Resolved 3 packages in 1ms", "Installed 3 packages in 5s"], create_venv=True)
    installer = make_installer(tmp_path, recorder, uv_path=uv_path)

    assert installer.installable() is True
    installer.install()

    project = runtime_remover_dir(tmp_path / "data")
    for name in ("run.py", "pyproject.toml", "uv.lock"):
        assert (project / name).read_text(encoding="utf-8") == "# file"
    for name in REMOVER_SOURCE_MODULES:
        assert (project / "singsong" / name).read_text(encoding="utf-8") == "# module"
    cmd, kwargs = recorder.calls[0]
    assert cmd == [
        str(uv_path),
        "sync",
        "--project",
        str(project),
        "--frozen",
        "--no-progress",
    ]
    assert kwargs["cwd"] == str(project)
    assert installer.status()["percent"] == 99


def test_start_runs_in_background_and_reports_done(tmp_path):
    uv_path = tmp_path / "uv"
    uv_path.write_bytes(b"uv")
    recorder = Recorder(lines=["Resolved 3 packages", "Installed 3 packages"], create_venv=True)
    installer = make_installer(tmp_path, recorder, uv_path=uv_path)
    done = []
    assert installer.start(on_done=lambda: done.append("yes")) is True
    installer.wait(5)

    status = installer.status()
    assert status["state"] == "done"
    assert status["percent"] == 100
    assert done == ["yes"]


def test_uv_sync_failure_is_reported(tmp_path):
    uv_path = tmp_path / "uv"
    uv_path.write_bytes(b"uv")
    recorder = Recorder(lines=["error: failed to download torch"], returncode=2)
    installer = make_installer(tmp_path, recorder, uv_path=uv_path)
    installer.start()
    installer.wait(5)

    status = installer.status()
    assert status["state"] == "error"
    assert "uv sync failed (2)" in status["error"]
    assert "failed to download torch" in status["error"]


def test_uv_success_without_venv_is_an_error(tmp_path):
    uv_path = tmp_path / "uv"
    uv_path.write_bytes(b"uv")
    recorder = Recorder(lines=["Resolved 3 packages"], create_venv=False)
    installer = make_installer(tmp_path, recorder, uv_path=uv_path)
    installer.start()
    installer.wait(5)
    status = installer.status()
    assert status["state"] == "error"
    assert "virtual environment is missing" in status["error"]


def build_uv_zip():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("uv-x86_64-pc-windows-msvc/uv.exe", b"MZ-uv-binary")
    return buffer.getvalue()


def test_downloads_and_verifies_uv_when_missing(tmp_path):
    archive = build_uv_zip()
    digest = hashlib.sha256(archive).hexdigest()
    urls = []

    def download(url, destination, on_progress):
        urls.append(url)
        if url.endswith(".sha256"):
            destination.write_text(f"{digest}  uv-x86_64-pc-windows-msvc.zip", encoding="utf-8")
        elif url.endswith(".zip"):
            destination.write_bytes(archive)
            on_progress(len(archive), len(archive))
        else:
            raise AssertionError(url)

    recorder = Recorder(lines=["Installed 3 packages"], create_venv=True)
    installer = make_installer(tmp_path, recorder, download=download, platform_name="win32")
    installer.start()
    installer.wait(5)

    status = installer.status()
    assert status["state"] == "done", status
    assert installer.uv_binary().read_bytes() == b"MZ-uv-binary"
    assert urls[0] == "https://github.com/astral-sh/uv/releases/download/0.14.0/uv-x86_64-pc-windows-msvc.zip"
    assert urls[1].endswith("uv-x86_64-pc-windows-msvc.zip.sha256")
    cmd, _ = recorder.calls[0]
    assert cmd[0] == str(installer.uv_binary())


def test_rejects_a_uv_download_with_a_bad_checksum(tmp_path):
    archive = build_uv_zip()

    def download(url, destination, on_progress):
        if url.endswith(".sha256"):
            destination.write_text("0" * 64 + "  uv-x86_64-pc-windows-msvc.zip", encoding="utf-8")
        else:
            destination.write_bytes(archive)

    recorder = Recorder(lines=[], create_venv=True)
    installer = make_installer(tmp_path, recorder, download=download, platform_name="win32")
    installer.start()
    installer.wait(5)
    status = installer.status()
    assert status["state"] == "error"
    assert "checksum" in status["error"]
    assert recorder.calls == []
    assert not installer.uv_binary().exists()


def test_existing_downloaded_uv_is_reused(tmp_path):
    recorder = Recorder(lines=["Installed 3 packages"], create_venv=True)
    installer = make_installer(tmp_path, recorder, platform_name="win32")
    installer.uv_binary().parent.mkdir(parents=True)
    installer.uv_binary().write_bytes(b"existing")

    def fail_download(*_args, **_kwargs):
        raise AssertionError("no download expected")

    installer._download = fail_download
    installer.start()
    installer.wait(5)
    assert installer.status()["state"] == "done"
    assert recorder.calls[0][0][0] == str(installer.uv_binary())


def test_installable_checks_platform_and_bundled_files(tmp_path):
    recorder = Recorder(create_venv=True)
    good = make_sources(tmp_path / "good")
    assert make_installer(tmp_path / "a", recorder, source_root=good, platform_name="darwin").installable() is False
    assert make_installer(tmp_path / "b", recorder, source_root=make_sources(tmp_path / "no-mods", modules=False)).installable() is False
    missing = tmp_path / "empty"
    missing.mkdir()
    assert make_installer(tmp_path / "c", recorder, source_root=missing).installable() is False
    assert make_installer(tmp_path / "d", recorder, source_root=good, platform_name="linux").installable() is True


def test_uv_asset_names_per_platform():
    assert uv_asset("win32") == ("uv-x86_64-pc-windows-msvc.zip", "uv.exe")
    assert uv_asset("linux") == ("uv-x86_64-unknown-linux-gnu.tar.gz", "uv")
    with pytest.raises(RemoverInstallError):
        uv_asset("darwin")


def test_start_returns_false_while_installing(tmp_path):
    recorder = Recorder(create_venv=True)
    installer = make_installer(tmp_path, recorder, platform_name="linux")
    installer._progress.state = "installing"
    assert installer.start() is False
    assert installer.status()["state"] == "installing"


def test_sync_sources_refreshes_a_stale_installed_copy(tmp_path):
    source_root = make_sources(tmp_path)
    uv_path = tmp_path / "uv"
    uv_path.write_bytes(b"uv")
    installer = make_installer(tmp_path, Recorder(create_venv=True), uv_path=uv_path, source_root=source_root)
    installer.install()
    staged = installer.project_dir / "singsong"
    assert installer.sync_sources() is False

    # Simulate an install made by an older build: a missing module and an outdated one.
    (staged / "youtube.py").unlink()
    (staged / "models.py").write_text("# old", encoding="utf-8")
    pycache = staged / "__pycache__"
    pycache.mkdir()
    (pycache / "models.cpython-312.pyc").write_bytes(b"stale")
    (installer.project_dir / "run.py").write_text("# old cli", encoding="utf-8")

    assert installer.sync_sources() is True
    assert (staged / "youtube.py").read_text(encoding="utf-8") == "# module"
    assert (staged / "models.py").read_text(encoding="utf-8") == "# module"
    assert (installer.project_dir / "run.py").read_text(encoding="utf-8") == "# file"
    assert not pycache.exists()
    assert installer.sync_sources() is False
    assert (installer.project_dir / ".venv" / "Scripts" / "python.exe").is_file()


def test_sync_sources_ignores_a_missing_install(tmp_path):
    installer = make_installer(tmp_path, Recorder(create_venv=True))
    assert installer.sync_sources() is False
    assert not installer.project_dir.exists()


def test_remover_source_modules_cover_the_cli_import_closure():
    import ast

    package = Path(__file__).resolve().parent.parent / "singsong"
    known = {path.stem for path in package.glob("*.py")}
    pending = ["neural_karaoke"]
    seen = set()
    while pending:
        module = pending.pop()
        if module in seen or module not in known:
            continue
        seen.add(module)
        tree = ast.parse((package / f"{module}.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level >= 1:
                names = [node.module.split(".")[0]] if node.module else [
                    alias.name.split(".")[0] for alias in node.names
                ]
                pending.extend(names)

    shipped = {Path(name).stem for name in REMOVER_SOURCE_MODULES}
    assert seen <= shipped, f"missing from REMOVER_SOURCE_MODULES: {sorted(seen - shipped)}"


def test_sidecar_spec_bundles_every_remover_source_module():
    import ast
    import re

    spec = (Path(__file__).resolve().parent.parent / "packaging" / "singsong-server.spec").read_text(
        encoding="utf-8"
    )
    match = re.search(r"\(([^()]*\"neural_karaoke\.py\"[^()]*)\)", spec)
    assert match is not None
    assert ast.literal_eval("(" + match.group(1) + ")") == REMOVER_SOURCE_MODULES


def test_sidecar_spec_bundles_the_quickjs_runtime():
    spec = (Path(__file__).resolve().parent.parent / "packaging" / "singsong-server.spec").read_text(
        encoding="utf-8"
    )
    assert 'if (SPEC_DIR / "jsrt").is_dir():' in spec
    assert 'datas.append((str(SPEC_DIR / "jsrt"), "jsrt"))' in spec


def _llama_zip():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("llama-b13598/llama-server.exe", b"MZ-server")
        archive.writestr("llama-b13598/ggml.dll", b"dll-bytes")
    return buffer.getvalue()


def _llama_tar():
    import tarfile

    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        def add_file(name, data, mode):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = mode
            archive.addfile(info, io.BytesIO(data))

        folder = tarfile.TarInfo("llama-b13598")
        folder.type = tarfile.DIRTYPE
        archive.addfile(folder)
        add_file("llama-b13598/llama-server", b"ELF-server", 0o755)
        add_file("llama-b13598/libggml.so.1", b"SO-bytes", 0o644)
        link = tarfile.TarInfo("llama-b13598/libggml.so")
        link.type = tarfile.SYMTYPE
        link.linkname = "libggml.so.1"
        archive.addfile(link)
    return buffer.getvalue()


def _speech_download(downloads, *, llama_bytes, models):
    """Build a fake download fn for llama archive + GGUF files; returns (fn, urls)."""
    urls = []

    def download(url, destination, on_progress):
        urls.append(url)
        if url.endswith(".zip") or url.endswith(".tar.gz"):
            destination.write_bytes(llama_bytes)
        else:
            name = url.rsplit("/", 1)[-1]
            if name not in models:
                raise AssertionError(url)
            destination.write_bytes(models[name])
        on_progress(1, 1)

    return download, urls


def _patch_speech_constants(monkeypatch, *, asset, binary_name, archive_sha, models):
    from singsong import remover_install as module

    monkeypatch.setattr(module, "LLAMA_RELEASES_URL", "https://llama.test")
    monkeypatch.setattr(
        module, "llama_asset", lambda platform_name=None: (asset, binary_name, archive_sha)
    )
    entries = []
    for name, data in models.items():
        entries.append((name, len(data), hashlib.sha256(data).hexdigest()))
    monkeypatch.setattr(module, "QWEN_ASR_FILES", tuple(entries))
    # The fake popen writes a tiny model.bin into the Whisper cache.
    monkeypatch.setattr(module, "WHISPER_MODEL_BYTES", 4)


def test_llama_asset_names_per_platform():
    win = llama_asset("win32")
    assert win[0] == "llama-b13598-bin-win-vulkan-x64.zip" and win[1] == "llama-server.exe"
    assert len(win[2]) == 64
    linux = llama_asset("linux")
    assert linux[0].endswith("ubuntu-vulkan-x64.tar.gz") and linux[1] == "llama-server"
    with pytest.raises(RemoverInstallError):
        llama_asset("darwin")


def test_speech_runtime_install_downloads_llama_and_models(tmp_path, monkeypatch):
    archive = _llama_zip()
    models = {"Qwen3-ASR-1.7B-Q8_0.gguf": b"model-bytes", "mmproj-Qwen3-ASR-1.7B-Q8_0.gguf": b"mm-bytes"}
    _patch_speech_constants(
        monkeypatch,
        asset="llama-test.zip",
        binary_name="llama-server.exe",
        archive_sha=hashlib.sha256(archive).hexdigest(),
        models=models,
    )
    download, urls = _speech_download([], llama_bytes=archive, models=models)
    uv_path = tmp_path / "uv"
    uv_path.write_bytes(b"uv")
    recorder = Recorder(lines=["Installed 3 packages"], create_venv=True)
    installer = make_installer(
        tmp_path,
        recorder,
        uv_path=uv_path,
        download=download,
        platform_name="win32",
        speech_runtime=True,
    )
    assert installer.speech_runtime_ready() is False
    installer.install()

    assert installer.status()["percent"] == 99
    llama_dir = tmp_path / "data" / "tools" / "llama"
    assert (llama_dir / "llama-server.exe").read_bytes() == b"MZ-server"
    assert (llama_dir / "ggml.dll").read_bytes() == b"dll-bytes"
    model_dir = tmp_path / "data" / "models" / "qwen3-asr"
    for name, data in models.items():
        assert (model_dir / name).read_bytes() == data
    assert installer.speech_runtime_ready() is True
    assert installer.separation_model_ready() is True
    separation_calls = [cmd for cmd, _ in recorder.calls if "--prefetch-separation-model" in cmd]
    assert len(separation_calls) == 1
    assert urls[0] == "https://llama.test/llama-test.zip"
    assert urls[1].startswith("https://huggingface.co/ggml-org/Qwen3-ASR-1.7B-GGUF/resolve/")
    assert sorted(urls[1:]) == sorted(
        f"https://huggingface.co/ggml-org/Qwen3-ASR-1.7B-GGUF/resolve/3b2c29585c2180452ccb14d3b6b58127f352400d/{name}"
        for name in models
    )

    # A second install finds the runtime present and downloads nothing.
    installer._download = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("unexpected download"))
    installer.install()
    assert installer.status()["percent"] == 99


def test_speech_runtime_install_on_linux_extracts_tar_with_symlinks(tmp_path, monkeypatch):
    archive = _llama_tar()
    models = {"Qwen3-ASR-1.7B-Q8_0.gguf": b"m"}
    _patch_speech_constants(
        monkeypatch,
        asset="llama-test.tar.gz",
        binary_name="llama-server",
        archive_sha=hashlib.sha256(archive).hexdigest(),
        models=models,
    )
    download, urls = _speech_download([], llama_bytes=archive, models=models)
    uv_path = tmp_path / "uv"
    uv_path.write_bytes(b"uv")
    recorder = Recorder(lines=["Installed 3 packages"], create_venv=True)
    installer = make_installer(
        tmp_path,
        recorder,
        uv_path=uv_path,
        download=download,
        platform_name="linux",
        speech_runtime=True,
    )
    installer.install()
    llama_dir = tmp_path / "data" / "tools" / "llama"
    assert (llama_dir / "llama-server").read_bytes() == b"ELF-server"
    assert (llama_dir / "libggml.so").read_bytes() == b"SO-bytes"
    if os.name != "nt":
        assert (llama_dir / "llama-server").stat().st_mode & 0o111
    assert installer.speech_runtime_ready() is True


def test_speech_runtime_install_rejects_bad_llama_checksum(tmp_path, monkeypatch):
    archive = _llama_zip()
    models = {"Qwen3-ASR-1.7B-Q8_0.gguf": b"m"}
    _patch_speech_constants(
        monkeypatch,
        asset="llama-test.zip",
        binary_name="llama-server.exe",
        archive_sha="0" * 64,
        models=models,
    )
    download, _urls = _speech_download([], llama_bytes=archive, models=models)
    uv_path = tmp_path / "uv"
    uv_path.write_bytes(b"uv")
    recorder = Recorder(lines=["Installed 3 packages"], create_venv=True)
    installer = make_installer(
        tmp_path,
        recorder,
        uv_path=uv_path,
        download=download,
        platform_name="win32",
        speech_runtime=True,
    )
    installer.start()
    installer.wait(5)
    status = installer.status()
    assert status["state"] == "error"
    assert "llama.cpp runtime failed its checksum" in status["error"]
    assert not (tmp_path / "data" / "tools" / "llama" / "llama-server.exe").exists()


def test_speech_runtime_install_rejects_a_bad_model_checksum(tmp_path, monkeypatch):
    from singsong import remover_install as module

    archive = _llama_zip()
    name = "Qwen3-ASR-1.7B-Q8_0.gguf"
    data = b"bad-model"
    monkeypatch.setattr(module, "LLAMA_RELEASES_URL", "https://llama.test")
    monkeypatch.setattr(
        module,
        "llama_asset",
        lambda platform_name=None: ("llama-test.zip", "llama-server.exe", hashlib.sha256(archive).hexdigest()),
    )
    monkeypatch.setattr(module, "QWEN_ASR_FILES", ((name, len(data), "0" * 64),))
    download, _urls = _speech_download([], llama_bytes=archive, models={name: data})
    uv_path = tmp_path / "uv"
    uv_path.write_bytes(b"uv")
    recorder = Recorder(lines=["Installed 3 packages"], create_venv=True)
    installer = make_installer(
        tmp_path,
        recorder,
        uv_path=uv_path,
        download=download,
        platform_name="win32",
        speech_runtime=True,
    )
    installer.start()
    installer.wait(5)
    status = installer.status()
    assert status["state"] == "error"
    assert f"downloaded {name} failed its checksum" in status["error"]
    model_dir = tmp_path / "data" / "models" / "qwen3-asr"
    assert not (model_dir / name).exists()
    assert not (model_dir / (name + ".part")).exists()


def test_transcript_model_download_times_out_without_output(tmp_path, monkeypatch):
    from singsong import remover_install as module

    _patch_speech_constants(
        monkeypatch,
        asset="unused.zip",
        binary_name="llama-server.exe",
        archive_sha="0" * 64,
        models={},
    )

    class StallingProcess:
        """download_model silences its progress bar: no line ever arrives."""

        def __init__(self):
            self.killed = False
            self.stdout = self

        def __iter__(self):
            return self

        def __next__(self):
            while not self.killed:
                time.sleep(0.005)
            raise StopIteration

        def wait(self):
            return 0

        def kill(self):
            self.killed = True

    process = StallingProcess()

    class Popen:
        installer = None

        def __call__(self, cmd, **kwargs):
            return process

    monkeypatch.setattr(module, "WHISPER_DOWNLOAD_TIMEOUT_SEC", 0.08)
    installer = make_installer(tmp_path, Popen(), speech_runtime=True)
    python = installer.project_dir / ".venv" / "Scripts" / "python.exe"
    python.parent.mkdir(parents=True)
    python.write_bytes(b"")

    with pytest.raises(RemoverInstallError, match="timed out"):
        installer._ensure_whisper_model()
    assert process.killed is True


def test_speech_only_install_skips_the_venv_and_fetches_the_runtime(tmp_path, monkeypatch):
    archive = _llama_zip()
    models = {"Qwen3-ASR-1.7B-Q8_0.gguf": b"model-bytes", "mmproj-Qwen3-ASR-1.7B-Q8_0.gguf": b"mm-bytes"}
    _patch_speech_constants(
        monkeypatch,
        asset="llama-test.zip",
        binary_name="llama-server.exe",
        archive_sha=hashlib.sha256(archive).hexdigest(),
        models=models,
    )
    venv_python = tmp_path / "data" / "neural_karaoke" / ".venv" / "Scripts" / "python.exe"
    venv_python.parent.mkdir(parents=True)
    venv_python.write_bytes(b"")
    download, urls = _speech_download([], llama_bytes=archive, models=models)
    recorder = Recorder()
    installer = make_installer(
        tmp_path, recorder, download=download, platform_name="win32", speech_runtime=True
    )
    installer.install(speech_only=True)

    assert [cmd for cmd, _ in recorder.calls if "--project" in cmd] == []
    assert any("download_model" in " ".join(cmd) for cmd, _ in recorder.calls)
    assert installer.status()["percent"] == 99
    assert installer.speech_runtime_ready() is True
    assert urls


def test_install_meter_maps_phase_weights_onto_percent(tmp_path):
    installer = make_installer(tmp_path, Recorder())
    installer._start_meter({"env": 100.0, "speech": 300.0})
    installer._begin_phase(100.0, "Preparing files…")
    installer._phase_progress(0.5)
    assert installer.status()["percent"] == 12  # 99 * 50 / 400
    installer._finish_phase()
    assert installer.status()["percent"] == 24  # 99 * 100 / 400

    installer._begin_phase(300.0, "Downloading speech model…")
    installer._phase_progress(0.5, "Downloading speech model…")
    assert installer.status()["percent"] == 61  # 99 * 250 / 400
    installer._phase_progress(0.2)  # the fraction never regresses inside a phase
    assert installer.status()["percent"] == 61
    installer._finish_phase()
    assert installer.status()["percent"] == 98  # capped until "Finishing…"


def test_download_progress_uses_the_expected_size_over_the_child_total(tmp_path):
    installer = make_installer(tmp_path, Recorder())
    installer._start_meter({"transcript": 100.0})
    installer._begin_phase(100.0, "Downloading transcript model…")
    # Hugging Face's aggregated bar starts at the small config-file totals (100 here); the
    # model itself is 400 bytes, so the expected size must be the denominator.
    installer._handle_download_progress('@@download {"done": 50, "total": 100}', total_bytes=400)
    assert installer.status()["percent"] == 12  # 99 * 0.125
    installer._handle_download_progress('@@download {"done": 300, "total": 400}', total_bytes=400)
    assert installer.status()["percent"] == 74  # 99 * 0.75


def test_download_progress_lines_drive_the_phase_fraction(tmp_path):
    lines = [
        '@@download {"done": 250, "total": 1000}',
        '@@download {"done": 900, "total": 1000}',
        '@@download {"done": 100, "total": 1000}',  # a second bar; the bar never regresses
        "done",
    ]

    class Process:
        stdout = lines
        returncode = 0

        def wait(self):
            return 0

        def kill(self):
            pass

    models = tmp_path / "data" / "models"

    def popen(cmd, **kwargs):
        models.mkdir(parents=True, exist_ok=True)
        (models / "vocals_mel_band_roformer.ckpt").write_bytes(b"ckpt")
        (models / "vocals_mel_band_roformer.yaml").write_bytes(b"yaml")
        return Process()

    installer = make_installer(tmp_path, popen, speech_runtime=True)
    python = installer.project_dir / ".venv" / "Scripts" / "python.exe"
    python.parent.mkdir(parents=True)
    python.write_bytes(b"")
    installer._start_meter({"separation": 100.0})
    installer._begin_phase(100.0, "Downloading separation model…")

    installer._ensure_separation_model()

    assert installer.status()["percent"] == 89  # 99 * 0.9
    assert installer.status()["stage"] == "Downloading separation model…"


def test_download_progress_lines_stay_out_of_error_details(tmp_path):
    class Process:
        stdout = ['@@download {"done": 1, "total": 2}', "boom: network down"]
        returncode = 1

        def wait(self):
            return 1

        def kill(self):
            pass

    installer = make_installer(tmp_path, lambda cmd, **kwargs: Process(), speech_runtime=True)
    python = installer.project_dir / ".venv" / "Scripts" / "python.exe"
    python.parent.mkdir(parents=True)
    python.write_bytes(b"")

    with pytest.raises(RemoverInstallError) as excinfo:
        installer._ensure_separation_model()
    message = str(excinfo.value)
    assert "boom: network down" in message
    assert "@@download" not in message


def test_uv_sync_moves_the_bar_while_uv_is_silent(tmp_path):
    class SilentProcess:
        returncode = 0
        stdout = None

        def __init__(self):
            self.stdout = self

        def __iter__(self):
            return self

        def __next__(self):
            time.sleep(2.4)
            raise StopIteration

        def wait(self):
            return 0

        def kill(self):
            pass

    uv_path = tmp_path / "uv"
    uv_path.write_bytes(b"uv")
    installer = make_installer(
        tmp_path, lambda cmd, **kwargs: SilentProcess(), uv_path=uv_path
    )
    installer._start_meter({"env": 100.0})
    installer._begin_phase(100.0, "Preparing files…")
    installer._phase_progress(0.04, "Installing packages…")
    before = installer.status()["percent"]
    seen = []
    original = installer._phase_progress

    def spy(fraction, stage=None):
        original(fraction, stage)
        seen.append(installer.status()["percent"])

    installer._phase_progress = spy
    installer._uv_sync(uv_path)
    after = installer.status()["percent"]
    assert before == 3  # 99 * 0.04
    assert max(seen[:-1]) > before  # the ticker moved the bar while uv printed nothing
    assert after == 97  # 99 * 0.98 "Verifying…" after uv finished
    assert installer.status()["stage"] == "Verifying…"


def test_separation_model_download_runs_through_the_remover_cli(tmp_path, monkeypatch):
    recorder = Recorder()
    installer = make_installer(tmp_path, recorder, speech_runtime=True)
    python = installer.project_dir / ".venv" / "Scripts" / "python.exe"
    python.parent.mkdir(parents=True)
    python.write_bytes(b"")
    monkeypatch.setenv("PYTHONPATH", "/elsewhere")

    assert installer.separation_model_ready() is False
    installer._ensure_separation_model()

    assert len(recorder.calls) == 1
    cmd, kwargs = recorder.calls[0]
    assert cmd == [
        str(python),
        str(installer.project_dir / "run.py"),
        "--prefetch-separation-model",
        "--models-dir",
        str(tmp_path / "data" / "models"),
    ]
    assert kwargs["cwd"] == str(installer.project_dir)
    assert "PYTHONPATH" not in kwargs["env"]
    assert kwargs["env"]["PYTHONIOENCODING"] == "utf-8"
    assert installer.separation_model_ready() is True
    assert installer.status()["stage"] == "Downloading separation model…"

    # A cached separation model spawns nothing.
    installer._ensure_separation_model()
    assert len(recorder.calls) == 1


def test_separation_model_download_failure_is_reported(tmp_path):
    recorder = Recorder(lines=["error: no space left"], returncode=1)
    installer = make_installer(tmp_path, recorder, speech_runtime=True)
    python = installer.project_dir / ".venv" / "Scripts" / "python.exe"
    python.parent.mkdir(parents=True)
    python.write_bytes(b"")

    with pytest.raises(
        RemoverInstallError,
        match=r"could not download the separation model \(1\): error: no space left",
    ):
        installer._ensure_separation_model()


def test_speech_runtime_install_skips_the_separation_download_when_cached(tmp_path, monkeypatch):
    archive = _llama_zip()
    models = {"Qwen3-ASR-1.7B-Q8_0.gguf": b"model-bytes", "mmproj-Qwen3-ASR-1.7B-Q8_0.gguf": b"mm-bytes"}
    _patch_speech_constants(
        monkeypatch,
        asset="llama-test.zip",
        binary_name="llama-server.exe",
        archive_sha=hashlib.sha256(archive).hexdigest(),
        models=models,
    )
    download, _urls = _speech_download([], llama_bytes=archive, models=models)
    uv_path = tmp_path / "uv"
    uv_path.write_bytes(b"uv")
    recorder = Recorder(lines=["Installed 3 packages"], create_venv=True)
    installer = make_installer(
        tmp_path, recorder, uv_path=uv_path, download=download, speech_runtime=True
    )
    model_dir = tmp_path / "data" / "models"
    model_dir.mkdir(parents=True)
    (model_dir / "UVR-MDX-NET-Voc_FT.onnx").write_bytes(b"onnx-weights")

    installer.install()

    assert installer.separation_model_ready() is True
    assert not [cmd for cmd, _ in recorder.calls if "--prefetch-separation-model" in cmd]


def test_start_speech_only_runs_in_background_and_calls_back(tmp_path, monkeypatch):
    archive = _llama_zip()
    models = {"Qwen3-ASR-1.7B-Q8_0.gguf": b"model-bytes", "mmproj-Qwen3-ASR-1.7B-Q8_0.gguf": b"mm-bytes"}
    _patch_speech_constants(
        monkeypatch,
        asset="llama-test.zip",
        binary_name="llama-server.exe",
        archive_sha=hashlib.sha256(archive).hexdigest(),
        models=models,
    )
    venv_python = tmp_path / "data" / "neural_karaoke" / ".venv" / "Scripts" / "python.exe"
    venv_python.parent.mkdir(parents=True)
    venv_python.write_bytes(b"")
    download, _urls = _speech_download([], llama_bytes=archive, models=models)
    recorder = Recorder()
    installer = make_installer(
        tmp_path, recorder, download=download, platform_name="win32", speech_runtime=True
    )
    done = []
    assert installer.start(on_done=lambda: done.append(True), speech_only=True) is True
    installer.wait(5)

    assert done == [True]
    assert installer.status()["state"] == "done"
    assert [cmd for cmd, _ in recorder.calls if "--project" in cmd] == []
    assert installer.speech_runtime_ready() is True
