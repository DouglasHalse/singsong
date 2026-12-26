from __future__ import annotations

import copy

from uvicorn.config import LOGGING_CONFIG


def build_log_config() -> dict:
    """uvicorn's logging plus the app's own loggers on stderr (-> logs/server.log)."""
    config = copy.deepcopy(LOGGING_CONFIG)
    config["formatters"]["app"] = {
        "format": "%(asctime)s %(levelname)s %(name)s: %(message)s",
    }
    config["handlers"]["app"] = {
        "formatter": "app",
        "class": "logging.StreamHandler",
        "stream": "ext://sys.stderr",
    }
    config["loggers"]["singsong"] = {
        "handlers": ["app"],
        "level": "INFO",
        "propagate": False,
    }
    return config
