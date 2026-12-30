import json
import os
import sys
import time
import types
from pathlib import Path

import httpx
import pytest

from singsong import neural_karaoke
from singsong.lyrics import parse_lrc
from singsong.neural_karaoke import (
    MDX_MODEL,
    ROFORMER_MODEL,
    AudioSeparatorBackend,
    DeviceInfo,
    LinePolicy,
    NeuralKaraokePipeline,
    OpenAICompatiblePredictor,
    PipelineConfig,
    PredictedLine,
    PredictionOutcome,
    TranscribedWord,
    Transcription,
    VocalActivity,
    build_lyric_lines,
    build_lyrics_doc,
    build_parser,
    chunk_words,
    config_from_args,
    engine_for_model,
    group_words_into_lines,
    is_noise_line,
    lyric_lines_from_prediction,
    parse_predicted_lines,
    prefetch_separation_model,
    probe_duration,
    render_lrc,
    select_plan,
    separation_model_files,
    select_words,
)
from singsong.quality import decide_quality, sanitize_lyrics
from singsong.web_lyrics import WebLyricsHit


def words(*items):
    """(text, start, end) or (text, start, end, probability) -> TranscribedWord list."""
    return [
        TranscribedWord(
            text=item[0],
            start_sec=item[1],
            end_sec=item[2],
            probability=item[3] if len(item) > 3 else None,
        )
        for item in items
    ]


# --- device / model tiers ---------------------------------------------------


def test_cuda_with_enough_vram_gets_roformer_and_gpu_whisper():
    plan = select_plan(DeviceInfo("cuda", "RTX 3080 Ti", 12288))
    assert plan.separation_model == ROFORMER_MODEL
    assert plan.whisper_model == "large-v3-turbo"
    assert plan.whisper_compute_type == "int8_float16"


def test_small_vram_gpu_falls_back_to_mdx_but_keeps_gpu_whisper():
    plan = select_plan(DeviceInfo("cuda", "GeForce 940MX", 2048))
    assert plan.separation_model == MDX_MODEL
    assert plan.whisper_model == "large-v3-turbo"


def test_cpu_gets_public_mdx_model_and_int8_turbo_whisper():
    plan = select_plan(DeviceInfo("cpu", "cpu"))
    assert plan.separation_model == MDX_MODEL
    assert plan.whisper_model == "large-v3-turbo"
    assert plan.whisper_compute_type == "int8"


def test_explicit_overrides_win():
    plan = select_plan(
        DeviceInfo("cpu", "cpu"),
        separation_model="custom.ckpt",
        whisper_model="large-v3",
        whisper_compute_type="float32",
    )
    assert plan.separation_model == "custom.ckpt"
    assert plan.whisper_model == "large-v3"
    assert plan.whisper_compute_type == "float32"


def test_separation_model_files_pairs_roformer_with_its_yaml():
    assert separation_model_files(ROFORMER_MODEL) == (ROFORMER_MODEL, "vocals_mel_band_roformer.yaml")
    assert separation_model_files(MDX_MODEL) == (MDX_MODEL,)


def test_prefetch_separation_model_downloads_once_and_skips_when_cached(tmp_path):
    models = tmp_path / "models"
    stages = []
    loads = []

    def load_separator(models_dir, model, device):
        loads.append((Path(models_dir), model, device.kind))
        (Path(models_dir) / model).write_bytes(b"ckpt")
        (Path(models_dir) / "vocals_mel_band_roformer.yaml").write_bytes(b"yaml")

    device = DeviceInfo(kind="cuda", name="RTX", vram_mb=12287)
    assert (
        prefetch_separation_model(
            models,
            device=device,
            separation_model=ROFORMER_MODEL,
            report=stages.append,
            load_separator=load_separator,
        )
        is True
    )
    assert stages == ["separation"]
    assert loads == [(models, ROFORMER_MODEL, "cuda")]

    assert (
        prefetch_separation_model(
            models,
            device=device,
            separation_model=ROFORMER_MODEL,
            report=stages.append,
            load_separator=load_separator,
        )
        is False
    )
    assert stages == ["separation"]
    assert len(loads) == 1


def test_prefetch_separation_model_requires_the_model_files(tmp_path):
    with pytest.raises(RuntimeError, match="was not written"):
        prefetch_separation_model(
            tmp_path / "models",
            device=DeviceInfo(kind="cpu", name="cpu"),
            separation_model=MDX_MODEL,
            load_separator=lambda *args: None,
        )


def test_download_progress_tqdm_prints_byte_progress_lines(capsys):
    cls = neural_karaoke.download_progress_tqdm()
    bar = cls(total=2_000_000_000, unit="iB", unit_scale=True)
    bar.update(200_000_000)
    bar.update(400_000_000)
    bar.close()
    lines = capsys.readouterr().out.splitlines()
    prefix = neural_karaoke.DOWNLOAD_PROGRESS_PREFIX
    assert lines
    assert all(line.startswith(prefix) for line in lines)
    first = json.loads(lines[0][len(prefix) :])
    last = json.loads(lines[-1][len(prefix) :])
    assert first == {"done": 200_000_000, "total": 2_000_000_000}
    assert last == {"done": 600_000_000, "total": 2_000_000_000}


def test_download_progress_tqdm_ignores_small_files_and_waits_for_a_total(capsys):
    cls = neural_karaoke.download_progress_tqdm()
    bar = cls(total=0, unit="B")
    bar.update(50)  # no total yet: no line
    bar.total = 2_000_000_000  # Hugging Face's aggregated bars learn their total from the file
    bar.update(500_000_000)
    bar.close()
    lines = capsys.readouterr().out.splitlines()
    prefix = neural_karaoke.DOWNLOAD_PROGRESS_PREFIX
    payloads = [json.loads(line[len(prefix) :]) for line in lines]
    assert payloads == [{"done": 500_000_050, "total": 2_000_000_000}]

    small = cls(total=28486, unit="B")  # a metadata json; wrong content-length stays out
    small.update(8192)
    small.update(16384)
    small.close()
    assert capsys.readouterr().out == ""


def test_download_separation_model_routes_audio_separator_progress(tmp_path, capsys, monkeypatch):
    import types

    state = {}
    pkg = types.ModuleType("audio_separator")
    sub = types.ModuleType("audio_separator.separator")
    sep = types.ModuleType("audio_separator.separator.separator")

    class FakeSeparator:
        def __init__(self, **kwargs):
            state["kwargs"] = kwargs

        def load_model(self, model_filename):
            state["model"] = model_filename
            bar = sep.tqdm(total=8_000_000, unit="iB", unit_scale=True)
            bar.update(3_000_000)
            bar.update(5_000_000)
            bar.close()

    sep.Separator = FakeSeparator
    sep.tqdm = None
    sub.Separator = FakeSeparator
    sub.separator = sep
    pkg.separator = sub
    monkeypatch.setitem(sys.modules, "audio_separator", pkg)
    monkeypatch.setitem(sys.modules, "audio_separator.separator", sub)
    monkeypatch.setitem(sys.modules, "audio_separator.separator.separator", sep)

    neural_karaoke._download_separation_model(
        tmp_path,
        ROFORMER_MODEL,
        DeviceInfo(kind="cuda", name="RTX", vram_mb=12287),
    )

    out = capsys.readouterr().out
    prefix = neural_karaoke.DOWNLOAD_PROGRESS_PREFIX
    assert out.startswith(prefix)
    payloads = [json.loads(line[len(prefix) :]) for line in out.splitlines() if line.startswith(prefix)]
    assert {"done": 8_000_000, "total": 8_000_000} in payloads
    assert state["model"] == ROFORMER_MODEL
    assert state["kwargs"]["model_file_dir"] == str(tmp_path)
    assert state["kwargs"]["use_native_fp16"] is True


def test_arch_list_supports_compiled_kernels_and_ptx():
    archs = ("sm_75", "sm_80", "sm_86", "sm_90", "sm_100", "sm_120")
    assert neural_karaoke.arch_list_supports(archs, (8, 6)) is True
    assert neural_karaoke.arch_list_supports(archs, (7, 5)) is True
    assert neural_karaoke.arch_list_supports(archs, (7, 0)) is False
    assert neural_karaoke.arch_list_supports(archs, (5, 0)) is False
    assert neural_karaoke.arch_list_supports(("compute_60",), (6, 1)) is True
    assert neural_karaoke.arch_list_supports(("compute_80",), (6, 1)) is False
    assert neural_karaoke.arch_list_supports((), (8, 6)) is False


class FakeTorchCuda:
    def __init__(self, archs):
        self._archs = list(archs)

    def get_arch_list(self):
        return list(self._archs)


class FakeTorch:
    def __init__(self, archs):
        self.cuda = FakeTorchCuda(archs)


