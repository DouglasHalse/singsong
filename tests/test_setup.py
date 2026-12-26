import pytest
from pydantic import ValidationError

from singsong.setup import SetupConfig, SetupStore, missing_setup_steps, setup_needed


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


def test_more_than_two_mics_rejected(tmp_path):
    store = SetupStore(tmp_path / "config.json")
    with pytest.raises(ValidationError):
        store.update(mic_device_ids=["a", "b", "c"])


def test_missing_steps_and_complete_flag(tmp_path):
    store = SetupStore(tmp_path / "config.json")
    assert missing_setup_steps(store.config) == ["youtube", "microphones", "network"]
    store.update(youtube_confirmed=True, mic_device_ids=["mic-1"], network_confirmed=True)
    assert missing_setup_steps(store.config) == []
    store.update(setup_complete=True)
    assert SetupStore(tmp_path / "config.json").config.setup_complete is True


def test_setup_needed_requires_complete_flag_and_every_step():
    assert setup_needed(SetupConfig()) is True
    all_confirmed = SetupConfig(
        youtube_confirmed=True, mic_device_ids=["mic-1"], network_confirmed=True
    )
    assert setup_needed(all_confirmed) is True
    completed = SetupConfig(
        setup_complete=True,
        youtube_confirmed=True,
        mic_device_ids=["mic-1"],
        network_confirmed=True,
    )
    assert setup_needed(completed) is False
    assert setup_needed(completed.model_copy(update={"youtube_confirmed": False})) is True
    assert setup_needed(completed.model_copy(update={"mic_device_ids": []})) is True
    assert setup_needed(completed.model_copy(update={"network_confirmed": False})) is True
    assert setup_needed(completed.model_copy(update={"setup_complete": False})) is True


def test_corrupt_config_file_falls_back_to_defaults(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{not json", encoding="utf-8")
    assert SetupStore(path).config == SetupConfig()
