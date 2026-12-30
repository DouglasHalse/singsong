import io
import json
import os
import threading
import time
from pathlib import Path

import pytest

from singsong import backing_remover
from singsong.backing_remover import (
    ASR_MMPROJ_FILENAME,
    ASR_MODEL_FILENAME,
    BackingRemoval,
    BackingRemovalError,
    BackingRemoverChoice,
    NeuralBackingRemover,
    RemoverStatus,
    asr_runtime_paths,
    backing_audio_url,
    default_remover_paths,
    llama_server_name,
    parse_progress,
    runtime_remover_dir,
)
from singsong.models import LyricLine, LyricsDoc, SongInput, SongItem


def make_item(
    video_id="wi1zMj-RXlU", title="Twenty Years", artist="Bad Suns", duration=161
):
    return SongItem(
        **SongInput(
            video_id=video_id,
            title=title,
            artist=artist,
            duration_sec=duration,
            thumbnail_url="x",
        ).model_dump(),
        id="song-1",
    )


def option(cmd, name):
    prefix = f"{name}="
    return next(arg[len(prefix):] for arg in cmd if arg.startswith(prefix))


def has_option(cmd, name):
    return any(arg == name or arg.startswith(f"{name}=") for arg in cmd)


def generated_lyrics():
    return LyricsDoc(
        source="neural-karaoke",
        synced=True,
        duration_sec=161.0,
        timing="line",
        lines=[LyricLine(start_sec=15.0 + index * 4.0, end_sec=18.0 + index * 4.0, text=f"line {index}") for index in range(10)],
    )


class FakeProcess:
    def __init__(self, lines, returncode=0):
        self.stdout = io.StringIO("\n".join(lines) + ("\n" if lines else ""))
        self._returncode = returncode
        self.killed = False

    def wait(self):
        return self._returncode

    def kill(self):
        self.killed = True


def make_remover(tmp_path, *, lines=(), returncode=0, report=None, write_instrumental=True,
                 write_stderr="", env=None, llm_base_url=None, llm_model=None, audio_fetcher=None):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "python.exe").write_bytes(b"")
    (tmp_path / "run.py").write_text("# cli", encoding="utf-8")
    calls = {}

    def popen(cmd, **kwargs):
        out_dir = Path(option(cmd, "--out"))
        out_dir.mkdir(parents=True, exist_ok=True)
        if report is not None:
            (out_dir / "report.json").write_text(json.dumps(report), encoding="utf-8")
        if write_instrumental:
            for name in ("source.wav", "vocals.wav", "instrumental.wav"):
                (out_dir / name).write_bytes(b"wav")
        if write_stderr:
            kwargs["stderr"].write(write_stderr)
        calls["cmd"] = list(cmd)
        calls["kwargs"] = kwargs
        return FakeProcess(list(lines), returncode)

    remover = NeuralBackingRemover(
        python=tmp_path / "python.exe",
        script=tmp_path / "run.py",
        data_dir=tmp_path / "data",
        models_dir=tmp_path / "models",
        audio_cache_dir=tmp_path / "cache",
        popen=popen,
        encode=lambda src, dest: dest.write_bytes(b"mp3:" + src.name.encode()),
        root=tmp_path,
        env=env,
        llm_base_url=llm_base_url,
        llm_model=llm_model,
        audio_fetcher=audio_fetcher,
    )
    return remover, calls


