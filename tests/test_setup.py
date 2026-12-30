import json

import pytest
from pydantic import ValidationError

from singsong.setup import (
    SetupConfig,
    SetupStore,
    asr_required,
    missing_setup_steps,
    remover_step_ready,
    setup_needed,
)


def test_defaults_and_updates_persist(tmp_path):
    path = tmp_path / "config.json"
    store = SetupStore(path)
    assert store.config == SetupConfig()
    assert store.config.setup_complete is False
    updated = store.update(
        youtube_confirmed=True,
        mic_device_ids=["mic-1", "mic-2"],
        advertise_host="192.168.1.50",
    )
    assert updated.youtube_confirmed is True
    assert updated.mic_device_ids == ["mic-1", "mic-2"]
    reloaded = SetupStore(path)
    assert reloaded.config.advertise_host == "192.168.1.50"
    again = reloaded.update(advertise_host="", mic_device_ids=["mic-1", "mic-1"])
    assert again.advertise_host is None
    assert again.mic_device_ids == ["mic-1"]


def test_backing_mode_defaults_to_vocal_remover_unless_a_config_picks_search(tmp_path):
    store = SetupStore(tmp_path / "config.json")
    assert store.config.backing_mode == "vocal_remover"
    saved = store.update(backing_mode="instrumental_search")
    assert saved.backing_mode == "instrumental_search"
    assert SetupStore(tmp_path / "config.json").config.backing_mode == "instrumental_search"
    legacy = tmp_path / "legacy.json"
    legacy.write_text(json.dumps({"setup_complete": True}), encoding="utf-8")
    assert SetupStore(legacy).config.backing_mode == "vocal_remover"


def test_more_than_two_mics_rejected(tmp_path):
    store = SetupStore(tmp_path / "config.json")
    with pytest.raises(ValidationError):
        store.update(mic_device_ids=["a", "b", "c"])


def test_missing_steps_and_complete_flag(tmp_path):
    store = SetupStore(tmp_path / "config.json")
    assert missing_setup_steps(store.config) == [
        "youtube",
        "vocal_remover",
        "microphones",
        "network",
    ]
    assert missing_setup_steps(store.config, remover_ready=True) == [
        "youtube",
        "microphones",
        "network",
    ]
    store.update(youtube_confirmed=True, mic_device_ids=["mic-1"], network_confirmed=True)
    assert missing_setup_steps(store.config) == ["vocal_remover"]
    assert missing_setup_steps(store.config, remover_ready=True) == []
    store.update(setup_complete=True)
    assert SetupStore(tmp_path / "config.json").config.setup_complete is True


def test_setup_needed_requires_complete_flag_and_every_step():
    assert setup_needed(SetupConfig()) is True
    all_confirmed = SetupConfig(
        youtube_confirmed=True, mic_device_ids=["mic-1"], network_confirmed=True
    )
    assert setup_needed(all_confirmed, remover_ready=True) is True
    completed = SetupConfig(
        setup_complete=True,
        youtube_confirmed=True,
        mic_device_ids=["mic-1"],
        network_confirmed=True,
    )
    assert setup_needed(completed) is True
    assert setup_needed(completed, remover_ready=True) is False
    assert setup_needed(completed.model_copy(update={"youtube_confirmed": False}), remover_ready=True) is True
    assert setup_needed(completed.model_copy(update={"mic_device_ids": []}), remover_ready=True) is True
    assert setup_needed(completed.model_copy(update={"network_confirmed": False}), remover_ready=True) is True
    assert setup_needed(completed.model_copy(update={"setup_complete": False}), remover_ready=True) is True


def test_remover_step_is_ready_for_search_remote_or_a_local_install_with_the_speech_runtime():
    base = SetupConfig(
        setup_complete=True,
        youtube_confirmed=True,
        mic_device_ids=["mic-1"],
        network_confirmed=True,
    )
    assert remover_step_ready(base) is False
    assert remover_step_ready(base, local_available=True) is False
    assert remover_step_ready(base, local_available=True, asr_ready=True) is True
    software_lyrics = base.model_copy(update={"lyrics_source": "llm_refine"})
    assert remover_step_ready(software_lyrics, local_available=True) is True
    search = base.model_copy(update={"backing_mode": "instrumental_search"})
    assert remover_step_ready(search) is True
    remote = base.model_copy(update={"remover_location": "remote"})
    assert remover_step_ready(remote, local_available=True, asr_ready=True) is False
    remote_url = remote.model_copy(update={"remover_remote_url": "http://worker.example:8790"})
    assert remover_step_ready(remote_url) is True
    shared = base.model_copy(update={"remover_share": True})
    assert remover_step_ready(shared, local_available=True) is False
    assert remover_step_ready(shared, local_available=True, asr_ready=True) is True


