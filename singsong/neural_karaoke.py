"""Neural karaoke: vocal removal, vocal transcription and LLM lyric prediction.

Backing and lyrics generator for the "Vocal remover" backing mode (singsong/backing_remover.py).
For a queued song that has no usable instrumental, generate both:

1. separate the downloaded audio into vocals and instrumental with a neural
   source-separation model (audio-separator: Mel-Band RoFormer on CUDA, public
   MDX-Net ONNX on CPU / small GPUs);
2. transcribe the isolated vocal stem with faster-whisper (word timestamps,
   silence gating on the vocal stem against Whisper's stock hallucinations);
3. repair the transcript with an OpenAI-compatible LLM ("text prediction"),
   keeping the Whisper line timings, and emit a line-synced LyricsDoc + LRC.

Heavy dependencies (torch, audio-separator, numpy) are imported lazily inside the
backends so this module stays importable in the app's sidecar environment; the CLI
runs from the project's own uv environment (`neural_karaoke/`).
"""

from __future__ import annotations

import argparse
import ctypes
import gc
import glob
import importlib
import json
import logging
import os
import re
import site
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Literal, Protocol, Sequence

import httpx
from pydantic import BaseModel

from .models import LyricLine, LyricsDoc
from .quality import decide_quality, sanitize_lyrics
from .vocal_detect import SAMPLE_RATE, _ensure_av_importable, decode_audio_16k

logger = logging.getLogger(__name__)

LYRICS_SOURCE = "neural-karaoke"
PROGRESS_PREFIX = "@@progress "

# Mel-Band RoFormer (Kimberley Jensen, weights MIT) scores vocals SDR 12.6 in
# audio-separator's model list. It is a PyTorch model and wants a real GPU; small
# GPUs and CPUs fall back to the public MDX-Net ONNX model (vocals SDR 10.2),
# which runs with onnxruntime on CPU in well under real time.
ROFORMER_MODEL = "vocals_mel_band_roformer.ckpt"
MDX_MODEL = "UVR-MDX-NET-Voc_FT.onnx"
ROFORMER_MIN_VRAM_MB = 4096

WHISPER_CUDA_MODEL = "large-v3-turbo"
WHISPER_CPU_MODEL = "large-v3-turbo"
WHISPER_CUDA_COMPUTE_TYPE = "int8_float16"
WHISPER_CPU_COMPUTE_TYPE = "int8"
WHISPER_BEAM_SIZE = 5

# Silence gate for Whisper on the isolated vocal stem: frames quieter than both
# an absolute floor and 40 dB below the stem's loud (95th percentile) level are
# instrumental gaps. Whisper hallucinates stock sentences over such gaps.
VOICE_WINDOW_SEC = 0.05
VOICE_FLOOR_DB = -50.0
VOICE_RELATIVE_FLOOR_DB = 40.0

DeviceKind = Literal["cuda", "cpu"]

_BRACKET_ONLY_RE = re.compile(r"^[\[(].*[\])]$")
_NOISE_MARKERS = frozenset(
    {
        "music",
        "applause",
        "laughter",
        "silence",
        "instrumental",
        "singing",
        "inaudible",
        "noise",
        "background noise",
    }
)
# Whisper's stock phrases over music: only phrases that are never plausible
# lyrics. Short plausible lyric lines ("Thank you", "The end", "Goodbye") stay.
_STOCK_LINE_RE = re.compile(
    r"^(?:"
    r"thank(?:s| you)(?: (?:so much|very much))? for watching[.!]?"
    r"|please subscribe.*|like and subscribe.*|subscribe to .*"
    r"|the end of (?:the )?(?:video|song)[.!]?"
    r"|transcri(?:bed|ption) by.*|subtitles? by.*|amara\.org.*"
    r")$",
    re.IGNORECASE,
)
_SENTENCE_END_RE = re.compile(r"[.!?\u2026][\"'\u201d\u2019)\]]*$")
_FENCE_RE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL | re.IGNORECASE)


# ---------------------------------------------------------------------------
# Device and model plan
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DeviceInfo:
    kind: DeviceKind
    name: str
    vram_mb: int | None = None


@dataclass(frozen=True)
class ModelPlan:
    separation_model: str
    whisper_model: str
    whisper_compute_type: str