def test_remover_subprocess_env_drops_inherited_python_variables(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", "/elsewhere/site-packages")
    monkeypatch.setenv("PYTHONHOME", "/elsewhere/python")
    monkeypatch.setenv("VIRTUAL_ENV", "/elsewhere/venv")
    remover, _ = make_remover(tmp_path / "inherited")
    env = remover._environment()
    assert "PYTHONPATH" not in env
    assert "PYTHONHOME" not in env
    assert "VIRTUAL_ENV" not in env
    assert env["PYTHONIOENCODING"] == "utf-8"

    explicit, _ = make_remover(
        tmp_path / "explicit",
        env={"PYTHONPATH": "/elsewhere/site-packages", "SINGSONG_TEST": "1"},
    )
    env = explicit._environment()
    assert "PYTHONPATH" not in env
    assert env["SINGSONG_TEST"] == "1"


def test_kill_process_takes_down_the_whole_process_group_on_posix(monkeypatch):
    killed = {}

    class Process:
        pid = 4242

        def kill(self):
            killed["process"] = True

    monkeypatch.setattr(backing_remover.os, "name", "posix")
    monkeypatch.setattr(backing_remover.signal, "SIGKILL", 9, raising=False)
    monkeypatch.setattr(backing_remover.os, "getpgid", lambda pid: pid, raising=False)
    monkeypatch.setattr(
        backing_remover.os, "killpg", lambda pgid, sig: killed.setdefault("pgid", pgid), raising=False
    )
    backing_remover._kill_process(Process())
    assert killed.get("pgid") == 4242
    assert "process" not in killed

    def missing_group(pgid, sig):
        raise ProcessLookupError

    monkeypatch.setattr(backing_remover.os, "killpg", missing_group, raising=False)
    backing_remover._kill_process(Process())
    assert killed["process"] is True


def test_status_available_with_llm_env_and_command_flags(tmp_path):
    report = {
        "lyrics": generated_lyrics().model_dump(mode="json"),
        "separation": {"model": "vocals_mel_band_roformer.ckpt", "instrumental_path": ""},
        "device": {"device": "cuda"},
    }
    remover, calls = make_remover(
        tmp_path,
        lines=['@@progress {"fraction": 0.25, "stage": "separate"}', "@@progress {\"fraction\": 1.0, \"stage\": \"predict\"}", '{"summary": true}'],
        report=report,
        env={"SINGSONG_LLM_BASE_URL": "http://127.0.0.1:8081/v1", "SINGSONG_LLM_MODEL": "Qwen4"},
    )
    status = remover.status()
    assert status.available is True and status.reason is None and status.llm is True

    seen_progress = []
    item = make_item()
    removal = remover.generate(
        item, lyrics_known=True, on_progress=lambda pct, stage: seen_progress.append((pct, stage))
    )

    cmd = calls["cmd"]
    assert cmd[0].endswith("python.exe") and cmd[1].endswith("run.py")
    assert option(cmd, "--video-id") == "wi1zMj-RXlU"
    assert option(cmd, "--artist") == "Bad Suns"
    assert option(cmd, "--title") == "Twenty Years"
    assert option(cmd, "--duration") == "161"
    assert "--instrumental-only" in cmd
    assert "--progress-stdout" in cmd
    assert option(cmd, "--out").endswith(str(Path("data") / "backing" / "wi1zMj-RXlU"))
    assert calls["kwargs"]["cwd"] == str(tmp_path)
    if os.name == "posix":
        assert calls["kwargs"]["start_new_session"] is True
    # Default instrumental-only (cpu) weights: decode 10 s, separate 690 s, encode 5 s.
    assert seen_progress == [
        (0, "decode"),
        (26, "separate"),
        (99, "encode"),
        (100, "encode"),
    ]

    assert removal.instrumental_audio == "/media/backing/wi1zMj-RXlU.mp3"
    assert removal.lyrics is not None and removal.lyrics.source == "neural-karaoke"
    assert len(removal.lyrics.lines) == 10
    assert removal.model == "vocals_mel_band_roformer.ckpt"
    assert removal.device == "cuda"

    backing = tmp_path / "data" / "backing"
    assert (backing / "wi1zMj-RXlU.mp3").read_bytes().startswith(b"mp3:")
    work_dir = backing / "wi1zMj-RXlU"
    assert not any((work_dir / name).exists() for name in ("source.wav", "vocals.wav", "instrumental.wav"))
    assert (work_dir / "report.json").exists()


def test_full_pipeline_without_known_lyrics_omits_instrumental_only_and_parses_lyrics(tmp_path):
    report = {"lyrics": None, "separation": {"model": "m", "instrumental_path": ""}, "device": {"device": "cpu"}}
    remover, calls = make_remover(tmp_path, report=report)
    removal = remover.generate(make_item(), lyrics_known=False)
    assert not has_option(calls["cmd"], "--instrumental-only")
    assert removal.lyrics is None
    assert removal.instrumental_audio == "/media/backing/wi1zMj-RXlU.mp3"


def test_full_pipeline_passes_lyrics_source_to_the_cli(tmp_path):
    report = {"lyrics": None, "separation": {"model": "m", "instrumental_path": ""}, "device": {"device": "cpu"}}
    remover, calls = make_remover(tmp_path, report=report)
    remover.generate(make_item(), lyrics_known=False, lyrics_source="raw_whisper")
    cmd = calls["cmd"]
    assert option(cmd, "--lyrics-source") == "raw_whisper"

    other = tmp_path / "other"
    other.mkdir()
    remover2, calls2 = make_remover(other, report=report)
    remover2.generate(make_item(), lyrics_known=False)
    cmd2 = calls2["cmd"]
    assert option(cmd2, "--lyrics-source") == "llm_refine"


def test_instrumental_only_runs_never_pass_a_lyrics_source(tmp_path):
    remover, calls = make_remover(tmp_path, report={"lyrics": None})
    remover.generate(make_item(), lyrics_known=True, lyrics_source="raw_whisper")
    cmd = calls["cmd"]
    assert "--instrumental-only" in cmd
    assert not has_option(cmd, "--lyrics-source")


def test_full_pipeline_passes_saved_llm_settings_over_the_env(tmp_path):
    report = {"lyrics": None, "separation": {"model": "m", "instrumental_path": ""}, "device": {"device": "cpu"}}
    remover, calls = make_remover(
        tmp_path,
        report=report,
        env={
            "SINGSONG_LLM_BASE_URL": "http://env/v1",
            "SINGSONG_LLM_MODEL": "env-model",
        },
        llm_base_url=lambda: "http://app/v1",
        llm_model=lambda: " app-model ",
    )
    assert remover.status().llm is True
    assert remover.llm_signature() == "http://app/v1|app-model"
    remover.generate(make_item(), lyrics_known=False, lyrics_source="llm_refine")
    cmd = calls["cmd"]
    assert option(cmd, "--llm-base-url") == "http://app/v1"
    assert option(cmd, "--llm-model") == "app-model"


def test_llm_settings_fall_back_to_env_and_skip_incomplete_pairs(tmp_path):
    report = {"lyrics": None, "separation": {"model": "m", "instrumental_path": ""}, "device": {"device": "cpu"}}
    env_only, calls = make_remover(
        tmp_path / "env",
        report=report,
        env={"SINGSONG_LLM_BASE_URL": "http://env/v1", "SINGSONG_LLM_MODEL": "env-model"},
        llm_base_url=lambda: "",
        llm_model=lambda: None,
    )
    assert env_only.status().llm is True
    env_only.generate(make_item(), lyrics_known=False)
    assert option(calls["cmd"], "--llm-model") == "env-model"

    partial, calls2 = make_remover(
        tmp_path / "partial",
        report=report,
        env={},
        llm_base_url=lambda: "http://app/v1",
        llm_model=lambda: "",
    )
    assert partial.status().llm is False
    assert partial.llm_signature() == ""
    partial.generate(make_item(), lyrics_known=False)
    assert not has_option(calls2["cmd"], "--llm-base-url")
    assert not has_option(calls2["cmd"], "--llm-model")


def test_raw_whisper_and_instrumental_only_runs_never_pass_llm_settings(tmp_path):
    report = {"lyrics": None, "separation": {"model": "m", "instrumental_path": ""}, "device": {"device": "cpu"}}
    configured = dict(
        env={}, llm_base_url=lambda: "http://app/v1", llm_model=lambda: "app-model"
    )
    remover, calls = make_remover(tmp_path / "raw", report=report, **configured)
    remover.generate(make_item(), lyrics_known=False, lyrics_source="raw_whisper")
    assert not has_option(calls["cmd"], "--llm-base-url")
    assert not has_option(calls["cmd"], "--llm-model")

    remover2, calls2 = make_remover(tmp_path / "inst", report=report, **configured)
    remover2.generate(make_item(), lyrics_known=True, lyrics_source="llm_refine")
    assert "--instrumental-only" in calls2["cmd"]
    assert not has_option(calls2["cmd"], "--llm-base-url")
    assert not has_option(calls2["cmd"], "--llm-model")


def test_status_llm_flag_requires_both_llm_env_vars(tmp_path):
    cases = [
        ({}, False),
        ({"SINGSONG_LLM_BASE_URL": "http://127.0.0.1:8081/v1"}, False),
        ({"SINGSONG_LLM_MODEL": "Qwen4"}, False),
        ({"SINGSONG_LLM_BASE_URL": "", "SINGSONG_LLM_MODEL": "Qwen4"}, False),
        ({"SINGSONG_LLM_MODEL": ""}, False),
        ({"SINGSONG_LLM_BASE_URL": "http://127.0.0.1:8081/v1", "SINGSONG_LLM_MODEL": "Qwen4"}, True),
    ]
    for index, (env, expected) in enumerate(cases):
        folder = tmp_path / f"case{index}"
        folder.mkdir()
        remover, _ = make_remover(folder, env=env)
        status = remover.status()
        assert status.available is True, env
        assert status.llm is expected, env


def test_failure_raises_with_stderr_tail_and_keeps_existing_lyrics(tmp_path):
    remover, calls = make_remover(
        tmp_path, returncode=1, report={"lyrics": None}, write_stderr="boom: model missing\n"
    )
    with pytest.raises(BackingRemovalError, match="exited with code 1: boom: model missing"):
        remover.generate(make_item(), lyrics_known=False)
    assert not (tmp_path / "data" / "backing" / "wi1zMj-RXlU.mp3").exists()


class BlockingProcess:
    """Fake CLI that emits `lines` and then blocks until killed (like a wedged subprocess)."""

    def __init__(self, lines=(), returncode=-9):
        self._lines = list(lines)
        self._returncode = returncode
        self._release = threading.Event()
        self.killed = False
        self.stdout = self

    def __iter__(self):
        return self

    def __next__(self):
        if self._lines:
            return self._lines.pop(0)
        self._release.wait(timeout=15)
        raise StopIteration

    def wait(self):
        self._release.wait(timeout=5)
        return self._returncode

    def kill(self):
        self.killed = True
        self._release.set()


class StreamingProcess(BlockingProcess):
    """Fake CLI that keeps emitting chunk progress until it is killed."""

    def __next__(self):
        if self._release.wait(0.01):
            raise StopIteration
        return '@@progress {"fraction": 0.5, "stage": "separate"}'


def make_process_remover(tmp_path, process, **kwargs):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "python.exe").write_bytes(b"")
    (tmp_path / "run.py").write_text("# cli", encoding="utf-8")
    return NeuralBackingRemover(
        python=tmp_path / "python.exe",
        script=tmp_path / "run.py",
        data_dir=tmp_path / "data",
        models_dir=tmp_path / "models",
        audio_cache_dir=tmp_path / "cache",
        popen=lambda cmd, **options: process,
        encode=lambda src, dest: dest.write_bytes(b"mp3"),
        root=tmp_path,
        **kwargs,
    )


