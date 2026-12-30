import json
import shutil
import subprocess
import threading
import time
import wave
from pathlib import Path

import pytest

from singsong import vocal_detect
from singsong.vocal_detect import (
    MIN_MATCHED_LYRIC_BIGRAMS,
    MIN_MATCHED_LYRIC_WORDS,
    VocalCache,
    VocalCheckResult,
    WhisperVocalDetector,
    analyze_transcript,
    decide_verdict,
    lyric_fingerprint,
    lyric_reference,
    normalize_tokens,
)

FIXTURE = Path(__file__).parent / "fixtures" / "vocal_detector_recorded.json"

LYRICS = [
    "Silver rivers run beneath the northern lights",
    "Paper lanterns drifting over frozen pines",
    "Hold the morning steady till the engines sing",
    "Every mile of thunder keeps the echo ringing",
]


def test_markers_and_apostrophes_are_stripped():
    tokens = normalize_tokens("[Music] Don't stop (applause) ♪ won't yeah [Applause]")
    assert tokens == ["dont", "stop", "wont", "yeah"]


def test_transcript_singing_the_lyrics_is_detected_as_vocals():
    transcript = (
        "silver rivers run beneath the northern lights "
        "paper lanterns drifting over frozen pines "
        "hold the morning steady till the engines sing"
    )
    result = analyze_transcript(transcript, LYRICS)
    assert result.verdict == "vocals"
    assert result.matched_words >= MIN_MATCHED_LYRIC_WORDS
    assert result.matched_bigrams >= MIN_MATCHED_LYRIC_BIGRAMS


def test_whisper_hallucination_loop_over_instrumental_stays_clean():
    transcript = " ".join(
        [
            "This is a really nice one. Thank you.",
            "You know there's a lot of fun.",
            "I don't know how to do it.",
            "I don't know how to do it.",
            "I don't know where to do it.",
            "I don't know why to do it.",
            "The end of the video.",
            "Thanks for watching. Please subscribe.",
        ]
        * 4
    )
    result = analyze_transcript(transcript, LYRICS)
    assert result.words > 80
    assert result.verdict == "clean"


def test_marker_only_and_stray_applause_stay_clean():
    assert analyze_transcript("[Music] [Applause] ♪ ♪", LYRICS).verdict == "clean"
    stray = analyze_transcript("Thank you. Thank you very much.", LYRICS)
    assert stray.verdict == "clean"
    assert stray.matched_words == 0


def test_single_word_matches_cannot_reach_thresholds():
    assert decide_verdict(MIN_MATCHED_LYRIC_WORDS - 1, MIN_MATCHED_LYRIC_BIGRAMS - 1) == "clean"
    assert decide_verdict(MIN_MATCHED_LYRIC_WORDS, 0) == "vocals"
    assert decide_verdict(0, MIN_MATCHED_LYRIC_BIGRAMS) == "vocals"


def test_lyric_reference_skips_stopwords_and_filler_bigrams():
    vocabulary, bigrams = lyric_reference(["I'm gonna be there", "oh yeah la la"])
    assert vocabulary == set()
    assert bigrams == set()


def test_lyric_fingerprint_is_stable_and_text_sensitive():
    assert lyric_fingerprint(LYRICS) == lyric_fingerprint(["  " + line for line in LYRICS])
    assert lyric_fingerprint(LYRICS) != lyric_fingerprint(LYRICS[:-1])


def test_vocal_cache_round_trip(tmp_path):
    cache = VocalCache(tmp_path / "vocal_cache")
    fingerprint = lyric_fingerprint(LYRICS)
    result = VocalCheckResult(
        detector="detector-a",
        verdict="clean",
        words=2,
        lyrics_fingerprint=fingerprint,
    )
    assert cache.get("vid00000001", "detector-a", fingerprint) is None
    cache.put("vid00000001", result)
    assert cache.get("vid00000001", "detector-a", fingerprint) == result
    assert cache.get("vid00000001", "detector-b", fingerprint) is None
    assert cache.get("vid00000001", "detector-a", "otherfingerprint") is None


def test_vocal_cache_never_stores_unverifiable_results(tmp_path):
    cache = VocalCache(tmp_path / "vocal_cache")
    fingerprint = lyric_fingerprint(LYRICS)
    cache.put(
        "vid00000001",
        VocalCheckResult(
            detector="detector-a",
            verdict="unverifiable",
            lyrics_fingerprint=fingerprint,
            error="model missing",
        ),
    )
    assert not cache.directory.exists()
    assert cache.get("vid00000001", "detector-a", fingerprint) is None


