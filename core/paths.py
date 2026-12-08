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


def get_notification_state_path(settings_path: Path | None = None) -> Path:
    if settings_path is not None:
        return settings_path.parent / "notification_state.json"
    return get_data_dir() / "notification_state.json"


def get_user_matrix_path() -> Path:
    override = os.environ.get("AGY_PULSE_USER_MATRIX")
    if override:
        return Path(override).expanduser()
    return get_data_dir() / "model-matrix.user.json"


def get_user_matrix_md_path() -> Path:
    return get_user_matrix_path().with_suffix(".md")


def get_sync_stamp(
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, str]:
    """Compute a fast (<1ms) filesystem fingerprint across shared runtime files."""
    resolved_db = db_path or get_db_path()
    resolved_settings = settings_path or get_settings_path()
    advisory_path = resolved_db.parent / "live_advisory.json"
    notif_path = get_notification_state_path(resolved_settings)
    watched = [
        resolved_db,
        Path(f"{resolved_db}-wal"),
        resolved_settings,
        advisory_path,
        notif_path,
        get_user_matrix_path(),
    ]
    parts: list[str] = []
    for p in watched:
        try:
            st = p.stat()
            parts.append(f"{st.st_mtime_ns}:{st.st_size}")
        except OSError:
            parts.append("-")
    return {"version": "|".join(parts)}
