from __future__ import annotations

import os
import sys
from pathlib import Path


def get_plugin_root() -> Path:
    return Path(__file__).resolve().parent.parent


def get_data_dir() -> Path:
    override = os.environ.get("AGY_PULSE_DATA_DIR")
    if override:
        return Path(override).expanduser()
    return Path.home() / ".gemini" / "antigravity" / "plugin_data" / "agy-pulse"


def _resolve_base_dir(
    base_dir: Path | None = None,
    settings_path: Path | None = None,
) -> Path:
    if base_dir is not None:
        return Path(base_dir).expanduser()
    env_data_dir = os.environ.get("AGY_PULSE_DATA_DIR")
    if env_data_dir:
        return Path(env_data_dir).expanduser()
    if settings_path is not None:
        return Path(settings_path).expanduser().parent
    env_settings = os.environ.get("AGY_PULSE_SETTINGS")
    if env_settings:
        return Path(env_settings).expanduser().parent
    return get_data_dir()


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


def get_user_optimizers_path(
    base_dir: Path | None = None,
    settings_path: Path | None = None,
) -> Path:
    override = os.environ.get("AGY_PULSE_USER_OPTIMIZERS")
    if override:
        return Path(override).expanduser()
    return _resolve_base_dir(base_dir=base_dir, settings_path=settings_path) / "optimizers.user.json"


def get_guard_policy_path(
    base_dir: Path | None = None,
    settings_path: Path | None = None,
) -> Path:
    override = os.environ.get("AGY_PULSE_GUARD_POLICY")
    if override:
        return Path(override).expanduser()
    return _resolve_base_dir(base_dir=base_dir, settings_path=settings_path) / "guard_policy.json"


def get_guard_sessions_dir(
    base_dir: Path | None = None,
    settings_path: Path | None = None,
) -> Path:
    override = os.environ.get("AGY_PULSE_GUARD_SESSIONS_DIR")
    if override:
        return Path(override).expanduser()
    return _resolve_base_dir(base_dir=base_dir, settings_path=settings_path) / "guard_sessions"


def get_ecosystem_updates_cache_path(
    base_dir: Path | None = None,
    settings_path: Path | None = None,
) -> Path:
    override = os.environ.get("AGY_PULSE_ECOSYSTEM_UPDATES")
    if override:
        return Path(override).expanduser()
    return _resolve_base_dir(base_dir=base_dir, settings_path=settings_path) / "ecosystem_updates.json"


def get_rtk_db_paths() -> dict[str, Path]:
    override = os.environ.get("AGY_PULSE_RTK_DIR")
    if override:
        rtk_dir = Path(override).expanduser()
    elif sys.platform == "win32" or os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA")
        base = Path(local_app) if local_app else (Path.home() / "AppData" / "Local")
        rtk_dir = base / "rtk"
    elif sys.platform == "darwin":
        rtk_dir = Path.home() / "Library" / "Application Support" / "rtk"
    else:
        xdg = os.environ.get("XDG_DATA_HOME")
        base = Path(xdg).expanduser() if xdg else (Path.home() / ".local" / "share")
        rtk_dir = base / "rtk"
    return {
        "history": rtk_dir / "history.db",
        "recall": rtk_dir / "recall.db",
    }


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
        get_user_optimizers_path(settings_path=resolved_settings),
        get_guard_policy_path(settings_path=resolved_settings),
        get_ecosystem_updates_cache_path(settings_path=resolved_settings),
    ]
    parts: list[str] = []
    for p in watched:
        try:
            st = p.stat()
            parts.append(f"{st.st_mtime_ns}:{st.st_size}")
        except OSError:
            parts.append("-")
    return {"version": "|".join(parts)}