def test_vocal_cache_ignores_corrupt_entries(tmp_path):
    cache = VocalCache(tmp_path / "vocal_cache")
    cache.directory.mkdir(parents=True)
    (cache.directory / "vid00000001__detector-a.json").write_text("{not json", encoding="utf-8")
    assert cache.get("vid00000001", "detector-a", lyric_fingerprint(LYRICS)) is None


def test_whisper_detector_check_scores_transcript_without_loading_the_model(monkeypatch):
    detector = WhisperVocalDetector(Path("unused-models"))
    monkeypatch.setattr(detector, "transcribe", lambda path: " ".join(LYRICS))
    result = detector.check(Path("candidate.webm"), LYRICS)
    assert result.verdict == "vocals"
    assert result.detector == detector.detector_id
    assert result.lyrics_fingerprint == lyric_fingerprint(LYRICS)


def test_ensure_av_importable_stubs_a_missing_pyav(monkeypatch):
    import sys
    import types

    monkeypatch.delitem(sys.modules, "av", raising=False)
    monkeypatch.setattr(vocal_detect.importlib.util, "find_spec", lambda name: None)
    try:
        vocal_detect._ensure_av_importable()
        assert isinstance(sys.modules.get("av"), types.ModuleType)
    finally:
        sys.modules.pop("av", None)
        monkeypatch.undo()


def test_ensure_av_importable_keeps_a_real_pyav(monkeypatch):
    import sys

    monkeypatch.delitem(sys.modules, "av", raising=False)
    real_find_spec = vocal_detect.importlib.util.find_spec
    monkeypatch.setattr(
        vocal_detect.importlib.util, "find_spec", lambda name: object() if name == "av" else real_find_spec(name)
    )
    try:
        vocal_detect._ensure_av_importable()
        assert "av" not in sys.modules
    finally:
        sys.modules.pop("av", None)


def test_whisper_detector_requires_lyrics(monkeypatch):
    detector = WhisperVocalDetector(Path("unused-models"))

    def fail(path):  # transcribe must not run without lyric lines
        raise AssertionError("transcribe should not be called without lyrics")

    monkeypatch.setattr(detector, "transcribe", fail)
    result = detector.check(Path("candidate.webm"), [])
    assert result.verdict == "unverifiable"
    assert result.error


