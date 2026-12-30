from __future__ import annotations

import hashlib
import importlib.util
import logging
import os
import re
import subprocess
import sys
import threading
import time
import types
from pathlib import Path
from typing import Any, Literal, Protocol, Sequence

from pydantic import BaseModel

logger = logging.getLogger(__name__)

# Whisper tiny is noisy on music: it invents boilerplate phrases ("thank you for watching",
# "the end of the video", repeated filler sentences) over instrumental tracks, in runs that
# vary between processes. A raw word count therefore cannot tell a vocal mix from a
# hallucination loop. What does separate them is whether the transcript actually sings the
# song: real vocal uploads reproduce many content words and consecutive word pairs from the
# song's own lyric lines, hallucination loops do not.
VOCAL_DETECTOR_NAME = "faster-whisper-tiny"
VOCAL_DETECTOR_VERSION = 1
WHISPER_MODEL = "tiny"
WHISPER_COMPUTE_TYPE = "int8"
MIN_MATCHED_LYRIC_WORDS = 8
MIN_MATCHED_LYRIC_BIGRAMS = 4
SAMPLE_RATE = 16000
VOCAL_DETECTOR_ID = f"{VOCAL_DETECTOR_NAME}-{WHISPER_COMPUTE_TYPE}-v{VOCAL_DETECTOR_VERSION}"

Verdict = Literal["clean", "vocals", "unverifiable"]

_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)
_MARKER_RE = re.compile(r"\[[^\]]*\]|\([^)]*\)|\*[^*]*\*|[♪♫]+")

# Function words, sung filler and Whisper's stock outro phrases. Matching only these against
# the lyrics is not evidence of singing: a hallucination loop or a spoken "thank you" must
# not look like lyric content.
_IGNORED_WORDS = frozenset(
    {
        "a", "an", "the", "and", "or", "but", "if", "of", "to", "in", "on", "at", "for",
        "with", "as", "by", "from", "so", "not", "no", "yes", "is", "are", "was", "were",
        "be", "been", "am", "do", "does", "did", "done", "have", "has", "had", "i", "im",
        "you", "your", "youre", "me", "my", "we", "us", "our", "he", "she", "it", "its",
        "they", "them", "their", "this", "that", "these", "those", "there", "here", "then",
        "than", "when", "what", "who", "why", "which", "how", "where", "all", "any", "some",
        "up", "out", "down", "just", "too", "very", "can", "cant", "will", "wont", "ll",
        "m", "s", "t", "d", "re", "ve", "don", "didn", "won", "ain", "gonna", "wanna",
        "gotta", "get", "got", "go", "let", "lets", "know", "like", "one", "oh", "ooh",
        "ah", "yeah", "yea", "hey", "la", "na", "da", "doo", "mm", "hmm", "whoa", "woah",
        "uh", "huh", "ha", "ho", "ok", "okay", "well", "please", "thank", "thanks",
        "watching", "subscribe", "subscribed", "video", "music", "applause", "bye",
        "goodbye", "end",
    }
)


def normalize_tokens(text: str) -> list[str]:
    """Lowercase lyric/transcript text into word tokens, dropping markers and apostrophes."""
    text = _MARKER_RE.sub(" ", text)
    text = text.replace("'", "").replace("\u2019", "").replace("`", "")
    return _TOKEN_RE.findall(text.lower())


def _content_words(tokens: Sequence[str]) -> list[str]:
    return [token for token in tokens if token not in _IGNORED_WORDS and len(token) >= 2]


def lyric_fingerprint(lyrics_lines: Sequence[str]) -> str:
    joined = " ".join(" ".join(lyrics_lines).split()).lower()
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:12]


def lyric_reference(lyrics_lines: Sequence[str]) -> tuple[set[str], set[tuple[str, str]]]:
    tokens = normalize_tokens("\n".join(lyrics_lines))
    vocabulary = set(_content_words(tokens))
    bigrams = {
        pair
        for pair in zip(tokens, tokens[1:])
        if any(word not in _IGNORED_WORDS for word in pair)
    }
    return vocabulary, bigrams


def decide_verdict(matched_words: int, matched_bigrams: int) -> Verdict:
    if matched_words >= MIN_MATCHED_LYRIC_WORDS or matched_bigrams >= MIN_MATCHED_LYRIC_BIGRAMS:
        return "vocals"
    return "clean"


class VocalCheckResult(BaseModel):
    detector: str
    verdict: Verdict
    words: int = 0
    matched_words: int = 0
    matched_bigrams: int = 0
    lyrics_fingerprint: str | None = None
    error: str | None = None