def test_cuda_kernels_are_unavailable_for_an_unsupported_gpu(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", FakeTorch(["sm_75", "sm_86"]))
    monkeypatch.setattr(neural_karaoke, "nvidia_compute_capability", lambda: "5.0")
    assert neural_karaoke.cuda_kernels_available() is False
    monkeypatch.setattr(neural_karaoke, "nvidia_compute_capability", lambda: "8.6")
    assert neural_karaoke.cuda_kernels_available() is True
    monkeypatch.setattr(neural_karaoke, "nvidia_compute_capability", lambda: None)
    assert neural_karaoke.cuda_kernels_available() is True


def test_cuda_kernels_false_without_torch(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", None)
    assert neural_karaoke.cuda_kernels_available() is False


def test_auto_device_hides_an_unsupported_gpu_and_runs_on_cpu(monkeypatch):
    monkeypatch.delenv("CUDA_VISIBLE_DEVICES", raising=False)
    pipeline = NeuralKaraokePipeline(
        device_probe=lambda: DeviceInfo("cuda", "GeForce 940MX", 2048),
        cuda_supported=lambda: False,
    )
    assert pipeline._resolve_device("auto") == DeviceInfo("cpu", "cpu")
    assert os.environ["CUDA_VISIBLE_DEVICES"] == "-1"

    monkeypatch.delenv("CUDA_VISIBLE_DEVICES", raising=False)
    pipeline = NeuralKaraokePipeline(
        device_probe=lambda: DeviceInfo("cuda", "RTX 3080 Ti", 12288),
        cuda_supported=lambda: True,
    )
    assert pipeline._resolve_device("auto") == DeviceInfo("cuda", "RTX 3080 Ti", 12288)
    assert "CUDA_VISIBLE_DEVICES" not in os.environ


@pytest.mark.parametrize(
    ("model", "engine"),
    [
        ("vocals_mel_band_roformer.ckpt", "roformer"),
        ("UVR-MDX-NET-Voc_FT.ONNX", "mdx"),
        ("htdemucs_ft.yaml", "demucs"),
        ("mystery.bin", "unknown"),
    ],
)
def test_engine_for_model(model, engine):
    assert engine_for_model(model) == engine


def test_stem_output_mapping_rejects_incomplete_outputs():
    with pytest.raises(neural_karaoke.StemError):
        neural_karaoke._map_stem_outputs([Path("song_(Vocals)_model.wav")])


def test_stem_output_mapping_accepts_custom_and_default_names():
    mapped = neural_karaoke._map_stem_outputs([Path("vocals.wav"), Path("instrumental.wav")])
    assert mapped == {"vocals": Path("vocals.wav"), "instrumental": Path("instrumental.wav")}
    mapped = neural_karaoke._map_stem_outputs(
        [Path("a_(Vocals)_m.ckpt.wav"), Path("a_(Other)_m.ckpt.wav")]
    )
    assert mapped["instrumental"] == Path("a_(Other)_m.ckpt.wav")


# --- transcript filtering and heuristic line grouping -----------------------


def test_select_words_drops_empty_out_of_order_low_probability_and_unvoiced():
    transcript = words(
        ("keep", 1.0, 1.3, 0.9),
        ("   ", 1.3, 1.4, 0.9),
        ("back", 0.5, 0.9, 0.9),
        ("maybe", 1.4, 1.7, 0.05),
        ("unvoiced", 30.0, 30.4, 0.9),
        ("last", 1.8, 2.1, 0.8),
    )
    selected = select_words(
        transcript,
        is_voiced=lambda start, end: start < 20.0,
        policy=LinePolicy(min_word_probability=0.3),
    )
    assert [word.text for word in selected] == ["keep", "last"]
    assert selected[0].text == "keep" and selected[0].start_sec == 1.0


def test_words_group_into_lines_on_gaps_punctuation_and_word_limit():
    transcript = words(
        ("Hello", 0.5, 1.0), ("world", 1.1, 1.6), ("again", 1.7, 2.2),
        ("Next", 4.0, 4.4), ("line", 4.5, 4.9), ("now.", 5.0, 5.4),
        ("Short", 5.6, 6.0), ("tail", 6.1, 6.5),
    )
    lines = build_lyric_lines(transcript, policy=LinePolicy(gap_sec=1.0, max_words=10))
    assert [line.text for line in lines] == ["Hello world again", "Next line now.", "Short tail"]
    assert lines[0].start_sec == 0.5 and lines[0].end_sec == 2.2
    assert lines[1].start_sec == 4.0 and lines[1].end_sec == 5.4
    assert lines[2].start_sec == 5.6 and lines[2].end_sec == 6.5


def test_line_splits_on_sentence_punctuation_even_without_gap():
    transcript = words(("One!", 1.0, 1.4), ("Two?", 1.45, 1.9), ("Three", 1.95, 2.3), ("four.", 2.35, 2.9))
    lines = build_lyric_lines(transcript)
    assert [line.text for line in lines] == ["One!", "Two?", "Three four."]


def test_sentence_punctuation_inside_closing_quotes_splits():
    transcript = words(("Stop", 1.0, 1.3), ('".', 1.3, 1.35), ("Go", 1.4, 1.7), ("on", 1.8, 2.0))
    lines = build_lyric_lines(transcript)
    assert [line.text for line in lines] == ['Stop ".', "Go on"]


def test_max_words_splits_long_lines():
    transcript = words(*[(f"w{index}", index * 0.4, index * 0.4 + 0.3) for index in range(7)])
    lines = build_lyric_lines(transcript, policy=LinePolicy(max_words=3, gap_sec=5.0))
    assert [line.text for line in lines] == ["w0 w1 w2", "w3 w4 w5", "w6"]


def test_max_line_seconds_splits_long_lines():
    transcript = words(("slow", 0.0, 1.0), ("mo", 1.0, 2.5), ("tion", 2.5, 4.0), ("next", 4.0, 5.0))
    lines = build_lyric_lines(transcript, policy=LinePolicy(max_line_sec=3.0, gap_sec=5.0, max_words=10))
    assert [line.text for line in lines] == ["slow mo", "tion next"]


def test_silence_gate_drops_words_without_vocal_energy():
    transcript = words(("real", 1.0, 1.4), ("hallucinated", 30.0, 30.5), ("vocal", 1.5, 2.0))
    voiced = lambda start, end: not (28.0 <= start <= 32.0)
    lines = build_lyric_lines(transcript, is_voiced=voiced)
    assert [line.text for line in lines] == ["real vocal"]


def test_group_words_into_lines_uses_already_selected_words():
    selected = select_words(words(("a", 0.0, 0.2), ("b", 0.3, 0.5), ("c", 5.0, 5.2)))
    lines = group_words_into_lines(selected, policy=LinePolicy(gap_sec=1.0))
    assert [line.text for line in lines] == ["a b", "c"]


def test_noise_only_lines_are_dropped_and_lyrics_kept():
    transcript = words(
        ("Thank", 0.0, 0.3), ("you", 0.3, 0.6),
        ("for", 0.6, 0.8), ("watching.", 0.8, 1.2),
        ("Real", 3.0, 3.4), ("lyric", 3.5, 3.9), ("line.", 4.0, 4.4),
        ("[Music]", 8.0, 8.4), ("\u266a", 12.0, 12.4),
    )
    lines = build_lyric_lines(transcript)
    assert [line.text for line in lines] == ["Real lyric line."]


@pytest.mark.parametrize(
    ("text", "noise"),
    [
        ("Thank you for watching!", True),
        ("Thanks for watching.", True),
        ("Please subscribe to my channel", True),
        ("[Applause]", True),
        ("(Music)", True),
        ("\u266a \u266a", True),
        ("...", True),
        ("", True),
        ("The end of the video", True),
        ("Thank you", False),
        ("The end", False),
        ("Goodbye", False),
        ("(Yeah)", False),
        ("Music sounds better with you", False),
        ("The end of the world", False),
        ("Oh", False),
    ],
)
def test_noise_line_classifier(text, noise):
    assert is_noise_line(text) is noise


def test_out_of_order_and_overlapping_words_are_clamped():
    transcript = words(("first", 1.0, 3.5), ("second", 2.0, 2.4), ("third", 3.6, 4.0))
    lines = build_lyric_lines(transcript, policy=LinePolicy(gap_sec=5.0))
    assert [line.text for line in lines] == ["first second third"]
    assert lines[0].start_sec == 1.0
    assert lines[0].end_sec == 4.0

    transcript = words(("a", 0.0, 2.0), ("b.", 1.0, 2.5))
    lines = build_lyric_lines(transcript)
    assert [line.text for line in lines] == ["a b."]
    assert lines[0].end_sec == 2.5


def test_lines_never_overlap_after_punctuation_split():
    transcript = words(("end.", 1.0, 2.0), ("start", 1.8, 2.4))
    lines = build_lyric_lines(transcript)
    assert [line.text for line in lines] == ["end.", "start"]
    assert lines[0].end_sec == 1.8


def test_empty_input_builds_no_lines_and_no_doc():
    assert build_lyric_lines([]) == []
    assert build_lyrics_doc([], 180.0) is None


# --- LyricsDoc / LRC in the app's vocabulary --------------------------------


def _sample_lines(count=8):
    return build_lyric_lines(
        words(*[(f"line{index}", 2.0 + index * 3.0, 2.6 + index * 3.0) for index in range(count)]),
        policy=LinePolicy(max_words=1, gap_sec=1.0),
    )


def test_generated_doc_passes_sanitize_and_decides_vocal_synced():
    doc = build_lyrics_doc(_sample_lines(8), 180.0)
    safe = sanitize_lyrics(doc, 180)
    assert safe is not None and safe.synced
    assert safe.source == "neural-karaoke"
    assert safe.timing == "line"
    decision = decide_quality(safe, 180)
    assert decision.tier.value == "vocal_synced"


def test_too_few_lines_is_downgraded_to_plain_lyrics():
    doc = build_lyrics_doc(_sample_lines(3), 180.0)
    safe = sanitize_lyrics(doc, 180)
    assert safe is not None and not safe.synced
    assert "line0" in (safe.plain_text or "")
    assert decide_quality(safe, 180).tier.value == "plain_lyrics"


def test_lrc_rendering_round_trips_through_the_app_parser():
    doc = build_lyrics_doc(_sample_lines(8), 180.0)
    lrc = render_lrc(doc)
    assert lrc.splitlines()[0].startswith("[00:02.00]line0")
    parsed = parse_lrc(lrc)
    assert [line.text for line in parsed] == [line.text for line in doc.lines]
    assert [round(line.start_sec, 2) for line in parsed] == [
        round(line.start_sec, 2) for line in doc.lines
    ]


def test_render_lrc_handles_minutes_and_empty_doc():
    assert render_lrc(build_lyrics_doc([], 1.0) or neural_karaoke.LyricsDoc(source="x", synced=False)) == ""
    line = neural_karaoke.LyricLine(start_sec=125.349, end_sec=126.0, text="late")
    doc = build_lyrics_doc([line], 200.0)
    assert render_lrc(doc) == "[02:05.35]late\n"


# --- vocal activity gate ----------------------------------------------------


def test_vocal_activity_thresholds_from_frames():
    activity = VocalActivity([-70.0, -18.0, -16.0, -72.0, -20.0], window_sec=0.05, threshold_db=-50.0)
    assert activity.is_voiced(0.06, 0.1) is True
    assert activity.is_voiced(0.0, 0.04) is False
    assert activity.is_voiced(0.16, 0.2) is True
    assert activity.is_voiced(5.0, 5.1) is False


def test_vocal_activity_from_samples_marks_silence_and_singing():
    np = pytest.importorskip("numpy")
    sr = 16000
    silence = np.zeros(sr, dtype=np.float32)
    tone = 0.4 * np.sin(2 * np.pi * 220 * np.arange(sr, dtype=np.float32) / sr).astype(np.float32)
    samples = np.concatenate([silence, tone])  # 0..1 s silent, 1..2 s sung
    activity = VocalActivity.from_samples(samples, sample_rate=sr)
    assert activity.is_voiced(0.2, 0.6) is False
    assert activity.is_voiced(1.2, 1.6) is True


# --- LLM text prediction ----------------------------------------------------

SEGMENTED = {
    "lines": [
        {"first": 0, "last": 1, "text": "We don't need no education."},
        {"first": 2, "last": 3, "text": "Fixed line."},
    ]
}


def _chat_response(payload, *, fail_status=None):
    content = payload if isinstance(payload, str) else json.dumps(payload)

    def handler(request: httpx.Request) -> httpx.Response:
        if fail_status:
            return httpx.Response(fail_status, json={"error": "boom"})
        return httpx.Response(
            200,
            json={"choices": [{"message": {"role": "assistant", "content": content}}]},
        )

    return httpx.MockTransport(handler)


PREDICTION_WORDS = words(
    ("we", 1.0, 1.2, 0.9),
    ("dont", 1.2, 1.5, 0.8),
    ("need", 1.6, 1.8, 0.9),
    ("edukation", 1.8, 2.3, 0.7),
)


def test_predictor_posts_word_timed_transcript_and_returns_segmented_lines():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["headers"] = dict(request.headers)
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(SEGMENTED)}}]}
        )

    predictor = OpenAICompatiblePredictor(
        "http://127.0.0.1:8081/v1/",
        "local-model",
        api_key="secret",
        disable_thinking=True,
        transport=httpx.MockTransport(handler),
    )
    outcome = predictor.predict(
        PREDICTION_WORDS, artist="Pink Floyd", title="Another Brick", language="en"
    )
    assert outcome.applied is True
    assert outcome.lines == [
        PredictedLine(first_word=0, last_word=1, text="We don't need no education."),
        PredictedLine(first_word=2, last_word=3, text="Fixed line."),
    ]
    assert outcome.changed_lines == 2
    assert outcome.error is None

    assert seen["url"] == "http://127.0.0.1:8081/v1/chat/completions"
    assert seen["headers"]["authorization"] == "Bearer secret"
    body = seen["body"]
    assert body["model"] == "local-model"
    assert body["temperature"] == 0
    assert body["max_tokens"] == 256
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    schema = body["response_format"]["json_schema"]["schema"]
    item_schema = schema["properties"]["lines"]["items"]
    assert item_schema["required"] == ["first", "last", "text"]
    assert body["messages"][0]["role"] == "system"
    payload = json.loads(body["messages"][1]["content"])
    assert payload == {
        "artist": "Pink Floyd",
        "title": "Another Brick",
        "language": "en",
        "words": [
            {"i": 0, "w": "we"},
            {"i": 1, "w": "dont"},
            {"i": 2, "w": "need"},
            {"i": 3, "w": "edukation"},
        ],
    }