def test_stalled_remover_is_stopped_and_reported(tmp_path):
    process = BlockingProcess(['@@progress {"fraction": 0.3, "stage": "separate"}'])
    remover = make_process_remover(tmp_path, process, idle_timeout_sec=0.05, timeout_sec=30)
    with pytest.raises(BackingRemovalError, match="made no progress for"):
        remover.generate(make_item(), lyrics_known=False)
    assert process.killed is True


class HeartbeatProcess(BlockingProcess):
    """Fake CLI that repeats its last progress line while it works (the real CLI heartbeat)."""

    def __next__(self):
        if self._release.wait(0.02):
            raise StopIteration
        return '@@progress {"fraction": 0.0, "stage": "separate"}'


def test_heartbeat_lines_keep_the_idle_watchdog_quiet(tmp_path):
    process = HeartbeatProcess(['@@progress {"fraction": 0.0, "stage": "separate"}'])
    remover = make_process_remover(tmp_path, process, idle_timeout_sec=0.08, timeout_sec=0.4)
    with pytest.raises(BackingRemovalError, match="did not finish within"):
        remover.generate(make_item(), lyrics_known=False)
    assert process.killed is True


def test_total_timeout_stops_a_running_remover_with_reason(tmp_path):
    process = StreamingProcess()
    remover = make_process_remover(tmp_path, process, idle_timeout_sec=10, timeout_sec=0.1)
    with pytest.raises(BackingRemovalError, match="did not finish within"):
        remover.generate(make_item(), lyrics_known=False)
    assert process.killed is True