def analyze_transcript(transcript: str, lyrics_lines: Sequence[str]) -> VocalCheckResult:
    """Score a transcription against the song's lyric lines."""
    vocabulary, lyric_bigrams = lyric_reference(lyrics_lines)
    tokens = normalize_tokens(transcript)
    content = set(_content_words(tokens))
    matched_words = len(content & vocabulary)
    transcript_bigrams = {
        pair
        for pair in zip(tokens, tokens[1:])
        if any(word not in _IGNORED_WORDS for word in pair)
    }
    matched_bigrams = len(transcript_bigrams & lyric_bigrams)
    return VocalCheckResult(
        detector=VOCAL_DETECTOR_ID,
        verdict=decide_verdict(matched_words, matched_bigrams),
        words=len(tokens),
        matched_words=matched_words,
        matched_bigrams=matched_bigrams,
        lyrics_fingerprint=lyric_fingerprint(lyrics_lines),
    )


class VocalDetector(Protocol):
    detector_id: str

    def check(self, audio_path: Path, lyrics_lines: Sequence[str]) -> VocalCheckResult: ...


class VocalCache:
    """Per-video detector outcomes, filed under the detector id that produced them."""

    def __init__(self, directory: Path) -> None:
        self.directory = Path(directory)

    def _path(self, video_id: str, detector_id: str) -> Path:
        safe_detector = re.sub(r"[^A-Za-z0-9_.-]+", "_", detector_id)
        safe_video = re.sub(r"[^A-Za-z0-9_-]+", "_", video_id)
        return self.directory / f"{safe_video}__{safe_detector}.json"

    def get(
        self, video_id: str, detector_id: str, lyrics_fingerprint_value: str
    ) -> VocalCheckResult | None:
        path = self._path(video_id, detector_id)
        if not path.exists():
            return None
        try:
            result = VocalCheckResult.model_validate_json(path.read_text(encoding="utf-8"))
        except Exception:
            logger.warning("ignoring unreadable vocal cache entry %s", path, exc_info=True)
            return None
        if result.detector != detector_id or result.verdict == "unverifiable":
            return None
        if result.lyrics_fingerprint != lyrics_fingerprint_value:
            return None
        return result

    def put(self, video_id: str, result: VocalCheckResult) -> None:
        if result.verdict == "unverifiable":
            return
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self._path(video_id, result.detector)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(result.model_dump_json(), encoding="utf-8")
        os.replace(tmp, path)


def decode_audio_16k(path: Path, *, timeout_sec: float = 120.0) -> Any:
    """Decode any ffmpeg-readable clip to mono 16 kHz float32 samples."""
    import numpy as np

    try:
        completed = subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-i",
                str(path),
                "-f",
                "f32le",
                "-ac",
                "1",
                "-ar",
                str(SAMPLE_RATE),
                "-",
            ],
            check=True,
            capture_output=True,
            timeout=timeout_sec,
        )
    except subprocess.SubprocessError as exc:
        detail = getattr(exc, "stderr", b"") or b""
        message = detail.decode("utf-8", "replace").strip()[:300]
        raise RuntimeError(f"Could not decode {Path(path).name}: {exc} {message}".strip()) from exc
    return np.frombuffer(completed.stdout, dtype=np.float32)


def _ensure_av_importable() -> None:
    """faster-whisper imports PyAV for file decoding only.

    SingSong decodes candidate audio with the bundled ffmpeg and passes samples to
    transcribe(), and the sidecar ships without PyAV (~83 MB of FFmpeg libraries), so a
    stub module keeps faster-whisper's top-level import intact.
    """
    if "av" in sys.modules:
        return
    try:
        spec = importlib.util.find_spec("av")
    except (ImportError, ValueError):
        spec = None
    if spec is None:
        sys.modules["av"] = types.ModuleType("av")


_prefetch_lock = threading.Lock()
_prefetch_state: dict[str, Any] = {"key": None, "thread": None}


def vocal_detector_model_cached(models_dir: Path, model: str = WHISPER_MODEL) -> bool:
    """True when faster-whisper can open `model` under `models_dir` without the network."""
    try:
        from faster_whisper.utils import download_model

        download_model(model, local_files_only=True, cache_dir=str(models_dir))
    except Exception:
        return False
    return True


def prefetch_vocal_detector_model(
    models_dir: Path, model: str = WHISPER_MODEL
) -> threading.Thread | None:
    """Fetch the vocal-detector Whisper model in the background; None when already cached.

    The detector runs in the sidecar's own faster-whisper (not the remover environment) for
    instrumental-search candidate checks and lyric timing, so a fresh host otherwise waits on
    the ~78 MB download inside the first song's prep.
    """
    models_dir = Path(models_dir)
    key = (str(models_dir), model)
    with _prefetch_lock:
        thread = _prefetch_state.get("thread")
        if _prefetch_state.get("key") == key and thread is not None and thread.is_alive():
            return thread
        if vocal_detector_model_cached(models_dir, model):
            return None

        def run() -> None:
            started = time.monotonic()
            try:
                models_dir.mkdir(parents=True, exist_ok=True)
                from faster_whisper.utils import download_model

                download_model(model, cache_dir=str(models_dir))
            except Exception:
                logger.warning(
                    "could not prefetch the vocal detector model %s", model, exc_info=True
                )
                return
            logger.info(
                "vocal detector model %s prefetched in %.1fs",
                model,
                time.monotonic() - started,
            )

        thread = threading.Thread(target=run, name="vocal-detector-prefetch", daemon=True)
        _prefetch_state.update({"key": key, "thread": thread})
        thread.start()
        return thread


