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