def test_asr_required_matches_the_autostart_speech_runtime_gate():
    assert asr_required(SetupConfig()) is True
    assert asr_required(SetupConfig(lyrics_source="llm_refine")) is False
    assert asr_required(SetupConfig(lyrics_source="raw_whisper")) is False
    remote = SetupConfig(
        remover_location="remote", remover_remote_url="http://worker.example:8790"
    )
    assert asr_required(remote) is False
    assert asr_required(SetupConfig(lyrics_source="raw_whisper", remover_share=True)) is True


def test_corrupt_config_file_falls_back_to_defaults(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{not json", encoding="utf-8")
    assert SetupStore(path).config == SetupConfig()


def test_lyrics_source_defaults_to_qwen_asr_and_persists(tmp_path):
    path = tmp_path / "config.json"
    store = SetupStore(path)
    assert store.config.lyrics_source == "qwen_asr"
    updated = store.update(lyrics_source="raw_whisper")
    assert updated.lyrics_source == "raw_whisper"
    assert SetupStore(path).config.lyrics_source == "raw_whisper"
    assert store.update(lyrics_source="llm_refine").lyrics_source == "llm_refine"


def test_unknown_lyrics_source_rejected(tmp_path):
    store = SetupStore(tmp_path / "config.json")
    with pytest.raises(ValidationError):
        store.update(lyrics_source="whisper-plus")


def test_llm_settings_persist_trimmed_and_clear_to_none(tmp_path):
    path = tmp_path / "config.json"
    store = SetupStore(path)
    assert store.config.llm_base_url is None and store.config.llm_model is None
    updated = store.update(
        llm_base_url="  http://127.0.0.1:8081/v1  ", llm_model=" Qwen4 "
    )
    assert updated.llm_base_url == "http://127.0.0.1:8081/v1"
    assert updated.llm_model == "Qwen4"
    reloaded = SetupStore(path)
    assert reloaded.config.llm_base_url == "http://127.0.0.1:8081/v1"
    assert reloaded.config.llm_model == "Qwen4"
    cleared = reloaded.update(llm_base_url="", llm_model="   ")
    assert cleared.llm_base_url is None and cleared.llm_model is None


def test_config_without_lyrics_source_gets_the_default_engine(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "setup_complete": True,
                "youtube_confirmed": True,
                "network_confirmed": True,
                "mic_device_ids": ["mic-1"],
                "backing_mode": "vocal_remover",
            }
        ),
        encoding="utf-8",
    )
    config = SetupStore(path).config
    assert config.backing_mode == "vocal_remover"
    assert config.lyrics_source == "qwen_asr"
    assert config.config_version == 2
    assert config.llm_base_url is None and config.llm_model is None


def test_legacy_llm_refine_without_an_llm_migrates_once_to_qwen_asr(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps({"setup_complete": True, "lyrics_source": "llm_refine"}),
        encoding="utf-8",
    )
    store = SetupStore(path)
    assert store.config.lyrics_source == "qwen_asr"
    written = json.loads(path.read_text(encoding="utf-8"))
    assert written["lyrics_source"] == "qwen_asr"
    assert written["config_version"] == 2
    # After the migration an explicit llm_refine choice sticks, even without an LLM set.
    store.update(lyrics_source="llm_refine")
    assert SetupStore(path).config.lyrics_source == "llm_refine"


def test_legacy_llm_refine_with_an_llm_endpoint_migrates_but_keeps_llm_settings(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "lyrics_source": "llm_refine",
                "llm_base_url": "http://127.0.0.1:8081/v1",
                "llm_model": "Qwen4",
            }
        ),
        encoding="utf-8",
    )
    store = SetupStore(path)
    assert store.config.lyrics_source == "qwen_asr"
    assert store.config.config_version == 2
    assert store.config.llm_base_url == "http://127.0.0.1:8081/v1"
    assert store.config.llm_model == "Qwen4"
    store.update(lyrics_source="llm_refine")
    assert SetupStore(path).config.lyrics_source == "llm_refine"