def test_predictor_chunks_long_transcripts_at_the_widest_nearby_pause():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(json.loads(request.content)["messages"][1]["content"])
        calls.append([item["w"] for item in payload["words"]])
        lines = [
            {"first": 0, "last": len(payload["words"]) - 1, "text": " ".join(item["w"] for item in payload["words"]).upper()}
        ]
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({"lines": lines})}}]})

    transcript = words(
        ("a", 0.0, 0.2), ("b", 0.3, 0.5), ("c", 2.0, 2.2), ("d", 2.3, 2.5)
    )
    predictor = OpenAICompatiblePredictor(
        "http://x/v1", "m", word_batch=2, transport=httpx.MockTransport(handler)
    )
    outcome = predictor.predict(transcript, artist="a", title="t", language="en")
    assert calls == [["a", "b"], ["c", "d"]]
    assert outcome.applied is True
    assert outcome.lines == [
        PredictedLine(first_word=0, last_word=1, text="A B"),
        PredictedLine(first_word=2, last_word=3, text="C D"),
    ]


def test_predictor_wrong_word_coverage_falls_back():
    gaps = {"lines": [{"first": 0, "last": 0, "text": "only one"}]}
    predictor = OpenAICompatiblePredictor("http://x/v1", "m", transport=_chat_response(gaps))
    outcome = predictor.predict(PREDICTION_WORDS, artist="a", title="t", language="en")
    assert outcome.applied is False
    assert outcome.lines == []
    assert "cover 1 of 4 words" in (outcome.error or "")


def test_predictor_http_error_and_bad_json_fall_back():
    predictor = OpenAICompatiblePredictor(
        "http://x/v1", "m", transport=_chat_response(SEGMENTED, fail_status=500)
    )
    outcome = predictor.predict(PREDICTION_WORDS, artist="a", title="t", language=None)
    assert outcome.applied is False and outcome.lines == []
    assert "HTTP 500" in (outcome.error or "")

    predictor = OpenAICompatiblePredictor("http://x/v1", "m", transport=_chat_response("not json at all"))
    outcome = predictor.predict(PREDICTION_WORDS, artist="a", title="t", language=None)
    assert outcome.applied is False and outcome.lines == []
    assert "did not return JSON" in (outcome.error or "")


def test_predictor_timeout_falls_back():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    predictor = OpenAICompatiblePredictor("http://x/v1", "m", transport=httpx.MockTransport(handler))
    outcome = predictor.predict(PREDICTION_WORDS, artist="a", title="t", language=None)
    assert outcome.applied is False and outcome.lines == []
    assert "ReadTimeout" in (outcome.error or "")


def test_predictor_caps_max_tokens_and_reports_truncated_generation():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"finish_reason": "length", "message": {"content": '{"lines": [{"first": 0'}}
                ]
            },
        )

    transcript = words(*[(f"w{index}", index * 0.1, index * 0.1 + 0.05) for index in range(300)])
    predictor = OpenAICompatiblePredictor("http://x/v1", "m", transport=httpx.MockTransport(handler))
    assert predictor._payload(transcript, artist="a", title="t", language="en")["max_tokens"] == (
        8 * 300 + 128
    )
    outcome = predictor.predict(transcript, artist="a", title="t", language="en")
    assert seen["body"]["max_tokens"] == 8 * 300 + 128
    assert outcome.applied is False and outcome.lines == []
    assert "max_tokens" in (outcome.error or "")


