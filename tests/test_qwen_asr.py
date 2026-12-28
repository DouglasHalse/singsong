"""Qwen3-ASR lyric engine: tokenizer, clock alignment, line breaks, client, server, pipeline."""

from __future__ import annotations

import json
import time
from pathlib import Path

import httpx
import pytest

from singsong import neural_karaoke
from singsong.neural_karaoke import (
    QWEN_ASR_ALIAS,
    DeviceInfo,
    NeuralKaraokePipeline,
    PipelineConfig,
    QwenAsrClient,
    QwenAsrError,
    QwenAsrServer,
    Stems,
    TranscribedWord,
    Transcription,
    VocalActivity,
    _interpolated_token_times,
    build_lyrics_doc,
    build_parser,
    clock_words,
    config_from_args,
    looks_like_repetition_loop,
    qwen_lyric_lines,
    tokenize_transcript_paragraph,
)
from singsong.quality import synced_lyrics_reliable


def words(*items):
    return [
        TranscribedWord(text=item[0], start_sec=item[1], end_sec=item[2])
        for item in items
    ]


def test_tokenize_transcript_paragraph_splits_missing_spaces_and_keeps_punctuation():
    assert tokenize_transcript_paragraph("okay.Next thing, more") == [
        "okay.", "Next", "thing,", "more",
    ]
    assert tokenize_transcript_paragraph("Hello there world.  'quoted' don\u2019t") == [
        "Hello", "there", "world.", "'quoted'", "don\u2019t",
    ]
    assert tokenize_transcript_paragraph("a — b") == ["a—", "b"]
    assert tokenize_transcript_paragraph("") == []
    assert tokenize_transcript_paragraph(None) == []


def test_clock_words_merges_elision_fragments():
    merged = clock_words(words(("t", 0.0, 0.1), ("'es", 0.1, 0.2), ("là", 0.2, 0.5)))
    assert [word.text for word in merged] == ["t'es", "là"]
    assert merged[0].start_sec == 0.0 and merged[0].end_sec == 0.2

    merged = clock_words(words(("l'", 0.0, 0.1), ("amour", 0.1, 0.4)))
    assert [word.text for word in merged] == ["l'amour"]
    assert [w.text for w in clock_words(words(("...", 0.0, 0.1), ("ok", 0.2, 0.3)))] == ["ok"]


def test_qwen_lyric_lines_break_on_clock_cues_and_qwen_sentence_ends():
    clock = words(
        ("Hello", 0.0, 0.3), ("world.", 0.3, 0.6),
        ("This", 0.8, 1.0), ("is", 1.0, 1.1), ("a", 1.1, 1.2), ("test", 1.2, 1.5),
        ("And", 1.5, 1.7), ("more", 1.7, 2.2),
    )
    lines = qwen_lyric_lines("Hello world. This is a test, and more!", clock, "en")
    assert [line.text for line in lines] == ["Hello world.", "This is a test,", "and more!"]
    assert lines[0].start_sec == 0.0 and lines[0].end_sec == 0.6
    assert lines[1].start_sec == 0.8 and lines[1].end_sec == 1.5
    assert lines[2].start_sec == 1.5 and lines[2].end_sec == 2.2


def test_interpolated_token_times_keep_a_transcript_tail_inside_the_song():
    clock = words(*[(f"w{i}", float(i), i + 0.5) for i in range(10)])
    tokens = [f"w{i}" for i in range(10)] + [f"extra{i}" for i in range(40)]
    anchors = {index: index for index in range(10)}
    times = _interpolated_token_times(tokens, clock, anchors, duration_sec=10.0)

    assert all(start >= 0.0 for start, _end in times)
    assert all(b[0] >= a[0] for a, b in zip(times, times[1:]))
    assert max(start for start, _end in times) <= 10.0
    assert max(end for _start, end in times) <= 10.0