def probe_device() -> DeviceInfo:
    """Choose the inference device: CUDA when PyTorch can run on a GPU, else CPU."""
    try:
        import torch
    except Exception:
        return DeviceInfo(kind="cpu", name="cpu")
    try:
        if torch.cuda.is_available():
            props = torch.cuda.get_device_properties(0)
            capability = tuple(torch.cuda.get_device_capability(0))
            arch_list = tuple(torch.cuda.get_arch_list())
            if arch_list and not arch_list_supports(arch_list, capability):
                logger.warning(
                    "GPU %s has compute capability %s.%s but this PyTorch build only has kernels "
                    "for %s; using CPU",
                    props.name,
                    capability[0],
                    capability[1],
                    ", ".join(arch_list),
                )
                return DeviceInfo(kind="cpu", name="cpu")
            return DeviceInfo(
                kind="cuda",
                name=str(props.name),
                vram_mb=int(props.total_memory // (1024 * 1024)),
            )
    except Exception:
        logger.warning("CUDA probe failed; falling back to CPU", exc_info=True)
    return DeviceInfo(kind="cpu", name="cpu")


_ARCH_ENTRY_RE = re.compile(r"^(sm|compute)_(\d+)$")


def arch_list_supports(arch_list: Sequence[str], capability: tuple[int, int]) -> bool:
    """Whether a PyTorch build's compiled architectures cover a device capability."""
    want_major, want_minor = capability
    for entry in arch_list:
        match = _ARCH_ENTRY_RE.match(str(entry))
        if match is None:
            continue
        kind, digits = match.groups()
        if len(digits) < 2:
            continue
        major, minor = int(digits[:-1]), int(digits[-1])
        if kind == "sm" and major == want_major and minor <= want_minor:
            return True
        if kind == "compute" and (major, minor) <= (want_major, want_minor):
            return True
    return False


def nvidia_compute_capability() -> str | None:
    """Compute capability of GPU 0 from nvidia-smi (queries the driver, no CUDA init)."""
    try:
        completed = subprocess.run(
            ["nvidia-smi", "--query-gpu=compute_cap", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    lines = [line.strip() for line in completed.stdout.splitlines() if line.strip()]
    if not lines or not re.match(r"^\d+\.\d+$", lines[0]):
        return None
    return lines[0]


def cuda_kernels_available() -> bool:
    """True when PyTorch can execute on the visible CUDA GPU.

    Old GPUs (e.g. Maxwell, CC 5.0) have no kernels in current CUDA 13 PyTorch builds and
    every CUDA op fails with "no kernel image is available". Checked against the build's
    architecture list before CUDA is initialized, so the caller can hide the GPU from
    audio-separator (`CUDA_VISIBLE_DEVICES=-1`) and run cleanly on CPU instead.
    """
    try:
        import torch
    except Exception:
        return False
    try:
        arch_list = tuple(torch.cuda.get_arch_list())
    except Exception:
        return False
    if not arch_list:
        return False
    capability = nvidia_compute_capability()
    if capability is None:
        return True  # unknown; let probe_device ask torch
    major, minor = (int(part) for part in capability.split(".", 1))
    return arch_list_supports(arch_list, (major, minor))


def engine_for_model(model_filename: str) -> str:
    lowered = model_filename.lower()
    if lowered.endswith(".ckpt"):
        return "roformer"
    if lowered.endswith(".onnx"):
        return "mdx"
    if lowered.endswith((".yaml", ".yml")):
        return "demucs"
    return "unknown"


def select_plan(
    device: DeviceInfo,
    *,
    separation_model: str | None = None,
    whisper_model: str | None = None,
    whisper_compute_type: str | None = None,
) -> ModelPlan:
    """Pick the separation and transcription models for the device tier."""
    if separation_model:
        chosen_separation = separation_model
    elif device.kind == "cuda" and (device.vram_mb is None or device.vram_mb >= ROFORMER_MIN_VRAM_MB):
        chosen_separation = ROFORMER_MODEL
    else:
        chosen_separation = MDX_MODEL

    if whisper_model:
        chosen_whisper = whisper_model
    else:
        chosen_whisper = WHISPER_CUDA_MODEL if device.kind == "cuda" else WHISPER_CPU_MODEL

    if whisper_compute_type:
        chosen_compute = whisper_compute_type
    else:
        chosen_compute = WHISPER_CUDA_COMPUTE_TYPE if device.kind == "cuda" else WHISPER_CPU_COMPUTE_TYPE

    return ModelPlan(
        separation_model=chosen_separation,
        whisper_model=chosen_whisper,
        whisper_compute_type=chosen_compute,
    )


# ---------------------------------------------------------------------------
# Vocals / instrumental separation
# ---------------------------------------------------------------------------


class StemError(RuntimeError):
    pass


@dataclass(frozen=True)
class Stems:
    vocals: Path
    instrumental: Path
    model: str
    seconds: float


class StemSeparator(Protocol):
    def separate(
        self,
        wav_path: Path,
        output_dir: Path,
        *,
        model: str,
        device: DeviceInfo,
        on_progress: Callable[[float], None] | None = None,
    ) -> Stems: ...


def progress_iterator(callback: Callable[[float], None], iterable: Any) -> Any:
    """Yield an iterable's items and report cumulative progress 0..1 after each one."""
    if iterable is None:
        return iter(())
    if not hasattr(iterable, "__len__"):
        return iter(iterable)
    total = len(iterable)

    def generator() -> Any:
        for index, value in enumerate(iterable, 1):
            yield value
            if total:
                callback(min(1.0, index / total))

    return generator()


def _progress_tqdm(callback: Callable[[float], None]) -> Callable[..., Any]:
    """Stand-in for audio-separator's module-level tqdm: same iteration, no bar, progress out."""

    def reporting_tqdm(iterable: Any = None, *args: Any, **kwargs: Any) -> Any:
        return progress_iterator(callback, iterable)

    return reporting_tqdm


def _map_stem_outputs(paths: Sequence[Path]) -> dict[str, Path]:
    mapped: dict[str, Path] = {}
    for path in paths:
        name = Path(path).name.lower()
        if "vocal" in name:
            mapped["vocals"] = Path(path)
        elif "instrument" in name or "accompaniment" in name or "other" in name:
            mapped["instrumental"] = Path(path)
    if set(mapped) != {"vocals", "instrumental"}:
        raise StemError(f"unexpected separator outputs: {[Path(p).name for p in paths]}")
    return mapped


class AudioSeparatorBackend:
    """audio-separator (MIT) wrapper: one model load per call, two stem files back."""

    def __init__(self, models_dir: Path) -> None:
        self.models_dir = Path(models_dir)

    def separate(
        self,
        wav_path: Path,
        output_dir: Path,
        *,
        model: str,
        device: DeviceInfo,
        on_progress: Callable[[float], None] | None = None,
    ) -> Stems:
        os.environ.setdefault("TQDM_DISABLE", "1")
        from audio_separator.separator import Separator

        if device.kind == "cpu":
            try:
                import torch

                if torch.cuda.is_available():
                    logger.warning(
                        "audio-separator selects CUDA from the installed PyTorch; "
                        "set CUDA_VISIBLE_DEVICES=-1 before torch loads to force CPU"
                    )
            except Exception:
                pass

        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        self.models_dir.mkdir(parents=True, exist_ok=True)
        separator = Separator(
            log_level=logging.WARNING,
            model_file_dir=str(self.models_dir),
            output_dir=str(output_dir),
            output_format="WAV",
        )
        separator.load_model(model_filename=model)
        # audio-separator has no progress API; its chunk loops iterate module-level
        # `tqdm(...)`, so swap those in for this call to stream chunk progress.
        restore: list[tuple[Any, Any]] = []
        if on_progress is not None:
            replacement = _progress_tqdm(on_progress)
            for module_name in (
                "audio_separator.separator.architectures.mdxc_separator",
                "audio_separator.separator.architectures.mdx_separator",
            ):
                try:
                    module = importlib.import_module(module_name)
                    restore.append((module, module.tqdm))
                    module.tqdm = replacement
                except Exception:
                    continue
        started = time.monotonic()
        try:
            outputs = separator.separate(
                str(wav_path),
                custom_output_names={
                    "Vocals": "vocals",
                    "Instrumental": "instrumental",
                    "Other": "instrumental",
                },
            )
        finally:
            for module, original in restore:
                module.tqdm = original
        seconds = time.monotonic() - started
        # audio-separator returns file names relative to its output directory.
        mapped = _map_stem_outputs(
            [Path(p) if Path(p).is_absolute() else output_dir / p for p in outputs]
        )
        return Stems(
            vocals=mapped["vocals"],
            instrumental=mapped["instrumental"],
            model=model,
            seconds=seconds,
        )


# ---------------------------------------------------------------------------
# Vocal transcription
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TranscribedWord:
    text: str
    start_sec: float
    end_sec: float
    probability: float | None = None


@dataclass(frozen=True)
class Transcription:
    words: list[TranscribedWord]
    language: str | None
    language_probability: float | None
    seconds: float
    model: str
    device: str


class VocalTranscriber(Protocol):
    def transcribe(
        self,
        audio_path: Path,
        *,
        model: str,
        compute_type: str,
        device: DeviceInfo,
        language: str | None,
        on_progress: Callable[[float], None] | None = None,
    ) -> Transcription: ...


_DLL_HANDLES: list[Any] = []


def _ensure_cuda_libraries() -> None:
    """Expose pip-installed CUDA 12 cuBLAS/cuDNN libraries to CTranslate2.

    CTranslate2 needs CUDA 12 libraries, which the `nvidia-cublas-cu12` /
    `nvidia-cudnn-cu12` wheels install inside site-packages where the loader does
    not look by default (PyTorch's cu13 wheels do not satisfy it).
    """
    bases: list[str] = []
    for getter in (site.getsitepackages, lambda: [site.getusersitepackages()]):
        try:
            bases.extend(getter())
        except Exception:
            pass
    for base in bases:
        if sys.platform == "win32":
            for directory in glob.glob(os.path.join(base, "nvidia", "*", "bin")):
                if directory not in os.environ.get("PATH", ""):
                    os.environ["PATH"] = directory + os.pathsep + os.environ.get("PATH", "")
                try:
                    _DLL_HANDLES.append(os.add_dll_directory(directory))
                except OSError:
                    pass
        else:
            for directory in glob.glob(os.path.join(base, "nvidia", "*", "lib")):
                for library in glob.glob(os.path.join(directory, "libcublas*.so*")) + glob.glob(
                    os.path.join(directory, "libcudnn*.so*")
                ):
                    try:
                        ctypes.CDLL(library, mode=ctypes.RTLD_GLOBAL)
                    except OSError:
                        pass


class WhisperTranscriber:
    """faster-whisper on the isolated vocal stem with word timestamps."""

    def __init__(self, models_dir: Path) -> None:
        self.models_dir = Path(models_dir)
        self._models: dict[tuple[str, str, str], Any] = {}

    def _load(self, model: str, compute_type: str, device: DeviceInfo) -> Any:
        key = (model, compute_type, device.kind)
        if key in self._models:
            return self._models[key]
        _ensure_av_importable()
        if device.kind == "cuda":
            _ensure_cuda_libraries()
        from faster_whisper import WhisperModel

        self.models_dir.mkdir(parents=True, exist_ok=True)
        kwargs: dict[str, Any] = {
            "device": device.kind,
            "compute_type": compute_type,
            "download_root": str(self.models_dir),
        }
        started = time.monotonic()
        try:
            loaded = WhisperModel(model, local_files_only=True, **kwargs)
        except Exception:
            logger.info("whisper model %s not cached under %s; downloading", model, self.models_dir)
            loaded = WhisperModel(model, **kwargs)
        logger.info("whisper model %s ready in %.1fs", model, time.monotonic() - started)
        self._models[key] = loaded
        return loaded

    def transcribe(
        self,
        audio_path: Path,
        *,
        model: str,
        compute_type: str,
        device: DeviceInfo,
        language: str | None,
        on_progress: Callable[[float], None] | None = None,
    ) -> Transcription:
        loaded = self._load(model, compute_type, device)
        samples = decode_audio_16k(Path(audio_path))
        audio_seconds = len(samples) / float(SAMPLE_RATE) if len(samples) else 0.0
        started = time.monotonic()
        segments, info = loaded.transcribe(
            samples,
            language=language,
            beam_size=WHISPER_BEAM_SIZE,
            word_timestamps=True,
            # Silero VAD classifies singing as non-speech and drops whole vocal
            # lines; the vocal-stem silence gate in build_lyric_lines handles gaps.
            vad_filter=False,
            condition_on_previous_text=False,
            temperature=0.0,
        )
        words: list[TranscribedWord] = []
        for segment in segments:
            for word in segment.words or []:
                words.append(
                    TranscribedWord(
                        text=str(word.word).strip(),
                        start_sec=float(word.start),
                        end_sec=float(word.end),
                        probability=float(word.probability) if word.probability is not None else None,
                    )
                )
            if on_progress is not None and audio_seconds > 0:
                try:
                    on_progress(min(1.0, max(0.0, float(segment.end) / audio_seconds)))
                except Exception:
                    pass
        return Transcription(
            words=words,
            language=getattr(info, "language", None),
            language_probability=(
                float(info.language_probability)
                if getattr(info, "language_probability", None) is not None
                else None
            ),
            seconds=time.monotonic() - started,
            model=model,
            device=device.kind,
        )

    def release(self) -> None:
        self._models.clear()


def release_cuda_memory() -> None:
    """Return freed model memory to the driver so another local model can use the GPU."""
    gc.collect()
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            torch.cuda.ipc_collect()
    except Exception:
        pass


class VocalActivity:
    """Is there isolated-vocal signal in a time range? Gates Whisper hallucinations."""

    def __init__(self, frame_db: Sequence[float], window_sec: float, threshold_db: float) -> None:
        self.frame_db = list(frame_db)
        self.window_sec = window_sec
        self.threshold_db = threshold_db

    @classmethod
    def from_samples(
        cls,
        samples: Any,
        *,
        window_sec: float = VOICE_WINDOW_SEC,
        sample_rate: int = SAMPLE_RATE,
    ) -> "VocalActivity":
        import numpy as np

        frame = max(1, int(sample_rate * window_sec))
        count = len(samples) // frame
        if count == 0:
            return cls([], window_sec, VOICE_FLOOR_DB)
        frames = np.asarray(samples[: count * frame], dtype=np.float32).reshape(count, frame)
        rms = np.sqrt(np.mean(frames * frames, axis=1))
        db = 20.0 * np.log10(np.maximum(rms, 1e-9))
        loud = float(np.percentile(db, 95))
        threshold = max(VOICE_FLOOR_DB, loud - VOICE_RELATIVE_FLOOR_DB)
        return cls(db.tolist(), window_sec, threshold)

    def is_voiced(self, start_sec: float, end_sec: float) -> bool:
        if not self.frame_db:
            return True
        first = max(0, int(start_sec / self.window_sec))
        if first >= len(self.frame_db):
            return False
        last = min(len(self.frame_db), max(first + 1, int(end_sec / self.window_sec) + 1))
        return max(self.frame_db[first:last]) >= self.threshold_db


def vocal_activity_from_file(path: Path) -> VocalActivity:
    return VocalActivity.from_samples(decode_audio_16k(Path(path)))


# ---------------------------------------------------------------------------
# Transcript -> timed lyric lines
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LinePolicy:
    gap_sec: float = 0.8
    max_words: int = 14
    max_line_sec: float = 9.0
    min_word_probability: float | None = None


def _clean_word_text(raw: str) -> str:
    return " ".join(str(raw).replace("\u266a", " ").replace("\u266b", " ").split())


def is_noise_line(text: str) -> bool:
    cleaned = _clean_word_text(text)
    if not cleaned:
        return True
    if not re.search(r"[^\W_]", cleaned, re.UNICODE):
        return True
    if _BRACKET_ONLY_RE.match(cleaned) and cleaned[1:-1].strip().lower() in _NOISE_MARKERS:
        return True
    if _STOCK_LINE_RE.match(cleaned):
        return True
    return False


def select_words(
    words: Sequence[TranscribedWord],
    *,
    is_voiced: Callable[[float, float], bool] | None = None,
    policy: LinePolicy = LinePolicy(),
) -> list[TranscribedWord]:
    """Drop empty, out-of-order, low-confidence and unvoiced words.

    Word indexes handed to the LLM predictor index this list, and predicted lines
    map their timings back through it.
    """
    usable: list[TranscribedWord] = []
    previous_start = -1.0
    for word in words:
        text = _clean_word_text(word.text)
        if not text:
            continue
        start = max(0.0, float(word.start_sec))
        end = max(start, float(word.end_sec))
        if start < previous_start - 1e-3:
            continue
        if (
            policy.min_word_probability is not None
            and word.probability is not None
            and word.probability < policy.min_word_probability
        ):
            continue
        if is_voiced is not None and not is_voiced(start, end):
            continue
        usable.append(TranscribedWord(text=text, start_sec=start, end_sec=end, probability=word.probability))
        previous_start = start
    return usable


def group_words_into_lines(
    usable: Sequence[TranscribedWord], *, policy: LinePolicy = LinePolicy()
) -> list[LyricLine]:
    """Heuristic line grouping: breaks on pauses, sentence punctuation or length caps."""
    lines: list[LyricLine] = []

    def emit(group: list[TranscribedWord]) -> None:
        text = " ".join(item.text for item in group).strip()
        if not text or is_noise_line(text):
            return
        lines.append(
            LyricLine(
                start_sec=round(group[0].start_sec, 3),
                end_sec=round(group[-1].end_sec, 3),
                text=text,
            )
        )

    current: list[TranscribedWord] = []
    for word in usable:
        if current:
            gap = word.start_sec - current[-1].end_sec
            span = word.end_sec - current[0].start_sec
            if gap >= policy.gap_sec or len(current) >= policy.max_words or span > policy.max_line_sec:
                emit(current)
                current = []
        current.append(word)
        if _SENTENCE_END_RE.search(word.text):
            emit(current)
            current = []
    if current:
        emit(current)

    for line, following in zip(lines, lines[1:]):
        if line.end_sec is not None and line.end_sec > following.start_sec:
            line.end_sec = following.start_sec
    return lines


def build_lyric_lines(
    words: Sequence[TranscribedWord],
    *,
    is_voiced: Callable[[float, float], bool] | None = None,
    policy: LinePolicy = LinePolicy(),
) -> list[LyricLine]:
    """Filter words and group them into timed lyric lines (raw transcript / LLM fallback)."""
    usable = select_words(words, is_voiced=is_voiced, policy=policy)
    return group_words_into_lines(usable, policy=policy)


def build_lyrics_doc(lines: Sequence[LyricLine], duration_sec: float | None) -> LyricsDoc | None:
    if not lines:
        return None
    return LyricsDoc(
        source=LYRICS_SOURCE,
        synced=True,
        lines=list(lines),
        duration_sec=round(float(duration_sec), 3) if duration_sec else None,
        timing="line",
    )


def render_lrc(doc: LyricsDoc) -> str:
    rows: list[str] = []
    for line in doc.lines:
        total_cs = int(round(max(0.0, float(line.start_sec)) * 100))
        minutes, rest = divmod(total_cs, 6000)
        seconds, centis = divmod(rest, 100)
        rows.append(f"[{minutes:02d}:{seconds:02d}.{centis:02d}]{line.text}")
    return "\n".join(rows) + ("\n" if rows else "")


# ---------------------------------------------------------------------------
# Text prediction (LLM segmentation + correction of the word-timed transcript)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PredictedLine:
    first_word: int
    last_word: int
    text: str


@dataclass(frozen=True)
class PredictionOutcome:
    lines: list[PredictedLine]
    applied: bool
    model: str | None = None
    seconds: float = 0.0
    changed_lines: int = 0
    error: str | None = None


class LyricPredictor(Protocol):
    def predict(
        self, words: Sequence[TranscribedWord], *, artist: str, title: str, language: str | None
    ) -> PredictionOutcome: ...


PREDICTION_SYSTEM_PROMPT = (
    "You turn a word-level automatic speech-recognition transcript of a sung song into clean karaoke lyric lines.\n"
    "The input is a JSON object with the artist, the title, the sung language and an array of words in song order; "
    "each word has its index and the raw recognized text.\n"
    "Group the words into lyric lines: one entry per sung line, using the song's natural phrasing (split at phrase "
    "ends, not mid-phrase), covering every word index exactly once, in order, with no gaps or overlaps.\n"
    "For each line give the corrected lyric text: fix misheard or misspelled words, restore contractions and standard "
    "spelling, capitalise and punctuate normally, predict the words that fit the context where the transcript is "
    "garbled, and keep repeated choruses consistent.\n"
    "Never translate, never drop words or lines, never invent new lines. Never add commentary.\n"
    'Return only JSON: {"lines": [{"first": <first word index>, "last": <last word index>, "text": "..."}, ...]}.'
)

PREDICTION_WORD_BATCH = 300
PREDICTION_MAX_TOKENS_PER_WORD = 8
PREDICTION_MAX_TOKENS_BASE = 128


def parse_predicted_lines(content: str, *, word_count: int) -> list[PredictedLine]:
    text = (content or "").strip()
    fenced = _FENCE_RE.match(text)
    if fenced:
        text = fenced.group(1).strip()
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ValueError("predictor did not return JSON") from exc
    items = data.get("lines") if isinstance(data, dict) else data
    if not isinstance(items, list) or not items:
        raise ValueError("predictor JSON has no lines list")
    lines: list[PredictedLine] = []
    expected = 0
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("predictor line is not an object")
        first, last, text_value = item.get("first"), item.get("last"), item.get("text")
        if (
            not isinstance(first, int)
            or isinstance(first, bool)
            or not isinstance(last, int)
            or isinstance(last, bool)
            or not isinstance(text_value, str)
        ):
            raise ValueError("predictor line needs integer first/last and string text")
        if first != expected or last < first:
            raise ValueError(
                f"predictor lines must cover words 0..{word_count - 1} in order "
                f"(got {first}..{last}, expected {expected})"
            )
        expected = last + 1
        lines.append(PredictedLine(first_word=first, last_word=last, text=" ".join(text_value.split())))
    if expected != word_count:
        raise ValueError(f"predictor lines cover {expected} of {word_count} words")
    return lines


def lyric_lines_from_prediction(
    words: Sequence[TranscribedWord], predicted: Sequence[PredictedLine]
) -> list[LyricLine]:
    lines: list[LyricLine] = []
    for item in predicted:
        group = list(words[item.first_word : item.last_word + 1])
        if not group:
            continue
        text = item.text.strip() or " ".join(word.text for word in group)
        if is_noise_line(text):
            continue
        lines.append(
            LyricLine(
                start_sec=round(group[0].start_sec, 3),
                end_sec=round(group[-1].end_sec, 3),
                text=text,
            )
        )
    return lines


def chunk_words(
    words: Sequence[TranscribedWord], max_words: int = PREDICTION_WORD_BATCH
) -> list[list[TranscribedWord]]:
    """Split long transcripts at the widest nearby pause so each LLM request stays small."""
    if len(words) <= max_words:
        return [list(words)]
    chunks: list[list[TranscribedWord]] = []
    start = 0
    while len(words) - start > max_words:
        window_end = start + max_words
        lower = start + max(1, max_words * 3 // 4)
        cut = max(
            range(lower, window_end),
            key=lambda index: words[index + 1].start_sec - words[index].end_sec,
        )
        chunks.append(list(words[start : cut + 1]))
        start = cut + 1
    chunks.append(list(words[start:]))
    return chunks


class OpenAICompatiblePredictor:
    """LLM lyric segmentation + text correction through an OpenAI-compatible chat completions endpoint."""

    def __init__(
        self,
        base_url: str,
        model: str,
        *,
        api_key: str | None = None,
        timeout_sec: float = 180.0,
        word_batch: int = PREDICTION_WORD_BATCH,
        disable_thinking: bool = False,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.timeout_sec = timeout_sec
        self.word_batch = max(1, word_batch)
        self.disable_thinking = disable_thinking
        self._client = httpx.Client(timeout=timeout_sec, transport=transport)

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _payload(
        self, words: Sequence[TranscribedWord], *, artist: str, title: str, language: str | None
    ) -> dict[str, Any]:
        schema = {
            "type": "object",
            "properties": {
                "lines": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "first": {"type": "integer"},
                            "last": {"type": "integer"},
                            "text": {"type": "string"},
                        },
                        "required": ["first", "last", "text"],
                        "additionalProperties": False,
                    },
                }
            },
            "required": ["lines"],
            "additionalProperties": False,
        }
        user_content = json.dumps(
            {
                "artist": artist,
                "title": title,
                "language": language or "unknown",
                "words": [{"i": index, "w": word.text} for index, word in enumerate(words)],
            },
            ensure_ascii=False,
        )
        payload: dict[str, Any] = {
            "model": self.model,
            "temperature": 0,
            # Bounded so a model that falls into a repetition loop fails fast instead of hitting
            # the HTTP timeout; a real answer for ≤300 words needs well under this budget.
            "max_tokens": max(
                256, PREDICTION_MAX_TOKENS_PER_WORD * len(words) + PREDICTION_MAX_TOKENS_BASE
            ),
            "messages": [
                {"role": "system", "content": PREDICTION_SYSTEM_PROMPT},
                {"role": "user", "content": user_content},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "lyric_lines", "strict": True, "schema": schema},
            },
        }
        if self.disable_thinking:
            payload["chat_template_kwargs"] = {"enable_thinking": False}
        return payload

    def _predict_chunk(
        self, words: Sequence[TranscribedWord], *, artist: str, title: str, language: str | None
    ) -> list[PredictedLine]:
        response = self._client.post(
            f"{self.base_url}/chat/completions",
            json=self._payload(words, artist=artist, title=title, language=language),
            headers=self._headers(),
            timeout=self.timeout_sec,
        )
        if response.status_code >= 400:
            detail = " ".join(response.text.split())[:200]
            raise RuntimeError(f"LLM endpoint returned HTTP {response.status_code}: {detail}")
        choice = response.json()["choices"][0]
        content = choice["message"]["content"]
        if choice.get("finish_reason") == "length":
            raise RuntimeError("LLM response hit the max_tokens limit before finishing")
        return parse_predicted_lines(content, word_count=len(words))

    def predict(
        self, words: Sequence[TranscribedWord], *, artist: str, title: str, language: str | None
    ) -> PredictionOutcome:
        started = time.monotonic()
        source = list(words)
        predicted: list[PredictedLine] = []
        try:
            offset = 0
            for chunk in chunk_words(source, self.word_batch):
                for item in self._predict_chunk(chunk, artist=artist, title=title, language=language):
                    predicted.append(
                        PredictedLine(
                            first_word=item.first_word + offset,
                            last_word=item.last_word + offset,
                            text=item.text,
                        )
                    )
                offset += len(chunk)
        except Exception as exc:
            logger.warning("lyric prediction failed for %s - %s: %s", artist, title, exc)
            return PredictionOutcome(
                lines=[],
                applied=False,
                model=self.model,
                seconds=time.monotonic() - started,
                error=f"{type(exc).__name__}: {exc}"[:240],
            )
        changed = sum(
            1
            for item in predicted
            if item.text != " ".join(word.text for word in source[item.first_word : item.last_word + 1])
        )
        return PredictionOutcome(
            lines=predicted,
            applied=True,
            model=self.model,
            seconds=time.monotonic() - started,
            changed_lines=changed,
        )


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------


def _ffmpeg_to_wav(src: Path, dest: Path) -> Path:
    """Decode any downloaded format to 44.1 kHz stereo WAV (separator input)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        completed = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-nostdin",
                "-v",
                "error",
                "-i",
                str(src),
                "-ar",
                "44100",
                "-ac",
                "2",
                str(dest),
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=300,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        detail = getattr(exc, "stderr", "") or ""
        raise RuntimeError(f"could not convert {Path(src).name} to WAV: {exc} {detail[:200]}".strip()) from exc
    return dest


def probe_duration(path: Path) -> float:
    try:
        completed = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(path),
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
        return float(completed.stdout.strip())
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise RuntimeError(f"could not read duration of {Path(path).name}: {exc}") from exc


@dataclass
class PipelineConfig:
    output_dir: Path
    models_dir: Path = Path("data/models")
    audio_cache_dir: Path = Path("data/audio_cache")
    device: str = "auto"
    separation_model: str | None = None
    whisper_model: str | None = None
    whisper_compute_type: str | None = None
    language: str | None = None
    lyrics_source: str = "llm_refine"
    llm_base_url: str | None = None
    llm_model: str | None = None
    llm_api_key: str | None = None
    llm_disable_thinking: bool = False
    llm_timeout_sec: float = 180.0
    instrumental_only: bool = False
    # Called with a 0..1 fraction of the whole run and the stage name (decode, separate, transcribe, predict).
    progress: Callable[[float, str], None] | None = None


class DeviceReport(BaseModel):
    device: str
    name: str
    vram_mb: int | None = None


class SeparationReport(BaseModel):
    model: str
    engine: str
    seconds: float
    vocals_path: str
    instrumental_path: str


class TranscriptionReport(BaseModel):
    model: str
    compute_type: str
    device: str
    language: str | None = None
    language_probability: float | None = None
    seconds: float
    words: int
    lines: int


class PredictionReport(BaseModel):
    applied: bool
    model: str | None = None
    base_url: str | None = None
    seconds: float = 0.0
    changed_lines: int = 0
    error: str | None = None


class NeuralKaraokeResult(BaseModel):
    video_id: str | None = None
    artist: str
    title: str
    duration_sec: float
    device: DeviceReport
    separation: SeparationReport
    transcription: TranscriptionReport | None = None
    prediction: PredictionReport | None = None
    tier: str | None = None
    lyrics: LyricsDoc | None = None
    output_dir: str
    lyrics_path: str | None = None
    lrc_path: str | None = None
    raw_transcript_path: str | None = None
    report_path: str | None = None
    seconds: float


class NeuralKaraokePipeline:
    """download -> separate -> transcribe -> predict -> timed LyricsDoc.

    Backends and helpers are injectable so the orchestration is testable without
    torch, audio-separator, numpy or network access.
    """

    def __init__(
        self,
        *,
        separator: StemSeparator | None = None,
        transcriber: VocalTranscriber | None = None,
        predictor: LyricPredictor | None = None,
        device_probe: Callable[[], DeviceInfo] = probe_device,
        cuda_supported: Callable[[], bool] | None = None,
        to_wav: Callable[[Path, Path], Path] = _ffmpeg_to_wav,
        activity_from_file: Callable[[Path], VocalActivity] = vocal_activity_from_file,
        duration_probe: Callable[[Path], float] = probe_duration,
    ) -> None:
        self._separator = separator
        self._transcriber = transcriber
        self._predictor = predictor
        self._device_probe = device_probe
        self._cuda_supported = (
            cuda_supported
            if cuda_supported is not None
            else (cuda_kernels_available if device_probe is probe_device else (lambda: True))
        )
        self._to_wav = to_wav
        self._activity_from_file = activity_from_file
        self._duration_probe = duration_probe

    def _resolve_device(self, requested: str) -> DeviceInfo:
        if requested == "cpu":
            return DeviceInfo(kind="cpu", name="cpu")
        if requested != "cuda" and not self._cuda_supported():
            # audio-separator picks CUDA from torch alone; hide an unusable GPU before torch
            # initializes it so every stage takes the CPU path.
            os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
            return DeviceInfo(kind="cpu", name="cpu")
        probed = self._device_probe()
        if requested == "cuda" and probed.kind != "cuda":
            raise RuntimeError("CUDA requested but PyTorch cannot see a CUDA device")
        return probed

    def _predictor_for(self, config: PipelineConfig) -> LyricPredictor | None:
        if config.lyrics_source == "raw_whisper":
            return None
        if self._predictor is not None:
            return self._predictor
        if not config.llm_base_url or not config.llm_model:
            return None
        return OpenAICompatiblePredictor(
            config.llm_base_url,
            config.llm_model,
            api_key=config.llm_api_key,
            timeout_sec=config.llm_timeout_sec,
            disable_thinking=config.llm_disable_thinking,
        )

    def run_for_video(
        self,
        video_id: str,
        *,
        artist: str,
        title: str,
        duration_sec: int,
        config: PipelineConfig,
        youtube: Any | None = None,
    ) -> NeuralKaraokeResult:
        from .youtube import YouTubeGateway

        gateway = youtube or YouTubeGateway(config.audio_cache_dir)
        audio_path = gateway.fetch_audio(video_id)
        return self.run(
            audio_path,
            artist=artist,
            title=title,
            duration_sec=duration_sec,
            config=config,
            video_id=video_id,
        )

    def run(
        self,
        audio_path: Path,
        *,
        artist: str,
        title: str,
        duration_sec: float | None,
        config: PipelineConfig,
        video_id: str | None = None,
    ) -> NeuralKaraokeResult:
        started = time.monotonic()
        audio_path = Path(audio_path)
        out_dir = Path(config.output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)

        device = self._resolve_device(config.device)
        plan = select_plan(
            device,
            separation_model=config.separation_model,
            whisper_model=config.whisper_model,
            whisper_compute_type=config.whisper_compute_type,
        )
        logger.info(
            "neural karaoke on %s (%s): device=%s, separation=%s, whisper=%s/%s",
            device.kind,
            device.name,
            device.kind,
            plan.separation_model,
            plan.whisper_model,
            plan.whisper_compute_type,
        )

        def report(fraction: float, stage: str) -> None:
            if config.progress is None:
                return
            try:
                config.progress(max(0.0, min(1.0, float(fraction))), stage)
            except Exception:
                logger.debug("progress callback failed", exc_info=True)

        wav_path = self._to_wav(audio_path, out_dir / "source.wav")
        duration = float(duration_sec) if duration_sec else float(self._duration_probe(wav_path))
        report(0.02, "decode")

        separator = self._separator or AudioSeparatorBackend(config.models_dir)
        stems = separator.separate(
            wav_path,
            out_dir,
            model=plan.separation_model,
            device=device,
            on_progress=lambda fraction: report(0.03 + 0.59 * fraction, "separate"),
        )
        report(0.62, "separate")

        if config.instrumental_only:
            report(1.0, "separate")
            result = NeuralKaraokeResult(
                video_id=video_id,
                artist=artist,
                title=title,
                duration_sec=round(duration, 3),
                device=DeviceReport(device=device.kind, name=device.name, vram_mb=device.vram_mb),
                separation=SeparationReport(
                    model=stems.model,
                    engine=engine_for_model(stems.model),
                    seconds=round(stems.seconds, 2),
                    vocals_path=str(stems.vocals),
                    instrumental_path=str(stems.instrumental),
                ),
                output_dir=str(out_dir),
                report_path=str(out_dir / "report.json"),
                seconds=round(time.monotonic() - started, 2),
            )
            (out_dir / "report.json").write_text(
                result.model_dump_json(indent=2), encoding="utf-8"
            )
            return result

        transcriber = self._transcriber or WhisperTranscriber(config.models_dir)
        transcription = transcriber.transcribe(
            stems.vocals,
            model=plan.whisper_model,
            compute_type=plan.whisper_compute_type,
            device=device,
            language=config.language,
            on_progress=lambda fraction: report(0.62 + 0.26 * fraction, "transcribe"),
        )
        report(0.88, "transcribe")

        # The local LLM that corrects the transcript may need most of the GPU: drop
        # the separation/whisper models before calling it.
        release = getattr(transcriber, "release", None)
        if callable(release):
            release()
        release_cuda_memory()

        activity = self._activity_from_file(stems.vocals)
        selected = select_words(transcription.words, is_voiced=activity.is_voiced)
        heuristic_lines = group_words_into_lines(selected)
        raw_lines = [line.text for line in heuristic_lines]
        raw_transcript_path = out_dir / "transcript_raw.txt"
        raw_transcript_path.write_text("\n".join(raw_lines) + ("\n" if raw_lines else ""), encoding="utf-8")

        predictor = self._predictor_for(config)
        prediction = PredictionOutcome(lines=[], applied=False)
        lines = heuristic_lines
        used_predictor = False
        if predictor is not None and selected:
            used_predictor = True
            report(0.90, "predict")
            prediction = predictor.predict(
                selected, artist=artist, title=title, language=transcription.language
            )
            if prediction.applied and prediction.lines:
                predicted_lines = lyric_lines_from_prediction(selected, prediction.lines)
                if predicted_lines:
                    lines = predicted_lines
        elif predictor is None:
            logger.info(
                "no LLM call (lyrics_source=%s); keeping the raw transcript",
                config.lyrics_source,
            )
        report(1.0, "predict" if used_predictor else "transcribe")

        duration_int = max(1, int(round(duration)))
        doc = build_lyrics_doc(lines, duration)
        safe_doc = sanitize_lyrics(doc, duration_int)
        decision = decide_quality(safe_doc, duration_int)
        logger.info(
            "neural karaoke lyrics for %r: %d lines, %d raw words, tier=%s",
            title,
            len(lines),
            len(transcription.words),
            decision.tier.value,
        )

        lyrics_path = out_dir / "lyrics.json"
        lyrics_path.write_text(
            safe_doc.model_dump_json(indent=2) if safe_doc is not None else "null",
            encoding="utf-8",
        )
        lrc_path: Path | None = None
        if safe_doc is not None and safe_doc.lines:
            lrc_path = out_dir / "lyrics.lrc"
            lrc_path.write_text(render_lrc(safe_doc), encoding="utf-8")

        result = NeuralKaraokeResult(
            video_id=video_id,
            artist=artist,
            title=title,
            duration_sec=round(duration, 3),
            device=DeviceReport(device=device.kind, name=device.name, vram_mb=device.vram_mb),
            separation=SeparationReport(
                model=stems.model,
                engine=engine_for_model(stems.model),
                seconds=round(stems.seconds, 2),
                vocals_path=str(stems.vocals),
                instrumental_path=str(stems.instrumental),
            ),
            transcription=TranscriptionReport(
                model=transcription.model,
                compute_type=plan.whisper_compute_type,
                device=transcription.device,
                language=transcription.language,
                language_probability=transcription.language_probability,
                seconds=round(transcription.seconds, 2),
                words=len(transcription.words),
                lines=len(lines),
            ),
            prediction=PredictionReport(
                applied=prediction.applied,
                model=prediction.model,
                base_url=config.llm_base_url if prediction.applied else None,
                seconds=round(prediction.seconds, 2),
                changed_lines=prediction.changed_lines,
                error=prediction.error,
            ),
            tier=decision.tier.value,
            lyrics=safe_doc,
            output_dir=str(out_dir),
            lyrics_path=str(lyrics_path),
            lrc_path=str(lrc_path) if lrc_path is not None else None,
            raw_transcript_path=str(raw_transcript_path),
            report_path=str(out_dir / "report.json"),
            seconds=round(time.monotonic() - started, 2),
        )
        report_path = out_dir / "report.json"
        report_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
        return result


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="neural-karaoke",
        description="Neural karaoke: separate vocals, transcribe them and predict lyric text.",
    )
    source = parser.add_argument_group("song")
    source.add_argument("--video-id", help="YouTube video id of the queued song")
    source.add_argument("--artist", help="song artist (used for the LLM prompt)")
    source.add_argument("--title", help="song title (used for the LLM prompt)")
    source.add_argument("--duration", type=float, help="song duration in seconds (probed when omitted)")
    source.add_argument("--audio", help="local audio file instead of downloading --video-id")
    parser.add_argument("--out", required=True, help="output directory for stems, lyrics and report")
    parser.add_argument("--models-dir", default="data/models", help="model cache directory")
    parser.add_argument("--audio-cache", default="data/audio_cache", help="downloaded audio cache")
    parser.add_argument("--device", choices=("auto", "cuda", "cpu"), default="auto")
    parser.add_argument("--separation-model", help="audio-separator model filename override")
    parser.add_argument("--whisper-model", help="faster-whisper model override (e.g. large-v3)")
    parser.add_argument("--whisper-compute-type", help="CTranslate2 compute type override")
    parser.add_argument("--language", help="sung language code (auto-detected when omitted)")
    parser.add_argument(
        "--instrumental-only",
        action="store_true",
        help="stop after vocal removal (no transcription or text prediction)",
    )
    parser.add_argument(
        "--progress-stdout",
        action="store_true",
        help='print "@@progress {json}" lines to stdout while stages advance',
    )
    llm = parser.add_argument_group("text prediction (OpenAI-compatible chat completions)")
    llm.add_argument(
        "--lyrics-source",
        choices=("raw_whisper", "llm_refine"),
        help=(
            "raw_whisper keeps the Whisper transcript as-is; llm_refine polishes it "
            "with the configured LLM (default: llm_refine)"
        ),
    )
    llm.add_argument("--llm-base-url", help="e.g. http://127.0.0.1:8081/v1 (env SINGSONG_LLM_BASE_URL)")
    llm.add_argument("--llm-model", help="model id (env SINGSONG_LLM_MODEL)")
    llm.add_argument("--llm-api-key", help="bearer key (env SINGSONG_LLM_API_KEY)")
    llm.add_argument("--llm-disable-thinking", action="store_true", help="send enable_thinking=false")
    llm.add_argument("--llm-timeout", type=float, default=180.0, help="request timeout in seconds")
    llm.add_argument("--no-llm", action="store_true", help="skip text prediction, keep the raw transcript")
    return parser


def _env_truthy(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _stdout_progress(fraction: float, stage: str) -> None:
    print(PROGRESS_PREFIX + json.dumps({"fraction": round(float(fraction), 4), "stage": stage}), flush=True)


def config_from_args(args: argparse.Namespace) -> PipelineConfig:
    lyrics_source = "raw_whisper" if args.no_llm else (args.lyrics_source or "llm_refine")
    use_llm = lyrics_source != "raw_whisper"
    llm_base_url = None if not use_llm else (args.llm_base_url or os.environ.get("SINGSONG_LLM_BASE_URL"))
    llm_model = None if not use_llm else (args.llm_model or os.environ.get("SINGSONG_LLM_MODEL"))
    llm_api_key = None if not use_llm else (args.llm_api_key or os.environ.get("SINGSONG_LLM_API_KEY"))
    return PipelineConfig(
        output_dir=Path(args.out),
        models_dir=Path(args.models_dir),
        audio_cache_dir=Path(args.audio_cache),
        device=args.device,
        separation_model=args.separation_model,
        whisper_model=args.whisper_model,
        whisper_compute_type=args.whisper_compute_type,
        language=args.language,
        lyrics_source=lyrics_source,
        llm_base_url=llm_base_url,
        llm_model=llm_model,
        llm_api_key=llm_api_key,
        llm_disable_thinking=bool(
            args.llm_disable_thinking or _env_truthy("SINGSONG_LLM_DISABLE_THINKING")
        ),
        llm_timeout_sec=float(args.llm_timeout),
        instrumental_only=bool(args.instrumental_only),
        progress=_stdout_progress if args.progress_stdout else None,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if args.device == "cpu":
        # audio-separator picks CUDA whenever torch sees a GPU; hide it before torch loads.
        os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
    if not args.video_id and not args.audio:
        parser.error("provide --video-id or --audio")
    if args.video_id and not args.audio:
        if not args.artist or not args.title or args.duration is None:
            parser.error("--video-id needs --artist, --title and --duration")
    config = config_from_args(args)
    if config.llm_base_url and not config.llm_model:
        parser.error("--llm-base-url needs --llm-model (or SINGSONG_LLM_MODEL)")

    pipeline = NeuralKaraokePipeline()
    try:
        if args.audio:
            result = pipeline.run(
                Path(args.audio),
                artist=args.artist or "",
                title=args.title or Path(args.audio).stem,
                duration_sec=args.duration,
                config=config,
            )
        else:
            result = pipeline.run_for_video(
                args.video_id,
                artist=args.artist,
                title=args.title,
                duration_sec=int(round(args.duration)),
                config=config,
            )
    except Exception as exc:
        logger.error("neural karaoke failed: %s", exc)
        return 1

    summary = {
        "output_dir": result.output_dir,
        "device": result.device.model_dump(),
        "separation": {
            "model": result.separation.model,
            "engine": result.separation.engine,
            "seconds": result.separation.seconds,
        },
        "transcription": (
            {
                "model": result.transcription.model,
                "language": result.transcription.language,
                "lines": result.transcription.lines,
                "seconds": result.transcription.seconds,
            }
            if result.transcription is not None
            else None
        ),
        "prediction": result.prediction.model_dump() if result.prediction is not None else None,
        "tier": result.tier,
        "lyrics_path": result.lyrics_path,
        "lrc_path": result.lrc_path,
        "report_path": result.report_path,
        "seconds": result.seconds,
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