def test_predictor_without_api_key_sends_no_authorization_header():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(dict(request.headers))
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps({"lines": [{"first": 0, "last": 0, "text": "a"}]})}}]}
        )

    predictor = OpenAICompatiblePredictor(
        "http://x/v1", "m", word_batch=1, transport=httpx.MockTransport(handler)
    )
    predictor.predict(PREDICTION_WORDS[:1], artist="a", title="t", language=None)
    assert "authorization" not in seen
    assert "chat_template_kwargs" not in predictor._payload(
        PREDICTION_WORDS, artist="a", title="t", language=None
    )


def test_parse_predicted_lines_validates_complete_ordered_coverage():
    parsed = parse_predicted_lines('```json\n' + json.dumps(SEGMENTED) + '\n```', word_count=4)
    assert [line.text for line in parsed] == ["We don't need no education.", "Fixed line."]

    with pytest.raises(ValueError, match="in order"):
        parse_predicted_lines(
            json.dumps({"lines": [{"first": 0, "last": 1, "text": "a"}, {"first": 3, "last": 3, "text": "b"}]}),
            word_count=4,
        )
    with pytest.raises(ValueError, match="cover 2 of 4 words"):
        parse_predicted_lines(
            json.dumps({"lines": [{"first": 0, "last": 1, "text": "a"}]}), word_count=4
        )
    with pytest.raises(ValueError, match="integer first/last"):
        parse_predicted_lines(json.dumps({"lines": [{"first": True, "last": 3, "text": "a"}]}), word_count=4)
    with pytest.raises(ValueError, match="no lines list"):
        parse_predicted_lines("{}", word_count=4)


def test_lyric_lines_from_prediction_takes_timings_from_word_indexes():
    lines = lyric_lines_from_prediction(PREDICTION_WORDS, [PredictedLine(0, 1, "We don't"), PredictedLine(2, 3, "need education.")])
    assert [(line.start_sec, line.end_sec, line.text) for line in lines] == [
        (1.0, 1.5, "We don't"),
        (1.6, 2.3, "need education."),
    ]
    # An empty corrected text falls back to the raw words; a noise-only line is dropped.
    fallback = lyric_lines_from_prediction(
        PREDICTION_WORDS, [PredictedLine(0, 1, "   "), PredictedLine(2, 3, "Thank you for watching.")]
    )
    assert [(line.text, line.end_sec) for line in fallback] == [("we dont", 1.5)]


def test_chunk_words_splits_on_budget_without_losing_words():
    transcript = words(*[(f"w{index}", index * 1.0, index * 1.0 + 0.4) for index in range(10)])
    chunks = chunk_words(transcript, max_words=4)
    assert [len(chunk) for chunk in chunks] == [4, 4, 2]
    assert [word.text for chunk in chunks for word in chunk] == [word.text for word in transcript]
    assert chunk_words(transcript[:3], max_words=4) == [list(transcript[:3])]


# --- pipeline with fakes ----------------------------------------------------


class FakeSeparator:
    def __init__(self):
        self.calls = []

    def separate(self, wav_path, output_dir, *, model, device, on_progress=None):
        self.calls.append((Path(wav_path), model, device))
        vocals = Path(output_dir) / "vocals.wav"
        instrumental = Path(output_dir) / "instrumental.wav"
        vocals.write_bytes(b"vocals")
        instrumental.write_bytes(b"instrumental")
        return neural_karaoke.Stems(vocals=vocals, instrumental=instrumental, model=model, seconds=1.5)


class FakeTranscriber:
    def __init__(self, transcript_words):
        self.words = transcript_words
        self.calls = []
        self.released = 0

    def release(self):
        self.released += 1

    def transcribe(self, audio_path, *, model, compute_type, device, language, on_progress=None):
        self.calls.append((Path(audio_path), model, compute_type, device.kind, language))
        return Transcription(
            words=self.words,
            language="en",
            language_probability=0.98,
            seconds=2.0,
            model=model,
            device=device.kind,
        )


class FakePredictor:
    def __init__(self, transform=str.upper, applied=True, error=None, merge_first=1):
        self.transform = transform
        self.applied = applied
        self.error = error
        self.merge_first = merge_first
        self.calls = []

    def predict(self, transcript_words, *, artist, title, language):
        self.calls.append((list(transcript_words), artist, title, language))
        if not self.applied:
            return PredictionOutcome(lines=[], applied=False, model="fake", error=self.error)
        lines: list[PredictedLine] = []
        index = 0
        while index < len(transcript_words):
            size = self.merge_first if index == 0 else 1
            last = min(index + size - 1, len(transcript_words) - 1)
            text = " ".join(word.text for word in transcript_words[index : last + 1])
            lines.append(PredictedLine(index, last, self.transform(text)))
            index = last + 1
        changed = sum(
            1
            for item in lines
            if item.text != " ".join(w.text for w in transcript_words[item.first_word : item.last_word + 1])
        )
        return PredictionOutcome(lines=lines, applied=True, model="fake", seconds=0.1, changed_lines=changed)


def _pipeline_config(tmp_path, **overrides):
    values = dict(
        output_dir=tmp_path / "out",
        models_dir=tmp_path / "models",
        audio_cache_dir=tmp_path / "audio_cache",
        device="auto",
    )
    values.update(overrides)
    return PipelineConfig(**values)


def _fake_duration(path):
    return 60.0


def _write_source(tmp_path):
    src = tmp_path / "queued.webm"
    src.write_bytes(b"download")
    return src


def _fake_to_wav(src, dest):
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    Path(dest).write_bytes(Path(src).read_bytes())
    return Path(dest)


def _transcript():
    return words(
        *[(f"word{index}", 1.0 + index * 2.0, 1.4 + index * 2.0) for index in range(9)]
    )


def test_pipeline_run_writes_stems_lyrics_report_and_applies_prediction(tmp_path):
    separator = FakeSeparator()
    transcriber = FakeTranscriber(_transcript())
    predictor = FakePredictor()
    activity = VocalActivity([], 0.05, -50.0)
    pipeline = NeuralKaraokePipeline(
        separator=separator,
        transcriber=transcriber,
        predictor=predictor,
        device_probe=lambda: DeviceInfo("cuda", "RTX 3080 Ti", 12288),
        to_wav=_fake_to_wav,
        activity_from_file=lambda path: activity,
        duration_probe=_fake_duration,
    )
    config = _pipeline_config(tmp_path)
    result = pipeline.run(
        _write_source(tmp_path),
        artist="Bad Suns",
        title="Twenty Years",
        duration_sec=161,
        config=config,
        video_id="wi1zMj-RXlU",
    )

    out = tmp_path / "out"
    assert result.video_id == "wi1zMj-RXlU"
    assert result.device.device == "cuda"
    assert result.separation.model == ROFORMER_MODEL
    assert result.separation.engine == "roformer"
    assert result.tier == "vocal_synced"
    assert result.lyrics is not None and len(result.lyrics.lines) == 9
    assert result.lyrics.lines[0].text == "WORD0"
    assert result.lyrics.lines[0].start_sec == 1.0
    assert result.prediction.applied is True
    assert result.prediction.changed_lines == 9
    assert result.transcription.model == "large-v3-turbo"
    assert result.transcription.compute_type == "int8_float16"
    assert transcriber.calls == [(out / "vocals.wav", "large-v3-turbo", "int8_float16", "cuda", None)]
    assert separator.calls[0][1] == ROFORMER_MODEL
    assert separator.calls[0][2].kind == "cuda"
    assert predictor.calls[0][1:] == ("Bad Suns", "Twenty Years", "en")
    assert [word.text for word in predictor.calls[0][0]][:2] == ["word0", "word1"]
    assert transcriber.released == 1

    for name in ("source.wav", "vocals.wav", "instrumental.wav", "lyrics.json", "lyrics.lrc",
                 "transcript_raw.txt", "report.json"):
        assert (out / name).exists(), name
    assert (out / "transcript_raw.txt").read_text(encoding="utf-8").splitlines()[0] == "word0"
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["lyrics"]["lines"][0]["text"] == "WORD0"
    assert report["prediction"]["model"] == "fake"
    assert parse_lrc((out / "lyrics.lrc").read_text(encoding="utf-8"))[0].text == "WORD0"


def test_pipeline_prediction_line_timings_follow_merged_word_ranges(tmp_path):
    predictor = FakePredictor(merge_first=2)
    pipeline = NeuralKaraokePipeline(
        separator=FakeSeparator(),
        transcriber=FakeTranscriber(_transcript()),
        predictor=predictor,
        device_probe=lambda: DeviceInfo("cpu", "cpu"),
        to_wav=_fake_to_wav,
        activity_from_file=lambda path: VocalActivity([], 0.05, -50.0),
        duration_probe=_fake_duration,
    )
    result = pipeline.run(
        _write_source(tmp_path), artist="a", title="t", duration_sec=60, config=_pipeline_config(tmp_path)
    )
    assert result.lyrics is not None
    first = result.lyrics.lines[0]
    assert first.text == "WORD0 WORD1"
    assert (first.start_sec, first.end_sec) == (1.0, 3.4)
    assert len(result.lyrics.lines) == 8