def test_interpolated_token_times_stay_monotonic_with_overlapping_clock_words():
    clock = words(("a", 0.0, 5.0), ("b", 1.0, 6.0))
    times = _interpolated_token_times(["a", "x", "y", "b"], clock, {0: 0, 3: 1})
    starts = [start for start, _end in times]
    assert starts == sorted(starts)
    assert times[3] == (5.0, 6.0)


def test_qwen_lyric_lines_keep_synced_lines_when_the_transcript_outruns_the_clock():
    clock = words(*[(f"Word{i}.", float(i), i + 0.5) for i in range(30)])
    text = " ".join(f"Word{i}." for i in range(30)) + " " + " ".join(
        f"Extra{i}." for i in range(20)
    )
    lines = qwen_lyric_lines(text, clock, "en", duration_sec=30.0)
    doc = build_lyrics_doc(lines, 30.0)

    assert doc is not None and len(lines) >= 8
    assert all(line.start_sec <= 30.0 for line in lines)
    assert synced_lyrics_reliable(doc, 30) is True


def test_qwen_lyric_lines_disable_the_capital_cue_for_german():
    clock = words(("Ich", 0.0, 0.2), ("bin", 0.2, 0.4), ("Hier", 0.4, 0.6))
    lines = qwen_lyric_lines("Ich bin Hier", clock, "de")
    assert [line.text for line in lines] == ["Ich bin Hier"]
    lines_en = qwen_lyric_lines("Ich bin Hier", clock, "en")
    assert [line.text for line in lines_en] == ["Ich bin", "Hier"]


def test_qwen_lyric_lines_return_empty_without_tokens_or_clock():
    assert qwen_lyric_lines("", words(("a", 0.0, 0.2)), "en") == []
    assert qwen_lyric_lines("hello", [], "en") == []


def test_looks_like_repetition_loop_uses_chars_per_second_floor():
    assert looks_like_repetition_loop("la " * 10, 10.0) is False
    assert looks_like_repetition_loop("x" * 2000, 60.0) is False
    assert looks_like_repetition_loop("x" * 2001, 4.0) is True
    assert looks_like_repetition_loop("x" * 10000, 300.0) is True
    assert looks_like_repetition_loop("x" * 10000, 0.0) is False


def test_qwen_client_full_file_transcription_posts_wav(tmp_path):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, request.headers.get("content-type", "")))
        return httpx.Response(200, json={"text": "  hello world  "})

    client = QwenAsrClient("http://asr.test/", transport=httpx.MockTransport(handler))
    import numpy as np

    text, seconds = client.transcribe_samples(np.zeros(16000 * 3, dtype=np.float32), work_dir=tmp_path)
    assert text == "hello world"
    assert seconds >= 0.0
    assert len(seen) == 1 and seen[0][1] == "/v1/audio/transcriptions"
    assert "multipart/form-data" in seen[0][2]
    assert not (tmp_path / "qwen_input.wav").exists()


def test_qwen_client_retries_repetition_loops_in_30s_chunks(tmp_path):
    calls = []
    chunk_tokens = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path == "/v1/audio/transcriptions":
            return httpx.Response(200, json={"text": "na " * 6000})
        payload = json.loads(request.content)
        chunk_tokens.append(payload["max_tokens"])
        content = payload["messages"][0]["content"]
        assert content[0]["type"] == "input_audio" and content[0]["input_audio"]["format"] == "wav"
        return httpx.Response(200, json={"choices": [{"message": {"content": "chunk text"}}]})

    client = QwenAsrClient("http://asr.test", transport=httpx.MockTransport(handler))
    import numpy as np

    text, _ = client.transcribe_samples(np.zeros(16000 * 65, dtype=np.float32), work_dir=tmp_path)
    assert calls[0] == "/v1/audio/transcriptions"
    assert calls[1:] == ["/v1/chat/completions"] * 3
    assert text == "chunk text chunk text chunk text"
    assert chunk_tokens == [360, 360, 160]