def test_cancel_stops_the_running_cli(tmp_path):
    process = BlockingProcess()
    remover = make_process_remover(tmp_path, process, idle_timeout_sec=30, timeout_sec=30)
    errors = []

    def run():
        try:
            remover.generate(make_item(), lyrics_known=False)
        except Exception as exc:
            errors.append(exc)

    worker = threading.Thread(target=run)
    worker.start()
    deadline = time.monotonic() + 5
    stopped = False
    while time.monotonic() < deadline and not stopped:
        stopped = remover.cancel("wi1zMj-RXlU")
        if not stopped:
            time.sleep(0.01)
    assert stopped is True
    worker.join(5)
    assert not worker.is_alive()
    assert process.killed is True
    assert errors and isinstance(errors[0], BackingRemovalError)
    assert remover.cancel("wi1zMj-RXlU") is False


def test_parse_progress_reads_stage_fraction_and_device():
    assert parse_progress('{"fraction": 0.42, "stage": "separate"}') == (0.42, "separate", None)
    assert parse_progress('{"fraction": 0.0, "stage": "decode", "device": "cuda"}') == (
        0.0,
        "decode",
        "cuda",
    )
    assert parse_progress('{"fraction": 2}') == (1.0, "", None)
    assert parse_progress('{"fraction": -1}') == (0.0, "", None)
    assert parse_progress('{"stage": "x"}') == (None, "", None)
    assert parse_progress("not json") == (None, "", None)


def test_missing_report_or_instrumental_is_an_error(tmp_path):
    remover, calls = make_remover(tmp_path, report=None, write_instrumental=False)
    with pytest.raises(BackingRemovalError, match="no readable report"):
        remover.generate(make_item(), lyrics_known=False)

    remover, calls = make_remover(tmp_path, report={"lyrics": None}, write_instrumental=False)
    with pytest.raises(BackingRemovalError, match="no instrumental stem"):
        remover.generate(make_item(), lyrics_known=False)


def test_status_reports_missing_install(tmp_path):
    remover = NeuralBackingRemover(
        python=None,
        script=tmp_path / "run.py",
        data_dir=tmp_path / "data",
        models_dir=tmp_path / "models",
        audio_cache_dir=tmp_path / "cache",
    )
    status = remover.status()
    assert status.available is False
    assert status.reason == "Vocal remover is not installed yet."
    with pytest.raises(BackingRemovalError, match="not available"):
        remover.generate(make_item(), lyrics_known=False)


def test_status_reports_environment_without_interpreter(tmp_path):
    script = tmp_path / "run.py"
    script.write_text("# cli", encoding="utf-8")
    remover = NeuralBackingRemover(
        python=None,
        script=script,
        data_dir=tmp_path / "data",
        models_dir=tmp_path / "models",
        audio_cache_dir=tmp_path / "cache",
    )
    status = remover.status()
    assert status.available is False
    assert "no interpreter" in (status.reason or "")
    assert "reinstall" in (status.reason or "")


def test_status_requires_the_cli_script(tmp_path):
    python = tmp_path / "python.exe"
    python.write_bytes(b"")
    remover = NeuralBackingRemover(
        python=python,
        script=tmp_path / "missing" / "run.py",
        data_dir=tmp_path / "data",
        models_dir=tmp_path / "models",
        audio_cache_dir=tmp_path / "cache",
    )
    status = remover.status()
    assert status.available is False
    assert "CLI missing" in (status.reason or "")