def test_transcribe_words_returns_normalized_tokens_with_start_times(monkeypatch):
    class FakeWord:
        def __init__(self, word, start):
            self.word = word
            self.start = start

    class FakeSegment:
        words = [FakeWord("Now,", 22.16), FakeWord("he's", 22.8), FakeWord("thinkin'", 23.5)]

    class FakeModel:
        def __init__(self):
            self.calls = []

        def transcribe(self, samples, **kwargs):
            self.calls.append(kwargs)
            return iter([FakeSegment()]), None

    detector = WhisperVocalDetector(Path("unused-models"))
    model = FakeModel()
    monkeypatch.setattr(detector, "_load_model", lambda: model)
    monkeypatch.setattr(vocal_detect, "decode_audio_16k", lambda path: [0.0] * vocal_detect.SAMPLE_RATE * 2)
    words = detector.transcribe_words(Path("song.webm"))
    assert words == [("now", 22.16), ("hes", 22.8), ("thinkin", 23.5)]
    call = model.calls[0]
    assert call["word_timestamps"] is True
    assert call["temperature"] == 0.0
    assert call["vad_filter"] is False
    assert call["condition_on_previous_text"] is False


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not on PATH")
def test_decode_audio_16k_reads_mono_float_samples(tmp_path):
    wav_path = tmp_path / "tone.wav"
    with wave.open(str(wav_path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x00\x10" * 16000)
    samples = vocal_detect.decode_audio_16k(wav_path)
    assert samples.dtype == "float32"
    assert 15500 <= len(samples) <= 16500


def test_recorded_detector_results_match_expected_verdicts():
    recorded = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert recorded["model"] == "Systran/faster-whisper-tiny"
    assert recorded["detector"] == vocal_detect.VOCAL_DETECTOR_ID
    rows = recorded["results"]
    assert len(rows) == 21
    for row in rows:
        if row["expected_verdict"] == "unverifiable":
            assert row["verdict"] == "unverifiable"
            assert "expected_lyrics=none" in row["note"]
            continue
        assert decide_verdict(row["matched_words"], row["matched_bigrams"]) == row["expected_verdict"], row["video_id"]
    vocal_uploads = [row for row in rows if row["kind"] == "vocal_upload"]
    clean = [row for row in rows if row["expected_verdict"] == "clean"]
    testset_clean = [
        row for row in clean if row["kind"] == "testset_instrumental"
    ]
    assert len(vocal_uploads) == 3
    assert len(testset_clean) == 10
    assert min(row["matched_bigrams"] for row in vocal_uploads) >= 3 * MIN_MATCHED_LYRIC_BIGRAMS
    assert min(row["matched_words"] for row in vocal_uploads) >= MIN_MATCHED_LYRIC_WORDS
    assert max(row["matched_words"] for row in clean) <= MIN_MATCHED_LYRIC_WORDS // 2
    assert max(row["matched_bigrams"] for row in clean) <= MIN_MATCHED_LYRIC_BIGRAMS // 2


def test_prefetch_vocal_detector_model_downloads_in_background_and_caches(tmp_path, monkeypatch):
    import faster_whisper.utils as fw

    state = {"downloaded": False, "calls": []}
    done = threading.Event()

    def fake_download_model(size_or_id, local_files_only=False, cache_dir=None, **kwargs):
        state["calls"].append((size_or_id, local_files_only, cache_dir))
        if local_files_only and not state["downloaded"]:
            raise FileNotFoundError("not cached")
        state["downloaded"] = True
        done.set()
        return str(tmp_path / "model")

    monkeypatch.setattr(fw, "download_model", fake_download_model)
    thread = vocal_detect.prefetch_vocal_detector_model(tmp_path)
    assert thread is not None
    assert done.wait(5)
    thread.join(5)
    assert state["calls"][0] == ("tiny", True, str(tmp_path))  # cache probe first
    assert ("tiny", False, str(tmp_path)) in state["calls"]
    assert vocal_detect.vocal_detector_model_cached(tmp_path) is True
    assert vocal_detect.prefetch_vocal_detector_model(tmp_path) is None


def test_prefetch_vocal_detector_model_reuses_the_in_flight_download(tmp_path, monkeypatch):
    import faster_whisper.utils as fw

    started = threading.Event()
    release = threading.Event()
    calls = []

    def fake_download_model(size_or_id, local_files_only=False, cache_dir=None, **kwargs):
        calls.append(local_files_only)
        if local_files_only:
            raise FileNotFoundError("not cached")
        started.set()
        release.wait(5)
        return str(tmp_path / "model")

    monkeypatch.setattr(fw, "download_model", fake_download_model)
    first = vocal_detect.prefetch_vocal_detector_model(tmp_path)
    assert started.wait(5)
    assert vocal_detect.prefetch_vocal_detector_model(tmp_path) is first
    assert calls.count(False) == 1
    release.set()
    first.join(5)


def test_vocal_detector_load_waits_for_the_in_flight_prefetch(tmp_path, monkeypatch):
    import faster_whisper
    import faster_whisper.utils as fw

    started = threading.Event()
    release = threading.Event()
    state = {"downloaded": False}

    def fake_download_model(size_or_id, local_files_only=False, cache_dir=None, **kwargs):
        if local_files_only:
            if not state["downloaded"]:
                raise FileNotFoundError("not cached")
            return str(tmp_path / "model")
        started.set()
        release.wait(5)
        state["downloaded"] = True
        return str(tmp_path / "model")

    monkeypatch.setattr(fw, "download_model", fake_download_model)
    monkeypatch.setattr(vocal_detect, "_ensure_av_importable", lambda: None)
    loads = []

    class FakeWhisperModel:
        def __init__(self, name, **kwargs):
            loads.append((name, kwargs.get("local_files_only")))
            self.kwargs = kwargs

    monkeypatch.setattr(faster_whisper, "WhisperModel", FakeWhisperModel)
    thread = vocal_detect.prefetch_vocal_detector_model(tmp_path)
    assert started.wait(5)
    detector = vocal_detect.WhisperVocalDetector(tmp_path)
    result = {}
    loader = threading.Thread(target=lambda: result.update(model=detector._load_model()))
    loader.start()
    time.sleep(0.2)
    assert loads == []  # waiting for the prefetch instead of downloading the same model again
    release.set()
    loader.join(5)
    thread.join(5)
    assert loads == [("tiny", True)]
    assert isinstance(result["model"], FakeWhisperModel)


def test_recorded_vocal_upload_without_captions_is_rejected_by_audio_alone():
    recorded = json.loads(FIXTURE.read_text(encoding="utf-8"))
    rows = {row["video_id"]: row for row in recorded["results"]}
    w869 = rows["w869Avr_fXI"]
    assert w869["kind"] == "vocal_upload"
    assert w869["caption_gate"] is False
    assert w869["verdict"] == "vocals"