def test_pipeline_cpu_tier_uses_mdx_and_cpu_whisper(tmp_path):
    separator = FakeSeparator()
    transcriber = FakeTranscriber(_transcript())
    pipeline = NeuralKaraokePipeline(
        separator=separator,
        transcriber=transcriber,
        device_probe=lambda: DeviceInfo("cuda", "RTX 3080 Ti", 12288),
        to_wav=_fake_to_wav,
        activity_from_file=lambda path: VocalActivity([], 0.05, -50.0),
        duration_probe=_fake_duration,
    )
    result = pipeline.run(
        _write_source(tmp_path),
        artist="a",
        title="t",
        duration_sec=None,
        config=_pipeline_config(tmp_path, device="cpu"),
    )
    assert result.separation.model == MDX_MODEL
    assert separator.calls[0][2].kind == "cpu"
    assert transcriber.calls[0][1] == "large-v3-turbo"
    assert transcriber.calls[0][2] == "int8"
    assert transcriber.calls[0][3] == "cpu"
    assert result.duration_sec == 60.0
    assert result.prediction.applied is False
    assert result.tier == "vocal_synced"


def test_pipeline_small_gpu_falls_back_to_mdx_separation(tmp_path):
    separator = FakeSeparator()
    pipeline = NeuralKaraokePipeline(
        separator=separator,
        transcriber=FakeTranscriber(_transcript()),
        device_probe=lambda: DeviceInfo("cuda", "GeForce 940MX", 2048),
        to_wav=_fake_to_wav,
        activity_from_file=lambda path: VocalActivity([], 0.05, -50.0),
        duration_probe=_fake_duration,
    )
    result = pipeline.run(
        _write_source(tmp_path), artist="a", title="t", duration_sec=60, config=_pipeline_config(tmp_path)
    )
    assert result.separation.model == MDX_MODEL
    assert result.transcription.device == "cuda"


def test_pipeline_requested_cuda_without_gpu_fails(tmp_path):
    pipeline = NeuralKaraokePipeline(
        device_probe=lambda: DeviceInfo("cpu", "cpu"),
        to_wav=_fake_to_wav,
        duration_probe=_fake_duration,
        activity_from_file=lambda path: VocalActivity([], 0.05, -50.0),
    )
    with pytest.raises(RuntimeError, match="CUDA requested"):
        pipeline.run(
            _write_source(tmp_path),
            artist="a",
            title="t",
            duration_sec=60,
            config=_pipeline_config(tmp_path, device="cuda"),
        )


def test_pipeline_failed_prediction_keeps_heuristic_lines_and_records_error(tmp_path):
    predictor = FakePredictor(applied=False, error="TimeoutError: slow")
    pipeline = NeuralKaraokePipeline(
        separator=FakeSeparator(),
        transcriber=FakeTranscriber(_transcript()),
        predictor=predictor,
        device_probe=lambda: DeviceInfo("cpu", "cpu"),
        to_wav=_fake_to_wav,
        activity_from_file=lambda path: VocalActivity([], 0.05, -50.0),
        duration_probe=_fake_duration,
    )
    result = pipeline.run(
        _write_source(tmp_path), artist="a", title="t", duration_sec=60, config=_pipeline_config(tmp_path)
    )
    assert result.prediction.applied is False
    assert result.prediction.error == "TimeoutError: slow"
    assert result.lyrics.lines[0].text == "word0"


def test_pipeline_without_llm_keeps_raw_transcript(tmp_path):
    pipeline = NeuralKaraokePipeline(
        separator=FakeSeparator(),
        transcriber=FakeTranscriber(_transcript()),
        device_probe=lambda: DeviceInfo("cpu", "cpu"),
        to_wav=_fake_to_wav,
        activity_from_file=lambda path: VocalActivity([], 0.05, -50.0),
        duration_probe=_fake_duration,
    )
    result = pipeline.run(
        _write_source(tmp_path), artist="a", title="t", duration_sec=60, config=_pipeline_config(tmp_path)
    )
    assert result.prediction.applied is False
    assert result.prediction.error is None
    assert result.lyrics.lines[0].text == "word0"


def test_pipeline_raw_whisper_skips_the_llm_and_keeps_the_transcript(tmp_path):
    predictor = FakePredictor()
    pipeline = NeuralKaraokePipeline(
        separator=FakeSeparator(),
        transcriber=FakeTranscriber(_transcript()),
        predictor=predictor,
        device_probe=lambda: DeviceInfo("cpu", "cpu"),
        to_wav=_fake_to_wav,
        activity_from_file=lambda path: VocalActivity([], 0.05, -50.0),
        duration_probe=_fake_duration,
    )
    result = pipeline.run(
        _write_source(tmp_path),
        artist="a",
        title="t",
        duration_sec=60,
        config=_pipeline_config(
            tmp_path,
            lyrics_source="raw_whisper",
            llm_base_url="http://llm/v1",
            llm_model="m",
        ),
    )
    assert predictor.calls == []
    assert result.prediction.applied is False
    assert result.lyrics.lines[0].text == "word0"


def test_pipeline_llm_refine_calls_the_llm_and_changes_the_lines(tmp_path):
    predictor = FakePredictor(transform=str.upper)
    pipeline = NeuralKaraokePipeline(
        separator=FakeSeparator(),
        transcriber=FakeTranscriber(_transcript()),
        predictor=predictor,
        device_probe=lambda: DeviceInfo("cpu", "cpu"),
        to_wav=_fake_to_wav,
        activity_from_file=lambda path: VocalActivity([], 0.05, -50.0),
        duration_probe=_fake_duration,
    )
    result = pipeline.run(
        _write_source(tmp_path),
        artist="a",
        title="t",
        duration_sec=60,
        config=_pipeline_config(tmp_path, lyrics_source="llm_refine"),
    )
    assert len(predictor.calls) == 1
    assert result.prediction.applied is True
    assert result.lyrics.lines[0].text == "WORD0"


def test_pipeline_raw_whisper_vs_llm_refine_over_http(tmp_path):
    requests: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(str(request.url))
        payload = json.loads(json.loads(request.content)["messages"][1]["content"])
        lines = [
            {"first": index, "last": index, "text": f"refined{index}"}
            for index in range(len(payload["words"]))
        ]
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps({"lines": lines})}}]}
        )

    def run(folder, *, llm=True, **overrides):
        Path(folder).mkdir(parents=True, exist_ok=True)
        values = (
            {"llm_base_url": "http://127.0.0.1:8081/v1", "llm_model": "Qwen4"} if llm else {}
        )
        values.update(overrides)
        predictor = (
            OpenAICompatiblePredictor(
                "http://127.0.0.1:8081/v1", "Qwen4", transport=httpx.MockTransport(handler)
            )
            if llm
            else None
        )
        pipeline = NeuralKaraokePipeline(
            separator=FakeSeparator(),
            transcriber=FakeTranscriber(_transcript()),
            predictor=predictor,
            device_probe=lambda: DeviceInfo("cpu", "cpu"),
            to_wav=_fake_to_wav,
            activity_from_file=lambda path: VocalActivity([], 0.05, -50.0),
            duration_probe=_fake_duration,
        )
        return pipeline.run(
            _write_source(folder),
            artist="a",
            title="t",
            duration_sec=60,
            config=_pipeline_config(folder, **values),
        )

    raw_transcript = [f"word{index}" for index in range(9)]

    raw = run(tmp_path / "raw", lyrics_source="raw_whisper")
    assert requests == []
    assert raw.prediction.applied is False
    assert raw.prediction.model is None
    assert [line.text for line in raw.lyrics.lines] == raw_transcript

    # Without an LLM the default mode also keeps the raw transcript: raw mode adds no drift.
    baseline = run(tmp_path / "baseline", llm=False)
    assert requests == []
    assert baseline.prediction.applied is False
    assert baseline.lyrics.model_dump() == raw.lyrics.model_dump()

    refined = run(tmp_path / "refine", lyrics_source="llm_refine")
    assert requests == ["http://127.0.0.1:8081/v1/chat/completions"]
    assert refined.prediction.applied is True
    assert refined.prediction.model == "Qwen4"
    assert refined.lyrics.synced is True
    assert [line.text for line in refined.lyrics.lines] == [
        f"refined{index}" for index in range(9)
    ]


