from pathlib import Path

from PyInstaller.utils.hooks import collect_all

# PyInstaller resolves relative spec paths against the spec's own directory, not the cwd.
SPEC_DIR = Path(SPECPATH)
ROOT = SPEC_DIR.parent

datas = [
    (str(ROOT / "singsong" / "web"), "singsong/web"),
    (str(ROOT / "cast" / "receiver"), "cast/receiver"),
]
if (SPEC_DIR / "ffmpeg").is_dir():
    datas.append((str(SPEC_DIR / "ffmpeg"), "ffmpeg"))

binaries = []
hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
]
for package in ("yt_dlp", "librosa", "audio_offset_finder", "segno", "yaml"):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

a = Analysis(
    [str(SPEC_DIR / "server_entry.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="singsong-server",
    console=True,
)
coll = COLLECT(exe, a.binaries, a.datas, name="singsong-server")
