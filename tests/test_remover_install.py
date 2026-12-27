import hashlib
import io
import zipfile
from pathlib import Path

import pytest

from singsong.backing_remover import REMOVER_SOURCE_MODULES, runtime_remover_dir
from singsong.remover_install import RemoverInstallError, RemoverInstaller, uv_asset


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