def test_default_lyrics_source_matches_the_previous_behaviour(tmp_path):
    assert _pipeline_config(tmp_path).lyrics_source == "llm_refine"

    predictor = FakePredictor(transform=str.upper)
    pipeline = NeuralKaraokePipeline(
        separator=FakeSeparator(),
        transcriber=FakeTranscriber(_transcript()),
        predictor=predictor,
        device_probe=lambda: DeviceInfo("cpu", "cpu"),
        to_wav=_fake_to_wav,
        activity_from_file=lambda path: VocalActivity([], 0.05, -50.0),
        duration_probe=_fake_duration,
    )
    configured = pipeline.run(
        _write_source(tmp_path),
        artist="a",
        title="t",
        duration_sec=60,
        config=_pipeline_config(tmp_path / "configured", llm_base_url="http://llm/v1", llm_model="m"),
    )
    assert len(predictor.calls) == 1
    assert configured.prediction.applied is True
    assert configured.lyrics.lines[0].text == "WORD0"

    plain = NeuralKaraokePipeline(
        separator=FakeSeparator(),
        transcriber=FakeTranscriber(_transcript()),
        device_probe=lambda: DeviceInfo("cpu", "cpu"),
        to_wav=_fake_to_wav,
        activity_from_file=lambda path: VocalActivity([], 0.05, -50.0),
        duration_probe=_fake_duration,
    )
    kept = plain.run(
        _write_source(tmp_path),
        artist="a",
        title="t",
        duration_sec=60,
        config=_pipeline_config(tmp_path / "plain"),
    )
    assert kept.prediction.applied is False
    assert kept.prediction.error is None
    assert kept.lyrics.lines[0].text == "word0"


def test_cli_lyrics_source_defaults_without_llm_env(monkeypatch):
    for name in ("SINGSONG_LLM_BASE_URL", "SINGSONG_LLM_MODEL", "SINGSONG_LLM_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    base = ["--video-id", "wi1zMj-RXlU", "--artist", "Bad Suns", "--title", "Twenty Years",
            "--duration", "162", "--out", "out"]
    default = config_from_args(build_parser().parse_args(base))
    assert default.lyrics_source == "llm_refine"
    assert default.llm_base_url is None and default.llm_model is None and default.llm_api_key is None
    refine = config_from_args(build_parser().parse_args([*base, "--lyrics-source", "llm_refine"]))
    assert refine.lyrics_source == "llm_refine"
    assert refine.llm_base_url is None and refine.llm_model is None


def test_pipeline_silence_gate_and_noise_lines_apply_to_transcript(tmp_path):
    transcript = words(
        ("Thank", 0.0, 0.2), ("you", 0.2, 0.4), ("for", 0.4, 0.6), ("watching.", 0.6, 0.9),
        *[(f"line{index}", 1.0 + index * 2.0, 1.4 + index * 2.0) for index in range(8)],
        ("ghost", 40.0, 40.4),
    )
    pipeline = NeuralKaraokePipeline(
        separator=FakeSeparator(),
        transcriber=FakeTranscriber(transcript),
        device_probe=lambda: DeviceInfo("cpu", "cpu"),
        to_wav=_fake_to_wav,
        activity_from_file=lambda path: VocalActivity(
            [(-15.0 if index < 800 else -80.0) for index in range(1000)], 0.05, -50.0
        ),
        duration_probe=_fake_duration,
    )
    result = pipeline.run(
        _write_source(tmp_path), artist="a", title="t", duration_sec=60, config=_pipeline_config(tmp_path)
    )
    texts = [line.text for line in result.lyrics.lines]
    assert texts[0] == "line0"
    assert not any("Thank" in text or "ghost" in text for text in texts)
    assert len(texts) == 8


def test_pipeline_uses_configured_llm_endpoint(tmp_path, monkeypatch):
    created = {}

    def fake_predictor(config):
        created["base_url"] = config.llm_base_url
        created["model"] = config.llm_model
        return None

    pipeline = NeuralKaraokePipeline(
        separator=FakeSeparator(),
        transcriber=FakeTranscriber(_transcript()),
        device_probe=lambda: DeviceInfo("cpu", "cpu"),
        to_wav=_fake_to_wav,
        activity_from_file=lambda path: VocalActivity([], 0.05, -50.0),
        duration_probe=_fake_duration,
    )
    monkeypatch.setattr(pipeline, "_predictor_for", fake_predictor)
    pipeline.run(
        _write_source(tmp_path),
        artist="a",
        title="t",
        duration_sec=60,
        config=_pipeline_config(tmp_path, llm_base_url="http://llm/v1", llm_model="m"),
    )
    assert created == {"base_url": "http://llm/v1", "model": "m"}


def test_run_for_video_downloads_through_gateway(tmp_path):
    fetched = []
    audio = tmp_path / "cache" / "vid.webm"
    audio.parent.mkdir(parents=True)
    audio.write_bytes(b"audio")

    class FakeGateway:
        def fetch_audio(self, video_id):
            fetched.append(video_id)
            return audio

    pipeline = NeuralKaraokePipeline(
        separator=FakeSeparator(),
        transcriber=FakeTranscriber(_transcript()),
        device_probe=lambda: DeviceInfo("cpu", "cpu"),
        to_wav=_fake_to_wav,
        activity_from_file=lambda path: VocalActivity([], 0.05, -50.0),
        duration_probe=_fake_duration,
    )
    result = pipeline.run_for_video(
        "wi1zMj-RXlU",
        artist="Bad Suns",
        title="Twenty Years",
        duration_sec=161,
        config=_pipeline_config(tmp_path),
        youtube=FakeGateway(),
    )
    assert fetched == ["wi1zMj-RXlU"]
    assert result.video_id == "wi1zMj-RXlU"
    assert result.duration_sec == 161.0


def test_build_predictor_returns_none_without_llm_config(tmp_path):
    pipeline = NeuralKaraokePipeline()
    assert pipeline._predictor_for(_pipeline_config(tmp_path)) is None
    predictor = pipeline._predictor_for(
        _pipeline_config(
            tmp_path, llm_base_url="http://localhost:8081/v1", llm_model="local", llm_disable_thinking=True
        )
    )
    assert isinstance(predictor, OpenAICompatiblePredictor)
    assert predictor.disable_thinking is True
    assert (
        pipeline._predictor_for(
            _pipeline_config(
                tmp_path,
                lyrics_source="raw_whisper",
                llm_base_url="http://localhost:8081/v1",
                llm_model="local",
            )
        )
        is None
    )


def test_cli_lyrics_source_overrides_the_llm_env(monkeypatch):
    monkeypatch.setenv("SINGSONG_LLM_BASE_URL", "http://127.0.0.1:8081/v1")
    monkeypatch.setenv("SINGSONG_LLM_MODEL", "Qwen4")
    base = ["--video-id", "wi1zMj-RXlU", "--artist", "Bad Suns", "--title", "Twenty Years",
            "--duration", "162", "--out", "out"]
    raw = config_from_args(build_parser().parse_args([*base, "--lyrics-source", "raw_whisper"]))
    assert raw.lyrics_source == "raw_whisper"
    assert raw.llm_base_url is None and raw.llm_model is None
    refined = config_from_args(build_parser().parse_args([*base, "--lyrics-source", "llm_refine"]))
    assert refined.lyrics_source == "llm_refine"
    assert refined.llm_base_url == "http://127.0.0.1:8081/v1"
    assert refined.llm_model == "Qwen4"
    default = config_from_args(build_parser().parse_args(base))
    assert default.lyrics_source == "llm_refine"
    assert default.llm_base_url == "http://127.0.0.1:8081/v1"
    no_llm = config_from_args(build_parser().parse_args([*base, "--no-llm"]))
    assert no_llm.lyrics_source == "raw_whisper"
    assert no_llm.llm_base_url is None


# --- CLI config -------------------------------------------------------------


def test_cli_config_reads_llm_settings_from_env(monkeypatch):
    monkeypatch.setenv("SINGSONG_LLM_BASE_URL", "http://127.0.0.1:8081/v1")
    monkeypatch.setenv("SINGSONG_LLM_MODEL", "Qwen4")
    monkeypatch.setenv("SINGSONG_LLM_API_KEY", "key")
    args = build_parser().parse_args(
        ["--video-id", "wi1zMj-RXlU", "--artist", "Bad Suns", "--title", "Twenty Years",
         "--duration", "162", "--out", "out"]
    )
    config = config_from_args(args)
    assert config.llm_base_url == "http://127.0.0.1:8081/v1"
    assert config.llm_model == "Qwen4"
    assert config.llm_api_key == "key"
    assert config.output_dir == Path("out")

    args = build_parser().parse_args(
        ["--video-id", "x", "--artist", "a", "--title", "t", "--duration", "1", "--out", "o", "--no-llm"]
    )
    config = config_from_args(args)
    assert config.llm_base_url is None and config.llm_model is None and config.llm_api_key is None


def test_cli_rejects_incomplete_song_arguments(capsys):
    with pytest.raises(SystemExit) as excinfo:
        neural_karaoke.main(["--out", "out"])
    assert excinfo.value.code == 2
    with pytest.raises(SystemExit) as excinfo:
        neural_karaoke.main(["--video-id", "wi1zMj-RXlU", "--out", "out"])
    assert excinfo.value.code == 2
    assert "provide --video-id or --audio" in capsys.readouterr().err