def test_legacy_llm_refine_with_llm_env_migrates_too(tmp_path, monkeypatch):
    monkeypatch.setenv("SINGSONG_LLM_BASE_URL", "http://127.0.0.1:8081/v1")
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"lyrics_source": "llm_refine"}), encoding="utf-8")
    assert SetupStore(path).config.lyrics_source == "qwen_asr"


def test_legacy_explicit_sources_other_than_llm_refine_are_kept(tmp_path):
    for source in ("raw_whisper", "qwen_asr"):
        path = tmp_path / f"{source}.json"
        path.write_text(json.dumps({"lyrics_source": source}), encoding="utf-8")
        config = SetupStore(path).config
        assert config.lyrics_source == source
        assert config.config_version == 2


def test_remover_location_defaults_to_local_and_normalizes_the_remote_url(tmp_path):
    store = SetupStore(tmp_path / "config.json")
    assert store.config.remover_location == "local"
    assert store.config.remover_remote_url is None
    assert store.config.remover_remote_token is None
    updated = store.update(
        remover_location="remote",
        remover_remote_url=" singsong.douglashalse.com/ ",
        remover_remote_token=" s3cret ",
    )
    assert updated.remover_location == "remote"
    assert updated.remover_remote_url == "https://singsong.douglashalse.com"
    assert updated.remover_remote_token == "s3cret"
    reloaded = SetupStore(tmp_path / "config.json")
    assert reloaded.config.remover_remote_url == "https://singsong.douglashalse.com"
    cleared = reloaded.update(remover_remote_url="", remover_remote_token=" ")
    assert cleared.remover_remote_url is None
    assert cleared.remover_remote_token is None
    explicit = reloaded.update(remover_remote_url="http://100.98.113.89:8790/")
    assert explicit.remover_remote_url == "http://100.98.113.89:8790"


def test_remover_location_and_remote_url_validation(tmp_path):
    store = SetupStore(tmp_path / "config.json")
    with pytest.raises(ValidationError):
        store.update(remover_location="cloud")
    with pytest.raises(ValidationError):
        store.update(remover_remote_url="ftp://singsong.example.com")
    with pytest.raises(ValidationError):
        store.update(remover_remote_url="https://")


def test_lyrics_source_accepts_qwen_asr(tmp_path):
    store = SetupStore(tmp_path / "config.json")
    assert store.update(lyrics_source="qwen_asr").lyrics_source == "qwen_asr"
    assert SetupStore(tmp_path / "config.json").config.lyrics_source == "qwen_asr"


def test_force_generated_lyrics_defaults_off_and_persists(tmp_path):
    path = tmp_path / "config.json"
    store = SetupStore(path)
    assert store.config.force_generated_lyrics is False
    assert store.update(force_generated_lyrics=True).force_generated_lyrics is True
    assert SetupStore(path).config.force_generated_lyrics is True


def test_web_lyrics_defaults_on_and_persists(tmp_path):
    path = tmp_path / "config.json"
    store = SetupStore(path)
    assert store.config.web_lyrics is True
    assert store.update(web_lyrics=False).web_lyrics is False
    assert SetupStore(path).config.web_lyrics is False


def test_theme_defaults_to_midnight_and_persists(tmp_path):
    path = tmp_path / "config.json"
    store = SetupStore(path)
    assert store.config.theme == "midnight"
    assert store.update(theme="vinyl-lounge").theme == "vinyl-lounge"
    assert SetupStore(path).config.theme == "vinyl-lounge"
    assert store.update(theme="green-room").theme == "green-room"
    assert SetupStore(path).config.theme == "green-room"
    legacy = tmp_path / "legacy.json"
    legacy.write_text(json.dumps({"setup_complete": True}), encoding="utf-8")
    assert SetupStore(legacy).config.theme == "midnight"


def test_unknown_theme_rejected(tmp_path):
    store = SetupStore(tmp_path / "config.json")
    with pytest.raises(ValidationError):
        store.update(theme="synthwave")
