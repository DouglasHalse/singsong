import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files

# PyInstaller resolves relative spec paths against the spec's own directory, not the cwd.
SPEC_DIR = Path(SPECPATH)
ROOT = SPEC_DIR.parent

datas = [
    (str(ROOT / "singsong" / "web"), "singsong/web"),
    (str(ROOT / "cast" / "receiver"), "cast/receiver"),
]
# The vocal remover project the app installs on demand (run.py + locked env + the singsong
# modules its CLI imports); the sidecar itself never loads torch.
remover_project = ROOT / "neural_karaoke"
if (remover_project / "run.py").is_file():
    for name in ("run.py", "pyproject.toml", "uv.lock"):
        datas.append((str(remover_project / name), "remover_src/neural_karaoke"))
    for name in (
        "__init__.py",
        "models.py",
        "quality.py",
        "vocal_detect.py",
        "neural_karaoke.py",
        "neural_sync.py",
        "web_lyrics.py",
        "youtube.py",
    ):
        datas.append((str(ROOT / "singsong" / name), "remover_src/singsong"))
if (SPEC_DIR / "ffmpeg").is_dir():
    datas.append((str(SPEC_DIR / "ffmpeg"), "ffmpeg"))
# QuickJS for yt-dlp's YouTube JS challenge solver (`singsong/youtube.py`).
if (SPEC_DIR / "jsrt").is_dir():
    datas.append((str(SPEC_DIR / "jsrt"), "jsrt"))

binaries = []
hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
]
for package in (
    "yt_dlp",
    "librosa",
    "audio_offset_finder",
    "segno",
    "yaml",
    "faster_whisper",
    "ctranslate2",
    "tokenizers",
    "huggingface_hub",
):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

# Windows microphone monitor: sounddevice is imported lazily and loads PortAudio with ctypes
# from the _sounddevice_data package, so neither is discovered by the import graph.
if sys.platform == "win32":
    datas += collect_data_files("_sounddevice_data")
    hiddenimports += ["sounddevice", "_sounddevice", "_sounddevice_data"]

a = Analysis(
    [str(SPEC_DIR / "server_entry.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    # faster-whisper imports onnxruntime only for its optional VAD filter (Silero VAD treats
    # singing as non-speech, so the vocal check leaves it off) and PyAV only for file decoding
    # (ffmpeg does that here); hf_xet is an optional Hugging Face download accelerator that
    # falls back to plain HTTPS in the frozen app. Excluding all three saves ~140 MB.
    excludes=["onnxruntime", "av", "hf_xet"],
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