def test_default_remover_paths_uses_env_override_and_repo_venv(tmp_path, monkeypatch):
    (tmp_path / "neural_karaoke").mkdir(parents=True)
    script = tmp_path / "neural_karaoke" / "run.py"
    script.write_text("# cli", encoding="utf-8")
    monkeypatch.delenv("SINGSONG_NEURAL_KARAOKE_PYTHON", raising=False)
    monkeypatch.delenv("SINGSONG_NEURAL_KARAOKE_DIR", raising=False)
    python, found = default_remover_paths(tmp_path)
    assert python is None and found == script

    venv_python = tmp_path / "neural_karaoke" / ".venv" / "bin" / "python"
    venv_python.parent.mkdir(parents=True)
    venv_python.write_bytes(b"")
    python, found = default_remover_paths(tmp_path)
    assert python == venv_python and found == script

    override = tmp_path / "custom-python"
    override.write_bytes(b"")
    monkeypatch.setenv("SINGSONG_NEURAL_KARAOKE_PYTHON", str(override))
    python, found = default_remover_paths(tmp_path)
    assert python == override


def test_default_remover_paths_prefers_the_installed_runtime_over_checkout(tmp_path, monkeypatch):
    monkeypatch.delenv("SINGSONG_NEURAL_KARAOKE_PYTHON", raising=False)
    monkeypatch.delenv("SINGSONG_NEURAL_KARAOKE_DIR", raising=False)
    repo = tmp_path / "repo"
    data = tmp_path / "data"
    installed = runtime_remover_dir(data)
    installed.mkdir(parents=True)
    installed_script = installed / "run.py"
    installed_script.write_text("# cli", encoding="utf-8")
    installed_python = installed / ".venv" / "Scripts" / "python.exe"
    installed_python.parent.mkdir(parents=True)
    installed_python.write_bytes(b"")

    # No checkout: the app-installed copy is found.
    python, script = default_remover_paths(repo, runtime_dir=data)
    assert python == installed_python and script == installed_script

    # A usable checkout wins over the installed copy.
    checkout = repo / "neural_karaoke"
    checkout.mkdir(parents=True)
    checkout_script = checkout / "run.py"
    checkout_script.write_text("# cli", encoding="utf-8")
    checkout_python = checkout / ".venv" / "bin" / "python"
    checkout_python.parent.mkdir(parents=True)
    checkout_python.write_bytes(b"")
    python, script = default_remover_paths(repo, runtime_dir=data)
    assert python == checkout_python and script == checkout_script


def test_refresh_picks_up_a_newly_installed_runtime(tmp_path, monkeypatch):
    monkeypatch.delenv("SINGSONG_NEURAL_KARAOKE_PYTHON", raising=False)
    monkeypatch.delenv("SINGSONG_NEURAL_KARAOKE_DIR", raising=False)
    data = tmp_path / "data"
    repo = tmp_path / "repo"
    remover = NeuralBackingRemover(
        python=None,
        script=repo / "neural_karaoke" / "run.py",
        data_dir=data,
        models_dir=tmp_path / "models",
        audio_cache_dir=tmp_path / "cache",
        root=repo,
    )
    assert remover.status().available is False

    installed = runtime_remover_dir(data)
    installed.mkdir(parents=True)
    (installed / "run.py").write_text("# cli", encoding="utf-8")
    installed_python = installed / ".venv" / "Scripts" / "python.exe"
    installed_python.parent.mkdir(parents=True)
    installed_python.write_bytes(b"")
    remover.refresh()
    assert remover.python == installed_python
    assert remover.script == installed / "run.py"
    assert remover.status().available is True


def test_stale_env_override_falls_back_to_the_installed_runtime(tmp_path, monkeypatch):
    data = tmp_path / "data"
    repo = tmp_path / "repo"
    monkeypatch.setenv("SINGSONG_NEURAL_KARAOKE_DIR", str(tmp_path / "gone" / "neural_karaoke"))
    monkeypatch.delenv("SINGSONG_NEURAL_KARAOKE_PYTHON", raising=False)

    # Nothing usable yet: the stale override path is reported for diagnostics.
    python, script = default_remover_paths(repo, runtime_dir=data)
    assert python is None
    assert script == tmp_path / "gone" / "neural_karaoke" / "run.py"

    installed = runtime_remover_dir(data)
    installed.mkdir(parents=True)
    (installed / "run.py").write_text("# cli", encoding="utf-8")
    installed_python = installed / ".venv" / "Scripts" / "python.exe"
    installed_python.parent.mkdir(parents=True)
    installed_python.write_bytes(b"")
    python, script = default_remover_paths(repo, runtime_dir=data)
    assert python == installed_python and script == installed / "run.py"


def test_default_remover_paths_uses_project_directory_override(tmp_path, monkeypatch):
    custom = tmp_path / "elsewhere" / "neural_karaoke"
    custom.mkdir(parents=True)
    script = custom / "run.py"
    script.write_text("# cli", encoding="utf-8")
    monkeypatch.setenv("SINGSONG_NEURAL_KARAOKE_DIR", str(custom))
    monkeypatch.delenv("SINGSONG_NEURAL_KARAOKE_PYTHON", raising=False)

    python, found = default_remover_paths(tmp_path)
    assert found == script and python is None

    win_python = custom / ".venv" / "Scripts" / "python.exe"
    win_python.parent.mkdir(parents=True)
    win_python.write_bytes(b"")
    python, found = default_remover_paths(tmp_path)
    assert python == win_python and found == script

    override = tmp_path / "custom-python"
    override.write_bytes(b"")
    monkeypatch.setenv("SINGSONG_NEURAL_KARAOKE_PYTHON", str(override))
    python, found = default_remover_paths(tmp_path)
    assert python == override and found == script


