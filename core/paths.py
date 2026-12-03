from __future__ import annotations

import os
from pathlib import Path


def get_plugin_root() -> Path:
    return Path(__file__).resolve().parent.parent


def get_data_dir() -> Path:
    return Path.home() / ".gemini" / "antigravity" / "plugin_data" / "agy-pulse"


def get_db_path() -> Path:
    override = os.environ.get("AGY_PULSE_DB")
    if override:
        return Path(override).expanduser()
    return get_data_dir() / "telemetry.db"


def get_settings_path() -> Path:
    override = os.environ.get("AGY_PULSE_SETTINGS")
    if override:
        return Path(override).expanduser()
    return get_data_dir() / "settings.json"


def get_runtime_state_path() -> Path:
    override = os.environ.get("AGY_PULSE_RUNTIME_STATE")
    if override:
        return Path(override).expanduser()
    return get_data_dir() / "runtime_state.json"