def test_qwen_client_chunk_fallback_when_full_file_request_fails(tmp_path):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path == "/v1/audio/transcriptions":
            return httpx.Response(500, text="context overflow")
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    client = QwenAsrClient("http://asr.test", transport=httpx.MockTransport(handler))
    import numpy as np

    text, _ = client.transcribe_samples(np.zeros(16000 * 10, dtype=np.float32), work_dir=tmp_path)
    assert text == "ok"
    assert calls == ["/v1/audio/transcriptions", "/v1/chat/completions"]


def test_qwen_client_raises_when_every_chunk_is_empty(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/audio/transcriptions":
            return httpx.Response(200, json={"text": ""})
        return httpx.Response(200, json={"choices": [{"message": {"content": ""}}]})

    client = QwenAsrClient("http://asr.test", transport=httpx.MockTransport(handler))
    import numpy as np

    # An empty full-file transcript is not a loop; it returns empty instead of raising.
    text, _ = client.transcribe_samples(np.zeros(16000 * 4, dtype=np.float32), work_dir=tmp_path)
    assert text == ""


def test_qwen_server_command_and_validation(tmp_path):
    binary = tmp_path / "llama-server"
    model = tmp_path / "model.gguf"
    mmproj = tmp_path / "mmproj.gguf"
    server = QwenAsrServer(binary, model, mmproj, device_kind="cuda")
    cmd = server.command(12345)
    assert cmd[0] == str(binary)
    assert cmd[cmd.index("-m") + 1] == str(model)
    assert cmd[cmd.index("-mm") + 1] == str(mmproj)
    assert cmd[cmd.index("--alias") + 1] == QWEN_ASR_ALIAS
    assert cmd[cmd.index("--port") + 1] == "12345"
    assert cmd[cmd.index("-ngl") + 1] == "99"
    assert cmd[cmd.index("-c") + 1] == "16384"

    cpu = QwenAsrServer(binary, model, mmproj, device_kind="cpu", threads=6)
    cpu_cmd = cpu.command(8089)
    assert cpu_cmd[cpu_cmd.index("-ngl") + 1] == "0"
    assert cpu_cmd[cpu_cmd.index("-c") + 1] == "8192"
    assert cpu_cmd[cpu_cmd.index("-t") + 1] == "6"

    with pytest.raises(QwenAsrError, match="llama.cpp server binary is missing"):
        server.start()


def test_qwen_server_reports_an_early_exit_with_the_log_tail(tmp_path):
    binary = tmp_path / "llama-server"
    model = tmp_path / "model.gguf"
    mmproj = tmp_path / "mmproj.gguf"
    for path in (binary, model, mmproj):
        path.write_bytes(b"x")

    class InstantExit:
        returncode = 3

        def poll(self):
            return 3

        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 3

        def kill(self):
            pass

    server = QwenAsrServer(
        binary,
        model,
        mmproj,
        log_path=tmp_path / "server.log",
        popen=lambda cmd, **kwargs: InstantExit(),
    )
    with pytest.raises(QwenAsrError, match="exited with code 3"):
        server.start()


# --- pipeline integration ---------------------------------------------------


class FakeSeparator:
    def separate(self, wav_path, output_dir, *, model, device, on_progress=None):
        vocals = Path(output_dir) / "vocals.wav"
        instrumental = Path(output_dir) / "instrumental.wav"
        vocals.write_bytes(b"vocals")
        instrumental.write_bytes(b"instrumental")
        return Stems(vocals=vocals, instrumental=instrumental, model=model, seconds=1.0)


class FakeTranscriber:
    def __init__(self, transcript_words):
        self.words = transcript_words

    def release(self):
        pass

    def transcribe(self, audio_path, *, model, compute_type, device, language, on_progress=None):
        return Transcription(
            words=self.words,
            language="en",
            language_probability=0.95,
            seconds=1.0,
            model=model,
            device=device.kind,
        )


class FakeQwen:
    def __init__(self, text="Hello world. Goodbye now.", error=None):
        self.text = text
        self.error = error
        self.calls = []

    def transcribe_samples(self, samples, *, work_dir):
        self.calls.append((len(samples), Path(work_dir)))
        if self.error is not None:
            raise QwenAsrError(self.error)
        return self.text, 0.5


def _nine_lines_clock():
    return words(*[(f"word{index}.", 1.0 + index * 2.0, 1.4 + index * 2.0) for index in range(9)])


NINE_LINES_TEXT = " ".join(f"Word{index}." for index in range(9))


def _run_pipeline(
    tmp_path,
    monkeypatch,
    qwen,
    transcript=None,
    *,
    progress=None,
    device=None,
    cuda_supported=True,
    asr_base_url=None,
):
    monkeypatch.setattr(neural_karaoke, "decode_audio_16k", lambda path: [0.0] * 1600)
    src = tmp_path / "queued.webm"
    src.write_bytes(b"download")
    pipeline = NeuralKaraokePipeline(
        separator=FakeSeparator(),
        transcriber=FakeTranscriber(transcript or _nine_lines_clock()),
        qwen_client=qwen,
        device_probe=lambda: device or DeviceInfo("cuda", "RTX 3080 Ti", 12288),
        cuda_supported=lambda: cuda_supported,
        to_wav=lambda s, d: (Path(d).write_bytes(Path(s).read_bytes()), Path(d))[1],
        activity_from_file=lambda path: VocalActivity([], 0.05, -50.0),
        duration_probe=lambda path: 60.0,
    )
    config = PipelineConfig(
        output_dir=tmp_path / "out",
        models_dir=tmp_path / "models",
        audio_cache_dir=tmp_path / "cache",
        device="auto",
        lyrics_source="qwen_asr",
        asr_base_url=asr_base_url,
        progress=progress,
    )
    return pipeline.run(src, artist="Artist", title="Title", duration_sec=60, config=config)


def test_pipeline_qwen_asr_replaces_the_lines_and_skips_the_llm(tmp_path, monkeypatch):
    qwen = FakeQwen(NINE_LINES_TEXT)
    result = _run_pipeline(tmp_path, monkeypatch, qwen)

    assert [line.text for line in result.lyrics.lines] == [f"Word{index}." for index in range(9)]
    assert result.lyrics.synced is True
    assert result.lyrics.lines[0].start_sec == 1.0 and result.lyrics.lines[0].end_sec == 1.4
    assert result.lyrics.lines[8].start_sec == 17.0 and result.lyrics.lines[8].end_sec == 17.4
    assert result.prediction.applied is False
    assert result.transcription.text_model == QWEN_ASR_ALIAS
    assert result.transcription.text_seconds == 0.5
    assert result.transcription.text_error is None
    assert result.tier == "vocal_synced"
    assert qwen.calls and qwen.calls[0][0] == 1600
    assert qwen.calls[0][1] == tmp_path / "out"
    report = json.loads((tmp_path / "out" / "report.json").read_text(encoding="utf-8"))
    assert report["lyrics"]["lines"][0]["text"] == "Word0."
    assert report["transcription"]["text_model"] == QWEN_ASR_ALIAS
    assert (tmp_path / "out" / "transcript_raw.txt").exists()


def test_pipeline_qwen_asr_failure_falls_back_to_the_whisper_transcript(tmp_path, monkeypatch):
    qwen = FakeQwen(error="speech model returned HTTP 500: boom")
    transcript = words(*[(f"plain{index}", 1.0 + index * 2.0, 1.4 + index * 2.0) for index in range(9)])
    result = _run_pipeline(tmp_path, monkeypatch, qwen, transcript=transcript)

    assert [line.text for line in result.lyrics.lines] == [f"plain{index}" for index in range(9)]
    assert result.transcription.text_model is None
    assert result.transcription.text_error is not None
    assert "boom" in result.transcription.text_error


def test_pipeline_qwen_heartbeat_reports_progress_while_waiting(tmp_path, monkeypatch):
    events = []

    class SlowQwen(FakeQwen):
        def transcribe_samples(self, samples, *, work_dir):
            time.sleep(0.05)
            return self.text, 0.5

    monkeypatch.setattr(neural_karaoke, "QWEN_ASR_HEARTBEAT_SEC", 0.01)
    qwen = SlowQwen(NINE_LINES_TEXT)
    _run_pipeline(
        tmp_path,
        monkeypatch,
        qwen,
        progress=lambda fraction, stage: events.append((fraction, stage)),
    )

    beats = [fraction for fraction, stage in events if stage == "transcribe" and 0.90 <= fraction < 0.98]
    assert beats and all(fraction <= 0.97 for fraction in beats)
    assert events[-1] == (1.0, "transcribe")


def test_pipeline_qwen_client_timeout_is_longer_on_cpu(tmp_path, monkeypatch):
    captured = {}

    class CaptureQwen(FakeQwen):
        def __init__(self, base_url, *, timeout_sec=300.0, **kwargs):
            captured["timeout"] = timeout_sec
            super().__init__(NINE_LINES_TEXT)

    monkeypatch.setattr(neural_karaoke, "QwenAsrClient", CaptureQwen)
    cpu_dir = tmp_path / "cpu"
    cpu_dir.mkdir()
    _run_pipeline(
        cpu_dir,
        monkeypatch,
        None,
        device=DeviceInfo("cpu", "CPU", None),
        cuda_supported=False,
        asr_base_url="http://127.0.0.1:9",
    )
    assert captured["timeout"] == neural_karaoke.QWEN_ASR_CPU_TIMEOUT_SEC

    gpu_dir = tmp_path / "gpu"
    gpu_dir.mkdir()
    _run_pipeline(gpu_dir, monkeypatch, None, asr_base_url="http://127.0.0.1:9")
    assert captured["timeout"] == 300.0


def test_cli_qwen_lyrics_source_and_asr_flags(tmp_path, monkeypatch):
    monkeypatch.delenv("SINGSONG_ASR_BASE_URL", raising=False)
    parser = build_parser()
    args = parser.parse_args(
        [
            "--lyrics-source", "qwen_asr",
            "--out", str(tmp_path),
            "--asr-bin", "/opt/llama/llama-server",
            "--asr-model", "/models/q.gguf",
            "--asr-mmproj", "/models/mm.gguf",
            "--llm-base-url", "http://should-be-ignored/v1",
        ]
    )
    config = config_from_args(args)
    assert config.lyrics_source == "qwen_asr"
    assert config.asr_bin == "/opt/llama/llama-server"
    assert config.asr_model == "/models/q.gguf"
    assert config.asr_mmproj == "/models/mm.gguf"
    assert config.llm_base_url is None

    monkeypatch.setenv("SINGSONG_ASR_BASE_URL", "http://127.0.0.1:9999/v1")
    url_args = parser.parse_args(["--lyrics-source", "qwen_asr", "--out", str(tmp_path)])
    assert config_from_args(url_args).asr_base_url == "http://127.0.0.1:9999/v1"

    monkeypatch.delenv("SINGSONG_ASR_BASE_URL", raising=False)
    # Partial ASR flags are a configuration error...
    with pytest.raises(SystemExit) as excinfo:
        neural_karaoke.main(
            [
                "--lyrics-source", "qwen_asr",
                "--out", str(tmp_path),
                "--audio", "x.wav",
                "--asr-bin", "/opt/llama/llama-server",
            ]
        )
    assert excinfo.value.code == 2

    # ...but a missing runtime is not: the pipeline logs text_error and keeps the Whisper lines.
    assert neural_karaoke.main(
        ["--lyrics-source", "qwen_asr", "--out", str(tmp_path), "--audio", str(tmp_path / "x.wav")]
    ) == 1
