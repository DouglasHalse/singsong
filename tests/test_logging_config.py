import subprocess
import sys
from pathlib import Path

from singsong.logging_config import build_log_config

ROOT = Path(__file__).resolve().parents[1]


def test_log_config_keeps_uvicorn_loggers_and_adds_app_logger():
    config = build_log_config()
    assert "uvicorn.access" in config["loggers"]
    singsong = config["loggers"]["singsong"]
    assert singsong["level"] == "INFO"
    assert singsong["propagate"] is False
    handler = config["handlers"][singsong["handlers"][0]]
    assert handler["stream"] == "ext://sys.stderr"


def test_app_logger_writes_to_stderr_after_configuring_uvicorn_logging():
    script = (
        "import logging;"
        "from singsong.logging_config import build_log_config;"
        "logging.config.dictConfig(build_log_config());"
        "logging.getLogger('singsong.lyrics').info('probe lyric outcome');"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert "probe lyric outcome" in result.stderr
    assert "singsong.lyrics" in result.stderr