def test_cli_requires_out_for_song_runs(capsys):
    with pytest.raises(SystemExit) as excinfo:
        neural_karaoke.main(["--audio", "x.wav"])
    assert excinfo.value.code == 2
    assert "--out is required" in capsys.readouterr().err


def test_cli_prefetch_separation_model_runs_without_out(tmp_path, capsys, monkeypatch):
    models = tmp_path / "models"
    calls = {}

    monkeypatch.setattr(
        NeuralKaraokePipeline,
        "resolve_device",
        lambda self, requested: DeviceInfo(kind="cuda", name="RTX", vram_mb=12287),
    )

    def fake_prefetch(models_dir, *, device, separation_model, report=None, **kwargs):
        calls["models_dir"] = Path(models_dir)
        calls["separation_model"] = separation_model
        calls["device"] = device.kind
        report("separation")
        return True

    monkeypatch.setattr(neural_karaoke, "prefetch_separation_model", fake_prefetch)
    assert (
        neural_karaoke.main(["--prefetch-separation-model", "--models-dir", str(models)]) == 0
    )
    out = capsys.readouterr().out
    assert neural_karaoke.PREFETCH_PREFIX + "separation" in out
    summary = json.loads(out[out.index("{"):])
    assert summary["separation_model"] == ROFORMER_MODEL
    assert summary["fetched"] is True
    assert calls == {"models_dir": models, "separation_model": ROFORMER_MODEL, "device": "cuda"}


def test_cli_separation_prefetch_failure_returns_one(monkeypatch):
    def refuse(self, requested):
        raise RuntimeError("CUDA requested but PyTorch cannot see a CUDA device")

    monkeypatch.setattr(NeuralKaraokePipeline, "resolve_device", refuse)
    assert neural_karaoke.main(["--prefetch-separation-model", "--device", "cuda"]) == 1


def test_cli_cpu_device_hides_cuda_before_torch_loads(monkeypatch):
    monkeypatch.delenv("CUDA_VISIBLE_DEVICES", raising=False)
    calls = []

    def fake_run(self, audio_path, *, artist, title, duration_sec, config, video_id=None):
        calls.append((audio_path, config.device))
        raise RuntimeError("stop after config")

    monkeypatch.setattr(NeuralKaraokePipeline, "run", fake_run)
    assert neural_karaoke.main(["--audio", "x.wav", "--out", "out", "--device", "cpu"]) == 1
    import os

    assert os.environ["CUDA_VISIBLE_DEVICES"] == "-1"
    assert calls and calls[0][1] == "cpu"


def test_probe_duration_rejects_missing_file(tmp_path):
    with pytest.raises(RuntimeError, match="could not read duration"):
        probe_duration(tmp_path / "missing.wav")


def test_whisper_transcriber_release_clears_cached_models():
    transcriber = neural_karaoke.WhisperTranscriber(Path("models"))
    transcriber._models[("m", "int8", "cpu")] = object()
    transcriber.release()
    assert transcriber._models == {}


def test_release_cuda_memory_is_safe_without_torch():
    neural_karaoke.release_cuda_memory()


def test_audio_separator_backend_is_lazy_import_safe():
    # Constructing the backend must not import audio-separator/torch.
    backend = AudioSeparatorBackend(Path("models"))
    assert backend.models_dir == Path("models")


def test_audio_separator_backend_enables_native_fp16_for_cuda_roformer_only(tmp_path, monkeypatch):
    import types

    init_kwargs = []

    class FakeAudioSeparator:
        def __init__(self, **kwargs):
            init_kwargs.append(kwargs)

        def load_model(self, model_filename):
            self.model_filename = model_filename

        def separate(self, wav_path, custom_output_names=None):
            out = Path(init_kwargs[-1]["output_dir"])
            (out / "vocals.wav").write_bytes(b"v")
            (out / "instrumental.wav").write_bytes(b"i")
            return ["vocals.wav", "instrumental.wav"]

    package = types.ModuleType("audio_separator")
    package.__path__ = []
    module = types.ModuleType("audio_separator.separator")
    module.Separator = FakeAudioSeparator
    monkeypatch.setitem(sys.modules, "audio_separator", package)
    monkeypatch.setitem(sys.modules, "audio_separator.separator", module)

    backend = AudioSeparatorBackend(tmp_path / "models")
    wav = tmp_path / "song.wav"
    wav.write_bytes(b"wav")
    cuda = DeviceInfo("cuda", "RTX 3080 Ti", 12288)

    backend.separate(wav, tmp_path / "cuda", model=ROFORMER_MODEL, device=cuda)
    backend.separate(wav, tmp_path / "cpu", model=ROFORMER_MODEL, device=DeviceInfo("cpu", "cpu"))
    backend.separate(wav, tmp_path / "mdx", model=MDX_MODEL, device=cuda)

    assert [call["use_native_fp16"] for call in init_kwargs] == [True, False, False]


# --- progress reporting and instrumental-only -------------------------------


def test_progress_iterator_reports_cumulative_fraction():
    seen = []
    items = list(neural_karaoke.progress_iterator(seen.append, [10, 20, 30, 40]))
    assert items == [10, 20, 30, 40]
    assert seen == [0.25, 0.5, 0.75, 1.0]
    assert list(neural_karaoke.progress_iterator(seen.append, None)) == []


def test_pipeline_reports_stage_progress(tmp_path):
    events = []

    class ProgressSeparator(FakeSeparator):
        def separate(self, wav_path, output_dir, *, model, device, on_progress=None):
            if on_progress is not None:
                on_progress(0.5)
                on_progress(1.0)
            return super().separate(wav_path, output_dir, model=model, device=device)

    pipeline = NeuralKaraokePipeline(
        separator=ProgressSeparator(),
        transcriber=FakeTranscriber(_transcript()),
        predictor=FakePredictor(),
        device_probe=lambda: DeviceInfo("cpu", "cpu"),
        to_wav=_fake_to_wav,
        activity_from_file=lambda path: VocalActivity([], 0.05, -50.0),
        duration_probe=_fake_duration,
    )
    config = _pipeline_config(
        tmp_path, progress=lambda fraction, stage: events.append((stage, fraction))
    )
    result = pipeline.run(
        _write_source(tmp_path), artist="a", title="t", duration_sec=60, config=config
    )
    stages = [stage for stage, _ in events]
    ordered = [stage for index, stage in enumerate(stages) if index == 0 or stage != stages[index - 1]]
    assert ordered == ["decode", "separate", "transcribe", "predict"]
    for stage in set(stages):
        fractions = [fraction for name, fraction in events if name == stage]
        assert fractions == sorted(fractions), stage
        assert fractions[0] == 0.0 and fractions[-1] == 1.0, stage
    assert ("separate", 0.5) in events
    assert result.tier == "vocal_synced"


def test_pipeline_instrumental_only_skips_transcription_and_prediction(tmp_path):
    events = []
    transcriber = FakeTranscriber(_transcript())
    predictor = FakePredictor()
    pipeline = NeuralKaraokePipeline(
        separator=FakeSeparator(),
        transcriber=transcriber,
        predictor=predictor,
        device_probe=lambda: DeviceInfo("cpu", "cpu"),
        to_wav=_fake_to_wav,
        activity_from_file=lambda path: VocalActivity([], 0.05, -50.0),
        duration_probe=_fake_duration,
    )
    out_dir = tmp_path / "only"
    config = _pipeline_config(
        tmp_path,
        output_dir=out_dir,
        instrumental_only=True,
        progress=lambda fraction, stage: events.append((stage, fraction)),
    )
    result = pipeline.run(
        _write_source(tmp_path), artist="a", title="t", duration_sec=60, config=config
    )
    assert transcriber.calls == [] and predictor.calls == []
    assert result.transcription is None and result.prediction is None
    assert result.tier is None and result.lyrics is None
    assert result.lyrics_path is None and result.lrc_path is None
    assert result.separation.instrumental_path.endswith("instrumental.wav")
    assert {stage for stage, _ in events} == {"decode", "separate"}
    assert events[0] == ("decode", 0.0)
    assert events[-1] == ("separate", 1.0)
    report = json.loads((out_dir / "report.json").read_text(encoding="utf-8"))
    assert report["lyrics"] is None
    assert report["transcription"] is None
    assert not (out_dir / "transcript_raw.txt").exists()


def test_cli_config_enables_progress_and_instrumental_only(capsys):
    args = build_parser().parse_args(
        ["--video-id", "wi1zMj-RXlU", "--artist", "a", "--title", "t", "--duration", "1",
         "--out", "o", "--progress-stdout", "--instrumental-only"]
    )
    config = config_from_args(args)
    assert config.instrumental_only is True
    assert config.progress is neural_karaoke._stdout_progress
    config.progress(0.5, "separate")
    line = capsys.readouterr().out.strip()
    assert line.startswith("@@progress ")
    assert json.loads(line[len("@@progress "):]) == {"fraction": 0.5, "stage": "separate"}
    default = config_from_args(build_parser().parse_args(["--out", "o"]))
    assert default.progress is None and default.instrumental_only is False