def test_backing_audio_url_shape():
    assert backing_audio_url("wi1zMj-RXlU") == "/media/backing/wi1zMj-RXlU.mp3"


def _plain_report():
    return {"lyrics": None, "separation": {"model": "m", "instrumental_path": ""}, "device": {"device": "cpu"}}


def test_generate_weights_stages_from_measured_timings_and_records_new_ones(tmp_path):
    data = tmp_path / "data"
    data.mkdir(parents=True)
    (data / "prep_timings.json").write_text(
        json.dumps(
            {
                "instrumental_only": {
                    "device": "cuda",
                    "runs": 3,
                    "seconds": {"decode": 1.0, "separate": 8.0, "encode": 1.0},
                }
            }
        ),
        encoding="utf-8",
    )
    lines = [
        '@@progress {"fraction": 0.5, "stage": "separate"}',
        '@@progress {"fraction": 1.0, "stage": "separate"}',
    ]
    remover, _ = make_remover(tmp_path, lines=lines, report=_plain_report())
    seen = []
    remover.generate(
        make_item(),
        lyrics_known=True,
        on_progress=lambda pct, stage: seen.append((pct, stage)),
    )
    # decode 1 / separate 8 / encode 1 of 10 seconds: 0-10-90-100.
    assert seen == [
        (0, "decode"),
        (50, "separate"),
        (90, "separate"),
        (90, "encode"),
        (100, "encode"),
    ]
    stored = json.loads((data / "prep_timings.json").read_text(encoding="utf-8"))
    entry = stored["instrumental_only"]
    assert entry["runs"] == 4
    assert entry["device"] == "cuda"
    assert set(entry["seconds"]) == {"decode", "separate", "encode"}
    assert entry["seconds"]["decode"] > 0 and entry["seconds"]["separate"] > 0


def test_generate_switches_to_the_announced_device_profile_without_measurements(tmp_path):
    lines = [
        '@@progress {"fraction": 0.0, "stage": "decode", "device": "cuda"}',
        '@@progress {"fraction": 0.5, "stage": "separate"}',
    ]
    remover, _ = make_remover(tmp_path, lines=lines, report=_plain_report())
    seen = []
    remover.generate(
        make_item(),
        lyrics_known=True,
        on_progress=lambda pct, stage: seen.append((pct, stage)),
    )
    # The cuda profile weighs decode 4 / separate 10 / encode 1 of 15 s, so half the
    # separation is at 26.67% + 33.33% = 60%; the cpu profile (10 / 690 / 5) would say 50%.
    assert seen == [(0, "decode"), (60, "separate"), (93, "encode"), (100, "encode")]


def test_generate_uses_cpu_defaults_when_the_cli_sends_no_device_hint(tmp_path):
    lines = ['@@progress {"fraction": 0.5, "stage": "separate"}']
    remover, _ = make_remover(tmp_path, lines=lines, report=_plain_report())
    seen = []
    remover.generate(
        make_item(),
        lyrics_known=True,
        on_progress=lambda pct, stage: seen.append((pct, stage)),
    )
    # No measurement and no hint: the first progress line takes the cpu profile
    # (decode 10 / separate 690 / encode 5) rather than leaving the bar label-only.
    assert seen == [(0, "decode"), (50, "separate"), (99, "encode"), (100, "encode")]


def test_prep_timings_written_after_a_successful_run(tmp_path):
    remover, _ = make_remover(tmp_path, report=_plain_report())
    remover.generate(make_item(), lyrics_known=True)
    stored = json.loads((tmp_path / "data" / "prep_timings.json").read_text(encoding="utf-8"))
    assert stored["instrumental_only"]["runs"] == 1
    # The fake CLI sends no progress lines, so only the host-measured stages are timed.
    assert {"decode", "encode"} <= set(stored["instrumental_only"]["seconds"])


def test_generate_passes_prefetched_audio_to_the_cli(tmp_path):
    audio = tmp_path / "cache" / "wi1zMj-RXlU.webm"
    audio.parent.mkdir(parents=True)
    audio.write_bytes(b"webm")
    seen = {}

    def fetcher(video_id):
        seen["video_id"] = video_id
        return audio

    remover, calls = make_remover(tmp_path, report=_plain_report(), audio_fetcher=fetcher)
    remover.generate(make_item(), lyrics_known=True)
    assert seen["video_id"] == "wi1zMj-RXlU"
    cmd = calls["cmd"]
    assert option(cmd, "--audio") == str(audio)
    assert option(cmd, "--video-id") == "wi1zMj-RXlU"
    assert "--instrumental-only" in cmd