def _join_prefetch(models_dir: Path, model: str) -> None:
    """Wait for an in-flight prefetch instead of starting a second download of the same model."""
    thread = _prefetch_state.get("thread")
    if (
        _prefetch_state.get("key") == (str(models_dir), model)
        and thread is not None
        and thread.is_alive()
    ):
        thread.join(timeout=300.0)


class WhisperVocalDetector:
    """Local CPU-only vocal-presence check: Whisper tiny transcript vs the song's lyrics."""

    def __init__(
        self,
        models_dir: Path,
        *,
        model: str = WHISPER_MODEL,
        compute_type: str = WHISPER_COMPUTE_TYPE,
        cpu_threads: int = 0,
        detector_id: str | None = None,
    ) -> None:
        self.models_dir = Path(models_dir)
        self.model_name = model
        self.compute_type = compute_type
        self.cpu_threads = cpu_threads
        self.detector_id = detector_id or (
            f"{VOCAL_DETECTOR_NAME}-{compute_type}-v{VOCAL_DETECTOR_VERSION}"
        )
        self._model: Any = None
        self._lock = threading.Lock()

    def _load_model(self) -> Any:
        with self._lock:
            if self._model is not None:
                return self._model
            _ensure_av_importable()
            from faster_whisper import WhisperModel

            _join_prefetch(self.models_dir, self.model_name)
            self.models_dir.mkdir(parents=True, exist_ok=True)
            started = time.monotonic()
            kwargs = {
                "device": "cpu",
                "compute_type": self.compute_type,
                "download_root": str(self.models_dir),
                "cpu_threads": self.cpu_threads,
            }
            try:
                # A cached model must load without touching the network: prep has to work offline.
                self._model = WhisperModel(
                    self.model_name, local_files_only=True, **kwargs
                )
            except Exception:
                logger.info(
                    "vocal detector model %s not cached under %s; downloading from Hugging Face",
                    self.model_name,
                    self.models_dir,
                )
                self._model = WhisperModel(self.model_name, **kwargs)
            logger.info(
                "vocal detector model %s ready in %.1fs",
                self.model_name,
                time.monotonic() - started,
            )
            return self._model

    def transcribe(self, audio_path: Path) -> str:
        model = self._load_model()
        samples = decode_audio_16k(audio_path)
        if len(samples) < SAMPLE_RATE // 2:
            raise RuntimeError(f"audio too short to analyse: {Path(audio_path).name}")
        segments, _info = model.transcribe(
            samples,
            language=None,
            beam_size=1,
            # Silero VAD treats singing as non-speech and silently drops whole vocal
            # uploads, so the transcript must cover the full mix.
            vad_filter=False,
            condition_on_previous_text=False,
            word_timestamps=False,
        )
        return " ".join(segment.text for segment in segments)

    def transcribe_words(self, audio_path: Path) -> list[tuple[str, float]]:
        """Word-timed transcript as ``(token, start_sec)`` pairs for lyric timing checks."""
        model = self._load_model()
        samples = decode_audio_16k(audio_path)
        if len(samples) < SAMPLE_RATE // 2:
            raise RuntimeError(f"audio too short to analyse: {Path(audio_path).name}")
        segments, _info = model.transcribe(
            samples,
            language=None,
            beam_size=1,
            vad_filter=False,
            condition_on_previous_text=False,
            word_timestamps=True,
            # No temperature fallback: re-decoding windows that fail Whisper's quality checks
            # (common on sung audio) made a 3:37 song take 167 s on the laptop CPU instead of 38 s.
            temperature=0.0,
        )
        words: list[tuple[str, float]] = []
        for segment in segments:
            for word in segment.words or []:
                for token in normalize_tokens(word.word):
                    words.append((token, float(word.start)))
        return words

    def check(self, audio_path: Path, lyrics_lines: Sequence[str]) -> VocalCheckResult:
        fingerprint = lyric_fingerprint(lyrics_lines)
        if not [line for line in lyrics_lines if line.strip()]:
            return VocalCheckResult(
                detector=self.detector_id,
                verdict="unverifiable",
                lyrics_fingerprint=fingerprint,
                error="no lyric lines to match against",
            )
        transcript = self.transcribe(audio_path)
        result = analyze_transcript(transcript, lyrics_lines)
        result.detector = self.detector_id
        return result