def test_stdout_progress_carries_the_device_hint(capsys):
    neural_karaoke._stdout_progress(0.0, "decode", device="cuda")
    line = capsys.readouterr().out.strip()
    assert line.startswith(neural_karaoke.PROGRESS_PREFIX)
    assert json.loads(line[len(neural_karaoke.PROGRESS_PREFIX):]) == {
        "fraction": 0.0,
        "stage": "decode",
        "device": "cuda",
    }


def test_progress_printer_repeats_the_last_line_while_the_cli_is_silent(capsys):
    printer = neural_karaoke.ProgressPrinter(interval_sec=0.01)
    printer.report(0.5, "separate")
    printer.start()
    try:
        deadline = time.monotonic() + 2
        lines: list[str] = []
        while time.monotonic() < deadline and len(lines) < 3:
            lines.extend(line for line in capsys.readouterr().out.splitlines() if line)
            time.sleep(0.01)
    finally:
        printer.stop()
    parsed = [json.loads(line[len(neural_karaoke.PROGRESS_PREFIX):]) for line in lines]
    assert parsed[0] == {"fraction": 0.5, "stage": "separate"}
    assert {"fraction": 0.5, "stage": "separate"} in parsed[1:]


def test_monotonic_progress_drops_rewinds_and_repeats():
    seen = []
    report = neural_karaoke._monotonic_progress(seen.append)
    for value in (0.2, 0.5, 0.1, 0.5, 1.0, 0.9):
        report(value)
    assert seen == [0.2, 0.5, 1.0]


def test_skip_unused_match_mix_removes_the_discarded_mdx_second_demix():
    class FakeMdxSeparator:
        def __init__(self, invert=False):
            self.invert_using_spec = invert
            self.calls = []

        def demix(self, mix, is_match_mix=False):
            self.calls.append(is_match_mix)
            return "raw-mix" if is_match_mix else "primary"

    module = types.SimpleNamespace(MDXSeparator=FakeMdxSeparator)
    restore = neural_karaoke._skip_unused_match_mix(module)
    assert restore is not None
    plain = FakeMdxSeparator()
    assert plain.demix("mix") == "primary"
    assert plain.demix("mix", is_match_mix=True) is None
    assert plain.calls == [False]
    inverting = FakeMdxSeparator(invert=True)
    assert inverting.demix("mix", is_match_mix=True) == "raw-mix"
    restore()
    assert plain.demix("mix", is_match_mix=True) == "raw-mix"
    assert neural_karaoke._skip_unused_match_mix(types.SimpleNamespace()) is None


def test_cli_entry_hard_exits_so_a_hung_teardown_cannot_block_the_worker(tmp_path):
    import subprocess
    import time

    source = Path(__file__).resolve().parent.parent / "neural_karaoke" / "run.py"
    (tmp_path / "run.py").write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    package = tmp_path / "singsong"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "neural_karaoke.py").write_text(
        "import atexit, time\n"
        "def main():\n"
        "    atexit.register(lambda: time.sleep(60))\n"
        "    return 3\n",
        encoding="utf-8",
    )
    started = time.monotonic()
    completed = subprocess.run(
        [sys.executable, str(tmp_path / "run.py")],
        capture_output=True,
        text=True,
        timeout=20,
        cwd=str(tmp_path),
    )
    assert completed.returncode == 3
    assert time.monotonic() - started < 10


# --- web lyrics research ----------------------------------------------------


def test_cli_web_lyrics_flag_defaults_off_and_parses():
    base = [
        "--video-id", "wi1zMj-RXlU", "--artist", "Bad Suns", "--title", "Twenty Years",
        "--duration", "162", "--out", "out",
    ]
    assert config_from_args(build_parser().parse_args(base)).web_lyrics is False
    assert config_from_args(build_parser().parse_args([*base, "--web-lyrics"])).web_lyrics is True


class FakeResearcher:
    def __init__(self, hit=None, error=None):
        self.hit = hit
        self.error = error
        self.calls = []

    def research(self, artist, title, transcript):
        self.calls.append((artist, title, transcript))
        if self.error is not None:
            raise self.error
        return self.hit


WEB_TEXT = "\n".join(f"Line{line}word0 Line{line}word1 Line{line}word2" for line in range(9))


def _web_words():
    return words(
        *[
            (f"Line{line}word{token}", 1.0 + line * 10.0 + token * 2.0, 1.4 + line * 10.0 + token * 2.0)
            for line in range(9)
            for token in range(3)
        ]
    )


def _web_hit(text=WEB_TEXT):
    return WebLyricsHit(
        text=text,
        url="https://genius.com/demo-artist-web-lyrics",
        title="Web by Artist",
        matched_words=18,
        matched_bigrams=18,
        recall=0.9,
        precision=0.9,
    )


def _web_pipeline(researcher, predictor=None):
    return NeuralKaraokePipeline(
        separator=FakeSeparator(),
        transcriber=FakeTranscriber(_web_words()),
        predictor=predictor or FakePredictor(),
        web_researcher=researcher,
        device_probe=lambda: DeviceInfo("cuda", "RTX 3080 Ti", 12288),
        to_wav=_fake_to_wav,
        activity_from_file=lambda path: VocalActivity([], 0.05, -50.0),
        duration_probe=_fake_duration,
    )


def test_pipeline_web_lyrics_anchors_found_text_and_skips_text_engines(tmp_path):
    researcher = FakeResearcher(hit=_web_hit())
    predictor = FakePredictor()
    pipeline = _web_pipeline(researcher, predictor)
    config = _pipeline_config(tmp_path, web_lyrics=True, lyrics_source="llm_refine")
    result = pipeline.run(
        _write_source(tmp_path), artist="Artist", title="Web", duration_sec=120, config=config
    )
    assert result.lyrics is not None
    assert result.lyrics.source == "web-lyrics"
    assert [line.text for line in result.lyrics.lines] == WEB_TEXT.splitlines()
    assert result.lyrics.lines[0].start_sec == 1.0
    assert result.lyrics.lines[8].start_sec == 81.0
    assert result.tier == "vocal_synced"
    assert predictor.calls == []
    assert researcher.calls == [("Artist", "Web", " ".join(word.text for word in _web_words()))]
    assert result.transcription.text_model == "web-lyrics"
    assert result.transcription.web is not None
    assert result.transcription.web.url == "https://genius.com/demo-artist-web-lyrics"
    report = json.loads((tmp_path / "out" / "report.json").read_text(encoding="utf-8"))
    assert report["transcription"]["web"]["url"] == "https://genius.com/demo-artist-web-lyrics"


def test_pipeline_web_lyrics_miss_keeps_the_generation_path(tmp_path):
    researcher = FakeResearcher(hit=None)
    predictor = FakePredictor()
    pipeline = _web_pipeline(researcher, predictor)
    config = _pipeline_config(tmp_path, web_lyrics=True)
    result = pipeline.run(
        _write_source(tmp_path), artist="Artist", title="Web", duration_sec=120, config=config
    )
    assert result.lyrics.source == "neural-karaoke"
    assert result.lyrics.lines[0].text == "LINE0WORD0"
    assert len(predictor.calls) == 1
    assert result.transcription.web is None
    assert result.transcription.text_model is None


def test_pipeline_web_lyrics_anchor_failure_falls_back_to_generation(tmp_path):
    unmatched = "\n".join(f"unmatched chorus line {index}" for index in range(9))
    researcher = FakeResearcher(hit=_web_hit(text=unmatched))
    predictor = FakePredictor()
    pipeline = _web_pipeline(researcher, predictor)
    config = _pipeline_config(tmp_path, web_lyrics=True)
    result = pipeline.run(
        _write_source(tmp_path), artist="Artist", title="Web", duration_sec=120, config=config
    )
    assert result.lyrics.source == "neural-karaoke"
    assert len(predictor.calls) == 1
    assert result.transcription.web is None


def test_pipeline_web_lyrics_research_error_is_tolerated(tmp_path):
    researcher = FakeResearcher(error=RuntimeError("genius down"))
    predictor = FakePredictor()
    pipeline = _web_pipeline(researcher, predictor)
    config = _pipeline_config(tmp_path, web_lyrics=True)
    result = pipeline.run(
        _write_source(tmp_path), artist="Artist", title="Web", duration_sec=120, config=config
    )
    assert result.lyrics.source == "neural-karaoke"
    assert len(predictor.calls) == 1


def test_pipeline_web_lyrics_disabled_skips_research(tmp_path):
    researcher = FakeResearcher(hit=_web_hit())
    pipeline = _web_pipeline(researcher)
    config = _pipeline_config(tmp_path)
    result = pipeline.run(
        _write_source(tmp_path), artist="Artist", title="Web", duration_sec=120, config=config
    )
    assert researcher.calls == []
    assert result.lyrics.source == "neural-karaoke"