def test_generate_without_a_fetcher_lets_the_cli_download(tmp_path):
    remover, calls = make_remover(tmp_path, report=_plain_report())
    remover.generate(make_item(), lyrics_known=True)
    assert not has_option(calls["cmd"], "--audio")


def test_generate_fails_when_the_audio_prefetch_fails(tmp_path):
    def fetcher(video_id):
        raise RuntimeError("Audio download failed for wi1zMj-RXlU: HTTP Error 403")

    remover, calls = make_remover(tmp_path, audio_fetcher=fetcher)
    with pytest.raises(BackingRemovalError, match="could not fetch audio for wi1zMj-RXlU"):
        remover.generate(make_item(), lyrics_known=True)
    assert calls == {}


def test_generate_rejects_a_missing_prefetched_file(tmp_path):
    remover, calls = make_remover(tmp_path, audio_fetcher=lambda video_id: tmp_path / "missing.webm")
    with pytest.raises(BackingRemovalError, match="audio file is missing"):
        remover.generate(make_item(), lyrics_known=True)
    assert calls == {}


def test_generate_uses_an_explicit_audio_path_before_the_fetcher(tmp_path):
    audio = tmp_path / "uploaded.audio"
    audio.write_bytes(b"uploaded")

    def fetcher(video_id):
        raise AssertionError("the fetcher must not run when audio_path is given")

    remover, calls = make_remover(tmp_path, report=_plain_report(), audio_fetcher=fetcher)
    remover.generate(make_item(), lyrics_known=True, audio_path=audio)
    cmd = calls["cmd"]
    assert option(cmd, "--audio") == str(audio)


class ChoiceStub:
    def __init__(self, *, available=True, reason=None, signature="", cache_signature=None, error=None):
        self.available = available
        self.reason = reason
        self._signature = signature
        self._cache_signature = cache_signature
        self.error = error
        self.calls = []
        self.refreshed = 0

    def status(self):
        return RemoverStatus(available=self.available, reason=self.reason, llm=False)

    def llm_signature(self):
        return self._signature

    def cache_signature(self):
        return self._cache_signature

    def generate(self, item, *, lyrics_known, lyrics_source="llm_refine", on_progress=None, web_lyrics=False):
        self.calls.append((item.video_id, lyrics_known, lyrics_source))
        if self.error is not None:
            raise self.error
        return BackingRemoval(
            instrumental_audio=f"/media/backing/{item.video_id}.mp3",
            lyrics=None,
            seconds=1.0,
            model="m",
            device="d",
        )

    def refresh(self):
        self.refreshed += 1


def test_choice_remover_dispatches_by_location_and_signs_the_cache_key():
    local = ChoiceStub(signature="http://llm/v1|m")
    remote = ChoiceStub(cache_signature="remote:https://singsong.example.com")
    location = {"value": "local"}
    choice = BackingRemoverChoice(local=local, remote=remote, location=lambda: location["value"])

    assert choice.status().available is True
    assert choice.cache_signature() == ""
    assert choice.llm_signature() == "http://llm/v1|m"
    removal = choice.generate(make_item(), lyrics_known=True)
    assert removal.instrumental_audio == "/media/backing/wi1zMj-RXlU.mp3"
    assert local.calls == [("wi1zMj-RXlU", True, "llm_refine")]
    assert remote.calls == []
    choice.refresh()
    assert local.refreshed == 1

    location["value"] = "remote"
    assert choice.cache_signature() == "remote:https://singsong.example.com"
    assert choice.llm_signature() == ""
    choice.generate(make_item(), lyrics_known=False, lyrics_source="raw_whisper")
    assert remote.calls == [("wi1zMj-RXlU", False, "raw_whisper")]
    assert len(local.calls) == 1


def test_choice_remover_reports_the_active_remover_status_and_errors():
    local = ChoiceStub(available=False, reason="Vocal remover is not installed yet.")
    remote = ChoiceStub(available=False, reason="Remote vocal remover URL is not set.")
    location = {"value": "local"}
    choice = BackingRemoverChoice(local=local, remote=remote, location=lambda: location["value"])
    assert choice.status().reason == "Vocal remover is not installed yet."
    location["value"] = "remote"
    assert choice.status().reason == "Remote vocal remover URL is not set."

    empty = BackingRemoverChoice(local=None, remote=None, location=lambda: "remote")
    assert empty.status().available is False
    assert "not installed" in empty.status().reason
    with pytest.raises(BackingRemovalError, match="environment is not available"):
        empty.generate(make_item(), lyrics_known=True)
    assert empty.cache_signature() == "remote"


def stage_asr_runtime(root):
    llama_dir = root / "data" / "tools" / "llama"
    llama_dir.mkdir(parents=True, exist_ok=True)
    binary = llama_dir / llama_server_name()
    binary.write_bytes(b"exe")
    model_dir = root / "models" / "qwen3-asr"
    model_dir.mkdir(parents=True, exist_ok=True)
    model = model_dir / ASR_MODEL_FILENAME
    mmproj = model_dir / ASR_MMPROJ_FILENAME
    model.write_bytes(b"model")
    mmproj.write_bytes(b"mmproj")
    return binary, model, mmproj


def test_asr_runtime_paths_need_all_three_files(tmp_path):
    assert asr_runtime_paths(tmp_path / "data", tmp_path / "models") is None
    binary, model, mmproj = stage_asr_runtime(tmp_path)
    assert asr_runtime_paths(tmp_path / "data", tmp_path / "models") == (binary, model, mmproj)
    model.unlink()
    assert asr_runtime_paths(tmp_path / "data", tmp_path / "models") is None


def test_qwen_asr_status_signature_and_cli_flags_when_runtime_installed(tmp_path):
    report = {
        "lyrics": generated_lyrics().model_dump(mode="json"),
        "separation": {"model": "vocals_mel_band_roformer.ckpt", "instrumental_path": ""},
        "device": {"device": "cuda"},
    }
    remover, calls = make_remover(tmp_path, report=report, env={})
    assert remover.status().asr is False
    assert remover.asr_signature() == ""

    binary, model, mmproj = stage_asr_runtime(tmp_path)
    assert remover.status().asr is True
    assert remover.asr_signature() == "qwen3-asr-1.7b-q8"

    remover.generate(make_item(), lyrics_known=False, lyrics_source="qwen_asr")
    cmd = calls["cmd"]
    assert option(cmd, "--lyrics-source") == "qwen_asr"
    assert option(cmd, "--asr-bin") == str(binary)
    assert option(cmd, "--asr-model") == str(model)
    assert option(cmd, "--asr-mmproj") == str(mmproj)
    assert not has_option(cmd, "--llm-base-url")


def test_qwen_asr_without_runtime_still_passes_the_source(tmp_path):
    report = {"lyrics": None, "separation": {"model": "m", "instrumental_path": ""}, "device": {"device": "cpu"}}
    remover, calls = make_remover(tmp_path, report=report, env={})
    remover.generate(make_item(), lyrics_known=False, lyrics_source="qwen_asr")
    cmd = calls["cmd"]
    assert option(cmd, "--lyrics-source") == "qwen_asr"
    assert not has_option(cmd, "--asr-bin") and not has_option(cmd, "--asr-model") and not has_option(cmd, "--asr-mmproj")

    env_remover, _ = make_remover(
        tmp_path / "env", report=report, env={"SINGSONG_ASR_BASE_URL": "http://127.0.0.1:8099/v1"}
    )
    assert env_remover.status().asr is True
    assert env_remover.asr_signature() == "qwen3-asr-1.7b-q8"


def test_llm_refine_command_no_longer_attaches_asr_paths(tmp_path):
    report = {"lyrics": None, "separation": {"model": "m", "instrumental_path": ""}, "device": {"device": "cpu"}}
    remover, calls = make_remover(
        tmp_path,
        report=report,
        env={},
        llm_base_url=lambda: "http://127.0.0.1:8081/v1",
        llm_model=lambda: "Qwen4",
    )
    stage_asr_runtime(tmp_path)
    remover.generate(make_item(), lyrics_known=False, lyrics_source="llm_refine")
    cmd = calls["cmd"]
    assert option(cmd, "--llm-base-url") == "http://127.0.0.1:8081/v1"
    assert not has_option(cmd, "--asr-bin")


def test_full_pipeline_passes_web_lyrics_flag_only_on_full_pipeline_runs(tmp_path):
    report = {"lyrics": None, "separation": {"model": "m", "instrumental_path": ""}, "device": {"device": "cpu"}}
    remover, calls = make_remover(tmp_path, report=report)
    remover.generate(make_item(), lyrics_known=False, web_lyrics=True)
    assert "--web-lyrics" in calls["cmd"]

    other = tmp_path / "other"
    other.mkdir()
    remover2, calls2 = make_remover(other, report=report)
    remover2.generate(make_item(), lyrics_known=False)
    assert not has_option(calls2["cmd"], "--web-lyrics")

    instrumental = tmp_path / "instrumental"
    instrumental.mkdir()
    remover3, calls3 = make_remover(instrumental, report=report)
    remover3.generate(make_item(), lyrics_known=True, web_lyrics=True)
    assert not has_option(calls3["cmd"], "--web-lyrics")


def test_command_keeps_hyphen_leading_values_parseable(tmp_path):
    from singsong.neural_karaoke import build_parser

    remover, calls = make_remover(tmp_path / "sue", report=_plain_report())
    item = make_item(video_id="-Z1Ple-qYuU", title="A Boy Named Sue", artist="Johnny Cash", duration=224)
    remover.generate(item, lyrics_known=True)
    cmd = calls["cmd"]
    assert option(cmd, "--video-id") == "-Z1Ple-qYuU"
    args = build_parser().parse_args(cmd[2:])
    assert args.video_id == "-Z1Ple-qYuU" and args.title == "A Boy Named Sue" and args.duration == 224.0

    other, calls2 = make_remover(tmp_path / "dash", report=_plain_report())
    other.generate(make_item(title="-1", artist="-M-"), lyrics_known=True)
    args2 = build_parser().parse_args(calls2["cmd"][2:])
    assert args2.title == "-1" and args2.artist == "-M-"
